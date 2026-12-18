#!/usr/bin/env python3
"""Disposable GitHub-hosted runner only: actual installed supervisor HTTP smoke."""
from contextlib import closing, contextmanager
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import signal
import sqlite3
import subprocess
import sys
import time
import tomllib
from types import SimpleNamespace
import urllib.error
import urllib.parse
import urllib.request


def create_app():
    root = Path(os.environ['WORKFLOWS_CHECKOUT'])
    spec = importlib.util.spec_from_file_location('office_api',root/'addons/proctor-office/dashboard/plugin_api.py')
    if spec is None or spec.loader is None: raise RuntimeError('cannot load office API')
    api = importlib.util.module_from_spec(spec); spec.loader.exec_module(api)
    from fastapi import FastAPI, Request
    app=FastAPI(); app.include_router(api.router)
    app.state.office_api = api
    token = os.environ.get('WORKFLOWS_STORAGE_TEST_TOKEN', '')

    @app.middleware('http')
    async def storage_test_session(request: Request, call_next):
        # Private fixture capability, not Hermes authentication or an action grant.
        # No user-supplied identity headers are interpreted as a session.
        supplied = request.headers.get('X-Workflow-Storage-Test-Token', '')
        if request.method == 'GET' and request.url.path == '/storage' and token and hmac.compare_digest(supplied, token):
            request.state.session = SimpleNamespace(user_id='hosted-test-only', provider='fixture')
        return await call_next(request)
    return app


STORAGE_TIMEOUT = 5


@contextmanager
def storage_deadline():
    # This disposable Linux smoke runs on the main thread. A socket timeout
    # alone permits a peer to prolong a read indefinitely by trickling bytes.
    if signal.getitimer(signal.ITIMER_REAL) != (0.0, 0.0):
        raise RuntimeError('storage deadline conflicts with active timer')
    previous = signal.getsignal(signal.SIGALRM)
    def expired(signum, frame):
        raise TimeoutError('storage request deadline exceeded')
    signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, STORAGE_TIMEOUT)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


class NoStorageRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def storage_http_request(origin, key, token=None, extra_headers=None):
    """Send the fixture capability directly to the fixed loopback listener only."""
    if origin != 'http://127.0.0.1:18764':
        raise ValueError('invalid storage origin')
    with storage_deadline():
        return _storage_http_request(key, token, extra_headers)


def _storage_http_request(key, token, extra_headers):
    headers = dict(extra_headers or {})
    if token is not None:
        headers['X-Workflow-Storage-Test-Token'] = token
    url = 'http://127.0.0.1:18764/storage?' + urllib.parse.urlencode({'instance': key})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoStorageRedirect())
    try:
        response = opener.open(urllib.request.Request(url, headers=headers), timeout=STORAGE_TIMEOUT)
    except urllib.error.HTTPError as exc:
        response = exc
    with response:
        payload = response.read(65537)
        if len(payload) > 65536:
            raise ValueError('storage response too large')
        def parse():
            def pairs(items):
                result = {}
                for name, value in items:
                    if name in result:
                        raise ValueError('duplicate storage field')
                    result[name] = value
                return result
            def nonfinite(value):
                raise ValueError('nonfinite storage number')
            return json.loads(payload, object_pairs_hook=pairs, parse_constant=nonfinite)
        return SimpleNamespace(status_code=response.status, headers=response.headers, json=parse)


def probe_storage(request, token, key, state, ledger, settings):
    """Fail closed on the disposable supervisor's actual HTTP storage reading."""
    def check(response, status):
        assert response.status_code == status, ('storage HTTP status', response.status_code, status)
        assert response.headers.get('cache-control', '').lower() == 'no-store', 'storage must be no-store'

    check(request(key, extra_headers={'Authorization':'Bearer spoof', 'X-User-Id':'spoof', 'X-Auth-Provider':'spoof'}), 401)
    check(request(key, token+'-wrong'), 401)
    check(request(key+'-wrong', token), 409)
    settings_before = settings.read_bytes()
    minimum = tomllib.loads(settings_before.decode('utf-8'))['runner']['min_free_disk_gb'] * 2**30
    def measure():
        s, l = state.stat(), ledger.stat()
        assert s.st_dev == l.st_dev, 'ledger and state on different devices'
        fs = os.statvfs(state)
        return (s.st_dev, s.st_ino, l.st_dev, l.st_ino), fs.f_bavail * fs.f_frsize
    devices_before, available_before = measure()
    start = time.time()
    response = request(key, token)
    end = time.time()
    devices_after, available_after = measure()
    check(response, 200)
    body = response.json()
    assert type(body) is dict and set(body) == {
        'instance', 'observed_at', 'status', 'reason', 'available_bytes',
        'threshold_bytes', 'reserved_bytes', 'preview_eligible_bytes', 'last_recovered_bytes',
    }, 'unexpected storage response shape'
    assert devices_before == devices_after, 'state or ledger replaced during storage sample'
    assert settings_before == settings.read_bytes(), 'settings changed during storage sample'
    assert body['instance'] == key, 'storage instance mismatch'
    assert type(body['observed_at']) in (int, float) and start <= body['observed_at'] <= end, 'storage reading is not fresh'
    available = body['available_bytes']
    assert type(available) is int and min(available_before, available_after) <= available <= max(available_before, available_after), 'storage bytes outside same-device bracket'
    assert type(body['threshold_bytes']) is int and body['threshold_bytes'] == minimum, 'storage threshold differs from settings'
    expected_status = 'low' if available < minimum else 'ok'
    assert body['status'] == expected_status, 'storage status mismatch'
    expected_reason = {'low': 'Available capacity is below the supervisor threshold.',
                       'ok': 'Available capacity meets the supervisor threshold.'}[expected_status]
    assert body['reason'] == expected_reason, 'storage reason mismatch'
    for field in ('reserved_bytes', 'preview_eligible_bytes', 'last_recovered_bytes'):
        assert body[field] is None, ('empty ledger does not prove a value', field)
    return body


def set_disposable_storage_minimum(settings):
    # Called only on the freshly copied configuration on the disposable runner.
    # The shipped minimal settings omit runner, so make the measured value explicit.
    original=settings.read_text()
    assert 'runner' not in tomllib.loads(original), 'unexpected existing runner settings'
    settings.write_text(original+'\n[runner]\nmin_free_disk_gb = 10\n')


def cmd(*args, **kw):
    return subprocess.run(args, check=True, text=True, **kw)


def wait_for_supervisor_ready(db, pid, read_journal=None, invocation=None):
    if read_journal is None:
        if not invocation or not re.fullmatch(r'[0-9a-f]{32}', invocation):
            raise RuntimeError('missing supervisor invocation ID')
        def read_journal(pid):
            result = cmd('journalctl', '-q', '-b', '--no-pager', '-o', 'cat',
                         '_SYSTEMD_UNIT=proctor-supervisor.service', f'_PID={pid}',
                         f'_SYSTEMD_INVOCATION_ID={invocation}', capture_output=True)
            return any(line.endswith(' INFO startup recovery complete') for line in result.stdout.splitlines())
    for _ in range(100):
        if read_journal(pid):
            with closing(sqlite3.connect(db.absolute().as_uri()+'?mode=ro',uri=True)) as c:
                assert c.execute('select count(*) from jobs').fetchone()[0] == 0
            return
        time.sleep(.1)
    raise RuntimeError('supervisor did not complete startup recovery')


def main():
    if os.geteuid() != 0 or os.environ.get('GITHUB_ACTIONS') != 'true' or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted':
        raise SystemExit('Requires sudo on a disposable GitHub-hosted runner')
    os.umask(0o022)
    root = Path(sys.argv[1]).resolve()
    for path in ('/opt/proctor', '/etc/proctor', '/var/lib/proctor', '/etc/systemd/system/proctor-supervisor.service'):
        if Path(path).exists(): raise SystemExit('Refusing existing installation: '+path)
    try: pwd.getpwnam('proctor')
    except KeyError: pass
    else: raise SystemExit('Refusing existing proctor account')
    cmd('useradd','--system','--user-group','--home-dir','/var/lib/proctor','--no-create-home','proctor')
    uid, gid = pwd.getpwnam('proctor').pw_uid, pwd.getpwnam('proctor').pw_gid
    # GitHub runner images can make /opt writable to the runner user. The
    # canonical installation and every ancestor must instead be root-trusted.
    os.chown('/opt',0,0); os.chmod('/opt',0o755)
    Path('/opt/proctor').mkdir()
    archive = subprocess.Popen(['git','-c',f'safe.directory={root}','archive','HEAD'],cwd=root,stdout=subprocess.PIPE)
    subprocess.run(['tar','-x','-C','/opt/proctor'],stdin=archive.stdout,check=True)
    archive.stdout.close()
    if archive.wait(): raise RuntimeError('git archive failed')
    cmd('chown','-R','root:root','/opt/proctor')
    cmd('chmod','-R','go-w','/opt/proctor')
    assert not Path('/opt/proctor/proctor/__init__.py').exists()
    cmd('cp','-a','/opt/proctor/config','/etc/proctor')
    set_disposable_storage_minimum(Path('/etc/proctor/settings.toml'))
    cfg=Path('/etc/proctor/projects/example/project.toml')
    cfg.write_text(cfg.read_text()+'\n[roles.backend]\nbrief="orchestrator.md"\npaths=["src/*"]\n')
    wf=cfg.parent/'workflows'; wf.mkdir()
    cmd('cp','/opt/proctor/tests/fixtures/workflow-diamond.json',str(wf/'diamond.json'))
    os.chown(wf,0,0); os.chmod(wf,0o755)
    os.chown(wf/'diamond.json',0,0); os.chmod(wf/'diamond.json',0o644)
    for p in (cfg.parent,wf,wf/'diamond.json'):
        st=p.stat(); print('registration',p,'uid',st.st_uid,'mode',oct(st.st_mode & 0o7777),flush=True)
    for part in ('','db','run','repos','jobs','xfer','build'):
        p=Path('/var/lib/proctor')/part; p.mkdir(exist_ok=True); os.chown(p,uid,gid)
    # Use the actual checked-in unit, without its ancillary broker/docker dependencies.
    # Only User/Group/ExecStart establish supervisor identity; no jobs are submitted.
    unit=Path('/opt/proctor/systemd/proctor-supervisor.service').read_text()
    unit=unit.replace('After=proctor-broker.service docker.service','').replace('Wants=proctor-broker.service','').replace('SupplementaryGroups=docker','')
    Path('/etc/systemd/system/proctor-supervisor.service').write_text(unit)
    time.sleep(3)  # installed bytes must predate supervisor start
    cmd('systemctl','daemon-reload'); cmd('systemctl','start','proctor-supervisor.service')
    db=Path('/var/lib/proctor/db/proctor.db')
    pid=int(cmd('systemctl','show','-p','MainPID','--value','proctor-supervisor.service',capture_output=True).stdout)
    invocation=cmd('systemctl','show','-p','InvocationID','--value','proctor-supervisor.service',capture_output=True).stdout.strip()
    assert pid > 1
    wait_for_supervisor_ready(db, pid, invocation=invocation)
    assert int(cmd('systemctl','show','-p','MainPID','--value','proctor-supervisor.service',capture_output=True).stdout)==pid
    assert cmd('systemctl','show','-p','InvocationID','--value','proctor-supervisor.service',capture_output=True).stdout.strip()==invocation
    assert Path(f'/proc/{pid}').stat().st_uid == uid
    assert Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')[:2] == [b'/usr/bin/python3',b'/opt/proctor/proctor/supervisor.py']
    # Actual kernel access, no mocked reads or env fallback; do not print environment.
    envdata=Path(f'/proc/{pid}/environ').read_bytes().split(b'\0')
    for key,expected in ((b'PROCTOR_ETC=',b'/etc/proctor'),(b'PROCTOR_STATE=',b'/var/lib/proctor')):
        values=[v[len(key):] for v in envdata if v.startswith(key)]
        print('environment check',key.decode(),len(values),not values or values==[expected],flush=True)
    spec=importlib.util.spec_from_file_location('diagnostic_office_api',root/'addons/proctor-office/dashboard/plugin_api.py')
    api=importlib.util.module_from_spec(spec); spec.loader.exec_module(api)
    ticks=int(Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()[19])
    started=time.time()-float(Path('/proc/uptime').read_text().split()[0])+ticks/os.sysconf('SC_CLK_TCK')
    try:
        with api.closing_fd(api.workflow_root(Path('/opt/proctor/proctor'))) as fd:
            print('package names',api.workflow_entries(fd,512),'age',time.time()-os.fstat(fd).st_ctime,'started',time.time()-started,flush=True)
            api.workflow_package_trusted(fd,started)
        print('package verification passed',flush=True)
    except Exception as exc:
        print('package verification failed',type(exc).__name__,str(exc),flush=True)
        for path in (Path('/'),Path('/opt'),Path('/opt/proctor'),Path('/opt/proctor/proctor')):
            st=path.stat(); print('ancestor',path,'uid',st.st_uid,'mode',oct(st.st_mode & 0o7777),flush=True)
        raise
    with api.closing_fd(api.workflow_root(Path('/etc/proctor/projects'))) as pr:
        with api.closing_fd(api.workflow_open(pr,'example',True)) as project:
            with api.closing_fd(api.workflow_open(project,'workflows',True)) as directory:
                with api.closing_fd(api.workflow_open(directory,'diamond.json')) as definition:
                    try:
                        api.workflow_item('example','diamond',definition,(Path('/etc/proctor'),'/usr/local/bin/proctor','proctor'))
                    except Exception as exc:
                        print('direct item failed',type(exc).__name__,str(exc),flush=True)
                        os.lseek(definition,0,os.SEEK_SET)
                        script="import sys; sys.path.insert(0, '/opt/proctor'); from proctor.cli import main; main()"
                        diag=subprocess.run(['/usr/bin/python3','-I','-c',script,'--json','workflow','status',f'/proc/self/fd/{definition}'],
                            user=uid,group=gid,extra_groups=[],pass_fds=(definition,),capture_output=True,timeout=10,
                            cwd='/',env={'HOME':'/var/lib/proctor','USER':'proctor','PATH':'/usr/bin:/bin','LC_ALL':'C.UTF-8'})
                        print('status rc',diag.returncode,'stderr',diag.stderr.decode(errors='replace'),flush=True)
                        raise
    def ledger_identity():
        st=db.stat()
        identity=(st.st_dev,st.st_ino)
        found=False
        for fd in Path(f'/proc/{pid}/fd').iterdir():
            try:
                opened=fd.stat()
                if (opened.st_dev,opened.st_ino)==identity: found=True
            except FileNotFoundError:
                continue
        assert found, 'supervisor does not hold selected ledger inode'
        return identity
    ledger_pin=ledger_identity()
    def ledger_users():
        p = subprocess.run(['fuser',str(db)],capture_output=True,text=True)
        if p.returncode not in (0,1): raise RuntimeError('cannot enumerate ledger users: '+p.stderr)
        return {int(n) for n in p.stdout.split()}
    assert ledger_users()=={pid}, ('unexpected ledger process',ledger_users(),pid)
    def ledger_bytes():
        return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (db,Path(str(db)+'-wal')) if p.exists()}
    before=ledger_bytes()
    test_token=secrets.token_urlsafe(32)
    env=dict(os.environ,WORKFLOWS_CHECKOUT=str(root),WORKFLOWS_STORAGE_TEST_TOKEN=test_token)
    trace=Path('/run/proctor-workflow-syscalls.log')
    server=subprocess.Popen(['strace','-f','-o',str(trace),'-e','trace=openat,readlink,%creds',
                             sys.executable,'-m','uvicorn','--app-dir',str(root/'addons/proctor-office/tests'),
                             'hosted_workflows:create_app','--factory','--host','127.0.0.1','--port','18764'],env=env,start_new_session=True)
    try:
        for _ in range(100):
            if server.poll() is not None: raise RuntimeError('HTTP server exited')
            try:
                with urllib.request.urlopen('http://127.0.0.1:18764/floor',timeout=2) as r: floor=json.load(r)
                break
            except OSError: time.sleep(.1)
        else: raise RuntimeError('HTTP server not ready')
        instance=floor['instance']; assert instance['status']=='running'
        def storage_request(key, token=None, extra_headers=None):
            return storage_http_request('http://127.0.0.1:18764', key, token, extra_headers)
        probe_storage(storage_request,test_token,instance['key'],Path('/var/lib/proctor'),db,Path('/etc/proctor/settings.toml'))
        url='http://127.0.0.1:18764/workflows?'+urllib.parse.urlencode({'instance':instance['key']})
        with urllib.request.urlopen(url,timeout=30) as r: result=json.load(r)
        assert result['supported']
        assert not result['can_advance'] and len(result['workflows'])==1
        item=result['workflows'][0]; assert (item['project'],item['id'])==('example','diamond')
        assert [(n['id'],n['eligibility']) for n in item['nodes']]==[('foundation','eligible'),('left','blocked'),('right','blocked'),('join','blocked')]
        try: urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:18764/workflows/advance',data=b'{}',method='POST'),timeout=5)
        except urllib.error.HTTPError as exc: assert exc.code in (403,404,405),exc.code
        else: raise AssertionError('unexpected writable route')
    finally:
        os.killpg(server.pid,signal.SIGTERM); server.wait(timeout=10)
        if trace.exists():
            for line in trace.read_text().splitlines():
                if any(key in line for key in (f'/proc/{pid}/', 'setuid(', 'setgid(', 'setreuid(', 'setregid(', 'setresuid(', 'setresgid(', 'setgroups(', 'proctor/cli.py')):
                    print('TRACE',line,flush=True)
    syscalls=trace.read_text()
    for call in (rf'setgroups\(0, .*\)\s+= 0',
                 rf'(?:setgid\({gid}\)|setregid\({gid}, {gid}\)|setresgid\({gid}, {gid}, {gid}\))\s+= 0',
                 rf'(?:setuid\({uid}\)|setreuid\({uid}, {uid}\)|setresuid\({uid}, {uid}, {uid}\))\s+= 0',
                 rf'openat\(.*"/proc/{pid}/environ".*\)\s+= [0-9]+'):
        assert re.search(call,syscalls), 'missing successful syscall '+call
    print('PASS: traced kernel environ access and setgroups/setgid/setuid')
    with closing(sqlite3.connect(db.absolute().as_uri()+'?mode=ro',uri=True)) as c:
        assert c.execute('select count(*) from jobs').fetchone()[0] == 0
    assert int(cmd('systemctl','show','-p','MainPID','--value','proctor-supervisor.service',capture_output=True).stdout)==pid
    assert cmd('systemctl','show','-p','InvocationID','--value','proctor-supervisor.service',capture_output=True).stdout.strip()==invocation
    assert Path(f'/proc/{pid}').stat().st_uid == uid
    assert int(Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()[19]) == ticks
    assert Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')[:2] == [b'/usr/bin/python3',b'/opt/proctor/proctor/supervisor.py']
    assert ledger_identity()==ledger_pin, 'supervisor ledger replaced'
    assert ledger_users()=={pid}
    assert ledger_bytes()==before, ('ledger content changed',before,ledger_bytes())
    print('PASS: private test-session storage HTTP probe')
    print('PASS: live unit, canonical ledger, empty queue, read-only diamond HTTP inspection')


if __name__=='__main__': main()
