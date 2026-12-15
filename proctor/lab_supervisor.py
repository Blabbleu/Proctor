"""Explicitly constructed isolated lab supervisor; never selected by the CLI.

The caller owns the separate ledger, private root, trusted identity map and
project loader, and must exclude concurrent writers. This is not a sandbox or
an authorization to use production sources, broker, services or providers.
"""
import json
import contextlib
import hashlib
import subprocess
import math
import os
import re
import secrets
import sqlite3
from types import MappingProxyType

from proctor import db, private_git_lab
from proctor.common import JOB_ID_RE, now, read_regular_bytes
from proctor.supervisor import Blocked, Supervisor


class LabSupervisor(Supervisor):
    def __init__(self, conn, side_ledger, root, identities, project_loader):
        if conn is side_ledger:
            raise ValueError('lab side ledger must be separate')
        main_paths = {r[2] for r in conn.execute('PRAGMA database_list') if r[2]}
        side_paths = {r[2] for r in side_ledger.execute('PRAGMA database_list') if r[2]}
        main_files = {(os.stat(p).st_dev, os.stat(p).st_ino) for p in main_paths}
        side_files = {(os.stat(p).st_dev, os.stat(p).st_ino) for p in side_paths}
        if main_files & side_files:
            raise ValueError('lab side ledger must be separate')
        if not callable(project_loader):
            raise ValueError('trusted project loader required')
        copied = json.loads(json.dumps(identities))
        if not isinstance(copied, dict):
            raise ValueError('trusted job identities required')
        for jid, identity in copied.items():
            private_git_lab._identity(identity)
            if jid != identity['job']:
                raise ValueError('job identity mismatch')
        self.conn = conn
        self.side_ledger = side_ledger
        self.root = root
        self.identities = MappingProxyType({k: MappingProxyType(v) for k, v in copied.items()})
        self.project_loader = project_loader

    def mirror(self, pid):
        raise Blocked('blocked_environment', 'lab jobs cannot access shared mirrors')

    def _identity(self, job, project=None, allow_unset=False):
        try:
            identity = dict(self.identities[job['id']])
            current = db.job(self.conn, job['id'])
            if current is None:
                raise ValueError('missing authoritative job')
            for key in ('id', 'project', 'base_branch', 'base_commit', 'idem_key'):
                if job[key] != current[key]:
                    raise ValueError('stale job')
            branch_unset = allow_unset and current['state'] == 'queued' and current['base_branch'] is None
            if (current['project'] != identity['project']
                    or (current['base_branch'] != identity['branch'] and not branch_unset)
                    or (current['base_commit'] != identity['base'] and not (allow_unset and current['base_commit'] is None))):
                raise ValueError('job identity drift')
            trusted = self.project_loader(identity['project'])
            for p in (trusted,) if project is None else (trusted, project):
                if (p['id'] != identity['project'] or p['base_branch'] != identity['branch']
                        or p['source']['path'] != identity['source']):
                    raise ValueError('project identity drift')
            return identity
        except (KeyError, IndexError, TypeError, ValueError, sqlite3.Error) as exc:
            raise Blocked('blocked_environment', 'lab identity missing or changed') from exc

    def job_mirror(self, job):
        identity = self._identity(job)
        try:
            return private_git_lab.resolve(self.side_ledger, self.root, identity)
        except private_git_lab.PrivateGitError as exc:
            raise Blocked('blocked_environment', 'lab private store unavailable') from exc

    def import_mirror(self, job, project, res):
        identity = self._identity(job, project, allow_unset=True)
        if res.get('head') != identity['base']:
            raise Blocked('blocked_environment', 'lab reported base changed')
        try:
            mirror = private_git_lab.import_bundle(self.side_ledger, self.root, res['bundle'], identity)
        except (private_git_lab.PrivateGitError, KeyError, TypeError) as exc:
            raise Blocked('blocked_environment', 'lab private import failed') from exc
        return mirror, identity['base']

    def step_sync(self, job, project):
        self._identity(job, project, allow_unset=True)
        return super().step_sync(job, project)

    def ensure_project_image(self, job, project):
        self._identity(job, project)
        self.job_mirror(job)
        return super().ensure_project_image(job, project)

    def enable_sibling_join_evidence(self, jobs):
        """Opt in to fixture-only launch pins; caller must exclude all writers.

        This does not initiate a join, validate joined content, or authorize
        publication. Interrupted launches are held rather than retried.
        """
        jobs = tuple(jobs)
        if (len(jobs) != 2 or len(set(jobs)) != 2
                or jobs != tuple(getattr(self, 'pair', ()))
                or any(j not in self.identities for j in jobs)):
            raise ValueError('exact mock pair required')
        self.side_ledger.executescript("""
            CREATE TABLE IF NOT EXISTS lab_join_launches (
              job TEXT PRIMARY KEY, binding TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS lab_join_results (
              job TEXT PRIMARY KEY, attempt TEXT NOT NULL, checks TEXT NOT NULL
            );
            CREATE TRIGGER IF NOT EXISTS lab_join_results_no_update
              BEFORE UPDATE ON lab_join_results BEGIN
                SELECT RAISE(ABORT, 'immutable join result'); END;
            CREATE TRIGGER IF NOT EXISTS lab_join_results_no_delete
              BEFORE DELETE ON lab_join_results BEGIN
                SELECT RAISE(ABORT, 'immutable join result'); END;
            CREATE TRIGGER IF NOT EXISTS lab_join_results_no_replace
              BEFORE INSERT ON lab_join_results
              WHEN EXISTS (SELECT 1 FROM lab_join_results WHERE job=NEW.job)
              BEGIN SELECT RAISE(ABORT, 'immutable join result'); END;
            CREATE TRIGGER IF NOT EXISTS lab_join_launches_no_update
              BEFORE UPDATE ON lab_join_launches BEGIN
                SELECT RAISE(ABORT, 'immutable join launch'); END;
            CREATE TRIGGER IF NOT EXISTS lab_join_launches_no_delete
              BEFORE DELETE ON lab_join_launches BEGIN
                SELECT RAISE(ABORT, 'immutable join launch'); END;
            CREATE TRIGGER IF NOT EXISTS lab_join_launches_no_replace
              BEFORE INSERT ON lab_join_launches
              WHEN EXISTS (SELECT 1 FROM lab_join_launches WHERE job=NEW.job)
              BEGIN SELECT RAISE(ABORT, 'immutable join launch'); END;
        """)
        self._ensure_join_schema()
        self._join_evidence_jobs = jobs

    @staticmethod
    def _join_json(value):
        return json.dumps(value, sort_keys=True, separators=(',', ':'))

    @staticmethod
    def _join_load(raw):
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('duplicate launch pin key')
                result[key] = value
            return result
        def nonfinite(_):
            raise ValueError('nonfinite launch pin value')
        return json.loads(raw, object_pairs_hook=unique, parse_constant=nonfinite)

    def _join_pair_policy(self, project):
        from proctor.pair_proof import PairProof
        proof = getattr(self, 'verify_pair', None)
        if (type(proof) is not PairProof or not PairProof.verify_environment(proof)
                or not PairProof.matches_identities(proof, self.identities, self._join_evidence_jobs)):
            raise ValueError('pair source, base or identity changed')
        policy = self._join_json(project)
        record = self.conn.execute('SELECT binding FROM running_pair_binding').fetchall()
        if len(record) != 1:
            raise ValueError('missing launch admission binding')
        pair = json.loads(record[0][0])
        if (pair['jobs'] != list(self._join_evidence_jobs) or pair['base'] != proof.base
                or pair['project_sha256'] != hashlib.sha256(policy.encode()).hexdigest()
                or self._join_json(self.project_loader(project['id'])) != policy
                or not isinstance(project['checks'], list) or not project['checks']):
            raise ValueError('launch policy differs from admission')
        return policy

    def _join_consumed_sync(self, proof, requests):
        """Independently recheck the consumed dispatch against mutable requests.

        This is an offline, exclusive-writer fixture proof, not a defense
        against a writer able to replace the ledgers or transfer files.
        """
        from proctor import lab_sync
        for jid, rid in zip(self._join_evidence_jobs, requests):
            job = db.job(self.conn, jid)
            meta = self._join_load(job['meta'])
            if not isinstance(meta, dict) or type(meta.get('sync_req')) is not int or meta['sync_req'] != rid:
                raise ValueError('sync metadata changed')
            consumed = self.conn.execute(
                'SELECT job,request FROM running_pair_consumed WHERE job=? OR request=?', (jid, rid)).fetchall()
            evidence = self.conn.execute(
                'SELECT job,request,path,size,sha256 FROM lab_sync_evidence WHERE job=? OR request=?', (jid, rid)).fetchall()
            rows = self.conn.execute(
                "SELECT id,job_id,kind,status,payload,result FROM requests WHERE id=? OR (job_id=? AND kind='sync')",
                (rid, jid)).fetchall()
            if (len(consumed) != 1 or tuple(consumed[0]) != (jid, rid)
                    or len(evidence) != 1 or tuple(evidence[0][:2]) != (jid, rid)
                    or len(rows) != 1 or tuple(rows[0][:4]) != (rid, jid, 'sync', 'done')):
                raise ValueError('sync consumption or dispatch is ambiguous')
            payload = self._join_load(rows[0][4])
            result = self._join_load(rows[0][5])
            if (payload != {'project': job['project']}
                    or not isinstance(result, dict) or set(result) != {'bundle', 'head', 'remote'}
                    or not isinstance(result['bundle'], str) or result['bundle'] != evidence[0][2]
                    or result['head'] != proof.base or result['remote'] is not None
                    or not lab_sync.verify_transfer(self.conn, jid, rid, result)):
                raise ValueError('consumed sync result changed')

    def _join_admission_evidence(self, project):
        from proctor import disk_capacity
        from proctor.pair_proof import PairProof
        from proctor.running_pair import RunningPairSupervisor
        from proctor.supervisor import load_settings
        proof = getattr(self, 'verify_pair', None)
        try:
            if (type(proof) is not PairProof or tuple(self.pair) != self._join_evidence_jobs
                    or not PairProof.verify_environment(proof)
                    or not PairProof.matches_identities(proof, self.identities, self._join_evidence_jobs)):
                raise ValueError('pair source, base or identity changed')
            policy = self._join_json(project)
            records = self.conn.execute('SELECT binding,requests FROM running_pair_binding').fetchall()
            if (len(records) != 1
                    or records[0][0] != RunningPairSupervisor._binding(self, proof)
                    or disk_capacity.policy(self.settings) is None
                    or self._join_json(load_settings()) != self._join_json(self.settings)
                    or self._join_json(self.project_loader(project['id'])) != policy
                    or policy != proof._project_pin
                    or not isinstance(project['checks'], list) or not project['checks']):
                raise ValueError('launch policy differs from admission')
            requests = self._join_load(records[0][1])
            if (not isinstance(requests, list) or len(requests) != 2
                    or any(type(r) is not int for r in requests) or len(set(requests)) != 2):
                raise ValueError('invalid admission requests')
            # A scheduler tick already holds this read-only proof lock. Independent
            # join callers must acquire it to recheck durable accounting too.
            lock = contextlib.nullcontext() if proof.state is not None and proof.store._held else PairProof.locked(proof)
            with lock:
                if not RunningPairSupervisor._verified_rows(self, proof, requests):
                    raise ValueError('admission accounting changed')
                self._join_consumed_sync(proof, requests)
            return policy
        except Exception as exc:
            raise ValueError('pair admission evidence invalid or stale') from exc

    def _pin_sibling_launch(self, job, project, stage, commit):
        try:
            self._identity(job, project)
            current = db.job(self.conn, job['id'])
            if (current['harness'] != 'mock' or current['cancel_requested']
                    or current['candidate_commit'] != commit
                    or current['round'] != job['round']
                    or stage != f"validate-r{current['round']}"
                    or not isinstance(commit, str)
                    or not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', commit)):
                raise ValueError('invalid sibling launch')
            if self.conn.execute('SELECT 1 FROM checks WHERE job_id=? AND stage=? LIMIT 1', (job['id'], stage)).fetchone():
                raise ValueError('validation phase already has evidence')
            policy = self._join_pair_policy(project)
            binding = {'job': job['id'], 'idem_key': current['idem_key'],
                       'role': db.meta(current).get('role'), 'base': current['base_commit'],
                       'candidate': commit, 'round': current['round'], 'stage': stage,
                       'attempt': f"{job['id']}-a{current['attempt_seq'] + 1}",
                       'seq': current['attempt_seq'] + 1, 'policy': policy,
                       'launch_id': secrets.token_hex(32)}
            self.side_ledger.execute('INSERT INTO lab_join_launches(job,binding) VALUES (?,?)',
                                     (job['id'], self._join_json(binding)))
        except (KeyError, IndexError, TypeError, ValueError, sqlite3.Error) as exc:
            raise Blocked('blocked_environment', 'sibling check launch cannot be pinned') from exc

    def _seal_sibling_result(self, job, stage, commit):
        try:
            records = self.side_ledger.execute('SELECT binding FROM lab_join_launches WHERE job=?',
                                               (job['id'],)).fetchall()
            if len(records) != 1:
                raise ValueError('missing launch pin')
            pin = self._join_load(records[0][0])
            current = db.job(self.conn, job['id'])
            attempt = self.conn.execute('SELECT status,exit_code,ended_at FROM attempts WHERE id=? AND job_id=?',
                                        (pin['attempt'], job['id'])).fetchone()
            if (pin['stage'] != stage or pin['candidate'] != commit
                    or current['current_attempt'] != pin['attempt']
                    or current['attempt_seq'] != pin['seq'] or current['cancel_requested']
                    or attempt is None or tuple(attempt[:2]) != ('ok', 0) or attempt[2] is None
                    or self._join_pair_policy(self.project_loader(current['project'])) != pin['policy']):
                raise ValueError('attempt changed before collection')
            checks = [list(r) for r in self.conn.execute(
                'SELECT * FROM checks WHERE job_id=? AND stage=? ORDER BY id', (job['id'], stage))]
            if not checks:
                raise ValueError('empty check collection')
            self.side_ledger.execute('INSERT INTO lab_join_results(job,attempt,checks) VALUES (?,?,?)',
                                     (job['id'], pin['attempt'], self._join_json(checks)))
        except (KeyError, IndexError, TypeError, ValueError, sqlite3.Error) as exc:
            raise Blocked('blocked_environment', 'sibling check collection cannot be sealed') from exc

    def verify_sibling_join_evidence(self, jobs):
        """Recheck exact launch, attempts, results and private refs before join.

        This is a read-only offline fixture gate, not a security boundary
        against a writer of either ledger or its Git stores.
        """
        try:
            if tuple(jobs) != self._join_evidence_jobs:
                raise ValueError('pair changed')
            self._join_admission_evidence(self.project_loader(self.verify_pair.project['id']))
            records = self.side_ledger.execute('SELECT job,binding FROM lab_join_launches').fetchall()
            if len(records) != 2 or {r[0] for r in records} != set(jobs):
                raise ValueError('incomplete pair launches')
            for jid, raw in records:
                pin = self._join_load(raw)
                row = db.job(self.conn, jid)
                project = self.project_loader(row['project'])
                self._identity(row, project)
                if (pin['job'] != jid or pin['idem_key'] != row['idem_key']
                        or not isinstance(pin['launch_id'], str)
                        or not re.fullmatch(r'[0-9a-f]{64}', pin['launch_id'])
                        or pin['role'] != db.meta(row).get('role')
                        or pin['policy'] != self._join_pair_policy(project)
                        or row['harness'] != 'mock' or row['cancel_requested']
                        or row['base_commit'] != pin['base']
                        or row['candidate_commit'] != pin['candidate']
                        or row['round'] != pin['round']
                        or row['current_attempt'] != pin['attempt']
                        or row['attempt_seq'] != pin['seq']
                        or row['phase_container'] is not None
                        or row['step'] != 'publish' or row['state'] != 'publishing'):
                    raise ValueError('sibling identity drift')
                attempt = self.conn.execute(
                    'SELECT job_id,seq,round,kind,status,exit_code,ended_at FROM attempts WHERE id=?',
                    (pin['attempt'],)).fetchone()
                if (attempt is None or tuple(attempt[:6]) !=
                        (jid, pin['seq'], pin['round'], pin['stage'], 'ok', 0)
                        or attempt[6] is None):
                    raise ValueError('validation attempt not successful')
                checks = self.conn.execute(
                    'SELECT name,command,required,commit_sha,exit_code,status FROM checks '
                    'WHERE job_id=? AND stage=? ORDER BY id', (jid, pin['stage'])).fetchall()
                expected = [(c['name'], c['command'], int(c.get('required', True)),
                             pin['candidate'], 0, 'pass') for c in project['checks']]
                if not expected or [tuple(c) for c in checks] != expected:
                    raise ValueError('validation results do not match launch policy')
                sealed = self.side_ledger.execute('SELECT attempt,checks FROM lab_join_results WHERE job=?', (jid,)).fetchall()
                all_checks = [list(r) for r in self.conn.execute(
                    'SELECT * FROM checks WHERE job_id=? AND stage=? ORDER BY id', (jid, pin['stage']))]
                if (len(sealed) != 1 or sealed[0][0] != pin['attempt']
                        or sealed[0][1] != self._join_json(all_checks)):
                    raise ValueError('check collection was replayed or changed')
                mirror = self.job_mirror(row)
                ref = f"refs/proctor/{jid}/r{pin['round']}"
                result = subprocess.run(['git', '--no-replace-objects', '--git-dir', str(mirror),
                                         'rev-parse', '--verify', ref + '^{commit}'],
                                        env={'PATH': '/usr/bin:/bin', 'HOME': '/dev/null',
                                             'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
                                             'GIT_TERMINAL_PROMPT': '0'},
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20, check=True)
                if result.stdout.decode('ascii').strip() != pin['candidate']:
                    raise ValueError('candidate ref drift')
        except (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError,
                UnicodeError, sqlite3.Error, subprocess.SubprocessError) as exc:
            raise Blocked('blocked_environment', 'sibling join evidence invalid or stale') from exc
        return True

    def join_verified_siblings(self, left_job, right_job, repo, left_ref, right_ref, lab_ref):
        """Join only the pinned mock siblings; the caller excludes writers.

        The private join repository is caller-supplied, but its source refs,
        both commits and scoped paths are rechecked by lab_join itself. This
        experimental entry point is not used by the scheduler or CLI.
        """
        from proctor import lab_join, workflow
        try:
            if (left_job == right_job or {left_job, right_job} != set(self._join_evidence_jobs)):
                raise ValueError('wrong sibling jobs')
            self.verify_sibling_join_evidence(self._join_evidence_jobs)
            proof = self.verify_pair
            digest = workflow.definition_hash(proof.definition)
            nodes = {workflow.node_key(digest, node['id']): node for node in proof.roots}
            pins = {}
            for jid in (left_job, right_job):
                row = db.job(self.conn, jid)
                pin = self._join_load(self.side_ledger.execute(
                    'SELECT binding FROM lab_join_launches WHERE job=?', (jid,)).fetchone()[0])
                node = nodes[row['idem_key']]
                if pin['role'] != node['role'] or db.meta(row).get('role') != node['role']:
                    raise ValueError('workflow role drift')
                pins[jid] = (pin, proof.project['roles'][node['role']]['paths'])
            left, left_paths = pins[left_job]
            right, right_paths = pins[right_job]
            if left['base'] != right['base'] or left['base'] != proof.base:
                raise ValueError('base drift')
        except (AttributeError, KeyError, IndexError, TypeError, ValueError, sqlite3.Error) as exc:
            raise Blocked('blocked_environment', 'verified sibling join refused') from exc
        result = lab_join.join(repo, left["base"], left_ref, left["candidate"], left_paths,
                               right_ref, right["candidate"], right_paths, lab_ref)
        binding = {"result": result, "jobs": [left_job, right_job], "siblings": self._sibling_snapshot()}
        raw = self._join_json(binding)
        existing = self.side_ledger.execute("SELECT binding FROM lab_verified_joins WHERE commit_sha=?", (result["commit"],)).fetchone()
        if existing is None:
            self.side_ledger.execute("INSERT INTO lab_verified_joins VALUES (?,?)", (result["commit"], raw))
        elif existing[0] != raw:
            raise Blocked("blocked_environment", "joined evidence changed")
        return result

    def _ensure_join_schema(self):
        for table, key in (("lab_verified_joins", "commit_sha"), ("lab_joined_checks", "job"),
                           ("lab_joined_launches", "job"), ("lab_joined_results", "job"),
                           ("lab_joined_admissions", "job")):
            self.side_ledger.execute("CREATE TABLE IF NOT EXISTS " + table + " (" + key + " TEXT PRIMARY KEY, binding TEXT NOT NULL)")
            for operation in ("UPDATE", "DELETE"):
                self.side_ledger.execute("CREATE TRIGGER IF NOT EXISTS " + table + "_no_" + operation.lower() +
                    " BEFORE " + operation + " ON " + table + " BEGIN SELECT RAISE(ABORT, \"immutable lab evidence\"); END")
            self.side_ledger.execute("CREATE TRIGGER IF NOT EXISTS " + table + "_no_replace BEFORE INSERT ON " + table +
                " WHEN EXISTS (SELECT 1 FROM " + table + " WHERE " + key + "=NEW." + key +
                ") BEGIN SELECT RAISE(ABORT, \"immutable lab evidence\"); END")

    def _sibling_snapshot(self):
        return {table: [list(row) for row in self.side_ledger.execute("SELECT * FROM " + table + " ORDER BY job")]
                for table in ("lab_join_launches", "lab_join_results")}

    def _verified_join(self, gate, commit):
        if (gate.conn is not self.conn or gate.side_ledger is not self.side_ledger
                or not isinstance(commit, str) or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", commit)):
            raise ValueError("joined check must use the original ledgers and exact commit")
        gate.verify_sibling_join_evidence(gate._join_evidence_jobs)
        rows = self.side_ledger.execute("SELECT binding FROM lab_verified_joins WHERE commit_sha=?", (commit,)).fetchall()
        if len(rows) != 1:
            raise ValueError("missing verified join")
        joined = self._join_load(rows[0][0])
        result = joined["result"]
        jobs = joined["jobs"]
        if not isinstance(jobs, list) or len(jobs) != 2 or set(jobs) != set(gate._join_evidence_jobs):
            raise ValueError("verified join jobs changed")
        pins = [self._join_load(self.side_ledger.execute(
            "SELECT binding FROM lab_join_launches WHERE job=?", (jid,)).fetchone()[0]) for jid in jobs]
        if (result["commit"] != commit or result["base"] != gate.verify_pair.base
                or result["parents"] != [pin["candidate"] for pin in pins]
                or joined["siblings"] != gate._sibling_snapshot() or result["landing_allowed"] is not False):
            raise ValueError("verified join evidence changed")
        return joined

    def _joined_object(self, job, joined, mirror=None):
        result = joined["result"]
        if mirror is None:
            mirror = self.job_mirror(job)
        proc = subprocess.run(["git", "--no-replace-objects", "--git-dir", str(mirror), "show", "-s",
                               "--format=%H%n%P%n%T", result["commit"]],
                              env={"PATH": "/usr/bin:/bin", "HOME": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
                                   "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20, check=True)
        if proc.stdout.decode("ascii").splitlines() != [result["commit"], " ".join(result["parents"]), result["tree"]]:
            raise ValueError("joined object or parents changed")

    def joined_validation_id(self, gate, commit):
        """Stable per pair run, independent of the joined SHA or policy."""
        try:
            self._verified_join(gate, commit)
            jobs = list(gate._join_evidence_jobs)
            if len(jobs) != 2 or len(set(jobs)) != 2:
                raise ValueError('exact pair required')
            key = self._join_json({'project': gate.verify_pair.project['id'], 'jobs': sorted(jobs)})
            # Match CLI and Office IDs without consulting today's clock on replay.
            # Non-calendar fixture IDs use a reserved date. The full binding,
            # not this short display ID, must match before reusing a reservation.
            first = min(jobs)
            prefix = first[:6] if JOB_ID_RE.fullmatch(first) else 'j0000-'
            return prefix + hashlib.sha256(key.encode()).hexdigest()[:6]
        except (AttributeError, KeyError, TypeError, ValueError, sqlite3.Error) as exc:
            raise Blocked('blocked_environment', 'joined admission identity invalid') from exc

    def _joined_admission_binding(self, gate, commit):
        joined = self._verified_join(gate, commit)
        jid = self.joined_validation_id(gate, commit)
        project = self.project_loader(gate.verify_pair.project['id'])
        original = db.job(self.conn, joined['jobs'][0])
        if original is None:
            raise ValueError('missing sibling')
        fields = {'id': jid, 'project': project['id'], 'title': 'joined validation',
                  'goal': 'offline only', 'acceptance': '[]', 'harness': 'mock', 'model': 'mock',
                  'idem_key': 'joined:' + jid, 'created_at': original['created_at'],
                  'deadline': original['deadline'], 'base_branch': project['base_branch'],
                  'base_commit': joined['result']['base'], 'candidate_commit': commit, 'image': original['image']}
        return {'job': jid, 'fields': fields, 'join': joined, 'policy': self._join_json(project)}

    def _check_joined_admission(self, gate, commit):
        binding = self._joined_admission_binding(gate, commit)
        jid = binding['job']
        rows = self.side_ledger.execute('SELECT binding FROM lab_joined_admissions WHERE job=?', (jid,)).fetchall()
        job = db.job(self.conn, jid)
        if (len(rows) != 1 or rows[0][0] != self._join_json(binding) or job is None
                or any(job[key] != value for key, value in binding['fields'].items())
                or job['cancel_requested'] or len(self.conn.execute(
                    'SELECT id FROM jobs WHERE idem_key=?', (binding['fields']['idem_key'],)).fetchall()) != 1):
            raise ValueError('joined admission missing, ambiguous or changed')
        return binding

    def _joined_pristine(self, jid):
        job = db.job(self.conn, jid)
        return (job is not None and job['state'] == 'validating' and job['step'] == 'validate'
                and job['round'] == 0 and job['attempt_seq'] == 0
                and job['current_attempt'] is None and job['phase_container'] is None
                and not self._joined_orphan_activity(jid)
                and not any(self.side_ledger.execute('SELECT 1 FROM ' + table + ' WHERE job=? LIMIT 1', (jid,)).fetchone()
                            for table in ('lab_joined_launches', 'lab_joined_results')))

    def _joined_orphan_activity(self, jid):
        tables = ('attempts', 'checks', 'requests', 'usage', 'tokens', 'events', 'outbox', 'gateway_blocks')
        if any(self.conn.execute('SELECT 1 FROM ' + table + ' WHERE job_id=? LIMIT 1', (jid,)).fetchone()
               for table in tables):
            return True
        if self.conn.execute('SELECT 1 FROM detached_launches WHERE substr(attempt_id,1,?)=? LIMIT 1',
                             (len(jid) + 2, jid + '-a')).fetchone():
            return True
        for table in ('workflow_disk_claims', 'workflow_accounting_receipts'):
            present = self.conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            if present and self.conn.execute('SELECT 1 FROM ' + table + ' WHERE job=? LIMIT 1', (jid,)).fetchone():
                return True
        return False

    def admit_joined_validation(self, gate, commit):
        """Reserve then insert one validation-only job; interrupted writes hold.

        The lab caller must exclude all writers to both ledgers and private Git
        stores. A reservation without its exact job is never auto-repaired.
        """
        try:
            self._ensure_join_schema()
            binding = self._joined_admission_binding(gate, commit)
            jid, fields = binding['job'], binding['fields']
            identity = dict(self.identities[jid])
            if (identity != {'job': jid, 'project': fields['project'],
                             'source': gate.verify_pair.project['source']['path'],
                             'base': fields['base_commit'], 'branch': fields['base_branch']}):
                raise ValueError('joined private identity changed')
            mirror = private_git_lab.resolve(self.side_ledger, self.root, identity)
            self._joined_object(None, binding['join'], mirror)
            rows = self.side_ledger.execute('SELECT binding FROM lab_joined_admissions WHERE job=?', (jid,)).fetchall()
            if rows:
                self._check_joined_admission(gate, commit)
                # Only a pristine replay may be returned to the caller. Once
                # launch begins, hold rather than risk a second side effect.
                if not self._joined_pristine(jid):
                    raise ValueError('joined admission has activity')
                return jid
            if (db.job(self.conn, jid) is not None or self.conn.execute(
                    'SELECT 1 FROM jobs WHERE idem_key=?', (fields['idem_key'],)).fetchone()
                    or self._joined_orphan_activity(jid)
                    or any(self.side_ledger.execute('SELECT 1 FROM ' + table + ' WHERE job=? LIMIT 1', (jid,)).fetchone()
                           for table in ('lab_joined_checks', 'lab_joined_launches', 'lab_joined_results'))):
                raise ValueError('orphan joined job')
            self.side_ledger.execute('INSERT INTO lab_joined_admissions VALUES (?,?)', (jid, self._join_json(binding)))
            keys = list(fields)
            self.conn.execute('INSERT INTO jobs (' + ','.join(keys) + ',state,step) VALUES (' +
                              ','.join('?' for _ in keys) + ", 'validating', 'validate')",
                              tuple(fields[k] for k in keys))
            self._check_joined_admission(gate, commit)
            return jid
        except (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError, UnicodeError,
                sqlite3.Error, subprocess.SubprocessError, private_git_lab.PrivateGitError) as exc:
            raise Blocked('blocked_environment', 'joined validation admission refused') from exc

    def enable_joined_check_evidence(self, gate, jid, commit):
        # Opt in one independent mock check to a recorded offline join.
        try:
            self._ensure_join_schema()
            joined = self._verified_join(gate, commit)
            if self._check_joined_admission(gate, commit)['job'] != jid:
                raise ValueError('joined job not admitted')
            job = db.job(self.conn, jid)
            project = self.project_loader(job["project"])
            self._identity(job, project)
            if (jid in gate._join_evidence_jobs or job["harness"] != "mock"
                    or job["candidate_commit"] != commit or job["cancel_requested"]
                    or self._join_json(project) != gate._join_pair_policy(project)):
                raise ValueError("joined job identity or policy changed")
            self._joined_object(job, joined)
            pin = {"job": jid, "commit": commit, "join": joined, "policy": self._join_json(project)}
            raw = self._join_json(pin)
            row = self.side_ledger.execute("SELECT binding FROM lab_joined_checks WHERE job=?", (jid,)).fetchone()
            if row is None:
                self.side_ledger.execute("INSERT INTO lab_joined_checks VALUES (?,?)", (jid, raw))
            elif row[0] != raw:
                raise ValueError("joined check pin changed")
            self._joined_gate, self._joined_job = gate, jid
        except (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError, UnicodeError,
                sqlite3.Error, subprocess.SubprocessError) as exc:
            raise Blocked("blocked_environment", "joined check evidence invalid") from exc

    def _guard_pinned_check(self, job, stage):
        if not stage.startswith("validate-"):
            return
        present = self.side_ledger.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lab_verified_joins'").fetchone()
        if (present and self.side_ledger.execute('SELECT 1 FROM lab_verified_joins WHERE commit_sha=?',
                                                 (job['candidate_commit'],)).fetchone()
                and job['id'] != getattr(self, '_joined_job', None)):
            raise Blocked('blocked_environment', 'joined validation not enabled')
        for table, enabled in (("lab_joined_admissions", job["id"] == getattr(self, "_joined_job", None)),
                               ("lab_join_launches", job["id"] in getattr(self, "_join_evidence_jobs", ())),
                               ("lab_joined_checks", job["id"] == getattr(self, "_joined_job", None)),
                               ("lab_joined_launches", job["id"] == getattr(self, "_joined_job", None))):
            present = self.side_ledger.execute("SELECT 1 FROM sqlite_master WHERE type=? AND name=?", ("table", table)).fetchone()
            if present and self.side_ledger.execute("SELECT 1 FROM " + table + " WHERE job=?", (job["id"],)).fetchone() and not enabled:
                raise Blocked("blocked_environment", "pinned lab check not enabled")

    def _joined_check_binding(self, job, project, commit, gate=None):
        if gate is None:
            gate = self._joined_gate
        rows = self.side_ledger.execute("SELECT binding FROM lab_joined_checks WHERE job=?", (job["id"],)).fetchall()
        if len(rows) != 1:
            raise ValueError("missing joined check pin")
        pin = self._join_load(rows[0][0])
        joined = self._verified_join(gate, commit)
        if self._check_joined_admission(gate, commit)['job'] != job['id']:
            raise ValueError('joined job admission changed')
        current = db.job(self.conn, job["id"])
        self._identity(current, project)
        if (pin != {"job": job["id"], "commit": commit, "join": joined, "policy": self._join_json(project)}
                or current["harness"] != "mock" or current["candidate_commit"] != commit
                or current["cancel_requested"] or self._join_json(project) != gate._join_pair_policy(project)):
            raise ValueError("joined check binding changed")
        self._joined_object(current, joined)
        return pin

    def _pin_joined_launch(self, job, project, stage, commit):
        try:
            binding = self._joined_check_binding(job, project, commit)
            current = db.job(self.conn, job["id"])
            if (not self._joined_pristine(job['id'])
                    or current["state"] != "validating" or current["step"] != "validate"
                    or stage != "validate-r" + str(current["round"]) or current["phase_container"] is not None
                    or self.conn.execute("SELECT 1 FROM checks WHERE job_id=? AND stage=?", (job["id"], stage)).fetchone()):
                raise ValueError("joined validation already in flight or collected")
            seq = current["attempt_seq"] + 1
            pin = {"job": job["id"], "attempt": job["id"] + "-a" + str(seq), "seq": seq,
                   "round": current["round"], "stage": stage, "candidate": commit,
                   "idem_key": current["idem_key"], "base": current["base_commit"], "image": current["image"],
                   "binding": binding, "launch_id": secrets.token_hex(32)}
            self.side_ledger.execute("INSERT INTO lab_joined_launches VALUES (?,?)", (job["id"], self._join_json(pin)))
        except (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError, UnicodeError,
                sqlite3.Error, subprocess.SubprocessError) as exc:
            raise Blocked("blocked_environment", "joined launch cannot be pinned") from exc

    def _joined_report_binding(self, job, stage, commit, project):
        rows = self.side_ledger.execute("SELECT binding FROM lab_joined_launches WHERE job=?", (job["id"],)).fetchall()
        if len(rows) != 1:
            raise ValueError("missing joined launch")
        pin = self._join_load(rows[0][0])
        current = db.job(self.conn, job["id"])
        binding = self._joined_check_binding(current, project, commit)
        attempt = self.conn.execute("SELECT job_id,seq,round,kind,status,exit_code,ended_at FROM attempts WHERE id=?", (pin["attempt"],)).fetchone()
        if (pin["binding"] != binding or pin["job"] != job["id"] or pin["stage"] != stage
                or pin["candidate"] != commit or pin["idem_key"] != current["idem_key"]
                or current["state"] != "validating" or current["step"] != "validate"
                or current["base_commit"] != pin["base"] or current["image"] != pin["image"]
                or type(pin["seq"]) is not int or type(pin["round"]) is not int
                or pin["attempt"] != job["id"] + "-a" + str(pin["seq"])
                or not isinstance(pin["launch_id"], str) or not re.fullmatch(r"[0-9a-f]{64}", pin["launch_id"])
                or current["round"] != pin["round"] or stage != "validate-r" + str(pin["round"])
                or current["attempt_seq"] != pin["seq"] or current["current_attempt"] != pin["attempt"]
                or current["phase_container"] is not None or attempt is None
                or tuple(attempt[:6]) != (job["id"], pin["seq"], pin["round"], stage, "ok", 0) or attempt[6] is None):
            raise ValueError("joined attempt changed")
        return {key: pin[key] for key in ("job", "attempt", "stage", "candidate", "launch_id")}

    def verify_joined_result(self, gate, trusted_launch):
        """Read-only offline proof of a sealed result against a trusted launch.

        The caller must retain the launch independently, reopen both ledgers,
        reconstruct the sibling gate, and exclude concurrent writers. This is
        not an authorization to publish or a defense against ledger writers.
        """
        try:
            keys = ('job', 'attempt', 'stage', 'candidate', 'launch_id')
            if not isinstance(trusted_launch, dict) or set(trusted_launch) != set(keys):
                raise ValueError('trusted launch identity required')
            jid, stage, commit = (trusted_launch[k] for k in ('job', 'stage', 'candidate'))
            if not all(isinstance(trusted_launch[k], str) for k in keys):
                raise ValueError('invalid trusted launch identity')
            job = db.job(self.conn, jid)
            project = self.project_loader(job['project'])
            binding = self._joined_check_binding(job, project, commit, gate)
            launches = self.side_ledger.execute('SELECT binding FROM lab_joined_launches WHERE job=?', (jid,)).fetchall()
            results = self.side_ledger.execute('SELECT binding FROM lab_joined_results WHERE job=?', (jid,)).fetchall()
            if len(launches) != 1 or len(results) != 1:
                raise ValueError('missing or ambiguous joined evidence')
            pin = self._join_load(launches[0][0])
            if ({k: pin[k] for k in keys} != trusted_launch or pin['binding'] != binding
                    or jid in gate._join_evidence_jobs or job['state'] != 'publishing'
                    or job['step'] != 'publish' or job['phase_container'] is not None
                    or job['base_commit'] != pin['base'] or job['image'] != pin['image']
                    or job['idem_key'] != pin['idem_key']
                    or type(pin['seq']) is not int or type(pin['round']) is not int
                    or pin['attempt'] != jid + '-a' + str(pin['seq'])
                    or not re.fullmatch(r'[0-9a-f]{64}', pin['launch_id'])
                    or stage != 'validate-r' + str(pin['round'])
                    or job['round'] != pin['round'] or job['attempt_seq'] != pin['seq']
                    or job['current_attempt'] != pin['attempt']):
                raise ValueError('joined launch identity changed')
            attempts = self.conn.execute(
                "SELECT id,job_id,seq,round,kind,status,exit_code,ended_at FROM attempts "
                "WHERE job_id=? AND kind LIKE 'validate-%'", (jid,)).fetchall()
            if (len(attempts) != 1 or tuple(attempts[0][:7]) !=
                    (pin['attempt'], jid, pin['seq'], pin['round'], stage, 'ok', 0)
                    or attempts[0][7] is None):
                raise ValueError('joined attempt missing or unsuccessful')
            rows = self.conn.execute(
                "SELECT * FROM checks WHERE job_id=? AND stage LIKE 'validate-%' ORDER BY id", (jid,)).fetchall()
            expected = [(c['name'], c['command'], int(c.get('required', True)), commit, 0, 'pass')
                        for c in project['checks']]
            actual = self.conn.execute(
                'SELECT name,command,required,commit_sha,exit_code,status FROM checks '
                'WHERE job_id=? AND stage=? ORDER BY id', (jid, stage)).fetchall()
            if (not expected or len(rows) != len(expected)
                    or [tuple(row) for row in actual] != expected
                    or results[0][0] != self._join_json(
                        {'launch': trusted_launch, 'checks': [list(row) for row in rows]})):
                raise ValueError('joined result differs from checks or launch')
            return True
        except (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError,
                UnicodeError, sqlite3.Error, subprocess.SubprocessError) as exc:
            raise Blocked('blocked_environment', 'joined result invalid or stale') from exc

    def step_container(self, job, project):
        self._guard_pinned_check(job, "validate-r" + str(job["round"]) if job["step"] == "validate" else "")
        return super().step_container(job, project)


    def launch_checks(self, job, project, stage, commit):
        self._identity(job, project)
        self.job_mirror(job)
        self._guard_pinned_check(job, stage)
        if job['id'] == getattr(self, '_joined_job', None) and stage.startswith('validate-'):
            self._pin_joined_launch(job, project, stage, commit)
        elif job['id'] in getattr(self, '_join_evidence_jobs', ()) and stage.startswith('validate-'):
            self._pin_sibling_launch(job, project, stage, commit)
        return super().launch_checks(job, project, stage, commit)

    def launch(self, job, project, phase, mode, mounts, env, **kwargs):
        # The opt-in lab pin is a correlation value, not a secret or proof that
        # an untrusted runner actually performed the checks.
        if mode == "checks":
            self._guard_pinned_check(job, phase)
        if (job['id'] in getattr(self, '_join_evidence_jobs', ()) or job['id'] == getattr(self, '_joined_job', None)) and mode == 'checks' and phase.startswith('validate-'):
            try:
                table = 'lab_joined_launches' if job['id'] == getattr(self, '_joined_job', None) else 'lab_join_launches'
                rows = self.side_ledger.execute(
                    'SELECT binding FROM ' + table + ' WHERE job=?', (job['id'],)).fetchall()
                if len(rows) != 1:
                    raise ValueError('missing launch pin')
                pin = self._join_load(rows[0][0])
                if (pin['job'] != job['id'] or pin['stage'] != phase
                        or pin['candidate'] != env['PROCTOR_COMMIT']
                        or pin['attempt'] != f"{job['id']}-a{job['attempt_seq'] + 1}"
                        or not re.fullmatch(r'[0-9a-f]{64}', pin['launch_id'])):
                    raise ValueError('launch pin changed')
                identity = {k: pin[k] for k in ('job', 'attempt', 'stage', 'candidate', 'launch_id')}
                env = {**env, 'PROCTOR_LAB_CHECK_LAUNCH': self._join_json(identity)}
            except (KeyError, TypeError, ValueError, sqlite3.Error) as exc:
                raise Blocked('blocked_environment', 'sibling check launch identity invalid') from exc
        return super().launch(job, project, phase, mode, mounts, env, **kwargs)

    def _sibling_report_binding(self, job, stage, commit, project):
        # Derive the expected identity only from the supervisor's immutable
        # launch pin and authoritative ledger, never from the report itself.
        rows = self.side_ledger.execute(
            'SELECT binding FROM lab_join_launches WHERE job=?', (job['id'],)).fetchall()
        if len(rows) != 1:
            raise ValueError('missing launch pin')
        pin = self._join_load(rows[0][0])
        current = db.job(self.conn, job['id'])
        self._identity(current, project)
        attempt = self.conn.execute(
            'SELECT job_id,seq,round,kind,status,exit_code,ended_at FROM attempts WHERE id=?',
            (pin['attempt'],)).fetchone()
        if (pin['job'] != job['id'] or pin['stage'] != stage or pin['candidate'] != commit
                or pin['idem_key'] != current['idem_key'] or pin['role'] != db.meta(current).get('role')
                or pin['base'] != current['base_commit'] or current['harness'] != 'mock'
                or type(pin['seq']) is not int or type(pin['round']) is not int
                or not isinstance(pin['launch_id'], str)
                or not re.fullmatch(r'[0-9a-f]{64}', pin['launch_id'])
                or current['candidate_commit'] != commit or current['current_attempt'] != pin['attempt']
                or current['attempt_seq'] != pin['seq'] or current['round'] != pin['round']
                or current['cancel_requested'] or current['phase_container'] is not None
                or pin['attempt'] != f"{job['id']}-a{pin['seq']}"
                or stage != f"validate-r{pin['round']}"
                or attempt is None or tuple(attempt[:6]) !=
                   (job['id'], pin['seq'], pin['round'], stage, 'ok', 0)
                or attempt[6] is None or self._join_pair_policy(project) != pin['policy']):
            raise ValueError('launch state changed')
        return {k: pin[k] for k in ('job', 'attempt', 'stage', 'candidate', 'launch_id')}

    def collect_checks(self, job, stage, commit):
        """Validate the entire lab report and trusted log inventory before writes.

        A lab run fails closed even on pre-existing or optional failures. A
        replay after partial lifecycle completion is held, not duplicated.
        """
        def reject(message):
            raise Blocked('blocked_environment', 'lab check evidence: ' + message)

        def unique_pairs(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('duplicate JSON key')
                result[key] = value
            return result

        if (not re.fullmatch(r'baseline|validate-r[0-9]+', stage)
                or not isinstance(commit, str)
                or not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', commit)):
            reject('invalid phase or commit')
        if self.conn.execute('SELECT 1 FROM checks WHERE job_id=? AND stage=? LIMIT 1',
                             (job['id'], stage)).fetchone():
            reject('phase already collected')
        self._guard_pinned_check(job, stage)
        out = self.jdir(job['id']) / 'out' / stage
        try:
            project = self.project_loader(job['project'])
            specs = project['checks']
            names = [c['name'] for c in specs]
            if (not isinstance(specs, list) or len(set(names)) != len(names)
                    or not all(isinstance(n, str) and re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,30}', n) for n in names)):
                raise ValueError('invalid registered checks')
            report = json.loads(read_regular_bytes(out / 'checks.json', 2_000_000).decode('utf-8'),
                                object_pairs_hook=unique_pairs,
                                parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
            if job['id'] == getattr(self, '_joined_job', None) and stage.startswith('validate-'):
                expected_launch = self._joined_report_binding(job, stage, commit, project)
                if not isinstance(report, dict) or report.get('lab_launch') != expected_launch:
                    raise ValueError('report launch identity differs from trusted pin')
            elif job['id'] in getattr(self, '_join_evidence_jobs', ()) and stage.startswith('validate-'):
                expected_launch = self._sibling_report_binding(job, stage, commit, project)
                if not isinstance(report, dict) or report.get('lab_launch') != expected_launch:
                    raise ValueError('report launch identity differs from trusted pin')
            if (not isinstance(report, dict) or report.get('commit') != commit
                    or report.get('prepare_ok') is not True
                    or not isinstance(report.get('prepare'), list)
                    or not isinstance(report.get('checks'), list)
                    or len(report['prepare']) != len(project['prepare'])
                    or len(report['checks']) != len(specs)):
                raise ValueError('incomplete report or wrong commit')
            def successful(item):
                duration = item.get('seconds')
                return (type(item.get('exit')) is int and item['exit'] == 0
                        and item.get('status') == 'pass'
                        and type(duration) in (int, float) and math.isfinite(duration) and duration >= 0)
            for index, (step, expected) in enumerate(zip(report['prepare'], project['prepare'])):
                if (not isinstance(step, dict) or step.get('command') != expected
                        or step.get('log') != f'prepare-{index}.log' or not successful(step)):
                    raise ValueError('prepare failed or differs from registry')
            for item, spec in zip(report['checks'], specs):
                name = spec['name']
                if (not isinstance(item, dict) or item.get('name') != name
                        or item.get('command') != spec['command']
                        or type(item.get('required')) is not bool
                        or item['required'] != spec.get('required', True)
                        or item.get('log') != 'logs/' + name + '.log'
                        or not successful(item)):
                    raise ValueError('check failed or differs from registry')
            # Never construct a path from report fields. Read all logs safely
            # before creating artifacts or writing even a single passing row.
            for index in range(len(project['prepare'])):
                read_regular_bytes(out / 'logs' / f'prepare-{index}.log', 1_000_000, tail=True)
            logs = [read_regular_bytes(out / 'logs' / (name + '.log'), 1_000_000, tail=True)
                    .decode('utf-8', 'replace') for name in names]
        except (AttributeError, OSError, ValueError, TypeError, KeyError, IndexError, UnicodeError, OverflowError, sqlite3.Error, subprocess.SubprocessError) as exc:
            raise Blocked('blocked_environment', 'lab check evidence invalid or incomplete') from exc

        art = self.mkdir(self.jdir(job['id']) / 'artifacts' / 'checks' / stage)
        self.conn.execute('SAVEPOINT lab_checks')
        try:
            for item, name, text in zip(report['checks'], names, logs):
                dst = art / (name + '.log')
                fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, 'w', encoding='utf-8') as f:
                    f.write(text)
                self.conn.execute('INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,duration,status,log_path,ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                                  (job['id'], stage, name, item['command'], int(item['required']), commit,
                                   item['exit'], item['seconds'], item['status'], str(dst), now()))
                item['tail'] = text[-4000:]
            self.conn.execute('RELEASE SAVEPOINT lab_checks')
        except Exception:
            self.conn.execute('ROLLBACK TO SAVEPOINT lab_checks')
            self.conn.execute('RELEASE SAVEPOINT lab_checks')
            raise
        report['rows'] = list(report['checks'])
        if job['id'] == getattr(self, '_joined_job', None) and stage.startswith('validate-'):
            rows = [list(r) for r in self.conn.execute('SELECT * FROM checks WHERE job_id=? AND stage=? ORDER BY id', (job['id'], stage))]
            self.side_ledger.execute('INSERT INTO lab_joined_results VALUES (?,?)', (job['id'], self._join_json({'launch': expected_launch, 'checks': rows})))
        elif job['id'] in getattr(self, '_join_evidence_jobs', ()) and stage.startswith('validate-'):
            self._seal_sibling_result(job, stage, commit)
        return report

    def after_baseline(self, job, project, exit_code):
        if type(exit_code) is not int or exit_code != 0:
            raise Blocked('blocked_environment', 'lab baseline runner did not exit successfully')
        return super().after_baseline(job, project, exit_code)

    def after_validate(self, job, project, exit_code):
        if type(exit_code) is not int or exit_code != 0:
            raise Blocked('blocked_environment', 'lab validator did not exit successfully')
        return super().after_validate(job, project, exit_code)

    def _hold_evidence_publication(self, job):
        # An opt-in, launch, or result is enough to hold: never interpret
        # incomplete or malformed evidence as permission to publish. Durable
        # pins also cover a reconstructed controller with no in-memory opt-in.
        jid = job['id']
        if jid in getattr(self, '_join_evidence_jobs', ()) or jid == getattr(self, '_joined_job', None):
            return True
        try:
            for table in ('lab_join_launches', 'lab_join_results', 'lab_joined_admissions', 'lab_joined_checks',
                          'lab_joined_launches', 'lab_joined_results'):
                present = self.side_ledger.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
                if present and self.side_ledger.execute(
                        'SELECT 1 FROM ' + table + ' WHERE job=? LIMIT 1', (jid,)).fetchone():
                    return True
        except sqlite3.Error:
            return True
        return False

    def step_publish(self, job, project):
        if self._hold_evidence_publication(job):
            return
        self._identity(job, project)
        self.job_mirror(job)
        return super().step_publish(job, project)

    def advance(self, job):
        # Hold before touching even the private store; cancellation is handled
        # by the scheduler before advance and remains available on restart.
        if job['step'] == 'publish' and self._hold_evidence_publication(job):
            return
        present = self.side_ledger.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lab_joined_admissions'").fetchone()
        if (present and self.side_ledger.execute('SELECT 1 FROM lab_joined_admissions WHERE job=?', (job['id'],)).fetchone()
                and (job['id'] != getattr(self, '_joined_job', None) or job['step'] != 'validate')):
            return
        if (job['step'] == 'validate'
                and job['id'] not in getattr(self, '_join_evidence_jobs', ())
                and job['id'] != getattr(self, '_joined_job', None)
                and self._hold_evidence_publication(job)):
            return
        # A restart must not advance a later phase without its private store.
        if job['step'] != 'sync':
            self.job_mirror(job)
        return super().advance(job)

    def launch_worker(self, job, project, prompt, resume):
        present = self.side_ledger.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lab_joined_admissions'").fetchone()
        if present and self.side_ledger.execute('SELECT 1 FROM lab_joined_admissions WHERE job=?', (job['id'],)).fetchone():
            raise Blocked('blocked_environment', 'joined admission is validation-only')
        self._identity(job, project)
        self.job_mirror(job)
        return super().launch_worker(job, project, prompt, resume)
