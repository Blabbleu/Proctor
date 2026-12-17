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


def stage_runtime(source, workspace, expected):
    """Copy the approved flat release and its runner inputs into a new slot."""
    from proctor.release import release_id
    source = Path(source).resolve()
    if not re.fullmatch(r'[0-9a-f]{64}', expected) or release_id(source / 'proctor') != expected:
        raise ValueError('source release mismatch')
    slot = Path(workspace) / 'runtime'
    slot.mkdir()
    os.chmod(slot, 0o755)  # the disposable service user must traverse the slot
    (slot / 'images').mkdir()
    os.chmod(slot / 'images', 0o755)
    for part in ('proctor', 'runner', 'images/base'):
        shutil.copytree(source / part, slot / part, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    if release_id(source / 'proctor') != expected or release_id(slot / 'proctor') != expected:
        raise ValueError('staged release mismatch')
    return slot


def validate_activation_inputs(prior_package, prior, expected):
    """Check both reviewed flat packages before creating disposable resources."""
    from proctor import project_update
    if (not re.fullmatch(r'[0-9a-f]{64}', prior or '') or
            not re.fullmatch(r'[0-9a-f]{64}', expected or '') or prior == expected):
        raise ValueError('distinct source and target release pins required')
    if not Path(prior_package).is_absolute():
        raise ValueError('prior package path must be absolute')
    if project_update.payload(ROOT / 'proctor') != expected:
        raise ValueError('target release mismatch')
    if project_update.payload(Path(prior_package)) != prior:
        raise ValueError('prior release mismatch')
    if not all(project_update.guarded(p) for p in (Path(prior_package), ROOT / 'proctor')):
        raise ValueError('prior or target CLI guard unavailable')


def activate_staged(current, candidate, etc, state, prior, expected, backups, services):
    """Run the actual planner and activation with explicitly pinned releases."""
    from proctor import project_update
    if (not re.fullmatch(r'[0-9a-f]{64}', prior or '') or
            not re.fullmatch(r'[0-9a-f]{64}', expected or '') or prior == expected):
        raise ValueError('distinct source and target release pins required')
    active = project_update.payload(current)
    if active not in (prior, expected):
        raise ValueError('source release mismatch')
    if project_update.payload(candidate) != expected:
        raise ValueError('target release mismatch')
    plan = project_update.plan(current, candidate, etc, state, expected, backups)
    if plan['status'] not in ('compatible', 'current'):
        raise ValueError('activation plan ' + plan['status'])
    return project_update.activate(current, candidate, etc, state, active, expected, backups, services)


def verify_runtime(slot, expected, env):
    """Verify actual staged imports and stable CLI in fresh interpreters."""
    from proctor.release import release_id
    slot = Path(slot).resolve()
    if release_id(slot / 'proctor') != expected:
        raise ValueError('staged release mismatch')
    code = '''import json, pathlib, sys
sys.path.insert(0, sys.argv[1])
from proctor import broker, cli, commands, release, supervisor
print(json.dumps({"paths": [str(pathlib.Path(m.__file__).resolve()) for m in (broker, cli, commands, release, supervisor)], "release": supervisor.runtime_id()}))
'''
    probe = subprocess.run(['/usr/bin/python3', '-IB', '-c', code, str(slot)], cwd=slot, env=env,
                           check=True, capture_output=True, text=True, timeout=30)
    observed = json.loads(probe.stdout)
    paths = [str(slot / 'proctor' / (name + '.py')) for name in ('broker', 'cli', 'commands', 'release', 'supervisor')]
    if observed != {'paths': paths, 'release': expected}:
        raise ValueError('runtime package paths or release mismatch')
    version = subprocess.run(['/usr/bin/python3', '-IB', str(slot / 'proctor/cli.py'), '--json', 'version'],
                             cwd=slot, env=env, check=True, capture_output=True, text=True, timeout=30)
    if json.loads(version.stdout).get('release_sha256') != expected:
        raise ValueError('CLI release mismatch')


def verify_attempt_releases(conn, jid, expected):
    """Require an unambiguous release event for every actual attempt."""
    attempts = [row['id'] for row in conn.execute('SELECT id FROM attempts WHERE job_id=?', (jid,))]
    rows = conn.execute("SELECT data FROM events WHERE job_id=? AND kind='runtime'", (jid,)).fetchall()
    try:
        events = [json.loads(row['data']) for row in rows]
        identities = [event['attempt'] for event in events]
        if (not attempts or len(events) != len(attempts) or len(set(identities)) != len(identities)
                or set(identities) != set(attempts)
                or any(event['release_sha256'] != expected for event in events)):
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise ValueError('attempt runtime release evidence mismatch') from None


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
infra_retries = 1
[publish]
local_branch = false
remote_push = false
draft_pr = false
[orchestrator]
enabled = false
merge = "none"
push = false
'''


def verified_receipt(conn, jid, mirror, retired_attempt=None, expected_release=None):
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
    attempts = conn.execute('SELECT id,kind,status,exit_code FROM attempts WHERE job_id=? ORDER BY seq', (jid,)).fetchall()
    expected_attempts = [('baseline','ok',0), ('initial','ok',0), ('validate-r0','ok',0)]
    if retired_attempt is not None:
        expected_attempts.insert(0, ('baseline', 'launch_discarded', None))
        if not attempts or attempts[0]['id'] != retired_attempt:
            raise ValueError('retired attempt mismatch')
    if [(r['kind'], r['status'], r['exit_code']) for r in attempts] != expected_attempts:
        raise ValueError('expected successful separate supervisor attempts')
    if expected_release is not None:
        verify_attempt_releases(conn, jid, expected_release)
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


# Activation children run the real supervisor and broker, including Docker
# inventory. This instrumentation verifies their package and open ledger only.
ACTIVATION_CHILD = '''
import hashlib, json, os, pathlib, sys
from proctor import db, supervisor, broker
role = sys.argv[1]
module = supervisor if role == "supervisor" else broker
connect = db.connect
def observed(*args, **kwargs):
    conn = connect(*args, **kwargs)
    ledger = pathlib.Path(os.environ["PROCTOR_STATE"]) / "db/proctor.db"
    st = ledger.stat()
    if not any(os.path.exists(p) and os.stat(p).st_ino == st.st_ino and os.stat(p).st_dev == st.st_dev
               for p in pathlib.Path("/proc/self/fd").iterdir()):
        raise RuntimeError("open ledger descriptor missing")
    print("ACTIVATION_CHILD " + json.dumps({"module": str(pathlib.Path(module.__file__).resolve()),
          "sha256": hashlib.sha256(pathlib.Path(module.__file__).read_bytes()).hexdigest(),
          "ledger": [st.st_dev, st.st_ino]}), flush=True)
    return conn
db.connect = observed
if role == "supervisor": supervisor.main()
else: broker.broker_loop(db.connect)
'''


# Fixed, fixture-local instrumentation: it wraps only supervisor.docker, not
# PATH, the image, or any candidate-controlled code. Both processes otherwise
# run the real supervisor entrypoint and real Docker commands.
CONTROLLER = '''
import os, sys
from proctor import supervisor
original = supervisor.docker
mode, retired, retired_name = sys.argv[1:]
def guarded(*args, **kwargs):
    if args and args[0] == "start":
        if mode == "crash":
            os._exit(86)
        if any(arg.lstrip('/') == retired_name or
               (len(arg) >= 12 and retired.startswith(arg)) for arg in args[1:] if isinstance(arg, str)):
            os._exit(87)
    result = original(*args, **kwargs)
    if mode == "guard" and args == ("rm", retired) and result.returncode == 0:
        print("REHEARSAL_REMOVED " + retired, flush=True)
    return result
supervisor.docker = guarded
supervisor.main()
'''


def verify_created_snapshot(conn, jid, cid, item):
    if not re.fullmatch(r'[0-9a-f]{64}', cid) or item.get('Id') != cid:
        raise ValueError('invalid full Docker ID')
    job = conn.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
    attempts = conn.execute('SELECT * FROM attempts WHERE job_id=? ORDER BY seq', (jid,)).fetchall()
    if not job or len(attempts) != 1 or job['current_attempt'] != attempts[0]['id'] or attempts[0]['kind'] != 'baseline' or attempts[0]['status'] != 'running':
        raise ValueError('invalid pre-crash baseline attempt')
    attempt = attempts[0]
    claim = conn.execute('SELECT * FROM detached_launches WHERE attempt_id=?', (attempt['id'],)).fetchone()
    if not claim or claim['container_id'] != cid or claim['retiring'] != 0 or not claim['daemon_id']:
        raise ValueError('full Docker ID not pinned in ledger')
    if job['phase_container'] != attempt['container'] or job['phase_container'] != f"proctor-{jid}-{attempt['seq']}-baseline":
        raise ValueError('ledger container identity mismatch')
    labels = item.get('Config', {}).get('Labels') or {}
    if (item.get('Name') != f"/proctor-{jid}-{attempt['seq']}-baseline" or
            labels.get('proctor.job') != jid or labels.get('proctor.attempt') != attempt['id'] or labels.get('proctor.phase') != 'baseline'):
        raise ValueError('container identity mismatch')
    state = item.get('State') or {}
    if (state.get('Status') != 'created' or state.get('Running') is not False or
            state.get('Pid') != 0 or state.get('StartedAt') != '0001-01-01T00:00:00Z'):
        raise ValueError('container not created and never started')
    return attempt['id']


def run_host(receipt_path, rehearse_start_crash=False, staged_release=None, prior_package=None, prior_release=None):
    """Run the real supervisor and broker on a disposable registry, with optional fault injection."""
    if (prior_package is None) != (prior_release is None) or (prior_package is not None and staged_release is None):
        raise ValueError('activation requires both prior pins and a staged target')
    if prior_package is not None:
        if rehearse_start_crash:
            raise ValueError('activation cannot be combined with crash rehearsal')
        validate_activation_inputs(prior_package, prior_release, staged_release)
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
    activation_done = False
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
            for name in ('db', 'run', 'repos', 'jobs', 'xfer', 'build', 'orch'):
                p = state / name
                p.mkdir(mode=0o775)
                os.chown(p, uid, gid)
            if prior_package is not None:
                lock = state / 'run' / 'supervisor.lock'
                lock.touch()
                os.chown(lock, uid, gid)
            env.update(PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state), HOME=str(service_home))
            broker_env = dict(env, HOME=str(broker_home))
            runtime = ROOT
            if staged_release is not None:
                runtime = stage_runtime(ROOT, root, staged_release)
                verify_runtime(runtime, staged_release, env)
                if prior_package is None:
                    print(f'Staged startup (not an upgrade switch): release {staged_release}', flush=True)
                else:
                    from proctor import project_update
                    candidate = root / 'candidate'
                    candidate.mkdir(mode=0o755)
                    (runtime / 'proctor').rename(candidate / 'proctor')
                    project_update.stage(Path(prior_package), runtime / 'proctor')
                    if project_update.payload(runtime / 'proctor') != prior_release:
                        raise ValueError('prior package changed during staging')
                    verify_runtime(runtime, prior_release, env)
            os.environ.update(PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state))
            from proctor import db
            conn = db.connect(state / 'db' / 'proctor.db')
            db.init(conn)
            conn.close()
            log = open(root / 'supervisor.log', 'w+', encoding='utf-8', errors='replace')
            broker_log = open(root / 'broker.log', 'w+', encoding='utf-8', errors='replace')
            try:
                if prior_package is None:
                    supervisor_args = ['/usr/bin/python3', '-m', 'proctor.supervisor']
                    if rehearse_start_crash:
                        supervisor_args = ['/usr/bin/python3', '-c', CONTROLLER, 'crash', '', '']
                    first = subprocess.Popen(['runuser', '-u', 'proctor', '--', *supervisor_args], cwd=runtime, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                    processes.append(first)
                    broker_code = 'from proctor import db; from proctor.broker import broker_loop; broker_loop(db.connect)'
                    processes.append(subprocess.Popen(['/usr/bin/python3', '-c', broker_code], cwd=runtime, env=broker_env, stdout=broker_log, stderr=subprocess.STDOUT, start_new_session=True))
                else:
                    import hashlib
                    ledger = state / 'db/proctor.db'
                    st = ledger.stat()
                    identity = [st.st_dev, st.st_ino]
                    offsets = {}
                    class PrivateServices:
                        def start(self):
                            if processes:
                                raise RuntimeError('private processes already running')
                            for role, stream, child_env in (('supervisor', log, env), ('broker', broker_log, broker_env)):
                                stream.flush()
                                offsets[role] = os.fstat(stream.fileno()).st_size
                                argv = ['/usr/bin/python3', '-u', '-c', ACTIVATION_CHILD, role]
                                if role == 'supervisor':
                                    argv = ['runuser', '-u', 'proctor', '--', *argv]
                                processes.append(subprocess.Popen(argv, cwd=runtime, env=child_env, stdout=stream,
                                                                  stderr=subprocess.STDOUT, start_new_session=True))
                            deadline = time.monotonic() + 60
                            while time.monotonic() < deadline:
                                if any(p.poll() is not None for p in processes):
                                    raise RuntimeError('private process exited during startup')
                                texts = {}
                                for role in ('supervisor', 'broker'):
                                    with (root / (role + '.log')).open(encoding='utf-8', errors='replace') as source_log:
                                        source_log.seek(offsets[role])
                                        texts[role] = source_log.read()
                                if 'startup hold:' in texts['supervisor']:
                                    raise RuntimeError('real Docker startup inventory held')
                                if ('startup recovery complete' in texts['supervisor'] and
                                        all('ACTIVATION_CHILD ' in texts[role] for role in texts)):
                                    for role in texts:
                                        lines = [line.split('ACTIVATION_CHILD ', 1)[1] for line in texts[role].splitlines()
                                                 if line.startswith('ACTIVATION_CHILD ')]
                                        observed = json.loads(lines[0])
                                        module = runtime / 'proctor' / (role + '.py')
                                        expected_child = {'module': str(module), 'sha256': hashlib.sha256(module.read_bytes()).hexdigest(),
                                                          'ledger': identity}
                                        if observed != expected_child:
                                            raise RuntimeError('private child identity mismatch')
                                    return
                                time.sleep(.1)
                            raise RuntimeError('private process startup timeout')
                        def idle(self):
                            if not self.healthy():
                                raise RuntimeError('private processes not healthy')
                            check = db.connect_readonly(ledger)
                            try:
                                if any(check.execute('SELECT 1 FROM ' + table + ' LIMIT 1').fetchone()
                                       for table in ('jobs', 'requests', 'outbox')):
                                    raise RuntimeError('private registry is not idle')
                            finally:
                                check.close()
                        def healthy(self):
                            current = ledger.stat()
                            return (len(processes) == 2 and all(p.poll() is None for p in processes)
                                    and identity == [current.st_dev, current.st_ino])
                        def stop(self):
                            for proc in processes:
                                if proc.poll() is None:
                                    os.killpg(proc.pid, signal.SIGTERM)
                            for proc in list(processes):
                                try:
                                    proc.wait(timeout=15)
                                except subprocess.TimeoutExpired:
                                    os.killpg(proc.pid, signal.SIGKILL)
                                    proc.wait(timeout=15)
                                processes.remove(proc)
                    services = PrivateServices()
                    services.start()
                    first = processes[0]
                    result = activate_staged(runtime / 'proctor', candidate / 'proctor', etc, state,
                                             prior_release, staged_release, root / 'backups', services)
                    if result['status'] != 'updated' or not services.healthy():
                        raise RuntimeError('private activation did not complete')
                    children = list(processes)
                    if activate_staged(runtime / 'proctor', candidate / 'proctor', etc, state,
                                       prior_release, staged_release, root / 'backups', services)['status'] != 'current' or processes != children:
                        raise RuntimeError('activation repeat was not a no-op')
                    verify_runtime(runtime, staged_release, env)
                    activation_done = True
                    print(f'Activated private runtime {prior_release} -> {staged_release}', flush=True)
                cli = [str(runtime / 'proctor' / 'cli.py')] if staged_release is not None else ['-m', 'proctor.cli']
                submitted = cmd('runuser', '-u', 'proctor', '--', '/usr/bin/python3', *cli, '--json', 'submit', 'proctor-sample', 'Add a mock regression test', '--accept', 'The sample regression passes', '--harness', 'mock', '--mock', 'good', '--quiet', cwd=runtime, env=env, capture_output=True)
                payload = json.loads(submitted.stdout)
                if payload['state'] != 'queued':
                    raise RuntimeError(f'submit did not queue: {payload}')
                jid = payload['id']
                retired_attempt = retired_id = None
                if rehearse_start_crash:
                    try:
                        exit_code = first.wait(timeout=600)
                    except subprocess.TimeoutExpired:
                        raise RuntimeError('supervisor did not reach detached start') from None
                    if exit_code != 86:
                        raise RuntimeError(f'first supervisor did not crash at start: {exit_code}')
                    processes.remove(first)
                    ids = cmd('docker', 'ps', '-aq', '--no-trunc', '--filter', f'label=proctor.job={jid}', capture_output=True).stdout.split()
                    if len(ids) != 1:
                        raise RuntimeError('expected exactly one created fixture container')
                    retired_id = ids[0]
                    inspected = json.loads(cmd('docker', 'inspect', '--type', 'container', retired_id, capture_output=True).stdout)
                    if len(inspected) != 1:
                        raise RuntimeError('unexpected Docker inspect response')
                    snapshot = db.connect_readonly(state / 'db' / 'proctor.db')
                    try:
                        retired_attempt = verify_created_snapshot(snapshot, jid, retired_id, inspected[0])
                    finally:
                        snapshot.close()
                    print(f'Crash rehearsal: confirmed never-started baseline {retired_id} ({retired_attempt})', flush=True)
                    restarted = subprocess.Popen(['runuser', '-u', 'proctor', '--', '/usr/bin/python3', '-c', CONTROLLER, 'guard', retired_id, inspected[0]['Name'].lstrip('/')], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                    processes.append(restarted)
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
                    receipt = verified_receipt(conn, jid, state / 'repos' / 'proctor-sample.git', retired_attempt=retired_attempt, expected_release=staged_release)
                    if staged_release is not None:
                        verify_runtime(runtime, staged_release, env)
                    if retired_id is not None:
                        remaining = cmd('docker', 'ps', '-aq', '--no-trunc', '--filter', f'id={retired_id}', capture_output=True).stdout.split()
                        missing = subprocess.run(['docker', 'inspect', '--type', 'container', retired_id], capture_output=True, text=True, timeout=20)
                        if remaining or missing.returncode == 0 or not re.search(r'No such (?:object|container)', missing.stderr, re.I):
                            raise RuntimeError('retired full ID still exists or Docker disappearance is unconfirmed')
                        with (root / 'supervisor.log').open(encoding='utf-8', errors='replace') as observed_log:
                            removal_lines = [line for line in observed_log if line == f'REHEARSAL_REMOVED {retired_id}\n']
                        if len(removal_lines) != 1:
                            raise RuntimeError('expected exactly one successful non-forced removal by full ID')
                        if restarted.poll() is not None:
                            raise RuntimeError(f'restarted supervisor exited unexpectedly: {restarted.returncode}')
                        print(f'Crash rehearsal: retired {retired_id}; one recovery and all stages passed', flush=True)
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
            workspace.safe = prior_package is None or activation_done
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
    parser.add_argument('--rehearse-start-crash', action='store_true', help='crash before first detached start and verify recovery')
    parser.add_argument('--staged-release', metavar='SHA256', help='start a private staged runtime pinned to this flat Python release digest')
    parser.add_argument('--activate-from-package', type=Path, help='reviewed prior flat proctor package (absolute path)')
    parser.add_argument('--activate-from-release', metavar='SHA256', help='approved prior package digest')
    args = parser.parse_args()
    if not args.i_understand_this_host_is_disposable:
        parser.error('explicit disposable host acknowledgement required')
    if args.staged_release is not None and (args.rehearse_start_crash or not re.fullmatch(r'[0-9a-f]{64}', args.staged_release)):
        parser.error('staged release requires a lowercase SHA256 and cannot be combined with the crash rehearsal')
    if os.geteuid() != 0:
        parser.error('run with sudo on a fresh disposable Linux host')
    if args.receipt.exists() or args.receipt.is_symlink():
        parser.error('receipt destination already exists')
    if (args.activate_from_package is None) != (args.activate_from_release is None) or (args.activate_from_package is not None and args.staged_release is None):
        parser.error('activation requires prior package, prior release, and staged release')
    if args.activate_from_package is not None:
        try:
            validate_activation_inputs(args.activate_from_package, args.activate_from_release, args.staged_release)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    if args.staged_release is None:
        run_host(args.receipt.absolute(), rehearse_start_crash=args.rehearse_start_crash)
    elif args.activate_from_package is None:
        run_host(args.receipt.absolute(), staged_release=args.staged_release)
    else:
        run_host(args.receipt.absolute(), staged_release=args.staged_release,
                 prior_package=args.activate_from_package, prior_release=args.activate_from_release)


if __name__ == '__main__':
    main()
