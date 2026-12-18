#!/usr/bin/python3 -B
"""Fixed, trusted fixture worker; not a general-purpose editing agent.

Detached invocation: ROLE OUT SKILL --detached CONTROL JOB_ID ATTEMPT TIMEOUT.
CONTROL must be a separate controller-owned directory. After reading ready, the
controller atomically renames a UTF-8 JSON release into CONTROL/release. Its
only keys are job_id, attempt, role, and nonce, copied exactly from ready. The
release must be a regular file of at most 4096 bytes; invalid or stale input
fails instead of waiting for replacement. TIMEOUT is seconds, from 0.05 to 60.
JOB_ID and ATTEMPT are 1-128 ASCII letters, digits, underscores, dots or dashes.
A future harness must enforce the ownership and read-only mount boundary; this
fixture does not establish isolation or protect against a hostile controller.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import time

BASE = b'def normalize(value):\n    return value\n'
OUTPUT = b'def normalize(value):\n    return " ".join(value.split())\n'
SKILL_SHA256 = '9dd6723f4e354bfb30ba119e030821739be7cbaa72a75e365bbf8ce0c45362cf'


def detached_args(args, out):
    if len(args) != 5:
        raise SystemExit('expected --detached CONTROL JOB_ID ATTEMPT TIMEOUT')
    control, job, attempt, timeout_text = args[1:]
    if args[0] != '--detached' or not all(re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', s) for s in (job, attempt)):
        raise SystemExit('invalid detached identity')
    try:
        timeout = float(timeout_text)
    except ValueError:
        raise SystemExit('invalid timeout')
    if not math.isfinite(timeout) or not .05 <= timeout <= 60:
        raise SystemExit('invalid timeout')
    # Keep the controller path separate from the worker's writable trees.
    control_path = Path(control).resolve(strict=True)
    for writable in (out.resolve(strict=True), Path.cwd().resolve()):
        if control_path == writable or control_path in writable.parents or writable in control_path.parents:
            raise SystemExit('control directory must be separate')
    fd = os.open(control, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        try:
            os.stat('release', dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise SystemExit('preexisting release')
        for name in ('ready', 'ready.tmp', 'report.json', 'worker.jsonl'):
            if os.path.lexists(out / name):
                raise SystemExit('preexisting output')
    except BaseException:
        os.close(fd)
        raise
    return fd, job, attempt, timeout


def wait_release(fd, expected, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            release_fd = os.open('release', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=fd)
        except FileNotFoundError:
            time.sleep(min(.01, max(0, deadline - time.monotonic())))
            continue
        try:
            if not stat.S_ISREG(os.fstat(release_fd).st_mode):
                raise ValueError('release is not a regular file')
            data = os.read(release_fd, 4097)
        finally:
            os.close(release_fd)
        if len(data) > 4096:
            raise ValueError('release too large')
        def unique_pairs(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('duplicate release key')
                result[key] = value
            return result
        release = json.loads(data.decode('utf-8'), object_pairs_hook=unique_pairs)
        if release != expected:
            raise ValueError('release mismatch')
        if time.monotonic() >= deadline:
            raise ValueError('release timeout')
        return
    raise ValueError('release timeout')


def write_exclusive(path, data):
    # Create privately before granting read access; never follow or replace an
    # existing output, including one appearing after the initial preflight.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(data)
        stream.flush()
        os.fchmod(stream.fileno(), 0o640)


def main():
    if len(sys.argv) not in (4, 9) or sys.argv[1] not in ('title', 'company'):
        raise SystemExit('expected role title or company, output directory and skill')
    role, out, skill = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    detached = detached_args(sys.argv[4:], out) if len(sys.argv) == 9 else None
    try:
        # Bind the control directory before native initialization can claim
        # a detached worker's closed stdin slot. Resolve before editing.
        import ctypes
        rename = ctypes.CDLL(None, use_errno=True).renameat2
        digest = hashlib.sha256(skill.read_bytes()).hexdigest()
        if digest != SKILL_SHA256:
            raise SystemExit('fixture skill digest mismatch')
        for name in ('title', 'company'):
            path = Path(name + '.py')
            if not stat.S_ISREG(path.lstat().st_mode) or path.read_bytes() != BASE:
                raise SystemExit('unexpected fixture file')
        verified = time.time_ns()
        edited = Path(role + '.py')
        edited.write_bytes(OUTPUT)
        if edited.read_bytes() != OUTPUT:
            raise SystemExit('fixture edit verification failed')
        ready = {'sha256': digest, 'verified_ns': verified, 'pid': os.getpid()}
        if detached:
            fd, job, attempt, timeout = detached
            expected = {'job_id': job, 'attempt': attempt, 'role': role, 'nonce': secrets.token_hex(32)}
            ready.update(expected)
        marker = out / 'ready.tmp'
        write_exclusive(marker, json.dumps(ready))
        # The controller requires one link even on its first read. Publish in
        # one Linux namespace operation, refusing any competing destination.
        at_fdcwd, rename_noreplace = -100, 1
        if rename(at_fdcwd, os.fsencode(marker), at_fdcwd, os.fsencode(out / 'ready'), rename_noreplace):
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err))
        if detached:
            wait_release(fd, expected, timeout)
        elif sys.stdin.readline() != 'release\n':
            raise SystemExit('explicit release required')
        write_exclusive(out / 'worker.jsonl', json.dumps({'type': 'result', 'subtype': 'mock'}))
        write_exclusive(out / 'report.json', json.dumps({'status': 'done'}))
    finally:
        if detached:
            os.close(detached[0])


if __name__ == '__main__':
    main()
