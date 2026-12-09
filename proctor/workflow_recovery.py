"""Explicit recovery of interrupted workflow admission; never submits work."""
import hashlib
import json
import math
import os
import re
import secrets

from . import orch, workflow


def payload(title, goal, accept, role):
    data = [title.strip()[:120], goal.strip(), [a.strip() for a in accept if a.strip()], role]
    return hashlib.sha256(json.dumps(data, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()


def reservation(key, lane, ts, title, goal, accept, role):
    return {'version': 1, 'key': key, 'lane': lane, 'ts': ts,
            'payload': payload(title, goal, accept, role), 'nonce': secrets.token_hex(32)}


def receipts(conn):
    conn.execute('CREATE TABLE IF NOT EXISTS workflow_accounting_receipts ('
                 'project TEXT NOT NULL, key TEXT NOT NULL, job TEXT NOT NULL, '
                 'ts REAL NOT NULL, lane TEXT NOT NULL, payload TEXT NOT NULL, nonce TEXT NOT NULL, '
                 'PRIMARY KEY(project, key), UNIQUE(job))')


def durable_state(store, st):
    store.write('state.json', json.dumps(st, indent=1, sort_keys=True, default=str) + '\n')
    with open(store.path('state.json'), 'rb') as state_file:
        os.fsync(state_file.fileno())
    fd = os.open(store.dir, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def commit_accounting(store, st, conn, project, job, pending):
    """Under the project lock: JSON debit + hold, then SQLite receipt, then clear hold.

    The hold is deliberately durable across both writes: interruption at any
    boundary blocks admission until reconcile proves the reservation and debit.
    Never manufacture a receipt from a bare job or a bare submitted row.
    """
    expected = {'job': job, 'ts': pending['ts'], **({'lane': pending['lane']} if pending['lane'] != 'main' else {})}
    matching = [s for s in st['submitted'] if s.get('job') == job]
    if matching and matching != [expected]:
        raise workflow.WorkflowError('ambiguous accounting; refusing recovery')
    if not matching:
        st['submitted'].append(expected)
    durable_state(store, st)
    saved = store.load_state()
    if saved.get('workflow_pending') != pending or [s for s in saved['submitted'] if s.get('job') == job] != [expected]:
        raise workflow.WorkflowError('accounting write mismatch; refusing recovery')
    if conn.in_transaction or conn.isolation_level is not None:
        raise workflow.WorkflowError('uncommitted database transaction; refusing accounting')
    receipts(conn)
    values = (project, pending['key'], job, pending['ts'], pending['lane'], pending['payload'], pending['nonce'])
    prior = conn.execute('SELECT project,key,job,ts,lane,payload,nonce FROM workflow_accounting_receipts WHERE project=? AND key=?', values[:2]).fetchone()
    if prior is not None and tuple(prior) != values:
        raise workflow.WorkflowError('ambiguous receipt; refusing recovery')
    if prior is None:
        conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', values)
    del st['workflow_pending']


def verify_receipt(conn, project, key, job, st, title, goal, accept, role, now):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workflow_accounting_receipts'").fetchone():
        return False
    r = conn.execute('SELECT job,ts,lane,payload,nonce FROM workflow_accounting_receipts WHERE project=? AND key=?', (project, key)).fetchone()
    if r is None:
        # Legacy jobs lack evidence that their JSON debit was committed under a
        # reservation. A submitted row or claimed origin alone is forgeable;
        # do not silently bless it as a receipt. Operator intervention is needed.
        return False
    jid, ts, lane, digest, nonce = tuple(r)
    try:
        meta = json.loads(job['meta'])
        valid = (jid == job['id'] and type(ts) in (int,float) and math.isfinite(ts) and ts > 0
                 and isinstance(nonce, str) and re.fullmatch('[0-9a-f]{64}', nonce)
                 and lane in ('main', 'research') and digest == payload(title, goal, accept, role)
                 and meta.get('origin') == 'orchestrator' and meta.get('workflow_reservation') == nonce
                 and meta.get('workflow_lane') == lane and meta.get('role') == role
                 and job['title'] == title and job['goal'] == goal and json.loads(job['acceptance']) == accept)
        matching = [s for s in st['submitted'] if s.get('job') == jid]
        expected = {'job': jid, 'ts': ts, **({'lane': lane} if lane != 'main' else {})}
        valid = valid and (matching == [expected] if matching or ts > now - 48 * 3600 else True)
        return bool(valid)
    except (ValueError, TypeError, AttributeError, KeyError):
        return False


def reconcile(definition, node_id, conn):
    info = workflow.inspect_workflow(definition, conn)
    node = next((n for n in definition['nodes'] if n['id'] == node_id), None)
    if node is None:
        raise workflow.WorkflowError('unknown node')
    key = workflow.node_key(info['definition_sha256'], node_id)
    store = orch.Store(definition['project'])
    with store.locked() as st:
        pending = st.get('workflow_pending')
        if pending is None:
            raise workflow.WorkflowError('no pending workflow admission')
        if not isinstance(pending, dict) or set(pending) != {'version', 'key', 'lane', 'ts', 'payload', 'nonce'}:
            raise workflow.WorkflowError('malformed or legacy reservation; refusing recovery')
        ts, lane = pending['ts'], pending['lane']
        if (type(pending['version']) is not int or pending['version'] != 1 or pending['key'] != key
            or lane not in ('main', 'research') or type(ts) not in (int, float) or not math.isfinite(ts) or ts <= 0
            or not isinstance(pending['nonce'], str) or not re.fullmatch(r'[0-9a-f]{64}', pending['nonce'])
            or pending['payload'] != payload(node['title'], node['goal'], node['accept'], node['role'])):
            raise workflow.WorkflowError('reservation does not match workflow; refusing recovery')
        rows = conn.execute('SELECT * FROM jobs WHERE project=? AND idem_key=?', (definition['project'], key)).fetchall()
        submitted = st.get('submitted')
        if not isinstance(submitted, list) or any(not isinstance(x, dict) for x in submitted):
            raise workflow.WorkflowError('invalid accounting; refusing recovery')
        if len(rows) > 1:
            raise workflow.WorkflowError('ambiguous jobs; refusing recovery')
        if not rows:
            del st['workflow_pending']
            return {'result': 'cleared'}
        job = rows[0]
        try:
            meta = json.loads(job['meta'])
            acc = json.loads(job['acceptance'])
            valid = (isinstance(meta, dict) and meta.get('origin') == 'orchestrator'
                     and meta.get('workflow_reservation') == pending['nonce']
                     and meta.get('workflow_lane') == lane and meta.get('role') == node['role']
                     and job['title'] == node['title'].strip()[:120] and job['goal'] == node['goal'].strip()
                     and acc == [x.strip() for x in node['accept'] if x.strip()])
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise workflow.WorkflowError('job does not match reservation; refusing recovery')
        matching = [s for s in submitted if s.get('job') == job['id']]
        expected = {'job': job['id'], 'ts': ts, **({'lane': lane} if lane != 'main' else {})}
        if matching and matching != [expected]:
            raise workflow.WorkflowError('ambiguous accounting; refusing recovery')
        commit_accounting(store, st, conn, definition['project'], job['id'], pending)
        return {'result': 'recovered', 'id': job['id']}
