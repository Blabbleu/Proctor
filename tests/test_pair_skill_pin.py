"""Pinned lab pair admission and offline evidence regressions."""
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_pair_proof
from proctor import common, db, lab_sync, orch, skill_pin, workflow
from proctor.pair_proof import PairProof
from proctor.running_pair import RunningPairSupervisor

ROOT = Path(__file__).resolve().parents[1]


class PinnedPairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.core = Path(tmp.name) / 'core'
        shutil.copytree(ROOT / 'skills', self.core)
        patch = mock.patch.object(skill_pin, 'CORE_ROOT', self.core)
        patch.start()
        self.addCleanup(patch.stop)
        self.pin = hashlib.sha256((self.core / 'manifest.json').read_bytes()).hexdigest()
        original = orch.cmd_submit
        def pinned(ns, conn, **kwargs):
            ns.workflow_definition['skill_manifest_sha256'] = self.pin
            digest = workflow.definition_hash(ns.workflow_definition)
            ns.workflow_key = workflow.node_key(digest, ns.workflow_node)
            if 'lab_pin' in kwargs:
                kwargs['lab_pin']['digest'] = digest
            return original(ns, conn, **kwargs)
        with mock.patch.object(orch, 'cmd_submit', side_effect=pinned):
            test_pair_proof.PairProofTests.setUp(self)

    def proof_result(self):
        with self.proof.locked():
            self.conn.execute('BEGIN IMMEDIATE')
            try:
                rows = tuple(db.job(self.conn, jid) for jid in self.ids)
                return self.proof(self.conn, self.settings, rows)
            finally:
                self.conn.execute('ROLLBACK')

    def test_real_pinned_pair_and_proof_reject_meta_and_bundle_drift(self):
        self.assertTrue(self.proof_result())
        for jid in self.ids:
            row = db.job(self.conn, jid)
            meta = json.loads(row['meta'])
            self.assertEqual(meta['workflow_skill_manifest_sha256'], self.pin)
            for value in (None, 'f' * 64):
                bad = dict(meta)
                if value is None:
                    bad.pop('workflow_skill_manifest_sha256')
                else:
                    bad['workflow_skill_manifest_sha256'] = value
                self.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (json.dumps(bad), jid))
                self.assertFalse(self.proof_result())
            self.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (json.dumps(meta), jid))
        ref = self.core / 'proctor/references/public-interfaces.md'
        ref.write_text(ref.read_text() + 'drift')
        self.assertFalse(self.proof_result())

    def test_pair_proof_rejects_duplicate_metadata_and_receipt(self):
        row = db.job(self.conn, self.ids[0])
        original = row["meta"]
        bad = original.replace("{", "{\"workflow_skill_manifest_sha256\": \"" + "f" * 64 + "\", ", 1)
        self.conn.execute("UPDATE jobs SET meta=? WHERE id=?", (bad, row["id"]))
        self.assertFalse(self.proof_result())
        self.conn.execute("UPDATE jobs SET meta=? WHERE id=?", (original, row["id"]))
        self.assertTrue(self.proof_result())
        self.conn.execute("CREATE TEMP TABLE workflow_accounting_receipts AS SELECT * FROM main.workflow_accounting_receipts")
        self.conn.execute("INSERT INTO temp.workflow_accounting_receipts SELECT * FROM main.workflow_accounting_receipts WHERE job=?", (row["id"],))
        self.assertFalse(self.proof_result())

    def test_definition_cannot_lose_pin_after_proof_construction(self):
        self.proof.definition.pop('skill_manifest_sha256')
        self.assertFalse(self.proof.verify_environment())

    def test_reconstructed_running_pair_holds_on_pin_and_bundle_drift(self):
        identities = {k: dict(v) for k, v in self.sup.identities.items()}
        def runner():
            proof = PairProof(self.definition, common.load_project('example'), self.base, self.ids)
            obj = RunningPairSupervisor(self.conn, self.side, self.sup.root, identities,
                                        common.load_project, self.ids, proof)
            obj.settings = self.settings
            obj.startup_inventory = lambda known: set()
            self.assertTrue(obj.startup_reconcile())
            return obj
        first = runner()
        first.tick()
        self.assertEqual([db.job(self.conn, jid)['state'] for jid in self.ids], ['preparing', 'preparing'])
        xfer = Path(self.tmp.name) / 'xfer'; xfer.mkdir(mode=0o700)
        source = self.source.stat(); gitdir = (self.source / '.git').stat()
        source_identity = {'path': str(self.source), 'dev': source.st_dev, 'ino': source.st_ino,
                           'common_dir': str(self.source / '.git'), 'common_dev': gitdir.st_dev,
                           'common_ino': gitdir.st_ino, 'xfer': str(xfer)}
        for jid in self.ids:
            lab_sync.dispatch_sync(self.conn, jid, identities=identities,
                                   source_identity=source_identity, project_loader=common.load_project)
        no_pin = dict(self.definition); no_pin.pop('skill_manifest_sha256')
        other_proof = PairProof(no_pin, common.load_project('example'), self.base, self.ids)
        unpinned = RunningPairSupervisor(self.conn, self.side, self.sup.root, identities,
                                         common.load_project, self.ids, other_proof)
        unpinned.settings = self.settings
        self.assertFalse(unpinned._same_run(unpinned._record(), other_proof))
        row = db.job(self.conn, self.ids[0]); meta = json.loads(row['meta'])
        for value in (None, 'f' * 64):
            bad = dict(meta)
            if value is None: bad.pop('workflow_skill_manifest_sha256')
            else: bad['workflow_skill_manifest_sha256'] = value
            self.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (json.dumps(bad), row['id']))
            restarted = runner()
            with restarted.verify_pair.locked():
                self.assertFalse(restarted._verified_rows(restarted.verify_pair, json.loads(restarted._record()[1])))
            with mock.patch.object(restarted, 'advance') as advance:
                restarted.tick(); advance.assert_not_called()
            self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0], 0)
        self.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (json.dumps(meta), row['id']))
        original = self.conn.execute("SELECT meta FROM jobs WHERE id=?", (row["id"],)).fetchone()[0]
        bad = original.replace("{", "{\"workflow_skill_manifest_sha256\": \"" + "f" * 64 + "\", ", 1)
        self.conn.execute("UPDATE jobs SET meta=? WHERE id=?", (bad, row["id"]))
        restarted = runner()
        with restarted.verify_pair.locked():
            self.assertFalse(restarted._verified_rows(restarted.verify_pair, json.loads(restarted._record()[1])))
        self.conn.execute("UPDATE jobs SET meta=? WHERE id=?", (original, row["id"]))
        self.conn.execute("SAVEPOINT extra_job")
        cols = [r[1] for r in self.conn.execute("PRAGMA table_info(jobs)")]
        values = ["id || \"-duplicate\"" if c == "id" else c for c in cols]
        self.conn.execute("INSERT INTO jobs SELECT " + ",".join(values) + " FROM jobs WHERE id=?", (row["id"],))
        restarted = runner()
        with restarted.verify_pair.locked():
            self.assertFalse(restarted._verified_rows(restarted.verify_pair, json.loads(restarted._record()[1])))
        self.conn.execute("ROLLBACK TO extra_job"); self.conn.execute("RELEASE extra_job")
        self.conn.execute("SAVEPOINT bad_receipt")
        self.conn.execute("UPDATE workflow_accounting_receipts SET nonce=\"bad\" WHERE job=?", (row["id"],))
        restarted = runner()
        with restarted.verify_pair.locked():
            self.assertFalse(restarted._verified_rows(restarted.verify_pair, json.loads(restarted._record()[1])))
        self.conn.execute("ROLLBACK TO bad_receipt"); self.conn.execute("RELEASE bad_receipt")
        self.conn.execute("CREATE TEMP TABLE workflow_accounting_receipts AS SELECT * FROM main.workflow_accounting_receipts")
        self.conn.execute("INSERT INTO temp.workflow_accounting_receipts SELECT * FROM main.workflow_accounting_receipts WHERE job=?", (row["id"],))
        restarted = runner()
        with restarted.verify_pair.locked():
            self.assertFalse(restarted._verified_rows(restarted.verify_pair, json.loads(restarted._record()[1])))
        with mock.patch.object(restarted, "advance") as advance:
            restarted.tick(); advance.assert_not_called()
        ref = self.core / 'proctor/references/public-interfaces.md'
        ref.write_text(ref.read_text() + 'drift')
        restarted = runner()
        self.assertFalse(restarted._same_run(restarted._record(), restarted.verify_pair))
        with mock.patch.object(restarted, 'advance') as advance:
            restarted.tick(); advance.assert_not_called()
        self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0], 0)


class TransactionRecheckTests(unittest.TestCase):
    def exercise_drift(self, kind, pinned=True):
        expect_pinned = pinned
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        core = Path(tmp.name) / 'core'; shutil.copytree(ROOT / 'skills', core)
        pin = hashlib.sha256((core / 'manifest.json').read_bytes()).hexdigest()
        real_cmd = orch.cmd_submit
        real_submit = orch.submit_as_orchestrator
        observed = []
        def submit(*args, **kwargs):
            before = kwargs.get('before_insert')
            if before is not None and self.conn.execute('SELECT 1 FROM jobs LIMIT 1').fetchone():
                def inject():
                    observed.append(self.conn.in_transaction)
                    row = self.conn.execute('SELECT id,meta FROM jobs').fetchone()
                    first_meta = json.loads(row['meta'])
                    self.assertEqual('workflow_skill_manifest_sha256' in first_meta, expect_pinned)
                    if expect_pinned:
                        self.assertEqual(first_meta['workflow_skill_manifest_sha256'], pin)
                    if kind in ('meta', 'mismatch'):
                        meta = json.loads(row['meta'])
                        if kind == 'meta': meta.pop('workflow_skill_manifest_sha256')
                        else: meta['workflow_skill_manifest_sha256'] = 'f' * 64
                        self.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (json.dumps(meta), row['id']))
                    elif kind == 'receipt':
                        self.conn.execute('DELETE FROM workflow_accounting_receipts WHERE job=?', (row['id'],))
                    else:
                        ref = core / 'proctor/references/public-interfaces.md'
                        ref.write_text(ref.read_text() + 'drift')
                    before()
                kwargs['before_insert'] = inject
            return real_submit(*args, **kwargs)
        def submit_with_identity(ns, conn, **kwargs):
            if pinned: ns.workflow_definition['skill_manifest_sha256'] = pin
            digest = workflow.definition_hash(ns.workflow_definition)
            ns.workflow_key = workflow.node_key(digest, ns.workflow_node)
            if 'lab_pin' in kwargs: kwargs['lab_pin']['digest'] = digest
            return real_cmd(ns, conn, **kwargs)
        with mock.patch.object(skill_pin, 'CORE_ROOT', core), mock.patch.object(orch, 'cmd_submit', side_effect=submit_with_identity), mock.patch.object(orch, 'submit_as_orchestrator', side_effect=submit):
            with self.assertRaises(orch.OrchError):
                test_pair_proof.PairProofTests.setUp(self)
        self.assertEqual(observed, [True])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 1)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM workflow_accounting_receipts').fetchone()[0], 1)
        self.assertEqual(len(self.store.snapshot(init=False)['submitted']), 1)
        self.assertFalse(self.conn.in_transaction)

    def test_metadata_drift_in_insertion_transaction(self):
        self.exercise_drift('meta')

    def test_mismatched_metadata_in_insertion_transaction(self):
        self.exercise_drift('mismatch')

    def test_receipt_drift_in_insertion_transaction(self):
        self.exercise_drift('receipt')

    def test_unpinned_receipt_drift_in_insertion_transaction(self):
        self.exercise_drift('receipt', pinned=False)

    def test_bundle_drift_in_insertion_transaction(self):
        self.exercise_drift('bundle')


class OperatorPolicyTests(unittest.TestCase):
    def test_skill_pin_does_not_authorize_bad_operator_policy(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        core = Path(tmp.name) / 'core'; shutil.copytree(ROOT / 'skills', core)
        digest = hashlib.sha256((core / 'manifest.json').read_bytes()).hexdigest()
        real_cmd = orch.cmd_submit
        def pinned(ns, conn, **kwargs):
            ns.workflow_definition['skill_manifest_sha256'] = digest
            key_hash = workflow.definition_hash(ns.workflow_definition)
            ns.workflow_key = workflow.node_key(key_hash, ns.workflow_node)
            if 'lab_pin' in kwargs:
                kwargs['lab_pin']['digest'] = key_hash
                kwargs['lab_pin']['project_sha256'] = '0' * 64
            return real_cmd(ns, conn, **kwargs)
        with mock.patch.object(skill_pin, 'CORE_ROOT', core), mock.patch.object(orch, 'cmd_submit', side_effect=pinned):
            with self.assertRaisesRegex(orch.OrchError, 'effective project policy changed'):
                test_pair_proof.PairProofTests.setUp(self)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 1)


class OperatorSnapshotTests(unittest.TestCase):
    def test_caller_mutation_cannot_change_in_transaction_snapshot(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        core = Path(tmp.name) / 'core'; shutil.copytree(ROOT / 'skills', core)
        digest = hashlib.sha256((core / 'manifest.json').read_bytes()).hexdigest()
        real_cmd, real_submit = orch.cmd_submit, orch.submit_as_orchestrator
        current = {}
        seen = []
        def submit(*args, **kwargs):
            callback = kwargs.get('before_insert')
            if callback is not None and current.get('operator') is not None:
                def mutate_caller():
                    self.assertTrue(self.conn.in_transaction)
                    definition, operator = current['definition'], current['operator']
                    saved_definition, saved_operator = dict(definition), dict(operator)
                    try:
                        definition.pop('skill_manifest_sha256')
                        operator.clear()
                        callback()
                        seen.append(True)
                    finally:
                        definition.clear(); definition.update(saved_definition)
                        operator.clear(); operator.update(saved_operator)
                kwargs['before_insert'] = mutate_caller
            return real_submit(*args, **kwargs)
        def pinned(ns, conn, **kwargs):
            ns.workflow_definition['skill_manifest_sha256'] = digest
            key_hash = workflow.definition_hash(ns.workflow_definition)
            ns.workflow_key = workflow.node_key(key_hash, ns.workflow_node)
            operator = kwargs.get('lab_pin')
            if operator is not None: operator['digest'] = key_hash
            current.update(definition=ns.workflow_definition, operator=operator)
            return real_cmd(ns, conn, **kwargs)
        with mock.patch.object(skill_pin, 'CORE_ROOT', core), mock.patch.object(orch, 'cmd_submit', side_effect=pinned), mock.patch.object(orch, 'submit_as_orchestrator', side_effect=submit):
            test_pair_proof.PairProofTests.setUp(self)
        self.assertEqual(seen, [True])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 2)
