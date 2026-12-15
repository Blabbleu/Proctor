"""One-use continuity pin for the private fixed-worker lab. Not an approval."""
import hashlib
import json
from pathlib import Path

from proctor import db
from proctor.pair_proof import PairProof


def _digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _snapshot(conn, proof, settings):
    ids = proof.job_ids
    rows = tuple(db.job(conn, jid) for jid in ids)
    if not PairProof.__call__(proof, conn, settings, rows):
        raise ValueError('invalid mock intake proof')
    info = Path(conn.execute('PRAGMA database_list').fetchone()[2]).stat()
    evidence: dict = {'scope': 'fixed-worker-only-v1', 'ledger': [info.st_dev, info.st_ino],
                'jobs': [dict(row) for row in rows], 'base': proof.base,
                'definition': proof.definition, 'project': proof.project,
                'source': proof._source_pin, 'settings': settings,
                'submitted': proof.state['submitted']}
    for table in ('workflow_disk_claims', 'workflow_accounting_receipts'):
        evidence[table] = [dict(r) for r in conn.execute(f'SELECT * FROM {table} ORDER BY job')]
    for inventory in ('submitted', 'workflow_disk_claims', 'workflow_accounting_receipts'):
        if sorted(r['job'] for r in evidence[inventory]) != sorted(ids):
            raise ValueError('unexpected mock intake inventory')
    return _digest(evidence)


def stage(conn, proof, settings):
    if type(proof) is not PairProof or conn.in_transaction:
        raise ValueError('expected independent mock intake transaction')
    with proof.locked(), conn:
        conn.execute('BEGIN IMMEDIATE')
        digest = _snapshot(conn, proof, settings)
        for name in ('mock_pair_handoff', 'mock_pair_consumed'):
            extra = ', first_job TEXT NOT NULL, second_job TEXT NOT NULL' if name == 'mock_pair_handoff' else ''
            conn.execute(f'CREATE TABLE {name} (id INTEGER PRIMARY KEY CHECK(id=1), digest TEXT NOT NULL{extra})')
            for op in ('UPDATE', 'DELETE', 'INSERT'):
                conn.execute(f'''CREATE TRIGGER {name}_guard_{op} BEFORE {op} ON {name}
                                 WHEN EXISTS (SELECT 1 FROM {name})
                                 BEGIN SELECT RAISE(ABORT, 'immutable mock handoff'); END''')
        conn.execute('INSERT INTO mock_pair_handoff VALUES (1,?,?,?)', (digest, *proof.job_ids))
    return digest


def _read(conn, digest, consumed):
    pins = [tuple(r) for r in conn.execute('SELECT digest,first_job,second_job FROM mock_pair_handoff')]
    uses = [r[0] for r in conn.execute('SELECT digest FROM mock_pair_consumed')]
    if len(pins) != 1 or pins[0][0] != digest or uses != ([digest] if consumed else []):
        raise ValueError('missing, conflicting or replayed mock handoff')
    return pins[0][1:]


def reopen(conn, digest, definition, project, base, settings):
    if conn.in_transaction:
        raise ValueError('expected independent mock intake transaction')
    ids = _read(conn, digest, False)
    proof = PairProof(definition, project, base, ids)
    with proof.locked(), conn:
        conn.execute('BEGIN IMMEDIATE')
        if _read(conn, digest, False) != ids or _snapshot(conn, proof, settings) != digest:
            raise ValueError('mock intake changed before reopen')
    return ids


def verify(conn, digest, proof, settings, *, consumed):
    if digest is None:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name IN ('mock_pair_handoff','mock_pair_consumed')").fetchone():
            raise ValueError('bound mock run requires original digest')
        return
    if _read(conn, digest, consumed) != proof.job_ids:
        raise ValueError('mock handoff job mismatch')
    if not consumed:
        if _snapshot(conn, proof, settings) != digest:
            raise ValueError('mock intake changed before dispatch')
        conn.execute('INSERT INTO mock_pair_consumed VALUES (1,?)', (digest,))
