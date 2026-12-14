"""Verify opt-in workflow identity against the checkout public core bundle.

This records identity only: it never loads skill text into a prompt or selects
an external store. The checkout and its parent directories must be trusted.
"""
import base64
import json
import sqlite3
from pathlib import Path

from . import workflow

ROOT = Path(__file__).resolve().parents[1]
CORE_ROOT = ROOT / 'skills'


def verify(definition):
    pin = definition.get('skill_manifest_sha256')
    if pin is None:
        return None
    try:
        from . import portable_skills
        _, raw = portable_skills.verify_bundle(CORE_ROOT)
        if portable_skills.digest(raw) != pin:
            raise ValueError('digest mismatch')
    except Exception as exc:
        # Fail closed without disclosing paths, source data, or verifier details.
        raise workflow.WorkflowError('public core skill pin unverifiable') from exc
    return pin


def matches(meta, pin):
    return pin is None or (isinstance(meta, dict) and meta.get('workflow_skill_manifest_sha256') == pin)


def verify_siblings(conn, project, state, definition, node_id, pin, now):
    """Do not admit/recover a sibling over inconsistent persisted identity."""
    if pin is None:
        return
    from . import workflow_recovery

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate metadata key")
            result[key] = value
        return result

    try:
        submitted = state.get("submitted")
        if not isinstance(submitted, list) or any(not isinstance(x, dict) for x in submitted):
            raise ValueError("invalid accounting")
        has_receipts = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workflow_accounting_receipts'").fetchone()
        digest = workflow.definition_hash(definition)
        for node in definition['nodes']:
            if node['id'] == node_id:
                continue
            key = workflow.node_key(digest, node['id'])
            rows = conn.execute('SELECT * FROM jobs WHERE project=? AND idem_key=? LIMIT 2',
                                (project, key)).fetchall()
            receipts = (conn.execute('SELECT job FROM workflow_accounting_receipts WHERE project=? AND key=? LIMIT 2',
                                     (project, key)).fetchall() if has_receipts else [])
            if len(rows) > 1 or len(receipts) > 1 or bool(rows) != bool(receipts):
                raise ValueError("ambiguous sibling evidence")
            if rows:
                meta = json.loads(rows[0]['meta'], object_pairs_hook=unique_object)
                if not isinstance(meta, dict) or not workflow_recovery.verify_receipt(
                    conn, project, key, rows[0], state, node['title'].strip()[:120],
                    node['goal'].strip(), [a.strip() for a in node['accept'] if a.strip()],
                    node['role'], now, skill_pin=pin):
                    raise ValueError("invalid sibling evidence")
    except (ValueError, TypeError, AttributeError, KeyError, sqlite3.Error) as exc:
        raise workflow.WorkflowError('sibling skill identity or accounting mismatch') from exc


def worker_payload(pin):
    """Snapshot only the verified public bundle for the offline mock worker.

    Re-hash the bytes actually read, rather than trusting the earlier scan. The
    trusted checkout and its parents must not be modified concurrently.
    """
    from . import portable_skills
    try:
        manifest, raw = portable_skills.verify_bundle(CORE_ROOT, expected_manifest=pin)
        total = len(raw)
        files = {}
        for name, digest in sorted(manifest['files'].items()):
            data = portable_skills.read_bounded(CORE_ROOT / name, portable_skills.FILE_LIMIT)
            total += len(data)
            if total > 32 * 1024 * 1024 or portable_skills.digest(data) != digest:
                raise ValueError('bundle changed or too large')
            files[name] = base64.b64encode(data).decode('ascii')
        payload = {'manifest': base64.b64encode(raw).decode('ascii'), 'files': files}
        return json.dumps(payload, sort_keys=True, separators=(',', ':')).encode('ascii')
    except Exception as exc:
        raise workflow.WorkflowError('public core worker input unverifiable') from exc
