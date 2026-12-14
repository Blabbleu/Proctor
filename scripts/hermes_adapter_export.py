#!/usr/bin/env python3
"""Export and compare the pinned, workflow-free Hermes Proctor bundle offline."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / 'scripts/hermes_adapter_catalog.json'
CATALOG_SHA256 = 'b929a92c7d3be017b262cdfc0fff04e584aa865002a9fd4a74f2e01257c87cda'
COMMIT = 'ac343efdfa2a686194c8ef71906d7eda7fb2d4e9'
TREE = '9588a7da570d3be61b9ed4db334858841b8def26'
ARCHIVE_SHA256 = '65cc5109fdfeceeea715ce25fd2da2b7d122f43bc1868fe0dcec5bc2c972abcf'
ALLOWED = frozenset(('LICENSE', 'README.md', '__init__.py', 'plugin.yaml',
                     'sample_check.py', 'sample_worker.py',
                     'tests/test_demo.py', 'tests/test_receipt.py'))
MAX_CATALOG = 16 * 1024
MAX_FILE = 1024 * 1024
MAX_ARCHIVE = 2 * 1024 * 1024


def bounded_regular_file(path, limit, modes=None):
    """Read at most limit+1 bytes, refusing links, special files and oversized files."""
    if not all(hasattr(os, flag) for flag in ('O_NOFOLLOW', 'O_NONBLOCK')):
        raise ValueError('secure file access is unavailable on this platform')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError('not a bounded regular file: ' + str(path))
        if modes is not None and stat.S_IMODE(info.st_mode) not in modes:
            raise ValueError('unsupported source file mode: ' + str(path))
        chunks = []
        remaining = limit + 1
        while remaining:
            chunk = os.read(fd, min(remaining, 65536))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b''.join(chunks)
        if len(data) > limit:
            raise ValueError('file too large: ' + str(path))
        return data
    finally:
        os.close(fd)


def catalog():
    raw = bounded_regular_file(CATALOG, MAX_CATALOG)
    if hashlib.sha256(raw).hexdigest() != CATALOG_SHA256:
        raise ValueError('catalog artifact digest mismatch')
    obj = json.loads(raw)
    if (set(obj) != {'repository', 'commit', 'tree', 'archive_sha256', 'files'}
            or obj['repository'] != 'https://github.com/Blabbleu/hermes-proctor'
            or obj['commit'] != COMMIT or obj['tree'] != TREE
            or obj['archive_sha256'] != ARCHIVE_SHA256
            or not isinstance(obj['files'], dict) or set(obj['files']) != ALLOWED):
        raise ValueError('catalog metadata mismatch')
    for name, record in obj['files'].items():
        if (not isinstance(record, dict) or set(record) != {'size', 'sha256', 'git_blob'}
                or type(record['size']) is not int or not 0 <= record['size'] <= MAX_FILE
                or not isinstance(record['sha256'], str)
                or not re.fullmatch(r'[0-9a-f]{64}', record['sha256'])
                or not isinstance(record['git_blob'], str)
                or not re.fullmatch(r'[0-9a-f]{40}', record['git_blob'])):
            raise ValueError('invalid catalog record: ' + name)
    return obj['files']


def source_snapshot(source, expected):
    if source.is_symlink() or not source.is_dir():
        raise ValueError('source must be a real directory')
    found_files, found_dirs = set(), set()
    def fail_walk(error):
        raise error
    for directory, dirs, files in os.walk(source, followlinks=False, onerror=fail_walk):
        path = Path(directory)
        for name in dirs:
            child = path / name
            if child.is_symlink() or not child.is_dir():
                raise ValueError('non-directory or symlink in source')
            found_dirs.add(child.relative_to(source).as_posix())
        for name in files:
            child = path / name
            rel = child.relative_to(source).as_posix()
            if not stat.S_ISREG(child.lstat().st_mode):
                raise ValueError('source file is not regular: ' + rel)
            found_files.add(rel)
    if found_dirs != {'tests'} or found_files != ALLOWED:
        raise ValueError('source inventory differs from pinned allowlist')
    result = {}
    for name in sorted(ALLOWED):
        record = expected[name]
        data = bounded_regular_file(source / name, record['size'], {0o600, 0o644})
        blob = hashlib.sha1(b'blob ' + str(len(data)).encode('ascii') + b'\0' + data).hexdigest()
        if (len(data) != record['size'] or hashlib.sha256(data).hexdigest() != record['sha256']
                or blob != record['git_blob']):
            raise ValueError('source bytes differ from catalog: ' + name)
        result[name] = data
    return result


def archive_bytes(files):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode='w', format=tarfile.USTAR_FORMAT) as tar:
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = ''
            info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('verify', 'export'):
        command = sub.add_parser(action)
        command.add_argument('--source', type=Path, default=ROOT / 'addons/hermes-proctor')
        if action == 'verify':
            command.add_argument('--archive', type=Path, help='also compare complete archive bytes')
        else:
            command.add_argument('--output', type=Path, required=True, help='new tar path; never overwritten')
    args = parser.parse_args()
    try:
        expected = catalog()
        snapshot = source_snapshot(args.source, expected)
        data = archive_bytes(snapshot)
        if len(data) > MAX_ARCHIVE or hashlib.sha256(data).hexdigest() != ARCHIVE_SHA256:
            raise ValueError('deterministic archive digest mismatch')
        if args.action == 'verify':
            if args.archive is not None and bounded_regular_file(args.archive, len(data)) != data:
                raise ValueError('archive differs byte-for-byte from source export')
            print('PASS: source' + (' and archive' if args.archive else '') + ' match pinned catalog')
        else:
            if args.output.resolve().is_relative_to(args.source.resolve()):
                raise ValueError('output must be outside source')
            # Exclusive creation avoids replacing an existing file or following a symlink.
            with args.output.open('xb') as f:
                f.write(data)
            print('PASS: exported pinned catalog bundle (' + hashlib.sha256(data).hexdigest() + ')')
        return 0
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, RecursionError) as exc:
        print('adapter export: ' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
