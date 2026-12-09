#!/usr/bin/env python3
"""Disposable-host Docker smoke for the real mock-only supervisor lifecycle."""
import argparse
import grp
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import signal

import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = b'def test_proctor_mock_regression():\n    assert sum(range(5)) == 10\n'
sys.path.insert(0, str(ROOT))


class ProtectedTemporaryDirectory:
    """Keep root cleanup from traversing a workspace with possibly live containers."""
    def __init__(self, **kwargs):
        self.name = tempfile.mkdtemp(**kwargs)
        self.safe = False

    def __enter__(self):
        return self.name

    def __exit__(self, *exc):
        self.cleanup()

    def cleanup(self):
        if self.safe:
            shutil.rmtree(self.name)
        else:
            print(f'cleanup not verified; workspace retained: {self.name}', file=sys.stderr)


def prepare_homes(root, uid, gid):
    service, broker = root / 'service-home', root / 'broker-home'
    service.mkdir(mode=0o700)
    os.chown(service, uid, gid)
    broker.mkdir(mode=0o700)
    return service, broker


def cleanup_containers(jid, run=subprocess.run):
    if jid is not None and not re.fullmatch(r'j[0-9]{4}-[0-9a-f]{6}', jid):
        raise RuntimeError('invalid job identity; retaining workspace')
    selector = f'label=proctor.job={jid}' if jid else 'label=proctor.job'

    def containers():
        return run(['docker', 'ps', '-aq', '--filter', selector], check=True,
                   capture_output=True, text=True, timeout=20).stdout.split()

    remaining = containers()
    if remaining and not jid:
        raise RuntimeError('unidentified job containers remain; retaining workspace')
    if remaining:
        run(['docker', 'rm', '-f', *remaining], check=True, timeout=60, stdout=subprocess.DEVNULL)
    if containers():
        raise RuntimeError('job containers remain; refusing root workspace cleanup')


def cleanup_accounts(created, cmd):
    for operation in reversed(created):
        if operation[0] == 'groupdel':
            try:
                grp.getgrnam(operation[1])
            except KeyError:
                continue  # userdel can remove its now-empty primary group
        cmd(*operation, stdout=subprocess.DEVNULL)


def project_config(source):
    # The registered check runs in the supervisor's baseline and candidate containers.
    check = "python3 -c \"import pathlib,runpy; p=pathlib.Path('tests/test_proctor_mock.py'); p.exists() and runpy.run_path(str(p))['test_proctor_mock_regression']()\""
    return f'''id = "proctor-sample"
name = "Disposable sample"
enabled = true
base_branch = "main"
[[checks]]
name = "sample"
command = {json.dumps(check)}
required = true
timeout = 60
[source]
path = {json.dumps(str(source))}
owner = "proctor-sample"
[harness]
default = "mock"
allowed = ["mock"]
models = []
[limits]
repair_rounds = 0
[publish]
local_branch = false
remote_push = false
draft_pr = false
[orchestrator]
enabled = false
merge = "none"
push = false
'''


def verified_receipt(conn, jid, mirror):
    job = conn.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
    if not job or job['project'] != 'proctor-sample' or job['harness'] != 'mock' or job['state'] != 'ready_for_review':
        raise ValueError('job did not reach ready_for_review as mock')
    sha, base = job['candidate_commit'], job['base_commit']
    if not re.fullmatch(r'[0-9a-f]{40}', sha or '') or not re.fullmatch(r'[0-9a-f]{40}', base or '') or sha == base:
        raise ValueError('invalid frozen candidate')
    pub = json.loads(job['publication'] or '{}')
    if pub.get('done') is not True or pub.get('branch') is not None:
        raise ValueError('unexpected publication')
    for stage, expected in [('baseline', base), ('validate-r0', sha)]:
        rows = conn.execute('SELECT * FROM checks WHERE job_id=? AND stage=?', (jid, stage)).fetchall()
        if len(rows) != 1 or rows[0]['name'] != 'sample' or rows[0]['required'] != 1 or rows[0]['commit_sha'] != expected or rows[0]['status'] != 'pass' or rows[0]['exit_code'] != 0:
            raise ValueError('baseline check invalid' if stage == 'baseline' else 'candidate check invalid')
    attempts = conn.execute('SELECT kind,status,exit_code FROM attempts WHERE job_id=? ORDER BY seq', (jid,)).fetchall()
    if [(r['kind'], r['status'], r['exit_code']) for r in attempts] != [('baseline','ok',0), ('initial','ok',0), ('validate-r0','ok',0)]:
        raise ValueError('expected successful separate supervisor attempts')
    def git(*args):
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(mirror.parent), 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_TERMINAL_PROMPT': '0'}
        return subprocess.run(['git', '-c', 'safe.directory=*', '-c', 'core.hooksPath=/dev/null', '--git-dir', str(mirror), *args], env=env, check=True, capture_output=True, timeout=30).stdout
    if git('rev-parse', sha + '^').decode().strip() != base:
        raise ValueError('candidate parent mismatch')
    if git('show', sha + ':tests/test_proctor_mock.py') != SAMPLE:
        raise ValueError('candidate lacks expected mock worker output')
    if git('diff-tree', '-r', '--name-only', '--no-commit-id', '--no-renames', base, sha).splitlines() != [b'tests/test_proctor_mock.py']:
        raise ValueError('unexpected candidate changes')
    return {'schema': 1, 'project': 'proctor-sample', 'job_id': jid, 'candidate_sha': sha, 'check': 'sample', 'passed': True}


def run_host(receipt_path):
    """Create a disposable local registry and run the unmodified supervisor and broker loop."""
    def cmd(*args, **kwargs):
        return subprocess.run(args, check=True, text=True, timeout=60, **kwargs)

    for account in ('proctor', 'proctor-sample'):
        try:
            pwd.getpwnam(account)
        except KeyError:
            continue
        raise RuntimeError(f'account {account} already exists; use a fresh disposable host')
    try:
        grp.getgrnam('proctor')
    except KeyError:
        pass
    else:
        raise RuntimeError('group proctor already exists; use a fresh disposable host')
    grp.getgrnam('docker')
    if not shutil.rmtree.avoids_symlink_attacks:
        raise RuntimeError('safe fd-based temporary-directory cleanup is unavailable')
    cmd('docker', 'info', stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    old = cmd('docker', 'ps', '-aq', '--filter', 'label=proctor.job', capture_output=True).stdout.strip()
    images = cmd('docker', 'image', 'ls', '-q', '--filter', 'reference=proctor-*', capture_output=True).stdout.strip()
    if old or images:
        raise RuntimeError('existing Proctor Docker resources found; refusing to interfere')

    created = []
    processes = []
    jid = None
    receipt = None
    workspace = ProtectedTemporaryDirectory(prefix='proctor-host-')
    with workspace as tmp:
        root = Path(tmp)
        os.chmod(root, 0o755)
        try:
            cmd('groupadd', 'proctor')
            created.append(('groupdel', 'proctor'))
            cmd('useradd', '--system', '--no-create-home', '--home-dir', str(root / 'service-home'), '--gid', 'proctor', '--groups', 'docker', 'proctor')
            created.append(('userdel', 'proctor'))
            cmd('useradd', '--system', '--no-create-home', '--home-dir', str(root / 'sample-home'), '--gid', 'nogroup', 'proctor-sample')
            created.append(('userdel', 'proctor-sample'))
            uid = pwd.getpwnam('proctor').pw_uid
            gid = grp.getgrnam('proctor').gr_gid
            sample_uid = pwd.getpwnam('proctor-sample').pw_uid
            sample_gid = pwd.getpwnam('proctor-sample').pw_gid
            service_home, broker_home = prepare_homes(root, uid, gid)
            home = root / 'sample-home'
            home.mkdir()
            os.chown(home, sample_uid, sample_gid)
            source = root / 'source'
            source.mkdir()
            os.chown(source, sample_uid, sample_gid)
            env = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'HOME': str(home), 'LANG': 'C.UTF-8', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_TERMINAL_PROMPT': '0', 'PYTHONDONTWRITEBYTECODE': '1'}
            def owner_git(*args):
                cmd('runuser', '-u', 'proctor-sample', '--', 'git', '-C', str(source), *args, env=env, stdout=subprocess.DEVNULL)
            owner_git('init', '-q', '-b', 'main')
            (source / 'README').write_text('Disposable sample project\n')
            os.chown(source / 'README', sample_uid, sample_gid)
            owner_git('add', 'README')
            owner_git('-c', 'user.name=Sample', '-c', 'user.email=sample@localhost', 'commit', '-qm', 'base')
            etc = root / 'etc'
            project = etc / 'projects' / 'proctor-sample'
            project.mkdir(parents=True)
            (project / 'project.toml').write_text(project_config(source))
            shutil.copyfile(ROOT / 'config/projects/example/Dockerfile', project / 'Dockerfile')
            (etc / 'settings.toml').write_text('''timezone = "UTC"
[budget]
per_task_usd = 0
per_day_usd = 0
per_month_usd = 0
[prices]
[quota]
enabled = false
[review]
enabled = false
[runner]
uid = 10001
min_free_disk_gb = 0
[harness]
claude_binary = "/bin/false"
''')
            state = root / 'state'
            state.mkdir(mode=0o775)
            os.chown(state, uid, gid)
            for name in ('db', 'run', 'repos', 'jobs', 'xfer', 'build'):
                p = state / name
                p.mkdir(mode=0o775)
                os.chown(p, uid, gid)
            env.update(PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state), HOME=str(service_home))
            broker_env = dict(env, HOME=str(broker_home))
            os.environ.update(PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state))
            from proctor import db
            conn = db.connect(state / 'db' / 'proctor.db')
            db.init(conn)
            conn.close()
            log = open(root / 'supervisor.log', 'w+', encoding='utf-8', errors='replace')
            broker_log = open(root / 'broker.log', 'w+', encoding='utf-8', errors='replace')
            try:
                processes.append(subprocess.Popen(['runuser', '-u', 'proctor', '--', '/usr/bin/python3', '-m', 'proctor.supervisor'], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True))
                broker_code = 'from proctor import db; from proctor.broker import broker_loop; broker_loop(db.connect)'
                processes.append(subprocess.Popen(['/usr/bin/python3', '-c', broker_code], cwd=ROOT, env=broker_env, stdout=broker_log, stderr=subprocess.STDOUT, start_new_session=True))
                submitted = cmd('runuser', '-u', 'proctor', '--', '/usr/bin/python3', '-m', 'proctor.cli', '--json', 'submit', 'proctor-sample', 'Add a mock regression test', '--accept', 'The sample regression passes', '--harness', 'mock', '--mock', 'good', '--quiet', cwd=ROOT, env=env, capture_output=True)
                payload = json.loads(submitted.stdout)
                if payload['state'] != 'queued':
                    raise RuntimeError(f'submit did not queue: {payload}')
                jid = payload['id']
                deadline = time.monotonic() + 600
                conn = db.connect(state / 'db' / 'proctor.db')
                try:
                    while time.monotonic() < deadline:
                        job = db.job(conn, jid)
                        if job['state'] in ('ready_for_review', 'failed', 'blocked_environment', 'blocked_budget', 'needs_input', 'cancelled', 'interrupted', 'rejected'):
                            break
                        if any(p.poll() is not None for p in processes):
                            raise RuntimeError('supervisor or broker exited prematurely')
                        time.sleep(1)
                    else:
                        raise RuntimeError('supervisor job timed out')
                    if job['state'] != 'ready_for_review':
                        raise RuntimeError(f"job {jid} ended {job['state']}: {job['reason']}")
                    receipt = verified_receipt(conn, jid, state / 'repos' / 'proctor-sample.git')
                finally:
                    conn.close()
            except BaseException:
                for name, stream in (('supervisor', log), ('broker', broker_log)):
                    stream.flush()
                    stream.seek(0, os.SEEK_END)
                    stream.seek(max(0, stream.tell() - 16000))
                    print(f'--- {name} log (last 16000 bytes) ---\n{stream.read()}', file=sys.stderr)
                raise
            finally:
                for p in reversed(processes):
                    if p.poll() is None:
                        os.killpg(p.pid, signal.SIGTERM)
                    try:
                        p.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        os.killpg(p.pid, signal.SIGKILL)
                        p.wait()
                log.close()
                broker_log.close()
        finally:
            cleanup_containers(jid)
            cleanup_accounts(created, cmd)
            workspace.safe = True
    # Exclusive create occurs only after all evidence gates and cleanup succeed.
    fd = os.open(receipt_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as out:
        if os.environ.get('SUDO_UID') and os.environ.get('SUDO_GID'):
            os.fchown(out.fileno(), int(os.environ['SUDO_UID']), int(os.environ['SUDO_GID']))
        json.dump(receipt, out, sort_keys=True)
        out.write('\n')
    print(json.dumps(receipt, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt', required=True, type=Path)
    parser.add_argument('--i-understand-this-host-is-disposable', action='store_true')
    args = parser.parse_args()
    if not args.i_understand_this_host_is_disposable:
        parser.error('explicit disposable host acknowledgement required')
    if os.geteuid() != 0:
        parser.error('run with sudo on a fresh disposable Linux host')
    if args.receipt.exists() or args.receipt.is_symlink():
        parser.error('receipt destination already exists')
    run_host(args.receipt.absolute())


if __name__ == '__main__':
    main()
