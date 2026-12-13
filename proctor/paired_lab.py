"""Bounded, mock-only atomic admission for an explicitly trusted lab pair.

This slice intentionally does not advance jobs or recover an existing pair.
The caller must isolate the ledger and explicitly reconcile startup first.
"""
from proctor.pair_proof import PairProof
from proctor.lab_supervisor import LabSupervisor
from proctor import supervisor


class PairedLabSupervisor(LabSupervisor):
    def __init__(self, conn, side_ledger, root, identities, project_loader,
                 run_declaration, verify_pair):
        if (not isinstance(run_declaration, (tuple, list)) or len(run_declaration) != 2
                or any(not isinstance(j, str) or not j for j in run_declaration)
                or len(set(run_declaration)) != 2):
            raise ValueError('exactly two distinct job ids required')
        if type(verify_pair) is not PairProof:
            raise ValueError('PairProof required')
        super().__init__(conn, side_ledger, root, identities, project_loader)
        self.pair = tuple(run_declaration)
        self.verify_pair = verify_pair
        self.startup_ready = False

    def tick(self):
        # The inherited tick processes cancellations and advances active jobs
        # before admission. Neither is safe for an unverified pre-existing job.
        # This initial slice admits only; all later lifecycle work is out of scope.
        if self.startup_ready is not True:
            return
        if self.conn.execute("SELECT 1 FROM jobs WHERE state != 'queued' AND state NOT IN (%s) LIMIT 1" %
                             ','.join('?' * len(supervisor.TERMINAL)), supervisor.TERMINAL).fetchone():
            return
        if self.conn.execute("SELECT 1 FROM jobs WHERE cancel_requested != 0 AND state NOT IN (%s) LIMIT 1" %
                             ','.join('?' * len(supervisor.TERMINAL)), supervisor.TERMINAL).fetchone():
            return
        return super().tick()

    def admit_jobs(self, active, pending):
        if self.startup_ready is not True or active or self.conn.in_transaction:
            return False
        try:
            proof = self.verify_pair
            if type(proof) is not PairProof or not PairProof.matches_identities(proof, self.identities, self.pair):
                return False
            with PairProof.locked(proof):
                return self._admit_locked(pending, proof)
        except Exception:
            return False

    def _admit_locked(self, pending, proof):
        try:
            self.conn.execute('BEGIN IMMEDIATE')
            if self.conn.execute("SELECT 1 FROM jobs WHERE state != 'queued' AND state NOT IN (%s) LIMIT 1" %
                                 ','.join('?' * len(supervisor.TERMINAL)), supervisor.TERMINAL).fetchone():
                raise ValueError('unexpected active or pending job')
            if self.conn.execute(f'SELECT 1 FROM jobs WHERE {pending} LIMIT 1', supervisor.TERMINAL).fetchone():
                raise ValueError('cancellation pending')
            if self.conn.execute("SELECT 1 FROM requests WHERE status NOT IN ('done','error') OR status IS NULL LIMIT 1").fetchone():
                raise ValueError('pending request')
            if self.conn.execute('SELECT 1 FROM detached_launches LIMIT 1').fetchone():
                raise ValueError('detached claim')
            if self.conn.execute("SELECT 1 FROM attempts WHERE status IN ('running','lost') LIMIT 1").fetchone():
                raise ValueError('live attempt')
            if self.conn.execute("SELECT 1 FROM jobs WHERE phase_container IS NOT NULL OR current_attempt IS NOT NULL LIMIT 1").fetchone():
                raise ValueError('live job claim')
            rows = tuple(self.conn.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone() for jid in self.pair)
            if any(row is None or row['state'] != 'queued' or row['cancel_requested'] or row['harness'] != 'mock' for row in rows):
                raise ValueError('pair not queued mock jobs')
            for row in rows:
                self._identity(row, supervisor.load_project(row['project']), allow_unset=True)
            if PairProof.__call__(proof, self.conn, self.settings, rows) is not True:
                raise ValueError('pair not verified')
            for row in rows:
                if not PairProof.verify_environment(proof):
                    raise ValueError('project or source changed before start')
                if super().start_job(row) is not True:
                    raise ValueError('pair start failed')
                if not PairProof.verify_environment(proof):
                    raise ValueError('project or source changed during start')
            self.conn.execute('COMMIT')
            return True
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute('ROLLBACK')
            return False
