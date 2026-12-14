"""Experimental read-only lab evidence checks for trusted Python callers.

The pin must originate from a trusted operator, not the workflow request.  This
module does not establish that trust; callers must recheck inside the admission
transaction.
"""
import hashlib
import json
import math
import os
import re
import sqlite3
import subprocess

from . import common, disk_capacity, sibling_scope, skill_pin, workflow, workflow_recovery


class LabAdmissionError(ValueError):
    pass


def verify(conn, project, settings, state, definition, node_id, pin, now):
    """Check a second root against a pinned first queued root; return its id.

    Pin fields: digest, nodes (ordered pair), source, source_identity (device,
    inode), base and project_sha256. Caller must pin the effective project JSON.
    This evidence check is deliberately not an authorization boundary.
    """
    try:
        required = {'digest', 'nodes', 'source', 'source_identity', 'base', 'project_sha256'}
        if not isinstance(pin, dict) or set(pin) != required:
            raise LabAdmissionError('invalid operator pin')
        ids = pin['nodes']
        if (not isinstance(ids, list) or len(ids) != 2 or
                any(not isinstance(x, str) or not x for x in ids) or ids[0] == ids[1] or node_id != ids[1]):
            raise LabAdmissionError('expected the second of two distinct pinned roots')
        digest = workflow.definition_hash(definition)
        if pin['digest'] != digest or not re.fullmatch(r'[0-9a-f]{64}', digest):
            raise LabAdmissionError('definition digest mismatch')
        workflow.validate_definition(definition, project['id'], project['roles'])
        skill_digest = skill_pin.verify(definition)
        nodes = {n['id']: n for n in definition['nodes']}
        if any(i not in nodes or nodes[i]['depends_on'] for i in ids):
            raise LabAdmissionError('pinned nodes must be workflow roots')
        if hashlib.sha256(json.dumps(project, sort_keys=True, separators=(',', ':')).encode()).hexdigest() != pin['project_sha256']:
            raise LabAdmissionError('effective project policy changed')
        source = project['source']['path']
        info = os.stat(source, follow_symlinks=False)
        if (source != pin['source'] or os.path.realpath(source) != source or
                list(pin['source_identity']) != [info.st_dev, info.st_ino]):
            raise LabAdmissionError('source identity changed')
        base = pin['base']
        command = ['git', '--no-replace-objects', '-C', source, 'rev-parse', '--verify',
                   'refs/heads/' + project['base_branch'] + '^{commit}']
        env = {'PATH': '/usr/bin:/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null'}
        tip = subprocess.run(command, env=env, check=True, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, timeout=20).stdout.decode('ascii').strip()
        if tip != base:
            raise LabAdmissionError('base moved')
        sibling_scope.prove_literal_scopes(source, base, project, nodes[ids[0]]['role'], nodes[ids[1]]['role'])
        if disk_capacity.policy(settings) is None or disk_capacity.check_policy(conn, settings) is None:
            raise LabAdmissionError('isolated lab disk policy required')
        rows = conn.execute('SELECT * FROM jobs WHERE state NOT IN (' + ','.join('?' for _ in common.TERMINAL) + ')', common.TERMINAL).fetchall()
        if len(rows) != 1:
            raise LabAdmissionError('expected exactly one nonterminal job')
        job = rows[0]
        first = nodes[ids[0]]
        key = workflow.node_key(digest, ids[0])
        if (job['project'] != project['id'] or job['idem_key'] != key or job['state'] != 'queued'
                or job['harness'] != 'mock' or job['model'] != 'mock'
                or job['cancel_requested'] != 0 or job['attempt_seq'] != 0 or job['current_attempt'] is not None
                or job['started_at'] is not None or job['phase_container'] is not None
                or conn.execute('SELECT 1 FROM attempts WHERE job_id=? LIMIT 1', (job['id'],)).fetchone()
                or conn.execute('SELECT 1 FROM tokens WHERE job_id=? LIMIT 1', (job['id'],)).fetchone()
                or conn.execute('SELECT 1 FROM checks WHERE job_id=? LIMIT 1', (job['id'],)).fetchone()
                or conn.execute('SELECT 1 FROM requests WHERE job_id=? LIMIT 1', (job['id'],)).fetchone()):
            raise LabAdmissionError('first job is not the untouched queued root')
        if not workflow_recovery.verify_receipt(conn, project['id'], key, job, state,
                first['title'].strip()[:120], first['goal'].strip(),
                [x.strip() for x in first['accept'] if x.strip()], first['role'], now, skill_pin=skill_digest):
            raise LabAdmissionError('first job accounting mismatch')
        matching = [s for s in state['submitted'] if isinstance(s, dict) and s.get('job') == job['id']]
        if len(matching) != 1:
            raise LabAdmissionError('first job debit missing or ambiguous')
        ts = matching[0].get('ts')
        if (type(ts) not in (int, float) or not math.isfinite(ts)
                or not now - 48 * 3600 <= ts <= now):
            raise LabAdmissionError('first job debit timestamp invalid or stale')
        meta = json.loads(job['meta'])
        disk_capacity.verify_job(conn, settings, project['id'], key, meta['workflow_reservation'], job['id'])
        return job['id']
    except LabAdmissionError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, OSError, sqlite3.Error,
            subprocess.SubprocessError, UnicodeError) as exc:
        raise LabAdmissionError('lab evidence unavailable or invalid') from exc
