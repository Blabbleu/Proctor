"""Integrated evidence and quota gate; all records are synthetic offline fixtures."""
import json
import sqlite3
import unittest
from unittest import mock

# Import the module, not its TestCase, so discovery does not inherit its tests.
import test_pair_authority as authority_fixture
from proctor import common, disk_capacity, orch, pair_quota, workflow, workflow_recovery


class PairGateTests(unittest.TestCase):
    def setUp(self):
        self.fixture = authority_fixture.PairAuthorityTests('runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        f = self.fixture
        settings = f.etc / 'settings.toml'
        text = settings.read_text().replace('per_task_usd = 0', 'per_task_usd = 5').replace('per_day_usd = 0', 'per_day_usd = 20').replace('per_month_usd = 0', 'per_month_usd = 30')
        text = text.replace('input = 1, output = 1', 'input = 1, output = 1, cache_read = 1, cache_write = 1').replace('[quota]\nenabled = false', '[quota]\nenabled = true')
        settings.write_text(text)
        self.authority = f.authority()
        self.pin = self.authority.proposal_digest()
        self.conn = f.conn
        self.jobs = ('j0', 'j1')
        self.conn.execute('CREATE TABLE workflow_disk_policy (id INTEGER PRIMARY KEY CHECK (id=1), policy TEXT NOT NULL)')
        self.conn.execute('CREATE TABLE workflow_disk_claims (project TEXT NOT NULL, key TEXT NOT NULL, nonce TEXT NOT NULL, job TEXT NOT NULL UNIQUE, bytes INTEGER NOT NULL CHECK (bytes > 0), PRIMARY KEY(project,key))')
        self.conn.execute('INSERT INTO workflow_disk_policy VALUES (1,?)', (disk_capacity.policy(common.load_settings()),))
        workflow_recovery.receipts(self.conn)
        self.submitted = []
        for idx, node in enumerate(f.definition['nodes']):
            jid = self.jobs[idx]; nonce = str(idx + 1) * 64
            key = workflow.node_key(workflow.definition_hash(f.definition), node['id'])
            meta = json.dumps({'origin':'orchestrator', 'workflow_reservation':nonce, 'workflow_lane':'main', 'role':node['role'], 'workflow_skill_manifest_sha256':f.definition['skill_manifest_sha256']})
            self.conn.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?,?)', (jid,'example',node['title'],node['goal'],json.dumps(node['accept']),'codex','gpt-6.1-terra','queued',key,120,meta))
            self.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', ('example',key,jid,120,'main',workflow_recovery.payload(node['title'],node['goal'],node['accept'],node['role']),nonce))
            self.conn.execute('INSERT INTO workflow_disk_claims VALUES (?,?,?,?,?)', ('example',key,nonce,jid,6*disk_capacity.GIB))
            self.submitted.append({'job':jid, 'ts':120})
        self.conn.execute("INSERT INTO quota(id,ts,util_5h,util_7d,source) VALUES (2,140,.1,.2,'synthetic')")
        self.store = orch.Store('example')

    def gate(self, state, pin=None):
        return self.authority.reserve_queued(self.conn, approved_binding_sha256=self.pin if pin is None else pin, jobs=self.jobs, state=state, now=150)

    def test_reservation_replays_after_reopening(self):
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            self.conn.execute('BEGIN IMMEDIATE')
            first = self.gate(state)
            self.conn.commit()
            self.conn.close()
            self.conn = sqlite3.connect(self.fixture.state_dir / 'db/proctor.db', isolation_level=None)
            self.conn.row_factory = sqlite3.Row
            self.addCleanup(self.conn.close)
            self.conn.execute('BEGIN IMMEDIATE')
            second = self.gate(state)
            self.assertEqual(first, second)
            self.assertEqual(self.conn.execute('SELECT count(*) FROM pair_quota_reservations').fetchone()[0], 1)
            self.assertEqual(first['run_id'], 'run-1')
            self.conn.commit()

    def test_approval_precedes_quota_and_uses_verified_settings(self):
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            self.conn.execute('BEGIN IMMEDIATE')
            with mock.patch.object(pair_quota, 'reserve_pair', wraps=pair_quota.reserve_pair) as reserve:
                with self.assertRaises(ValueError): self.gate(state, '0' * 64)
                reserve.assert_not_called()
                result = self.gate(state)
                self.assertEqual(reserve.call_count, 1)
                self.assertEqual(reserve.call_args.kwargs['settings'], common.load_settings())
                self.assertEqual(reserve.call_args.kwargs['run_id'], 'run-1')
                self.assertEqual(result['binding_sha256'], self.pin)
            self.conn.rollback()

    def test_quota_denial_preserves_caller_writes_and_leaves_no_record(self):
        self.conn.execute('CREATE TABLE caller_marker (value TEXT)')
        self.conn.execute('UPDATE quota SET util_5h=.85 WHERE id=2')
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            self.conn.execute('BEGIN IMMEDIATE')
            self.conn.execute("INSERT INTO caller_marker VALUES ('keep')")
            with self.assertRaises(pair_quota.PairQuotaError): self.gate(state)
            self.assertTrue(self.conn.in_transaction)
            self.assertEqual(self.conn.execute('SELECT count(*) FROM caller_marker').fetchone()[0], 1)
            self.assertFalse(self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='pair_quota_reservations'").fetchone())
            self.conn.commit()

    def test_cancellation_and_drift_after_reserve_rollback_gate(self):
        self.conn.execute('CREATE TABLE caller_marker (value TEXT)')
        original_reserve = pair_quota.reserve_pair
        brief = self.fixture.etc / 'projects/example/orchestrator.md'
        original_brief = brief.read_bytes()
        settings = self.fixture.etc / 'settings.toml'
        original_settings = settings.read_bytes()
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            for fault in ('cancel', 'brief', 'settings'):
                with self.subTest(fault=fault):
                    self.conn.execute('BEGIN IMMEDIATE')
                    self.conn.execute("INSERT INTO caller_marker VALUES ('keep')")
                    def reserve_then_drift(*args, **kwargs):
                        result = original_reserve(*args, **kwargs)
                        if fault == 'cancel':
                            self.conn.execute("UPDATE jobs SET cancel_requested=1 WHERE id='j0'")
                        elif fault == 'brief':
                            brief.write_bytes(original_brief + b'drift')
                        else:
                            settings.write_bytes(original_settings + b'\n# changed policy file\n[other]\nchanged=true\n')
                        return result
                    try:
                        with mock.patch.object(pair_quota, 'reserve_pair', side_effect=reserve_then_drift):
                            with self.assertRaises(ValueError): self.gate(state)
                        self.assertTrue(self.conn.in_transaction)
                        self.assertEqual(self.conn.execute('SELECT count(*) FROM caller_marker').fetchone()[0], 1)
                        self.assertEqual(self.conn.execute("SELECT cancel_requested FROM jobs WHERE id='j0'").fetchone()[0], 0)
                        self.assertFalse(self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='pair_quota_reservations'").fetchone())
                        for table in ('requests', 'attempts', 'tokens'):
                            self.assertEqual(self.conn.execute('SELECT count(*) FROM ' + table).fetchone()[0], 0)
                        self.assertEqual([r[0] for r in self.conn.execute('SELECT state FROM jobs ORDER BY id')], ['queued', 'queued'])
                    finally:
                        brief.write_bytes(original_brief)
                        settings.write_bytes(original_settings)
                        self.conn.rollback()

    def test_unapproved_run_id_mutation_fails(self):
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            self.conn.execute('BEGIN IMMEDIATE')
            self.authority._run_id = 'other-run'
            with self.assertRaises(ValueError): self.gate(state)
            self.assertFalse(self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='pair_quota_reservations'").fetchone())
            self.conn.rollback()

    def test_caller_controls_commit_and_transaction_required(self):
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            with self.assertRaises(ValueError): self.gate(state)
            self.conn.execute('BEGIN IMMEDIATE')
            self.gate(state)
            self.assertTrue(self.conn.in_transaction)
            self.conn.rollback()
            self.assertFalse(self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='pair_quota_reservations'").fetchone())
