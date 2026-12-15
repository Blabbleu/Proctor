"""Durable capacity claims for an exclusively owned disposable offline lab ledger.

This is not a broker integration or authority to launch workers. The trusted
controller must fence all other writers and own an existing BEGIN IMMEDIATE.
"""
import datetime
import json
import math
import re
import sqlite3
import time
from decimal import Decimal, InvalidOperation
from fractions import Fraction

from . import common, disk_capacity


class PairQuotaError(ValueError):
    """The pair cannot be safely reserved."""


def _bounded_decimal(n, *, positive=False):
    # Bound both scale and coefficient before converting to exact rationals.
    # This also rejects hostile stored exponents without allocating huge ints.
    if (not n.is_finite() or n < 0 or (positive and n <= 0)
            or len(n.as_tuple().digits) > 64
            or (n and not -100 <= n.adjusted() <= 100)
            or not -164 <= n.as_tuple().exponent <= 100):
        raise PairQuotaError('invalid numeric value')
    return n


def _number(value, *, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise PairQuotaError('invalid numeric value')
    return _bounded_decimal(Decimal(str(value)), positive=positive)


def reserve_pair(conn, *, run_id, binding_sha256, jobs, settings, now):
    """Reserve two entire task ceilings; return a stable reservation dictionary.

    Never commits. The caller must already own BEGIN IMMEDIATE. All failures
    roll back this function's writes to a savepoint, not the caller's work.
    """
    if not conn.in_transaction:
        raise PairQuotaError('caller must own BEGIN IMMEDIATE')
    try:
        conn.execute('SAVEPOINT pair_quota_reserve')
        result = _reserve(conn, run_id, binding_sha256, jobs, settings, now)
        conn.execute('RELEASE pair_quota_reserve')
        return result
    except BaseException:
        if conn.in_transaction:
            conn.execute('ROLLBACK TO pair_quota_reserve')
            conn.execute('RELEASE pair_quota_reserve')
        raise


def _identity(run_id, binding, jobs):
    return (isinstance(run_id, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', run_id, flags=re.ASCII)
            and isinstance(binding, str) and re.fullmatch(r'[0-9a-f]{64}', binding)
            and type(jobs) is tuple and len(jobs) == 2 and jobs[0] != jobs[1]
            and all(isinstance(j, str) and j and len(j) <= 256 for j in jobs))


_CLEAN_META_KEYS = frozenset(('origin', 'role', 'workflow_reservation', 'workflow_lane',
                              'workflow_skill_manifest_sha256', 'workflow_base_guard'))


def _clean_metadata(raw):
    """Parse a strict, duplicate-free JSON object; allow only submission fields."""
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate metadata key')
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError('invalid JSON constant')

    def finite_float(value):
        result = float(value)
        if not math.isfinite(result):
            raise ValueError('non-finite JSON number')
        return result

    try:
        if not isinstance(raw, str):
            raise ValueError('metadata must be text')
        meta = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_constant,
                          parse_float=finite_float)
        if not isinstance(meta, dict) or not meta.keys() <= _CLEAN_META_KEYS:
            raise ValueError('unexpected metadata')
        if any(not isinstance(value, str) for key, value in meta.items()
               if key != 'workflow_base_guard'):
            raise ValueError('invalid submission metadata value')
        return meta
    except (ValueError, TypeError, RecursionError) as exc:
        raise PairQuotaError('invalid or unclean job metadata') from exc


def verify_untouched_job(conn, job):
    """Check lifecycle evidence identically for authority and quota."""
    row = conn.execute('SELECT project,harness,model,state,cancel_requested,attempt_seq,current_attempt,started_at,phase_container,round,infra_retries,deadline,finished_at,session_id,phase_started_at,phase_deadline,step,reason,kill_reason,candidate_commit,failure_sig,publication,retry_of,image,meta FROM jobs WHERE id=?', (job,)).fetchone()
    if (not row or tuple(row[1:6]) != ('codex', 'gpt-6.1-terra', 'queued', 0, 0)
            or any(row[i] is not None for i in (6, 7, 8, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22, 23))
            or row[9] != 0 or row[10] != 0 or row[16] != '' or row[17] != ''):
        raise PairQuotaError('job is not an untouched queued Codex job')
    _clean_metadata(row[24])
    for table in ('attempts', 'tokens', 'checks', 'requests', 'usage', 'gateway_blocks', 'outbox'):
        if conn.execute('SELECT 1 FROM ' + table + ' WHERE job_id=? LIMIT 1', (job,)).fetchone():
            raise PairQuotaError('job has prior activity')
    events = conn.execute('SELECT kind,msg,data FROM events WHERE job_id=? LIMIT 2', (job,)).fetchall()
    if events:
        kind, msg, data = events[0]
        prefix, suffix = 'submitted by ', ' via cli'
        if (len(events) != 1 or kind != 'submit' or not isinstance(msg, str)
                or not msg.startswith(prefix) or not msg.endswith(suffix)
                or len(msg) <= len(prefix) + len(suffix)
                or data != json.dumps({'harness': 'codex', 'model': 'gpt-6.1-terra'})):
            raise PairQuotaError('job has prior activity')
    return row


def _reserve(conn, run_id, binding, jobs, settings, now):
    if not _identity(run_id, binding, jobs):
        raise PairQuotaError('invalid reservation identity')
    try:
        if disk_capacity.policy(settings) is None:
            raise PairQuotaError('isolated lab disk policy required')
        timestamp = _number(now, positive=True)
        budget = settings['budget']
        task, daycap, monthcap = (_number(budget[k], positive=True) for k in ('per_task_usd', 'per_day_usd', 'per_month_usd'))
        quota = settings['quota']
        if quota.get('enabled') is not True:
            raise PairQuotaError('quota guard required')
        max5 = _number(quota.get('max_5h', .85), positive=True)
        max7 = _number(quota.get('max_7d', .90), positive=True)
        if max5 > Decimal('.85') or max7 > Decimal('.90'):
            raise PairQuotaError('quota limit relaxed')
        price = common.price_for(settings, 'gpt-6.1-terra')
        for key in ('input', 'output', 'cache_read', 'cache_write'):
            _number(price[key], positive=True)
        q = conn.execute('SELECT ts,util_5h,util_7d,status,overage_status,source,reset_deadline FROM quota WHERE id=2').fetchone()
        if not q or q[5] not in ('synthetic', 'gateway'):
            raise PairQuotaError('missing or unsupported OpenAI quota source')
        qt = _number(q[0], positive=True)
        q5, q7 = (_number(q[i]) for i in (1, 2))
        if q[6] is not None and _number(q[6], positive=True) <= timestamp:
            raise PairQuotaError('quota reset expired')
        if timestamp < qt or Fraction(timestamp) - Fraction(qt) > 600 or q5 >= max5 or q7 >= max7:
            raise PairQuotaError('stale or over-limit quota reading')
        if q[3] not in (None, 'allowed', 'allowed_warning') or q[4] not in (None, 'credits=false'):
            raise PairQuotaError('quota status blocks')
        if conn.execute('SELECT 1 FROM tokens WHERE revoked IS NOT 1 LIMIT 1').fetchone() or conn.execute('SELECT 1 FROM detached_launches LIMIT 1').fetchone():
            raise PairQuotaError('active or unknown token, or launch')
        project_id = None
        for job in jobs:
            row = verify_untouched_job(conn, job)
            if project_id is not None and project_id != row[0]:
                raise PairQuotaError('cross-project pair')
            project_id = row[0]
            project = common.load_project(project_id)
            allowed = project['harness'].get('allowed')
            if (not project.get('enabled') or not isinstance(allowed, list) or 'codex' not in allowed
                    or not common.model_allowed(project, settings, 'gpt-6.1-terra')):
                raise PairQuotaError('harness or model not approved for project')
        # SQLite serializes this write with every other lab reservation.
        conn.execute('CREATE TABLE IF NOT EXISTS pair_quota_reservations (run_id TEXT PRIMARY KEY, binding_sha256 TEXT NOT NULL, job1 TEXT NOT NULL, job2 TEXT NOT NULL, task_usd TEXT NOT NULL, created_at REAL NOT NULL)')
        rows = conn.execute('SELECT run_id,binding_sha256,job1,job2,task_usd,created_at FROM pair_quota_reservations').fetchall()
        seen_runs, seen_bindings, seen_jobs = set(), set(), set()
        reserved, replay = Fraction(0), None
        for r in rows:
            rid, rbinding, job1, job2, amount, created = r
            pair = (job1, job2)
            if not _identity(rid, rbinding, pair) or rid in seen_runs or rbinding in seen_bindings or any(j in seen_jobs for j in pair):
                raise PairQuotaError('invalid or duplicate reservation identity')
            if not isinstance(amount, str) or len(amount) > 128:
                raise PairQuotaError('invalid reservation amount')
            value = _bounded_decimal(Decimal(amount), positive=True)
            if _number(created, positive=True) > timestamp:
                raise PairQuotaError('invalid reservation amount or timestamp')
            seen_runs.add(rid)
            seen_bindings.add(rbinding)
            seen_jobs.update(pair)
            reserved += Fraction(value) * 2
            if rid == run_id:
                if (rbinding, *pair) != (binding, *jobs) or value != task:
                    raise PairQuotaError('conflicting replay')
                replay = r
            elif rbinding == binding or any(j in pair for j in jobs):
                raise PairQuotaError('conflicting reservation')
        day = time.strftime('%Y-%m-%d', time.localtime(float(timestamp)))
        usage = conn.execute('SELECT day,cost_usd,reserved_usd FROM usage').fetchall()
        daily = monthly = Fraction(0)
        for date, cost, hold in usage:
            if (not isinstance(date, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date)
                    or datetime.date.fromisoformat(date).isoformat() != date or date > day):
                raise PairQuotaError('invalid or future usage date')
            amount = Fraction(_number(cost)) + Fraction(_number(hold))
            if date == day:
                daily += amount
            if date[:7] == day[:7]:
                monthly += amount
        proposed = Fraction(0) if replay is not None else Fraction(task) * 2
        if daily + reserved + proposed > Fraction(daycap) or monthly + reserved + proposed > Fraction(monthcap):
            raise PairQuotaError('insufficient shared budget')
        if replay is not None:
            return {'run_id': run_id, 'binding_sha256': binding, 'jobs': jobs, 'task_usd': replay[4], 'created_at': replay[5]}
        amount = str(task)
        conn.execute('INSERT INTO pair_quota_reservations VALUES (?,?,?,?,?,?)', (run_id, binding, *jobs, amount, float(timestamp)))
        return {'run_id': run_id, 'binding_sha256': binding, 'jobs': jobs, 'task_usd': amount, 'created_at': float(timestamp)}
    except PairQuotaError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation, OverflowError, OSError, sqlite3.Error) as exc:
        raise PairQuotaError('quota evidence unavailable or invalid') from exc
