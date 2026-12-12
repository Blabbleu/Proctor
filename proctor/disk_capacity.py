"""Fail-closed, operator-only disk reservations for isolated workflow labs.

Claims are inserted in the same SQLite transaction as the queued job. They are
intentionally retained: neither a terminal job state nor a missing runner is
proof that later validation/integration can no longer consume disk.
"""
import functools
import json
import os
import sqlite3
from pathlib import Path

from . import common

GIB = 1024 ** 3


class CapacityError(ValueError):
    pass


class CapacityDenied(CapacityError):
    """A fresh measurement definitively failed the capacity thresholds."""
    pass


def policy(settings):
    raw = settings.get('workflow_disk_capacity')
    if raw is None:
        return None
    allowed = {'enabled', 'isolated_lab', 'start_gib', 'floor_gib',
               'worker_gib', 'validation_gib', 'integration_gib'}
    if not isinstance(raw, dict) or set(raw) - allowed or raw.get('enabled') is not True or raw.get('isolated_lab') is not True:
        raise CapacityError('disk capacity requires explicit trusted isolated lab opt-in')
    values = {k: raw.get(k, default) for k, default in (
        ('start_gib', 25), ('floor_gib', 10), ('worker_gib', None),
        ('validation_gib', None), ('integration_gib', None))}
    if any(type(v) is not int or v <= 0 or v > 1048576 for v in values.values()):
        raise CapacityError('invalid disk capacity policy values')
    if values['floor_gib'] < 10 or values['start_gib'] < 25 or values['start_gib'] < values['floor_gib']:
        raise CapacityError('disk capacity start must be at least 25 GiB and floor at least 10 GiB, no greater than start')
    return json.dumps(values, sort_keys=True, separators=(',', ':'))


def _table_exists(conn, name):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def read_snapshot(fn):
    """Use one short snapshot, without changing a caller-owned transaction."""
    @functools.wraps(fn)
    def wrapped(conn, *args, **kwargs):
        own = not conn.in_transaction
        if own:
            conn.execute('BEGIN')
        try:
            return fn(conn, *args, **kwargs)
        finally:
            if own:
                conn.execute('ROLLBACK')
    return wrapped


@read_snapshot
def require_serial_ledger(conn):
    """A v1 hold is uncontested only in the absence of either lab table."""
    if (_table_exists(conn, 'workflow_disk_policy') or
            _table_exists(conn, 'workflow_disk_claims') or
            _table_exists(conn, 'workflow_disk_releases')):
        raise CapacityError('v1 reservation with disk capacity ledger; refusing recovery')


@read_snapshot
def check_policy(conn, settings, candidate=None):
    """Detect policy and ledger drift, including missing tables and work."""
    current = policy(settings)
    has_policy = _table_exists(conn, 'workflow_disk_policy')
    has_claims = _table_exists(conn, 'workflow_disk_claims')
    has_releases = _table_exists(conn, 'workflow_disk_releases')
    if has_releases and not (has_policy and has_claims):
        raise CapacityError('disk release ledger without policy and claims')
    if current is not None or has_policy or has_claims:
        _verify_ledger(conn)
    if has_policy != has_claims:
        raise CapacityError('disk capacity policy or claims table missing')
    try:
        if has_policy:
            rows = conn.execute('SELECT id,policy FROM workflow_disk_policy').fetchall()
            if not rows and current is not None and not has_releases:
                # A never-used, exact empty pair is equivalent to initial opt-in.
                # During reserve the sole job may be the in-transaction candidate.
                from .ledger_contract import OPTIONAL, _expected, _signature
                names = {'workflow_disk_policy', 'workflow_disk_claims'}
                actual = [item for item in _signature(conn) if item[2] in names]
                expected = _expected(OPTIONAL['workflow-capacity-v1'])
                jobs = conn.execute('SELECT id FROM jobs').fetchall()
                if (actual != expected or conn.execute('SELECT 1 FROM workflow_disk_claims LIMIT 1').fetchone()
                    or [tuple(row) for row in jobs] != ([(candidate[3],)] if candidate is not None else [])):
                    raise CapacityError('invalid empty disk capacity ledger')
                _verify_claims(conn, current, candidate)
                return current
            if len(rows) != 1 or tuple(rows[0]) != (1, current):
                raise CapacityError('disk capacity policy changed or unavailable; operator reconciliation required')
            _verify_claims(conn, current, candidate)
            from . import capacity_release
            capacity_release.validate_releases(conn, candidate)
        elif current is not None:
            # Initial opt-in is safe only if no older workflow work is unclaimed.
            _verify_claims(conn, current, candidate)
    except sqlite3.Error as exc:
        raise CapacityError('disk capacity ledger unavailable') from exc
    return current


def _verify_claims(conn, current, candidate=None):
    """Validate every claim and every identifiable workflow job, not just the target."""
    p = json.loads(current)
    expected = GIB * (p['worker_gib'] + p['validation_gib'] + p['integration_gib'])
    claims = (conn.execute('SELECT project,key,nonce,job,bytes FROM workflow_disk_claims').fetchall()
              if _table_exists(conn, 'workflow_disk_claims') else [])
    by_job = {}
    keys = set()
    for row in claims:
        project, key, nonce, job, amount = tuple(row)
        if (not all(isinstance(x, str) and x for x in (project, key, nonce, job))
                or type(amount) is not int or amount != expected
                or job in by_job or (project, key) in keys):
            raise CapacityError('ambiguous disk capacity claims')
        by_job[job] = (project, key, nonce)
        keys.add((project, key))
    candidate_found = False
    for row in conn.execute('SELECT id,project,idem_key,meta FROM jobs'):
        job, project, key, raw = tuple(row)
        try:
            meta = json.loads(raw)
        except (ValueError, TypeError):
            meta = None
        claim = by_job.get(job)
        workflow_job = isinstance(key, str) and key.startswith('workflow-')
        if isinstance(meta, dict) and 'workflow_reservation' in meta:
            workflow_job = True
        if claim is not None:
            if (not isinstance(meta, dict) or meta.get('origin') != 'orchestrator'
                    or claim != (project, key, meta.get('workflow_reservation'))):
                raise CapacityError('disk capacity claim ownership ambiguous')
            del by_job[job]
        elif workflow_job or (candidate is not None and job == candidate[3]):
            if (candidate is None or (project, key, job) != (candidate[0], candidate[1], candidate[3])
                    or not isinstance(meta, dict) or meta.get('origin') != 'orchestrator'
                    or meta.get('workflow_reservation') != candidate[2]):
                raise CapacityError('unclaimed or ambiguous workflow job')
            candidate_found = True
    if by_job:
        raise CapacityError('disk capacity claim without job')
    if candidate is not None and not candidate_found:
        raise CapacityError('disk capacity candidate job missing or already claimed')


def available_bytes():
    """Fresh non-root-available bytes on the STATE filesystem (not total free)."""
    s = os.statvfs(common.STATE)
    try:
        size, available, free, total = s.f_frsize, s.f_bavail, s.f_bfree, s.f_blocks
    except AttributeError as exc:
        raise CapacityError('disk capacity measurement unavailable') from exc
    limit = (1 << 63) - 1
    if (any(type(x) is not int for x in (size, available, free, total))
            or not 0 < size <= limit or not 0 <= available <= free <= total <= limit
            or total * size > limit):
        raise CapacityError('disk capacity measurement unavailable')
    return size * available


def _verify_ledger(conn, require_write=False):
    if conn.isolation_level is not None or (require_write and not conn.in_transaction):
        raise CapacityError('disk capacity requires an autocommit-backed connection and explicit write transaction for admission')
    rows = conn.execute('PRAGMA database_list').fetchall()
    main = [r[2] for r in rows if r[1] == 'main']
    expected = common.STATE / 'db' / 'proctor.db'
    if len(main) != 1 or not main[0] or Path(main[0]).resolve() != expected.resolve():
        raise CapacityError('disk capacity requires the shared STATE ledger')
    try:
        if os.stat(common.STATE).st_dev != os.stat(expected).st_dev:
            raise CapacityError('disk capacity ledger and STATE are on different filesystems')
        if conn.execute('PRAGMA synchronous').fetchone()[0] < 2:
            raise CapacityError('disk capacity requires durable SQLite synchronous mode')
    except OSError as exc:
        raise CapacityError('disk capacity ledger or STATE unavailable') from exc


def reserve(conn, settings, project, key, nonce, job):
    """Called under BEGIN IMMEDIATE after job insertion, before the same COMMIT."""
    candidate = (project, key, nonce, job)
    current = check_policy(conn, settings, candidate)
    if current is None:
        return
    _verify_ledger(conn, require_write=True)
    conn.execute('CREATE TABLE IF NOT EXISTS workflow_disk_policy (id INTEGER PRIMARY KEY CHECK (id=1), policy TEXT NOT NULL)')
    conn.execute('CREATE TABLE IF NOT EXISTS workflow_disk_claims ('
                 'project TEXT NOT NULL, key TEXT NOT NULL, nonce TEXT NOT NULL, job TEXT NOT NULL UNIQUE, '
                 'bytes INTEGER NOT NULL CHECK (bytes > 0), PRIMARY KEY(project,key))')
    if not conn.execute('SELECT 1 FROM workflow_disk_policy').fetchone():
        conn.execute('INSERT INTO workflow_disk_policy VALUES (1,?)', (current,))
    # check_policy already verified all claims and the candidate under this transaction.
    # A pre-existing or malformed claim is never silently treated as a retry.
    if conn.execute('SELECT 1 FROM workflow_disk_claims WHERE (project=? AND key=?) OR job=?', (project, key, job)).fetchone():
        raise CapacityError('ambiguous disk capacity claim')
    p = json.loads(current)
    reserve_bytes = GIB * (p['worker_gib'] + p['validation_gib'] + p['integration_gib'])
    try:
        from . import capacity_release
        released = capacity_release.validate_releases(conn, candidate)
        claims = conn.execute('SELECT job,bytes FROM workflow_disk_claims').fetchall()
        if any(type(r[1]) is not int or r[1] <= 0 for r in claims):
            raise CapacityError('ambiguous disk capacity claims')
        held = sum(amount for job, amount in claims if job not in released)
        free = available_bytes()
        if type(free) is not int or not 0 <= free <= (1 << 63) - 1:
            raise CapacityError('disk capacity measurement unavailable')
        if free < p['start_gib'] * GIB or free - held - reserve_bytes < p['floor_gib'] * GIB:
            raise CapacityDenied('insufficient disk capacity after reservations')
        conn.execute('INSERT INTO workflow_disk_claims VALUES (?,?,?,?,?)', (project, key, nonce, job, reserve_bytes))
    except (OSError, sqlite3.Error, OverflowError) as exc:
        raise CapacityError('disk capacity measurement or accounting unavailable') from exc


@read_snapshot
def verify_job(conn, settings, project, key, nonce, job):
    current = check_policy(conn, settings)
    if current is None:
        return
    if not _table_exists(conn, 'workflow_disk_claims'):
        raise CapacityError('disk capacity claim missing')
    row = conn.execute('SELECT nonce,job,bytes FROM workflow_disk_claims WHERE project=? AND key=?', (project, key)).fetchone()
    p = json.loads(current)
    expected = GIB * (p['worker_gib'] + p['validation_gib'] + p['integration_gib'])
    if row is None or tuple(row) != (nonce, job, expected):
        raise CapacityError('disk capacity claim ownership ambiguous')


def claim_exists(conn, project, key):
    """Whether a claim exists, without creating the optional ledger."""
    return (_table_exists(conn, 'workflow_disk_claims') and
            bool(conn.execute('SELECT 1 FROM workflow_disk_claims WHERE project=? AND key=?',
                              (project, key)).fetchone()))
