import importlib.util
import io
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('proctor_demo_plugin', ROOT / '__init__.py')
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

class DemoTests(unittest.TestCase):
    def test_demo_scrubs_environment_and_ignores_git_hooks(self):
        import subprocess, tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            hooks = p / 'hostile-hooks'
            hooks.mkdir()
            marker = p / 'hook-ran'
            hook = hooks / 'pre-commit'
            hook.write_text('#!/bin/sh\ntouch "' + str(marker) + '"\nexit 1\n')
            hook.chmod(0o755)
            config = p / 'config'
            config.write_text('[core]\n hooksPath = ' + str(hooks) + '\n')
            real_run = subprocess.run
            calls = []
            def record(*args, **kwargs):
                calls.append(kwargs['env'].copy())
                return real_run(*args, **kwargs)
            hostile = {'GIT_CONFIG_GLOBAL': str(config), 'GIT_CONFIG_COUNT': '1',
                       'GIT_CONFIG_KEY_0': 'core.hooksPath', 'GIT_CONFIG_VALUE_0': str(hooks),
                       'SECRET_FOR_TEST': 'must-not-be-forwarded', 'SSH_AUTH_SOCK': str(p / 'socket')}
            with patch.dict(os.environ, hostile), patch.object(plugin.subprocess, 'run', side_effect=record):
                with redirect_stdout(io.StringIO()):
                    plugin.demo()
            self.assertFalse(marker.exists())
            self.assertGreaterEqual(len(calls), 6)
            for env in calls:
                self.assertNotIn('SECRET_FOR_TEST', env)
                self.assertNotIn('SSH_AUTH_SOCK', env)
                self.assertNotIn('GIT_CONFIG_KEY_0', env)
                self.assertEqual(env['GIT_CONFIG_GLOBAL'], '/dev/null')

    def test_checker_rejects_executable_candidate(self):
        import subprocess, sys, tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            repo, hooks = p / 'repo', p / 'hooks'
            repo.mkdir(); hooks.mkdir()
            env = {'PATH': '/usr/bin:/bin', 'HOME': d, 'GIT_CONFIG_NOSYSTEM': '1',
                   'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_AUTHOR_NAME': 'Sample',
                   'GIT_AUTHOR_EMAIL': 'sample@localhost', 'GIT_COMMITTER_NAME': 'Sample',
                   'GIT_COMMITTER_EMAIL': 'sample@localhost'}
            def git(*args):
                return subprocess.run(['/usr/bin/git', '-c', 'core.hooksPath=' + str(hooks), *args],
                                      cwd=repo, env=env, check=True, capture_output=True).stdout
            git('init', '--quiet', '--template=')
            (repo / 'candidate.txt').write_text('proctor sample candidate\n')
            git('add', '--chmod=+x', 'candidate.txt')
            git('commit', '--quiet', '-m', 'fixture')
            sha = git('rev-parse', 'HEAD').decode().strip()
            result = subprocess.run([sys.executable, '-I', str(ROOT / 'sample_check.py'),
                                     '/usr/bin/git', sha, str(hooks)], cwd=repo, env=env,
                                    capture_output=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)

    def test_standalone_fallback_executes_demo(self):
        import subprocess, sys
        result = subprocess.run([sys.executable, '-I', str(ROOT / '__init__.py'), 'demo'],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('PASS: independent committed-content check', result.stdout)

    def test_registered_cli_demo_executes_sample(self):
        from argparse import ArgumentParser
        class Context:
            def register_cli_command(self, name, help, setup_fn, handler_fn):
                self.name, self.setup, self.handler = name, setup_fn, handler_fn
        ctx = Context()
        plugin.register(ctx)
        self.assertEqual(ctx.name, 'proctor')
        parser = ArgumentParser()
        ctx.setup(parser)
        output = io.StringIO()
        with redirect_stdout(output):
            ctx.handler(parser.parse_args(['demo']))
        self.assertIn('PASS', output.getvalue())

    def test_demo_creates_checked_real_commit(self):
        output = io.StringIO()
        with redirect_stdout(output):
            result = plugin.demo()
        self.assertRegex(result, r'^[0-9a-f]{40}$')
        self.assertIn('LOCAL SAMPLE', output.getvalue())
        self.assertIn(result, output.getvalue())
        self.assertIn('PASS', output.getvalue())

if __name__ == '__main__':
    unittest.main()
