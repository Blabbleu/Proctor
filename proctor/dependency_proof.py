"""Read-only evidence for advancing a workflow's direct dependencies.

A ledger receipt is necessary but not sufficient: its commit must still be in
registered base history, and the candidate must have its own validation proof.
"""
import json

import re
import sqlite3
from typing import NoReturn

from . import orch, workflow, workflow_recovery

_SHA = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})\Z')

_LIMIT = 1024


def _fail(message) -> NoReturn:
    raise orch.OrchError('dependency evidence: ' + message)


def _sha(value):
    return isinstance(value, str) and _SHA.fullmatch(value) is not None


def _json(value):
    if not isinstance(value, str) or len(value) > 131072:
        _fail('invalid or oversized JSON')
    def unique(pairs):
        result = {}
        for key, val in pairs:
            if key in result:
                _fail('duplicate JSON key')
            result[key] = val
        return result
    try:
        return json.loads(value, object_pairs_hook=unique)
    except (ValueError, TypeError, RecursionError) as exc:
        raise orch.OrchError('dependency evidence: invalid JSON') from exc


def _rows(conn, sql, args):
    rows = conn.execute(sql + ' LIMIT ?', (*args, _LIMIT + 1)).fetchall()
    if len(rows) > _LIMIT:
        _fail('too many evidence rows')
    return rows


def _git(project, *args):
    result = orch.owner_git(project, '--no-replace-objects', *args)
    if result is None or result.returncode != 0:
        _fail('git evidence unavailable or ancestry does not hold')
    return result.stdout.strip()


def _checks(conn, project, node, job, sha):
    config = project['checks']
    if not isinstance(config, list) or len(config) > _LIMIT:
        _fail('invalid check configuration')
    configured = {}
    for check in config:
        if not isinstance(check, dict) or not isinstance(check.get('name'), str) or not check['name'] or check['name'] in configured:
            _fail('invalid or duplicate configured check')
        configured[check['name']] = check
    role = project['roles'][node['role']]
    role_checks = role.get('checks', [])
    if not isinstance(role_checks, list) or any(not isinstance(n, str) or n not in configured for n in role_checks):
        _fail('invalid role checks')
    required = {name for name, c in configured.items() if c.get('required', True)} | set(role_checks)
    stage = f"validate-r{job['round']}"
    rows = _rows(conn, 'SELECT * FROM checks WHERE job_id=?', (job['id'],))
    by_name = {}
    for row in rows:
        name = row['name']
        if not isinstance(name, str) or not name:
            _fail('invalid check name')
        if row['required'] not in (0, 1):
            _fail('invalid required flag')
        if row['required'] == 1:
            required.add(name)
        if row['stage'] == stage:
            if name in by_name:
                _fail('duplicate validation check')
            by_name[name] = row
    if not required:
        _fail('empty required proof')
    for name in required:
        row = by_name.get(name)
        if row is None or row['status'] != 'pass' or type(row['exit_code']) is not int or row['exit_code'] != 0 or row['commit_sha'] != sha:
            _fail('missing or failed required check: ' + name)
        check = configured.get(name)
        if check is not None and 'command' in check and row['command'] != check['command']:
            _fail('check command mismatch: ' + name)


def _collect(conn, project, state, definition, node_id):
    workflow.validate_definition(definition, project['id'], project['roles'])
    nodes = {n['id']: n for n in definition['nodes']}
    if node_id not in nodes:
        _fail('unknown node')
    dependencies = nodes[node_id]['depends_on']
    if not dependencies:
        return []
    if not isinstance(state, dict) or 'workflow_pending' in state or not isinstance(state.get('handled'), dict):
        _fail('invalid state or pending workflow reservation')
    branch = project['base_branch']
    if not isinstance(branch, str) or not branch or branch.startswith('-'):
        _fail('invalid registered base')
    ref = 'refs/heads/' + branch
    tip = _git(project, 'rev-parse', '--verify', ref + '^{commit}')
    if not _sha(tip):
        _fail('invalid base tip')
    digest = workflow.definition_hash(definition)
    candidates = []
    for dep in dependencies:
        node = nodes[dep]
        key = workflow.node_key(digest, dep)
        rows = _rows(conn, 'SELECT * FROM jobs WHERE project=? AND idem_key=?', (project['id'], key))
        if len(rows) != 1:
            _fail('missing or ambiguous dependency job')
        job = rows[0]
        meta = _json(job['meta'])
        if (not isinstance(meta, dict) or meta.get('origin') != 'orchestrator' or meta.get('role') != node['role']
                or job['title'] != node['title'].strip()[:120] or job['goal'] != node['goal'].strip()
                or _json(job['acceptance']) != [a.strip() for a in node['accept'] if a.strip()]):
            _fail('job payload or origin mismatch')
        if not workflow_recovery.verify_receipt(conn, project['id'], key, job, state, node['title'].strip(), node['goal'].strip(),
                                                [a.strip() for a in node['accept']], node['role'], orch.clock(),
                                                skill_pin=definition.get('skill_manifest_sha256')):
            _fail('missing or invalid workflow accounting receipt')
        sha, before = job['candidate_commit'], job['base_commit']
        if (job['state'] != 'ready_for_review' or job['base_branch'] != branch
                or type(job['round']) is not int or job['round'] < 0 or not _sha(sha) or not _sha(before)):
            _fail('invalid job state, branch, round or commit')
        handled = state['handled'].get(job['id'])
        if not isinstance(handled, dict) or handled.get('outcome') != 'merged' or not _sha(handled.get('base_after')):
            _fail('job is not handled as merged')
        after = handled['base_after']
        receipts = _rows(conn, "SELECT * FROM requests WHERE kind='merge' AND job_id=? AND status='done'", (job['id'],))
        valid = []
        for receipt in receipts:
            payload, result = _json(receipt['payload']), _json(receipt['result'])
            if (isinstance(payload, dict) and payload.get('job_id') == job['id'] and payload.get('project') == project['id']
                    and isinstance(result, dict) and result.get('merged') is True and result.get('base_after') == after
                    and result.get('project') == project['id'] and result.get('base_branch') == branch
                    and result.get('candidate_commit') == sha):
                valid.append(receipt)
        if not valid:
            _fail('missing matching merge receipt')
        _checks(conn, project, node, job, sha)
        for a, b in ((before, sha), (sha, after), (after, tip)):
            _git(project, 'merge-base', '--is-ancestor', a, b)
        candidates.append(sha)
    return candidates


def collect(conn, project, state, definition, node_id):
    """Return validated candidate SHAs in direct dependency order, or refuse."""
    try:
        return _collect(conn, project, state, definition, node_id)
    except orch.OrchError:
        raise
    except (workflow.WorkflowError, sqlite3.Error, KeyError, TypeError, ValueError, AttributeError, RecursionError) as exc:
        raise orch.OrchError(f'dependency evidence: {exc}') from exc
