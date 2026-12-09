import tempfile
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from proctor import supervisor as sup


class ReviewFixes(unittest.TestCase):
    def test_candidate_scope_is_derived_from_exact_git_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'repo'; repo.mkdir()
            def git(*args):
                return subprocess.check_output(['git', '-C', str(repo), *args])
            git('init', '-q'); (repo / 'old name').write_text('sample\n')
            git('add', '.'); git('-c', 'user.name=Test', '-c', 'user.email=test@localhost', 'commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD').decode().strip()
            (repo / 'old name').rename(repo / 'new café'); git('add', '-A')
            delta = Path(tmp) / 'change.patch'; delta.write_bytes(git('diff', '--cached', '--binary'))
            job = {'id': 'sample', 'project': 'sample', 'base_commit': base}
            s = object.__new__(sup.Supervisor); s.jdir = lambda job_id: Path(tmp); s.mirror = lambda pid: repo / '.git'
            tree, paths = s.prepare_candidate(job, delta)
            self.assertEqual(tree, git('write-tree').decode().strip())
            self.assertEqual(set(paths), {'old name', 'new café'})
            # Lower the limit around this ordinary rename rather than creating a huge fixture.
            with patch.object(sup, 'MAX_CANDIDATE_PATH_BYTES', 4):
                with self.assertRaisesRegex(sup.Blocked, 'path list'):
                    s.prepare_candidate(job, delta)
            with patch.object(sup, 'read_regular_bytes', side_effect=OSError('manifest unavailable')):
                with self.assertRaisesRegex(sup.Blocked, 'path list'):
                    s.prepare_candidate(job, delta)
            self.assertEqual(git('for-each-ref', 'refs/proctor/'), b'')

    def test_checkpoint_history_survives_same_round_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, art = Path(tmp) / 'out', Path(tmp) / 'art'
            out.mkdir(); art.mkdir()
            for attempt, text in enumerate(('paused', 'resumed'), start=1):
                (out / 'checkpoint.log').write_text(text)
                sup.collect_worker_output(out, art, 1, attempt)
            (out / 'checkpoint.log').unlink()
            sup.collect_worker_output(out, art, 1, 3)
            self.assertEqual([p.read_text() for p in sorted(art.glob('*.checkpoint.log'))], ['paused', 'resumed'])

    def test_plain_project_image_does_not_need_optional_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = object.__new__(sup.Supervisor)
            s.settings = {'harness': {'claude_binary': '/bin/true', 'opencode_binary': tmp + '/missing'}}
            project = {'_dir': tmp, 'runner': {}, 'id': 'demo'}
            with patch.object(sup, 'docker', return_value=SimpleNamespace(returncode=0)):
                for name in ('mock', 'codex'):
                    self.assertTrue(s.ensure_project_image({'harness': name}, project).startswith('proctor-demo:'))
                with self.assertRaisesRegex(sup.Blocked, 'OpenCode'):
                    s.ensure_project_image({'harness': 'opencode'}, project)