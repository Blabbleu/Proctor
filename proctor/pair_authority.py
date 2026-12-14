"""Pair evidence and lab quota coordination, never launch authority."""
import copy
import hashlib
import hmac
import json
import math
import os
import re
import sqlite3
import stat
import subprocess

from . import common, disk_capacity, pair_quota, sibling_scope, skill_pin, workflow, workflow_base, workflow_recovery
from .pair_proof import _source_identity


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def _settings_binding(settings):
    # price_for uses exact-key precedence then insertion-order glob matching.
    # Canonical JSON sorts object keys, so bind that order as a separate list.
    prices = settings.get('prices', {})
    if not isinstance(prices, dict):
        raise ValueError('invalid prices')
    return {'values': settings, 'price_rule_order': list(prices)}


def _brief_bytes(path):
    # Open every path component without following links, and bound the final read.
    parts = os.path.abspath(path).split('/')[1:]
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        for part in parts[:-1]:
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
            os.close(fd)
            fd = nxt
        child = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=fd)
        try:
            if not stat.S_ISREG(os.fstat(child).st_mode):
                raise ValueError('brief is not regular')
            chunks, count = [], 0
            while True:
                data = os.read(child, min(16384, 64001 - count))
                if not data:
                    break
                chunks.append(data)
                count += len(data)
                if count > 64000:
                    raise ValueError('brief too large')
            return b''.join(chunks)
        finally:
            os.close(child)
    finally:
        os.close(fd)


class PairAuthority:
    """Construct from trusted inputs; proposal_digest is not an approval."""
    def __init__(self, definition, project_id, base, nodes, *, run_id, nonce, issued_at, expires_at):
        if (not isinstance(nodes, tuple) or len(nodes) != 2 or not all(isinstance(n, str) and n for n in nodes)
                or nodes[0] == nodes[1] or not isinstance(run_id, str)
                or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', run_id)
                or not isinstance(nonce, str) or not re.fullmatch(r'[!-~]{1,256}', nonce)
                or any(type(t) not in (int, float) or not math.isfinite(t) for t in (issued_at, expires_at))
                or issued_at >= expires_at or not isinstance(base, str)
                or not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', base)):
            raise ValueError('invalid trusted pin')
        self._definition = copy.deepcopy(definition)
        self._id, self._base, self._nodes = project_id, base, nodes
        self._issued, self._expires = issued_at, expires_at
        self._run_id, self._nonce = run_id, nonce
        p, settings = self._snapshot()
        workflow.validate_definition(self._definition, project_id, p['roles'])
        if not self._definition.get('skill_manifest_sha256'):
            raise ValueError('skill pin required')
        skill_pin.verify(self._definition)
        indexed = {n['id']: n for n in self._definition['nodes']}
        try:
            selected = [indexed[n] for n in nodes]
        except KeyError as exc:
            raise ValueError('unknown pinned node') from exc
        if any(n['depends_on'] for n in selected) or selected[0]['role'] == selected[1]['role']:
            raise ValueError('two distinct-role roots required')
        self._roles = tuple(n['role'] for n in selected)
        self._check_policy(p, settings)
        self._source = _source_identity(p['source']['path'])
        self._definition_pin = _canonical(self._definition)
        self._project_pin = _canonical(p)
        self._settings_pin = _canonical(_settings_binding(settings))
        self._briefs = self._brief_hashes(p)
        self._head(p)
        self._binding_document = _canonical({'version': 3, 'definition': self._definition, 'project': p,
            'settings': _settings_binding(settings), 'source_identity': self._source, 'base': base,
            'nodes': nodes, 'roles': self._roles, 'briefs': self._briefs,
            'run_id': run_id, 'nonce': nonce, 'issued_at': issued_at, 'expires_at': expires_at})
        self._binding = hashlib.sha256(self._binding_document.encode()).hexdigest()

    def _snapshot(self):
        settings = common.load_settings()
        project = common.load_project(self._id)
        if _canonical(_settings_binding(settings)) != _canonical(_settings_binding(common.load_settings())):
            raise ValueError('settings changed during project load')
        return project, settings

    def _brief_hashes(self, p):
        return {role: hashlib.sha256(_brief_bytes(p['roles'][role]['_brief_path'])).hexdigest() for role in self._roles}

    def _check_policy(self, p, settings):
        if p['enabled'] is not True or any(p['publish'].get(k) is not False for k in ('local_branch','remote_push','draft_pr')):
            raise ValueError('project or publishing policy unsafe')
        o = p['orchestrator']
        if o['enabled'] is not True or o['push'] is not False or o['merge'] != 'none':
            raise ValueError('orchestrator admission or publishing policy unsafe')
        if p['harness']['default'] != 'codex' or p['harness']['allowed'] != ['codex']:
            raise ValueError('codex-only harness required')
        data = p['data']
        if data['copy'] or data['mount_ro'] or data['lock']:
            raise ValueError('data snapshots not permitted')
        if disk_capacity.policy(settings) is None:
            raise ValueError('disk capacity policy required')
        for role in self._roles:
            r = p['roles'][role]
            if r['model'] != 'gpt-6.1-terra' or r['fallback_model'] or not common.model_allowed(p, settings, r['model']):
                raise ValueError('unapproved model or fallback')
        sibling_scope.prove_literal_scopes(p['source']['path'], self._base, p, *self._roles)

    def _head(self, p):
        cmd = ['git', '--no-replace-objects', '-C', p['source']['path'], 'rev-parse', '--verify']
        env = {'PATH':'/usr/bin:/bin', 'GIT_CONFIG_NOSYSTEM':'1', 'GIT_CONFIG_GLOBAL':'/dev/null'}
        for ref in ('HEAD^{commit}', 'refs/heads/' + p['base_branch'] + '^{commit}'):
            actual = subprocess.run(cmd + [ref], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=20).stdout.decode('ascii').strip()
            if actual != self._base:
                raise ValueError('base or checkout head moved')

    def proposal_digest(self):
        """Identify a proposal for independent approval; this grants nothing."""
        return self._binding

    def _verify_environment(self, now, approved):
        if (hashlib.sha256(self._binding_document.encode()).hexdigest() != self._binding
                or not isinstance(approved, str) or not re.fullmatch(r'[0-9a-f]{64}', approved)
                or not hmac.compare_digest(approved, self._binding)):
            raise ValueError('approval binding mismatch')
        if type(now) not in (int, float) or not math.isfinite(now) or not self._issued <= now < self._expires:
            raise ValueError('approval not current')
        p, settings = self._snapshot()
        source = _source_identity(p['source']['path'])
        briefs = self._brief_hashes(p)
        live = _canonical({'version': 3, 'definition': self._definition, 'project': p,
            'settings': _settings_binding(settings), 'source_identity': source, 'base': self._base,
            'nodes': self._nodes, 'roles': self._roles, 'briefs': briefs,
            'run_id': self._run_id, 'nonce': self._nonce,
            'issued_at': self._issued, 'expires_at': self._expires})
        live_digest = hashlib.sha256(live.encode()).hexdigest()
        if (not hmac.compare_digest(live_digest, approved)
                or live != self._binding_document or p['id'] != self._id):
            raise ValueError('live approval binding mismatch')
        if (_canonical(self._definition) != self._definition_pin or _canonical(p) != self._project_pin
                or _canonical(_settings_binding(settings)) != self._settings_pin or source != self._source
                or briefs != self._briefs):
            raise ValueError('pinned environment drift')
        workflow.validate_definition(self._definition, self._id, p['roles'])
        skill_pin.verify(self._definition)
        self._check_policy(p, settings)
        self._head(p)
        return p, settings

    @staticmethod
    def _no_active_side_effects(conn):
        if conn.execute("SELECT 1 FROM tokens WHERE typeof(revoked) != 'integer' OR revoked != 1 LIMIT 1").fetchone():
            raise ValueError('active token exists')
        if conn.execute("SELECT 1 FROM requests WHERE status NOT IN ('done','error') OR status IS NULL LIMIT 1").fetchone():
            raise ValueError('active request exists')
        if conn.execute('SELECT 1 FROM detached_launches LIMIT 1').fetchone():
            raise ValueError('detached launch claim exists')
        if conn.execute("SELECT 1 FROM attempts WHERE status IN ('running','lost') OR ended_at IS NULL LIMIT 1").fetchone():
            raise ValueError('active attempt exists')
        if conn.execute("SELECT 1 FROM jobs WHERE typeof(cancel_requested) != 'integer' OR cancel_requested != 0 OR phase_container IS NOT NULL OR current_attempt IS NOT NULL LIMIT 1").fetchone():
            raise ValueError('cancellation or job claim exists')

    def verify_prequeue(self, conn, *, now, approved_binding_sha256):
        self._verify_environment(now, approved_binding_sha256)
        self._no_active_side_effects(conn)
        marks = ','.join('?' for _ in common.TERMINAL)
        if conn.execute('SELECT 1 FROM jobs WHERE state NOT IN (' + marks + ') LIMIT 1', common.TERMINAL).fetchone():
            raise ValueError('nonterminal job exists')
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workflow_disk_claims'").fetchone() and conn.execute('SELECT 1 FROM workflow_disk_claims LIMIT 1').fetchone():
            raise ValueError('disk claim exists')
        return self._binding

    def verify_queued(self, conn, *, now, approved_binding_sha256, jobs, state):
        """Verify exact ordered job IDs under caller-held planner lock and BEGIN IMMEDIATE."""
        if not conn.in_transaction or not isinstance(jobs, tuple) or len(jobs) != 2 or not all(isinstance(j, str) and j for j in jobs) or jobs[0] == jobs[1]:
            raise ValueError('two ordered jobs and transaction required')
        p, settings = self._verify_environment(now, approved_binding_sha256)
        self._no_active_side_effects(conn)
        if (not isinstance(state, dict) or 'workflow_pending' in state or workflow.capacity_waits(state)
                or not isinstance(state.get('submitted'), list) or any(not isinstance(x, dict) for x in state['submitted'])):
            raise ValueError('planner state unavailable or pending')
        marks = ','.join('?' for _ in common.TERMINAL)
        active = conn.execute('SELECT id FROM jobs WHERE state NOT IN (' + marks + ')', common.TERMINAL).fetchall()
        if {r[0] for r in active} != set(jobs) or len(active) != 2:
            raise ValueError('unexpected nonterminal jobs')
        nodes = {n['id']: n for n in self._definition['nodes']}
        digest = workflow.definition_hash(self._definition)
        nonces = set()
        for jid, node_id in zip(jobs, self._nodes):
            node = nodes[node_id]
            untouched = pair_quota.verify_untouched_job(conn, jid)
            key = workflow.node_key(digest, node_id)
            meta = pair_quota._clean_metadata(untouched[24])
            expected_guard = {'key': key, 'project': self._id,
                              'base_branch': p['base_branch'], 'candidates': []}
            if meta.get('workflow_base_guard') != expected_guard:
                raise workflow_base.BaseMismatch('workflow root base evidence missing or changed')
            if set(meta) != pair_quota._CLEAN_META_KEYS:
                raise ValueError('incomplete root metadata')
            row = conn.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
            if not isinstance(row, sqlite3.Row):
                raise ValueError('SQLite Row required')
            created = row['created_at']
            if type(created) not in (int, float) or not math.isfinite(created) or not self._issued <= created <= now:
                raise ValueError('job creation outside approval window')
            if (row['project'] != self._id or row['idem_key'] != key or row['state'] != 'queued'
                    or row['harness'] != 'codex' or row['model'] != 'gpt-6.1-terra' or row['cancel_requested'] != 0
                    or row['attempt_seq'] != 0 or row['current_attempt'] is not None or row['started_at'] is not None
                    or row['phase_container'] is not None or row['base_branch'] not in (None, p['base_branch'])
                    or row['base_commit'] not in (None, self._base)):
                raise ValueError('job is not untouched queued root')
            if conn.execute('SELECT count(*) FROM jobs WHERE project=? AND idem_key=?', (self._id, key)).fetchone()[0] != 1:
                raise ValueError('duplicate workflow job')
            if not workflow_recovery.verify_receipt(conn, self._id, key, row, state, node['title'].strip()[:120],
                    node['goal'].strip(), [a.strip() for a in node['accept'] if a.strip()], node['role'], now,
                    skill_pin=self._definition['skill_manifest_sha256']):
                raise ValueError('workflow receipt mismatch')
            receipt = conn.execute('SELECT ts,lane,nonce FROM workflow_accounting_receipts WHERE project=? AND key=?', (self._id, key)).fetchone()
            ts, lane, nonce = receipt
            if type(ts) not in (int, float) or not math.isfinite(ts) or not (now - 48*3600 < ts <= now and self._issued <= ts):
                raise ValueError('stale receipt')
            if nonce in nonces:
                raise ValueError('duplicate receipt nonce')
            nonces.add(nonce)
            debit = {'job':jid, 'ts':ts, **({'lane':lane} if lane != 'main' else {})}
            matching = [s for s in state['submitted'] if s.get('job') == jid]
            if (matching != [debit] or type(matching[0].get('ts')) not in (int, float)
                    or not math.isfinite(matching[0]['ts'])):
                raise ValueError('debit mismatch')
            disk_capacity.verify_job(conn, settings, self._id, key, nonce, jid)
        claims = conn.execute('SELECT job FROM workflow_disk_claims').fetchall()
        if len(claims) != 2 or {r[0] for r in claims} != set(jobs):
            raise ValueError('unexpected disk claims')
        return self._binding


    def reserve_queued(self, conn, *, approved_binding_sha256, jobs, state, now):
        """Reserve in caller's transaction, after and before fresh pair checks."""
        if not conn.in_transaction:
            raise ValueError('caller must own BEGIN IMMEDIATE')
        conn.execute('SAVEPOINT pair_authority_reserve')
        try:
            binding = self.verify_queued(conn, now=now, approved_binding_sha256=approved_binding_sha256,
                                         jobs=jobs, state=state)
            _, settings = self._verify_environment(now, approved_binding_sha256)
            result = pair_quota.reserve_pair(conn, run_id=self._run_id, binding_sha256=binding,
                                             jobs=jobs, settings=settings, now=now)
            self.verify_queued(conn, now=now, approved_binding_sha256=approved_binding_sha256,
                               jobs=jobs, state=state)
            # A workflow's debit can precede its job creation. Check both,
            # independently, against the original reservation on every replay.
            reserved_at = result['created_at']
            if (type(reserved_at) not in (int, float) or not math.isfinite(reserved_at)
                    or reserved_at < self._issued):
                raise ValueError('reservation predates approval')
            for jid in jobs:
                created = conn.execute('SELECT created_at FROM jobs WHERE id=?', (jid,)).fetchone()[0]
                debit = next(s['ts'] for s in state['submitted'] if s.get('job') == jid)
                if reserved_at < created or reserved_at < debit:
                    raise ValueError('reservation predates job or debit')
            conn.execute('RELEASE pair_authority_reserve')
            return result
        except BaseException:
            if conn.in_transaction:
                conn.execute('ROLLBACK TO pair_authority_reserve')
                conn.execute('RELEASE pair_authority_reserve')
            raise
