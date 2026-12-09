import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from proctor import db


class HostedReceiptTest(unittest.TestCase):
    def test_unidentified_containers_cannot_be_removed(self):
        from unittest.mock import Mock
        from examples.hosted_first_run import cleanup_containers
        commands = Mock(return_value=subprocess.CompletedProcess([], 0, stdout='other-id\n'))
        with self.assertRaisesRegex(RuntimeError, 'unidentified'):
            cleanup_containers(None, commands)
        self.assertEqual([call.args[0][1] for call in commands.call_args_list], ['ps'])

    def test_unsafe_workspace_is_preserved_not_recursively_deleted(self):
        from examples.hosted_first_run import ProtectedTemporaryDirectory
        import shutil
        d = ProtectedTemporaryDirectory()
        path = Path(d.name)
        (path / 'marker').write_text('preserve')
        d.cleanup()
        self.assertTrue((path / 'marker').exists())
        shutil.rmtree(path)

    def test_service_home_is_private_and_separate_from_broker_home(self):
        import os
        import stat
        from examples.hosted_first_run import prepare_homes
        with tempfile.TemporaryDirectory() as tmp:
            service, broker = prepare_homes(Path(tmp), os.getuid(), os.getgid())
            self.assertNotEqual(service, broker)
            self.assertEqual(stat.S_IMODE(service.stat().st_mode), 0o700)
            self.assertEqual(service.stat().st_uid, os.getuid())
            self.assertEqual(stat.S_IMODE(broker.stat().st_mode), 0o700)

    def test_account_cleanup_tolerates_userdel_removing_primary_group(self):
        from unittest.mock import patch
        from examples.hosted_first_run import cleanup_accounts
        calls = []
        with patch('examples.hosted_first_run.grp.getgrnam', side_effect=KeyError):
            cleanup_accounts([('groupdel', 'proctor'), ('userdel', 'proctor')], lambda *a, **kw: calls.append(a))
        self.assertEqual(calls, [('userdel', 'proctor')])

    def test_requires_explicit_disposable_host_ack_before_any_work(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'receipt.json'
            proc = subprocess.run(['python3', str(root / 'examples/hosted_first_run.py'), '--receipt', str(dest)], capture_output=True, text=True, timeout=10)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn('explicit disposable host acknowledgement required', proc.stderr)
            self.assertFalse(dest.exists())

    def test_sample_configuration_is_mock_only_and_has_required_check(self):
        import tomllib
        from examples.hosted_first_run import project_config
        config = tomllib.loads(project_config('/sample/source'))
        self.assertEqual(config['source']['path'], '/sample/source')
        self.assertEqual(config['harness']['allowed'], ['mock'])
        self.assertFalse(config['publish']['local_branch'])
        self.assertFalse(config['publish']['remote_push'])
        self.assertFalse(config['orchestrator']['enabled'])
        self.assertEqual(config['checks'][0]['name'], 'sample')
        self.assertTrue(config['checks'][0]['required'])
        command = config['checks'][0]['command']
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(subprocess.run(['bash', '-c', command], cwd=tmp, timeout=10).returncode, 0)
            testdir = Path(tmp) / 'tests'
            testdir.mkdir()
            test = testdir / 'test_proctor_mock.py'
            test.write_text('def test_proctor_mock_regression():\n    assert False\n')
            self.assertNotEqual(subprocess.run(['bash', '-c', command], cwd=tmp, timeout=10, capture_output=True).returncode, 0)
            test.write_text('def test_proctor_mock_regression():\n    assert True\n')
            self.assertEqual(subprocess.run(['bash', '-c', command], cwd=tmp, timeout=10).returncode, 0)

    def test_receipt_requires_successful_independent_check_on_frozen_candidate(self):
        from examples.hosted_first_run import verified_receipt
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'repo'
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()
            git('init', '-q')
            (repo / 'README').write_text('base\n')
            git('add', '.')
            git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            (repo / 'tests').mkdir()
            (repo / 'tests/test_proctor_mock.py').write_text('def test_proctor_mock_regression():\n    assert sum(range(5)) == 10\n')
            git('add', '.')
            git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'candidate')
            candidate = git('rev-parse', 'HEAD')
            conn = db.connect(Path(tmp) / 'db')
            self.addCleanup(conn.close)
            db.init(conn)
            jid = 'j0101-abcdef'
            conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,base_commit,candidate_commit,publication) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (jid,'proctor-sample','t','g','[]','mock','ready_for_review',0,base,candidate,json.dumps({'done':True,'branch':None})))
            conn.execute("INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,duration,status,ts) VALUES(?,?,?,?,?,?,?,?,?,?)", (jid,'baseline','sample','sample',1,base,0,0,'pass',0))
            conn.execute("INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,duration,status,ts) VALUES(?,?,?,?,?,?,?,?,?,?)", (jid,'validate-r0','sample','sample',1,candidate,0,0,'pass',0))
            for seq, kind in enumerate(('baseline','initial','validate-r0'), 1):
                conn.execute("INSERT INTO attempts(id,job_id,seq,round,kind,started_at,status,exit_code) VALUES(?,?,?,?,?,?,?,?)", (f'{jid}-a{seq}',jid,seq,0,kind,0,'ok',0))
            receipt = verified_receipt(conn, jid, repo / '.git')
            self.assertEqual(receipt, {'schema':1,'project':'proctor-sample','job_id':jid,'candidate_sha':candidate,'check':'sample','passed':True})
            conn.execute("UPDATE checks SET commit_sha=? WHERE stage='validate-r0'", (base,))
            with self.assertRaisesRegex(ValueError, 'candidate check'):
                verified_receipt(conn, jid, repo / '.git')


if __name__ == '__main__':
    unittest.main()
