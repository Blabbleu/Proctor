import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from proctor.release import release_id
from examples import hosted_first_run as hosted

ROOT = Path(__file__).resolve().parents[1]


class HostedStagedRuntimeTest(unittest.TestCase):
    def test_activation_cli_passes_all_reviewed_pins_to_host(self):
        from unittest.mock import patch
        prior, target = 'a' * 64, 'b' * 64
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / 'proctor'
            args = ['hosted_first_run.py', '--receipt', str(Path(tmp) / 'receipt'),
                    '--i-understand-this-host-is-disposable', '--staged-release', target,
                    '--activate-from-package', str(package), '--activate-from-release', prior]
            with patch('sys.argv', args), patch.object(hosted.os, 'geteuid', return_value=0), \
                    patch.object(hosted, 'validate_activation_inputs') as validate, patch.object(hosted, 'run_host') as run:
                hosted.main()
                validate.assert_called_once_with(package, prior, target)
                self.assertEqual(run.call_args.kwargs['prior_package'], package)
                self.assertEqual(run.call_args.kwargs['prior_release'], prior)

    def test_activation_input_preflight_requires_distinct_matching_pins(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            prior = Path(tmp) / 'proctor'
            shutil.copytree(ROOT / 'proctor', prior, ignore=shutil.ignore_patterns('__pycache__'))
            with (prior / 'commands.py').open('ab') as out:
                out.write(b'\n# synthetic prior\n')
            old, new = release_id(prior), release_id(ROOT / 'proctor')
            hosted.validate_activation_inputs(prior, old, new)
            with self.assertRaisesRegex(ValueError, 'prior'):
                hosted.validate_activation_inputs(prior, '0'*64, new)
            with self.assertRaisesRegex(ValueError, 'distinct'):
                hosted.validate_activation_inputs(prior, old, old)
            with self.assertRaisesRegex(ValueError, 'target'):
                hosted.validate_activation_inputs(prior, old, '0'*64)

    def test_activation_cli_requires_all_pins_before_host_actions(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            args = ['hosted_first_run.py', '--receipt', str(Path(tmp) / 'receipt'),
                    '--i-understand-this-host-is-disposable', '--activate-from-package', '/missing']
            with patch('sys.argv', args), patch.object(hosted.os, 'geteuid', return_value=0), patch.object(hosted, 'run_host') as run:
                with self.assertRaises(SystemExit):
                    hosted.main()
                run.assert_not_called()

    def test_real_activation_switches_pinned_packages_on_same_wal(self):
        import shutil
        from proctor import db, project_update
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = hosted.stage_runtime(ROOT, root, release_id(ROOT / 'proctor'))
            current, candidate = runtime / 'proctor', root / 'candidate/proctor'
            candidate.parent.mkdir()
            current.rename(candidate)
            shutil.copytree(candidate, current, ignore=shutil.ignore_patterns('__pycache__'))
            with (current / 'commands.py').open('ab') as out:
                out.write(b'\n# synthetic pinned prior for offline test\n')
            old, new = release_id(current), release_id(candidate)
            etc, state = root / 'etc', root / 'state'
            project = etc / 'projects/proctor-sample'
            project.mkdir(parents=True)
            (project / 'project.toml').write_text(hosted.project_config(root / 'source'))
            (etc / 'settings.toml').write_text('[budget]\nper_task_usd=0\n')
            for name in ('db', 'run', 'orch'):
                (state / name).mkdir(parents=True)
            (state / 'run/supervisor.lock').touch()
            conn = db.connect(state / 'db/proctor.db')
            self.addCleanup(conn.close)
            db.init(conn)
            before = project_update.contents(conn)
            identity = (state / 'db/proctor.db').stat().st_ino
            class Hooks:
                def __init__(self): self.calls = []
                def idle(self): self.calls.append('idle')
                def stop(self): self.calls.append('stop')
                def start(self): self.calls.append('start')
                def healthy(self): self.calls.append('healthy'); return True
            hooks = Hooks()
            with self.assertRaisesRegex(ValueError, 'source'):
                hosted.activate_staged(current, candidate, etc, state, '0'*64, new, root / 'backups', hooks)
            self.assertEqual(hooks.calls, [])
            self.assertFalse((root / 'backups').exists())
            result = hosted.activate_staged(current, candidate, etc, state, old, new, root / 'backups', hooks)
            self.assertEqual(result['status'], 'updated')
            self.assertEqual(release_id(current), new)
            self.assertEqual(project_update.contents(conn), before)
            self.assertEqual((state / 'db/proctor.db').stat().st_ino, identity)
            calls = list(hooks.calls)
            self.assertEqual(hosted.activate_staged(current, candidate, etc, state, old, new, root / 'backups', hooks)['status'], 'current')
            self.assertEqual(hooks.calls, calls)
            env = dict(os.environ, PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state))
            submitted = subprocess.run(['/usr/bin/python3', '-IB', str(current / 'cli.py'), '--json', 'submit',
                                        'proctor-sample', 'Add a mock regression test', '--accept', 'The sample regression passes', '--harness',
                                        'mock', '--mock', 'good', '--quiet'], env=env, cwd=runtime,
                                       capture_output=True, text=True, timeout=30)
            self.assertEqual(submitted.returncode, 0, submitted.stderr)
            payload = json.loads(submitted.stdout)
            self.assertEqual(payload['state'], 'queued')
            hooks.processes = [object(), object()]
            before_observation = project_update.contents(conn)
            observed = hosted.observe_busy_reversal(current, Path(result['previous']), etc, state,
                                                    old, new, root / 'backups', hooks, payload['id'])
            self.assertEqual(observed, payload['id'])
            self.assertEqual(project_update.contents(conn), before_observation)
            self.assertEqual(hooks.calls[len(calls):], ['healthy', 'healthy'])
            calls = list(hooks.calls)
            self.assertEqual(conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 1)
            self.assertEqual((state / 'db/proctor.db').stat().st_ino, identity)
            after_submit = project_update.contents(conn)
            backup_entries = sorted((root / 'backups').iterdir())
            with self.assertRaisesRegex(ValueError, 'busy'):
                hosted.activate_staged(current, Path(result['previous']), etc, state, new, old, root / 'backups', hooks)
            self.assertEqual(hooks.calls, calls)
            self.assertEqual(project_update.contents(conn), after_submit)
            self.assertEqual(sorted((root / 'backups').iterdir()), backup_entries)
            self.assertEqual(release_id(current), new)

    def test_staged_inputs_remain_traversable_with_restrictive_umask(self):
        import stat
        with tempfile.TemporaryDirectory() as tmp:
            mask = os.umask(0o077)
            try:
                runtime = hosted.stage_runtime(ROOT, Path(tmp), release_id(ROOT / 'proctor'))
            finally:
                os.umask(mask)
            self.assertEqual(stat.S_IMODE((runtime / 'images').stat().st_mode), 0o755)

    def test_cli_opt_in_passes_expected_release_and_refuses_crash_combination(self):
        from unittest.mock import patch
        digest = release_id(ROOT / 'proctor')
        with tempfile.TemporaryDirectory() as tmp:
            args = ['hosted_first_run.py', '--receipt', str(Path(tmp) / 'receipt'),
                    '--i-understand-this-host-is-disposable', '--staged-release', digest]
            with patch('sys.argv', args), patch.object(hosted.os, 'geteuid', return_value=0), patch.object(hosted, 'run_host') as run:
                hosted.main()
                self.assertEqual(run.call_args.kwargs['staged_release'], digest)
            with patch('sys.argv', args + ['--rehearse-start-crash']), patch.object(hosted.os, 'geteuid', return_value=0), patch.object(hosted, 'run_host') as run:
                with self.assertRaises(SystemExit):
                    hosted.main()
                run.assert_not_called()

    def test_every_attempt_has_one_matching_runtime_event(self):
        import sqlite3
        from proctor import db
        from proctor.release import record_attempt
        conn = sqlite3.connect(':memory:', isolation_level=None)
        conn.row_factory = sqlite3.Row
        self.addCleanup(conn.close)
        db.init(conn)
        jid, digest = 'j0101-abcdef', release_id(ROOT / 'proctor')
        for seq in range(1, 4):
            attempt = f'{jid}-a{seq}'
            conn.execute('INSERT INTO attempts(id,job_id,seq,round,kind,started_at,status) VALUES(?,?,?,?,?,?,?)',
                         (attempt, jid, seq, 0, 'baseline', 0, 'ok'))
            record_attempt(conn, jid, attempt, digest, {}, {})
        hosted.verify_attempt_releases(conn, jid, digest)
        conn.execute("DELETE FROM events WHERE id=(SELECT min(id) FROM events)")
        with self.assertRaisesRegex(ValueError, 'runtime'):
            hosted.verify_attempt_releases(conn, jid, digest)
        record_attempt(conn, jid, jid + '-a1', '0' * 64, {}, {})
        with self.assertRaisesRegex(ValueError, 'runtime'):
            hosted.verify_attempt_releases(conn, jid, digest)
        conn.execute('DELETE FROM events WHERE json_extract(data, "$.attempt")=?', (jid + '-a1',))
        record_attempt(conn, jid, jid + '-a1', digest, {}, {})
        record_attempt(conn, jid, jid + '-a1', digest, {}, {})
        with self.assertRaisesRegex(ValueError, 'runtime'):
            hosted.verify_attempt_releases(conn, jid, digest)

    def test_private_stage_uses_exact_source_release_and_real_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            expected = release_id(ROOT / 'proctor')
            runtime = hosted.stage_runtime(ROOT, root, expected)
            self.assertNotEqual(runtime.resolve(), ROOT.resolve())
            self.assertEqual(release_id(runtime / 'proctor'), expected)
            self.assertTrue((runtime / 'runner' / 'mock' / 'mock.sh').is_file())
            self.assertTrue((runtime / 'images' / 'base').is_dir())
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
            result = subprocess.run(['/usr/bin/python3', '-IB', str(runtime / 'proctor/cli.py'), '--json', 'version'], cwd=root, env=env, capture_output=True, text=True, check=True, timeout=30)
            self.assertEqual(json.loads(result.stdout)['release_sha256'], expected)
            hosted.verify_runtime(runtime, expected, env)
            etc, state = root / 'etc', root / 'state'
            project = etc / 'projects' / 'proctor-sample'
            project.mkdir(parents=True)
            (project / 'project.toml').write_text(hosted.project_config(root / 'source'))
            (etc / 'settings.toml').write_text('[budget]\nper_task_usd=0\n')
            (state / 'db').mkdir(parents=True)
            from proctor import db
            initial = db.connect(state / 'db/proctor.db')
            db.init(initial)
            initial.close()
            env.update(PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state))
            submitted = subprocess.run(['/usr/bin/python3', '-IB', str(runtime / 'proctor/cli.py'), '--json', 'submit',
                                        'proctor-sample', 'Add a mock regression test', '--accept',
                                        'The sample regression passes', '--harness', 'mock', '--mock', 'good', '--quiet'],
                                       cwd=root, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(submitted.returncode, 0, submitted.stderr)
            payload = json.loads(submitted.stdout)
            self.assertEqual(payload['state'], 'queued')
            import sqlite3
            conn = sqlite3.connect(state / 'db/proctor.db')
            self.addCleanup(conn.close)
            self.assertEqual(conn.execute('SELECT project, harness, state FROM jobs WHERE id=?', (payload['id'],)).fetchone(),
                             ('proctor-sample', 'mock', 'queued'))
            (runtime / 'proctor' / 'release.py').write_text('# altered\n')
            with self.assertRaisesRegex(ValueError, 'release'):
                hosted.verify_runtime(runtime, expected, env)

    def test_source_release_mismatch_fails_before_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, 'source release'):
                hosted.stage_runtime(ROOT, root, '0' * 64)
            self.assertEqual(list(root.iterdir()), [])
