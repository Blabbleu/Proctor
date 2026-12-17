"""Real private admission and handoff; no Docker is used in these tests."""
import contextlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@contextlib.contextmanager
def preserved_failure_fixture(parent=None):
    path = tempfile.mkdtemp(prefix='hosted-pair-', dir=parent)
    try:
        yield path
    except BaseException:
        print('preserved failed fixture:', path, flush=True)
        raise
    else:
        shutil.rmtree(path)


def enough_real_disk():
    s = os.statvfs(tempfile.gettempdir())
    return s.f_bavail * s.f_frsize >= 25 * 1024 ** 3


def fast_mount_fixture():
    """A real private bundle import and safe inputs for scripted Docker edges."""
    import sqlite3
    from types import SimpleNamespace
    from proctor import private_git_lab
    import hosted_jobfill_pair as hosted
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    source = root / 'source'
    source.mkdir()
    def git(*args):
        return subprocess.check_output(['/usr/bin/git', '-C', str(source), *args], stderr=subprocess.PIPE, text=True).strip()
    git('init', '-q', '-b', 'main')
    git('config', 'user.name', 'Fixture')
    git('config', 'user.email', 'fixture@example.invalid')
    (source / 'fixture').write_text('fixture\n')
    git('add', 'fixture')
    git('commit', '-qm', 'fixture')
    base = git('rev-parse', 'HEAD')
    bundle = root / 'source.bundle'
    git('bundle', 'create', str(bundle), 'refs/heads/main')
    store = root / 'private'
    store.mkdir(mode=0o700)
    side = sqlite3.connect(':memory:', isolation_level=None)
    private_git_lab.init_ledger(side)
    identity = {'job':'j-one', 'project':'example', 'source':str(source), 'base':base, 'branch':'main'}
    mirror = hosted._hosted_import_bundle(side, store, bundle, identity)
    inp = root / 'in'
    inp.mkdir(mode=0o750)
    inp.chmod(0o750)
    for name in ('checks.json', 'export-exclude.txt'):
        p = inp / name
        p.write_text('{}\n' if name == 'checks.json' else '/.proctor-*\n')
        p.chmod(0o640)
    work = root / 'work'
    work.mkdir()
    return SimpleNamespace(tmp=tmp, root=root, source=source, base=base, store=store, side=side,
                           identity=identity, mirror=mirror, inp=inp, work=work)


class ServiceBoundaryTests(unittest.TestCase):
    def test_fast_hosted_check_prewrite_refuses_existing_stage(self):
        self.invoke('''
import sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor.running_pair import RunningPairSupervisor
from proctor.supervisor import Blocked
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    gate = RunningPairSupervisor.__new__(RunningPairSupervisor)
    gate.jdir = lambda jid: root / jid
    hosted._bind_hosted_storage(gate)
    jd = gate.jdir('j-one')
    stage = jd / 'in-stage' / 'baseline'
    stage.mkdir(parents=True)
    evidence = stage / 'checks.json'
    evidence.write_text('old evidence')
    job = dict(id='j-one', base_commit='a', candidate_commit='b', round=0, attempt_seq=0, meta='{}')
    project = dict(prepare=[], checks=[], roles={})
    try:
        gate.checks_spec(job, project, 'baseline')
    except (Blocked, ValueError):
        pass
    else:
        raise AssertionError('existing stage accepted')
    assert evidence.read_text() == 'old evidence'
    assert not (jd / 'out').exists()
''')

    def test_fast_hosted_check_prewrite_real_launch_paths(self):
        self.invoke('''
import os, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import supervisor
from proctor.lab_supervisor import LabSupervisor
from proctor.running_pair import RunningPairSupervisor
with tempfile.TemporaryDirectory() as tmp:
    supervisor.STATE = Path(tmp)
    project = dict(prepare=[], checks=[dict(name='unit', command='true', timeout=1)], roles={})
    def job(jid):
        return dict(id=jid, base_commit='a', candidate_commit='b', round=0, attempt_seq=0,
                    meta='{}', step='baseline', harness='mock')
    def gate(cls, jid):
        g = cls.__new__(cls)
        g.mock_skill_worker = False
        hosted._bind_hosted_storage(g)
        g.mkdir(g.jdir(jid) / 'in')
        g._identity = lambda *a: None
        g.job_mirror = lambda *a: Path(tmp) / 'mirror'
        g._guard_pinned_check = lambda *a: None
        g.upd = lambda *a, **k: None
        return g
    captured=[]
    def launch(self, job, project, phase, mode, mounts, env, **kw):
        captured.append(mounts)
        return 'launched'
    with mock.patch.object(LabSupervisor, 'launch', launch):
        sibling = gate(RunningPairSupervisor, 'sibling')
        j=job('sibling')
        assert sibling.launch_checks(j, project, 'baseline', 'a') == 'launched'
        sibling.mkdir(sibling.jdir('second') / 'in')
        second = job('second')
        assert sibling.launch_checks(second, project, 'baseline', 'a') == 'launched'
        baseline = sibling.jdir('sibling') / 'in' / 'checks-baseline.json'
        old = baseline.read_bytes()
        assert sibling.launch_checks(j, project, 'validate-r0', 'b') == 'launched'
        assert sibling.launch_checks(second, project, 'validate-r0', 'b') == 'launched'
        assert baseline.read_bytes() == old
        joined = gate(hosted._joined_validator_class(), 'joined')
        assert joined.launch_checks(job('joined'), project, 'validate-r0', 'b') == 'launched'
        joined._hosted_collect = {}
        try: joined.launch_checks(job('joined'), project, 'validate-r1', 'b')
        except RuntimeError as exc: assert 'retry forbidden' in str(exc)
        else: raise AssertionError('joined collection gate bypassed')
    assert len(captured) == 5
    for mounts in captured:
        inp = Path(next(m[0] for m in mounts if m[1] == '/job/in'))
        assert inp.name.endswith('-hosted') and not inp.stat().st_mode & 0o022
        assert (inp / 'checks.json').is_file()
''')

    def test_fast_hosted_check_prewrite_refusals(self):
        self.invoke('''
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import supervisor
from proctor.running_pair import RunningPairSupervisor
from proctor.supervisor import Blocked
project = dict(prepare=[], checks=[], roles={})
job = dict(id='j', base_commit='a', candidate_commit='b', round=0, attempt_seq=0, meta='{}')
cases = ('stage', 'hosted', 'output', 'spec', 'pin', 'alias', 'stage-dangling',
         'parent-link', 'parent-writable', 'alias-hardlink', 'alias-changed', 'alias-replaced',
         'alias-missing', 'alias-writable', 'alias-symlink')
for case in cases:
    with tempfile.TemporaryDirectory() as tmp:
        supervisor.STATE=Path(tmp)
        g=RunningPairSupervisor.__new__(RunningPairSupervisor)
        hosted._bind_hosted_storage(g)
        jd=g.jdir('j'); g.mkdir(jd/'in')
        if case.startswith('alias-'):
            g.checks_spec(job,project,'baseline')
            alias=jd/'in/checks.json'
            if case == 'alias-hardlink': os.link(alias, jd/'linked-evidence')
            elif case == 'alias-changed': alias.write_text('altered')
            elif case == 'alias-replaced':
                data=alias.read_bytes(); alias.rename(jd/'old-alias'); alias.write_bytes(data)
            elif case == 'alias-writable': alias.chmod(0o660)
            elif case == 'alias-symlink':
                alias.rename(jd/'old-alias'); alias.symlink_to(jd/'old-alias')
            else: alias.unlink()
        else:
            paths={'stage':'in-stage/validate-r0', 'hosted':'in-stage/validate-r0-hosted',
                   'output':'out/validate-r0', 'spec':'in/checks-validate-r0.json',
                   'pin':'check-pins/validate-r0.json', 'alias':'in/checks.json',
                   'stage-dangling':'in-stage/validate-r0', 'parent-link':'in-stage',
                   'parent-writable':'in-stage'}
            target=jd/paths[case]; target.parent.mkdir(parents=True,exist_ok=True)
            if case in ('stage-dangling','parent-link'):
                target.symlink_to(jd/'missing')
            elif case == 'parent-writable':
                target.mkdir(); target.chmod(0o777)
            else: target.write_text('evidence')
        before={str(p.relative_to(jd)): (os.readlink(p) if p.is_symlink() else p.read_bytes())
                for p in jd.rglob('*') if p.is_symlink() or p.is_file()}
        try: g.launch_checks(job,project,'validate-r0','b')
        except Blocked: pass
        else: raise AssertionError('accepted '+case)
        after={str(p.relative_to(jd)): (os.readlink(p) if p.is_symlink() else p.read_bytes())
               for p in jd.rglob('*') if p.is_symlink() or p.is_file()}
        assert before == after, case
''')

    def test_fast_hosted_check_mount_refuses_writable_directory(self):
        self.invoke('''
import sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp); f=p/'checks.json'; f.write_text('{}'); f.chmod(0o640)
    for mode in (0o770, 0o752):
        p.chmod(mode)
        try: hosted._hosted_input_preflight(p,'checks.json')
        except ValueError: pass
        else: raise AssertionError('writable check mount accepted')
    p.chmod(0o750); hosted._hosted_input_preflight(p,'checks.json')
''')

    def test_fast_detached_mount_faults_raise_launch_invariant(self):
        self.invoke('''
import sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,sys.argv[1])
sys.path.insert(0,str(Path(sys.argv[1]).parent/'tests'))
import hosted_jobfill_pair as hosted
from test_jobfill_service_boundary import fast_mount_fixture
f=fast_mount_fixture()
image='sha256:'+'a'*64
gate=SimpleNamespace(settings={'runner':{'reviewed_image_id':image}})
hosted._bind_reviewed_detached(gate,image)
job={'image':image}; project={}
def args(): return ['create','-v',str(f.inp)+':/job/in:ro',image,'bash','/opt/proctor/run.sh','worker']
for bad in (['create',image,'bash','/opt/proctor/run.sh','worker'],
            ['create','-v','malformed',image,'bash','/opt/proctor/run.sh','worker']):
    try: gate._lab_detached_prepare(job,project,bad)
    except hosted._HostedLaunchInvariant: pass
    else: raise AssertionError('missing or malformed mount accepted')
a=args(); verify=gate._lab_detached_prepare(job,project,a)
(f.inp/'export-exclude.txt').chmod(0o600)
try: verify(job,a)
except hosted._HostedLaunchInvariant: pass
else: raise AssertionError('unsafe mount accepted at verify')
''')

    def test_fast_driver_guard_logs_unrelated_error_and_holds_uncertain_launch(self):
        self.invoke('''
import sqlite3, subprocess, sys
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import db, supervisor
from proctor.running_pair import RunningPairSupervisor
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).parent/'tests'))
from test_jobfill_service_boundary import fast_mount_fixture
f=fast_mount_fixture()
image='sha256:'+'a'*64
conn=sqlite3.connect(':memory:',isolation_level=None); conn.row_factory=sqlite3.Row; db.init(conn)
conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,notify,step,attempt_seq,deadline,image) VALUES ('j-one','example','t','g','[]','mock','preparing',1,0,'baseline',0,9999999999,?)",(image,))
gate=RunningPairSupervisor.__new__(RunningPairSupervisor); gate.conn=conn; gate.mock_skill_worker=False
gate.settings={'runner':{'uid':12345,'reviewed_image_id':image}}
hosted._retain_hosted_pair(gate,reviewed_image_id=image)
try:
    gate.guard(db.job(conn,'j-one'), lambda current: gate._lab_detached_prepare(
        current, {}, ['create',image,'bash','/opt/proctor/run.sh','worker']))
except hosted._HostedLaunchInvariant:
    pass
else:
    raise AssertionError('guard swallowed a missing mount invariant')
assert conn.execute('SELECT count(*) FROM attempts').fetchone()[0]==0
assert conn.execute("SELECT count(*) FROM events WHERE kind='error'").fetchone()[0]==0
args=['create','-v',str(f.inp)+':/job/in:ro',image,'bash','/opt/proctor/run.sh','worker']
verify=gate._lab_detached_prepare(db.job(conn,'j-one'),{},args)
(f.inp/'export-exclude.txt').chmod(0o600)
try:
    gate.guard(db.job(conn,'j-one'),lambda current: verify(current,args))
except hosted._HostedLaunchInvariant:
    pass
else:
    raise AssertionError('guard swallowed an unsafe mount invariant')
(f.inp/'export-exclude.txt').chmod(0o640)
def unrelated(job): raise ValueError('unrelated evidence')
with mock.patch.object(supervisor.log,'exception') as logged:
    assert gate.guard(db.job(conn,'j-one'),unrelated) is None
    assert logged.call_count==1
assert db.meta(db.job(conn,'j-one'))['last_error']=='unrelated evidence'
assert conn.execute("SELECT count(*) FROM events WHERE kind='error'").fetchone()[0]==1
calls=[]
def docker(*args,**kwargs):
    calls.append(args)
    raise subprocess.TimeoutExpired('docker',120)
project={'runner':{'tmp_size':'1m','memory':'1g','cpus':1,'pids':32}}
with mock.patch.object(supervisor,'docker_daemon_id',return_value='daemon'), \\
     mock.patch.object(supervisor,'docker',side_effect=docker), \\
     mock.patch.object(supervisor,'proctor_gid',return_value=123), \\
     mock.patch.object(supervisor,'record_attempt'), mock.patch.object(supervisor.log,'exception') as logged:
    job=db.job(conn,'j-one')
    gate.guard(job,lambda current: gate.launch(current,project,'baseline','checks',[(str(f.mirror),'/mirror','ro'),(str(f.inp),'/job/in','ro')],{}))
    assert logged.call_count==1
    try: hosted._driver_snapshot(gate,['j-one'],'baseline','daemon')
    except RuntimeError: pass
    else: raise AssertionError('uncertain launch accepted')
assert len(calls)==1 and calls[0][0]=='create'
assert conn.execute('SELECT count(*) FROM attempts').fetchone()[0]==1
assert conn.execute('SELECT container_id FROM detached_launches').fetchone()[0] is None
assert conn.execute("SELECT count(*) FROM events WHERE kind='error'").fetchone()[0]==2
assert db.meta(db.job(conn,'j-one'))['internal_errors']==2
conn.close()
''')

    def test_fast_detached_reviewed_image_claim_after_daemon_read(self):
        self.invoke('''
import sqlite3, subprocess, sys
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import db, supervisor
from proctor.running_pair import RunningPairSupervisor
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).parent/'tests'))
from test_jobfill_service_boundary import fast_mount_fixture
f=fast_mount_fixture()
image='sha256:'+'a'*64; other='sha256:'+'b'*64
for drift in (True, False):
    conn=sqlite3.connect(':memory:',isolation_level=None); conn.row_factory=sqlite3.Row; db.init(conn)
    conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,notify,step,attempt_seq,deadline,image) VALUES ('j-one','example','t','g','[]','mock','preparing',1,0,'sync',0,9999999999,?)",(image,))
    gate=RunningPairSupervisor.__new__(RunningPairSupervisor); gate.conn=conn; gate.mock_skill_worker=False
    gate.settings={'runner':{'uid':12345,'reviewed_image_id':image}}
    hosted._retain_hosted_pair(gate,reviewed_image_id=image)
    calls=[]
    def daemon():
        if drift: conn.execute("UPDATE jobs SET image=? WHERE id='j-one'",(other,))
        return 'daemon'
    def docker(*args, **kw):
        calls.append(args)
        return subprocess.CompletedProcess(args,0,('d'*64+'\\n') if args[0]=='create' else '', '')
    project={'runner':{'tmp_size':'1m','memory':'1g','cpus':1,'pids':32}}
    with mock.patch.object(supervisor,'docker_daemon_id',side_effect=daemon), \
         mock.patch.object(supervisor,'docker',side_effect=docker), \
         mock.patch.object(supervisor,'proctor_gid',return_value=123), \
         mock.patch.object(supervisor,'record_attempt'):
        job=db.job(conn,'j-one')
        try:
            launch=lambda current: gate.launch(current,project,'worker-r0','worker',[(str(f.inp),'/job/in','ro')],{})
            result=gate.guard(job,launch) if drift else launch(job)
        except (ValueError,RuntimeError,supervisor.Blocked) as exc:
            if not drift: raise
            assert isinstance(exc, hosted._HostedLaunchInvariant), repr(exc)
        else:
            if drift: raise AssertionError('image drift accepted')
            assert result=='j-one-a1'
    count=conn.execute('SELECT count(*) FROM attempts').fetchone()[0]
    claims=conn.execute('SELECT count(*) FROM detached_launches').fetchone()[0]
    if drift:
        assert count==claims==0 and not calls, (count,claims,calls)
        assert db.job(conn,'j-one')['phase_container'] is None
    else:
        assert count==claims==1 and [a[0] for a in calls]==['create','start']
        assert '--pull=never' in calls[0] and calls[0][-4:]==(image,'bash','/opt/proctor/run.sh','worker')
    conn.close()
''')

    def test_fast_hosted_blocking_reviewed_image_boundary(self):
        self.invoke('''
import subprocess, sys
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import db, supervisor
from proctor.running_pair import RunningPairSupervisor
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).parent/'tests'))
from test_jobfill_service_boundary import fast_mount_fixture
f=fast_mount_fixture()
mounts=[(str(f.mirror),'/mirror','ro'),(str(f.inp),'/job/in','ro')]
image='sha256:'+'a'*64
other='sha256:'+'b'*64
settings={'runner':{'uid':12345,'reviewed_image_id':image}}
project={'id':'example','runner':{'tmp_size':'1m','memory':'1g','cpus':1,'pids':32}}
job={'id':'j-one','project':'example','image':image}
gate=RunningPairSupervisor.__new__(RunningPairSupervisor)
gate.settings=settings; gate.conn=object()
hosted._retain_hosted_pair(gate, reviewed_image_id=image)
current=dict(job)
calls=[]
def docker(*args, **kwargs):
    calls.append(args)
    if args[:2]==('image','inspect'):
        return subprocess.CompletedProcess(args,0,image+'\\n','')
    return subprocess.CompletedProcess(args,0,'ok','')
with mock.patch.object(supervisor,'proctor_gid',return_value=123), \\
     mock.patch.object(supervisor,'docker',side_effect=docker), \\
     mock.patch.object(db,'job',side_effect=lambda conn,jid: dict(current)), \\
     mock.patch.object(gate,'_identity') as identity, mock.patch.object(gate,'job_mirror') as mirror:
    for mode in ('clone','export'):
        rc,msg=gate.run_blocking(job,project,mode,mode,mounts,{},network='none',tmpfs_work=True)
        assert (rc,msg)==(0,'ok')
        run=calls[-1]
        assert run[0]=='run' and '--pull=never' in run and '--rm' in run
        assert run[-4:]==(image,'bash','/opt/proctor/run.sh',mode), run
        assert run[run.index('--network')+1]=='none'
        assert '--cap-drop' in run and '--read-only' in run and '--tmpfs' in run
    assert identity.call_count >= 2 and mirror.call_count >= 2
    assert not any(a[0]=='rm' for a in calls), calls
    for mode,network in (('worker','none'),('clone','bridge')):
        calls.clear()
        try: gate.run_blocking(job,project,'clone',mode,mounts,{},network=network)
        except (ValueError, RuntimeError, supervisor.Blocked): pass
        else: raise AssertionError('unexpected mode/network accepted')
        assert not calls, calls
    for arg_image,db_image in ((other,image),(image,other),(None,image)):
        calls.clear(); current['image']=db_image
        bad=dict(job,image=arg_image)
        try: gate.run_blocking(bad,project,'clone','clone',mounts,{})
        except (ValueError, RuntimeError, supervisor.Blocked): pass
        else: raise AssertionError('image drift accepted')
        assert not any(a[0]=='run' for a in calls), calls
    current['image']=image
    for drift in ('job','argument','settings','runner','project_policy','project','store'):
        calls.clear()
        identity.reset_mock(); mirror.reset_mock()
        def changing(*args,**kwargs):
            calls.append(args)
            if args[:2]==('image','inspect'):
                if drift=='job': current['image']=other
                if drift=='argument': job['image']=other
                if drift=='settings': settings['runner']['reviewed_image_id']=other
                if drift=='runner': settings['runner']['uid']=54321
                if drift=='project_policy': project['runner']['memory']='8g'
                if drift=='project': identity.side_effect=ValueError('project drift')
                if drift=='store': mirror.side_effect=ValueError('private store drift')
                return subprocess.CompletedProcess(args,0,image+'\\n','')
            raise AssertionError('run after inspection drift')
        with mock.patch.object(supervisor,'docker',side_effect=changing):
            try: gate.run_blocking(job,project,'clone','clone',mounts,{})
            except (ValueError, RuntimeError, supervisor.Blocked): pass
            else: raise AssertionError('late drift accepted')
        assert len(calls)==1 and calls[0][:2]==('image','inspect'), calls
        current['image']=image; job['image']=image; settings['runner']['reviewed_image_id']=image
        settings['runner']['uid']=12345; project['runner']['memory']='1g'
        identity.side_effect=None; mirror.side_effect=None
    for output in (other+'\\n', '', image+'\\nextra'):
        with mock.patch.object(supervisor,'docker',return_value=subprocess.CompletedProcess([],0,output,'')) as daemon:
            try: gate.run_blocking(job,project,'clone','clone',mounts,{})
            except ValueError: pass
            else: raise AssertionError('bad inspect accepted')
            assert daemon.call_count==1
''')

    def test_fast_hosted_blocking_real_lab_identity(self):
        self.invoke('''
import subprocess, sys
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import db, private_git_lab, supervisor
from proctor.running_pair import RunningPairSupervisor
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).parent/'tests'))
from test_jobfill_service_boundary import fast_mount_fixture
f=fast_mount_fixture()
image='sha256:'+'a'*64
base=f.base
identity=f.identity
job={'id':'j-one','project':'example','image':image,'base_branch':'main','base_commit':base,'idem_key':'key','state':'preparing'}
project={'id':'example','base_branch':'main','source':{'path':str(f.source)},
         'runner':{'tmp_size':'1m','memory':'1g','cpus':1,'pids':32}}
gate=RunningPairSupervisor.__new__(RunningPairSupervisor)
gate.settings={'runner':{'uid':12345,'reviewed_image_id':image}}
gate.conn=object(); gate.side_ledger=f.side; gate.root=f.store
gate.identities={'j-one':identity}; gate.project_loader=lambda pid: project
hosted._retain_hosted_pair(gate,reviewed_image_id=image)
calls=[]
def docker(*args,**kwargs):
    calls.append(args)
    if args[:2]==('image','inspect'):
        return subprocess.CompletedProcess(args,0,image+'\\n','')
    return subprocess.CompletedProcess(args,3,'failed',' diagnostic')
with mock.patch.object(supervisor,'proctor_gid',return_value=123), \\
     mock.patch.object(supervisor,'docker',side_effect=docker), \\
     mock.patch.object(db,'job',side_effect=lambda conn,jid: dict(job)), \\
     mock.patch.object(private_git_lab,'resolve',wraps=private_git_lab.resolve) as resolve:
    mounts=[(str(f.work),'/w','ro'),(str(f.mirror),'/mirror','ro'),(str(f.inp),'/job/in','ro')]
    rc,msg=gate.run_blocking(job,project,'export-r0','export',mounts,{'HOME':'/tmp'},timeout=300)
    assert (rc,msg)==(3,'failed diagnostic')
    assert resolve.call_count==2
    assert all(c.args==(gate.side_ledger,gate.root,identity) for c in resolve.call_args_list)
    run=calls[-1]
    assert '-v' in run and str(f.work)+':/w:ro' in run and 'HOME=/tmp' in run
    assert run[-4:]==(image,'bash','/opt/proctor/run.sh','export')
    calls.clear()
    bad=dict(project,source={'path':'/wrong'})
    try: gate.run_blocking(job,bad,'clone','clone',mounts,{})
    except supervisor.Blocked: pass
    else: raise AssertionError('project drift accepted')
    assert not calls
    with mock.patch.object(private_git_lab,'resolve',side_effect=private_git_lab.PrivateGitError('missing')):
        try: gate.run_blocking(job,project,'clone','clone',mounts,{})
        except supervisor.Blocked: pass
        else: raise AssertionError('missing private store accepted')
        assert not calls
''')

    def test_fast_driver_reviewed_pin_before_prepare(self):
        self.invoke('''
import subprocess, sys
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
ack='I own this disposable Docker daemon'
image='sha256:'+'a'*64
assert not any(k == 'proctor' or k.startswith('proctor.') for k in sys.modules)
for value, output in ((None, image), ('runner:latest', image), (image, 'sha256:'+'b'*64)):
    with mock.patch.object(hosted, '_docker_identity_preflight'), \\
         mock.patch.object(hosted.subprocess, 'run', return_value=subprocess.CompletedProcess([],0,output+'\\n','')) as inspect, \\
         mock.patch.object(hosted, 'prepare', side_effect=AssertionError('admitted')) as prepare:
        try: hosted.run_docker_once('/unused', disposable_ack=ack, reviewed_image_id=value)
        except ValueError: pass
        else: raise AssertionError('bad image admitted')
        prepare.assert_not_called()
        if value != image: inspect.assert_not_called()
with mock.patch.object(hosted, '_docker_identity_preflight'), \\
     mock.patch.object(hosted.subprocess, 'run', return_value=subprocess.CompletedProcess([],0,image+'\\n','')) as inspect, \\
     mock.patch.object(hosted, 'prepare', side_effect=RuntimeError('prepared')) as prepare:
    try: hosted.run_docker_once('/unused', disposable_ack=ack, reviewed_image_id=image)
    except RuntimeError as exc: assert str(exc)=='prepared'
    else: raise AssertionError('prepare not reached')
    assert prepare.call_args.kwargs['reviewed_image_id']==image
    assert inspect.call_args.kwargs['timeout']==5
    assert not any(k == 'proctor' or k.startswith('proctor.') for k in sys.modules)
''')

    def test_fast_driver_imported_proctor_holds_before_inspection(self):
        self.invoke('''
import sys
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
import proctor.common
with mock.patch.object(hosted.subprocess,'run',side_effect=AssertionError('daemon reached')), \\
     mock.patch.object(hosted,'prepare',side_effect=AssertionError('admitted')):
    try: hosted.run_docker_once('/unused',disposable_ack='I own this disposable Docker daemon',reviewed_image_id='sha256:'+'a'*64)
    except ValueError as exc: assert 'fresh interpreter' in str(exc)
    else: raise AssertionError('imported interpreter accepted')
''')

    def test_fast_reviewed_pin_drift_refused_on_reopen_paths(self):
        self.invoke('''
import sys
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import common
image='sha256:'+'a'*64
ctx={'root':'/unused','jobs':['one','two'],'base':'base','reviewed_image_id':image}
ack='I own this disposable Docker daemon'
for value in (None, 'runner:latest', 'sha256:'+'b'*64):
    settings={'runner':{'reviewed_image_id':value}}
    with mock.patch.object(common,'load_settings',return_value=settings), \\
         mock.patch.object(hosted,'_connect',side_effect=AssertionError('ledger reached')):
        for call in (lambda: hosted.reopen(ctx),
                     lambda: hosted.baseline_reopen(ctx,disposable_ack=ack).__enter__(),
                     lambda: hosted._verify_joined_reopened(None,ctx,{},{})):
            try: call()
            except ValueError: pass
            else: raise AssertionError('drift admitted')
''')

    def test_fast_hosted_image_selection_uses_only_reviewed_id(self):
        self.invoke('''
import subprocess, sys
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import supervisor
from proctor.running_pair import RunningPairSupervisor
image='sha256:'+'a'*64
other='sha256:'+'b'*64
gate=RunningPairSupervisor.__new__(RunningPairSupervisor)
gate.settings={'runner':{'reviewed_image_id':image}}
hosted._retain_hosted_pair(gate, reviewed_image_id=image)
with mock.patch.object(gate, '_identity') as identity, mock.patch.object(gate, 'job_mirror') as mirror:
    with mock.patch.object(supervisor, 'docker', return_value=subprocess.CompletedProcess([],0,image+'\\n','')) as docker:
        assert gate.ensure_project_image({'id':'one'}, {'id':'example'})==image
        identity.assert_called_once(); mirror.assert_called_once()
        docker.assert_called_once_with('image','inspect','--format','{{.Id}}',image,timeout=5)
    gate.settings['runner']['reviewed_image_id']=other
    with mock.patch.object(supervisor,'docker',side_effect=AssertionError('drift reached daemon')):
        try: gate.ensure_project_image({'id':'one'}, {'id':'example'})
        except ValueError: pass
        else: raise AssertionError('settings drift accepted')
    gate.settings['runner']['reviewed_image_id']=image
    with mock.patch.object(supervisor,'docker',return_value=subprocess.CompletedProcess([],0,other+'\\n','')):
        try: gate.ensure_project_image({'id':'one'}, {'id':'example'})
        except ValueError: pass
        else: raise AssertionError('daemon image drift accepted')
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_reviewed_image_real_admission_and_drift_before_dispatch(self):
        self.invoke('''
import sqlite3, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
image='sha256:'+'a'*64
other='sha256:'+'b'*64
with tempfile.TemporaryDirectory() as d:
    ctx=hosted.prepare(Path(d), reviewed_image_id=image)
    from proctor import common, supervisor
    settings=common.load_settings()
    assert settings['runner']['reviewed_image_id']==image
    assert hosted.reopen(ctx)['jobs']==ctx['jobs']
    original=(Path(d)/'etc/settings.toml').read_text()
    with mock.patch.object(supervisor,'docker',side_effect=AssertionError('daemon reached')):
        for mode in ('missing-context','settings-drift'):
            changed=dict(ctx)
            if mode=='missing-context': changed.pop('reviewed_image_id')
            else: (Path(d)/'etc/settings.toml').write_text(original.replace(image,other))
            try: hosted.first_broker(changed,disposable_ack='I own this disposable Docker daemon')
            except ValueError: pass
            else: raise AssertionError('pin drift dispatched: '+mode)
        (Path(d)/'etc/settings.toml').write_text(original)
    conn=sqlite3.connect(Path(d)/'state/db/proctor.db')
    assert conn.execute('SELECT count(*) FROM mock_pair_consumed').fetchone()[0]==0
    assert conn.execute('SELECT count(*) FROM requests').fetchone()[0]==0
    assert conn.execute('SELECT count(*) FROM attempts').fetchone()[0]==0
    conn.close()
    assert hosted.reopen(ctx)['jobs']==ctx['jobs']
''')

    def test_fast_reviewed_runner_image_preflight(self):
        self.invoke('''
import subprocess, sys
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
image='sha256:'+'a'*64
for invalid in (None, '', 'runner:latest', 'a'*64, 'sha256:'+'a'*63,
                'sha256:'+'A'*64, image+'\\n', True):
    inspect=mock.Mock(side_effect=AssertionError('invalid identity reached daemon'))
    try: hosted._reviewed_image_preflight(invalid, inspect)
    except ValueError: pass
    else: raise AssertionError('invalid image accepted: '+repr(invalid))
    inspect.assert_not_called()
for result in (subprocess.CompletedProcess([],1,'','not found'),
               subprocess.CompletedProcess([],0,'sha256:'+'b'*64+'\\n',''),
               subprocess.CompletedProcess([],0,image+'\\n'+image+'\\n',''),
               subprocess.CompletedProcess([],0,'','')):
    inspect=mock.Mock(return_value=result)
    try: hosted._reviewed_image_preflight(image, inspect)
    except ValueError: pass
    else: raise AssertionError('unverified image accepted: '+repr(result.stdout))
    inspect.assert_called_once_with('image','inspect','--format','{{.Id}}',image,timeout=5)
for error in (OSError('daemon unavailable'), subprocess.TimeoutExpired('inspect', 5)):
    inspect=mock.Mock(side_effect=error)
    try: hosted._reviewed_image_preflight(image, inspect)
    except ValueError: pass
    else: raise AssertionError('inspection error accepted: '+repr(error))
    inspect.assert_called_once_with('image','inspect','--format','{{.Id}}',image,timeout=5)
inspect=mock.Mock(return_value=subprocess.CompletedProcess([],0,image+'\\n',''))
assert hosted._reviewed_image_preflight(image, inspect)==image
inspect.assert_called_once_with('image','inspect','--format','{{.Id}}',image,timeout=5)
''')

    def test_fast_hosted_pair_finish_retains_workspace_without_cleanup(self):
        self.invoke('''
import sqlite3, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import db, supervisor
from proctor.running_pair import RunningPairSupervisor
with tempfile.TemporaryDirectory() as d:
    root=Path(d); state=root/'state'; state.mkdir()
    conn=sqlite3.connect(root/'main.sqlite',isolation_level=None); conn.row_factory=sqlite3.Row; db.init(conn)
    jid='j-test'
    conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,notify) VALUES (?,'p','t','g','[]','mock','publishing',1,0)",(jid,))
    jd=state/'jobs'/jid
    for name in ('work','home'):
        (jd/name).mkdir(parents=True); (jd/name/'evidence').write_text(name)
    gate=hosted._retain_hosted_pair(RunningPairSupervisor.__new__(RunningPairSupervisor))
    gate.conn=conn; gate.pair=(jid,'j-other'); gate.settings={'harness':{'claude_binary':'/bin/false'}}
    calls=[]
    def transport(*args,**kwargs):
        calls.append(args)
        raise RuntimeError('scripted transport forbids cleanup')
    with mock.patch.object(supervisor,'STATE',state), mock.patch.object(supervisor,'docker',side_effect=transport), mock.patch.object(gate,'base_tag',return_value='a'*64):
        gate.guard(db.job(conn,jid),lambda job: gate.finish(job['id'],'ready_for_review','fixture'))
    events=[tuple(r) for r in conn.execute('SELECT kind,msg FROM events WHERE job_id=?',(jid,))]
    assert not [e for e in events if e[0]=='error'], (events,calls)
    assert calls==[], calls
    assert db.job(conn,jid)['state']=='ready_for_review'
    assert all((jd/name/'evidence').read_text()==name for name in ('work','home'))
    conn.close()
''')

    def test_fast_hosted_pair_rejects_unexpected_snapshot_without_removal(self):
        self.invoke('''
import sqlite3, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import supervisor
from proctor.running_pair import RunningPairSupervisor
with tempfile.TemporaryDirectory() as d:
    state=Path(d); snap=state/'jobs/j-test/data-snapshot'; snap.mkdir(parents=True)
    (snap/'evidence').write_text('keep')
    gate=hosted._retain_hosted_pair(RunningPairSupervisor.__new__(RunningPairSupervisor)); gate.pair=('j-test','j-other')
    with mock.patch.object(supervisor,'STATE',state), mock.patch.object(supervisor,'docker',side_effect=AssertionError('cleanup transport')):
        try: gate.drop_snapshot('j-test')
        except supervisor.Blocked: pass
        else: raise AssertionError('unexpected snapshot accepted or removed')
    assert (snap/'evidence').read_text()=='keep'
''')

    def test_fast_hosted_pair_rejects_preexisting_workspace_before_launch(self):
        self.invoke('''
import sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import supervisor
from proctor.running_pair import RunningPairSupervisor
with tempfile.TemporaryDirectory() as d:
    state=Path(d); jd=state/'jobs/j-test'; jd.mkdir(parents=True)
    gate=hosted._retain_hosted_pair(RunningPairSupervisor.__new__(RunningPairSupervisor)); gate.pair=('j-test','j-other')
    job={'id':'j-test'}
    with mock.patch.object(supervisor,'STATE',state), mock.patch.object(RunningPairSupervisor,'step_sync',side_effect=AssertionError('sync entered')), mock.patch.object(RunningPairSupervisor,'launch_worker',side_effect=AssertionError('worker entered')):
        for name in ('work','home'):
            path=jd/name; path.symlink_to('missing')
            try: gate.step_sync(job,{})
            except supervisor.Blocked: pass
            else: raise AssertionError('preexisting '+name+' accepted')
            assert path.is_symlink()
            path.unlink()
        path=jd/'home'; path.mkdir(); (path/'keep').write_text('evidence')
        try: gate.launch_worker(job,{},'prompt',False)
        except supervisor.Blocked: pass
        else: raise AssertionError('preexisting home accepted')
        assert (path/'keep').read_text()=='evidence'
    (path/'keep').unlink(); path.rmdir()
    with mock.patch.object(supervisor,'STATE',state), mock.patch.object(RunningPairSupervisor,'step_sync',return_value='sync') as sync, mock.patch.object(RunningPairSupervisor,'launch_worker',return_value='worker') as worker:
        assert gate.step_sync(job,{})=='sync'
        assert gate.launch_worker(job,{},'prompt',False)=='worker'
        sync.assert_called_once(); worker.assert_called_once()
''')

    def test_fast_hosted_pair_forbids_direct_privileged_removal(self):
        self.invoke('''
import sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import supervisor
from proctor.running_pair import RunningPairSupervisor
with tempfile.TemporaryDirectory() as d:
    path=Path(d)/'work'; path.mkdir(); (path/'keep').write_text('evidence')
    gate=hosted._retain_hosted_pair(RunningPairSupervisor.__new__(RunningPairSupervisor))
    with mock.patch.object(supervisor,'docker',side_effect=AssertionError('transport reached')), mock.patch.object(gate,'ensure_base',side_effect=AssertionError('image reached')):
        try: gate.root_rm(path)
        except supervisor.Blocked: pass
        else: raise AssertionError('direct cleanup accepted')
    assert (path/'keep').read_text()=='evidence'
''')

    def test_fast_hosted_pair_cancel_and_reopen_keep_work_and_home(self):
        self.invoke('''
import sqlite3, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import db, supervisor
from proctor.running_pair import RunningPairSupervisor
with tempfile.TemporaryDirectory() as d:
    root=Path(d); state=root/'state'; jd=state/'jobs/j-test'
    for name in ('work/.git','home'):
        (jd/name).mkdir(parents=True); (jd/name/'keep').write_text('evidence')
    def connect():
        c=sqlite3.connect(root/'main.sqlite',isolation_level=None); c.row_factory=sqlite3.Row; return c
    conn=connect(); db.init(conn)
    conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,notify,cancel_requested) VALUES ('j-test','p','t','g','[]','mock','implementing',1,0,1)")
    def gate_for(c):
        gate=hosted._retain_hosted_pair(RunningPairSupervisor.__new__(RunningPairSupervisor)); gate.conn=c; gate.pair=('j-test','j-other'); return gate
    gate=gate_for(conn)
    with mock.patch.object(supervisor,'STATE',state), mock.patch.object(supervisor,'docker',side_effect=AssertionError('cleanup transport')), mock.patch.object(gate,'export',return_value=None) as export:
        gate.handle_cancel(db.job(conn,'j-test'))
        export.assert_called_once()
        assert db.job(conn,'j-test')['state']=='cancelled'
        conn.close(); conn=connect(); reopened=gate_for(conn)
        reopened.finish('j-test','ready_for_review','must remain cancelled')
        assert db.job(conn,'j-test')['state']=='cancelled'
        assert all((jd/name/'keep').read_text()=='evidence' for name in ('work/.git','home'))
        errors=conn.execute("SELECT kind,msg FROM events WHERE kind IN ('error','cleanup')").fetchall()
        assert not errors, [tuple(r) for r in errors]
    conn.close()
''')

    def test_fast_driver_ack_precedes_prepare(self):
        self.invoke('''
import sys
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
run = getattr(hosted, 'run_docker_once', None)
assert callable(run), 'one-shot driver missing'
with mock.patch.object(hosted.grp, 'getgrnam', side_effect=AssertionError('lookup before ack')), \\
     mock.patch.object(hosted, 'prepare', side_effect=AssertionError('effect before ack')):
    try:
        run('/not-used', disposable_ack='wrong')
    except ValueError:
        pass
    else:
        raise AssertionError('missing acknowledgement accepted')
''')

    def test_fast_driver_identity_preflight_before_admission(self):
        self.invoke('''
import grp, os, pwd, sys
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
ack='I own this disposable Docker daemon'
uid=424241 if os.geteuid()!=424241 else 424242
gid=os.getegid()
for case in ('missing_group','group_error','wrong_name','wrong_gid','invalid_gid','occupied_uid','lookup_error','positive'):
    group=SimpleNamespace(gr_name='proctor', gr_gid=gid)
    if case=='wrong_name': group.gr_name='other'
    if case=='wrong_gid': group.gr_gid=gid+1
    if case=='invalid_gid': group.gr_gid=True
    group_result=KeyError('missing') if case=='missing_group' else OSError('lookup failed') if case=='group_error' else group
    user_result=(SimpleNamespace(pw_uid=uid) if case=='occupied_uid' else
                 OSError('lookup failed') if case=='lookup_error' else KeyError('free'))
    with mock.patch.object(grp,'getgrnam',side_effect=group_result if isinstance(group_result,Exception) else None,
                           return_value=group_result), \\
         mock.patch.object(pwd,'getpwuid',side_effect=user_result if isinstance(user_result,Exception) else None,
                           return_value=user_result), \\
         mock.patch.object(hosted,'_reviewed_image_preflight',return_value='sha256:'+'a'*64), \\
         mock.patch.object(hosted,'prepare',side_effect=RuntimeError('reached prepare')) as prepare, \\
         mock.patch.object(hosted,'first_broker',side_effect=AssertionError('broker called')):
        try:
            hosted.run_docker_once('/not-used',disposable_ack=ack)
        except (ValueError, RuntimeError) as exc:
            if case=='positive': assert str(exc)=='reached prepare', repr(exc)
            else: assert str(exc)!='reached prepare', case
        else: raise AssertionError('no hold: '+case)
        assert prepare.called == (case=='positive'), case
        if case=='positive':
            assert prepare.call_args.kwargs['runner_uid']==uid
''')

    def test_fast_driver_invalid_runner_ids_hold_before_admission(self):
        self.invoke('''
import os, sys
from unittest import mock
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
for uid in (None, True, 0, -1, 2**32-1, '424241', os.geteuid()):
    with mock.patch.object(hosted, '_fixture_runner_uid', return_value=uid) as select, \\
         mock.patch.object(hosted, 'prepare', side_effect=AssertionError('admitted')):
        try: hosted.run_docker_once('/not-used', disposable_ack='I own this disposable Docker daemon')
        except ValueError: pass
        else: raise AssertionError('invalid UID accepted: '+repr(uid))
        select.assert_called_once_with()
''')

    def test_fast_scripted_service_group_in_real_launch_arguments(self):
        self.invoke('''
import grp, os
from types import SimpleNamespace
from unittest import mock
from proctor import supervisor
uid=424241 if os.geteuid()!=424241 else 424242
runner={'tmp_size':'32m','memory':'64m','cpus':1,'pids':16}
with mock.patch.object(grp, 'getgrnam', return_value=SimpleNamespace(gr_name='proctor', gr_gid=os.getegid())) as lookup:
    args=supervisor.run_args({'runner':{'uid':uid}}, {'runner':runner}, 'fixture', {}, [], {}, 'none', 'fixture', tmpfs_work=True)
assert args[args.index('--user')+1]==str(uid)+':'+str(os.getegid())
assert lookup.call_count==2
''')

    def test_fast_driver_rejects_barrier_container_drift(self):
        self.invoke('''
import contextlib, sys
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
import jobfill_pair_lab as lab
from proctor import supervisor
jobs=['one','two']; ctx={'jobs':jobs}; ack='I own this disposable Docker daemon'
class Conn:
    def execute(self,*args): return [('example','k1','n1','one',6),('example','k2','n2','two',6)]
gate=SimpleNamespace(pair=jobs, conn=Conn())
def snapshots(ids, stage):
    return [({'id':j},(j+'-attempt',),((str(i+1) if stage=='baseline' else str(i+3))*64,)) for i,j in enumerate(ids)]
base=snapshots(jobs,'baseline'); workers=snapshots(jobs,'worker')
barrier={'both_alive':True,'no_results_before_release':True,
         'ready':[{'job_id':j,'attempt':j+'-attempt'} for j in jobs],
         'worker_containers':['a'*64,'b'*64]}
with mock.patch.object(hosted,'_require_fresh_interpreter'), \\
     mock.patch.object(hosted,'_reviewed_image_preflight',return_value='sha256:'+'a'*64), \\
     mock.patch.object(hosted,'prepare',return_value=ctx), \\
     mock.patch.object(hosted,'first_broker'), \\
     mock.patch.object(hosted,'baseline_reopen',return_value=contextlib.nullcontext(gate)), \\
     mock.patch.object(supervisor,'docker_daemon_id',return_value='daemon'), \\
     mock.patch.object(hosted,'_driver_wait',side_effect=[base,workers]), \\
     mock.patch.object(lab,'tick_jobfill_pair_docker',return_value=barrier), \\
     mock.patch.object(hosted,'advance_sibling_checks') as advance:
    try:
        hosted.run_docker_once('/ignored',disposable_ack=ack)
    except RuntimeError:
        pass
    else:
        raise AssertionError('changed barrier IDs accepted')
    advance.assert_not_called()
''')

    def test_fast_driver_wait_pins_identity_and_holds_on_faults(self):
        self.invoke('''
import json, sqlite3, subprocess, sys
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import supervisor
conn=sqlite3.connect(':memory:'); conn.row_factory=sqlite3.Row
conn.executescript("""
CREATE TABLE jobs(id TEXT,state TEXT,step TEXT,round INTEGER,cancel_requested INTEGER,harness TEXT,kill_reason TEXT,current_attempt TEXT,phase_container TEXT);
CREATE TABLE attempts(id TEXT,job_id TEXT,status TEXT,container TEXT,kind TEXT);
CREATE TABLE detached_launches(attempt_id TEXT,container_id TEXT,retiring INTEGER,daemon_id TEXT);
CREATE TABLE workflow_disk_claims(project TEXT,key TEXT,nonce TEXT,job TEXT,bytes INTEGER);
""")
ids=('one','two'); claims=[('example','k1','n1','one',6),('example','k2','n2','two',6)]
for i,j in enumerate(ids):
    aid=j+'-a'; name=j+'-baseline'; cid=str(i+1)*64
    conn.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)',(j,'preparing','baseline',0,0,'mock',None,aid,name))
    conn.execute('INSERT INTO attempts VALUES (?,?,?,?,?)',(aid,j,'running',name,'baseline'))
    conn.execute('INSERT INTO detached_launches VALUES (?,?,?,?)',(aid,cid,0,'daemon'))
    conn.execute('INSERT INTO workflow_disk_claims VALUES (?,?,?,?,?)',claims[i])
gate=SimpleNamespace(conn=conn); mode='success'; seen=[]
def docker(*args,**kw):
    assert args[0]=='inspect'; cid=args[-1]; seen.append(cid)
    assert len(cid)==64
    i=int(cid[0])-1; j=ids[i]; aid=j+'-a'
    if mode=='claim': conn.execute("UPDATE detached_launches SET retiring=1 WHERE attempt_id=?",(aid,))
    state={'Status':'exited','Running':False,'Paused':False,'Restarting':False,'Dead':False,'Pid':0,'ExitCode':0}
    if mode=='error': state['ExitCode']=2
    if mode=='running': state.update(Status='running',Running=True,Pid=123)
    labels={'proctor.job':j,'proctor.attempt':aid,'proctor.phase':'baseline'}
    if mode=='labels': labels['proctor.job']='other'
    return subprocess.CompletedProcess(args,0,'\\t'.join((cid,'/'+j+'-baseline',json.dumps(state),json.dumps(labels))),'')
with mock.patch.object(supervisor,'docker_daemon_id',return_value='daemon'), mock.patch.object(supervisor,'docker',side_effect=docker):
    result=hosted._driver_wait(gate,ids,'baseline','daemon',claims,.2)
    assert [x[2][0] for x in result]==['1'*64,'2'*64] and seen==['1'*64,'2'*64]
    for fault in ('error','labels','running','claim'):
        mode=fault; seen.clear()
        try: hosted._driver_wait(gate,ids,'baseline','daemon',claims,.03)
        except RuntimeError: pass
        else: raise AssertionError('fault accepted: '+fault)
        if fault=='claim': conn.execute('UPDATE detached_launches SET retiring=0')
with mock.patch.object(supervisor,'docker_daemon_id',return_value='different'), mock.patch.object(supervisor,'docker',side_effect=AssertionError('inspect after daemon drift')):
    try: hosted._driver_wait(gate,ids,'baseline','daemon',claims,.1)
    except RuntimeError: pass
    else: raise AssertionError('daemon drift accepted')
conn.execute('UPDATE workflow_disk_claims SET bytes=5 WHERE job=?',('one',))
with mock.patch.object(supervisor,'docker_daemon_id',return_value='daemon'), mock.patch.object(supervisor,'docker',side_effect=AssertionError('inspect after disk drift')):
    try: hosted._driver_wait(gate,ids,'baseline','daemon',claims,.1)
    except RuntimeError: pass
    else: raise AssertionError('disk drift accepted')
conn.execute('UPDATE workflow_disk_claims SET bytes=6 WHERE job=?',('one',))
mode='success'; calls=[]
def drift_daemon():
    calls.append(1)
    if len(calls)==3:
        conn.execute('UPDATE workflow_disk_claims SET bytes=5 WHERE job=?',('one',))
    return 'daemon'
with mock.patch.object(supervisor,'docker_daemon_id',side_effect=drift_daemon), mock.patch.object(supervisor,'docker',side_effect=docker):
    try: hosted._driver_wait(gate,ids,'baseline','daemon',claims,.2)
    except RuntimeError: pass
    else: raise AssertionError('daemon-call disk drift accepted in wait')
assert len(calls)==3
''')

    def test_fast_driver_success_sequence_and_verified_summary(self):
        self.invoke('''
import contextlib, sys
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
import jobfill_pair_lab as lab
from proctor import common, db, supervisor
ack='I own this disposable Docker daemon'; jobs=['one','two']; events=[]
image='sha256:'+'a'*64; other='sha256:'+'b'*64
ctx={'jobs':jobs,'reviewed_image_id':image}; joined={'validation_job':'join','commit':'a'*40,'parents':['b'*40,'c'*40], 'landing_allowed':False}
rows={j:{'image':image} for j in (*jobs,'join')}
disk_settings={'runner':{'reviewed_image_id':image}}
settings_patch=mock.patch.object(common,'load_settings',side_effect=lambda: disk_settings); settings_patch.start()
job_patch=mock.patch.object(db,'job',side_effect=lambda conn,jid: rows.get(jid)); job_patch.start()
class Conn:
    def execute(self,*args): return [('example','k1','n1','one',6),('example','k2','n2','two',6)]
gate=SimpleNamespace(pair=jobs,conn=Conn(),settings={'runner':{'reviewed_image_id':image}},_hosted_join_container=('daemon','7'*64))
def pin(jid,cid): return ({'id':jid},(jid+'-a',),(cid*64,))
pairs=[[pin('one','1'),pin('two','2')],[pin('one','3'),pin('two','4')],
       [pin('one','5'),pin('two','6')],[pin('join','7')]]
def wait(g, ids, stage, daemon, claims, seconds):
    events.append('wait-'+stage+'-'+str(len(ids)))
    return pairs.pop(0)
def prepare(root, *, runner_uid, reviewed_image_id): events.append('prepare'); return ctx
def broker(c,**kw): assert c is ctx; events.append('broker')
def reopen(c,**kw): assert c is ctx; events.append('reopen'); return contextlib.nullcontext(gate)
def barrier(g,**kw):
    events.append('barrier')
    return {'both_alive':True,'no_results_before_release':True,'worker_containers':['3'*64,'4'*64],
            'ready':[{'job_id':j,'attempt':j+'-a'} for j in jobs]}
def advance(g,c,*,phase,**kw): events.append(phase); return joined if phase!='launch' else None
# This sequence test preimports Proctor for mocks; admission is tested separately.
with mock.patch.object(hosted,'_require_fresh_interpreter'), mock.patch.object(hosted,'_reviewed_image_preflight',return_value='sha256:'+'a'*64), \\
     mock.patch.object(hosted,'prepare',side_effect=prepare), mock.patch.object(hosted,'first_broker',side_effect=broker), \\
     mock.patch.object(hosted,'baseline_reopen',side_effect=reopen), mock.patch.object(supervisor,'docker_daemon_id',return_value='daemon'), \\
     mock.patch.object(hosted,'_driver_wait',side_effect=wait), mock.patch.object(lab,'tick_jobfill_pair_docker',side_effect=barrier), \\
     mock.patch.object(hosted,'advance_sibling_checks',side_effect=advance):
    result=hosted.run_docker_once('/private',disposable_ack=ack)
assert events==['prepare','broker','reopen','wait-baseline-2','barrier','wait-worker-r0-2','launch',
                'wait-validate-r0-2','collect','wait-validate-r0-1','joined-collect'],events
assert result['verified'] is True and result['jobs']==jobs and result['joined_commit']=='a'*40
assert result['worker_containers']==['3'*64,'4'*64] and result['joined_container']=='7'*64
assert '/private' not in repr(result) and result['landing_allowed'] is False
# A final claim mutation during joined verification must suppress the summary.
pairs[:]=[[pin('one','1'),pin('two','2')],[pin('one','3'),pin('two','4')],
          [pin('one','5'),pin('two','6')],[pin('join','7')]]
class DriftConn:
    drift=False
    def execute(self,*args):
        return [('example','k1','changed' if self.drift else 'n1','one',6),('example','k2','n2','two',6)]
gate.conn=DriftConn()
def drift_advance(g,c,*,phase,**kw):
    if phase=='joined-collect': g.conn.drift=True
    return joined if phase!='launch' else None
# This sequence test preimports Proctor for mocks; admission is tested separately.
with mock.patch.object(hosted,'_require_fresh_interpreter'), mock.patch.object(hosted,'_reviewed_image_preflight',return_value='sha256:'+'a'*64), \\
     mock.patch.object(hosted,'prepare',side_effect=prepare), mock.patch.object(hosted,'first_broker',side_effect=broker), \\
     mock.patch.object(hosted,'baseline_reopen',side_effect=reopen), mock.patch.object(supervisor,'docker_daemon_id',return_value='daemon'), \\
     mock.patch.object(hosted,'_driver_wait',side_effect=wait), mock.patch.object(lab,'tick_jobfill_pair_docker',side_effect=barrier), \\
     mock.patch.object(hosted,'advance_sibling_checks',side_effect=drift_advance):
    try: hosted.run_docker_once('/private',disposable_ack=ack)
    except RuntimeError: pass
    else: raise AssertionError('final claim drift accepted')
pairs[:]=[[pin('one','1'),pin('two','2')],[pin('one','3'),pin('two','4')],
          [pin('one','5'),pin('two','6')],[pin('join','7')]]
gate.conn.drift=False; events.clear()
def final_daemon():
    if events and events[-1]=='joined-collect': gate.conn.drift=True
    return 'daemon'
# This sequence test preimports Proctor for mocks; admission is tested separately.
with mock.patch.object(hosted,'_require_fresh_interpreter'), mock.patch.object(hosted,'_reviewed_image_preflight',return_value='sha256:'+'a'*64), \\
     mock.patch.object(hosted,'prepare',side_effect=prepare), mock.patch.object(hosted,'first_broker',side_effect=broker), \\
     mock.patch.object(hosted,'baseline_reopen',side_effect=reopen), mock.patch.object(supervisor,'docker_daemon_id',side_effect=final_daemon), \\
     mock.patch.object(hosted,'_driver_wait',side_effect=wait), mock.patch.object(lab,'tick_jobfill_pair_docker',side_effect=barrier), \\
     mock.patch.object(hosted,'advance_sibling_checks',side_effect=advance):
    try: hosted.run_docker_once('/private',disposable_ack=ack)
    except RuntimeError: pass
    else: raise AssertionError('daemon-call final claim drift accepted')
assert gate.conn.drift
# Each mutation happens inside the final daemon read, after joined verification.
for mutation in ('one','two','join','missing','settings','disk_settings','disk_delete','delete_pin','context_delete','all_changed'):
    pairs[:]=[[pin('one','1'),pin('two','2')],[pin('one','3'),pin('two','4')],
              [pin('one','5'),pin('two','6')],[pin('join','7')]]
    rows.clear(); rows.update({j:{'image':image} for j in (*jobs,'join')})
    gate.conn=Conn(); gate.settings={'runner':{'reviewed_image_id':image}}
    disk_settings['runner']={'reviewed_image_id':image}
    ctx['reviewed_image_id']=image; events.clear(); mutated=[]
    def mutate_daemon():
        if events and events[-1]=='joined-collect':
            mutated.append(True)
            if mutation in ('one','two','join'): rows[mutation]['image']=other
            elif mutation=='missing': del rows['one']
            elif mutation=='settings': gate.settings['runner']['reviewed_image_id']=other
            elif mutation=='disk_settings': disk_settings['runner']['reviewed_image_id']=other
            elif mutation=='disk_delete': del disk_settings['runner']['reviewed_image_id']
            elif mutation=='delete_pin': del gate.settings['runner']['reviewed_image_id']
            elif mutation=='context_delete': del ctx['reviewed_image_id']
            else:
                ctx['reviewed_image_id']=other; gate.settings['runner']['reviewed_image_id']=other
                for row in rows.values(): row['image']=other
        return 'daemon'
    with mock.patch.object(hosted,'_require_fresh_interpreter'), mock.patch.object(hosted,'_reviewed_image_preflight',return_value=image), \\
         mock.patch.object(hosted,'prepare',side_effect=prepare), mock.patch.object(hosted,'first_broker',side_effect=broker), \\
         mock.patch.object(hosted,'baseline_reopen',side_effect=reopen), mock.patch.object(supervisor,'docker_daemon_id',side_effect=mutate_daemon), \\
         mock.patch.object(hosted,'_driver_wait',side_effect=wait), mock.patch.object(lab,'tick_jobfill_pair_docker',side_effect=barrier), \\
         mock.patch.object(hosted,'advance_sibling_checks',side_effect=advance):
        try: hosted.run_docker_once('/private',disposable_ack=ack)
        except (RuntimeError, ValueError): pass
        else: raise AssertionError('final image drift accepted: '+mutation)
    assert mutated, mutation
job_patch.stop(); settings_patch.stop()
''')

    def invoke(self, script, timeout=90):
        # Only scripted launch scenarios model a service account database.
        # Keep the actual identity checks and supervisor.proctor_gid in the path.
        if self._testMethodName in {
            'test_fast_driver_rejects_barrier_container_drift',
            'test_fast_driver_success_sequence_and_verified_summary',
            'test_reopen_consumes_transfers_and_launches_two_baselines',
            'test_fast_integrated_one_shot_driver_scripted_transport',
            'test_fast_integrated_one_shot_driver_joined_check_failure',
            'test_reopened_pair_reaches_existing_docker_barrier',
            'test_second_transfer_payload_drift_holds_before_either_launch',
            'test_changed_second_bundle_holds_before_either_launch',
        }:
            script = '''
import grp, os, pwd
from types import SimpleNamespace
from unittest import mock
_real_getpwuid = pwd.getpwuid
def _fixture_getpwuid(uid):
    if uid == (424241 if os.geteuid() != 424241 else 424242):
        raise KeyError(uid)
    return _real_getpwuid(uid)
mock.patch.object(grp, 'getgrnam', side_effect=lambda name:
    SimpleNamespace(gr_name='proctor', gr_gid=os.getegid()) if name == 'proctor'
    else (_ for _ in ()).throw(KeyError(name))).start()
mock.patch.object(pwd, 'getpwuid', side_effect=_fixture_getpwuid).start()
''' + script
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples')],
                              text=True, capture_output=True, timeout=timeout, env=os.environ.copy())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_fast_fixture_cleanup_preserves_only_failures(self):
        factory = globals().get('preserved_failure_fixture')
        self.assertTrue(callable(factory), 'failure-preserving fixture manager missing')
        with tempfile.TemporaryDirectory() as parent:
            with factory(parent) as success:
                self.assertTrue(Path(success).is_dir())
            self.assertFalse(Path(success).exists())
            with self.assertRaisesRegex(RuntimeError, 'fixture failure'):
                with factory(parent) as failed:
                    (Path(failed) / 'evidence').write_text('evidence')
                    raise RuntimeError('fixture failure')
            self.assertEqual((Path(failed) / 'evidence').read_text(), 'evidence')

    def test_fast_reopened_verification_rejects_each_image_drift(self):
        self.invoke('''
import sqlite3, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import common, db
image='sha256:'+'a'*64; other='sha256:'+'b'*64
with tempfile.TemporaryDirectory() as d:
    root=Path(d); (root/'state/db').mkdir(parents=True)
    conn=hosted._connect(root); db.init(conn)
    for jid in ('first','second','joined'):
        conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,image) VALUES (?,'example','t','g','[]','mock','validating',1,?)",(jid,image))
    ids=['first','second']; joined={'validation_job':'joined','commit':'a'*40}
    trusted={'job':'joined','candidate':'a'*40}
    context={'root':d,'jobs':ids,'base':'c'*40,'definition':{},'project':{},'handoff':'pin','reviewed_image_id':image}
    gate=SimpleNamespace(conn=conn,side_ledger=sqlite3.connect(':memory:'))
    with mock.patch('proctor.pair_proof.PairProof'), \
         mock.patch('proctor.running_pair.RunningPairSupervisor') as pair, \
         mock.patch('proctor.lab_supervisor.LabSupervisor') as validator, \
         mock.patch.object(common,'load_settings',return_value={'runner':{'reviewed_image_id':image}}):
        validator.return_value.verify_joined_result.return_value=True
        for drift in (None,'first','second','joined'):
            if drift: conn.execute('UPDATE jobs SET image=? WHERE id=?',(other,drift))
            try: result=hosted._verify_joined_reopened(gate,context,joined,trusted)
            except (RuntimeError,ValueError):
                if drift is None: raise
            else:
                if drift: raise AssertionError('reopened image drift accepted: '+drift)
                assert result is True
            if drift: conn.execute('UPDATE jobs SET image=? WHERE id=?',(image,drift))
        assert validator.return_value.verify_joined_result.call_count==1
    gate.side_ledger.close(); conn.close()
''')

    def test_fast_join_verify_reopens_ledgers_and_gate(self):
        self.invoke('''
import sqlite3, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import common, supervisor
from proctor.pair_proof import PairProof
from proctor.running_pair import RunningPairSupervisor
from proctor.lab_supervisor import LabSupervisor
assert callable(getattr(hosted, '_verify_joined_reopened', None)), 'independent verification missing'
with tempfile.TemporaryDirectory() as d:
    root=Path(d); (root/'state/db').mkdir(parents=True)
    old_main=sqlite3.connect(':memory:'); old_side=sqlite3.connect(':memory:')
    ids=['first','second']; joined={'validation_job':'joined','commit':'a'*40}
    trusted={'job':'joined','attempt':'joined-a1','stage':'validate-r0','candidate':'a'*40,'launch_id':'b'*64}
    context={'root':d,'jobs':ids,'base':'c'*40,'definition':{},'project':{},'handoff':'pin'}
    gate=SimpleNamespace(conn=old_main,side_ledger=old_side,identities={
        ids[0]:{'job':ids[0], 'project':'example', 'source':str(root/'source'), 'base':context['base'], 'branch':'main'}})
    with mock.patch('proctor.pair_proof.PairProof') as proof, \\
         mock.patch('proctor.running_pair.RunningPairSupervisor') as pair, \\
         mock.patch('proctor.lab_supervisor.LabSupervisor') as validator, \\
         mock.patch.object(common,'load_settings',return_value={}), \\
         mock.patch.object(supervisor,'docker',side_effect=AssertionError('daemon called')):
        reopened=pair.return_value; checker=validator.return_value
        def verify(actual_gate, actual_trusted):
            assert actual_gate is reopened and actual_trusted is trusted
            main, side = pair.call_args.args[:2]
            assert main is not old_main and side is not old_side and main is not side
            assert validator.call_args.args[:2] == (main, side)
            reopened.enable_sibling_join_evidence.assert_called_once_with(ids)
            return True
        checker.verify_joined_result.side_effect=verify
        assert hosted._verify_joined_reopened(gate, context, joined, trusted) is True
        checker.verify_joined_result.assert_called_once()
        checker.launch_checks.assert_not_called()
        reopened.tick.assert_not_called(); reopened.startup_reconcile.assert_not_called()
    old_main.close(); old_side.close()
''')

    def test_fast_join_source_base_hold(self):
        self.invoke('''
import subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
assert callable(getattr(hosted, '_require_source_base', None)), 'source base gate missing'
with tempfile.TemporaryDirectory() as d:
    source = Path(d)
    def git(*args):
        return subprocess.run(['/usr/bin/git', '-C', str(source), *args], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode().strip()
    git('init', '-q', '-b', 'main')
    git('config', 'user.name', 'Offline Lab')
    git('config', 'user.email', 'lab@localhost')
    (source/'fixture').write_text('base')
    git('add', 'fixture'); git('commit', '-qm', 'base')
    base = git('rev-parse', 'refs/heads/main')
    hosted._require_source_base(source, base)
    (source/'fixture').write_text('moved')
    git('commit', '-qam', 'moved')
    try:
        hosted._require_source_base(source, base)
    except RuntimeError:
        pass
    else:
        raise AssertionError('moved source base accepted')
''')

    def test_fast_join_holds_before_creating_private_repo_on_moved_base(self):
        self.invoke('''
import subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
assert callable(getattr(hosted, '_join_verified_pair', None)), 'checked join entry missing'
with tempfile.TemporaryDirectory() as d:
    root = Path(d); source = root/'source'; source.mkdir()
    def git(*args):
        return subprocess.run(['/usr/bin/git', '-C', str(source), *args], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode().strip()
    git('init', '-q', '-b', 'main'); git('config', 'user.name', 'Offline Lab')
    git('config', 'user.email', 'lab@localhost')
    (source/'fixture').write_text('base'); git('add', 'fixture'); git('commit', '-qm', 'base')
    base = git('rev-parse', 'HEAD')
    (source/'fixture').write_text('moved'); git('commit', '-qam', 'moved')
    try:
        hosted._join_verified_pair(None, {'root': str(root), 'base': base})
    except RuntimeError:
        pass
    else:
        raise AssertionError('moved source accepted')
    assert not (root/'join.git').exists()
''')

    def test_fast_joined_launch_pins_exact_original_claim(self):
        self.invoke('''
import json, sqlite3, sys
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import db, supervisor
trusted = dict(job='joined', attempt='joined-a1', stage='validate-r0', candidate='a'*40, launch_id='b'*64)
for case in ('good', 'wrong_job', 'wrong_sha', 'wrong_attempt', 'lost', 'retiring', 'daemon_swapped'):
    conn=sqlite3.connect(':memory:'); conn.row_factory=sqlite3.Row
    conn.execute('CREATE TABLE attempts (id TEXT, job_id TEXT, status TEXT, container TEXT, kind TEXT)')
    conn.execute('CREATE TABLE detached_launches (attempt_id TEXT, container_id TEXT, retiring INTEGER, daemon_id TEXT)')
    conn.execute('INSERT INTO attempts VALUES (?,?,?,?,?)', ('joined-a1','joined','running','name','validate-r0'))
    if case != 'lost': conn.execute('INSERT INTO detached_launches VALUES (?,?,?,?)', ('joined-a1','d'*64,case=='retiring','daemon'))
    row=dict(id='joined',state='validating',step='validate',round=0,cancel_requested=0,harness='mock',
             current_attempt='joined-a1',phase_container='name',candidate_commit='a'*40)
    pin=dict(trusted)
    if case == 'wrong_job': pin['job']='other'
    if case == 'wrong_sha': pin['candidate']='f'*40
    if case == 'wrong_attempt': row['current_attempt']='joined-a2'
    side=sqlite3.connect(':memory:')
    side.execute('CREATE TABLE lab_joined_launches (job TEXT, binding TEXT)')
    side.execute('INSERT INTO lab_joined_launches VALUES (?,?)', ('joined', json.dumps(pin)))
    gate=SimpleNamespace(conn=conn, side_ledger=side)
    daemons=iter(['daemon', 'different' if case=='daemon_swapped' else 'daemon'])
    with mock.patch.object(db,'job',return_value=row), mock.patch.object(supervisor,'docker_daemon_id',side_effect=lambda: next(daemons)):
        try:
            result=hosted._pin_joined_container(gate, 'joined', 'a'*40, pin)
        except RuntimeError:
            assert case != 'good', case
        else:
            assert case == 'good', case
            assert result == ('daemon', 'd'*64)
    conn.close(); side.close()
''')

    def test_fast_joined_inner_missing_claim_never_inspects_name(self):
        self.invoke('''
import sqlite3, sys
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import supervisor
from proctor.lab_supervisor import LabSupervisor
factory = getattr(hosted, '_joined_validator_class', lambda: LabSupervisor)
validator = factory().__new__(factory())
validator.conn = sqlite3.connect(':memory:'); validator.conn.row_factory = sqlite3.Row
validator.conn.execute('CREATE TABLE detached_launches (attempt_id TEXT, container_id TEXT, retiring INTEGER, daemon_id TEXT)')
validator._guard_pinned_check = lambda *args: None
validator._hosted_collect = {'daemon':'daemon', 'container_id':'d'*64,
                             'trusted':{'job':'joined','attempt':'joined-a1'}}
row = {'id':'joined','step':'validate','round':0,'phase_container':'name','current_attempt':'joined-a1'}
with mock.patch.object(supervisor, 'inspect', side_effect=AssertionError('inspected by name')):
    try:
        validator.step_container(row, {})
    except RuntimeError:
        pass
    else:
        raise AssertionError('missing inner claim accepted')
''')

    def test_fast_joined_inner_observation_requires_fresh_success(self):
        self.invoke('''
import json, sys
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import supervisor
cls=hosted._joined_validator_class()
for case in ('positive','exit_failure','unproven','changed_claim','cancelled'):
    validator=cls.__new__(cls)
    job={'id':'joined','current_attempt':'joined-a1','phase_container':'proctor-joined-1-validate-r0'}
    attempt={'id':'joined-a1','seq':1}
    validator._hosted_collect={'trusted':{'job':'joined','attempt':'joined-a1'}, 'daemon':'daemon',
       'container_id':'d'*64, 'gate':object(), 'context':object(), 'joined':object()}
    state=dict(Status='exited', Running=False, Paused=False, Restarting=False, Dead=False,
               Pid=1 if case=='unproven' else 0, ExitCode=1 if case=='exit_failure' else 0)
    labels={'proctor.job':'joined','proctor.attempt':'joined-a1','proctor.phase':'validate-r0'}
    output='\\t'.join(('d'*64,'/'+job['phase_container'],json.dumps(state),json.dumps(labels)))
    with mock.patch.object(supervisor,'docker',return_value=SimpleNamespace(returncode=0,stdout=output)), \\
         mock.patch.object(hosted,'_joined_collect_preflight',side_effect=RuntimeError('hold') if case in ('changed_claim','cancelled') else None,
                           return_value=job) as recheck:
        try: result=validator.cancel_observation('d'*64,job,attempt)
        except RuntimeError: assert case!='positive', case
        else:
            assert case=='positive' and result[0]=='d'*64, case
            assert recheck.call_count==1
''')

    def test_fast_joined_step_cannot_retry(self):
        self.invoke('''
import sys
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
cls=hosted._joined_validator_class()
validator=cls.__new__(cls)
validator._hosted_collect = {'trusted': {'job':'joined','attempt':'joined-a1'},
                             'daemon':'daemon', 'container_id':'d'*64}
for forbidden in ('retire_unstarted','recover_missing','launch_checks','launch_worker'):
    try:
        getattr(validator, forbidden)({}, {})
    except RuntimeError:
        pass
    else:
        raise AssertionError('retry not blocked: '+forbidden)
''')

    def test_fast_joined_collect_missing_claim_never_steps(self):
        self.invoke('''
import json, sqlite3, sys
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import db, supervisor
from proctor.running_pair import RunningPairSupervisor
conn = sqlite3.connect(':memory:'); conn.row_factory = sqlite3.Row
side = sqlite3.connect(':memory:')
side.execute('CREATE TABLE lab_joined_launches (job TEXT, binding TEXT)')
conn.execute('CREATE TABLE attempts (id TEXT, job_id TEXT, status TEXT, container TEXT, kind TEXT)')
conn.execute('CREATE TABLE detached_launches (attempt_id TEXT, container_id TEXT, retiring INTEGER, daemon_id TEXT)')
conn.execute('INSERT INTO attempts VALUES (?,?,?,?,?)', ('joined-a1','joined','running','name','validate-r0'))
row = dict(id='joined', state='validating', step='validate', round=0, cancel_requested=0,
           harness='mock', current_attempt='joined-a1', phase_container='name', candidate_commit='a'*40)
ctx = {'jobs':['one','two'], 'root':'/unused', 'base':'b'*40, 'project':{}}
gate = RunningPairSupervisor.__new__(RunningPairSupervisor)
gate.conn, gate.side_ledger, gate.pair, gate.startup_ready = conn, side, tuple(ctx['jobs']), True
gate._hosted_context, gate._hosted_transition = ctx, 'joined-collect'
gate.verify_sibling_join_evidence = mock.Mock()
validator = SimpleNamespace(step_container=mock.Mock())
trusted = dict(job='joined', attempt='joined-a1', stage='validate-r0', candidate='a'*40, launch_id='c'*64)
side.execute('INSERT INTO lab_joined_launches VALUES (?,?)', ('joined', json.dumps(trusted)))
gate._hosted_join_launch = dict(trusted)
gate._hosted_join = (validator, {'validation_job':'joined','commit':'a'*40}, trusted, b'')
gate._hosted_join_container = ('daemon', 'd'*64)
with mock.patch.object(hosted, '_require_source_base'), \\
     mock.patch.object(hosted, '_verify_joined_reopened', return_value=False), \\
     mock.patch.object(db, 'job', return_value=row), \\
     mock.patch.object(supervisor, 'docker_daemon_id', return_value='daemon'):
    try:
        hosted.advance_sibling_checks(gate, ctx, phase='joined-collect',
             disposable_ack='I own this disposable Docker daemon')
    except RuntimeError:
        pass
    else:
        raise AssertionError('missing claim accepted')
validator.step_container.assert_not_called()
assert gate._hosted_transition == 'held'
conn.close()
''')

    def test_fast_joined_collect_preflight_matrix(self):
        self.invoke('''
import json, sqlite3, sys
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import db, supervisor
from proctor.running_pair import RunningPairSupervisor

cases = ('positive', 'lost', 'replaced', 'retiring', 'daemon_missing', 'daemon_changed',
         'inspect_failed', 'exit_failed', 'exit_unproven', 'oom', 'label_wrong', 'phase_missing',
         'attempt_changed', 'sha_changed', 'pin_changed', 'cancel_last_read',
         'claim_replaced_last_observation', 'sibling_hold', 'sibling_cancel_last_daemon')
for case in cases:
    conn = sqlite3.connect(':memory:'); conn.row_factory = sqlite3.Row
    side = sqlite3.connect(':memory:')
    conn.execute('CREATE TABLE attempts (id TEXT, job_id TEXT, status TEXT, container TEXT, kind TEXT)')
    conn.execute('CREATE TABLE detached_launches (attempt_id TEXT, container_id TEXT, retiring INTEGER, daemon_id TEXT)')
    side.execute('CREATE TABLE lab_joined_launches (job TEXT, binding TEXT)')
    conn.execute('INSERT INTO attempts VALUES (?,?,?,?,?)', ('joined-a1','joined','running','name','validate-r0'))
    conn.execute('INSERT INTO detached_launches VALUES (?,?,?,?)', ('joined-a1','d'*64,0,'daemon'))
    row = dict(id='joined', state='validating', step='validate', round=0, cancel_requested=0,
               harness='mock', current_attempt='joined-a1', phase_container='name', candidate_commit='a'*40)
    ctx = {'jobs':['one','two'], 'root':'/unused', 'base':'b'*40, 'project':{}}
    gate = RunningPairSupervisor.__new__(RunningPairSupervisor)
    gate.conn, gate.side_ledger, gate.pair, gate.startup_ready = conn, side, tuple(ctx['jobs']), True
    gate._hosted_context, gate._hosted_transition = ctx, 'joined-collect'
    gate.verify_sibling_join_evidence = mock.Mock()
    validator = SimpleNamespace(step_container=mock.Mock())
    trusted = dict(job='joined', attempt='joined-a1', stage='validate-r0', candidate='a'*40, launch_id='c'*64)
    gate._hosted_join_launch = dict(trusted)
    side.execute('INSERT INTO lab_joined_launches VALUES (?,?)', ('joined', json.dumps(trusted)))
    gate._hosted_join = (validator, {'validation_job':'joined','commit':'a'*40}, trusted, b'refs')
    gate._hosted_join_container = ('daemon', 'd'*64)
    if case == 'lost': conn.execute('DELETE FROM detached_launches')
    if case == 'replaced': conn.execute('UPDATE detached_launches SET container_id=?', ('e'*64,))
    if case == 'retiring': conn.execute('UPDATE detached_launches SET retiring=1')
    if case == 'phase_missing': row['phase_container'] = None
    if case == 'attempt_changed': row['current_attempt'] = 'joined-a2'
    if case == 'sha_changed': row['candidate_commit'] = 'f'*40
    if case == 'pin_changed': side.execute('UPDATE lab_joined_launches SET binding=?', (json.dumps(dict(trusted, launch_id='f'*64)),))
    sibling = {'cancelled':False}
    def sibling_check(jobs):
        if case == 'sibling_hold' or sibling['cancelled']: raise RuntimeError('sibling hold')
    gate.verify_sibling_join_evidence.side_effect = sibling_check
    calls = {'daemon':0, 'job':0, 'inspect':0}
    def daemon():
        calls['daemon'] += 1
        if case == 'daemon_missing': return None
        if case == 'daemon_changed' and calls['daemon'] == 2: return 'replacement'
        if case == 'sibling_cancel_last_daemon' and calls['daemon'] == 2:
            sibling['cancelled'] = True
        if case == 'claim_replaced_last_observation' and calls['daemon'] == 2:
            conn.execute('UPDATE detached_launches SET container_id=?', ('e'*64,))
        return 'daemon'
    def job(connection, jid):
        calls['job'] += 1
        if case == 'cancel_last_read' and calls['job'] == 2: row['cancel_requested'] = 1
        return dict(row)
    def docker(*args, **kwargs):
        assert args[0] == 'inspect' and args[-1] == 'd'*64, args
        calls['inspect'] += 1
        state = dict(Status='exited', Running=False, Paused=False, Restarting=False, Dead=False,
                     ExitCode=1 if case == 'exit_failed' else 0,
                     Pid=10 if case == 'exit_unproven' else 0, OOMKilled=case == 'oom')
        labels = {'proctor.job':'joined', 'proctor.attempt':'joined-a1',
                  'proctor.phase':'worker-r0' if case == 'label_wrong' else 'validate-r0'}
        return SimpleNamespace(returncode=1 if case == 'inspect_failed' else 0,
             stdout='\\t'.join(('d'*64, '/name', json.dumps(state), json.dumps(labels))))
    def source_run(args, **kwargs):
        return SimpleNamespace(stdout=b'refs' if 'show-ref' in args else b'')
    with mock.patch.object(hosted, '_require_source_base'), \\
         mock.patch.object(hosted, '_verify_joined_reopened', return_value=True), \\
         mock.patch.object(hosted.subprocess, 'run', side_effect=source_run), \\
         mock.patch.object(db, 'job', side_effect=job), \\
         mock.patch.object(supervisor, 'docker_daemon_id', side_effect=daemon), \\
         mock.patch.object(supervisor, 'docker', side_effect=docker):
        try:
            result = hosted.advance_sibling_checks(gate, ctx, phase='joined-collect',
                    disposable_ack='I own this disposable Docker daemon')
        except RuntimeError:
            assert case != 'positive', case
        else:
            assert case == 'positive', case
            assert result['validation_job'] == 'joined'
    if case == 'positive':
        validator.step_container.assert_called_once()
        assert gate._hosted_transition == 'done' and calls['inspect'] == 1
    else:
        validator.step_container.assert_not_called()
        assert gate._hosted_transition == 'held', case
    conn.close(); side.close()
''')

    def test_fast_sibling_preflight_rejects_bad_evidence(self):
        self.invoke('''
import json, sqlite3, sys
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, sys.argv[1])
import hosted_jobfill_pair as hosted
from proctor import db, supervisor
from proctor.running_pair import RunningPairSupervisor

for ids, pid, maximum_inspects in ((['a'*63, 'b'*64], 0, 0),
                                   (['a'*64, 'B'*64], 0, 0),
                                   (['a'*64, 'g'*64], 0, 0),
                                   (['a'*64, 'a'*64], 0, 0),
                                   (['a'*64, 'b'*64], 42, 1)):
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    conn.execute('CREATE TABLE attempts (id TEXT, job_id TEXT, status TEXT, container TEXT, kind TEXT)')
    conn.execute('CREATE TABLE detached_launches (attempt_id TEXT, container_id TEXT, retiring INTEGER, daemon_id TEXT)')
    rows = {}
    for i, cid in enumerate(ids):
        jid, aid, name = 'job'+str(i), 'attempt'+str(i), 'container'+str(i)
        rows[jid] = dict(id=jid, state='implementing', step='worker', round=0,
                         cancel_requested=0, harness='mock', current_attempt=aid, phase_container=name)
        conn.execute('INSERT INTO attempts VALUES (?,?,?,?,?)', (aid, jid, 'running', name, 'initial'))
        conn.execute('INSERT INTO detached_launches VALUES (?,?,?,?)', (aid, cid, 0, 'daemon'))
    gate = RunningPairSupervisor.__new__(RunningPairSupervisor)
    ctx = {'jobs': list(rows)}
    gate.conn, gate.pair, gate.startup_ready = conn, tuple(rows), True
    gate._hosted_context, gate._hosted_transition = ctx, 'launch'
    gate.tick = mock.Mock()
    gate.enable_sibling_join_evidence = mock.Mock()
    calls = []
    def docker(*args, **kwargs):
        calls.append(args)
        if args[0] == 'info':
            return SimpleNamespace(returncode=0, stdout='daemon')
        assert args[0] == 'inspect'
        i = len([x for x in calls if x[0] == 'inspect']) - 1
        state = dict(Status='exited', Running=False, Paused=False, Restarting=False,
                     Dead=False, ExitCode=0, Pid=pid)
        labels = {'proctor.job': 'job'+str(i), 'proctor.attempt': 'attempt'+str(i),
                  'proctor.phase': 'worker-r0'}
        return SimpleNamespace(returncode=0, stdout='\\t'.join((ids[i], '/container'+str(i),
                                   json.dumps(state), json.dumps(labels))))
    with mock.patch.object(db, 'job', side_effect=lambda conn, jid: rows[jid]), \\
         mock.patch.object(supervisor, 'docker', side_effect=docker):
        try:
            hosted.advance_sibling_checks(gate, ctx, phase='launch',
                disposable_ack='I own this disposable Docker daemon')
        except RuntimeError:
            pass
        else:
            raise AssertionError('invalid evidence accepted')
    assert len([x for x in calls if x[0] == 'inspect']) <= maximum_inspects, calls
    gate.tick.assert_not_called()
    gate.enable_sibling_join_evidence.assert_not_called()
    assert gate._hosted_transition == 'held'
    conn.close()
''')

    def test_fast_inventory_safety_and_ack(self):
        self.invoke('''
import sqlite3,sys
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import first_broker, _inventory_gate_class
from proctor import db,supervisor
with mock.patch.object(supervisor, 'docker', side_effect=AssertionError('docker called')):
    for ack in (None, True, 'disposable'):
        try: first_broker({}, disposable_ack=ack)
        except ValueError: pass
        else: raise AssertionError('missing literal ack accepted')
for first in ('proctor-foreign', None, ''):
    conn=sqlite3.connect(':memory:',isolation_level=None)
    conn.row_factory=sqlite3.Row
    db.init(conn)
    cls=_inventory_gate_class()
    gate=cls.__new__(cls)
    gate.conn=conn
    calls=[]
    def docker(*args, **kwargs):
        calls.append(args)
        assert args[0] == 'ps', args
        if len(calls)==1:
            return SimpleNamespace(returncode=0 if first is not None else 1, stdout=(first+'\\n' if first else ''))
        return SimpleNamespace(returncode=0, stdout='')
    with mock.patch.object(supervisor,'docker',side_effect=docker):
        assert gate.startup_reconcile() is (first == '')
    assert gate.startup_ready is (first == '') and len(calls)==1
    conn.close()
''')

    def test_fast_running_pair_inventory_opt_in_holds_without_cleanup(self):
        self.invoke('''
import sqlite3
from types import SimpleNamespace
from unittest import mock
from proctor import db, supervisor
from proctor.running_pair import RunningPairSupervisor
for first in ('proctor-foreign', None, ''):
    conn = sqlite3.connect(':memory:', isolation_level=None)
    conn.row_factory = sqlite3.Row
    db.init(conn)
    gate = RunningPairSupervisor.__new__(RunningPairSupervisor)
    gate.conn = conn
    gate.empty_initial_inventory = True
    calls = []
    def docker(*args, **kwargs):
        calls.append(args)
        assert args[0] == 'ps', args
        return SimpleNamespace(returncode=1 if first is None else 0,
                               stdout=(first + '\\n' if first else ''))
    with mock.patch.object(supervisor, 'docker', side_effect=docker):
        assert gate.startup_reconcile() is (first == '')
    assert len(calls) == 1
    conn.close()
gate = RunningPairSupervisor.__new__(RunningPairSupervisor)
with mock.patch.object(supervisor, 'docker', return_value=SimpleNamespace(
        returncode=0, stdout='proctor-known\\n')) as docker:
    gate.empty_initial_inventory = True
    assert gate.startup_inventory({'proctor-known'}) is None
    gate.empty_initial_inventory = False
    assert gate.startup_inventory({'proctor-known'}) == set()
    assert docker.call_count == 2
''')

    @unittest.skipIf(enough_real_disk(), 'requires real filesystem below 25 GiB available')
    def test_fast_real_low_space_refusal(self):
        self.invoke('''
import sqlite3,sys,tempfile
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import prepare
with tempfile.TemporaryDirectory() as d:
    try: prepare(Path(d))
    except Exception as exc:
        from proctor import disk_capacity
        assert isinstance(exc.__cause__, disk_capacity.CapacityDenied), repr(exc)
    else: raise AssertionError('low disk admitted')
    conn=sqlite3.connect(Path(d)/'state/db/proctor.db')
    assert conn.execute('SELECT count(*) FROM jobs').fetchone()[0] == 0
    assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='mock_pair_handoff'").fetchone()
    import os
    uid=424241 if os.geteuid()!=424241 else 424242
    assert ('uid = '+str(uid)) in (Path(d)/'etc/settings.toml').read_text()
    conn.close()
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_real_settings_claims_and_handoff_reopen(self):
        self.invoke('''
import sys,tempfile
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import prepare, reopen
with tempfile.TemporaryDirectory() as d:
    ctx=prepare(Path(d))
    result=reopen(ctx)
    assert result['jobs'] == ctx['jobs'] and len(set(ctx['jobs'])) == 2
    assert result['claims'] == {job: 6*1024**3 for job in ctx['jobs']}
    assert result['policy']['start_gib'] == 25 and result['policy']['floor_gib'] == 10
    assert result['available_bytes'] >= 25*1024**3
    assert len(ctx['measurements']) == 2
    for index, available in enumerate(ctx['measurements']):
        assert available >= 25*1024**3
        assert available - (index+1)*6*1024**3 >= 10*1024**3
    assert result['handoff'] == ctx['handoff']
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_real_pair_admission_and_bounded_broker_with_scripted_inventory(self):
        self.invoke('''
import sys,tempfile
from pathlib import Path
from unittest import mock
from types import SimpleNamespace
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import prepare, first_broker
with tempfile.TemporaryDirectory() as d:
    ctx=prepare(Path(d))
    from proctor import supervisor
    calls=[]
    def docker(*args, **kw):
        calls.append(args)
        assert args[0] == 'ps', args
        return SimpleNamespace(returncode=0, stdout='')
    with mock.patch.object(supervisor, 'docker', side_effect=docker):
        result=first_broker(ctx, disposable_ack='I own this disposable Docker daemon')
    assert calls and len(result['requests']) == 2
    assert [x['job'] for x in result['requests']] == ctx['jobs']
    assert all(x['status'] == 'done' and x['head'] == ctx['base'] and x['size'] > 0 for x in result['requests'])
    assert len(set(x['request'] for x in result['requests'])) == 2
    import sqlite3
    conn=sqlite3.connect(Path(d)/'state/db/proctor.db')
    assert conn.execute('SELECT count(*) FROM attempts').fetchone()[0] == 0
    assert conn.execute('SELECT digest FROM mock_pair_consumed').fetchone()[0] == ctx['handoff']
    assert conn.execute('SELECT count(*) FROM lab_sync_evidence').fetchone()[0] == 2
    assert conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0] == 0
    before=conn.execute('SELECT id,status,result FROM requests ORDER BY id').fetchall()
    with mock.patch.object(supervisor, 'docker', side_effect=docker):
        try: first_broker(ctx, disposable_ack='I own this disposable Docker daemon')
        except ValueError: pass
        else: raise AssertionError('replayed handoff accepted')
    assert conn.execute('SELECT id,status,result FROM requests ORDER BY id').fetchall() == before
    conn.close()
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_reopen_consumes_transfers_and_launches_two_baselines(self):
        self.invoke('''
import sys,tempfile,sqlite3,os
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
sys.path.insert(0,str(Path(sys.argv[1]).parent/'tests'))
import hosted_jobfill_pair as hosted
with tempfile.TemporaryDirectory() as d:
    root=Path(d)
    ctx=hosted.prepare(root)
    from test_pair_worker_skill import FakeDocker
    from proctor import supervisor,common,db,private_git_lab
    from proctor.running_pair import RunningPairSupervisor
    settings=common.load_settings()
    assert settings['runner']['uid'] != os.getuid()
    assert settings['harness']['claude_binary'] == '/bin/false'
    adapter=FakeDocker(root)
    with mock.patch.object(supervisor,'docker',side_effect=adapter):
        hosted.first_broker(ctx, disposable_ack='I own this disposable Docker daemon')
        assert hasattr(hosted, 'baseline_reopen'), 'missing baseline reopen seam'
        with hosted.baseline_reopen(ctx, disposable_ack='I own this disposable Docker daemon') as gate:
            assert type(gate) is RunningPairSupervisor and gate.startup_ready is True
            rows=[db.job(gate.conn,jid) for jid in ctx['jobs']]
            assert all(r['step']=='baseline' and r['base_commit']==ctx['base'] for r in rows), [(r['step'],r['reason']) for r in rows]
            assert len(adapter.starts)==2 and len(set(adapter.starts))==2
            assert all(FakeDocker.opts(item['args'], '--user') == [str(settings['runner']['uid'])+':'+str(os.getegid())]
                       for item in adapter.items.values())
            assert len({r['current_attempt'] for r in rows})==2
            assert gate.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0]==2
            assert gate.side_ledger.execute('SELECT count(*) FROM private_git_stores').fetchone()[0]==2
            mirrors=[]
            for row,cid in zip(rows,adapter.starts):
                claim=gate.conn.execute('SELECT a.job_id,a.id,a.container,d.container_id FROM attempts a JOIN detached_launches d ON d.attempt_id=a.id WHERE a.id=?',(row['current_attempt'],)).fetchone()
                assert tuple(claim)==(row['id'],row['current_attempt'],row['phase_container'],cid)
                mirror=gate.job_mirror(row)
                assert mirror.is_dir() and mirror.parent.name == row['id']
                assert private_git_lab._git('--git-dir',mirror,'rev-parse','refs/remotes/source/main') == ctx['base']
                mirrors.append(mirror)
            assert mirrors[0] != mirrors[1] and mirrors[0].stat().st_ino != mirrors[1].stat().st_ino
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk under TMPDIR')
    def test_fast_integrated_one_shot_driver_scripted_transport(self):
        self._integrated_one_shot(False)

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk under TMPDIR')
    def test_fast_integrated_one_shot_driver_joined_check_failure(self):
        self._integrated_one_shot(True)

    def _integrated_one_shot(self, fail_joined):
        self.invoke('''
import contextlib, json, os, sqlite3, subprocess, sys
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
sys.path.insert(0,str(Path(sys.argv[1]).parent/'tests'))
from test_jobfill_service_boundary import preserved_failure_fixture
import hosted_jobfill_pair as hosted
import jobfill_pair_lab as lab
from jobfill_lab_transport import LocalTransport
fail_joined = FAIL_JOINED
image = 'sha256:' + 'a'*64
real_run = subprocess.run
def scripted_inspect(args, **kwargs):
    if args and args[0] == 'docker':
        assert args == ['docker','image','inspect','--format','{{.Id}}',image]
        assert kwargs['timeout'] == 5
        return subprocess.CompletedProcess(args,0,image+'\\n','')
    return real_run(args, **kwargs)
class Scripted(LocalTransport):
    def __init__(self, *args):
        super().__init__(*args)
        self.calls=[]

    def runner(self, mounts, env, name, role=None):
        runner, procenv, work = super().runner(mounts, env, name, role)
        if fail_joined and name in self.created:
            _, _, labels = self.options(self.created[name])
            if labels['proctor.phase'] == 'validate-r0' and labels['proctor.job'] not in self.roles:
                # Break the actual registered py_compile command only in the
                # joined process, without altering its command or worktree.
                procenv['PYTHONPYCACHEPREFIX'] = '/dev/null/invalid'
        return runner, procenv, work

    def __call__(self,*args,**kwargs):
        self.calls.append(args)
        if args[0] in ('run', 'create'):
            mode=args[-1]
            mounts={}
            for i, arg in enumerate(args[:-1]):
                if arg == '-v':
                    source,target,access=args[i+1].rsplit(':',2)
                    mounts[target]=(Path(source),access)
            if mode in ('clone','export','checks'):
                mirror,access=mounts['/mirror']
                assert access=='ro' and mirror.parent.stat().st_mode & 0o077 == 0
                for current,dirs,files in os.walk(mirror,followlinks=False):
                    for path in [Path(current), *(Path(current)/n for n in dirs+files)]:
                        st=path.lstat(); m=st.st_mode
                        assert st.st_uid==os.geteuid() and st.st_gid==os.getegid(), path
                        assert m & 0o040 and not m & 0o027, (path,oct(m))
                        if path.is_dir(): assert m & 0o010, path
                        else: assert path.is_file() and not path.is_symlink() and st.st_nlink==1, path
            if mode in ('checks','export','worker'):
                inp,access=mounts['/job/in']
                assert access=='ro'
                path=inp/('checks.json' if mode=='checks' else 'export-exclude.txt')
                st=path.lstat()
                assert st.st_uid==os.geteuid() and st.st_gid==os.getegid()
                assert st.st_mode & 0o040 and not st.st_mode & 0o027 and st.st_nlink==1, (path,oct(st.st_mode))
        if args[:2] == ('image','inspect'):
            assert args == ('image','inspect','--format','{{.Id}}',image)
            return subprocess.CompletedProcess(args,0,image+'\\n','')
        if args[0]=='ps':
            assert not self.created
            return subprocess.CompletedProcess(args,0,'','')
        if args[0]=='info': return subprocess.CompletedProcess(args,0,'offline-daemon','')
        result=super().__call__(*args,**kwargs)
        if args[0]=='inspect' and '.Mounts' in args[-2]:
            spec=self.created[args[-1]]; mounts=[]
            for i,arg in enumerate(spec[:-1]):
                if arg=='-v':
                    src,dest,mode=spec[i+1].split(':')
                    mounts.append({'Type':'bind','Source':src,'Destination':dest,'RW':mode=='rw'})
            result.stdout+='\\t'+json.dumps(mounts)
        return result
real_prepare=hosted.prepare
real_verify=hosted._verify_joined_reopened
real_join=hosted._join_verified_pair
captured={}; verified=[]
with preserved_failure_fixture() as directory:
    root=Path(directory)
    with contextlib.ExitStack() as stack:
        def prepare(path, *, runner_uid, reviewed_image_id):
            context=real_prepare(path, runner_uid=runner_uid, reviewed_image_id=reviewed_image_id)
            from proctor import db,supervisor
            conn=hosted._connect(root)
            roles={jid:db.meta(db.job(conn,jid))['role'] for jid in context['jobs']}; conn.close()
            adapter=Scripted(root,roles,lab.OUTPUTS)
            captured.update(context=context,adapter=adapter,roles=roles,
                            source_refs=lab.command('git','-C',str(root/'source'),'show-ref'))
            stack.callback(adapter.close)
            stack.enter_context(mock.patch.object(supervisor,'docker',side_effect=adapter))
            return context
        def verify(*args):
            result=real_verify(*args); verified.append(result); return result
        def join(gate, context):
            from proctor import db
            snapshot={}
            for jid in context['jobs']:
                jd=root/'state/jobs'/jid
                assert (jd/'work/.git').is_dir() and (jd/'home').is_dir()
                mirror=gate.job_mirror(db.job(gate.conn,jid))
                snapshot[jid]=(lab.command('git','--git-dir',str(mirror),'show-ref'),
                               lab.command('git','-C',str(jd/'work'),'rev-parse','HEAD'))
            captured['pre_join']=snapshot
            return real_join(gate,context)
        stack.enter_context(mock.patch.object(hosted,'prepare',side_effect=prepare))
        stack.enter_context(mock.patch.object(hosted.subprocess,'run',side_effect=scripted_inspect))
        stack.enter_context(mock.patch.object(hosted,'_verify_joined_reopened',side_effect=verify))
        stack.enter_context(mock.patch.object(hosted,'_join_verified_pair',side_effect=join))
        result=None
        try:
            os.umask(0o077)
            result=hosted.run_docker_once(root,disposable_ack='I own this disposable Docker daemon',reviewed_image_id=image,wait_seconds=30)
            previous=os.umask(0o077)
            assert previous==0o077, oct(previous)
        except Exception as exc:
            from proctor.supervisor import Blocked
            if not fail_joined or not isinstance(exc, Blocked):
                raise
            assert 'lab check evidence invalid or incomplete' in str(exc), str(exc)
            assert isinstance(exc.__cause__, ValueError) and 'check failed' in str(exc.__cause__), repr(exc.__cause__)
        else:
            assert not fail_joined, 'failed joined check returned a summary: '+repr(result)
        ctx=captured['context']; adapter=captured['adapter']; roles=captured['roles']
        assert len(adapter.starts)==7 and len(set(adapter.starts))==7
        runs=[a for a in adapter.calls if a[0]=='run']
        assert sorted(a[-1] for a in runs)==['clone','clone','export','export'], runs
        assert not any(a[0] in ('build','pull','tag') for a in adapter.calls), adapter.calls
        assert not any(a[0]=='rm' and '-f' in a for a in adapter.calls), adapter.calls
        seen_blocking=[]
        for a in runs:
            assert a[-4:]==(image,'bash','/opt/proctor/run.sh',a[-1]), a
            assert '--pull=never' in a and '--rm' in a, a
            assert a[a.index('--network')+1]=='none', a
            assert a[a.index('--user')+1] == str(424241 if os.geteuid()!=424241 else 424242)+':'+str(os.getegid()), a
            assert '--cap-drop' in a and a[a.index('--cap-drop')+1]=='ALL', a
            assert '--read-only' in a and '--security-opt' in a and 'no-new-privileges' in a, a
            assert '--memory' in a and '--memory-swap' in a and '--cpus' in a and '--pids-limit' in a, a
            _,_,labels=adapter.options(a)
            assert labels['proctor.blocking']=='1' and labels['proctor.job'] in ctx['jobs'], a
            seen_blocking.append((labels['proctor.job'],a[-1]))
        assert sorted(seen_blocking)==sorted((jid,mode) for jid in ctx['jobs'] for mode in ('clone','export')), seen_blocking
        assert not any(a[0]=='run' and ('rm' in a or 'rm -rf' in ' '.join(a)) for a in adapter.calls)
        uid=424241 if os.geteuid()!=424241 else 424242
        assert all(spec[spec.index('--user')+1] == str(uid)+':'+str(os.getegid()) for spec in adapter.created.values())
        # Both positive and deliberately failing integrated runs must exercise
        # the reviewed image on every detached create, including joined checks.
        assert len(adapter.created)==7
        detached_jobs=[]
        for spec in adapter.created.values():
            assert spec[0]=='create' and spec.count('--pull=never')==1, spec
            assert spec[-4:-1]==(image,'bash','/opt/proctor/run.sh'), spec
            _,_,labels=adapter.options(spec)
            detached_jobs.append(labels['proctor.job'])
        assert set(ctx['jobs']).issubset(detached_jobs)
        assert len(set(detached_jobs)-set(ctx['jobs']))==1
        from proctor import db
        conn=hosted._connect(root)
        try:
            for job_id in set(detached_jobs):
                assert db.job(conn, job_id)['image']==image
            errors=[tuple(r) for r in conn.execute("SELECT job_id,kind,msg FROM events WHERE kind IN ('error','cleanup') ORDER BY id")]
            assert not errors, errors
            for sibling in ctx['jobs']:
                jd=root/'state/jobs'/sibling
                assert (jd/'work/.git').is_dir() and (jd/'home').is_dir(), sibling
                mirror=root/'private'/sibling/'mirror.git'
                actual=(lab.command('git','--git-dir',str(mirror),'show-ref'),
                        lab.command('git','-C',str(jd/'work'),'rev-parse','HEAD'))
                assert actual==captured['pre_join'][sibling], (sibling,actual,captured['pre_join'][sibling])
            if fail_joined:
                assert result is None and verified==[]
                side=sqlite3.connect(root/'side.sqlite')
                try:
                    launches=side.execute('SELECT job,binding FROM lab_joined_launches').fetchall()
                    assert len(launches)==1
                    jid, raw=launches[0]; pin=json.loads(raw); commit=pin['candidate']
                    assert jid not in ctx['jobs'] and pin['job']==jid and pin['stage']=='validate-r0'
                    assert side.execute('SELECT count(*) FROM lab_joined_results WHERE job=?',(jid,)).fetchone()[0]==0
                    assert side.execute('SELECT count(*) FROM lab_join_results').fetchone()[0]==2
                finally: side.close()
                joined=conn.execute('SELECT candidate_commit,state,step FROM jobs WHERE id=?',(jid,)).fetchone()
                assert tuple(joined)==(commit,'validating','validate'), tuple(joined)
                attempts=[tuple(r) for r in conn.execute('SELECT id,kind,status,exit_code FROM attempts WHERE job_id=?',(jid,))]
                assert attempts==[(pin['attempt'],'validate-r0','ok',0)], attempts
                assert not conn.execute('SELECT 1 FROM checks WHERE job_id=?',(jid,)).fetchall()
                assert not conn.execute('SELECT 1 FROM requests WHERE job_id=?',(jid,)).fetchall()
                assert adapter.children[adapter.starts[-1]].returncode==0
                inv=adapter.invocations[-1]
                assert inv[:3]==('validate-r0',jid,commit), inv
                report=json.loads((root/'state/jobs'/jid/'out/validate-r0/checks.json').read_text())
                registered=ctx['project']['checks'][0]
                assert report['commit']==commit and report['prepare_ok'] is True
                assert report['lab_launch']=={k:pin[k] for k in ('job','attempt','stage','candidate','launch_id')}
                assert len(report['checks'])==1
                check=report['checks'][0]
                assert (check['name'],check['command'],check['required'],check['exit'],check['status']) == (registered['name'],registered['command'],True,1,'fail'), check
                log=(root/'state/jobs'/jid/'out/validate-r0/logs/registered.log').read_text()
                assert '/dev/null/invalid' in log and 'Not a directory' in log, log
                sibling_commits=[]
                for sibling in ctx['jobs']:
                    sha=conn.execute('SELECT candidate_commit FROM jobs WHERE id=?',(sibling,)).fetchone()[0]
                    sibling_commits.append(sha)
                    checks=[tuple(r) for r in conn.execute("SELECT name,commit_sha,exit_code,status,required FROM checks WHERE job_id=? AND stage='validate-r0'",(sibling,))]
                    assert checks==[('registered',sha,0,'pass',1)], checks
                assert lab.command('git','--git-dir',str(root/'join.git'),'show','-s','--format=%P',commit).decode().split()==sibling_commits
            else:
                assert verified==[True] and result['verified'] is True
                assert result['jobs']==ctx['jobs'] and result['landing_allowed'] is False
                assert result['baseline_containers']==adapter.starts[:2]
                assert result['worker_containers']==adapter.starts[2:4]
                assert result['sibling_check_containers']==adapter.starts[4:6]
                assert result['joined_container']==adapter.starts[6]
                for jid,commit in zip(ctx['jobs'],result['sibling_commits']):
                    checks=[tuple(r) for r in conn.execute("SELECT name,commit_sha,exit_code,status,required FROM checks WHERE job_id=? AND stage='validate-r0'",(jid,))]
                    assert checks==[('registered',commit,0,'pass',1)]
                    changed=lab.command('git','--git-dir',str(root/'private'/jid/'mirror.git'),'diff','--name-only',ctx['base'],commit).decode().splitlines()
                    assert changed==[roles[jid]+'.py']
                checks=[tuple(r) for r in conn.execute("SELECT name,commit_sha,exit_code,status,required FROM checks WHERE job_id=? AND stage='validate-r0'",(result['joined_job'],))]
                assert checks==[('registered',result['joined_commit'],0,'pass',1)]
                gitdir=str(root/'join.git')
                assert lab.command('git','--git-dir',gitdir,'show','-s','--format=%P',result['joined_commit']).decode().split()==result['sibling_commits']
                for name in ('title','company'):
                    assert lab.command('git','--git-dir',gitdir,'show',result['joined_commit']+':'+name+'.py').decode()==lab.OUTPUTS[name]
                assert str(root) not in json.dumps(result)
        finally: conn.close()
        assert lab.command('git','-C',str(root/'source'),'rev-parse','refs/heads/main').decode().strip()==ctx['base']
        assert lab.command('git','-C',str(root/'source'),'show-ref')==captured['source_refs']
        assert not lab.command('git','-C',str(root/'source'),'status','--porcelain')
'''.replace('FAIL_JOINED', repr(fail_joined)),timeout=180)

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_reopened_pair_reaches_existing_docker_barrier(self):
        self.invoke('''
import sys,tempfile,subprocess,json,time
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
sys.path.insert(0,str(Path(sys.argv[1]).parent/'tests'))
from test_jobfill_service_boundary import preserved_failure_fixture
import hosted_jobfill_pair as hosted
with preserved_failure_fixture() as d:
    print('fixture:', d, flush=True)
    root=Path(d); ctx=hosted.prepare(root)
    from proctor import supervisor,db
    import jobfill_pair_lab as lab
    from jobfill_lab_transport import LocalTransport
    class Scripted(LocalTransport):
        def __call__(self,*args,**kwargs):
            if args[0]=='ps':
                assert not self.created
                return subprocess.CompletedProcess(args,0,'','')
            if args[0]=='info':
                return subprocess.CompletedProcess(args,0,'offline-daemon','')
            result=super().__call__(*args,**kwargs)
            if args[0]=='inspect' and '.Mounts' in args[-2]:
                spec=self.created[args[-1]]
                mounts=[]
                for i,arg in enumerate(spec[:-1]):
                    if arg=='-v':
                        src,dest,mode=spec[i+1].split(':')
                        mounts.append({'Type':'bind','Source':src,'Destination':dest,'RW':mode=='rw'})
                result.stdout+='\\t'+json.dumps(mounts)
            return result
    conn=hosted._connect(root)
    roles={jid:db.meta(db.job(conn,jid))['role'] for jid in ctx['jobs']}; conn.close()
    adapter=Scripted(root, roles, lab.OUTPUTS)
    try:
        with mock.patch.object(supervisor,'docker',side_effect=adapter):
            hosted.first_broker(ctx,disposable_ack='I own this disposable Docker daemon')
            with hosted.baseline_reopen(ctx,disposable_ack='I own this disposable Docker daemon') as gate:
                for cid in adapter.starts:
                    assert adapter.children[cid].wait(timeout=20)==0
                result=lab.tick_jobfill_pair_docker(gate,wait_seconds=30)
                assert result['both_alive'] and len(result['ready'])==2
                assert all((Path(gate.jobfill_release_dirs[jid])/'release').exists() for jid in ctx['jobs'])
                for cid in adapter.starts[2:]:
                    assert adapter.children[cid].wait(timeout=20)==0
                hosted.advance_sibling_checks(gate, ctx, phase='launch', disposable_ack='I own this disposable Docker daemon')
                rows=[db.job(gate.conn,jid) for jid in ctx['jobs']]
                candidates=[row['candidate_commit'] for row in rows]
                assert all(candidates) and len(set(candidates))==2
                assert len(adapter.starts)==6
                uid=424241 if os.geteuid()!=424241 else 424242
                assert all(spec[spec.index('--user')+1] == str(uid)+':'+str(os.getegid()) for spec in adapter.created.values())
                for cid in adapter.starts[4:6]:
                    assert adapter.children[cid].wait(timeout=20)==0
                joined = hosted.advance_sibling_checks(gate, ctx, phase='collect', disposable_ack='I own this disposable Docker daemon')
                assert joined['parents'] == candidates and joined['landing_allowed'] is False
                assert lab.command('git', '--git-dir', str(root/'join.git'), 'show', '-s', '--format=%P', joined['commit']).decode().split() == candidates
                assert lab.command('git', '--git-dir', str(root/'join.git'), 'show', '-s', '--format=%T', joined['commit']).decode().strip() == joined['tree']
                for name in ('title', 'company'):
                    assert lab.command('git', '--git-dir', str(root/'join.git'), 'show', joined['commit']+':'+name+'.py').decode() == lab.OUTPUTS[name]
                assert lab.command('git', '-C', str(root/'source'), 'rev-parse', 'refs/heads/main').decode().strip() == ctx['base']
                assert not lab.command('git', '-C', str(root/'source'), 'status', '--porcelain')
                jid = joined['validation_job']
                assert jid not in ctx['jobs'] and len(adapter.starts) == 7
                assert adapter.children[adapter.starts[-1]].wait(timeout=20) == 0
                from proctor.lab_supervisor import LabSupervisor
                from proctor.running_pair import RunningPairSupervisor
                original_verify = LabSupervisor.verify_joined_result
                verifications = []
                def verify_reopened(checker, reopened, launch):
                    assert type(reopened) is RunningPairSupervisor and reopened is not gate
                    assert checker is not gate._hosted_join[0]
                    assert checker.conn is reopened.conn and checker.side_ledger is reopened.side_ledger
                    assert checker.conn is not gate.conn and checker.side_ledger is not gate.side_ledger
                    assert reopened._join_evidence_jobs == tuple(ctx['jobs'])
                    assert launch is gate._hosted_join[2]
                    verifications.append(reopened)
                    with mock.patch.object(supervisor, 'docker', side_effect=AssertionError('verification called daemon')):
                        return original_verify(checker, reopened, launch)
                with mock.patch.object(LabSupervisor, 'verify_joined_result', new=verify_reopened):
                    result = hosted.advance_sibling_checks(gate, ctx, phase='joined-collect', disposable_ack='I own this disposable Docker daemon')
                assert len(verifications) == 1
                assert result['commit'] == joined['commit'] and result['validation_job'] == jid
                checks = [tuple(r) for r in gate.conn.execute("SELECT name,commit_sha,exit_code,status,required FROM checks WHERE job_id=? AND stage='validate-r0'", (jid,))]
                assert checks == [('registered', joined['commit'], 0, 'pass', 1)], checks
                for row in rows:
                    checks=[tuple(r) for r in gate.conn.execute("SELECT name,commit_sha,exit_code,status,required FROM checks WHERE job_id=? AND stage='validate-r0'",(row['id'],))]
                    assert checks==[('registered',row['candidate_commit'],0,'pass',1)], checks
                    mirror=gate.job_mirror(row)
                    for name in ('title','company'):
                        content=lab.command('git','--git-dir',str(mirror),'show',row['candidate_commit']+':'+name+'.py').decode()
                        assert content==(lab.OUTPUTS[name] if roles[row['id']]==name else lab.BASE_FILES[name])
                    changed=lab.command('git','--git-dir',str(mirror),'diff','--name-only',ctx['base'],row['candidate_commit']).decode().splitlines()
                    assert changed==[roles[row['id']]+'.py'], changed
                from proctor.supervisor import Blocked
                try:
                    gate.verify_sibling_join_evidence(list(reversed(ctx['jobs'])))
                except Blocked:
                    pass
                else:
                    raise AssertionError('wrong sibling order accepted')
                assert gate.verify_sibling_join_evidence(ctx['jobs']) is True
                # Cancellation after both checks invalidates even an already
                # collected joined result; never repair or retry this fixture.
                gate.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (ctx['jobs'][0],))
                _, stored_join, trusted, _ = gate._hosted_join
                try:
                    with mock.patch.object(LabSupervisor, 'verify_joined_result', new=verify_reopened):
                        hosted._verify_joined_reopened(gate, ctx, stored_join, trusted)
                except Blocked:
                    pass
                else:
                    raise AssertionError('late sibling cancellation accepted')
                assert len(verifications) == 2
    finally:
        adapter.close()
''', timeout=180)

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_second_transfer_payload_drift_holds_before_either_launch(self):
        self.invoke('''
import sys,tempfile,sqlite3
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
sys.path.insert(0,str(Path(sys.argv[1]).parent/'tests'))
import hosted_jobfill_pair as hosted
with tempfile.TemporaryDirectory() as d:
    root=Path(d); ctx=hosted.prepare(root)
    from test_pair_worker_skill import FakeDocker
    from proctor import supervisor
    adapter=FakeDocker(root)
    with mock.patch.object(supervisor,'docker',side_effect=adapter):
        report=hosted.first_broker(ctx, disposable_ack='I own this disposable Docker daemon')
        conn=sqlite3.connect(root/'state/db/proctor.db')
        conn.execute('UPDATE requests SET payload=? WHERE id=?', ('{}',report['requests'][1]['request']))
        conn.commit(); conn.close()
        try:
            with hosted.baseline_reopen(ctx, disposable_ack='I own this disposable Docker daemon'):
                raise AssertionError('drift accepted')
        except RuntimeError:
            pass
        assert not adapter.starts, 'first baseline launched despite second request drift'
        conn=sqlite3.connect(root/'state/db/proctor.db')
        assert conn.execute('SELECT count(*) FROM attempts').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0]==0
        conn.close()
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_changed_second_bundle_holds_before_either_launch(self):
        self.invoke('''
import sys,tempfile,sqlite3,json
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
sys.path.insert(0,str(Path(sys.argv[1]).parent/'tests'))
import hosted_jobfill_pair as hosted
with tempfile.TemporaryDirectory() as d:
    root=Path(d); ctx=hosted.prepare(root)
    from test_pair_worker_skill import FakeDocker
    from proctor import supervisor
    adapter=FakeDocker(root)
    with mock.patch.object(supervisor,'docker',side_effect=adapter):
        report=hosted.first_broker(ctx,disposable_ack='I own this disposable Docker daemon')
        conn=sqlite3.connect(root/'state/db/proctor.db')
        raw=conn.execute('SELECT result FROM requests WHERE id=?',(report['requests'][1]['request'],)).fetchone()[0]
        bundle=Path(json.loads(raw)['bundle'])
        with bundle.open('ab') as f: f.write(b'drift')
        conn.close()
        try:
            with hosted.baseline_reopen(ctx,disposable_ack='I own this disposable Docker daemon'):
                raise AssertionError('changed bundle accepted')
        except RuntimeError:
            pass
        assert not adapter.starts
        conn=sqlite3.connect(root/'state/db/proctor.db')
        assert conn.execute('SELECT count(*) FROM attempts').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0]==0
        conn.close()
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_unavailable_daemon_holds_before_pair_start(self):
        self.invoke('''
import sys,tempfile,sqlite3
from pathlib import Path
from unittest import mock
from types import SimpleNamespace
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import prepare,first_broker
with tempfile.TemporaryDirectory() as d:
    ctx=prepare(Path(d))
    from proctor import supervisor
    with mock.patch.object(supervisor, 'docker', return_value=SimpleNamespace(returncode=1,stdout='')):
        try: first_broker(ctx, disposable_ack='I own this disposable Docker daemon')
        except RuntimeError as exc: assert 'inventory unavailable' in str(exc)
        else: raise AssertionError('unavailable daemon accepted')
    conn=sqlite3.connect(Path(d)/'state/db/proctor.db')
    assert conn.execute('SELECT count(*) FROM requests').fetchone()[0] == 0
    assert conn.execute('SELECT count(*) FROM attempts').fetchone()[0] == 0
    assert conn.execute('SELECT count(*) FROM mock_pair_consumed').fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM jobs WHERE state='queued'").fetchone()[0] == 2
    conn.close()
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_reopen_rejects_changed_settings_and_missing_claim(self):
        self.invoke('''
import sys,tempfile,sqlite3
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import prepare,reopen
with tempfile.TemporaryDirectory() as d:
    ctx=prepare(Path(d))
    settings=Path(d)/'etc/settings.toml'
    original=settings.read_text()
    settings.write_text(original.replace('min_free_disk_gb = 10', 'min_free_disk_gb = 11'))
    try: reopen(ctx)
    except ValueError: pass
    else: raise AssertionError('changed settings accepted')
    settings.write_text(original)
    conn=sqlite3.connect(Path(d)/'state/db/proctor.db')
    conn.execute('DELETE FROM workflow_disk_claims WHERE job=?',(ctx['jobs'][0],)); conn.commit(); conn.close()
    try: reopen(ctx)
    except ValueError: pass
    else: raise AssertionError('missing claim accepted')
''')
