"""Trusted, read-only evidence for the first mock-only paired lab admission.

The caller pins the definition, project/roles and base and supplies an isolated
ledger and store. This is not a sandbox or production dispatch authorization.
"""
import contextlib
import copy
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import time

from proctor import common, disk_capacity, orch, sibling_scope, skill_pin, workflow, workflow_recovery

_GIT_ENV = {'PATH': '/usr/bin:/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null'}


def _source_identity(source):
    repo = Path(source).resolve(strict=True)
    stat = repo.stat()
    if not repo.is_dir():
        raise ValueError('source is not a directory')
    result = subprocess.run(['git', '--no-replace-objects', '-C', str(repo), 'rev-parse',
                             '--path-format=absolute', '--git-common-dir'], env=_GIT_ENV,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=20)
    gitdir = Path(os.fsdecode(result.stdout).strip()).resolve(strict=True)
    gitstat = gitdir.stat()
    if not gitdir.is_dir():
        raise ValueError('Git common directory unavailable')
    return (str(repo), stat.st_dev, stat.st_ino, str(gitdir), gitstat.st_dev, gitstat.st_ino)


class PairProof:
    def __init__(self, definition, project, base, job_ids):
        self.definition = copy.deepcopy(definition)
        self._definition_digest = workflow.definition_hash(self.definition)
        self.project = copy.deepcopy(project)
        self._project_pin = json.dumps(self.project, sort_keys=True, separators=(',', ':'))
        self._source_pin = _source_identity(self.project['source']['path'])
        self.base = base
        self.job_ids = tuple(job_ids)
        if len(self.job_ids) != 2 or len(set(self.job_ids)) != 2:
            raise ValueError('two distinct jobs required')
        workflow.validate_definition(self.definition, self.project['id'], self.project['roles'])
        self.roots = tuple(n for n in self.definition['nodes'] if not n['depends_on'])
        if len(self.roots) != 2 or self.roots[0]['role'] == self.roots[1]['role']:
            raise ValueError('exactly two distinct-role roots required')
        self.store = orch.Store(self.project['id'])
        self.state = None

    def verify_environment(self):
        try:
            if workflow.definition_hash(self.definition) != self._definition_digest:
                return False
            skill_pin.verify(self.definition)
            fresh = common.load_project(self.project['id'])
            canonical = lambda p: json.dumps(p, sort_keys=True, separators=(',', ':'))
            if (canonical(fresh) != self._project_pin or canonical(self.project) != self._project_pin
                    or _source_identity(fresh['source']['path']) != self._source_pin):
                return False
            result = subprocess.run(['git', '--no-replace-objects', '-C', fresh['source']['path'],
                                     'rev-parse', '--verify', 'refs/heads/' + fresh['base_branch'] + '^{commit}'],
                                    env=_GIT_ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    check=True, timeout=20)
            return result.stdout.decode('ascii').strip() == self.base
        except (KeyError, TypeError, ValueError, OSError, UnicodeError, subprocess.SubprocessError):
            return False

    def matches_identities(self, identities, pair):
        try:
            if tuple(pair) != self.job_ids:
                return False
            for jid in pair:
                identity = identities[jid]
                if (identity['job'] != jid or identity['project'] != self.project['id']
                        or identity['source'] != self.project['source']['path']
                        or identity['branch'] != self.project['base_branch']
                        or identity['base'] != self.base):
                    return False
            return True
        except (KeyError, TypeError):
            return False

    @contextlib.contextmanager
    def locked(self):
        with self.store.locked(readonly=True) as state:
            if self.state is not None:
                raise ValueError('proof lock already held')
            self.state = state
            try:
                yield
            finally:
                self.state = None

    def __call__(self, conn, settings, rows):
        try:
            if self.state is None or not self.store._held or not conn.in_transaction or not self.verify_environment():
                return False
            if not isinstance(rows, tuple) or len(rows) != 2 or any(not isinstance(r, sqlite3.Row) for r in rows):
                return False
            if tuple(r['id'] for r in rows) != self.job_ids:
                return False
            current = tuple(conn.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone() for jid in self.job_ids)
            if any(r is None or tuple(r) != tuple(given) or r.keys() != given.keys() for r, given in zip(current, rows)):
                return False
            st = self.state
            if 'workflow_pending' in st or workflow.capacity_waits(st):
                return False
            submitted = st.get('submitted')
            if not isinstance(submitted, list) or any(not isinstance(s, dict) for s in submitted):
                return False
            if disk_capacity.policy(settings) is None:
                return False
            repo = self.project['source']['path']
            branch = self.project['base_branch']
            sibling_scope.prove_literal_scopes(repo, self.base, self.project, self.roots[0]['role'], self.roots[1]['role'])
            env = {'PATH': '/usr/bin:/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null'}
            head = subprocess.run(['git', '--no-replace-objects', '-C', str(repo), 'rev-parse', '--verify', 'refs/heads/' + branch + '^{commit}'], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=20).stdout.decode('ascii').strip()
            if head != self.base:
                return False
            digest = workflow.definition_hash(self.definition)
            expected = {workflow.node_key(digest, n['id']): n for n in self.roots}
            if {r['idem_key'] for r in rows} != set(expected):
                return False
            now = time.time()
            for row in rows:
                key = row['idem_key']
                node = expected[key]
                if row['project'] != self.project['id'] or row['state'] != 'queued' or row['harness'] != 'mock' or row['cancel_requested']:
                    return False
                if row['base_branch'] not in (None, branch) or row['base_commit'] not in (None, self.base):
                    return False
                matches = conn.execute('SELECT id FROM jobs WHERE project=? AND idem_key=?', (self.project['id'], key)).fetchall()
                if len(matches) != 1 or matches[0][0] != row['id']:
                    return False
                if not workflow_recovery.verify_receipt(conn, self.project['id'], key, row, st, node['title'].strip()[:120], node['goal'].strip(), [x.strip() for x in node['accept'] if x.strip()], node['role'], now, skill_pin=self.definition.get('skill_manifest_sha256')):
                    return False
                receipt = conn.execute('SELECT ts,lane,nonce FROM workflow_accounting_receipts WHERE project=? AND key=?', (self.project['id'], key)).fetchone()
                ts, lane, nonce = receipt
                if type(ts) not in (int, float) or not math.isfinite(ts) or not now - 48 * 3600 < ts <= now:
                    return False
                debit = {'job': row['id'], 'ts': ts, **({'lane': lane} if lane != 'main' else {})}
                if [s for s in submitted if s.get('job') == row['id']] != [debit]:
                    return False
                disk_capacity.verify_job(conn, settings, self.project['id'], key, nonce, row['id'])
            return True
        except (KeyError, IndexError, TypeError, ValueError, OSError, UnicodeError, sqlite3.Error, subprocess.SubprocessError):
            return False
