"""Offline, fixture-only sibling join. This is not a landing authority."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from .sibling_scope import prove_literal_scopes


class JoinError(ValueError):
    pass


def join(repo, base, left_ref, left, left_paths, right_ref, right, right_paths, lab_ref):
    if os.geteuid() == 0:
        raise JoinError('root is forbidden')
    repo = Path(repo)
    if not repo.is_absolute() or repo != Path(os.path.realpath(repo)):
        raise JoinError('repository path must be absolute and contain no links')
    st = repo.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
        raise JoinError('repository must be owner-controlled and private')
    def walk_error(exc):
        raise JoinError('repository traversal failed') from exc
    for root, dirs, files in os.walk(repo, followlinks=False, onerror=walk_error):
        for name in dirs + files:
            s = os.lstat(os.path.join(root, name))
            if s.st_uid != os.geteuid() or s.st_mode & 0o022 or stat.S_ISLNK(s.st_mode) or (not stat.S_ISDIR(s.st_mode) and (not stat.S_ISREG(s.st_mode) or s.st_nlink != 1)):
                raise JoinError('linked, writable by others, or unsafe repository storage')
    if any((repo / name).exists() for name in ('objects/info/alternates', 'objects/info/http-alternates', 'info/attributes', 'info/grafts', 'shallow', 'commondir')):
        raise JoinError('external storage, grafts, shallow history and local attributes are forbidden')
    env = {'PATH': '/usr/bin:/bin', 'HOME': '/dev/null', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_ATTR_NOSYSTEM': '1', 'GIT_TERMINAL_PROMPT': '0', 'GIT_AUTHOR_NAME': 'Proctor Lab', 'GIT_AUTHOR_EMAIL': 'lab@invalid', 'GIT_COMMITTER_NAME': 'Proctor Lab', 'GIT_COMMITTER_EMAIL': 'lab@invalid', 'GIT_AUTHOR_DATE': '2000-01-01T00:00:00+0000', 'GIT_COMMITTER_DATE': '2000-01-01T00:00:00+0000'}
    def git(*args, data=None, check=True):
        p = subprocess.run(['git', '--no-replace-objects', '-c', 'core.hooksPath=/dev/null', '--git-dir', str(repo), *args], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=30)
        if check and p.returncode:
            raise JoinError('git operation failed: ' + p.stderr.decode('utf-8', 'replace').strip())
        return p
    if git('rev-parse', '--is-bare-repository').stdout.strip() != b'true':
        raise JoinError('bare repository required')
    config = git('config', '--local', '--list', '--name-only').stdout.decode().splitlines()
    if set(config) - {'core.repositoryformatversion', 'core.filemode', 'core.bare', 'core.logallrefupdates', 'extensions.objectformat'}:
        raise JoinError('unsupported repository configuration')
    if not all(re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', x) for x in (base, left, right)) or len({base, left, right}) != 3:
        raise JoinError('three distinct full object IDs required')
    if not all(x.startswith('refs/heads/') for x in (left_ref, right_ref)) or left_ref == right_ref or not lab_ref.startswith('refs/proctor/lab/'):
        raise JoinError('invalid ref namespace')
    for ref in (left_ref, right_ref, lab_ref):
        git('check-ref-format', ref)
        if git('symbolic-ref', '-q', ref, check=False).returncode == 0:
            raise JoinError('symbolic refs forbidden')
    def check_head():
        ref = 'HEAD'
        seen = set()
        while True:
            if ref == lab_ref:
                raise JoinError('lab ref aliases HEAD')
            if ref in seen:
                raise JoinError('cyclic HEAD symbolic ref')
            seen.add(ref)
            result = git('symbolic-ref', '--no-recurse', '-q', ref, check=False)
            if result.returncode == 1:
                if ref == 'HEAD' and git('rev-parse', '--verify', 'HEAD^{commit}', check=False).returncode:
                    raise JoinError('invalid HEAD')
                return
            if result.returncode:
                raise JoinError('cannot resolve HEAD')
            ref = result.stdout.decode('ascii').strip()
    lock_path = repo / 'proctor-lab.lock'
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_head()
        tree_modes = {}
        for oid in (base, left, right):
            if git('rev-parse', '--verify', oid + '^{commit}').stdout.decode().strip() != oid:
                raise JoinError('object must be an exact commit')
            entries = git('ls-tree', '-r', '-z', '--full-tree', oid).stdout
            seen = {}
            tree_modes[oid] = {}
            for entry in entries.split(b'\0'):
                if not entry:
                    continue
                header, raw_path = entry.split(b'\t', 1)
                path = raw_path.decode('utf-8')
                if (header.split()[0] not in (b'100644', b'100755') or
                    not re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*', path) or
                    any(part in ('.', '..') or part.casefold() == '.git' for part in path.split('/'))):
                    raise JoinError('unsafe tree entry')
                tree_modes[oid][path] = header.split()[0]
                parts = path.split('/')
                for i in range(1, len(parts) + 1):
                    prefix = '/'.join(parts[:i])
                    prior = seen.setdefault(prefix.casefold(), prefix)
                    if prior != prefix:
                        raise JoinError('unsafe tree case alias')
        for ref, oid in ((left_ref, left), (right_ref, right)):
            if git('rev-parse', '--verify', ref).stdout.decode().strip() != oid:
                raise JoinError('source ref does not match pin')
            if git('show', '-s', '--format=%P', oid).stdout.decode().strip() != base:
                raise JoinError('sibling must have exactly the base as parent')
        project = {'roles': {'left': {'paths': left_paths}, 'right': {'paths': right_paths}}, 'roles_common': {'shared_paths': []}}
        prove_literal_scopes(repo, base, project, 'left', 'right')
        changed = {}
        for name, oid, scope in (('left', left, left_paths), ('right', right, right_paths)):
            raw = git('diff-tree', '--no-commit-id', '--name-only', '--no-renames', '-r', '-z', base, oid).stdout
            paths = [p.decode('utf-8') for p in raw.split(b'\0') if p]
            if not paths or not set(paths) <= set(scope):
                raise JoinError('empty or out-of-scope changes')
            for path in scope:
                if path not in tree_modes[oid]:
                    raise JoinError('deletion of granted file forbidden')
                if tree_modes[oid][path] != tree_modes[base][path]:
                    raise JoinError('mode change of granted file forbidden')
            changed[name] = sorted(paths)
        if set(changed['left']) & set(changed['right']):
            raise JoinError('overlapping changes')
        tree = git('merge-tree', '--write-tree', left, right).stdout.decode().strip()
        if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', tree):
            raise JoinError('merge conflict')
        commit = git('commit-tree', tree, '-p', left, '-p', right, data=b'Proctor offline lab join\n').stdout.decode().strip()
        existing = git('rev-parse', '--verify', lab_ref, check=False)
        current = existing.stdout.decode().strip() if existing.returncode == 0 else None
        if current is not None and current != commit:
            raise JoinError('lab ref already records a different join')
        check_head()
        lines = ['start', f'verify {left_ref} {left}', f'verify {right_ref} {right}', (f'verify {lab_ref} {commit}' if current else f'create {lab_ref} {commit}'), 'prepare', 'commit', '']
        git('update-ref', '--stdin', data='\n'.join(lines).encode())
        return {'base': base, 'parents': [left, right], 'tree': tree, 'commit': commit, 'changed_paths': changed, 'checks_not_run': ['sibling checks', 'join checks', 'review', 'landing authorization'], 'landing_allowed': False, 'lab_ref': lab_ref}
    finally:
        os.close(fd)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'base', 'left-ref', 'left', 'right-ref', 'right', 'lab-ref'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--left-path', action='append', required=True)
    p.add_argument('--right-path', action='append', required=True)
    a = p.parse_args()
    try:
        print(json.dumps(join(a.repo, a.base, a.left_ref, a.left, a.left_path, a.right_ref, a.right, a.right_path, a.lab_ref), sort_keys=True))
    except (JoinError, ValueError, OSError, UnicodeError, subprocess.SubprocessError) as exc:
        print('lab join refused: ' + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
