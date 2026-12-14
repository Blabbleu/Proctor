"""Offline rotation/reversal rehearsal; all ledger history here is synthetic."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_project_update as fixture
import test_update_skill_bundle as bundle_fixture
from proctor import capacity_release, common, disk_capacity, project_update as update, workflow
from proctor.release import release_id


class Rotation(unittest.TestCase):
    # Reuse fixture builders only, not their inherited test methods.
    setUp = fixture.Update.setUp
    add_history = bundle_fixture.BundleUpgrade.add_history

    def test_rotation_reversal_after_writes(self):
        bundle = self.current.parent / 'skills'
        shutil.copytree(fixture.ROOT / 'skills', bundle)
        old_pin = self.add_history()
        self.conn.execute('PRAGMA synchronous=FULL')
        policy = {'enabled': True, 'isolated_lab': True, 'worker_gib': 3,
                  'validation_gib': 2, 'integration_gib': 1}
        settings = {'workflow_disk_capacity': policy}
        with (self.etc / 'settings.toml').open('a') as f:
            f.write('\n[workflow_disk_capacity]\nenabled=true\nisolated_lab=true\nworker_gib=3\nvalidation_gib=2\nintegration_gib=1\n')
        old, new = release_id(self.current), release_id(self.next)
        backups = self.root / 'backups'
        services = mock.Mock()
        services.healthy.return_value = True
        state = self.state / 'orch/alpha/state.json'
        decision = state.with_name('decisions.md')
        local_note = self.root / 'local-notes.md'
        local_note.write_text('local learning, not release payload\n')
        project_note = self.etc / 'projects/alpha/notes.md'
        project_note.write_text('project learning, not release payload\n')
        def plan(candidate, digest):
            return update.plan(self.current, candidate, self.etc, self.state, digest, backups)
        def activate(candidate, source, target):
            return update.activate(self.current, candidate, self.etc, self.state, source, target, backups, services)
        def finish(job, key, nonce):
            self.conn.execute("UPDATE jobs SET state='cancelled',finished_at=created_at+1 WHERE id=?", (job,))
            data = json.loads(state.read_text())
            data['handled'][job] = {'outcome': 'cancelled'}
            state.write_text(json.dumps(data))
            self.conn.execute('BEGIN IMMEDIATE')
            disk_capacity.reserve(self.conn, settings, 'alpha', key, nonce, job)
            self.conn.execute('COMMIT')
            self.assertEqual(capacity_release.sweep(self.conn, settings), {job})
        def snapshot():
            tables = [r[0] for r in self.conn.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            return {t: sorted(self.conn.execute('SELECT * FROM "' + t + '"').fetchall(), key=repr) for t in tables}
        with mock.patch.object(common, 'STATE', self.state), mock.patch.object(disk_capacity, 'available_bytes', return_value=40 * disk_capacity.GIB), mock.patch.object(update, 'storage_preflight', return_value={'sufficient': True}):
            self.conn.execute("UPDATE jobs SET state='implementing' WHERE id='pinned'")
            self.assertEqual(plan(self.next, new)['status'], 'busy')
            with self.assertRaisesRegex(ValueError, 'busy'):
                activate(self.next, old, new)
            services.stop.assert_not_called()
            self.assertEqual(release_id(self.current), old)
            finish('pinned', workflow.node_key('1'*64, 'one'), 'a'*64)
            ref = bundle / 'proctor/references/public-interfaces.md'
            ref.write_bytes(ref.read_bytes() + b'\nOffline rotation fixture.\n')
            manifest = bundle / 'manifest.json'
            data = json.loads(manifest.read_bytes())
            data['version'] = '2.0.0'
            data['files']['proctor/references/public-interfaces.md'] = hashlib.sha256(ref.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(data, indent=2) + '\n')
            new_pin = hashlib.sha256(manifest.read_bytes()).hexdigest()
            self.assertNotEqual(old_pin, new_pin)
            report = plan(self.next, new)
            self.assertEqual(report['status'], 'compatible')
            self.assertTrue(report['skill_bundle']['verified'])
            self.assertIn(old_pin, report['skill_bundle']['historical_pins'])
            before = snapshot()
            result = activate(self.next, old, new)
            self.assertEqual(result['status'], 'updated')
            self.assertEqual(snapshot(), before)
            self.assertEqual(plan(self.next, new)['status'], 'current')
            self.assertEqual(activate(self.next, old, new)['status'], 'current')
            self.add_history('current', new_pin)
            decision.write_text('post-switch planner decision\n')
            self.conn.execute("INSERT INTO events(kind,ts,msg) VALUES ('after',2,'post-switch event')")
            finish('current', workflow.node_key('2'*64, 'two'), 'b'*64)
            previous = Path(result['previous'])
            report = plan(previous, old)
            self.assertEqual(report['status'], 'compatible')
            self.assertEqual(report['skill_bundle']['pins'], [])
            self.assertEqual(report['skill_bundle']['historical_pins'], sorted([old_pin, new_pin]))
            saved_ref = ref.read_bytes()
            ref.write_bytes(saved_ref + b'drift')
            self.assertEqual(plan(previous, old)['status'], 'deferred')
            with self.assertRaisesRegex(ValueError, 'deferred'):
                activate(previous, new, old)
            ref.write_bytes(saved_ref)
            saved_manifest = manifest.read_bytes()
            manifest.unlink()
            self.assertEqual(plan(previous, old)['status'], 'deferred')
            with self.assertRaisesRegex(ValueError, 'deferred'):
                activate(previous, new, old)
            manifest.write_bytes(saved_manifest)
            after = snapshot()
            planner = state.read_bytes()
            activate(previous, new, old)
            self.assertEqual(release_id(self.current), old)
            self.assertEqual(snapshot(), after)  # No DB restore; includes post-switch job and release proof.
            self.assertEqual(state.read_bytes(), planner)
            self.assertEqual(decision.read_text(), 'post-switch planner decision\n')
            self.assertEqual(local_note.read_text(), 'local learning, not release payload\n')
            self.assertEqual(project_note.read_text(), 'project learning, not release payload\n')
            self.assertEqual(self.conn.execute('PRAGMA integrity_check').fetchone(), ('ok',))

        # The example has its own ledger. Run the actual script against the reversed
        # package, and independently prove its failing scenario fails first.
        live = self.current.parent
        shutil.copytree(fixture.ROOT / 'examples', live / 'examples')
        shutil.copytree(fixture.ROOT / 'runner/mock', live / 'runner/mock')
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(self.root), 'TMPDIR': str(self.root),
               'PROCTOR_ETC': str(self.etc), 'PROCTOR_STATE': str(self.state)}
        script = live / 'examples/first_run.py'
        bad = "import runpy,tempfile; from pathlib import Path; m=runpy.run_path(%r); t=tempfile.TemporaryDirectory(); m['run_fixture'](Path(t.name),'bad')" % str(script)
        child = subprocess.run([sys.executable, '-IB', '-c', bad], env=env, text=True, capture_output=True, timeout=60)
        self.assertNotEqual(child.returncode, 0)
        self.assertIn('validation still failing', child.stderr)
        receipt = self.root / 'checked-receipt.json'
        child = subprocess.run([sys.executable, '-IB', str(script), '--receipt', str(receipt)], env=env, text=True, capture_output=True, timeout=60)
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertEqual(json.loads(child.stdout), json.loads(receipt.read_bytes()))
        self.assertTrue(json.loads(child.stdout)['passed'])
        self.assertEqual(snapshot(), after)  # checked example used a separate fixture ledger


if __name__ == '__main__':
    unittest.main()
