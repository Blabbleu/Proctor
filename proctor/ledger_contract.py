"""Read-only, point-in-time compatibility and drain inspection for a ledger.

The unversioned schema is recognized only by an exact structural signature;
user_version 0 alone is never evidence of compatibility. A drained snapshot
is not a writer fence: callers must first stop admissions and fence writers.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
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


def inspect_ledger(path: Path, expected_schema: str) -> dict:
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
            if signature != expected:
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
            return {"schema_sha256": hashlib.sha256(encoded).hexdigest(), "busy": busy, "counts": counts}
    except (sqlite3.Error, OSError, TypeError, UnicodeError) as exc:
        raise ValueError("invalid or unreadable ledger or expected schema") from exc
