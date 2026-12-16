#!/usr/bin/python3 -B
"""Fixed, trusted fixture worker; not a general-purpose editing agent."""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time

BASE = b'def normalize(value):\n    return value\n'
OUTPUT = b'def normalize(value):\n    return " ".join(value.split())\n'
SKILL_SHA256 = '9dd6723f4e354bfb30ba119e030821739be7cbaa72a75e365bbf8ce0c45362cf'


def main():
    if len(sys.argv) != 4 or sys.argv[1] not in ('title', 'company'):
        raise SystemExit('expected role title or company, output directory and skill')
    role, out, skill = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    digest = hashlib.sha256(skill.read_bytes()).hexdigest()
    if digest != SKILL_SHA256:
        raise SystemExit('fixture skill digest mismatch')
    for name in ('title', 'company'):
        path = Path(name + '.py')
        if not stat.S_ISREG(path.lstat().st_mode) or path.read_bytes() != BASE:
            raise SystemExit('unexpected fixture file')
    verified = time.time_ns()
    Path(role + '.py').write_bytes(OUTPUT)
    marker = out / 'ready.tmp'
    marker.write_text(json.dumps({'sha256': digest, 'verified_ns': verified, 'pid': os.getpid()}))
    marker.replace(out / 'ready')
    if sys.stdin.readline() != 'release\n':
        raise SystemExit('explicit release required')
    (out / 'worker.jsonl').write_text(json.dumps({'type': 'result', 'subtype': 'mock'}))
    (out / 'report.json').write_text(json.dumps({'status': 'done'}))


if __name__ == '__main__':
    main()
