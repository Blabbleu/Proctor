"""Read-only, point-in-time compatibility and drain inspection for a ledger.

The unversioned schema is recognized only by an exact structural signature;
user_version 0 alone is never evidence of compatibility. A drained snapshot
is not a writer fence: callers must first stop admissions and fence writers.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import math
import re
import sqlite3
from pathlib import Path

from .common import TERMINAL

_TOKEN = re.compile(r"--[^\n]*(?:\n|$)|/\*.*?\*/|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|`(?:``|[^`])*`|\[[^]]*\]|[A-Za-z_][A-Za-z_0-9]*|\d+(?:\.\d+)?|[^\s]", re.S)


def _normalize(sql):
    if sql is None:
        return None
    return [t if t[0] in "'\"`[" else t.lower() for t in _TOKEN.findall(sql)
            if not t.startswith(("--", "/*"))]


def _signature(conn):
    rows = conn.execute("SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name").fetchall()
    if any(row[0] == "trigger" for row in rows):
        raise ValueError("triggers are not supported")
    return [(typ, name, table, _normalize(sql)) for typ, name, table, sql in rows]


def _expected(schema):
    conn = sqlite3.connect(":memory:")
    try:
        def authorize(action, arg1, arg2, database, source):
            if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        conn.set_authorizer(authorize)
        conn.executescript(schema)
        if any(conn.execute('PRAGMA '+field).fetchone()[0] for field in ('user_version','application_id')):
            raise ValueError("unknown expected schema version")
        return _signature(conn)
    finally:
        conn.close()


# Explicit, versioned schema sets. Never derive DDL from a candidate package.
OPTIONAL = {
    'workflow-accounting-v1': '''CREATE TABLE IF NOT EXISTS workflow_accounting_receipts (
        project TEXT NOT NULL, key TEXT NOT NULL, job TEXT NOT NULL,
        ts REAL NOT NULL, lane TEXT NOT NULL, payload TEXT NOT NULL, nonce TEXT NOT NULL,
        PRIMARY KEY(project, key), UNIQUE(job));''',
    'workflow-capacity-v1': '''CREATE TABLE IF NOT EXISTS workflow_disk_policy (id INTEGER PRIMARY KEY CHECK (id=1), policy TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS workflow_disk_claims (
        project TEXT NOT NULL, key TEXT NOT NULL, nonce TEXT NOT NULL, job TEXT NOT NULL UNIQUE,
        bytes INTEGER NOT NULL CHECK (bytes > 0), PRIMARY KEY(project,key));''',
    'workflow-release-v2': '''CREATE TABLE workflow_disk_releases (job TEXT PRIMARY KEY NOT NULL, project TEXT NOT NULL, key TEXT NOT NULL, nonce TEXT NOT NULL, evidence TEXT NOT NULL, UNIQUE(project,key))''',
}


def _planner_state_number(value):
    return type(value) in (int, float) and (type(value) is int or math.isfinite(value))

def validate_planner_state(saved):
    if not isinstance(saved, dict):
        raise ValueError("state is not an object")
    for key, typ in (("handled", dict), ("submitted", list)):
        if key in saved and not isinstance(saved[key], typ):
            raise ValueError("invalid " + key)
    for key in ("enabled_at", "last_wake"):
        if key in saved and saved[key] is not None and not _planner_state_number(saved[key]):
            raise ValueError("invalid " + key)
    if saved.get("decisions_sha") is not None and not isinstance(saved["decisions_sha"], str):
        raise ValueError("invalid decisions_sha")
    if saved.get("next_approval") is not None and (type(saved["next_approval"]) is not int or saved["next_approval"] < 0):
        raise ValueError("invalid next_approval")
    for item in saved.get("submitted", []):
        if (not isinstance(item, dict) or not _planner_state_number(item.get("ts"))
                or not isinstance(item.get("job"), str) or not item["job"]
                or ("lane" in item and item["lane"] not in ("main", "research"))):
            raise ValueError("invalid submitted row")
    for item in saved.get("handled", {}).values():
        if (not isinstance(item, dict) or ("ts" in item and not _planner_state_number(item["ts"]))
                or not isinstance(item.get("outcome"), str)):
            raise ValueError("invalid handled row")

def parse_planner_state(raw):
    """Parse and validate saved state without initializing or modifying it."""
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("duplicate key")
            obj[key] = value
        return obj

    def invalid_number(value):
        raise ValueError("nonfinite number")

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("nonfinite number")
        return number

    saved = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                       parse_constant=invalid_number, parse_float=finite_float)
    validate_planner_state(saved)
    return saved


def strict_json(text):
    def object_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate JSON key')
            result[key] = value
        return result
    return json.loads(text, object_pairs_hook=object_pairs)


def inspect_ledger(path: Path, expected_schema: str, planner_states=None, settings=None) -> dict:
    """Inspect an existing ledger in a single WAL-aware read transaction.

    Raises ValueError if unavailable, malformed, versioned or incompatible.
    Busy categories may overlap; zero means only that the snapshot is quiet.
    """
    try:
        expected = _expected(expected_schema)
        with closing(sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro", uri=True,
                                     isolation_level=None)) as conn:
            conn.execute("PRAGMA query_only=ON")
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("BEGIN")
            if any(conn.execute('PRAGMA '+field).fetchone()[0] for field in ('user_version','application_id')):
                raise ValueError("unknown ledger schema version")
            signature = _signature(conn)
            supported = None
            for mask in range(1 << len(OPTIONAL)):
                selected = [name for i, name in enumerate(OPTIONAL) if mask & (1 << i)]
                if signature == _expected(expected_schema + '\n' + '\n'.join(OPTIONAL[n] for n in selected)):
                    supported = selected
                    break
            if supported is None or ('workflow-release-v2' in supported and not
                                     {'workflow-accounting-v1', 'workflow-capacity-v1'} <= set(supported)):
                raise ValueError("incompatible ledger schema")
            encoded = json.dumps(signature, ensure_ascii=True, separators=(",", ":")).encode()
            counts = {}
            for typ, name, _, _ in signature:
                if typ == "table" and not name.startswith("sqlite_"):
                    quoted = '"' + name.replace('"', '""') + '"'
                    counts[name] = conn.execute("SELECT count(*) FROM " + quoted).fetchone()[0]
            def count(query, args=()):
                return conn.execute(query, args).fetchone()[0]
            marks = ",".join("?" for _ in TERMINAL)
            busy = {
                "nonterminal_jobs": count("SELECT count(*) FROM jobs WHERE state NOT IN (" + marks + ")", TERMINAL),
                # A closed, pre-claim cancellation is history, not a reservation.
                # An outstanding pointer or claim still blocks activation, as does
                # any surviving runner in the separate live Docker inventory.
                "open_attempts": count("""SELECT count(*) FROM attempts a LEFT JOIN jobs j ON j.id=a.job_id
                    WHERE a.ended_at IS NULL OR a.status='running' OR j.id IS NULL
                    OR (a.status='lost' AND (j.state!='cancelled' OR j.current_attempt IS NOT NULL
                        OR j.phase_container IS NOT NULL))"""),
                "unreconciled_launches": count("""SELECT count(*) FROM detached_launches d
                    LEFT JOIN attempts a ON a.id=d.attempt_id
                    LEFT JOIN jobs j ON j.id=a.job_id
                    WHERE a.id IS NULL OR j.id IS NULL OR a.ended_at IS NULL OR a.status='lost'
                       OR (j.current_attempt=d.attempt_id AND j.phase_container IS NOT NULL)"""),
                "inconsistent_claims": count("""SELECT count(*) FROM jobs j WHERE
                    (j.state IN (""" + marks + """) AND (j.current_attempt IS NOT NULL OR j.phase_container IS NOT NULL))
                    OR (j.current_attempt IS NOT NULL AND NOT EXISTS
                        (SELECT 1 FROM attempts a WHERE a.id=j.current_attempt AND a.job_id=j.id AND a.seq=j.attempt_seq))
                    OR (j.phase_container IS NOT NULL AND NOT EXISTS
                        (SELECT 1 FROM attempts a JOIN detached_launches d ON d.attempt_id=a.id
                         WHERE a.id=j.current_attempt AND a.job_id=j.id AND a.seq=j.attempt_seq
                         AND a.container=j.phase_container))""", TERMINAL),
                "pending_requests": count("SELECT count(*) FROM requests WHERE status NOT IN ('done','error')"),
                "pending_outbox": count("SELECT count(*) FROM outbox WHERE status NOT IN ('sent','skipped')"),
                "unrevoked_tokens": count("SELECT count(*) FROM tokens WHERE revoked != 1"),
            }
            skill_pins = {}
            released = set()
            missing_receipts = 0
            has_receipts = 'workflow-accounting-v1' in supported
            for jid, key, raw in conn.execute('SELECT id,idem_key,meta FROM jobs'):
                try:
                    meta = strict_json(raw)
                    if not isinstance(meta, dict):
                        raise ValueError('invalid job metadata')
                except (TypeError, ValueError):
                    # Corrupt metadata may hide a workflow reservation.
                    missing_receipts += 1
                    continue
                if 'workflow_skill_manifest_sha256' in meta:
                    pin = meta['workflow_skill_manifest_sha256']
                    if not isinstance(pin, str) or not re.fullmatch(r'[0-9a-f]{64}', pin):
                        raise ValueError('invalid workflow skill identity')
                    skill_pins[jid] = pin
                if (isinstance(key, str) and key.startswith('workflow-')) or 'workflow_reservation' in meta:
                    if not has_receipts or not conn.execute(
                            'SELECT 1 FROM workflow_accounting_receipts WHERE job=?', (jid,)).fetchone():
                        missing_receipts += 1
            if missing_receipts:
                busy['unresolved_workflow_receipts'] = missing_receipts
            if has_receipts:
                from .workflow_recovery import verify_receipt
                import time
                conn.row_factory = sqlite3.Row
                for receipt in conn.execute('SELECT project,key,job FROM workflow_accounting_receipts').fetchall():
                    project, key, jid = tuple(receipt)
                    job = conn.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
                    try:
                        meta = strict_json(job['meta']) if job is not None else None
                        acceptance = strict_json(job['acceptance']) if job is not None else None
                        state = (planner_states or {})[project]
                        valid = (isinstance(key, str) and re.fullmatch(r'workflow-[0-9a-f]{64}-[a-z][a-z0-9_-]{0,31}', key)
                                 and job is not None and job['project'] == project and job['idem_key'] == key
                                 and conn.execute('SELECT count(*) FROM jobs WHERE project=? AND idem_key=?', (project, key)).fetchone()[0] == 1
                                 and isinstance(meta, dict) and isinstance(meta.get('role'), str)
                                 and isinstance(acceptance, list) and all(isinstance(x, str) for x in acceptance)
                                 and verify_receipt(conn, project, key, job, state, job['title'], job['goal'],
                                                    acceptance, meta['role'], time.time()))
                    except (KeyError, TypeError, ValueError, AttributeError):
                        valid = False
                    if not valid:
                        raise ValueError('unresolved or mismatched workflow receipt')
            if 'workflow-capacity-v1' in supported:
                from . import disk_capacity, capacity_release
                policies = [tuple(row) for row in conn.execute('SELECT id,policy FROM workflow_disk_policy')]
                claims = [tuple(row) for row in conn.execute('SELECT job FROM workflow_disk_claims')]
                if policies:
                    if len(policies) != 1 or policies[0] != (1, disk_capacity.policy(settings or {})) or not claims:
                        raise ValueError('disk capacity policy changed or unexplained')
                    disk_capacity._verify_claims(conn, policies[0][1])
                elif claims:
                    raise ValueError('disk capacity policy missing')
                elif (disk_capacity.policy(settings or {}) is None or count('SELECT count(*) FROM jobs')
                      or 'workflow-release-v2' in supported):
                    raise ValueError('empty disk capacity ledger not eligible for restart')
                released = capacity_release.validate_releases(conn) if 'workflow-release-v2' in supported else set()
                busy['workflow_disk_claims'] = sum(job not in released for (job,) in claims)
            return {"schema_sha256": hashlib.sha256(encoded).hexdigest(), "busy": busy, "counts": counts,
                    "optional": supported,
                    "skill_pins": sorted({pin for jid, pin in skill_pins.items() if jid not in released}),
                    "historical_pins": sorted({pin for jid, pin in skill_pins.items() if jid in released})}
    except (sqlite3.Error, OSError, TypeError, UnicodeError) as exc:
        raise ValueError("invalid or unreadable ledger or expected schema") from exc
