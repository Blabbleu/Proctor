import importlib.util
import json
import unittest
import os
import pwd
import subprocess
from unittest import mock
from proctor import disk_capacity, orch, workflow_recovery
import test_workflow_disk_capacity as fixture

POLICY, G, connect = fixture.POLICY, fixture.G, fixture.connect


class CapacityReleaseTests(unittest.TestCase):
    setUp = fixture.DiskCapacityTests.setUp
    tearDown = fixture.DiskCapacityTests.tearDown
    reserve = fixture.DiskCapacityTests.reserve
    def prepare_cancel(self):
        nonce = 'a' * 64
        settings = {'workflow_disk_capacity': dict(POLICY, worker_gib=8)}
        self.reserve(settings=settings, nonce=nonce, free=25 * G)
        self.conn.execute("UPDATE jobs SET state='cancelled', finished_at=1, meta=? WHERE id='job'", (json.dumps({'origin':'orchestrator','workflow_reservation':nonce,'workflow_lane':'main','role':'dev'}),))
        workflow_recovery.receipts(self.conn)
        self.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', ('one','key','job',1.0,'main',workflow_recovery.payload('synthetic','synthetic',[],'dev'),nonce))
        store = orch.Store('one')
        with store.locked() as st:
            st['submitted'] = [{'job':'job','ts':1.0}]
            st['handled']['job'] = {'outcome':'cancelled'}
        return settings

    def test_sweep_never_rewrites_pending_or_released_state(self):
        from proctor import capacity_release
        settings = self.prepare_cancel()
        store = orch.Store('one')
        with store.locked() as state:
            state['workflow_pending'] = {'key': 'key', 'nonce': 'hold'}
        path = store.path('state.json')
        def snapshot():
            stat = path.stat()
            return (path.read_bytes(), stat.st_ino, stat.st_mtime_ns)
        before = snapshot()
        with mock.patch.object(orch.Store, 'write', side_effect=AssertionError('sweep wrote state')):
            self.assertEqual(capacity_release.sweep(self.conn, settings), set())
        self.assertEqual(snapshot(), before)
        self.assertEqual(json.loads(path.read_text())['workflow_pending'], {'key': 'key', 'nonce': 'hold'})
        with store.locked() as state:
            del state['workflow_pending']
        before = snapshot()
        with mock.patch.object(orch.Store, 'write', side_effect=AssertionError('sweep wrote state')):
            self.assertEqual(capacity_release.sweep(self.conn, settings), {'job'})
        self.assertEqual(snapshot(), before)

    def test_sweep_rejects_unsafe_or_invalid_state_without_creating_lock(self):
        from proctor import capacity_release
        settings = self.prepare_cancel()
        store = orch.Store('one')
        state = store.path('state.json')
        lock = store.path('.lock')
        original = state.read_bytes()
        for raw in (b'{"handled":{},"handled":{}}', b'{"handled":{},"submitted":[],"extra":1e999}', b'[]', b'{bad', b' ' * (4 * 1024 * 1024 + 1)):
            with self.subTest(raw=raw[:32]):
                state.write_bytes(raw)
                before = state.stat()
                with self.assertRaises(disk_capacity.CapacityError):
                    capacity_release.sweep(self.conn, settings)
                self.assertEqual(state.read_bytes(), raw)
                self.assertEqual(state.stat().st_ino, before.st_ino)
        state.write_bytes(original)
        state.unlink()
        target = self.root / 'external-state'; target.write_bytes(original)
        state.symlink_to(target)
        with self.assertRaises(disk_capacity.CapacityError):
            capacity_release.sweep(self.conn, settings)
        self.assertEqual(target.read_bytes(), original)
        state.unlink(); state.write_bytes(original)
        lock.unlink(); lock.symlink_to(target)
        with self.assertRaises(disk_capacity.CapacityError):
            capacity_release.sweep(self.conn, settings)
        lock.unlink()
        self.assertEqual(capacity_release.sweep(self.conn, settings), set())
        self.assertFalse(lock.exists())
        self.assertFalse(disk_capacity._table_exists(self.conn, 'workflow_disk_releases'))
        lock.touch()
        project_dir = store.dir
        moved = project_dir.with_name('moved-project')
        project_dir.rename(moved)
        project_dir.symlink_to(moved, target_is_directory=True)
        try:
            with self.assertRaises(disk_capacity.CapacityError):
                capacity_release.sweep(self.conn, settings)
        finally:
            project_dir.unlink()
            moved.rename(project_dir)

    def test_release_holds_existing_flock_through_sql_commit(self):
        import fcntl
        from proctor import capacity_release
        settings = self.prepare_cancel()
        lock = orch.Store('one').path('.lock')
        observations = []
        def trace(sql):
            if sql == 'COMMIT':
                fd = os.open(lock, os.O_RDONLY)
                try:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        observations.append('held')
                    else:
                        observations.append('unlocked')
                        fcntl.flock(fd, fcntl.LOCK_UN)
                finally:
                    os.close(fd)
        self.conn.set_trace_callback(trace)
        try:
            self.assertEqual(capacity_release.sweep(self.conn, settings), {'job'})
        finally:
            self.conn.set_trace_callback(None)
        self.assertEqual(observations, ['held'])

    def test_release_prelaunch_cancel_reuses_capacity(self):
        self.assertIsNotNone(importlib.util.find_spec('proctor.capacity_release'), 'automatic release module missing')
        from proctor import capacity_release
        settings = self.prepare_cancel()
        capacity_release.sweep(self.conn, settings)
        self.assertEqual(capacity_release.validate_releases(self.conn), {'job'})
        self.reserve(settings=settings, project='two', job='job2', free=25*G)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0], 2)
        capacity_release.sweep(self.conn, settings)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM workflow_disk_releases').fetchone()[0], 1)

    def test_release_refuses_pending_and_then_recovers(self):
        from proctor import capacity_release
        settings = self.prepare_cancel()
        store = orch.Store('one')
        with store.locked() as st:
            st['workflow_pending'] = {'key':'key'}
        self.assertEqual(capacity_release.sweep(self.conn, settings), set())
        with self.assertRaises(disk_capacity.CapacityDenied):
            self.reserve(settings=settings, project='two', job='job2', free=25*G)
        with store.locked() as st:
            del st['workflow_pending']
        self.assertEqual(capacity_release.sweep(self.conn, settings), {'job'})

    def test_release_tampering_and_policy_drift_fail_closed(self):
        from proctor import capacity_release
        settings = self.prepare_cancel()
        self.assertEqual(capacity_release.sweep(self.conn, settings), {'job'})
        with self.assertRaises(disk_capacity.CapacityError):
            capacity_release.sweep(self.conn, {'workflow_disk_capacity': dict(POLICY, worker_gib=4)})
        self.conn.execute("UPDATE workflow_disk_releases SET evidence='{}'")
        with self.assertRaises(disk_capacity.CapacityError):
            self.reserve(settings=settings, project='two', job='job2', free=100*G)

    def test_release_rejects_active_or_historical_execution(self):
        from proctor import capacity_release
        settings = self.prepare_cancel()
        self.conn.execute("INSERT INTO attempts(id,job_id,seq,round,kind,started_at,status) VALUES ('a','job',1,0,'initial',1,'running')")
        self.assertEqual(capacity_release.sweep(self.conn, settings), set())
        self.conn.execute("DELETE FROM attempts")
        self.conn.execute("INSERT INTO requests(kind,job_id,payload,created_at) VALUES ('merge','job','{}',1)")
        self.assertEqual(capacity_release.sweep(self.conn, settings), set())

    def test_release_replay_after_interrupted_transaction(self):
        from proctor import capacity_release
        settings = self.prepare_cancel()
        self.conn.execute('BEGIN IMMEDIATE')
        self.conn.execute(capacity_release.DDL)
        evidence, _ = capacity_release._evidence(self.conn, ('one','key','a' * 64,'job'))
        self.conn.execute('INSERT INTO workflow_disk_releases VALUES (?,?,?,?,?)', ('job','one','key','a' * 64,evidence))
        self.conn.close()  # An uncommitted transaction is rolled back on disconnect.
        self.conn = connect(self.state / 'db/proctor.db')
        self.assertEqual(capacity_release.sweep(self.conn, settings), {'job'})
        self.conn.close()
        self.conn = connect(self.state / 'db/proctor.db')
        self.assertEqual(capacity_release.sweep(self.conn, settings), set())
        self.assertEqual(capacity_release.validate_releases(self.conn), {'job'})

    def test_release_scope_leaves_other_projects_held(self):
        from proctor import capacity_release
        settings = self.prepare_cancel()
        self.assertEqual(capacity_release.sweep(self.conn, settings, project_id='other'), set())
        self.assertEqual(capacity_release.validate_releases(self.conn), set())
        self.assertEqual(capacity_release.sweep(self.conn, settings, project_id='one'), {'job'})
        with mock.patch.object(orch, 'Store', side_effect=AssertionError('released job re-locked')):
            self.assertEqual(capacity_release.sweep(self.conn, settings, project_id='one'), set())

    def test_release_orphan_table_refuses_policy_and_serial(self):
        from proctor import capacity_release
        self.conn.execute(capacity_release.DDL)
        with self.assertRaises(disk_capacity.CapacityError):
            disk_capacity.check_policy(self.conn, {})
        with self.assertRaises(disk_capacity.CapacityError):
            disk_capacity.require_serial_ledger(self.conn)

    def test_release_large_private_job_compact_and_validated(self):
        from proctor import capacity_release
        settings = self.prepare_cancel()
        secret = 'PRIVATE-RELEASE-FIXTURE-' + 'x' * 140000
        self.conn.execute("UPDATE jobs SET goal=? WHERE id='job'", (secret,))
        self.conn.execute('UPDATE workflow_accounting_receipts SET payload=? WHERE job=?',
                          (workflow_recovery.payload('synthetic', secret, [], 'dev'), 'job'))
        self.assertEqual(capacity_release.sweep(self.conn, settings), {'job'})
        evidence = self.conn.execute('SELECT evidence FROM workflow_disk_releases').fetchone()[0]
        self.assertLess(len(evidence), 4096)
        self.assertNotIn('PRIVATE-RELEASE-FIXTURE', evidence)
        self.assertEqual(capacity_release.validate_releases(self.conn), {'job'})

    def test_release_validation_failure_rolls_back_insert(self):
        from proctor import capacity_release
        settings = self.prepare_cancel()
        real = capacity_release.validate_releases
        def refuse_insert(conn, *args):
            if disk_capacity._table_exists(conn, 'workflow_disk_releases') and conn.execute('SELECT count(*) FROM workflow_disk_releases').fetchone()[0]:
                raise disk_capacity.CapacityError('injected post-insert validation failure')
            return real(conn, *args)
        with mock.patch.object(capacity_release, 'validate_releases', side_effect=refuse_insert):
            with self.assertRaises(disk_capacity.CapacityError):
                capacity_release.sweep(self.conn, settings)
        self.assertFalse(disk_capacity._table_exists(self.conn, 'workflow_disk_releases'))
        self.assertEqual(capacity_release.sweep(self.conn, settings), {'job'})

    def test_release_malformed_receipts_fail_closed(self):
        from proctor import capacity_release
        settings = self.prepare_cancel()
        self.assertEqual(capacity_release.sweep(self.conn, settings), {'job'})
        original = self.conn.execute('SELECT evidence FROM workflow_disk_releases').fetchone()[0]
        for value in ('{}', '{"kind":"prelaunch_cancelled","kind":"merged"}',
                      original.replace('"version":2', '"version":3'), original + 'x'):
            with self.subTest(value=value[:60]):
                self.conn.execute('UPDATE workflow_disk_releases SET evidence=?', (value,))
                with self.assertRaises(disk_capacity.CapacityError):
                    capacity_release.validate_releases(self.conn)
        self.conn.execute('UPDATE workflow_disk_releases SET evidence=?', (original,))
        self.assertEqual(capacity_release.validate_releases(self.conn), {'job'})

    def test_release_merged_with_real_git_and_observed_exits(self):
        from proctor import capacity_release, common
        settings = self.prepare_cancel()
        repo = self.root / 'repo'
        repo.mkdir()
        def git(*args):
            return subprocess.check_output(['git','-C',str(repo),*args], text=True).strip()
        git('init','-q','-b','main'); git('config','user.name','Test'); git('config','user.email','test@example.test')
        (repo / 'file').write_text('base')
        git('add','file'); git('commit','-qm','base'); base = git('rev-parse','HEAD')
        (repo / 'file').write_text('candidate')
        git('commit','-qam','candidate'); sha = git('rev-parse','HEAD')
        project = {'id':'one','base_branch':'main','source':{'owner':pwd.getpwuid(os.getuid()).pw_name,'path':str(repo)},
                   'checks':[{'name':'unit','command':'test','required':True}], 'roles':{'dev':{'checks':[]}}}
        self.conn.execute("UPDATE jobs SET state='ready_for_review', base_branch='main',base_commit=?,candidate_commit=?,attempt_seq=2,finished_at=10 WHERE id='job'", (base,sha))
        for seq, phase in ((1,'worker'),(2,'validate')):
            aid = f'job-a{seq}'; name = f'proctor-job-{seq}-{phase}-r0'
            kind = 'initial' if phase == 'worker' else 'validate-r0'
            self.conn.execute('INSERT INTO attempts(id,job_id,seq,round,kind,container,started_at,ended_at,status,exit_code) VALUES (?,?,?,?,?,?,?,?,?,?)', (aid,'job',seq,0,kind,name,seq,seq + 0.5,'ok',0))
            self.conn.execute('INSERT INTO detached_launches VALUES (?,?,?,0)',(aid,'daemon',str(seq)*64))
        self.conn.execute("INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) VALUES ('job','validate-r0','unit','test',1,?,0,'pass',1)",(sha,))
        payload = {'job_id':'job','project':'one'}
        result = {'merged':True,'base_after':sha,'project':'one','base_branch':'main','candidate_commit':sha}
        self.conn.execute("INSERT INTO requests(kind,job_id,payload,status,created_at,result) VALUES ('merge','job',?,'done',1,?)",(json.dumps(payload),json.dumps(result)))
        self.conn.execute("INSERT INTO requests(kind,job_id,payload,status,created_at,result) VALUES ('publish','job',?,'done',1,'{}')", ('private-payload-' + 'x' * 150000,))
        self.conn.execute("INSERT INTO tokens(hash,job_id,attempt_id,created_at,revoked) VALUES ('private-token-hash','job','job-a1',1,1)")
        with orch.Store('one').locked() as st:
            st['handled']['job'] = {'outcome':'merged','base_after':sha}
        with mock.patch.object(common,'load_project',return_value=project):
            for bad, restore in (
                ("UPDATE attempts SET status='lost' WHERE seq=1", "UPDATE attempts SET status='ok' WHERE seq=1"),
                ("UPDATE attempts SET exit_code=NULL WHERE seq=2", "UPDATE attempts SET exit_code=0 WHERE seq=2"),
                ("UPDATE detached_launches SET retiring=1 WHERE attempt_id='job-a1'", "UPDATE detached_launches SET retiring=0 WHERE attempt_id='job-a1'"),
                ("UPDATE checks SET exit_code=1", "UPDATE checks SET exit_code=0"),
                ("UPDATE requests SET status='pending'", "UPDATE requests SET status='done'"),
                ("UPDATE jobs SET phase_container='active'", "UPDATE jobs SET phase_container=NULL"),
                ("UPDATE attempts SET kind='repair' WHERE seq=1", "UPDATE attempts SET kind='initial' WHERE seq=1"),
                ("UPDATE attempts SET round=1 WHERE seq=1", "UPDATE attempts SET round=0 WHERE seq=1"),
                ("UPDATE attempts SET ended_at=5 WHERE seq=1", "UPDATE attempts SET ended_at=1.5 WHERE seq=1"),
                ("UPDATE attempts SET container=CASE seq WHEN 1 THEN 'proctor-job-1-validate-r0' ELSE 'proctor-job-2-worker-r0' END, kind=CASE seq WHEN 1 THEN 'validate-r0' ELSE 'initial' END", "UPDATE attempts SET container=CASE seq WHEN 1 THEN 'proctor-job-1-worker-r0' ELSE 'proctor-job-2-validate-r0' END, kind=CASE seq WHEN 1 THEN 'initial' ELSE 'validate-r0' END"),
                ("UPDATE jobs SET finished_at=0", "UPDATE jobs SET finished_at=10"),
                ("INSERT INTO requests(kind,job_id,payload,status,created_at,result) VALUES ('merge','job','{}','done',1,'{}')", "DELETE FROM requests WHERE kind='merge' AND payload='{}'"),
            ):
                with self.subTest(bad=bad):
                    self.conn.execute(bad)
                    result = capacity_release.sweep(self.conn, settings)
                    if result:
                        self.conn.execute('DELETE FROM workflow_disk_releases')
                    self.conn.execute(restore)
                    self.assertEqual(result, set())
            self.assertEqual(capacity_release.sweep(self.conn, settings), {'job'})
        evidence = self.conn.execute('SELECT evidence FROM workflow_disk_releases').fetchone()[0]
        self.assertLess(len(evidence), 20000)
        self.assertNotIn('private-payload', evidence)
        self.assertNotIn('private-token-hash', evidence)
        with mock.patch('proctor.dependency_proof._git', side_effect=AssertionError('offline validation must not call git')):
            self.assertEqual(capacity_release.validate_releases(self.conn), {'job'})
        self.conn.execute("UPDATE attempts SET exit_code=1 WHERE seq=1")
        with self.assertRaises(disk_capacity.CapacityError):
            capacity_release.validate_releases(self.conn)
