import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE))
from proctor import db
from proctor.supervisor import Supervisor

spec = importlib.util.spec_from_file_location('hosted_workflows', Path(__file__).with_name('hosted_workflows.py'))
hosted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hosted)


class StartupRace(unittest.TestCase):
    def test_recovery_marker_is_emitted_after_recover_returns(self):
        fake = Supervisor.__new__(Supervisor)
        def recover():
            import logging
            logging.getLogger('proctor-supervisor').info('recovery sentinel')
        fake.recover = recover
        with patch('proctor.supervisor.STOP', True), self.assertLogs('proctor-supervisor', level='INFO') as logs:
            fake.run()
        self.assertEqual(logs.output[:2], ['INFO:proctor-supervisor:recovery sentinel',
                                          'INFO:proctor-supervisor:startup recovery complete'])

    def test_journal_readiness_is_scoped_to_service_invocation_and_pid(self):
        with tempfile.TemporaryDirectory() as d:
            ledger = Path(d)/'ledger.db'
            conn = db.connect(ledger)
            try:
                db.init(conn)
                responses = [SimpleNamespace(stdout='unrelated log\n'),
                             SimpleNamespace(stdout='2026-01-01 INFO startup recovery complete\n')]
                with patch.object(hosted, 'cmd', side_effect=responses) as command, \
                     patch.object(hosted.time, 'sleep'):
                    hosted.wait_for_supervisor_ready(ledger, 123, invocation='a'*32)
                self.assertEqual(command.call_count, 2)
                self.assertIn('_PID=123', command.call_args.args)
                self.assertIn('_SYSTEMD_UNIT=proctor-supervisor.service', command.call_args.args)
                self.assertIn('_SYSTEMD_INVOCATION_ID='+'a'*32, command.call_args.args)
                with self.assertRaisesRegex(RuntimeError, 'invocation ID'):
                    hosted.wait_for_supervisor_ready(ledger, 123, invocation='')
            finally:
                conn.close()

    def test_recovery_write_precedes_snapshot_and_cli_is_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            etc, state = root/'etc', root/'state'
            shutil.copytree(SOURCE/'config', etc)
            cfg = etc/'projects/example/project.toml'
            cfg.write_text(cfg.read_text() + '\n[roles.backend]\nbrief="orchestrator.md"\npaths=["src/*"]\n')
            (state/'db').mkdir(parents=True)
            ledger = state/'db/proctor.db'
            conn = db.connect(ledger)
            definition = SOURCE/'tests/fixtures/workflow-diamond.json'
            env = {'HOME': str(root), 'TMPDIR': str(root), 'PROCTOR_ETC': str(etc),
                   'PROCTOR_STATE': str(state), 'PATH': '/usr/bin:/bin', 'LC_ALL': 'C.UTF-8'}
            script = f"import sys; sys.path.insert(0, {str(SOURCE)!r}); from proctor.cli import main; main()"
            def snapshot():
                return tuple(p.read_bytes() for p in (ledger, Path(str(ledger)+'-wal')))
            def inspect():
                with definition.open('rb') as f:
                    p = subprocess.run(['/usr/bin/python3', '-I', '-c', script, '--json', 'workflow', 'status',
                                        f'/proc/self/fd/{f.fileno()}'], cwd='/', env=env,
                                       pass_fds=(f.fileno(),), capture_output=True, timeout=10)
                self.assertEqual(p.returncode, 0, p.stderr.decode())
                result = json.loads(p.stdout)
                self.assertEqual([(n['id'], n['eligibility']) for n in result['nodes']],
                                 [('foundation', 'eligible'), ('left', 'blocked'),
                                  ('right', 'blocked'), ('join', 'blocked')])
            db.init(conn)
            journal_ready = threading.Event()
            returned = threading.Event()
            failure = []
            def wait():
                try:
                    hosted.wait_for_supervisor_ready(ledger, os.getpid(), lambda pid: journal_ready.is_set())
                except BaseException as exc:
                    failure.append(exc)
                finally:
                    returned.set()
            thread = threading.Thread(target=wait)
            thread.start()
            try:
                early = returned.wait(.5)
                initial = snapshot()
                inspect()
                self.assertEqual(snapshot(), initial, 'CLI altered ledger before recovery')
                fake = Supervisor.__new__(Supervisor)
                fake.conn = conn
                fake.startup_inventory = lambda known: None
                fake.recover()
                after_recovery = snapshot()
                self.assertEqual(after_recovery[0], initial[0])
                self.assertNotEqual(after_recovery[1], initial[1], 'expected recovery event in WAL')
                self.assertEqual(conn.execute('select kind, msg from events').fetchone()[:],
                                 ('recover', 'startup hold: Docker inventory unavailable'))
                journal_ready.set()
                self.assertTrue(returned.wait(5), 'readiness did not complete')
                self.assertFalse(failure, failure)
                inspect()
                self.assertEqual(snapshot(), after_recovery, 'CLI altered ledger after recovery')
                self.assertFalse(early, 'readiness returned before supervisor recovery wrote its event')
            finally:
                journal_ready.set()
                thread.join(timeout=10)
                conn.close()


if __name__ == '__main__':
    unittest.main()
