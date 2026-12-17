#!/usr/bin/env python3
"""Prepare only reviewed Git blobs for the disposable activation workflow.

This is unprivileged preflight, not an installer or an authentication mechanism.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys

PRIOR_COMMIT = '5bea3e6c0871b740e661fa4d2b072979a23b2930'
PRIOR_TREE = '2fc73f69e3e27e61aa5df572263d0535a6ab6702'
PRIOR_RELEASE = '87d881c322b137711f3b5cf112f9ac6dcfc44503b2b5c25fa428f37777899b1c'


def stage(repo, destination, reviewed, event, release):
    if not re.fullmatch('[0-9a-f]{40}', reviewed or '') or not re.fullmatch('[0-9a-f]{40}', event or ''):
        raise ValueError('reviewed and event SHA must be full lowercase commit IDs')
    if not re.fullmatch('[0-9a-f]{64}', release or ''):
        raise ValueError('release pin must be a lowercase SHA256')
    env = {'PATH': '/usr/bin:/bin', 'HOME': '/dev/null', 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0', 'GIT_NO_LAZY_FETCH': '1'}
    def git(*args):
        p = subprocess.run(['/usr/bin/git', '-C', str(repo), *args], env=env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=60)
        if p.returncode:
            raise ValueError('Git verification failed or required history is missing')
        return p.stdout
    head = git('rev-parse', '--verify', 'HEAD^{commit}').decode('ascii').strip()
    if head != reviewed or head != event:
        raise ValueError('reviewed SHA, event SHA and checkout HEAD differ')
    git('merge-base', '--is-ancestor', PRIOR_COMMIT, reviewed)
    tree = git('rev-parse', PRIOR_COMMIT + ':proctor').decode('ascii').strip()
    if tree != PRIOR_TREE:
        raise ValueError('historical package tree mismatch')

    def entries(treeish):
        result = {}
        raw = git('ls-tree', '-rz', '--full-tree', treeish)
        for entry in raw.split(b'\0'):
            if not entry:
                continue
            meta, name = entry.split(b'\t', 1)
            mode, kind, oid = meta.split(b' ')
            name = name.decode('utf-8')
            path = PurePosixPath(name)
            if (mode not in (b'100644', b'100755') or kind != b'blob'
                    or path.is_absolute() or not path.parts or str(path) != name
                    or any(part in ('.', '..', '.git') for part in path.parts)
                    or name in result):
                raise ValueError('unsupported Git tree entry')
            result[name] = (mode, oid.decode('ascii'))
        if not result:
            raise ValueError('empty Git tree')
        return result

    def package(entries, prefix):
        selected = {}
        for name, (mode, oid) in entries.items():
            if not name.startswith(prefix):
                continue
            leaf = name[len(prefix):]
            if '/' in leaf or not leaf.endswith('.py') or mode != b'100644':
                raise ValueError('package must contain only flat regular Python files')
            selected[leaf] = git('cat-file', 'blob', oid)
        if not selected:
            raise ValueError('empty package')
        return selected

    def digest(files):
        manifest = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
        return hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    checked = entries(reviewed)
    prior_entries = entries(PRIOR_TREE)
    target_package = package(checked, 'proctor/')
    prior_package = package(prior_entries, '')
    if digest(target_package) != release or digest(prior_package) != PRIOR_RELEASE or release == PRIOR_RELEASE:
        raise ValueError('actual package release pin mismatch')
    destination = Path(destination)
    destination.mkdir(mode=0o755)  # exclusive: never merge with existing bytes
    try:
        os.chmod(destination, 0o755)
        checkout = destination / 'checkout'
        checkout.mkdir(mode=0o755)
        os.chmod(checkout, 0o755)
        for name, (mode, oid) in checked.items():
            path = checkout / name
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
            # Directories must be searchable by the eventual service account.
            for parent in (path.parent, *path.parent.parents):
                if parent == destination:
                    break
                os.chmod(parent, 0o755)
            data = target_package[name[8:]] if name.startswith('proctor/') else git('cat-file', 'blob', oid)
            with path.open('xb') as f:
                f.write(data)
            os.chmod(path, 0o755 if mode == b'100755' else 0o644)
        old = destination / 'prior' / 'proctor'
        old.mkdir(parents=True, mode=0o755)
        os.chmod(old.parent, 0o755)
        os.chmod(old, 0o755)
        for name, data in prior_package.items():
            path = old / name
            with path.open('xb') as f:
                f.write(data)
            os.chmod(path, 0o644)
        # Recompute from actual staged bytes, independently of the package code.
        for path, expected in ((checkout / 'proctor', release), (old, PRIOR_RELEASE)):
            files = {p.name: p.read_bytes() for p in path.iterdir() if p.is_file() and not p.is_symlink()}
            if digest(files) != expected:
                raise ValueError('staged package release pin mismatch')
    except BaseException:
        shutil.rmtree(destination)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', required=True, type=Path)
    parser.add_argument('--destination', required=True, type=Path)
    args = parser.parse_args()
    try:
        stage(args.repo, args.destination, os.environ.get('REVIEWED_SHA'),
              os.environ.get('EVENT_SHA'), os.environ.get('RELEASE_SHA256'))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print('activation preflight refused: ' + str(exc), file=sys.stderr)
        return 1
    print('Reviewed checkout and historical package staged and independently pinned.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
