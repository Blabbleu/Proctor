"""Exclusive, offline mock-pair lifecycle; not a deployment entry point.

The caller must exclude other writers to the ledger, source and private stores.
An interrupted sync consumption is held permanently for operator reconciliation;
this slice never infers that an external action is safe to repeat.
"""
import hashlib
import json
import logging
import re
import sqlite3
from pathlib import Path
import time

from proctor import db, disk_capacity, lab_sync, mock_handoff, supervisor, workflow, workflow_recovery
from proctor.pair_proof import PairProof
from proctor.paired_lab import PairedLabSupervisor

log = logging.getLogger(__name__)


class RunningPairSupervisor(PairedLabSupervisor):
    def __init__(self, conn, side_ledger, root, identities, project_loader,
                 run_declaration, verify_pair, *, mock_skill_worker=False, handoff_digest=None):
        if type(mock_skill_worker) is not bool:
            raise ValueError('mock worker flag must be boolean')
        if mock_skill_worker and (type(verify_pair) is not PairProof or
                                  not verify_pair.definition.get('skill_manifest_sha256')):
            raise ValueError('mock worker requires a pinned pair')
        super().__init__(conn, side_ledger, root, identities, project_loader,
                         run_declaration, verify_pair)
        self.mock_skill_worker = mock_skill_worker
        self.handoff_digest = handoff_digest

    def launch(self, job, project, phase, mode, mounts, env, network='none',
               minutes=30, tmpfs_work=False, kind=None):
        if self.mock_skill_worker and mode == 'worker':
            if job['harness'] != 'mock' or env.get('PROCTOR_HARNESS') != 'mock':
                raise ValueError('pinned worker is mock-only')
            inputs = [Path(src) for src, dst, access in mounts
                      if dst == '/job/in' and access == 'ro']
            if len(inputs) != 1:
                raise ValueError('worker input must be mounted read-only')
            # Snapshot the public bundle, not the local/project stores. The
            # verifier and wrapper are inert scripts; skill bytes are data only.
            from proctor import skill_pin
            pin = self.verify_pair.definition['skill_manifest_sha256']
            if not isinstance(pin, str) or not re.fullmatch(r'[0-9a-f]{64}', pin):
                raise ValueError('invalid mock worker pin')
            inp = inputs[0]
            (inp / 'skill-payload.json').write_bytes(skill_pin.worker_payload(pin))
            # Informational copy only: the verifier uses the independently
            # bound launch pin embedded in the read-only wrapper, not this file.
            (inp / 'skill-pin').write_text(pin, encoding='ascii')
            wrapper = inp / 'mock-skill-wrapper.sh'
            wrapper.write_text(
                '#!/bin/bash\n'
                f'python3 /opt/proctor/mock/skill-verifier.py {pin} '
                '< /job/in/skill-payload.json > /job/out/skill-evidence.json || exit 78\n'
                'exec bash /opt/proctor/mock/original.sh\n', encoding='ascii')
            root = Path(__file__).resolve().parents[1]
            mounts = [*mounts,
                      (str(wrapper), '/opt/proctor/mock/mock.sh', 'ro'),
                      (str(root / 'runner/mock/mock.sh'), '/opt/proctor/mock/original.sh', 'ro'),
                      (str(Path(__file__).with_name('mock_skill_worker.py')),
                       '/opt/proctor/mock/skill-verifier.py', 'ro')]
        return super().launch(job, project, phase, mode, mounts, env,
                              network=network, minutes=minutes,
                              tmpfs_work=tmpfs_work, kind=kind)

    def after_worker(self, job, project, exit_code):
        # 78 is reserved by the opt-in wrapper for a failed verification. Do
        # not export or retry an attempt that never passed its input boundary.
        if self.mock_skill_worker and exit_code == 78:
            return self.finish(job['id'], 'failed', 'mock skill input verification failed', preserve=False)
        return super().after_worker(job, project, exit_code)

    def recover(self):
        # The ordinary recovery loop writes to every active job, including
        # foreign and unbound jobs. Inventory alone is appropriate here.
        return self.startup_reconcile()

    def _binding(self, proof):
        return json.dumps({'version': 1, 'jobs': list(self.pair),
                           **({'handoff': self.handoff_digest} if self.handoff_digest is not None else {}),
                           'definition': proof.definition,
                           'project_sha256': hashlib.sha256(proof._project_pin.encode()).hexdigest(),
                           'source': proof._source_pin, 'base': proof.base,
                           'identities': {k: dict(self.identities[k]) for k in self.pair},
                           'settings_sha256': hashlib.sha256(json.dumps(self.settings, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
                           'disk_policy': disk_capacity.policy(self.settings),
                           **({'mock_skill_worker': True} if self.mock_skill_worker else {})},
                          sort_keys=True, separators=(',', ':'))

    def _record(self):
        if not self.conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='running_pair_binding'").fetchone():
            return None
        rows = self.conn.execute('SELECT binding, requests FROM running_pair_binding').fetchall()
        if len(rows) != 1:
            raise ValueError('ambiguous pair binding')
        return rows[0]

    def _admit_locked(self, pending, proof):
        # Match the parent's first-admission gates but persist the run binding in
        # the *same* transaction as both real start_job calls and sync requests.
        try:
            self.conn.execute('BEGIN IMMEDIATE')
            if self._record() is not None:
                raise ValueError('run already bound')
            marks = ','.join('?' * len(supervisor.TERMINAL))
            if self.conn.execute(f"SELECT 1 FROM jobs WHERE state != 'queued' AND state NOT IN ({marks}) LIMIT 1", supervisor.TERMINAL).fetchone():
                raise ValueError('unexpected active job')
            if self.conn.execute(f'SELECT 1 FROM jobs WHERE {pending} LIMIT 1', supervisor.TERMINAL).fetchone():
                raise ValueError('cancellation pending')
            if self.conn.execute("SELECT 1 FROM requests WHERE status NOT IN ('done','error') OR status IS NULL LIMIT 1").fetchone():
                raise ValueError('pending request')
            if self.conn.execute('SELECT 1 FROM detached_launches LIMIT 1').fetchone():
                raise ValueError('detached claim')
            if self.conn.execute("SELECT 1 FROM attempts WHERE status IN ('running','lost') LIMIT 1").fetchone():
                raise ValueError('live attempt')
            if self.conn.execute('SELECT 1 FROM jobs WHERE phase_container IS NOT NULL OR current_attempt IS NOT NULL LIMIT 1').fetchone():
                raise ValueError('live claim')
            rows = tuple(db.job(self.conn, jid) for jid in self.pair)
            if any(r is None or r['state'] != 'queued' or r['cancel_requested'] or r['harness'] != 'mock' for r in rows):
                raise ValueError('pair not queued')
            for row in rows:
                project = supervisor.load_project(row['project'])
                if project['data']['copy'] or project['data']['mount_ro']:
                    raise ValueError('snapshots unsupported')
                self._identity(row, project, allow_unset=True)
            if PairProof.__call__(proof, self.conn, self.settings, rows) is not True:
                raise ValueError('pair proof failed')
            mock_handoff.verify(self.conn, self.handoff_digest, proof, self.settings, consumed=False)
            for row in rows:
                if not PairProof.verify_environment(proof) or supervisor.Supervisor.start_job(self, row) is not True or not PairProof.verify_environment(proof):
                    raise ValueError('pair start failed')
            requests = [db.meta(db.job(self.conn, jid))['sync_req'] for jid in self.pair]
            self.conn.execute('CREATE TABLE running_pair_binding (id INTEGER PRIMARY KEY CHECK(id=1), binding TEXT NOT NULL, requests TEXT NOT NULL)')
            self.conn.execute('CREATE TABLE running_pair_consumed (job TEXT PRIMARY KEY, request INTEGER NOT NULL UNIQUE)')
            for table in ('running_pair_binding', 'running_pair_consumed'):
                for operation in ('UPDATE', 'DELETE'):
                    name = table + '_no_' + operation.lower()
                    self.conn.execute(f"CREATE TRIGGER {name} BEFORE {operation} ON {table} BEGIN SELECT RAISE(ABORT, 'immutable pair evidence'); END")
            self.conn.execute("CREATE TRIGGER running_pair_binding_no_replace BEFORE INSERT ON running_pair_binding WHEN EXISTS (SELECT 1 FROM running_pair_binding) BEGIN SELECT RAISE(ABORT, 'immutable pair binding'); END")
            self.conn.execute("CREATE TRIGGER running_pair_consumed_no_replace BEFORE INSERT ON running_pair_consumed WHEN EXISTS (SELECT 1 FROM running_pair_consumed WHERE job=NEW.job OR request=NEW.request) BEGIN SELECT RAISE(ABORT, 'immutable pair consumption'); END")
            self.conn.execute('INSERT INTO running_pair_binding VALUES (1,?,?)', (self._binding(proof), json.dumps(requests)))
            self.conn.execute('COMMIT')
            return True
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute('ROLLBACK')
            return False

    def _same_run(self, record, proof):
        try:
            mock_handoff.verify(self.conn, self.handoff_digest, proof, self.settings, consumed=True)
            return record[0] == self._binding(proof) and disk_capacity.policy(self.settings) is not None and PairProof.matches_identities(proof, self.identities, self.pair) and PairProof.verify_environment(proof)
        except Exception:
            return False

    def _verified_rows(self, proof, requests):
        st = proof.state
        if 'workflow_pending' in st or workflow.capacity_waits(st):
            return False
        submitted = st.get('submitted')
        if not isinstance(submitted, list) or any(not isinstance(x, dict) for x in submitted):
            return False
        digest = workflow.definition_hash(proof.definition)
        expected = {workflow.node_key(digest, n['id']): n for n in proof.roots}
        rows = [db.job(self.conn, jid) for jid in self.pair]
        if any(r is None for r in rows) or {r['idem_key'] for r in rows} != set(expected):
            return False
        now = time.time()
        for row, rid in zip(rows, requests):
            node = expected[row['idem_key']]
            if row['project'] != proof.project['id'] or row['harness'] != 'mock' or row['base_branch'] != proof.project['base_branch'] or row['base_commit'] not in (None, proof.base):
                return False
            if db.meta(row).get('sync_req') != rid or type(rid) is not int:
                return False
            matches = self.conn.execute('SELECT id FROM jobs WHERE project=? AND idem_key=?', (row['project'], row['idem_key'])).fetchall()
            if len(matches) != 1 or matches[0][0] != row['id']:
                return False
            if not workflow_recovery.verify_receipt(self.conn, row['project'], row['idem_key'], row, st, node['title'].strip()[:120], node['goal'].strip(), [x.strip() for x in node['accept'] if x.strip()], node['role'], now, skill_pin=proof.definition.get('skill_manifest_sha256')):
                return False
            receipt = self.conn.execute('SELECT ts,lane,nonce FROM workflow_accounting_receipts WHERE project=? AND key=?', (row['project'], row['idem_key'])).fetchone()
            if receipt is None:
                return False
            ts, lane, nonce = receipt
            debit = {'job': row['id'], 'ts': ts, **({'lane': lane} if lane != 'main' else {})}
            if [x for x in submitted if x.get('job') == row['id']] != [debit]:
                return False
            disk_capacity.verify_job(self.conn, self.settings, row['project'], row['idem_key'], nonce, row['id'])
        return True

    def _consume_sync(self, job, rid):
        try:
            self.conn.execute('BEGIN IMMEDIATE')
            current = db.job(self.conn, job['id'])
            if current is None or current['cancel_requested'] or current['state'] != 'preparing' or current['step'] != 'sync':
                raise ValueError('sync job changed')
            meta = self._join_load(current['meta'])
            if (not isinstance(meta, dict) or type(rid) is not int
                    or type(meta.get('sync_req')) is not int or meta['sync_req'] != rid):
                raise ValueError('invalid sync metadata')
            rows = self.conn.execute(
                "SELECT id,job_id,kind,status,payload,result FROM requests WHERE id=? OR (job_id=? AND kind='sync')",
                (rid, job['id'])).fetchall()
            evidence = self.conn.execute(
                'SELECT job,request,path FROM lab_sync_evidence WHERE job=? OR request=?',
                (job['id'], rid)).fetchall()
            if (len(rows) != 1 or tuple(rows[0][:4]) != (rid, job['id'], 'sync', 'done')
                    or len(evidence) != 1 or tuple(evidence[0][:2]) != (job['id'], rid)):
                raise ValueError('sync not complete or ambiguous')
            payload = self._join_load(rows[0]['payload'])
            result = self._join_load(rows[0]['result'])
            if (payload != {'project': current['project']} or not isinstance(result, dict)
                    or set(result) != {'bundle', 'head', 'remote'}
                    or not isinstance(result['bundle'], str) or result['bundle'] != evidence[0][2]
                    or result['head'] != self.verify_pair.base or result['remote'] is not None):
                raise ValueError('invalid sync result')
            if not lab_sync.verify_transfer(self.conn, job['id'], rid, result):
                raise ValueError('sync evidence mismatch')
            self.conn.execute('INSERT INTO running_pair_consumed VALUES (?,?)', (job['id'], rid))
            self.conn.execute('COMMIT')
            return True
        except (ValueError, TypeError, KeyError, OSError, sqlite3.Error):
            if self.conn.in_transaction:
                self.conn.execute('ROLLBACK')
            return False

    def import_mirror(self, job, project, res):
        # Verify the actual result argument consumed by the private importer,
        # not just the earlier request read or the claimed Git head.
        from proctor.supervisor import Blocked
        try:
            rid = db.meta(job)['sync_req']
            if not lab_sync.verify_transfer(self.conn, job['id'], rid, res):
                raise ValueError('transfer mismatch')
        except (KeyError, TypeError, ValueError, OSError, sqlite3.Error) as exc:
            raise Blocked('blocked_environment', 'sync evidence unavailable') from exc
        return super().import_mirror(job, project, res)

    def tick(self):
        self.settings = supervisor.load_settings()
        try:
            record = self._record()
        except (sqlite3.Error, ValueError):
            return
        # A durable declaration is sufficient for cancellation, even if source
        # or policy has drifted; inherited finish retains its retirement checks.
        if record is not None:
            try:
                if json.loads(record[0])['jobs'] != list(self.pair):
                    return
                for jid in self.pair:
                    row = db.job(self.conn, jid)
                    if row is not None and row['cancel_requested'] and row['state'] not in supervisor.TERMINAL:
                        try:
                            self.handle_cancel(row)
                        except Exception:
                            log.exception('pair cancellation failed')
            except (ValueError, KeyError, TypeError):
                return
        if self.startup_ready is not True:
            return
        if record is None:
            return super().tick()
        proof = self.verify_pair
        if type(proof) is not PairProof or not self._same_run(record, proof):
            return
        try:
            requests = json.loads(record[1])
            if not isinstance(requests, list) or len(requests) != 2 or len(set(requests)) != 2:
                return
            with PairProof.locked(proof):
                self.conn.execute('BEGIN IMMEDIATE')
                try:
                    marks = ','.join('?' * len(supervisor.TERMINAL))
                    foreign = self.conn.execute(f"SELECT 1 FROM jobs WHERE id NOT IN (?,?) AND ((state != 'queued' AND state NOT IN ({marks})) OR phase_container IS NOT NULL OR current_attempt IS NOT NULL OR (cancel_requested != 0 AND state NOT IN ({marks}))) LIMIT 1", (*self.pair, *supervisor.TERMINAL, *supervisor.TERMINAL)).fetchone()
                    foreign_attempt = self.conn.execute("SELECT 1 FROM attempts WHERE job_id NOT IN (?,?) AND status IN ('running','lost') LIMIT 1", self.pair).fetchone()
                    foreign_detached = self.conn.execute("SELECT 1 FROM detached_launches d LEFT JOIN attempts a ON a.id=d.attempt_id WHERE a.id IS NULL OR a.job_id NOT IN (?,?) LIMIT 1", self.pair).fetchone()
                    foreign_request = self.conn.execute("SELECT 1 FROM requests WHERE (job_id IS NULL OR job_id NOT IN (?,?)) AND (status NOT IN ('done','error') OR status IS NULL) LIMIT 1", self.pair).fetchone()
                    valid = not foreign and not foreign_attempt and not foreign_detached and not foreign_request and self._same_run(record, proof) and self._verified_rows(proof, requests)
                finally:
                    self.conn.execute('ROLLBACK')
                if not valid:
                    return
                for jid, rid in zip(self.pair, requests):
                    row = db.job(self.conn, jid)
                    if row['state'] not in supervisor.ACTIVE or row['cancel_requested']:
                        continue
                    if not self._same_run(record, proof):
                        return
                    if row['step'] == 'sync':
                        if not self._consume_sync(row, rid):
                            continue
                    elif not self.conn.execute('SELECT 1 FROM running_pair_consumed WHERE job=? AND request=?', (jid, rid)).fetchone():
                        continue
                    intent = db.meta(row).get('finish_pending')
                    if intent:
                        self.finish(jid, **intent)
                    else:
                        self.guard(row, self.advance)
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute('ROLLBACK')
            log.exception('paired lifecycle held')
