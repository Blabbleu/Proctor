"""Prove paired lab admission against isolated real workflow evidence."""
import hashlib
import copy
import time
import argparse
import contextlib
import io
import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from proctor import common, db, disk_capacity, orch, private_git_lab, workflow
from proctor.pair_proof import PairProof
from proctor.paired_lab import PairedLabSupervisor

ROOT = Path(__file__).resolve().parents[1]
POLICY = {'enabled': True, 'isolated_lab': True, 'worker_gib': 3, 'validation_gib': 2, 'integration_gib': 1}


class StoreLockIntegrationTests(unittest.TestCase):
    def test_readonly_is_bounded_and_never_writes_and_durable_still_writes(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(common, 'STATE', Path(td)):
            store = orch.Store('example')
            with self.assertRaises(orch.OrchError):
                with store.locked(readonly=True):
                    pass
            self.assertFalse(store.dir.exists())
            with store.locked(durable=True) as st:
                st['submitted'].append({'job': 'old', 'ts': 1})
                st['workflow_pending'] = {'sentinel': True}
            before = store.path('state.json').read_bytes()
            with store.locked(readonly=True) as st:
                self.assertTrue(store._held)
                self.assertEqual(st['submitted'][0]['job'], 'old')
                with self.assertRaises(RuntimeError):
                    with store.locked(readonly=True):
                        pass
                st['submitted'].clear()
            self.assertFalse(store._held)
            self.assertEqual(before, store.path('state.json').read_bytes())
            store.path('state.json').unlink()
            store.path('state.json').symlink_to('/etc/passwd')
            with self.assertRaises((orch.OrchError, disk_capacity.CapacityError)):
                with store.locked(readonly=True):
                    pass
            self.assertFalse(store._held)

    def test_readonly_rejects_uninitialized_state(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(common, 'STATE', Path(td)):
            store = orch.Store('example')
            store.ensure()
            store.path('state.json').write_text(json.dumps(orch.DEFAULT_STATE))
            with self.assertRaises(orch.OrchError):
                with store.locked(readonly=True):
                    pass
            self.assertFalse(store._held)


class PairProofTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.state = root / 'state'
        (self.state / 'db').mkdir(parents=True)
        etc = root / 'etc'
        shutil.copytree(ROOT / 'config', etc)
        project_file = etc / 'projects/example/project.toml'
        self.project_file = project_file
        self.source = root / 'repo'
        self.source.mkdir()
        project_file.write_text(project_file.read_text().replace('enabled = false', 'enabled = true')
                                .replace('/srv/projects/example', str(self.source))
                                + '\nday_gap_hours = 0\n[roles.left]\nbrief = "orchestrator.md"\npaths = ["left.txt"]\n[roles.right]\nbrief = "orchestrator.md"\npaths = ["right.txt"]\n')
        def git(*args):
            return subprocess.check_output(['git', '-C', str(self.source), *args], text=True).strip()
        git('init', '-q', '-b', 'main')
        git('config', 'user.name', 'Test')
        git('config', 'user.email', 'test@example.invalid')
        (self.source / 'left.txt').write_text('left')
        (self.source / 'right.txt').write_text('right')
        git('add', '.')
        git('commit', '-qm', 'base')
        self.base = git('rev-parse', 'HEAD')
        # Supervisor and db import STATE by value; keep disk checks and any
        # job paths in this fixture, not the host's installed state directory.
        self.patchers = [mock.patch.object(common, 'STATE', self.state), mock.patch.object(common, 'ETC', etc),
                         mock.patch('proctor.supervisor.STATE', self.state), mock.patch.object(db, 'STATE', self.state)]
        for p in self.patchers:
            p.start()
            self.addCleanup(p.stop)
        self.conn = sqlite3.connect(self.state / 'db/proctor.db', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        # Schema bootstrap is disposable; restore durable mode before admission.
        self.conn.execute('PRAGMA synchronous=OFF')
        db.init(self.conn)
        self.conn.execute('PRAGMA synchronous=FULL')
        self.addCleanup(self.conn.close)
        self.project = common.load_project('example')
        self.settings = common.load_settings()
        self.settings['workflow_disk_capacity'] = POLICY
        self.settings.setdefault('runner', {})['min_free_disk_gb'] = 0
        self.definition = {'project': 'example', 'nodes': [
            {'id': role, 'role': role, 'title': role.title(), 'goal': 'Implement this scoped change', 'accept': ['Scoped tests must pass'], 'depends_on': []}
            for role in ('left', 'right')]}
        self.store = orch.Store('example')
        # First admission uses ordinary serial gates; only the second is
        # authorized by an explicit operator pin. Disk availability is the
        # sole synthetic external observation (tmpfs is intentionally small).
        info = self.source.stat()
        pin = {'digest': workflow.definition_hash(self.definition), 'nodes': ['left', 'right'],
               'source': str(self.source), 'source_identity': [info.st_dev, info.st_ino], 'base': self.base,
               'project_sha256': hashlib.sha256(json.dumps(self.project, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}
        with mock.patch.object(orch, 'load_settings', return_value=self.settings), mock.patch.object(disk_capacity, 'available_bytes', return_value=100 * disk_capacity.GIB):
            outputs = []
            for node in self.definition['nodes']:
                ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'], role=node['role'], harness='mock', model=None, mock='good', force=False, json=True, workflow_definition=self.definition, workflow_node=node['id'], workflow_key=workflow.node_key(workflow.definition_hash(self.definition), node['id']))
                if outputs:
                    with self.assertRaisesRegex(orch.OrchError, 'one active job'):
                        orch.cmd_submit(ns, self.conn)
                    self.assertNotIn('workflow_pending', self.store.snapshot(init=False))
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    orch.cmd_submit(ns, self.conn, **({'lab_pin': pin} if outputs else {}))
                outputs.append(json.loads(out.getvalue()))
        self.ids = tuple(r['id'] for r in self.conn.execute('SELECT id FROM jobs ORDER BY created_at, id'))
        self.assertEqual(len(self.ids), 2)
        self.assertEqual([tuple(r) for r in self.conn.execute('SELECT base_branch,base_commit FROM jobs')], [(None, None), (None, None)])
        self.side = sqlite3.connect(root / 'side.sqlite', isolation_level=None)
        self.side.execute('PRAGMA synchronous=OFF')
        private_git_lab.init_ledger(self.side)
        self.side.execute('PRAGMA synchronous=FULL')
        self.addCleanup(self.side.close)
        store_root = root / 'private'
        store_root.mkdir(mode=0o700)
        identities = {jid: {'job': jid, 'project': 'example', 'source': str(self.source), 'base': self.base, 'branch': 'main'} for jid in self.ids}
        self.proof = PairProof(self.definition, self.project, self.base, self.ids)
        self.sup = PairedLabSupervisor(self.conn, self.side, store_root, identities, common.load_project, self.ids, self.proof)
        self.sup.startup_inventory = lambda known: set()
        self.sup.startup_reconcile()
        self.load_patches = [mock.patch('proctor.supervisor.load_settings', return_value=self.settings)]
        for p in self.load_patches:
            p.start()
            self.addCleanup(p.stop)

    def test_rejects_registry_policy_drift(self):
        text = self.project_file.read_text()
        self.project_file.write_text(text.replace('paths = ["left.txt"]', 'paths = ["right.txt"]'))
        self.sup.tick()
        self.assertEqual([r[0] for r in self.conn.execute('SELECT state FROM jobs')], ['queued', 'queued'])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM requests').fetchone()[0], 0)

    def test_rejects_source_directory_replacement_at_same_path(self):
        replacement = self.source.with_name('replacement')
        shutil.copytree(self.source, replacement, symlinks=True)
        self.source.rename(self.source.with_name('old-repo'))
        replacement.rename(self.source)
        self.sup.tick()
        self.assertEqual([r[0] for r in self.conn.execute('SELECT state FROM jobs')], ['queued', 'queued'])

    def test_rejects_git_common_directory_replacement(self):
        dotgit = self.source / '.git'
        shutil.copytree(dotgit, self.source / '.git-copy', symlinks=True)
        dotgit.rename(self.source / '.git-old')
        (self.source / '.git-copy').rename(dotgit)
        self.sup.tick()
        self.assertEqual([r[0] for r in self.conn.execute('SELECT state FROM jobs')], ['queued', 'queued'])

    def test_rejects_arbitrary_callback(self):
        args = (self.conn, self.side, self.sup.root, {k: dict(v) for k, v in self.sup.identities.items()}, common.load_project, self.ids)
        with self.assertRaises(ValueError):
            PairedLabSupervisor(*args, lambda *args: True)

    def test_command_jobs_pass_real_proof_under_lock_without_state_write(self):
        before = self.store.path('state.json').read_bytes()
        stat_before = self.store.path('state.json').stat()
        original = PairProof.__call__
        observed = []
        def check(proof, conn, settings, rows):
            observed.append((proof.store._held, conn.in_transaction))
            return original(proof, conn, settings, rows)
        with mock.patch.object(PairProof, '__call__', check):
            self.sup.tick()
        self.assertEqual(observed, [(True, True)])
        self.assertEqual([r[0] for r in self.conn.execute('SELECT state FROM jobs ORDER BY created_at,id')], ['preparing', 'preparing'])
        self.assertEqual(self.conn.execute("SELECT count(*) FROM requests WHERE kind='sync'").fetchone()[0], 2)
        self.assertEqual(self.store.path('state.json').read_bytes(), before)
        stat_after = self.store.path('state.json').stat()
        self.assertEqual((stat_before.st_ino, stat_before.st_mtime_ns), (stat_after.st_ino, stat_after.st_mtime_ns))

    def test_tampering_and_missing_evidence_fail_closed(self):
        saved_state = self.store.path('state.json').read_text()
        saved_settings = copy.deepcopy(self.settings)
        saved_project = copy.deepcopy(self.proof.project)
        snapshot = sqlite3.connect(':memory:')
        self.addCleanup(snapshot.close)
        self.conn.backup(snapshot)
        def set_state(change):
            state = json.loads(saved_state)
            change(state)
            self.store.path('state.json').write_text(json.dumps(state))
        mutations = {
            'pending': lambda: set_state(lambda s: s.update(workflow_pending={})),
            'missing debit': lambda: set_state(lambda s: s.update(submitted=[])),
            'duplicate debit': lambda: set_state(lambda s: s['submitted'].append(dict(s['submitted'][0]))),
            'missing receipt': lambda: self.conn.execute('DELETE FROM workflow_accounting_receipts WHERE job=?', (self.ids[0],)),
            'old receipt': lambda: self.conn.execute('UPDATE workflow_accounting_receipts SET ts=? WHERE job=?', (time.time() - 49 * 3600, self.ids[0])),
            'missing claim': lambda: self.conn.execute('DELETE FROM workflow_disk_claims WHERE job=?', (self.ids[0],)),
            'disabled policy': lambda: self.settings.pop('workflow_disk_capacity'),
            'scope overlap': lambda: self.proof.project['roles']['right'].update(paths=['left.txt']),
            'job base drift': lambda: self.conn.execute("UPDATE jobs SET base_branch='other' WHERE id=?", (self.ids[0],)),
            'unexpected request': lambda: self.conn.execute("INSERT INTO requests(kind,payload,status,created_at) VALUES ('sync','{}','failed',0)"),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                mutate()
                self.sup.tick()
                self.assertEqual([r[0] for r in self.conn.execute('SELECT state FROM jobs')], ['queued', 'queued'])
                self.assertEqual(self.conn.execute("SELECT count(*) FROM requests WHERE job_id IN (?,?)", self.ids).fetchone()[0], 0)
                snapshot.backup(self.conn)
                self.store.path('state.json').write_text(saved_state)
                self.settings.clear()
                self.settings.update(copy.deepcopy(saved_settings))
                self.proof.project = copy.deepcopy(saved_project)

    def test_completed_error_request_is_not_pending(self):
        self.conn.execute("INSERT INTO requests(kind,payload,status,created_at) VALUES ('sync','{}','error',0)")
        self.sup.tick()
        self.assertEqual([r[0] for r in self.conn.execute('SELECT state FROM jobs')], ['preparing', 'preparing'])

    def test_missing_lock_never_initializes_state(self):
        self.store.path('.lock').unlink()
        before = self.store.path('state.json').read_bytes()
        self.sup.tick()
        self.assertFalse(self.store.path('.lock').exists())
        self.assertEqual(self.store.path('state.json').read_bytes(), before)
        self.assertEqual([r[0] for r in self.conn.execute('SELECT state FROM jobs')], ['queued', 'queued'])

    def test_pair_proof_base_must_match_supervisor_identities(self):
        self.proof.base = '0' * 40
        with mock.patch('proctor.sibling_scope.prove_literal_scopes'), mock.patch('proctor.pair_proof.subprocess.run') as git:
            git.return_value.stdout = (self.proof.base + '\n').encode()
            self.sup.tick()
        self.assertEqual([r[0] for r in self.conn.execute('SELECT state FROM jobs')], ['queued', 'queued'])

    def test_verifier_rejects_stale_row_snapshot(self):
        rows = tuple(self.conn.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone() for jid in self.ids)
        self.conn.execute("UPDATE jobs SET harness='codex' WHERE id=?", (self.ids[0],))
        with self.proof.locked():
            self.conn.execute('BEGIN IMMEDIATE')
            try:
                self.assertFalse(self.proof(self.conn, self.settings, rows))
            finally:
                self.conn.execute('ROLLBACK')

    def test_requires_lock_and_rejects_nonroot_definition(self):
        rows = tuple(self.conn.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone() for jid in self.ids)
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            self.assertFalse(self.proof(self.conn, self.settings, rows))
        finally:
            self.conn.execute('ROLLBACK')
        changed = copy.deepcopy(self.definition)
        changed['nodes'][1]['depends_on'] = [changed['nodes'][0]['id']]
        with self.assertRaises(ValueError):
            PairProof(changed, self.project, self.base, self.ids)
