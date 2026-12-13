#!/usr/bin/env python3
"""Disposable GitHub-hosted runner only: actual installed supervisor HTTP smoke."""
from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def create_app():
    root = Path(os.environ['WORKFLOWS_CHECKOUT'])
    spec = importlib.util.spec_from_file_location('office_api',root/'addons/proctor-office/dashboard/plugin_api.py')
    if spec is None or spec.loader is None: raise RuntimeError('cannot load office API')
    api = importlib.util.module_from_spec(spec); spec.loader.exec_module(api)
    from fastapi import FastAPI
    app=FastAPI(); app.include_router(api.router)
    return app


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
                        item=api.workflow_item('example','diamond',definition,(Path('/etc/proctor'),'/usr/local/bin/proctor','proctor'))
                        print('direct item',item,flush=True)
                    except Exception as exc:
                        print('direct item failed',type(exc).__name__,str(exc),flush=True)
                        os.lseek(definition,0,os.SEEK_SET)
                        script="import sys; sys.path.insert(0, '/opt/proctor'); from proctor.cli import main; main()"
                        diag=subprocess.run(['/usr/bin/python3','-I','-c',script,'--json','workflow','status',f'/proc/self/fd/{definition}'],
                            user=uid,group=gid,extra_groups=[],pass_fds=(definition,),capture_output=True,timeout=10,
                            cwd='/',env={'HOME':'/var/lib/proctor','USER':'proctor','PATH':'/usr/bin:/bin','LC_ALL':'C.UTF-8'})
                        print('status rc',diag.returncode,'stderr',diag.stderr.decode(errors='replace'),flush=True)
                        raise
    assert any(os.readlink(p)==str(db) for p in Path(f'/proc/{pid}/fd').iterdir() if p.is_symlink())
    def ledger_users():
        p = subprocess.run(['fuser',str(db)],capture_output=True,text=True)
        if p.returncode not in (0,1): raise RuntimeError('cannot enumerate ledger users: '+p.stderr)
        return {int(n) for n in p.stdout.split()}
    assert ledger_users()=={pid}, ('unexpected ledger process',ledger_users(),pid)
    def ledger_bytes():
        return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (db,Path(str(db)+'-wal')) if p.exists()}
    before=ledger_bytes()
    env=dict(os.environ,WORKFLOWS_CHECKOUT=str(root))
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
        instance=floor['instance']; assert instance['status']=='running', instance
        url='http://127.0.0.1:18764/workflows?'+urllib.parse.urlencode({'instance':instance['key']})
        with urllib.request.urlopen(url,timeout=30) as r: result=json.load(r)
        assert result['supported'], result
        assert not result['can_advance'] and len(result['workflows'])==1, result
        item=result['workflows'][0]; assert (item['project'],item['id'])==('example','diamond')
        assert [(n['id'],n['eligibility']) for n in item['nodes']]==[('foundation','eligible'),('left','blocked'),('right','blocked'),('join','blocked')],item
        try: urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:18764/workflows/advance',data=b'{}',method='POST'),timeout=5)
        except urllib.error.HTTPError as exc: assert exc.code in (403,404,405),exc.code
        else: raise AssertionError('unexpected writable route')
        print(json.dumps({'pid':pid,'service_uid':uid,'instance':instance,'workflows':result},sort_keys=True))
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
    assert ledger_users()=={pid}
    assert ledger_bytes()==before, ('ledger content changed',before,ledger_bytes())
    print('PASS: live unit, canonical ledger, empty queue, read-only diamond HTTP inspection')


if __name__=='__main__': main()
