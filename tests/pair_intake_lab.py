"""Test-only, disposable offline intake; never import from a runtime entrypoint.

The private connection sees a TEMP jobs table mirrored transactionally to a
nonqueue table. A normal connection sees only an empty main.jobs. This is a
trusted-fixture experiment, not a production isolation or admission boundary.
"""
import argparse
import contextlib
import fcntl
from dataclasses import dataclass
import json
import os
import sqlite3
from pathlib import Path

from proctor import (cli, common, dependency_proof, disk_capacity, ledger_contract, orch, pair_quota,
                     skill_pin, workflow, workflow_base, workflow_recovery)
from proctor.pair_authority import _canonical


@dataclass(frozen=True)
class SyntheticApproval:
    """Trusted test input, independently supplied and pinned to one store inode."""
    digest: str
    store: str
    device: int
    inode: int

    @classmethod
    def for_fixture(cls, digest):
        path = (common.STATE / 'db' / 'proctor.db').resolve(strict=True)
        stat = path.stat()
        return cls(digest, str(path), stat.st_dev, stat.st_ino)

    def verify_store(self):
        path = (common.STATE / 'db' / 'proctor.db').resolve(strict=True)
        stat = path.stat()
        if (str(path), stat.st_dev, stat.st_ino) != (self.store, self.device, self.inode):
            raise ValueError('approved fixture store changed')


class PairIntakeLab:
    def __init__(self, conn, definition, authority, approved, base):
        home = Path(os.environ['HOME']).resolve()
        if os.geteuid() == 0 or not common.STATE.resolve().is_relative_to(home):
            raise ValueError('only a non-root private HOME fixture is permitted')
        databases = conn.execute('PRAGMA database_list').fetchall()
        main = [r[2] for r in databases if r[1] == 'main']
        expected = common.STATE / 'db' / 'proctor.db'
        if (len(main) != 1 or not main[0] or Path(main[0]).resolve() != expected.resolve()
                or any(r[1] not in ('main', 'temp') for r in databases)):
            raise ValueError('connection is not the expected fixture store')
        self.conn, self.definition, self.authority = conn, definition, authority
        self.approved, self.base = approved, base
        self.project = definition['project']
        self.nodes = tuple(definition['nodes'][:2])
        if len(self.nodes) != 2 or any(n['depends_on'] for n in self.nodes):
            raise ValueError('two roots required')
        self._request_checks()
        self.authority._verify_environment(orch.clock(), self.approved.digest)
        if conn.in_transaction or conn.isolation_level is not None:
            raise ValueError('autocommit connection required')
        if conn.execute('SELECT count(*) FROM main.jobs').fetchone()[0]:
            raise ValueError('normal jobs must be empty')
        schema = conn.execute("SELECT sql FROM main.sqlite_master WHERE type='table' AND name='jobs'").fetchone()[0]
        conn.execute(schema.replace('CREATE TABLE jobs', 'CREATE TABLE IF NOT EXISTS intake_staging', 1))
        self.schema = schema
        self.columns = [r[1] for r in conn.execute('PRAGMA main.table_info(jobs)')]
        conn.set_authorizer(self._authorizer)
        self.open_facade()

    def _request_checks(self):
        """The request is not the separately constructed approval snapshot."""
        a = self.authority
        if not isinstance(self.approved, SyntheticApproval):
            raise ValueError('trusted synthetic approval required')
        self.approved.verify_store()
        if (_canonical(self.definition) != a._definition_pin or self.project != a._id or self.base != a._base
                or tuple(n['id'] for n in self.nodes) != a._nodes
                or tuple(self.nodes) != tuple(next(n for n in self.definition['nodes'] if n['id'] == nid)
                                               for nid in a._nodes)):
            raise ValueError('submitted request differs from approved binding')

    def _claim(self, create=False):
        """Claim this one fixture store for one approved run, before staging."""
        c, a = self.conn, self.authority
        if not c.in_transaction:
            raise ValueError('claim requires transaction')
        c.execute('CREATE TABLE IF NOT EXISTS intake_authorization (slot INTEGER PRIMARY KEY CHECK(slot=1), run_id TEXT NOT NULL UNIQUE, nonce TEXT NOT NULL UNIQUE, digest TEXT NOT NULL UNIQUE)')
        rows = c.execute('SELECT run_id, nonce, digest FROM intake_authorization').fetchall()
        identity = (a._run_id, a._nonce, self.approved.digest)
        if not rows and create:
            c.execute('INSERT INTO intake_authorization VALUES (1,?,?,?)', identity)
        elif len(rows) != 1 or tuple(rows[0]) != identity:
            raise pair_quota.PairQuotaError('fixture store claimed by another authorization')

    def _check_quota(self, jobs, state):
        # Validate real quota without consuming a reservation on submit/replay.
        c = self.conn
        c.execute('SAVEPOINT intake_quota_check')
        try:
            self.authority.reserve_queued(c, approved_binding_sha256=self.approved.digest,
                                          jobs=jobs, state=state, now=orch.clock())
        finally:
            c.execute('ROLLBACK TO intake_quota_check')
            c.execute('RELEASE intake_quota_check')

    @staticmethod
    def _authorizer(action, name, arg, database, source):
        if database == 'main' and name == 'jobs' and action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE, sqlite3.SQLITE_DROP_TABLE):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def open_facade(self):
        c = self.conn
        c.execute(self.schema.replace('CREATE TABLE jobs', 'CREATE TEMP TABLE jobs', 1))
        cols = ','.join('"' + name + '"' for name in self.columns)
        c.execute('INSERT INTO temp.jobs SELECT * FROM main.intake_staging')
        values = ','.join('NEW."' + name + '"' for name in self.columns)
        updates = ','.join('"' + name + '"=NEW."' + name + '"' for name in self.columns)
        c.execute('CREATE TEMP TRIGGER intake_insert AFTER INSERT ON jobs BEGIN INSERT INTO intake_staging (' + cols + ') VALUES (' + values + '); END')
        c.execute('CREATE TEMP TRIGGER intake_update AFTER UPDATE ON jobs BEGIN UPDATE intake_staging SET ' + updates + ' WHERE id=OLD.id; END')
        c.execute("CREATE TEMP TRIGGER intake_delete BEFORE DELETE ON jobs BEGIN SELECT RAISE(ABORT, 'intake deletion forbidden'); END")

    def close_facade(self):
        self.conn.execute('DROP TABLE temp.jobs')

    def _fresh_checks(self, jobs, state):
        c = self.conn
        self._request_checks()
        self._claim()
        durable = [tuple(r) for r in c.execute('SELECT * FROM main.intake_staging ORDER BY id')]
        local = [tuple(r) for r in c.execute('SELECT * FROM temp.jobs ORDER BY id')]
        if (durable != local or len(durable) != 2
                or {r[0] for r in c.execute('SELECT id FROM main.intake_staging')} != set(jobs)
                or c.execute('SELECT 1 FROM main.jobs LIMIT 1').fetchone()):
            raise ValueError('complete staged set or normal jobs changed')
        self.authority.verify_queued(c, now=orch.clock(), approved_binding_sha256=self.approved.digest, jobs=jobs, state=state)
        receipts = c.execute('SELECT job FROM workflow_accounting_receipts').fetchall()
        if (len(state['submitted']) != 2 or len(receipts) != 2
                or {r[0] for r in receipts} != set(jobs)):
            raise ValueError('orphan or missing debit or receipt')
        p, settings = common.load_project(self.project), common.load_settings()
        for jid in jobs:
            row = c.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
            meta = json.loads(row['meta'], object_pairs_hook=workflow_recovery.unique_object)
            guard = meta.get('workflow_base_guard')
            if guard != {'key': row['idem_key'], 'project': self.project,
                         'base_branch': p['base_branch'], 'candidates': []}:
                raise workflow_base.BaseMismatch('root guard differs from approved empty dependencies')
            workflow_base.verify_base(p['source']['path'], self.base, p, row, meta)
        policy = json.loads(disk_capacity.check_policy(c, settings))
        held = c.execute('SELECT COALESCE(SUM(bytes),0) FROM workflow_disk_claims').fetchone()[0]
        free = disk_capacity.available_bytes()
        if free < policy['start_gib'] * disk_capacity.GIB or free - held < policy['floor_gib'] * disk_capacity.GIB:
            raise disk_capacity.CapacityDenied('insufficient current disk headroom')

    @staticmethod
    def _strict_state(store, expected=None):
        state = ledger_contract.parse_planner_state(store.path('state.json').read_bytes())
        if not isinstance(state, dict) or (expected is not None and state != expected):
            raise ValueError('persisted planner state changed')
        return state

    @contextlib.contextmanager
    def _locked_state(self, store):
        # Store.locked initializes before yielding and prunes on success.
        store.ensure()
        with open(store.path('.lock'), 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            store._held = True
            try:
                path = store.path('state.json')
                st = json.loads(json.dumps(orch.DEFAULT_STATE))
                if path.exists():
                    saved = ledger_contract.parse_planner_state(path.read_bytes())
                    if saved.get('enabled_at') is None:
                        raise ValueError('uninitialized planner state; preserve for recovery')
                    st.update(saved)
                else:
                    # A missing file is a new planner only if no durable intake
                    # evidence exists. Never synthesize state for a lost ledger.
                    for table in ('jobs', 'intake_staging', 'intake_authorization',
                                  'workflow_accounting_receipts', 'workflow_disk_claims',
                                  'pair_quota_reservations'):
                        exists = self.conn.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
                        if exists and self.conn.execute('SELECT 1 FROM main.' + table + ' LIMIT 1').fetchone():
                            raise ValueError('incomplete claimed admission or durable evidence; planner state missing; preserve for recovery')
                    st['enabled_at'] = orch.clock()
                yield st
                workflow_recovery.durable_state(store, st)
            finally:
                store._held = False
                fcntl.flock(lock, fcntl.LOCK_UN)

    def _first_evidence(self, store, state, evidence):
        """Independently check the original first insertion before its partner."""
        c = self.conn
        if not c.in_transaction:
            raise ValueError('first evidence requires transaction')
        self._strict_state(store, state)
        self._request_checks()
        self._claim()
        self.authority._verify_environment(orch.clock(), self.approved.digest)
        self.authority._no_active_side_effects(c)
        job, pending = evidence['job'], evidence['pending']
        if ([tuple(r) for r in c.execute('SELECT * FROM main.intake_staging ORDER BY id')] != evidence['staged']
                or [tuple(r) for r in c.execute('SELECT * FROM temp.jobs ORDER BY id')] != evidence['staged']
                or len(evidence['staged']) != 1
                or c.execute('SELECT 1 FROM main.jobs LIMIT 1').fetchone()):
            raise ValueError('complete staged set changed during admission')
        pair_quota.verify_untouched_job(c, job)
        if [tuple(r) for r in c.execute('SELECT * FROM events WHERE job_id=? ORDER BY id', (job,))] != evidence['events']:
            raise ValueError('first job activity changed')
        row = c.execute('SELECT * FROM jobs WHERE id=?', (job,)).fetchone()
        meta = json.loads(row['meta'], object_pairs_hook=workflow_recovery.unique_object)
        p, settings = common.load_project(self.project), common.load_settings()
        if meta.get('workflow_base_guard') != {'key': pending['key'], 'project': self.project,
                                               'base_branch': p['base_branch'], 'candidates': []}:
            raise workflow_base.BaseMismatch('first root guard changed')
        workflow_base.verify_base(p['source']['path'], self.base, p, row, meta)
        node = self.nodes[0]
        if not workflow_recovery.verify_receipt(c, self.project, pending['key'], row, state,
                node['title'].strip()[:120], node['goal'].strip(),
                [a.strip() for a in node['accept'] if a.strip()], node['role'], orch.clock(),
                skill_pin=self.definition['skill_manifest_sha256']):
            raise ValueError('first receipt mismatch')
        receipt = (self.project, pending['key'], job, pending['ts'], pending['lane'], pending['payload'], pending['nonce'])
        if [tuple(r) for r in c.execute('SELECT project,key,job,ts,lane,payload,nonce FROM workflow_accounting_receipts')] != [receipt]:
            raise ValueError('first receipt set changed')
        debit = {'job': job, 'ts': pending['ts'], **({'lane': pending['lane']} if pending['lane'] != 'main' else {})}
        if state['submitted'] != evidence['submitted'] + [debit]:
            raise ValueError('first debit set changed')
        disk_capacity.verify_job(c, settings, self.project, pending['key'], pending['nonce'], job)
        claims = [tuple(r) for r in c.execute('SELECT project,key,nonce,job,bytes FROM workflow_disk_claims')]
        if claims != evidence['claims'] or len(claims) != 1:
            raise ValueError('first disk claim set changed')

    def _existing(self):
        digest = workflow.definition_hash(self.definition)
        rows = [self.conn.execute('SELECT id FROM jobs WHERE project=? AND idem_key=?',
                (self.project, workflow.node_key(digest, n['id']))).fetchall() for n in self.nodes]
        if all(not r for r in rows):
            return None
        if any(len(r) != 1 for r in rows):
            raise ValueError('partial or ambiguous pair; reconciliation required')
        return tuple(r[0][0] for r in rows)

    def submit_pair(self):
        c, store = self.conn, orch.Store(self.project)
        self._request_checks()
        self.authority._verify_environment(orch.clock(), self.approved.digest)
        with self._locked_state(store) as st:
            # Other controllers may have committed since this TEMP snapshot was
            # created. Refresh only while holding the shared planner lock.
            self.close_facade()
            self.open_facade()
            self._request_checks()
            if 'workflow_pending' in st or workflow.capacity_waits(st):
                raise ValueError('pending admission; reconciliation required')
            existing = self._existing()
            if existing:
                c.execute('BEGIN IMMEDIATE')
                try:
                    self._fresh_checks(existing, st)
                    self._check_quota(existing, st)
                    c.commit()
                except BaseException:
                    c.rollback()
                    raise
                return existing
            self.authority.verify_prequeue(c, now=orch.clock(), approved_binding_sha256=self.approved.digest)
            c.execute('BEGIN IMMEDIATE')
            try:
                self._request_checks()
                self.authority.verify_prequeue(c, now=orch.clock(), approved_binding_sha256=self.approved.digest)
                if c.execute('SELECT count(*) FROM main.intake_staging').fetchone()[0]:
                    raise ValueError('unexpected staged jobs')
                if st['submitted'] or (c.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name='workflow_accounting_receipts'").fetchone() and c.execute('SELECT 1 FROM workflow_accounting_receipts LIMIT 1').fetchone()):
                    raise ValueError('orphan planner debit or receipt')
                # Existing claim without the completed pair is a crash hold.
                if c.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name='intake_authorization'").fetchone() and c.execute('SELECT 1 FROM intake_authorization').fetchone():
                    raise ValueError('incomplete claimed admission; reconciliation required')
                self._claim(create=True)
                c.commit()
            except BaseException:
                c.rollback()
                raise
            jobs = []
            staged = []
            first = None
            for node in self.nodes:
                p, settings = common.load_project(self.project), common.load_settings()
                workflow.validate_definition(self.definition, self.project, p['roles'])
                pin = skill_pin.verify(self.definition)
                skill_pin.verify_siblings(c, self.project, st, self.definition, node['id'], pin, orch.clock())
                key = workflow.node_key(workflow.definition_hash(self.definition), node['id'])
                disk_policy = disk_capacity.check_policy(c, settings)
                candidates = dependency_proof.collect(c, p, st, self.definition, node['id'])
                if candidates != []:
                    raise ValueError('root dependencies must be empty')
                t = orch.clock()
                lane = orch.pick_lane(c, settings, self.project, p, st, 'gpt-6.1-terra', t, node['role'])
                cap = orch.capacity(c, settings, self.project, p, st, orch.BranchView(p), 'gpt-6.1-terra', t,
                                    lane=lane, expected_queued_id=jobs[0] if jobs else None)
                if not cap['ok']:
                    raise orch.OrchError('submit refused: ' + '; '.join(cap['reasons']))
                if orch.dedupe_hit(c, self.project, st, node['title'], t):
                    raise orch.OrchError('duplicate title')
                pending = workflow_recovery.reservation(key, lane, t, node['title'], node['goal'], node['accept'], node['role'], disk_policy)
                pending['skill_manifest_sha256'] = pin
                self._request_checks()
                self.authority._verify_environment(orch.clock(), self.approved.digest)
                st['workflow_pending'] = pending
                workflow_recovery.durable_state(store, st)
                ns = argparse.Namespace(project=self.project, goal=node['goal'], accept=node['accept'], title=node['title'],
                    harness='codex', model='gpt-6.1-terra', mock='good', key=key, quiet=True, retry_of=None, role=node['role'])
                ns._workflow_auth = cli._WORKFLOW_AUTH
                ns._workflow_reservation = pending
                ns._workflow_disk_settings = settings
                ns._workflow_base_guard = {'key':key, 'project':self.project, 'base_branch':p['base_branch'], 'candidates':candidates}
                def before_insert():
                    self._request_checks()
                    self._claim()
                    self.authority._verify_environment(orch.clock(), self.approved.digest)
                    durable = [tuple(r) for r in c.execute('SELECT * FROM main.intake_staging ORDER BY id')]
                    local = [tuple(r) for r in c.execute('SELECT * FROM temp.jobs ORDER BY id')]
                    staged_ids = {r[0] for r in c.execute('SELECT id FROM main.intake_staging')}
                    if durable != staged or local != staged or len(durable) != len(jobs) or staged_ids != set(jobs):
                        raise ValueError('complete staged set changed during admission')
                    if c.execute('SELECT 1 FROM main.jobs LIMIT 1').fetchone():
                        raise ValueError('normal jobs must be empty')
                    if first is not None:
                        self._first_evidence(store, st, first)
                    if skill_pin.verify(self.definition) != pin:
                        raise workflow.WorkflowError('workflow skill pin changed')
                    skill_pin.verify_siblings(c, self.project, st, self.definition, node['id'], pin, orch.clock())
                    if common.load_project(self.project) != p or common.load_settings() != settings:
                        raise ValueError('fixture policy changed during admission')
                result = orch.submit_as_orchestrator(cli.cmd_submit, ns, c, before_insert=before_insert)
                if result.get('duplicate'):
                    raise ValueError('unexpected duplicate; reconciliation required')
                if not jobs:
                    # Pin evidence before accounting can normalize later drift.
                    c.execute('BEGIN IMMEDIATE')
                    try:
                        self._request_checks()
                        self._claim()
                        self.authority._verify_environment(orch.clock(), self.approved.digest)
                        pair_quota.verify_untouched_job(c, result['id'])
                        staged = [tuple(r) for r in c.execute('SELECT * FROM main.intake_staging ORDER BY id')]
                        local = [tuple(r) for r in c.execute('SELECT * FROM temp.jobs ORDER BY id')]
                        events = [tuple(r) for r in c.execute('SELECT * FROM events WHERE job_id=? ORDER BY id', (result['id'],))]
                        kinds = [r['kind'] for r in c.execute('SELECT kind FROM events WHERE job_id=?', (result['id'],))]
                        if len(staged) != 1 or local != staged or kinds != ['submit']:
                            raise ValueError('first inserted evidence is ambiguous')
                        disk_capacity.verify_job(c, settings, self.project, key, pending['nonce'], result['id'])
                        first = {'job': result['id'], 'pending': json.loads(json.dumps(pending)),
                                 'submitted': json.loads(json.dumps(st['submitted'])),
                                 'staged': staged, 'events': events,
                                 'claims': [tuple(r) for r in c.execute('SELECT project,key,nonce,job,bytes FROM workflow_disk_claims')]}
                        c.commit()
                    except BaseException:
                        c.rollback()
                        raise
                workflow_recovery.commit_accounting(store, st, c, self.project, result['id'], pending)
                jobs.append(result['id'])
                if len(jobs) == 1:
                    c.execute('BEGIN IMMEDIATE')
                    try:
                        self._first_evidence(store, st, first)
                        c.commit()
                    except BaseException:
                        c.rollback()
                        raise
            c.execute('BEGIN IMMEDIATE')
            try:
                self._strict_state(store, st)
                self._fresh_checks(tuple(jobs), st)
                self._check_quota(tuple(jobs), st)
                c.commit()
            except BaseException:
                c.rollback()
                raise
            return tuple(jobs)

    def wait_third(self, jobs, node_id):
        """Record an advisory fixture hold only; never enqueue or dispatch it."""
        c, store = self.conn, orch.Store(self.project)
        self._request_checks()
        self.authority._verify_environment(orch.clock(), self.approved.digest)
        with self._locked_state(store) as st:
            self.close_facade()
            self.open_facade()
            c.execute('BEGIN IMMEDIATE')
            try:
                self._strict_state(store, st)
                self._fresh_checks(jobs, st)
                if len(st['submitted']) != 2:
                    raise ValueError('orphan or missing planner debit')
                receipts = c.execute('SELECT job FROM workflow_accounting_receipts').fetchall()
                if len(receipts) != 2 or {r[0] for r in receipts} != set(jobs):
                    raise ValueError('orphan or missing accounting receipt')
                if not c.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name='pair_quota_reservations'").fetchone():
                    raise ValueError('existing pair reservation required')
                reservations = c.execute('SELECT run_id,binding_sha256,job1,job2 FROM pair_quota_reservations').fetchall()
                if len(reservations) != 1 or tuple(reservations[0]) != (self.authority._run_id, self.approved.digest, *jobs):
                    raise ValueError('existing pair reservation differs')
                # Forbid even a transient quota insert/update/delete while the
                # existing reservation's current quota and budget are checked.
                def read_only_reservation(action, name, arg, database, source):
                    if database == 'main' and name == 'pair_quota_reservations' and action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE, sqlite3.SQLITE_DROP_TABLE):
                        return sqlite3.SQLITE_DENY
                    return self._authorizer(action, name, arg, database, source)
                c.set_authorizer(read_only_reservation)
                try:
                    self._check_quota(jobs, st)
                finally:
                    c.set_authorizer(self._authorizer)
                nodes = self.definition['nodes']
                if len(nodes) < 3 or nodes[2]['id'] != node_id or nodes[2]['depends_on']:
                    raise ValueError('third approved root required')
                digest = workflow.definition_hash(self.definition)
                key = workflow.node_key(digest, node_id)
                if c.execute('SELECT 1 FROM jobs WHERE project=? AND idem_key=?', (self.project, key)).fetchone():
                    raise ValueError('third root already submitted')
                p = common.load_project(self.project)
                if dependency_proof.collect(c, p, st, self.definition, node_id) != []:
                    raise ValueError('third root is not dependency eligible')
                wait = {'version': 1, 'status': 'waiting', 'project': self.project,
                        'definition_sha256': digest, 'node_id': node_id, 'key': key,
                        'run_id': self.authority._run_id, 'binding_sha256': self.approved.digest,
                        'jobs': list(jobs)}
                if 'intake_advisory_third_wait' in st and st['intake_advisory_third_wait'] != wait:
                    raise ValueError('conflicting advisory wait; reconciliation required')
                st['intake_advisory_third_wait'] = wait
                workflow_recovery.durable_state(store, st)
                if store.load_state().get('intake_advisory_third_wait') != wait:
                    raise ValueError('advisory wait readback mismatch')
                c.commit()
                return wait
            except BaseException:
                c.rollback()
                raise

    def reserve(self, jobs):
        c, store = self.conn, orch.Store(self.project)
        self._request_checks()
        self.authority._verify_environment(orch.clock(), self.approved.digest)
        with self._locked_state(store) as st:
            self.close_facade()
            self.open_facade()
            c.execute('BEGIN IMMEDIATE')
            try:
                self._strict_state(store, st)
                self._fresh_checks(jobs, st)
                result = self.authority.reserve_queued(c, approved_binding_sha256=self.approved.digest,
                                                       jobs=jobs, state=st, now=orch.clock())
                self._fresh_checks(jobs, st)
                c.commit()
                return result
            except BaseException:
                c.rollback()
                raise
