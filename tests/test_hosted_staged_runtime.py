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
