"""Integrated evidence and quota gate; all records are synthetic offline fixtures."""
import json
import sqlite3
import unittest
from unittest import mock

# Import the module, not its TestCase, so discovery does not inherit its tests.
import test_pair_authority as authority_fixture
from proctor import common, disk_capacity, orch, pair_quota, workflow, workflow_base, workflow_recovery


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
            meta = json.dumps({'origin':'orchestrator', 'workflow_reservation':nonce, 'workflow_lane':'main', 'role':node['role'], 'workflow_skill_manifest_sha256':f.definition['skill_manifest_sha256'], 'workflow_base_guard': {'key':key, 'project':'example', 'base_branch':'main', 'candidates':[]}})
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

    def test_provenance_and_linked_activity_at_gate_initial_and_replay(self):
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            self.conn.execute('BEGIN IMMEDIATE'); self.gate(state); self.conn.commit()
            mutations = ["UPDATE quota SET source='hermes usage',util_5h=0,util_7d=0",
                         "UPDATE quota SET source='unknown'",
                         "UPDATE quota SET util_7d=NULL",
                         "INSERT INTO gateway_blocks(job_id,ts,kind,reason) VALUES ('j0',1,'quota','x')",
                         "INSERT INTO outbox(job_id,created_at,body) VALUES ('j0',1,'x')",
                         "INSERT INTO events(job_id,ts,kind,msg) VALUES ('j0',1,'start','x')"]
            for replay in (False, True):
                for mutation in mutations:
                    with self.subTest(replay=replay, mutation=mutation):
                        self.conn.execute('BEGIN IMMEDIATE')
                        try:
                            if not replay: self.conn.execute('DELETE FROM pair_quota_reservations')
                            self.conn.execute(mutation)
                            with self.assertRaises(ValueError): self.gate(state)
                            self.assertTrue(self.conn.in_transaction)
                            self.assertEqual(self.conn.execute('SELECT count(*) FROM pair_quota_reservations').fetchone()[0], int(replay))
                        finally: self.conn.rollback()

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

    def test_price_rule_order_drift_after_reserve_rolls_back(self):
        settings, original, swapped = self.fixture.overlapping_prices()
        self.authority = self.fixture.authority()
        self.pin = self.authority.proposal_digest()
        original_reserve = pair_quota.reserve_pair
        self.conn.execute('CREATE TABLE caller_marker (value TEXT)')
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            self.conn.execute('BEGIN IMMEDIATE')
            self.conn.execute("INSERT INTO caller_marker VALUES ('keep')")
            def reserve_then_reorder(*args, **kwargs):
                result = original_reserve(*args, **kwargs)
                settings.write_text(swapped)
                return result
            try:
                with mock.patch.object(pair_quota, 'reserve_pair', side_effect=reserve_then_reorder):
                    with self.assertRaises(ValueError): self.gate(state)
                self.assertTrue(self.conn.in_transaction)
                self.assertEqual(self.conn.execute('SELECT count(*) FROM caller_marker').fetchone()[0], 1)
                self.assertFalse(self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='pair_quota_reservations'").fetchone())
            finally:
                settings.write_text(original)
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

    def test_live_binding_components_cannot_drift(self):
        import copy
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            for attr, value in [('_issued', 90), ('_expires', 210),
                                ('_nodes', ('right', 'left')), ('_roles', ('right', 'left')), ('_nonce', 'other'),
                                ('_base', 'f' * 40), ('_run_id', 'other'),
                                ('_definition_pin', '{}'), ('_project_pin', '{}'),
                                ('_settings_pin', '{}'), ('_source', 'changed'),
                                ('_briefs', {})]:
                with self.subTest(attr=attr):
                    old = copy.deepcopy(getattr(self.authority, attr))
                    setattr(self.authority, attr, value)
                    try:
                        with self.assertRaises(ValueError):
                            self.authority._verify_environment(150, self.pin)
                    finally:
                        setattr(self.authority, attr, old)

    def test_verify_queued_rejects_all_prior_lifecycle(self):
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            self.conn.execute('BEGIN IMMEDIATE')
            def verify():
                return self.authority.verify_queued(self.conn, now=150, approved_binding_sha256=self.pin, jobs=self.jobs, state=state)
            self.assertEqual(verify(), self.pin)
            for column, value in [('round', 1), ('infra_retries', 1), ('deadline', 1),
                                  ('finished_at', 1), ('session_id', 'x'), ('phase_started_at', 1),
                                  ('phase_deadline', 1), ('step', 'x'), ('reason', 'x'),
                                  ('kill_reason', 'x'), ('candidate_commit', 'x'),
                                  ('failure_sig', 'x'), ('publication', 'x'),
                                  ('retry_of', 'old-job'), ('image', 'old-image')]:
                with self.subTest(column=column):
                    self.conn.execute('SAVEPOINT dirty')
                    self.conn.execute('UPDATE jobs SET ' + column + '=? WHERE id=?', (value, 'j0'))
                    with self.assertRaises(ValueError): verify()
                    self.conn.execute('ROLLBACK TO dirty'); self.conn.execute('RELEASE dirty')
            self.conn.execute("INSERT INTO usage(job_id,attempt_id,ts,day,cost_usd) VALUES ('j0','x',1,'1970-01-01',1)")
            with self.assertRaises(ValueError): verify()
            self.conn.rollback()

    def test_distinct_nonces_and_strict_debit_timestamps(self):
        with self.store.locked() as state:
            state['submitted'] = [dict(x) for x in self.submitted]
            self.conn.execute('BEGIN IMMEDIATE')
            def verify():
                return self.authority.verify_queued(self.conn, now=150, approved_binding_sha256=self.pin, jobs=self.jobs, state=state)
            self.conn.execute('SAVEPOINT duplicate_nonce')
            nonce = '1' * 64
            meta = json.loads(self.conn.execute("SELECT meta FROM jobs WHERE id='j1'").fetchone()[0])
            meta['workflow_reservation'] = nonce
            self.conn.execute("UPDATE jobs SET meta=? WHERE id='j1'", (json.dumps(meta),))
            self.conn.execute("UPDATE workflow_accounting_receipts SET nonce=? WHERE job='j1'", (nonce,))
            self.conn.execute("UPDATE workflow_disk_claims SET nonce=? WHERE job='j1'", (nonce,))
            with self.assertRaises(ValueError): verify()
            self.conn.execute('ROLLBACK TO duplicate_nonce'); self.conn.execute('RELEASE duplicate_nonce')
            self.conn.rollback()

    def test_boolean_debit_timestamp_is_not_numeric(self):
        from proctor.pair_authority import PairAuthority
        f = self.fixture
        authority = PairAuthority(f.definition, 'example', f.base, ('left', 'right'), run_id='run-1', nonce='nonce-1', issued_at=0, expires_at=200)
        with self.store.locked() as state:
            state['submitted'] = [dict(x) for x in self.submitted]
            self.conn.execute('BEGIN IMMEDIATE')
            self.conn.execute("UPDATE workflow_accounting_receipts SET ts=1 WHERE job='j0'")
            state['submitted'][0]['ts'] = True
            with self.assertRaises(ValueError): authority.verify_queued(self.conn, now=150, approved_binding_sha256=authority.proposal_digest(), jobs=self.jobs, state=state)
            self.conn.rollback()

    def test_replay_cannot_predate_either_job_or_debit(self):
        with self.store.locked() as state:
            state['submitted'] = [dict(x) for x in self.submitted]
            self.conn.execute('BEGIN IMMEDIATE')
            self.gate(state)
            for index, created, debit, reservation in [(0, 120, 120, 99), (0, 130, 120, 125), (0, 120, 130, 125), (1, 130, 120, 125), (1, 120, 130, 125)]:
                with self.subTest(index=index, created=created, debit=debit, reservation=reservation):
                    self.conn.execute('SAVEPOINT case_check')
                    self.conn.execute('UPDATE jobs SET created_at=? WHERE id=?', (created, self.jobs[index]))
                    self.conn.execute('UPDATE workflow_accounting_receipts SET ts=? WHERE job=?', (debit, self.jobs[index]))
                    state['submitted'][index]['ts'] = debit
                    self.conn.execute('UPDATE pair_quota_reservations SET created_at=?', (reservation,))
                    with self.assertRaises(ValueError): self.gate(state)
                    self.assertTrue(self.conn.in_transaction)
                    self.conn.execute('ROLLBACK TO case_check'); self.conn.execute('RELEASE case_check')
                    state['submitted'][index]['ts'] = 120
            self.conn.rollback()

    def test_coordinated_internal_pin_and_environment_drift_rejected(self):
        from proctor.pair_authority import _canonical
        authority = self.authority
        authority._definition['nodes'][0]['goal'] = 'Different valid fixture goal'
        authority._definition_pin = _canonical(authority._definition)
        with self.assertRaisesRegex(ValueError, 'live approval binding mismatch'):
            authority._verify_environment(150, self.pin)

    def test_coordinated_brief_or_settings_pin_drift_rejected(self):
        from proctor.pair_authority import _canonical, _settings_binding
        authority = self.authority
        brief = self.fixture.etc / 'projects/example/orchestrator.md'
        original = brief.read_bytes()
        old_briefs = authority._briefs
        try:
            brief.write_bytes(original + b' altered')
            authority._briefs = authority._brief_hashes(common.load_project('example'))
            with self.assertRaisesRegex(ValueError, 'live approval binding mismatch'):
                authority._verify_environment(150, self.pin)
        finally:
            brief.write_bytes(original)
            authority._briefs = old_briefs
        settings = self.fixture.etc / 'settings.toml'
        original = settings.read_bytes()
        old_pin = authority._settings_pin
        try:
            settings.write_bytes(original + b'\n[other_fixture]\nvalue=1\n')
            authority._settings_pin = _canonical(_settings_binding(common.load_settings()))
            with self.assertRaisesRegex(ValueError, 'live approval binding mismatch'):
                authority._verify_environment(150, self.pin)
        finally:
            settings.write_bytes(original)
            authority._settings_pin = old_pin
        self.assertEqual(authority._verify_environment(150, self.pin)[0]['id'], 'example')

    def test_coordinated_price_order_and_cached_pin_drift_rejected(self):
        from proctor.pair_authority import _canonical, _settings_binding
        settings, original, swapped = self.fixture.overlapping_prices()
        authority = self.fixture.authority()
        pin = authority.proposal_digest()
        old_pin = authority._settings_pin
        try:
            settings.write_text(swapped)
            authority._settings_pin = _canonical(_settings_binding(common.load_settings()))
            with self.assertRaisesRegex(ValueError, 'live approval binding mismatch'):
                authority._verify_environment(150, pin)
        finally:
            settings.write_text(original)
            authority._settings_pin = old_pin
        self.assertEqual(authority._verify_environment(150, pin)[0]['id'], 'example')

    def test_real_receipt_timestamp_order_and_research_lane(self):
        # Synthetic evidence follows the real workflow's hold-before-job and
        # accounting semantics; neither relative timestamp order is assumed.
        with self.store.locked() as state:
            state['submitted'] = [dict(x) for x in self.submitted]
            self.conn.execute('BEGIN IMMEDIATE')
            self.conn.execute("UPDATE jobs SET created_at=130 WHERE id='j0'")
            self.conn.execute("UPDATE workflow_accounting_receipts SET ts=130 WHERE job='j1'")
            state['submitted'][1]['ts'] = 130
            meta = json.loads(self.conn.execute("SELECT meta FROM jobs WHERE id='j1'").fetchone()[0])
            meta['workflow_lane'] = 'research'
            self.conn.execute("UPDATE jobs SET meta=? WHERE id='j1'", (json.dumps(meta),))
            self.conn.execute("UPDATE workflow_accounting_receipts SET lane='research' WHERE job='j1'")
            state['submitted'][1]['lane'] = 'research'
            first = self.gate(state)
            self.assertEqual(first, self.gate(state))
            self.conn.rollback()

    def test_exact_root_metadata_and_base_guard_before_initial_and_replay(self):
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            self.conn.execute('BEGIN IMMEDIATE')
            first = self.gate(state)
            self.conn.commit()
            raw = self.conn.execute("SELECT meta FROM jobs WHERE id='j0'").fetchone()[0]
            good = json.loads(raw)
            guard = good['workflow_base_guard']
            variants = []
            for name in ('key', 'project', 'base_branch', 'candidates'):
                missing = dict(guard); missing.pop(name)
                variants.append(missing)
            variants += [None, {}, {**guard, 'extra': 0}, {**guard, 'key':'wrong'},
                         {**guard, 'project':'wrong'}, {**guard, 'base_branch':'wrong'},
                         {**guard, 'candidates':['f' * 40]}, {**guard, 'candidates':None}]
            for replay in (False, True):
                with self.subTest(replay=replay, missing='workflow_base_guard'):
                    self.conn.execute('BEGIN IMMEDIATE')
                    try:
                        if not replay: self.conn.execute('DELETE FROM pair_quota_reservations')
                        meta = dict(good); meta.pop('workflow_base_guard')
                        self.conn.execute("UPDATE jobs SET meta=? WHERE id='j0'", (json.dumps(meta),))
                        with self.assertRaises(workflow_base.BaseMismatch): self.gate(state)
                    finally:
                        self.conn.rollback()
                for bad_guard in variants:
                    with self.subTest(replay=replay, guard=bad_guard):
                        self.conn.execute('BEGIN IMMEDIATE')
                        try:
                            if not replay: self.conn.execute('DELETE FROM pair_quota_reservations')
                            self.conn.execute("UPDATE jobs SET meta=? WHERE id='j0'", (json.dumps({**good, 'workflow_base_guard': bad_guard}),))
                            with self.assertRaises(workflow_base.BaseMismatch): self.gate(state)
                            self.assertTrue(self.conn.in_transaction)
                            self.assertEqual(self.conn.execute('SELECT count(*) FROM pair_quota_reservations').fetchone()[0], int(replay))
                        finally:
                            self.conn.rollback()
                for field in ('origin', 'role', 'workflow_reservation', 'workflow_lane', 'workflow_skill_manifest_sha256'):
                    with self.subTest(replay=replay, missing=field):
                        self.conn.execute('BEGIN IMMEDIATE')
                        try:
                            if not replay: self.conn.execute('DELETE FROM pair_quota_reservations')
                            meta = dict(good); meta.pop(field)
                            self.conn.execute("UPDATE jobs SET meta=? WHERE id='j0'", (json.dumps(meta),))
                            with self.assertRaises(ValueError): self.gate(state)
                        finally:
                            self.conn.rollback()
            self.conn.execute('BEGIN IMMEDIATE')
            self.assertEqual(first, self.gate(state))
            self.conn.rollback()

    def test_metadata_drift_after_reserve_rolls_back_internal_writes(self):
        original_reserve = pair_quota.reserve_pair
        self.conn.execute('CREATE TABLE caller_marker (value TEXT)')
        with self.store.locked() as state:
            state['submitted'] = list(self.submitted)
            for guard_drift in (False, True):
                with self.subTest(guard_drift=guard_drift):
                    self.conn.execute('BEGIN IMMEDIATE')
                    try:
                        self.conn.execute("INSERT INTO caller_marker VALUES ('keep')")
                        def drift(*args, **kwargs):
                            result = original_reserve(*args, **kwargs)
                            meta = json.loads(self.conn.execute("SELECT meta FROM jobs WHERE id='j0'").fetchone()[0])
                            if guard_drift: meta['workflow_base_guard']['candidates'] = ['f' * 40]
                            else: meta['finish_pending'] = False
                            self.conn.execute("UPDATE jobs SET meta=? WHERE id='j0'", (json.dumps(meta),))
                            return result
                        with mock.patch.object(pair_quota, 'reserve_pair', side_effect=drift):
                            with self.assertRaises(workflow_base.BaseMismatch if guard_drift else ValueError): self.gate(state)
                        self.assertTrue(self.conn.in_transaction)
                        self.assertEqual(self.conn.execute('SELECT count(*) FROM caller_marker').fetchone()[0], 1)
                        self.assertFalse(self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='pair_quota_reservations'").fetchone())
                        meta = json.loads(self.conn.execute("SELECT meta FROM jobs WHERE id='j0'").fetchone()[0])
                        self.assertNotIn('finish_pending', meta)
                        self.assertEqual(meta['workflow_base_guard']['candidates'], [])
                    finally:
                        self.conn.rollback()
