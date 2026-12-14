"""Offline mock worker: validate and consume public bytes from stdin only.

No skill text is interpreted, executed, used as a prompt, or opened by path.
This program is deliberately separate from all production harnesses.
"""
import base64
import hashlib
import json
import os
import re
import sys

LIMIT = 48 * 1024 * 1024


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate key')
        out[key] = value
    return out


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run():
    if len(sys.argv) != 2 or not re.fullmatch(r'[0-9a-f]{64}', sys.argv[1]):
        raise ValueError('invalid pin')
    raw = sys.stdin.buffer.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('oversize input')
    data = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(data, dict) or set(data) != {'manifest', 'files'} or not isinstance(data['files'], dict):
        raise ValueError('invalid input')
    manifest_raw = base64.b64decode(data['manifest'], validate=True)
    if digest(manifest_raw) != sys.argv[1]:
        raise ValueError('manifest mismatch')
    manifest = json.loads(manifest_raw, object_pairs_hook=unique)
    expected = manifest['files']
    if not isinstance(expected, dict) or not expected or set(expected) != set(data['files']):
        raise ValueError('file list mismatch')
    files = {}
    for name, encoded in data['files'].items():
        content = base64.b64decode(encoded, validate=True)
        files[name] = digest(content)
        if files[name] != expected[name]:
            raise ValueError('file mismatch')
    # Only hashes leave the worker; bytes are consumed by hashing above.
    print(json.dumps({'manifest': digest(manifest_raw), 'files': files,
                      'input_sha256': digest(raw), 'pid': os.getpid()},
                     sort_keys=True, separators=(',', ':')))


if __name__ == '__main__':
    try:
        run()
    except Exception:
        sys.exit(1)
