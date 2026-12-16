"""Bounded first-check seam for the offline upgrade rehearsal, not a service."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import tomllib
from unittest import mock

# Refuse direct use outside the private, fixed rehearsal before any import.
if len(sys.argv) != 5:
    raise SystemExit('unsafe rehearsal invocation')
root, live, job_id, examples = sys.argv[1:]
root = Path(root)
expected_env = {'PATH': '/usr/bin:/bin', 'HOME': str(root / 'home'),
                'TMPDIR': str(root / 'tmp'), 'PROCTOR_ETC': str(root / 'etc'),
                'PROCTOR_STATE': str(root / 'state'), 'GIT_CONFIG_NOSYSTEM': '1',
                'GIT_TERMINAL_PROMPT': '0', 'LANG': 'C.UTF-8'}
if (os.geteuid() == 0 or not root.is_absolute() or root.resolve() != root
        or not root.name.startswith('proctor-upgrade-rehearsal-')
        or not root.is_dir() or root.stat().st_uid != os.getuid()
        or root.stat().st_mode & 0o077
        or live != str(root / 'live')
        or examples != str(Path(__file__).resolve().parent)
        or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', job_id)
        or dict(os.environ) != expected_env
        or any((root / name).is_symlink() or not (root / name).is_dir()
               for name in ('home', 'tmp', 'etc', 'state', 'live', 'source'))
        or any(p.is_symlink() for name in ('etc', 'state', 'live', 'source')
               for p in (root / name).rglob('*'))):
    raise SystemExit('unsafe rehearsal invocation')
# Import the activated package in this fresh interpreter, not the checkout.
sys.path.insert(0, live)
sys.path.insert(1, examples)
import proctor
if list(proctor.__path__) != [str(root / 'live/proctor')]:
    raise SystemExit('unsafe rehearsal invocation: package mismatch')
from proctor import broker, db, supervisor
if any(Path(module.__file__).resolve() != root / 'live/proctor' / (module.__name__.split('.')[-1] + '.py')
       for module in (broker, db, supervisor)):
    raise SystemExit('unsafe rehearsal invocation: module mismatch')
from jobfill_lab_transport import LocalTransport

transport = root / ('transport-' + job_id)
transport.mkdir(mode=0o700)
adapter = LocalTransport(transport, {job_id: 'title'},
                         {'title': 'def normalize(value):\n    return " ".join(value.split())\n'})
s = supervisor.Supervisor()
def fixture_root_rm(path):
    path = Path(path)
    if path not in (root / 'state/jobs' / job_id / 'work', root / 'state/jobs' / job_id / 'home'):
        raise RuntimeError('unexpected fixture cleanup path')
    if path.is_symlink() or not path.is_dir():
        raise RuntimeError('unsafe fixture cleanup path')
    shutil.rmtree(path)
s.root_rm = fixture_root_rm
settings = s.settings
settings.setdefault('runner', {})['uid'] = os.getuid()
settings['runner']['min_free_disk_gb'] = 0.001
settings['harness'] = {'claude_binary': '/nonexistent/claude'}

(root / 'state/xfer').mkdir(exist_ok=True)
(root / 'state/repos').mkdir(exist_ok=True)

class EndBrokerPass(BaseException):
    pass

def owner_git(owner, cwd, *args, **kwargs):
    if Path(cwd).resolve() != root / 'source':
        raise ValueError('unexpected fixture source')
    kwargs.setdefault('stdout', subprocess.PIPE)
    kwargs.setdefault('stderr', subprocess.PIPE)
    return subprocess.run(['git', '-C', cwd, *args], text=True, timeout=20, **kwargs)

try:
    with mock.patch('proctor.supervisor.load_settings', return_value=settings), \
         mock.patch('grp.getgrnam', side_effect=KeyError('proctor')), \
         mock.patch('proctor.supervisor.proctor_gid', return_value=12345), \
         mock.patch('proctor.supervisor.docker', side_effect=adapter), \
         mock.patch('proctor.supervisor.docker_daemon_id', return_value='offline-daemon'), \
         mock.patch('proctor.broker.owner_git', side_effect=owner_git), \
         mock.patch('proctor.broker.shutil.chown'):
        s.tick()
        # Stop after pending sync dispatch, before notifications/housekeeping.
        # Patching time.sleep affects subprocess waits globally and can abort git.
        with mock.patch('proctor.broker.send_outbox', side_effect=EndBrokerPass):
            try:
                broker.broker_loop(lambda: s.conn)
            except EndBrokerPass:
                pass
        for _ in range(40):
            s.tick()
            for cid in adapter.starts:
                child = adapter.children[cid]
                spec = adapter.created[cid]
                _, _, labels = adapter.options(spec)
                if labels['proctor.phase'] == 'worker-r0' and child.poll() is None:
                    marker = s.jdir(job_id) / 'out/worker-r0/ready'
                    deadline = time.monotonic() + 15
                    while not marker.exists() and child.poll() is None and time.monotonic() < deadline:
                        time.sleep(.02)
                    if not marker.exists():
                        raise RuntimeError('fixture worker did not reach barrier')
                    if not child.stdin.closed:
                        child.stdin.write(b'release\n'); child.stdin.flush(); child.stdin.close()
                if child.poll() is None:
                    child.wait(timeout=30)
                if child.returncode != 0:
                    raise RuntimeError('fixture child failed: ' + str(child.returncode))
            job = db.job(s.conn, job_id)
            if job['state'] == 'ready_for_review':
                break
            if job['state'] in ('failed', 'blocked_environment', 'cancelled', 'interrupted'):
                raise RuntimeError('job stopped: ' + str(dict(job)))
        else:
            raise RuntimeError('bounded ticks exhausted: ' + str(dict(job)))
        registration = tomllib.loads((root / 'etc/projects/example/project.toml').read_text())['checks']
        if len(registration) != 1 or registration[0]['name'] != 'registered' or registration[0].get('required') is not True:
            raise RuntimeError('unexpected check registration')
        rows = s.conn.execute("SELECT stage,name,command,required,status,exit_code,commit_sha FROM checks WHERE job_id=? ORDER BY stage", (job_id,)).fetchall()
        if s.conn.execute("SELECT 1 FROM events WHERE job_id=? AND kind='error' LIMIT 1", (job_id,)).fetchone():
            raise RuntimeError('supervisor reported an internal error')
        checks = {r['stage']: dict(r) for r in rows}
        if (len(rows) != 2 or set(checks) != {'baseline', 'validate-r0'} or not job['candidate_commit']
                or job['candidate_commit'] == job['base_commit']):
            raise RuntimeError('missing distinct candidate checks')
        for stage, sha in (('baseline', job['base_commit']), ('validate-r0', job['candidate_commit'])):
            row = checks[stage]
            if (row['name'], row['command'], row['required'], row['status'], row['exit_code'], row['commit_sha']) != ('registered', registration[0]['command'], 1, 'pass', 0, sha):
                raise RuntimeError('registered check mismatch: ' + str(row))
        print(json.dumps({'baseline': checks['baseline'], 'candidate': checks['validate-r0'],
                          'base_commit': job['base_commit'], 'candidate_commit': job['candidate_commit']}))
finally:
    adapter.close()
    s.conn.close()
