"""Explicit recovery of interrupted workflow admission; never submits work."""
import hashlib
import json
import math
import re
import secrets

from . import orch, workflow


def payload(title, goal, accept, role):
    data = [title.strip()[:120], goal.strip(), [a.strip() for a in accept if a.strip()], role]
    return hashlib.sha256(json.dumps(data, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()


def reservation(key, lane, ts, title, goal, accept, role):
    return {'version': 1, 'key': key, 'lane': lane, 'ts': ts,
            'payload': payload(title, goal, accept, role), 'nonce': secrets.token_hex(32)}


def reconcile(definition, node_id, conn):
    info = workflow.inspect_workflow(definition, conn)
    node = next((n for n in definition['nodes'] if n['id'] == node_id), None)
    if node is None or node['depends_on']:
        raise workflow.WorkflowError('unknown or unsupported node')
    key = workflow.node_key(info['definition_sha256'], node_id)
    with orch.Store(definition['project']).locked() as st:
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
        if not matching:
            submitted.append(expected)
        del st['workflow_pending']
        return {'result': 'recovered', 'id': job['id']}
