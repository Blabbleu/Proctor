import hashlib
import json
import time
import unittest
from unittest import mock

import test_project_update as fixture
ROOT = fixture.ROOT
from proctor import project_update as u, workflow, workflow_recovery
from proctor.release import release_id


class BundleUpgrade(unittest.TestCase):
    setUp = fixture.Update.setUp
    def add_history(self, jid='pinned', pin=None):
        workflow_recovery.receipts(self.conn)
        pin = pin or hashlib.sha256((ROOT / 'skills/manifest.json').read_bytes()).hexdigest()
        key = workflow.node_key('1' * 64, 'one') if jid == 'pinned' else workflow.node_key('2'*64,'two')
        nonce = ('a' if jid == 'pinned' else 'b') * 64
        ts = int(time.time())
        meta = {'origin': 'orchestrator', 'workflow_reservation': nonce,
                'workflow_lane': 'main', 'role': 'backend',
                'workflow_skill_manifest_sha256': pin}
        self.conn.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)',
                          (jid,'alpha','title','goal','[]','mock','ready_for_review',key,ts,json.dumps(meta)))
        self.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)',
                          ('alpha',key,jid,ts,'main',workflow_recovery.payload('title','goal',[],'backend'),nonce))
        state = self.state/'orch/alpha/state.json'
        record = json.loads(state.read_text())
        record['submitted'].append({'job':jid,'ts':ts})
        state.write_text(json.dumps(record))
        return pin

    def test_rotation_requires_verified_finality_not_just_cancelled_status(self):
        import shutil
        from pathlib import Path
        from proctor import common, disk_capacity, capacity_release
        bundle = self.current.parent/'skills'
        shutil.copytree(ROOT/'skills', bundle)
        manifest = bundle/'manifest.json'
        original = manifest.read_bytes()
        old_pin = self.add_history()
        key = workflow.node_key('1'*64, 'one')
        settings = {'workflow_disk_capacity': dict(enabled=True, isolated_lab=True,
                    worker_gib=3, validation_gib=2, integration_gib=1)}
        projects = {p: {'id':p} for p in self.projects}
        self.conn.execute('PRAGMA synchronous=FULL')
        self.conn.execute("UPDATE jobs SET state='cancelled',finished_at=created_at+1 WHERE id='pinned'")
        path = self.state/'orch/alpha/state.json'
        state = json.loads(path.read_text())
        state['handled']['pinned'] = {'outcome':'cancelled'}
        path.write_text(json.dumps(state))
        rotated = json.loads(original)
        rotated['version'] = '2.0.0'
        manifest.write_text(json.dumps(rotated))
        new_pin = hashlib.sha256(manifest.read_bytes()).hexdigest()
        self.assertNotEqual(old_pin, new_pin)
        old, new = release_id(self.current), release_id(self.next)
        backups = self.root/'backups'
        def plan():
            return u.plan(self.current,self.next,self.etc,self.state,new,backups)
        with mock.patch.object(common,'STATE',self.state), mock.patch.object(disk_capacity,'available_bytes',return_value=40*disk_capacity.GIB), mock.patch.object(u,'effective',return_value=(projects,settings)), mock.patch.object(u,'storage_preflight',return_value={'sufficient':True}):
            self.assertEqual(plan()['status'], 'deferred')
            self.conn.execute('BEGIN IMMEDIATE')
            disk_capacity.reserve(self.conn,settings,'alpha',key,'a'*64,'pinned')
            self.conn.execute('COMMIT')
            self.assertEqual(capacity_release.sweep(self.conn,settings), {'pinned'})
            self.add_history('current',new_pin)
            self.conn.execute("UPDATE jobs SET state='cancelled',finished_at=created_at+1 WHERE id='current'")
            self.conn.execute('BEGIN IMMEDIATE')
            disk_capacity.reserve(self.conn,settings,'alpha',workflow.node_key('2'*64,'two'),'b'*64,'current')
            self.conn.execute('COMMIT')
            state = json.loads(path.read_text())
            state['handled']['current'] = {'outcome':'cancelled'}
            path.write_text(json.dumps(state))
            self.assertEqual(plan()['status'],'busy')
            self.assertEqual(capacity_release.sweep(self.conn,settings), {'current'})
            report = plan()
            self.assertEqual(report['status'],'compatible')
            self.assertEqual(report['skill_bundle']['pins'],[])
            self.assertEqual(report['skill_bundle']['historical_pins'],sorted([old_pin,new_pin]))
            manifest.unlink()
            self.assertEqual(plan()['status'],'deferred')
            manifest.write_text(json.dumps(rotated))
            services = mock.Mock()
            result = u.activate(self.current,self.next,self.etc,self.state,old,new,backups,services)
            u.activate(self.current,Path(result['previous']),self.etc,self.state,new,old,backups,services)
            self.assertEqual(release_id(self.current),old)
            self.assertIn(old_pin,self.conn.execute("SELECT meta FROM jobs WHERE id='pinned'").fetchone()[0])
            self.conn.execute("UPDATE workflow_disk_releases SET evidence='{}'")
            with self.assertRaises(ValueError):
                plan()

    def test_drift_during_start_keeps_admission_closed(self):
        import shutil
        self.add_history()
        bundle = self.current.parent/'skills'
        shutil.copytree(ROOT/'skills',bundle)
        projects = {p: {'id':p} for p in self.projects}
        services = mock.Mock()
        services.start.side_effect = lambda: (bundle/'manifest.json').unlink()
        with mock.patch.object(u,'effective',return_value=(projects,{})), mock.patch.object(u,'storage_preflight',return_value={'sufficient':True}):
            with self.assertRaisesRegex(ValueError,'before reopening'):
                u.activate(self.current,self.next,self.etc,self.state,release_id(self.current),release_id(self.next),self.root/'backups',services)
        self.assertEqual((self.current/'cli.py').read_bytes(),u.STUB)

    def test_missing_bundle_deferred(self):
        self.add_history()
        projects = {p: {'id':p} for p in self.projects}
        with mock.patch.object(u, 'effective', return_value=(projects, {})), \
             mock.patch.object(u, 'storage_preflight', return_value={'sufficient':True}):
            report = u.plan(self.current,self.next,self.etc,self.state,release_id(self.next),self.root/'backups')
        self.assertEqual(report['status'], 'deferred')

    def test_bundle_valid_drift_and_runtime_binding(self):
        import shutil
        pin = self.add_history()
        bundle = self.current.parent/'skills'
        shutil.copytree(ROOT/'skills', bundle)
        projects = {p: {'id':p} for p in self.projects}
        with mock.patch.object(u, 'effective', return_value=(projects, {})), \
             mock.patch.object(u, 'storage_preflight', return_value={'sufficient':True}):
            def plan():
                return u.plan(self.current,self.next,self.etc,self.state,release_id(self.next),self.root/'backups')
            result = plan()
            self.assertEqual(result['status'], 'compatible')
            self.assertEqual(result['skill_bundle']['pins'], [pin])
            self.assertNotEqual(pin, result['target'])
            ref = bundle/'proctor/SKILL.md'
            ref.write_text(ref.read_text() + 'drift')
            self.assertEqual(plan()['status'], 'deferred')
            shutil.copyfile(ROOT/'skills/proctor/SKILL.md', ref)
            verifier = self.next/'portable_skills.py'
            verifier.write_text(verifier.read_text() + '\n# untrusted verifier\n')
            self.assertEqual(plan()['status'], 'deferred')

    def test_bundle_reverse_and_unpinned_flat_package(self):
        import shutil
        from pathlib import Path
        projects = {p: {'id':p} for p in self.projects}
        with mock.patch.object(u, 'effective', return_value=(projects, {})), \
             mock.patch.object(u, 'storage_preflight', return_value={'sufficient':True}):
            def plan(candidate):
                return u.plan(self.current,candidate,self.etc,self.state,release_id(candidate),self.root/'backups')
            self.assertEqual(plan(self.next)['status'], 'compatible')
            self.add_history()
            shutil.copytree(ROOT/'skills', self.current.parent/'skills')
            services = mock.Mock()
            old, new = release_id(self.current), release_id(self.next)
            result = u.activate(self.current,self.next,self.etc,self.state,old,new,self.root/'backups',services)
            previous = Path(result['previous'])
            self.assertFalse((previous.parent/'skills').exists())
            self.assertEqual(plan(previous)['status'], 'compatible')
            shutil.rmtree(self.current.parent/'skills')
            self.assertEqual(plan(previous)['status'], 'deferred')
            with self.assertRaisesRegex(ValueError, 'deferred'):
                u.activate(self.current,previous,self.etc,self.state,new,old,self.root/'backups',services)
            self.assertEqual(release_id(self.current), new)

    def test_bundle_drift_after_stop_holds_before_exchange(self):
        import shutil
        self.add_history()
        bundle = self.current.parent/'skills'
        shutil.copytree(ROOT/'skills', bundle)
        projects = {p: {'id':p} for p in self.projects}
        services = mock.Mock()
        services.stop.side_effect = lambda: (bundle/'proctor/SKILL.md').unlink()
        with mock.patch.object(u, 'effective', return_value=(projects, {})), \
             mock.patch.object(u, 'storage_preflight', return_value={'sufficient':True}):
            with self.assertRaisesRegex(ValueError, 'before switch'):
                u.activate(self.current,self.next,self.etc,self.state,release_id(self.current),
                           release_id(self.next),self.root/'backups',services)
        self.assertFalse((self.current/'feature.py').exists())
        self.assertEqual((self.current/'cli.py').read_bytes(), u.STUB)
        receipts = list((self.root/'backups').glob('update-*/receipt.json'))
        self.assertEqual(len(receipts), 1)
        self.assertEqual(json.loads(receipts[0].read_text())['status'], 'hold')
        services.start.assert_not_called()
