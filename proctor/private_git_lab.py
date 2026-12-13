"""Offline Git-store experiment. Not connected to runtime or an authority boundary.

Requires an exclusively controlled, private root and ledger. The caller must
independently authenticate job and source identity and prevent concurrent
writers. A failed import is deliberately retained and cannot be retried in place.
"""
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess


class PrivateGitError(ValueError):
    pass


def init_ledger(conn):
    """Initialize the disposable lab ledger, not the production ledger."""
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS private_git_stores (
          job TEXT PRIMARY KEY NOT NULL, identity TEXT NOT NULL,
          root_dev INTEGER NOT NULL, root_ino INTEGER NOT NULL,
          dir_dev INTEGER NOT NULL, dir_ino INTEGER NOT NULL,
          git_dev INTEGER NOT NULL, git_ino INTEGER NOT NULL,
          marker_dev INTEGER NOT NULL, marker_ino INTEGER NOT NULL
        );
        CREATE TRIGGER IF NOT EXISTS private_git_no_update BEFORE UPDATE ON private_git_stores
          BEGIN SELECT RAISE(ABORT, 'immutable lab store'); END;
        CREATE TRIGGER IF NOT EXISTS private_git_no_delete BEFORE DELETE ON private_git_stores
          BEGIN SELECT RAISE(ABORT, 'immutable lab store'); END;
    ''')


def _identity(identity):
    if not isinstance(identity, dict) or set(identity) != {'job', 'project', 'source', 'base', 'branch'}:
        raise PrivateGitError('exact identity required')
    job, project, source, base, branch = (identity[x] for x in ('job', 'project', 'source', 'base', 'branch'))
    if (not isinstance(job, str) or not re.fullmatch(r'j[a-z0-9-]{1,100}', job)
            or not isinstance(project, str) or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', project)
            or not isinstance(source, str) or not source.startswith('/') or '\x00' in source
            or not isinstance(base, str) or not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', base)
            or not isinstance(branch, str) or not branch or branch.startswith('-')):
        raise PrivateGitError('invalid identity')
    return json.dumps(identity, sort_keys=True, separators=(',', ':'))


def _path(value):
    s = os.fspath(value)
    if not isinstance(s, str) or not s.startswith('/') or any(x in ('', '.', '..') for x in s.split('/')[1:]):
        raise PrivateGitError('ambiguous path')
    path = Path('/')
    for part in s.split('/')[1:]:
        path /= part
        if stat.S_ISLNK(os.lstat(path).st_mode):
            raise PrivateGitError('symlink in path')
    return path


def _root(root):
    root = _path(root)
    st = os.lstat(root)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
        raise PrivateGitError('root must be private and owned')
    return root, st


def _git(*args):
    env = {'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent', 'LANG': 'C',
           'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
           'GIT_TERMINAL_PROMPT': '0', 'GIT_NO_REPLACE_OBJECTS': '1'}
    p = subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', *map(str, args)],
                       env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    if p.returncode:
        raise PrivateGitError('Git operation failed')
    return p.stdout.decode('ascii').strip()


def _tree(path):
    def onerror(exc):
        raise PrivateGitError('cannot inspect Git storage') from exc
    for current, dirs, files in os.walk(path, followlinks=False, onerror=onerror):
        for name in dirs + files:
            st = os.lstat(Path(current) / name)
            if not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
                raise PrivateGitError('linked or special Git entry')
            if stat.S_ISREG(st.st_mode) and st.st_nlink != 1:
                raise PrivateGitError('hardlinked Git entry')
    for rel in ('commondir', 'objects/info/alternates', 'objects/info/http-alternates'):
        if os.path.lexists(path / rel):
            raise PrivateGitError('shared Git storage')


def import_bundle(conn, root, bundle, identity):
    try:
        encoded = _identity(identity)
        root, rs = _root(root)
        bundle = _path(bundle)
        bs = os.lstat(bundle)
        if not stat.S_ISREG(bs.st_mode) or bs.st_nlink != 1 or bs.st_size > 64 * 1024 * 1024:
            raise PrivateGitError('invalid bundle')
        _git('check-ref-format', 'refs/heads/' + identity['branch'])
        jobdir = root / identity['job']
        jobdir.mkdir(mode=0o700)
        copied = jobdir / 'source.bundle'
        fd = os.open(bundle, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as src, copied.open('xb') as dst:
            current = os.fstat(src.fileno())
            if ((current.st_dev, current.st_ino) != (bs.st_dev, bs.st_ino)
                    or not stat.S_ISREG(current.st_mode) or current.st_nlink != 1):
                raise PrivateGitError('bundle changed')
            data = src.read(64 * 1024 * 1024 + 1)
            if len(data) > 64 * 1024 * 1024:
                raise PrivateGitError('bundle too large')
            dst.write(data)
        mirror = jobdir / 'mirror.git'
        _git('init', '-q', '--bare', mirror)
        _git('--git-dir', mirror, 'bundle', 'verify', copied)
        branch = identity['branch']
        _git('--git-dir', mirror, 'fetch', '-q', '--no-tags', '--no-write-fetch-head', '--no-auto-gc',
             copied, 'refs/heads/' + branch + ':refs/remotes/source/' + branch)
        head = _git('--git-dir', mirror, 'rev-parse', '--verify', 'refs/remotes/source/' + branch + '^{commit}')
        if head != identity['base']:
            raise PrivateGitError('base changed')
        _git('--git-dir', mirror, 'fsck', '--full', '--no-reflogs')
        _tree(mirror)
        marker = jobdir / 'owner.json'
        with marker.open('x') as f:
            os.chmod(marker, 0o600)
            f.write(encoded)
        ds, gs, ms = (os.lstat(p) for p in (jobdir, mirror, marker))
        conn.execute('INSERT INTO private_git_stores VALUES (?,?,?,?,?,?,?,?,?,?)',
                     (identity['job'], encoded, rs.st_dev, rs.st_ino, ds.st_dev, ds.st_ino,
                      gs.st_dev, gs.st_ino, ms.st_dev, ms.st_ino))
        return resolve(conn, root, identity)
    except PrivateGitError:
        raise
    except (OSError, TypeError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        raise PrivateGitError('private import unavailable') from exc


def resolve(conn, root, identity):
    try:
        encoded = _identity(identity)
        root, rs = _root(root)
        row = conn.execute('SELECT identity,root_dev,root_ino,dir_dev,dir_ino,git_dev,git_ino,marker_dev,marker_ino '
                           'FROM private_git_stores WHERE job=?', (identity['job'],)).fetchone()
        if not row or row[0] != encoded or (rs.st_dev, rs.st_ino) != tuple(row[1:3]):
            raise PrivateGitError('ledger identity or root mismatch')
        jobdir = _path(root / identity['job'])
        mirror = _path(jobdir / 'mirror.git')
        marker = _path(jobdir / 'owner.json')
        ds, gs, ms = (os.lstat(p) for p in (jobdir, mirror, marker))
        if (not stat.S_ISDIR(ds.st_mode) or not stat.S_ISDIR(gs.st_mode) or not stat.S_ISREG(ms.st_mode)
                or ms.st_nlink != 1 or ds.st_uid != os.geteuid() or ds.st_mode & 0o077
                or (ds.st_dev, ds.st_ino, gs.st_dev, gs.st_ino, ms.st_dev, ms.st_ino) != tuple(row[3:])
                or marker.read_text() != encoded):
            raise PrivateGitError('store or ownership marker mismatch')
        _tree(mirror)
        branch = identity['branch']
        if _git('--git-dir', mirror, 'rev-parse', '--verify', 'refs/remotes/source/' + branch + '^{commit}') != identity['base']:
            raise PrivateGitError('base drift')
        return mirror
    except PrivateGitError:
        raise
    except (OSError, TypeError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        raise PrivateGitError('private store unavailable') from exc
