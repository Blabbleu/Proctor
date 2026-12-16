#!/usr/bin/env python3
"""Offline, privacy-preserving aggregate for an explicitly exported ledger."""
import argparse
from bisect import bisect_left, bisect_right
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile

MAX_FILE = 128 * 1024 * 1024


def read_private(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077 or st.st_size > MAX_FILE:
            raise ValueError('not a private regular file')
        data = bytearray()
        while len(data) <= MAX_FILE:
            b = os.read(fd, min(1024 * 1024, MAX_FILE + 1 - len(data)))
            if not b:
                break
            data.extend(b)
        end = os.fstat(fd)
        if len(data) > MAX_FILE or (st.st_ino, st.st_dev, st.st_size, st.st_mtime_ns, st.st_ctime_ns) != (end.st_ino, end.st_dev, end.st_size, end.st_mtime_ns, end.st_ctime_ns):
            raise ValueError('source changed')
        return bytes(data)
    finally:
        os.close(fd)


def source_files(p):
    names = [p, Path(str(p)+'-wal'), Path(str(p)+'-shm'), Path(str(p)+'-journal')]
    return {q.name: read_private(q) for q in names if os.path.lexists(q)}


def pairs(items):
    result = {}
    for k, v in items:
        if k in result:
            raise ValueError('duplicate metadata key')
        result[k] = v
    return result


def bad_constant(_):
    raise ValueError('nonfinite metadata')


def finite_float(value):
    result = float(value)
    if not math.isfinite(result): raise ValueError('nonfinite metadata')
    return result


def fingerprint(project, goal, acceptance):
    return hashlib.sha256(json.dumps([project, goal, acceptance], ensure_ascii=True, separators=(',', ':')).encode()).digest()


def report(path, start, end):
    if not all(math.isfinite(x) for x in (start, end)) or end <= start or end-start > 86400:
        raise ValueError('invalid interval')
    p = Path(path)
    if not p.is_absolute() or p.resolve() != p:
        raise ValueError('absolute non-symlink path required')
    parent = p.parent.stat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid() or parent.st_mode & 0o077:
        raise ValueError('private directory required')
    before = source_files(p)
    if p.name not in before or p.name+'-journal' in before:
        raise ValueError('missing or unclean export')
    header = before[p.name][:20]
    wal, shm = p.name+'-wal', p.name+'-shm'
    if (wal in before) != (shm in before) or (len(header) >= 20 and header[18] == 2 and wal not in before):
        raise ValueError('incomplete WAL export')
    with tempfile.TemporaryDirectory() as d:
        for name, data in before.items():
            target = Path(d)/name
            target.write_bytes(data)
            target.chmod(0o600)
        # SQLite may coordinate through the *copy* of shm, never the source.
        conn = sqlite3.connect((Path(d)/p.name).as_uri()+'?mode=ro', uri=True)
        try:
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
            rows = conn.execute("SELECT id,project,goal,acceptance,idem_key,retry_of,meta,candidate_commit,created_at,round,harness FROM jobs WHERE state='ready_for_review' AND finished_at>=? AND finished_at<?", (start,end)).fetchall()
            result = dict(completed_ordinary=0, completed_mock=0, completed_workflow=0, classification_ambiguous=0, explicit_retries=0, retry_link_ambiguous=0, duplicate_work_candidates=0, duplicate_order_ambiguous=0, missing_validation_evidence=0)
            selected = []
            keys = set()
            for ident, project, goal, acceptance, key, retry, meta, candidate, created, rnd, harness in rows:
                m = json.loads(meta, object_pairs_hook=pairs, parse_constant=bad_constant, parse_float=finite_float)
                if not isinstance(m, dict):
                    raise ValueError('invalid metadata')
                if (isinstance(key,str) and key.startswith('workflow-')) or any(k.startswith('workflow_') for k in m):
                    result['completed_workflow'] += 1
                    continue
                if harness == 'mock':
                    result['completed_mock'] += 1
                    continue
                if harness not in ('codex','claude-code','opencode'):
                    result['classification_ambiguous'] += 1
                    continue
                result['completed_ordinary'] += 1
                if not isinstance(created, (int,float)) or not math.isfinite(created) or type(rnd) is not int or rnd < 0:
                    raise ValueError('invalid job chronology')
                if retry:
                    result['explicit_retries'] += 1
                    parent_row = conn.execute('SELECT project,created_at FROM jobs WHERE id=?', (retry,)).fetchone()
                    if not parent_row or parent_row[0] != project or not isinstance(parent_row[1],(float,int)) or not math.isfinite(parent_row[1]) or parent_row[1] >= created:
                        result['retry_link_ambiguous'] += 1
                else:
                    digest = fingerprint(project,goal,acceptance)
                    keys.add(digest)
                    selected.append((digest,created))
                checks = conn.execute('SELECT required,commit_sha,exit_code,status FROM checks WHERE job_id=? AND stage=?', (ident,'validate-r'+str(rnd))).fetchall()
                if not candidate or not any(c[0] == 1 for c in checks) or any(c[0] == 1 and (c[1] != candidate or c[2] != 0 or c[3] != 'pass') for c in checks):
                    result['missing_validation_evidence'] += 1
            # One streaming pass; only timestamps for selected matching fingerprints are retained.
            matches = {key: [] for key in keys}
            if keys:
                for project, goal, acceptance, created, harness, retry, idem, meta in conn.execute('SELECT project,goal,acceptance,created_at,harness,retry_of,idem_key,meta FROM jobs'):
                    if retry or harness not in ('codex','claude-code','opencode') or (isinstance(idem,str) and idem.startswith('workflow-')):
                        continue
                    digest = fingerprint(project,goal,acceptance)
                    if digest not in matches:
                        continue
                    m = json.loads(meta, object_pairs_hook=pairs, parse_constant=bad_constant, parse_float=finite_float)
                    if not isinstance(m,dict): raise ValueError('invalid metadata')
                    if any(k.startswith('workflow_') for k in m): continue
                    if not isinstance(created,(float,int)) or not math.isfinite(created): raise ValueError('invalid chronology')
                    matches[digest].append(created)
            for values in matches.values(): values.sort()
            for digest, created in selected:
                values = matches[digest]
                if bisect_left(values,created): result['duplicate_work_candidates'] += 1
                if bisect_right(values,created)-bisect_left(values,created) > 1: result['duplicate_order_ambiguous'] += 1
            result.update(observation='INCONCLUSIVE', scheduler_evidence='INCOMPLETE', restart_evidence='INCOMPLETE', interval_seconds=end-start)
        finally:
            conn.close()
    if source_files(p) != before:
        raise ValueError('source changed during read')
    return result


def main():
    parser = argparse.ArgumentParser(description='Offline aggregate of a private exported Proctor ledger')
    parser.add_argument('--ledger', required=True)
    parser.add_argument('--start', required=True, type=float)
    parser.add_argument('--end', required=True, type=float)
    args = parser.parse_args()
    try:
        result = report(args.ledger, args.start, args.end)
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError):
        print('Cannot read a valid private exported ledger or interval.', file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0

if __name__ == '__main__': sys.exit(main())
