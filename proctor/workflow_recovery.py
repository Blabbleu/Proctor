"""Explicit recovery of interrupted workflow admission; never submits work."""
import hashlib
import json
import math
import os
import re
import secrets
import sqlite3

from . import orch, workflow


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate metadata key")
        result[key] = value
    return result


def metadata(raw, pin):
    return json.loads(raw, object_pairs_hook=unique_object if pin is not None else dict)


def payload(title, goal, accept, role):
    data = [title.strip()[:120], goal.strip(), [a.strip() for a in accept if a.strip()], role]
    return hashlib.sha256(json.dumps(data, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()


def reservation(key, lane, ts, title, goal, accept, role, disk_policy=None):
    result = {'version': 1, 'key': key, 'lane': lane, 'ts': ts,
              'payload': payload(title, goal, accept, role), 'nonce': secrets.token_hex(32)}
    if disk_policy is not None:
        result.update(version=2, disk_policy=disk_policy)
    return result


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
    values = (project, pending["key"], job, pending["ts"], pending["lane"], pending["payload"], pending["nonce"])
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workflow_accounting_receipts'").fetchone():
        prior = conn.execute("SELECT project,key,job,ts,lane,payload,nonce FROM workflow_accounting_receipts WHERE project=? AND key=? LIMIT 2", values[:2]).fetchall()
        if len(prior) > 1 or (prior and tuple(prior[0]) != values):
            raise workflow.WorkflowError("ambiguous receipt; refusing recovery")
    waits = workflow.capacity_waits(st)
    if any(pin != pending.get('disk_policy') for pin in waits.values()):
        raise workflow.WorkflowError('workflow capacity wait policy mismatch; refusing recovery')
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
    prior = conn.execute('SELECT project,key,job,ts,lane,payload,nonce FROM workflow_accounting_receipts WHERE project=? AND key=? LIMIT 2', values[:2]).fetchall()
    if len(prior) > 1 or (prior and tuple(prior[0]) != values):
        raise workflow.WorkflowError('ambiguous receipt; refusing recovery')
    if not prior:
        conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', values)
    waits.pop(pending['key'], None)
    del st['workflow_pending']
    durable_state(store, st)


def verify_receipt(conn, project, key, job, st, title, goal, accept, role, now, *, skill_pin=None):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workflow_accounting_receipts'").fetchone():
        return False
    rows = conn.execute('SELECT job,ts,lane,payload,nonce FROM workflow_accounting_receipts WHERE project=? AND key=? LIMIT 2', (project, key)).fetchall()
    if len(rows) != 1:
        # Legacy jobs lack evidence that their JSON debit was committed under a
        # reservation. A submitted row or claimed origin alone is forgeable;
        # do not silently bless it as a receipt. Operator intervention is needed.
        return False
    jid, ts, lane, digest, nonce = tuple(rows[0])
    try:
        meta = metadata(job['meta'], skill_pin)
        valid = (jid == job['id'] and type(ts) in (int,float) and math.isfinite(ts) and ts > 0
                 and isinstance(nonce, str) and re.fullmatch('[0-9a-f]{64}', nonce)
                 and lane in ('main', 'research') and digest == payload(title, goal, accept, role)
                 and meta.get('origin') == 'orchestrator' and meta.get('workflow_reservation') == nonce
                 and meta.get('workflow_lane') == lane and meta.get('role') == role
                 and (skill_pin is None or meta.get('workflow_skill_manifest_sha256') == skill_pin)
                 and job['title'] == title and job['goal'] == goal and json.loads(job['acceptance']) == accept)
        matching = [s for s in st['submitted'] if s.get('job') == jid]
        expected = {'job': jid, 'ts': ts, **({'lane': lane} if lane != 'main' else {})}
        valid = valid and (matching == [expected] if matching or ts > now - 48 * 3600 else True)
        return bool(valid)
    except (ValueError, TypeError, AttributeError, KeyError):
        return False


def reconcile(definition, node_id, conn, *, expected_nonce=None, wait_required=False):
    # A caller's transaction may pin an older WAL snapshot and hide a
    # committed job and claim. Never clear or account a hold from that view.
    if conn.in_transaction:
        raise workflow.WorkflowError('active database transaction; refusing recovery')
    info = workflow.inspect_workflow(definition, conn)
    node = next((n for n in definition['nodes'] if n['id'] == node_id), None)
    if node is None:
        raise workflow.WorkflowError('unknown node')
    key = workflow.node_key(info['definition_sha256'], node_id)
    store = orch.Store(definition['project'])
    with store.locked(durable=True) as st:
        # An unfinished SELECT can pin a stale WAL snapshot even when
        # in_transaction is false. A write reservation detects that snapshot.
        try:
            conn.execute('BEGIN IMMEDIATE')
        except sqlite3.Error as exc:
            raise workflow.WorkflowError('cannot obtain fresh database snapshot; refusing recovery') from exc
        try:
            conn.execute('ROLLBACK')
        except sqlite3.Error as exc:
            raise workflow.WorkflowError('cannot release snapshot check; refusing recovery') from exc
        from . import skill_pin
        pin = skill_pin.verify(definition)
        skill_pin.verify_siblings(conn, definition['project'], st, definition, node_id, pin, orch.clock())
        pending = st.get('workflow_pending')
        if pending is None:
            raise workflow.WorkflowError('no pending workflow admission')
        base_fields = {'version', 'key', 'lane', 'ts', 'payload', 'nonce'}
        if not isinstance(pending, dict) or type(pending.get('version')) is not int:
            raise workflow.WorkflowError('malformed or legacy reservation; refusing recovery')
        version = pending['version']
        if (version not in (1, 2) or
                set(pending) != base_fields | ({'disk_policy'} if version == 2 else set())
                | ({'skill_manifest_sha256'} if pin is not None else set())):
            raise workflow.WorkflowError('malformed or legacy reservation; refusing recovery')
        if expected_nonce is not None and (not isinstance(expected_nonce, str)
                or not re.fullmatch(r'[0-9a-f]{64}', expected_nonce)
                or pending['nonce'] != expected_nonce):
            raise workflow.WorkflowError('reservation nonce changed; refusing recovery')
        if wait_required and (version != 2 or expected_nonce is None
                or workflow.capacity_waits(st).get(key) != pending.get('disk_policy')):
            raise workflow.WorkflowError('matching capacity wait required for recovery')
        if any(pin != pending.get('disk_policy') for pin in workflow.capacity_waits(st).values()):
            raise workflow.WorkflowError('workflow capacity wait policy mismatch; refusing recovery')
        ts, lane = pending['ts'], pending['lane']
        if (pending['key'] != key or (pin is not None and pending.get('skill_manifest_sha256') != pin)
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
        from . import disk_capacity
        try:
            if version == 1:
                disk_capacity.require_serial_ledger(conn)
            else:
                # The pin is durable before the first insertion, when no lab
                # tables may yet exist. Validate both policy and ledger anyway.
                settings = orch.load_settings()
                current = disk_capacity.policy(settings)
                if not isinstance(pending['disk_policy'], str) or current is None or current != pending['disk_policy']:
                    raise disk_capacity.CapacityError('disk capacity policy changed or unavailable; refusing recovery')
                disk_capacity._verify_ledger(conn)
                disk_capacity.check_policy(conn, settings)
                if rows:
                    disk_capacity.verify_job(conn, settings, definition['project'], key,
                                             pending['nonce'], rows[0]['id'])
        except disk_capacity.CapacityError as exc:
            raise workflow.WorkflowError(str(exc)) from exc
        if not rows:
            if (conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workflow_accounting_receipts'").fetchone()
                    and conn.execute('SELECT 1 FROM workflow_accounting_receipts WHERE project=? AND key=?',
                                     (definition['project'], key)).fetchone()):
                raise workflow.WorkflowError('workflow receipt without job; refusing recovery')
            del st['workflow_pending']
            return {'result': 'cleared'}
        job = rows[0]
        try:
            meta = metadata(job['meta'], pin)
            acc = json.loads(job['acceptance'])
            valid = (isinstance(meta, dict) and meta.get('origin') == 'orchestrator'
                     and meta.get('workflow_reservation') == pending['nonce']
                     and meta.get('workflow_lane') == lane and meta.get('role') == node['role']
                     and skill_pin.matches(meta, pin)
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
