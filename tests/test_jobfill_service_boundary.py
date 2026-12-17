"""Real private admission and handoff; no Docker is used in these tests."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def enough_real_disk():
    s = os.statvfs(tempfile.gettempdir())
    return s.f_bavail * s.f_frsize >= 25 * 1024 ** 3


class ServiceBoundaryTests(unittest.TestCase):
    def invoke(self, script, timeout=90):
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples')],
                              text=True, capture_output=True, timeout=timeout, env=os.environ.copy())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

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

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_reopened_pair_reaches_existing_docker_barrier(self):
        self.invoke('''
import sys,tempfile,subprocess,json,time
from pathlib import Path
from unittest import mock
sys.path.insert(0,sys.argv[1])
import hosted_jobfill_pair as hosted
with tempfile.TemporaryDirectory() as d:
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
                for cid in adapter.starts[4:6]:
                    assert adapter.children[cid].wait(timeout=20)==0
                hosted.advance_sibling_checks(gate, ctx, phase='collect', disposable_ack='I own this disposable Docker daemon')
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
