"""Sync-only adapter for an exclusively controlled offline lab, not production.

The trusted caller supplies exactly two job identities and a source identity:
path/dev/ino, common_dir/common_dev/common_ino, and private xfer directory.
The caller must exclude concurrent writers to the ledger, source and xfer.
Failures after claiming leave the request running and the transfer untouched;
recovery requires retiring that request and creating a new one. No CLI integration.
"""
import json
import os
import stat
import subprocess
import sqlite3
import time

from proctor import db, private_git_lab


class SyncError(ValueError):
    pass


def _git(source, *args, stdout=None):
    env = {'PATH':'/usr/bin:/bin', 'HOME':'/nonexistent', 'LANG':'C',
           'GIT_CONFIG_NOSYSTEM':'1', 'GIT_CONFIG_GLOBAL':'/dev/null',
           'GIT_TERMINAL_PROMPT':'0', 'GIT_NO_REPLACE_OBJECTS':'1',
           'GIT_OPTIONAL_LOCKS':'0', 'GIT_ALLOW_PROTOCOL':'file'}
    cmd = ['/usr/bin/git', '-c', 'core.hooksPath=/dev/null', '-C', source, *args]
    if stdout is not None:
        import selectors
        p = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        selector = selectors.DefaultSelector()
        selector.register(p.stdout, selectors.EVENT_READ)
        deadline = time.monotonic() + 120
        total = 0
        try:
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not selector.select(left):
                    raise SyncError('Git operation timed out')
                chunk = os.read(p.stdout.fileno(), 65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > 64 * 1024 * 1024:
                    raise SyncError('bundle too large')
                stdout.write(chunk)
            if p.wait(timeout=max(0.01, deadline - time.monotonic())):
                raise SyncError('local Git operation failed')
        finally:
            selector.close()
            if p.poll() is None:
                p.kill()
            p.wait()
            p.stdout.close()
        return None
    p = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    if p.returncode:
        raise SyncError('local Git operation failed')
    return p.stdout.decode('ascii').strip()


def _validate_source(identity, source):
    if set(source) != {'path','dev','ino','common_dir','common_dev','common_ino','xfer'}:
        raise SyncError('invalid source identity')
    if source['path'] != identity['source']:
        raise SyncError('source path mismatch')
    path = private_git_lab._path(source['path'])
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or (st.st_dev, st.st_ino) != (source['dev'], source['ino']):
        raise SyncError('source directory changed')
    common = _git(str(path), 'rev-parse', '--path-format=absolute', '--git-common-dir')
    if common != source['common_dir']:
        raise SyncError('common directory changed')
    cs = os.lstat(private_git_lab._path(common))
    if not stat.S_ISDIR(cs.st_mode) or (cs.st_dev, cs.st_ino) != (source['common_dev'], source['common_ino']):
        raise SyncError('common directory identity changed')
    branch = 'refs/heads/' + identity['branch']
    _git(str(path), 'check-ref-format', branch)
    if _git(str(path), 'rev-parse', '--verify', branch + '^{commit}') != identity['base']:
        raise SyncError('base moved')


def dispatch_sync(conn, job_id, *, identities, source_identity, project_loader):
    """Fulfil one actual pending sync request; return its broker result dict."""
    try:
        if os.geteuid() == 0 or not isinstance(identities, dict) or len(identities) != 2 or not callable(project_loader):
            raise SyncError('requires non-root trusted two-job lab')
        for key, value in identities.items():
            private_git_lab._identity(value)
            if value['job'] != key:
                raise SyncError('job identity mismatch')
        ident = identities[job_id]
        if any(any(v[k] != ident[k] for k in ('project','source','base','branch')) for v in identities.values()):
            raise SyncError('sibling identities differ')
        def pairs(items):
            result = {}
            for key, value in items:
                if key in result:
                    raise SyncError('duplicate JSON key')
                result[key] = value
            return result
        def check_request(status='pending'):
            job = db.job(conn, job_id)
            if job is None or job['cancel_requested'] or job['state'] != 'preparing' or job['step'] != 'sync' or job['project'] != ident['project'] or job['base_branch'] != ident['branch'] or job['base_commit'] not in (None, ident['base']):
                raise SyncError('job mismatch or cancelled')
            rid = json.loads(job['meta'] or '{}', object_pairs_hook=pairs)['sync_req']
            if type(rid) is not int:
                raise SyncError('invalid request id')
            rows = conn.execute("SELECT * FROM requests WHERE job_id=? AND kind='sync' AND status IN ('pending','running')", (job_id,)).fetchall()
            if len(rows) != 1:
                raise SyncError('ambiguous active sync')
            req = rows[0]
            if req['status'] != status or req['id'] != rid or json.loads(req['payload'], object_pairs_hook=pairs) != {'project':ident['project']}:
                raise SyncError('request mismatch or replay')
            return rid, req['payload'], tuple(job[k] for k in ('id','project','base_branch','base_commit','idem_key','state','step','cancel_requested'))
        if conn.in_transaction:
            raise SyncError('requires autocommit connection')
        rid, payload, job_identity = check_request()
        def check_project():
            p = project_loader(ident['project'])
            if p['id'] != ident['project'] or p['base_branch'] != ident['branch'] or p['source']['path'] != ident['source']:
                raise SyncError('project identity changed')
        check_project()
        _validate_source(ident, source_identity)
        xfer, xs = private_git_lab._root(source_identity['xfer'])
        for forbidden in (source_identity['path'], source_identity['common_dir']):
            if os.path.commonpath((str(xfer), forbidden)) == forbidden:
                raise SyncError('transfer directory inside source')
        out = xfer / (str(rid) + '-' + job_id + '.bundle')
        # Claim before creating anything; a failed attempt stays inert as running.
        conn.execute('BEGIN IMMEDIATE')
        try:
            if check_request() != (rid, payload, job_identity):
                raise SyncError('request changed')
            conn.execute("UPDATE requests SET status='running' WHERE id=? AND status='pending'", (rid,))
            conn.execute('COMMIT')
        except BaseException:
            conn.execute('ROLLBACK')
            raise
        dirfd = os.open(xfer, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            ds = os.fstat(dirfd)
            if (ds.st_dev, ds.st_ino) != (xs.st_dev, xs.st_ino):
                raise SyncError('transfer directory changed')
            fd = os.open(out.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dirfd)
            with os.fdopen(fd, 'wb') as fh:
                initial = os.fstat(fh.fileno())
                _git(ident['source'], 'bundle', 'create', '-', 'refs/heads/' + ident['branch'], stdout=fh)
                fh.flush()
                def check_transfer():
                    current_dir, current_ds = private_git_lab._root(source_identity['xfer'])
                    held_dir = os.fstat(dirfd)
                    if current_dir != xfer or (current_ds.st_dev, current_ds.st_ino) != (xs.st_dev, xs.st_ino) or (held_dir.st_dev, held_dir.st_ino) != (xs.st_dev, xs.st_ino):
                        raise SyncError('transfer directory changed')
                    fs = os.fstat(fh.fileno())
                    named = os.stat(out.name, dir_fd=dirfd, follow_symlinks=False)
                    if (not stat.S_ISREG(fs.st_mode) or not stat.S_ISREG(named.st_mode)
                        or fs.st_nlink != 1 or named.st_nlink != 1 or not 0 < fs.st_size <= 64 * 1024 * 1024
                        or (fs.st_dev, fs.st_ino) != (initial.st_dev, initial.st_ino)
                        or (named.st_dev, named.st_ino, named.st_size) != (fs.st_dev, fs.st_ino, fs.st_size)):
                        raise SyncError('transfer file changed')
                    return fs.st_size
                size = check_transfer()
                check_project()
                _validate_source(ident, source_identity)
                heads = _git(ident['source'], 'bundle', 'list-heads', str(out)).splitlines()
                if heads != [ident['base'] + ' refs/heads/' + ident['branch']]:
                    raise SyncError('bundle head mismatch')
                result = {'bundle':str(out), 'head':ident['base'], 'remote':None}
                conn.execute('BEGIN IMMEDIATE')
                try:
                    if check_request('running') != (rid, payload, job_identity) or check_transfer() != size:
                        raise SyncError('request or transfer changed')
                    cur = conn.execute('UPDATE requests SET status=?, done_at=?, result=? WHERE id=? AND job_id=? AND kind=? AND status=? AND payload=?',
                                       ('done', time.time(), json.dumps(result), rid, job_id, 'sync', 'running', payload))
                    if cur.rowcount != 1:
                        raise SyncError('request changed')
                    conn.execute('COMMIT')
                except BaseException:
                    conn.execute('ROLLBACK')
                    raise
                return result
        finally:
            os.close(dirfd)
    except SyncError:
        raise
    except (KeyError, IndexError, TypeError, ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        raise SyncError('lab sync unavailable') from exc
