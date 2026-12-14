"""Offline M1 rehearsal: real updater/files, synthetic low-capacity observations."""
import json
from contextlib import closing
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from proctor import db, project_update as u
from proctor.release import release_id

ROOT = Path(__file__).resolve().parents[1]

class StorageRehearsal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='m1-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.current, self.next = self.root/'live/proctor', self.root/'candidate/proctor'
        self.etc, self.state, self.backups = self.root/'etc', self.root/'state', self.root/'backups'
        for package in (self.current, self.next):
            package.mkdir(parents=True)
            for source in (ROOT/'proctor').glob('*.py'):
                shutil.copyfile(source, package/source.name)
        (self.next/'rehearsal_feature.py').write_text('FEATURE = True\n')
        project = self.etc/'projects/alpha'
        project.mkdir(parents=True)
        (project/'project.toml').write_text((ROOT/'config/projects/example/project.toml').read_text().replace('example', 'alpha'))
        (self.etc/'settings.toml').write_text('[budget]\nper_task_usd=3\n')
        planner = self.state/'orch/alpha'
        planner.mkdir(parents=True)
        (planner/'.lock').touch()
        (planner/'state.json').write_text(json.dumps({'handled': {'prior': {'outcome': 'hold'}}, 'submitted': []}))
        (planner/'decisions.md').write_text('private recovery decision\n')
        (planner/'decisions.md').chmod(0o600)
        (self.state/'run').mkdir()
        (self.state/'run/supervisor.lock').touch()
        self.path = self.state/'db/proctor.db'
        self.path.parent.mkdir()
        self.conn = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(self.conn.close)
        self.conn.execute('pragma journal_mode=wal')
        db.init(self.conn)
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES('prior','alpha','title','goal','[]','mock','ready_for_review',1)")
        self.conn.execute("INSERT INTO events(kind,ts,msg) VALUES ('recovery',2,'evidence')")

    def snapshot(self):
        files = {}
        for base in (self.etc, self.state/'orch'):
            for p in base.rglob('*'):
                if p.is_file():
                    files[str(p.relative_to(self.root))] = (p.read_bytes(), p.stat().st_mode & 0o777)
        return u.contents(self.conn), files

    def cli(self, expected):
        result = subprocess.run(['/usr/bin/python3','-IB',str(self.current/'cli.py'),'--json','version'],
            env={'PATH':'/usr/bin:/bin','HOME':str(self.root),'TMPDIR':str(self.root),
                 'PROCTOR_ETC':str(self.etc),'PROCTOR_STATE':str(self.state)},
            capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['release_sha256'], expected)

    def assert_preserved(self, before, digest):
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(release_id(self.current), digest)
        self.assertTrue(u.guarded(self.current))
        self.assertEqual(self.conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall(), [])
        self.cli(digest)

    def test_late_deferral_and_repeat_forward_reverse(self):
        old, new = release_id(self.current), release_id(self.next)
        before = self.snapshot()
        measured = u.plan(self.current,self.next,self.etc,self.state,new,self.backups)
        self.assertEqual(measured['status'], 'compatible')
        self.assertTrue(measured['storage']['sufficient'])
        self.assertGreater(measured['storage']['filesystems'][0]['available_inodes'], 0)
        calls = []
        case = self
        class Services:
            def idle(self): calls.append('idle')
            def stop(self):
                calls.append('stop')
                case.assertEqual((case.current/'cli.py').read_bytes(), u.STUB)
                with case.assertRaisesRegex(sqlite3.IntegrityError, 'maintenance'):
                    case.conn.execute("update jobs set title='lost'")
            def start(self): calls.append('start')
            def healthy(self): calls.append('healthy'); return True
        services = Services()
        real_backup, real_stat = u.backup, os.statvfs
        done = False
        def backup(*args):
            nonlocal done
            result = real_backup(*args)
            done = True
            return result
        def low(path):
            result = list(real_stat(path))
            if done:
                result[4] = 0
            return os.statvfs_result(result)
        with patch.object(u, 'backup', side_effect=backup), patch('os.statvfs', side_effect=low):
            with self.assertRaisesRegex(u.StorageDeferred, 'before stop'):
                u.activate(self.current,self.next,self.etc,self.state,old,new,self.backups,services)
        self.assertTrue(done)
        self.assertEqual(calls, ['idle','idle'])
        self.assert_preserved(before, old)
        aborted = next(self.backups.glob('update-*'))
        self.assertEqual(json.loads((aborted/'receipt.json').read_text())['status'], 'aborted')
        with closing(sqlite3.connect(aborted/'ledger.sqlite')) as backup_db:
            self.assertEqual(backup_db.execute('pragma integrity_check').fetchone(), ('ok',))
            self.assertEqual(u.contents(backup_db), before[0])
        subprocess.run(['tar','-df',str(aborted/'policies.tar'),'-C','/'], check=True, timeout=30)
        for _ in range(2):
            calls.clear()
            forward = u.activate(self.current,self.next,self.etc,self.state,old,new,self.backups,services)
            self.assertEqual(forward['status'], 'updated')
            self.assertEqual(calls, ['idle','idle','stop','start','healthy'])
            self.assert_preserved(before, new)
            previous = Path(forward['previous'])
            self.assertEqual(u.plan(self.current,previous,self.etc,self.state,old,self.backups)['status'], 'compatible')
            calls.clear()
            reverse = u.activate(self.current,previous,self.etc,self.state,new,old,self.backups,services)
            self.assertEqual(reverse['status'], 'updated')
            self.assertEqual(calls, ['idle','idle','stop','start','healthy'])
            self.assert_preserved(before, old)
            self.assertTrue(aborted.exists())
        # Fault controls establish that evidence and guard assertions detect damage.
        self.conn.execute("UPDATE events SET msg='damaged' WHERE kind='recovery'")
        with self.assertRaises(AssertionError): self.assert_preserved(before, old)
        self.conn.execute("UPDATE events SET msg='evidence' WHERE kind='recovery'")
        self.assert_preserved(before, old)

    def test_planner_shape_rejected_before_switch_without_mutation(self):
        from proctor import orch
        from unittest.mock import Mock
        state = self.state / "orch/alpha/state.json"
        old, new = release_id(self.current), release_id(self.next)
        cases = [
            b'{"handled":{"prior":"hold"},"submitted":[]}',
            b'{"handled":{},"submitted":[{"job":"x","ts":false}]}',
            b'{"handled":{},"submitted":[],"next_approval":true}',
            b'{"handled":{},"submitted":[],"unknown":NaN}',
            b'{"handled":{},"submitted":[],"unknown":1e999}',
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                state.write_bytes(raw)
                before = self.snapshot()
                with patch.object(orch.common, "STATE", self.state):
                    with self.assertRaises(orch.OrchError):
                        orch.Store("alpha").snapshot(init=False)
                with self.assertRaises(ValueError):
                    u.plan(self.current, self.next, self.etc, self.state, new, self.backups)
                services = Mock()
                with self.assertRaises(ValueError):
                    u.activate(self.current, self.next, self.etc, self.state, old, new, self.backups, services)
                services.idle.assert_not_called()
                services.stop.assert_not_called()
                self.assert_preserved(before, old)
                self.assertEqual(state.read_bytes(), raw)
                self.assertFalse(self.backups.exists())

    def test_planner_legacy_and_pending_are_preserved(self):
        state = self.state / "orch/alpha/state.json"
        new = release_id(self.next)
        for record in ({}, {"handled": {"prior": {"outcome": "held"}}, "submitted": [],
                             "workflow_pending": {}, "custom": {"note": "café"}}):
            with self.subTest(record=record):
                raw = json.dumps(record, ensure_ascii=False).encode()
                state.write_bytes(raw)
                before = self.snapshot()
                result = u.plan(self.current, self.next, self.etc, self.state, new, self.backups)
                self.assertEqual(result["status"], "busy" if "workflow_pending" in record else "compatible")
                if "workflow_pending" in record:
                    from unittest.mock import Mock
                    self.assertEqual(result["busy"]["workflow_pending"], 1)
                    services = Mock()
                    with self.assertRaisesRegex(ValueError, "busy"):
                        u.activate(self.current, self.next, self.etc, self.state,
                                   release_id(self.current), new, self.backups, services)
                    services.idle.assert_not_called()
                    services.stop.assert_not_called()
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(state.read_bytes(), raw)

    def test_slim_updater_process_parses_and_plans_without_runtime_imports(self):
        slim = self.root / "slim/proctor"
        slim.mkdir(parents=True)
        for name in ("ledger_contract.py", "common.py", "project_update.py", "release.py", "cli.py"):
            shutil.copyfile(ROOT / "proctor" / name, slim / name)
        script = """
import json, pathlib, sys
sys.path.insert(0, sys.argv[1])
from proctor import project_update as update
from proctor.release import release_id
current, candidate, etc, state, backups = map(pathlib.Path, sys.argv[2:])
assert update.plan(current, candidate, etc, state, release_id(candidate), backups)['status'] == 'compatible'
from proctor.ledger_contract import parse_planner_state
assert parse_planner_state(b'{\"handled\":{\"prior\":{\"outcome\":\"hold\"}}}')['handled']['prior']['outcome'] == 'hold'
assert not ({'proctor.orch', 'proctor.db', 'proctor.broker'} & sys.modules.keys())
print('slim-plan-ok')
"""
        result = subprocess.run(["/usr/bin/python3", "-IB", "-c", script, str(slim.parent),
                                 str(self.current), str(self.next), str(self.etc), str(self.state), str(self.backups)],
                                cwd=self.root, env={"PATH": "/usr/bin:/bin", "HOME": str(self.root),
                                "TMPDIR": str(self.root), "PROCTOR_ETC": str(self.etc),
                                "PROCTOR_STATE": str(self.state)}, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "slim-plan-ok")

    def test_plan_never_imports_candidate_orchestrator(self):
        orch = self.next / "orch.py"
        orch.write_text(orch.read_text() + "\nraise RuntimeError('candidate orch executed')\n")
        result = u.plan(self.current, self.next, self.etc, self.state,
                        release_id(self.next), self.backups)
        self.assertEqual(result["status"], "compatible")

    def test_measured_stage_and_reserve_semantics(self):
        initial = u.storage_preflight(self.current,self.next,self.etc,self.state,self.backups)
        staged = u.storage_preflight(self.current,self.next,self.etc,self.state,self.backups,staged=True)
        backed = u.storage_preflight(self.current,self.next,self.etc,self.state,self.backups,staged=True,backup_done=True)
        for report in (initial, staged, backed):
            self.assertTrue(report['sufficient'], report)
            group = report['filesystems'][0]
            self.assertGreaterEqual(group['reserve'], 64*1024*1024)
            self.assertGreaterEqual(group['inode_reserve'], 128)
        self.assertFalse(initial['staged'])
        self.assertTrue(staged['staged'])
        self.assertGreater(initial['filesystems'][0]['needed'], staged['filesystems'][0]['needed'])
        self.assertEqual(staged['filesystems'][0]['needed'] - backed['filesystems'][0]['needed'],
                         staged['ledger_bytes'] + staged['wal_bytes'] + staged['archive_bytes'])
        # Boundary readings are synthetic; all filesystem identity/size data is measured.
        real = os.statvfs
        group = initial['filesystems'][0]
        def bounded(bytes_delta=0, inode_delta=0):
            def reading(path):
                fs = list(real(path)); block = fs[1]
                fs[4] = (group['needed'] + group['reserve'] + block - 1)//block + bytes_delta
                fs[7] = group['inodes'] + group['inode_reserve'] + inode_delta
                return os.statvfs_result(fs)
            return reading
        with patch('os.statvfs', side_effect=bounded()):
            self.assertTrue(u.storage_preflight(self.current,self.next,self.etc,self.state,self.backups)['sufficient'])
        with patch('os.statvfs', side_effect=bounded(bytes_delta=-1)):
            self.assertFalse(u.storage_preflight(self.current,self.next,self.etc,self.state,self.backups)['sufficient'])
        with patch('os.statvfs', side_effect=bounded(inode_delta=-1)):
            self.assertFalse(u.storage_preflight(self.current,self.next,self.etc,self.state,self.backups)['sufficient'])
