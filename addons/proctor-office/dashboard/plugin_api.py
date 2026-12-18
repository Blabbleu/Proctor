"""Proctor console: read-only ledger views and opt-in, scoped CLI job actions."""
import json
import grp
import pwd
import secrets
import stat
import tomllib
from contextlib import contextmanager
from fastapi import Request, Response
from pydantic import BaseModel, Field, ConfigDict
import hashlib
import os
import subprocess
from itertools import islice
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
import importlib.util

# Dashboard hosts load this file both as a package and directly by path.
_legacy_spec = importlib.util.spec_from_file_location('proctor_office_legacy_workflows', Path(__file__).with_name('legacy_workflows.py'))
if _legacy_spec is None or _legacy_spec.loader is None:
    raise ImportError('Legacy workflow inspection module unavailable')
legacy_workflows = importlib.util.module_from_spec(_legacy_spec)
_legacy_spec.loader.exec_module(legacy_workflows)

from fastapi import APIRouter, HTTPException, Query

router = APIRouter()
ACTIVE = ('implementing', 'repairing', 'preparing', 'validating', 'publishing')
WAITING = ('queued', 'waiting_quota')

# Only bounded raw metadata crosses the SQLite boundary.  Parsing in Python
# avoids SQLite's JSON extraction producing invalid UTF-8 for escaped surrogates.
ROLE_META_SQL = "CASE WHEN typeof(meta)='text' AND length(CAST(meta AS BLOB))<=16384 THEN CAST(meta AS BLOB) END AS role_meta"
ROLE = re.compile(r'[a-z][a-z0-9_-]{0,30}', re.ASCII)

def projected_role(meta):
    if meta is None:
        return None
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate metadata key')
            result[key] = value
        return result
    def reject_constant(_value):
        raise ValueError('invalid JSON constant')
    try:
        data = json.loads(meta.decode('utf-8'), object_pairs_hook=unique_pairs, parse_constant=reject_constant)
        role = data.get('role') if isinstance(data, dict) else None
        return role if isinstance(role, str) and ROLE.fullmatch(role) and not _SENSITIVE.search(role) else None
    except (ValueError, UnicodeError, RecursionError):
        return None

def project_role(row):
    row['role'] = projected_role(row.pop('role_meta'))
    return row

UNITS = [('proctor-supervisor.service', Path('/var/lib/proctor/db/proctor.db')),
         ('swe-supervisor.service', Path('/var/lib/swe-pilot/db/swe.db'))]

def service_ledgers(units):
    """Only inspect supervisor PIDs vouched for by the local system manager.
    Match the open database, not worker command lines, secrets or network ports.
    """
    names=dict(units)
    try:
        res=subprocess.run(['/usr/bin/systemctl','show','--no-pager','-p','Id,MainPID,ActiveState,SubState',*names],
                           stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                           text=True,timeout=1.2,env={'PATH':'/usr/bin:/bin','LC_ALL':'C'})
    except (OSError,subprocess.TimeoutExpired):return {}
    found={}
    for block in res.stdout.strip().split('\n\n'):
        entry=dict(line.split('=',1) for line in block.splitlines() if '=' in line)
        unit=entry.get('Id','');pid=entry.get('MainPID','')
        if unit not in names or entry.get('ActiveState')!='active' or entry.get('SubState')!='running' or not pid.isdecimal() or int(pid)<1:continue
        db=None
        try:
            with os.scandir(f'/proc/{pid}/fd') as fds:
                for fd in islice(fds,2048):
                    try:path=Path(os.readlink(fd.path))
                    except OSError:continue
                    if path.is_absolute() and path.name==names[unit].name and path.parent.name=='db' and path.is_file():
                        db=path;break
        except OSError:pass
        found[unit]=(True,db)
    return found

def resolve_instance(units,services,override):
    candidates=[]
    for unit,default in units:
        running,opened=services.get(unit,(False,None));p=opened or default
        if override is not None and p.absolute()!=override.absolute():continue
        if p.is_file():candidates.append((0 if running and opened else 1 if running else 2,unit,p))
    if candidates:
        rank,unit,path=min(candidates,key=lambda v:v[0]);status=('running','unit-active','stored')[rank]
    elif override is not None and override.is_file():path,unit,status=override,None,'stored'
    else:return None,dict(unit=None,status='not-detected',key='none')
    st=path.stat();key=hashlib.sha256(f'{path.absolute()}:{st.st_dev}:{st.st_ino}'.encode()).hexdigest()[:20]
    return path,dict(unit=unit,status=status,key=key)

def discover():
    override=os.environ.get('PROCTOR_OFFICE_DB');root=os.environ.get('PROCTOR_STATE')
    return resolve_instance(UNITS,service_ledgers(UNITS),Path(override) if override else Path(root)/'db/proctor.db' if root else None)

def department(state, role):
    if state in ('preparing', 'publishing'):
        return 'Operations'
    if state == 'validating':
        return 'Verification'
    return 'Research' if role.lower() == 'research' else 'Engineering'

def snapshot(path):
    groups = {}
    with closing(sqlite3.connect(path.absolute().as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN')
        for group, states, invert, limit in [('active', ACTIVE, False, 96), ('waiting', WAITING, False, 24), ('recent', ACTIVE+WAITING, True, 18)]:
            marks = ','.join('?' for _ in states)
            sql = f"""SELECT id, project, substr(title,1,200) title, state, substr(step,1,80) step,
                       substr(model,1,100) model, harness, round, created_at,
                       {ROLE_META_SQL}
                       FROM jobs WHERE state {'NOT IN' if invert else 'IN'} ({marks})
                       ORDER BY coalesce(finished_at,started_at,created_at) DESC,id LIMIT ?"""
            rows = list(db.execute(sql, (*states,limit+1)))
            groups[group+'_more'] = len(rows)>limit
            desks = []
            for row in rows[:limit]:
                desk = project_role(dict(row))
                desk['role'] = desk['role'] or ''
                desk['department'] = department(desk['state'],desk['role'])
                desk['events'] = [dict(e) for e in db.execute('SELECT ts,substr(kind,1,48) kind FROM events WHERE job_id=? ORDER BY id DESC LIMIT 6',(desk['id'],))]
                desks.append(desk)
            groups[group] = desks
    return dict(groups, observed_at=time.time())

@router.get('/floor')
def floor(instance: str | None = None):
    try:
        path,current=discover()
        if instance is not None and instance != current['key']:
            raise HTTPException(409,'Instance changed; reopen the current floor.')
        if path is None:return dict(instance=current,active=[],recent=[],waiting=[],observed_at=time.time())
        return dict(snapshot(path),instance=current)
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, 'Cannot read the Proctor job database. Check its location, schema and read permissions.') from exc

# Return human-readable supervisor messages only. Never fetch the structured
# event payload, worker transcripts, environment, check output or bundles.
_SENSITIVE = re.compile(r'(?i)(?:-----BEGIN [^\n]*PRIVATE KEY|\b(?:bearer|basic)\s+[A-Za-z0-9_+/=.-]+|\b(?:[\w-]*(?:token|secret|password|api[_-]?key)|authorization|cookie)[\s\x22\x27]*[:=]|\b(?:sk-|gh[pousr]_|github_pat_|AKIA)[a-zA-Z0-9_-]{8,}|://[^\s/@]+:[^\s/@]+@)')

def clean_message(text):
    if _SENSITIVE.search(text):
        return '[Sensitive log message hidden]'
    return ''.join(c for c in text if c in '\n\t' or c.isprintable())[:1000] + ('…' if len(text)>1000 else '')

@router.get('/jobs/{job_id}')
def job_detail(job_id: str, instance: str | None = None, before: int | None = Query(None, gt=0, le=9223372036854775807)):
    if not re.fullmatch(r'[\w-]{1,96}',job_id, re.ASCII):
        raise HTTPException(404,'Unknown job')
    try:
        path,current=discover()
        if instance is not None and instance != current['key']:raise HTTPException(409,'Instance changed; reopen the job from the current floor.')
        if path is None:raise HTTPException(503,'No supervisor ledger found')
        with closing(sqlite3.connect(path.absolute().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA query_only=ON'); db.execute('PRAGMA trusted_schema=OFF'); db.execute('BEGIN')
            row=db.execute(f"""SELECT id,project,substr(title,1,180) title,substr(goal,1,1001) goal,substr(acceptance,1,8000) acceptance,
                   state,substr(step,1,80) step,substr(reason,1,1001) reason,substr(model,1,100) model,harness,round,
                   base_branch,base_commit,candidate_commit,cancel_requested,started_at,finished_at,created_at,
                   {ROLE_META_SQL} FROM jobs WHERE id=?""",(job_id,)).fetchone()
            if row is None: raise HTTPException(404,'Unknown job')
            sums='count(*) requests, sum(cost_usd) cost_usd, sum(input) input, sum(output) output, sum(cache_read) cache_read, sum(cache_write) cache_write'
            usage=dict(db.execute(f'SELECT {sums} FROM usage WHERE job_id=?',(job_id,)).fetchone())
            models=[dict(m) for m in db.execute(f"""SELECT substr(model,1,100) model, CASE WHEN path='/review' THEN 'review' ELSE 'worker' END lane,
                       {sums} FROM usage WHERE job_id=? GROUP BY model,lane ORDER BY max(id) DESC LIMIT 32""",(job_id,))]
            sql='SELECT id,ts,substr(kind,1,48) kind,substr(msg,1,1001) message FROM events WHERE job_id=?'
            params=(job_id,) if before is None else (job_id,before)
            events=[dict(e) for e in db.execute(sql+(' AND id<?' if before is not None else '')+' ORDER BY id DESC LIMIT 51',params)]
            older=events[49]['id'] if len(events)>50 else None
            events=events[:50]
            for e in events:e['message']=clean_message(e['message'])
            job=project_role(dict(row))
            for k in ('goal','reason','title'):job[k]=clean_message(job[k] or '')
            try:criteria=json.loads(job['acceptance'] or '[]')
            except ValueError:criteria=[]
            job['acceptance']=[clean_message(s) for s in criteria[:24] if isinstance(s,str)] if isinstance(criteria,list) else []
            checks=[dict(r) for r in db.execute('SELECT stage,name,status,required,exit_code,duration,commit_sha FROM checks WHERE job_id=? ORDER BY id DESC LIMIT 101',(job_id,))]
            attempts=[dict(r) for r in db.execute('SELECT seq,kind,round,status,exit_code,started_at,ended_at FROM attempts WHERE job_id=? ORDER BY seq DESC LIMIT 51',(job_id,))]
            return dict(job=job,usage=usage,models=models,events=events,older_before=older,checks=checks[:100],checks_more=len(checks)>100,attempts=attempts[:50],attempts_more=len(attempts)>50)
    except (sqlite3.Error,OSError) as exc:
        raise HTTPException(503,'Job log and usage ledger unavailable.') from exc

# Fixed local installations only. An archive can be inspected, never controlled.
LAYOUT = {'swe-supervisor.service': (Path('/etc/swe-pilot'), '/usr/local/bin/swe', 'swe'),
          'proctor-supervisor.service': (Path('/etc/proctor'), '/usr/local/bin/proctor', 'proctor')}
PROJECT = re.compile(r'[a-z0-9][a-z0-9-]{0,40}')
JOB = re.compile(r'j[0-9]{4}-[0-9a-f]{6}')

def installation(path, inst):
    unit = inst.get('unit')
    return LAYOUT.get(unit) if path is not None and dict(UNITS).get(unit) == path else None

def registry(layout):
    if not layout: return {}
    result = {}
    for file in sorted((layout[0]/'projects').glob('*/project.toml')):
        pid = file.parent.name
        if not PROJECT.fullmatch(pid) or file.is_symlink() or file.parent.is_symlink(): continue
        try:
            if file.stat().st_size > 256_000: continue
            with file.open('rb') as f: p = tomllib.load(f)
            if p.get('id') != pid: continue
            cfg = p.get('harness', {}); orch = p.get('orchestrator', {})
            result[pid] = dict(name=str(p.get('name') or pid)[:180], registered=True, enabled=bool(p.get('enabled',True)),
                branch=str(p.get('base_branch') or '')[:128], harness=cfg.get('default'), model=cfg.get('default_model'),
                task_model=orch.get('task_model'), orchestrated=bool(orch.get('enabled',False)), roles=sorted(p.get('roles',{}))[:80],
                checks=[str(c.get('name',''))[:80] for c in p.get('checks',[])[:80]])
        except (OSError, ValueError, AttributeError, TypeError): continue
    return result

def can_control(path, inst, layout):
    if not layout or inst['status'] != 'running' or not os.access(layout[1], os.X_OK): return False
    try:
        marker = (layout[0]/'desktop-actions.enabled').lstat(); owner=pwd.getpwnam(layout[2])
        return stat.S_ISREG(marker.st_mode) and marker.st_uid==0 and not (marker.st_mode & 0o022) and os.geteuid() in (0,owner.pw_uid)
    except (OSError,KeyError): return False

@contextmanager
def ledger(path):
    try:
        with closing(sqlite3.connect(path.absolute().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF');db.execute('BEGIN')
            yield db
    except sqlite3.Error as exc: raise HTTPException(503,'Supervisor ledger unavailable') from exc

def pinned(key):
    path,inst=discover()
    if key!=inst['key']:raise HTTPException(409,'Supervisor changed. Refresh before continuing.')
    if path is None:raise HTTPException(503,'No local supervisor ledger detected')
    return path,inst

# Registration paths are fixed by the server and opened component by component.
WORKFLOW_ID = re.compile(r'[a-z][a-z0-9_-]{0,31}', re.ASCII)

def trusted_workflow_stat(st):
    return st.st_uid == 0 and not st.st_mode & 0o022

def workflow_open(parent, name, directory=False):
    fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|(os.O_DIRECTORY if directory else 0),dir_fd=parent)
    st=os.fstat(fd)
    if not trusted_workflow_stat(st) or not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink==1):
        os.close(fd); raise ValueError('untrusted registration')
    return fd

def workflow_root(path):
    if not path.is_absolute(): raise ValueError('non-absolute path')
    fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY)
    try:
        if not trusted_workflow_stat(os.fstat(fd)): raise ValueError('untrusted root')
        for part in path.parts[1:]:
            nxt=workflow_open(fd,part,True); os.close(fd); fd=nxt
        return fd
    except BaseException:
        os.close(fd); raise

STORAGE_PROFILES = {
    'proctor-supervisor.service': (Path('/var/lib/proctor/db/proctor.db'), (Path('/etc/proctor'), '/usr/local/bin/proctor', 'proctor'), b'/opt/proctor/proctor/supervisor.py', b'PROCTOR'),
    'swe-supervisor.service': (Path('/var/lib/swe-pilot/db/swe.db'), (Path('/etc/swe-pilot'), '/usr/local/bin/swe', 'swe'), b'/opt/swe-pilot/swe_pilot/supervisor.py', b'SWE'),
}

def storage_runtime(path, inst, layout, config_ctime):
    """Verify a default service, its process, and the actual selected ledger."""
    unit=inst.get('unit'); profile=STORAGE_PROFILES.get(unit)
    if not profile or inst.get('status')!='running' or (path,layout)!=(profile[0],profile[1]): return False
    try:
        # A separate dashboard override must not silently select a mixed profile.
        override=os.environ.get('PROCTOR_OFFICE_DB'); state=os.environ.get('PROCTOR_STATE')
        if override and override!=str(path) or state and state!=str(path.parent.parent): return False
        def service():
            result=subprocess.run(['/usr/bin/systemctl','show','--no-pager','-p','Id,MainPID,ActiveState,SubState',unit],
                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=2,
                env={'PATH':'/usr/bin:/bin','LC_ALL':'C'})
            if result.returncode: raise ValueError('service unavailable')
            data={}
            for line in result.stdout.splitlines():
                if '=' not in line: raise ValueError('ambiguous service')
                key,value=line.split('=',1)
                if key in data: raise ValueError('ambiguous service')
                data[key]=value
            pid=data.get('MainPID','')
            if data.get('Id')!=unit or data.get('ActiveState')!='active' or data.get('SubState')!='running' or not pid.isdecimal() or int(pid)<1:
                raise ValueError('service inactive')
            return pid
        pid=service(); proc=Path('/proc')/pid
        def start_ticks(): return int((proc/'stat').read_text().rsplit(')',1)[1].split()[19])
        ticks=start_ticks()
        if proc.stat().st_uid!=pwd.getpwnam(layout[2]).pw_uid: return False
        if (proc/'cmdline').read_bytes().split(b'\0')!=[b'/usr/bin/python3',profile[2],b'']: return False
        env=(proc/'environ').read_bytes().split(b'\0')
        expected={profile[3]+b'_ETC':str(layout[0]).encode(),profile[3]+b'_STATE':str(path.parent.parent).encode()}
        observed={}
        for item in env:
            key,sep,value=item.partition(b'=')
            if sep and key in (b'PROCTOR_ETC',b'PROCTOR_STATE',b'SWE_ETC',b'SWE_STATE'):
                if key in observed: return False
                observed[key]=value
        # Both implementations use these paths when their variables are absent.
        for key,value in expected.items(): observed.setdefault(key,value)
        if observed!=expected: return False
        started=time.time()-float(Path('/proc/uptime').read_text().split()[0])+ticks/os.sysconf('SC_CLK_TCK')
        if config_ctime>=started-2: return False
        def identity(st): return (st.st_dev,st.st_ino,st.st_ctime_ns)
        if path.resolve(strict=True)!=path: return False
        selected=path.stat()
        if not stat.S_ISREG(selected.st_mode): return False
        found=False
        with os.scandir(proc/'fd') as fds:
            for index,fd in enumerate(fds):
                if index>=2048: return False
                if identity(os.stat(fd.path))==identity(selected): found=True
        if not found or identity(path.stat())!=identity(selected) or start_ticks()!=ticks or service()!=pid or start_ticks()!=ticks: return False
        return (pid,ticks,identity(selected))
    except (OSError,ValueError,KeyError,IndexError,RuntimeError,subprocess.SubprocessError): return False

@contextmanager
def storage_config_root(path):
    """Keep trusted directory handles open and include their change times."""
    if not path.is_absolute(): raise ValueError('non-absolute path')
    fds=[]
    try:
        fds.append(os.open('/',os.O_RDONLY|os.O_DIRECTORY))
        root_stat=os.fstat(fds[0])
        if not trusted_workflow_stat(root_stat): raise ValueError('untrusted root')
        for part in path.parts[1:]: fds.append(workflow_open(fds[-1],part,True))
        before=[os.fstat(fd) for fd in fds]
        yield fds[-1],before
        after=[os.fstat(fd) for fd in fds]
        if any((a.st_dev,a.st_ino,a.st_ctime_ns)!=(b.st_dev,b.st_ino,b.st_ctime_ns) for a,b in zip(before,after)):
            raise ValueError('settings directory changed')
        # Reopen from /: a previously opened directory can have been detached.
        reopened=[]
        try:
            reopened.append(os.open('/',os.O_RDONLY|os.O_DIRECTORY))
            if not trusted_workflow_stat(os.fstat(reopened[0])): raise ValueError('untrusted root')
            for part in path.parts[1:]: reopened.append(workflow_open(reopened[-1],part,True))
            for old,fd in zip(after,reopened):
                current=os.fstat(fd)
                if (old.st_dev,old.st_ino,old.st_ctime_ns)!=(current.st_dev,current.st_ino,current.st_ctime_ns):
                    raise ValueError('settings directory replaced')
        finally:
            for fd in reversed(reopened): os.close(fd)
    finally:
        for fd in reversed(fds): os.close(fd)

def storage_threshold(layout, path, inst):
    import math
    with storage_config_root(layout[0]) as (root, ancestors), closing_fd(workflow_open(root,'settings.toml')) as fd:
        before=os.fstat(fd)
        if before.st_size>256000: raise ValueError('settings too large')
        chunks=[]; remaining=256001
        while remaining:
            chunk=os.read(fd,min(65536,remaining))
            if not chunk: break
            chunks.append(chunk); remaining-=len(chunk)
        raw=b''.join(chunks); after=os.fstat(fd)
        if len(raw)>256000 or (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
            raise ValueError('settings changed')
        text=raw.decode('utf-8')
        value=tomllib.loads(text)['runner']['min_free_disk_gb']
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or value>2**40:
            raise ValueError('invalid threshold')
        config_ctime=max(after.st_ctime,ancestors[-1].st_ctime)
        runtime=storage_runtime(path,inst,layout,config_ctime)
        if not runtime: raise ValueError('runtime unverified')
        def signature(st): return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
        with closing_fd(workflow_open(root,'settings.toml')) as check:
            if signature(after)!=signature(os.fstat(fd)) or signature(after)!=signature(os.fstat(check)):
                raise ValueError('settings replaced or changed')
        return value*2**30, runtime, config_ctime, text


def storage_ledger_trusted(path, layout):
    """Require trusted ancestors and pre-existing WAL sidecars; never create one."""
    try:
        uid=pwd.getpwnam(layout[2]).pw_uid
        gid=grp.getgrnam(layout[2]).gr_gid
        # A writable service group is trusted only in its verified default
        # state tree, never in arbitrary ancestors or another instance.
        profile=next((p for p in STORAGE_PROFILES.values() if (path,layout)==(p[0],p[1])),None)
        if profile is None: return False
        if not path.is_absolute(): return False
        current=Path('/')
        for part in path.parts[1:-1]:
            current=current/part
            st=current.lstat()
            group_ok=current in (path.parent.parent,path.parent) and st.st_gid==gid
            if (not stat.S_ISDIR(st.st_mode) or st.st_uid not in (0,uid) or
                st.st_mode & 0o002 or (st.st_mode & 0o020 and not group_ok)):
                return False
        for item in (path, Path(str(path)+'-wal'), Path(str(path)+'-shm')):
            st=item.lstat()
            if (not stat.S_ISREG(st.st_mode) or st.st_uid not in (0,uid) or st.st_mode & 0o002 or
                (st.st_mode & 0o020 and st.st_gid!=gid) or st.st_nlink!=1):
                return False
        return True
    except (OSError,KeyError): return False


def storage_reserved(path, inst, layout, settings_text):
    """A bounded WAL-aware snapshot of the supported, unreleased v1 claims.

    Any release table is intentionally unsupported: its proofs require the
    producer's full verifier, not just subtracting asserted released rows.
    """
    try:
        if inst.get('unit')!='proctor-supervisor.service': return None
        profile=STORAGE_PROFILES.get('proctor-supervisor.service')
        if not profile or (path,layout)!=(profile[0],profile[1]): return None
        raw=tomllib.loads(settings_text).get('workflow_disk_capacity')
        allowed={'enabled','isolated_lab','start_gib','floor_gib','worker_gib','validation_gib','integration_gib'}
        if not isinstance(raw,dict) or set(raw)-allowed or raw.get('enabled') is not True or raw.get('isolated_lab') is not True: return None
        values={k:raw.get(k,default) for k,default in (('start_gib',25),('floor_gib',10),('worker_gib',None),('validation_gib',None),('integration_gib',None))}
        if any(type(v) is not int or not 0<v<=1048576 for v in values.values()): return None
        if values['floor_gib']<10 or values['start_gib']<25 or values['start_gib']<values['floor_gib']: return None
        if not storage_ledger_trusted(path,layout): return None
        # The producer measures STATE and requires the shared ledger on that
        # same device. Recheck both identities after the snapshot as well.
        def device_identity():
            state_stat=os.stat(path.parent.parent)
            ledger_stat=os.stat(path)
            if state_stat.st_dev!=ledger_stat.st_dev: raise ValueError('split capacity filesystem')
            return (state_stat.st_dev,state_stat.st_ino,ledger_stat.st_dev,ledger_stat.st_ino)
        devices=device_identity()
        expected_policy=json.dumps(values,sort_keys=True,separators=(',',':'))
        amount=(values['worker_gib']+values['validation_gib']+values['integration_gib'])*2**30
        schemas={
            'workflow_disk_policy':'CREATE TABLE workflow_disk_policy (id INTEGER PRIMARY KEY CHECK (id=1), policy TEXT NOT NULL)',
            'workflow_disk_claims':'CREATE TABLE workflow_disk_claims (project TEXT NOT NULL, key TEXT NOT NULL, nonce TEXT NOT NULL, job TEXT NOT NULL UNIQUE, bytes INTEGER NOT NULL CHECK (bytes > 0), PRIMARY KEY(project,key))',
        }

        def unique(pairs):
            result={}
            for key,value in pairs:
                if key in result: raise ValueError('duplicate metadata key')
                result[key]=value
            return result
        with closing(sqlite3.connect(path.absolute().as_uri()+'?mode=ro',uri=True,timeout=0.25,isolation_level=None)) as db:
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,1048576)
            db.execute('PRAGMA query_only=ON'); db.execute('PRAGMA trusted_schema=OFF')
            deadline=time.monotonic()+0.5
            db.set_progress_handler(lambda: int(time.monotonic()>deadline),1000)
            db.execute('BEGIN')
            if any(db.execute('PRAGMA '+key).fetchone()[0] for key in ('user_version','application_id')): return None
            if db.execute("SELECT 1 FROM sqlite_schema WHERE type='trigger' OR name='workflow_disk_releases' COLLATE NOCASE LIMIT 1").fetchone(): return None
            for name,ddl in schemas.items():
                row=db.execute("SELECT type,CASE WHEN length(sql)<=4096 THEN sql END FROM sqlite_schema WHERE name=?",(name,)).fetchone()
                # Only accept the producer's stored DDL. Whitespace removal
                # can merge a declared type with a following constraint.
                if row!=('table',ddl): return None
            job_schema=db.execute("SELECT type FROM sqlite_schema WHERE name='jobs'").fetchone()
            if not job_schema or job_schema[0]!='table': return None
            rows=db.execute("SELECT id,CASE WHEN typeof(policy)='text' AND length(CAST(policy AS BLOB))<=4096 THEN policy END FROM workflow_disk_policy LIMIT 2").fetchall()
            if rows!=[(1,expected_policy)]: return None
            def bounded(column):
                return (f"CASE WHEN typeof({column})='text' AND length(CAST({column} AS BLOB))<=256 "
                        f"AND instr(CAST({column} AS BLOB),x'00')=0 THEN {column} END")
            claims=db.execute('SELECT '+','.join(map(bounded,('project','key','nonce','job')))+",CASE WHEN typeof(bytes)='integer' THEN bytes END FROM workflow_disk_claims LIMIT 4097")
            by_job={}; keys=set()
            count=0
            for project,key,nonce,job,size in claims:
                count+=1
                if count>4096: return None
                if (any(not isinstance(v,str) or not 0<len(v)<=256 for v in (project,key,nonce,job))
                    or type(size) is not int or size!=amount or job in by_job or (project,key) in keys): return None
                by_job[job]=(project,key,nonce); keys.add((project,key))
            if not count: return None
            jobs=db.execute('SELECT '+','.join(map(bounded,('id','project','idem_key')))+
                ",typeof(idem_key),CASE WHEN typeof(meta)='text' AND length(CAST(meta AS BLOB))<=16384 THEN CAST(meta AS BLOB) END FROM jobs LIMIT 4097")
            seen=set()
            for index,(job,project,key,key_type,meta) in enumerate(jobs):
                if index>=4096: return None
                if not isinstance(job,str) or not 0<len(job)<=256 or job in seen or meta is None: return None
                if not isinstance(project,str) or not 0<len(project)<=256 or (key_type!='null' and not isinstance(key,str)): return None
                seen.add(job)
                data=json.loads(meta.decode('utf-8'),object_pairs_hook=unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('constant')))
                if not isinstance(data,dict): return None
                claim=by_job.pop(job,None)
                if claim is not None:
                    if data.get('origin')!='orchestrator' or claim!=(project,key,data.get('workflow_reservation')): return None
                elif (project,key) in keys: return None
                elif (isinstance(key,str) and key.startswith('workflow-')) or 'workflow_reservation' in data: return None
            if by_job or amount*count>2**63-1 or not storage_ledger_trusted(path,layout) or device_identity()!=devices: return None
            return amount*count
    except (OSError,sqlite3.Error,ValueError,TypeError,KeyError,UnicodeError,OverflowError,RecursionError):
        return None

def storage_native_authenticated(request):
    """Return the bound native identity, or False when it cannot be verified."""
    try:
        grant=getattr(request.state,'native_http_principal',None)
        if type(grant) is not dict or not all(
            isinstance(grant.get(k),str) and grant[k].strip()
            for k in ('subject','profile_id','instance_id')
        ): return False
        if (grant.get('purpose')!='native-http' or grant.get('scope')!='profile' or
            type(grant.get('capabilities')) is not frozenset or
            grant['capabilities']!=frozenset({'http:owner'})):
            return False
        # The gateway binds get_hermes_home() to the redeemed profile for the
        # request. Use its registry's key semantics, not a Proctor instance key.
        from hermes_constants import get_hermes_home, hermes_home_key
        profile=grant['profile_id']
        home=get_hermes_home()
        if (not Path(profile).is_absolute() or not isinstance(home,(str,Path)) or
            not str(home).strip() or not Path(home).is_absolute()):
            return False
        key=hermes_home_key(profile)
        if not isinstance(key,str) or not key.strip() or key!=hermes_home_key(home):
            return False
        runner=getattr(request.app.state,'gateway_runner',None)
        descriptor=getattr(runner,'session_runtime_descriptor',None)
        if type(descriptor) is not dict or descriptor.get('state')!='ready' or descriptor.get('instance_id')!=grant['instance_id']:
            return False
        served=descriptor.get('served_profiles')
        if type(served) is not list or not all(
            type(entry) is dict and set(entry)=={'profile_id','home'} and
            isinstance(entry['profile_id'],str) and entry['profile_id'].strip() and
            Path(entry['profile_id']).is_absolute() and
            entry['home']==entry['profile_id'] for entry in served
        ): return False
        if served.count({'profile_id':profile,'home':profile})!=1: return False
        return (grant['subject'],profile,grant['instance_id'])
    except Exception:
        # Missing Hermes, a malformed runtime or a changing descriptor cannot
        # establish authentication. No credentials are handled here.
        return False

@router.get('/storage')
def storage(request: Request, response: Response, instance: str):
    session=getattr(request.state,'session',None)
    native=session is None and storage_native_authenticated(request)
    if not native and not all(isinstance(v,str) and v.strip() for v in
                              (getattr(session,'user_id',None),getattr(session,'provider',None))):
        raise HTTPException(401,'Authentication required.',headers={'Cache-Control':'no-store'})
    response.headers['Cache-Control']='no-store'
    try:
        path,inst=pinned(instance); layout=installation(path,inst)
        if not layout or inst.get('status')!='running':
            raise HTTPException(409,'The selected running supervisor is unavailable.')
        available=None; threshold=None; runtime=None; config_ctime=None; settings_text=None; reserved=None
        try:
            threshold,runtime,config_ctime,settings_text=storage_threshold(layout,path,inst)
            state=path.parent.parent
            fs=os.statvfs(state)
            if (type(fs.f_bavail) is not int or type(fs.f_bfree) is not int or type(fs.f_blocks) is not int or
                not 0<=fs.f_bavail<=fs.f_bfree<=fs.f_blocks or
                type(fs.f_frsize) is not int or fs.f_frsize<=0 or
                fs.f_bavail*fs.f_frsize>2**63-1): raise ValueError('invalid disk statistics')
            available=fs.f_bavail*fs.f_frsize
            reserved=storage_reserved(path,inst,layout,settings_text)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,UnicodeError,OverflowError): pass
        current_path,current=pinned(instance)
        if current_path!=path or current.get('status')!='running' or current.get('unit')!=inst.get('unit') or installation(current_path,current)!=layout:
            raise HTTPException(409,'Supervisor changed. Refresh before continuing.')
        if runtime:
            try: confirmed=storage_threshold(layout,current_path,current)
            except (OSError,ValueError,TypeError,KeyError,UnicodeError,OverflowError):
                raise HTTPException(409,'Supervisor or settings changed. Refresh before continuing.')
            if confirmed!=(threshold,runtime,config_ctime,settings_text):
                raise HTTPException(409,'Supervisor or settings changed. Refresh before continuing.')
        if native and storage_native_authenticated(request)!=native:
            raise HTTPException(401,'Authentication required.')
        status='unknown' if available is None or threshold is None else 'low' if available/2**30 < threshold/2**30 else 'ok'
        reason={'unknown':'Storage capacity or the running supervisor threshold could not be verified.',
                'low':'Available capacity is below the supervisor threshold.',
                'ok':'Available capacity meets the supervisor threshold.'}[status]
        return dict(instance=inst['key'],observed_at=time.time(),status=status,reason=reason,available_bytes=available,
                    threshold_bytes=threshold,reserved_bytes=reserved,preview_eligible_bytes=None,last_recovered_bytes=None)
    except HTTPException as exc:
        exc.headers=dict(exc.headers or {}, **{'Cache-Control':'no-store'})
        raise
    except OSError as exc:
        raise HTTPException(503,'Storage inspection unavailable.',headers={'Cache-Control':'no-store'}) from exc

def workflow_entries(fd,limit):
    with os.scandir(fd) as entries: names=[e.name for e in islice(entries,limit+1)]
    if len(names)>limit: raise ValueError('registration limit')
    return sorted(names)

def workflow_package_trusted(root, started):
    # Python may import cached bytecode or nested package modules as well as .py.
    # Do not mix code installed after this supervisor started with its old memory.
    if os.fstat(root).st_ctime >= started-2: raise ValueError('package newer than supervisor')
    remaining=[1024]
    def visit(fd,depth):
        if depth>8: raise ValueError('package nesting limit')
        for name in workflow_entries(fd,remaining[0]):
            remaining[0]-=1
            st=os.stat(name,dir_fd=fd,follow_symlinks=False)
            if st.st_ctime >= started-2: raise ValueError('package newer than supervisor')
            if stat.S_ISDIR(st.st_mode):
                with closing_fd(workflow_open(fd,name,True)) as child: visit(child,depth+1)
            elif stat.S_ISREG(st.st_mode):
                with closing_fd(workflow_open(fd,name)): pass
            else: raise ValueError('untrusted package entry')
    visit(root,0)

def workflow_runtime(path,inst,layout):
    # The documented unit runs this installed source tree directly. Only use
    # the CLI module from that same tree, never a separately upgraded wrapper.
    if not layout or inst.get('unit')!='proctor-supervisor.service' or inst.get('status')!='running' or path!=Path('/var/lib/proctor/db/proctor.db') or layout[0]!=Path('/etc/proctor'): return False
    try:
        r=subprocess.run(['/usr/bin/systemctl','show','--no-pager','-p','MainPID','proctor-supervisor.service'],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=2,env={'PATH':'/usr/bin:/bin','LC_ALL':'C'})
        pid=r.stdout.strip().removeprefix('MainPID=')
        if r.returncode or not pid.isdecimal() or int(pid)<1: return False
        if os.stat(f'/proc/{pid}').st_uid!=pwd.getpwnam('proctor').pw_uid: return False
        if Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')[:2]!=[b'/usr/bin/python3',b'/opt/proctor/proctor/supervisor.py']: return False
        stat_text=Path(f'/proc/{pid}/stat').read_text()
        ticks=int(stat_text.rsplit(')',1)[1].split()[19])
        started=time.time()-float(Path('/proc/uptime').read_text().split()[0])+ticks/os.sysconf('SC_CLK_TCK')
        env=Path(f'/proc/{pid}/environ').read_bytes().split(b'\0')
        for key,default in ((b'PROCTOR_ETC=',b'/etc/proctor'),(b'PROCTOR_STATE=',b'/var/lib/proctor')):
            values=[v[len(key):] for v in env if v.startswith(key)]
            if len(values)>1 or values and values[0]!=default: return False
        with closing_fd(workflow_root(Path('/opt/proctor/proctor'))) as package:
            names=workflow_entries(package,512)
            if not {'supervisor.py','cli.py','workflow.py'}.issubset(names): return False
            workflow_package_trusted(package,started)
        # Feature detection happens as the service user and does not open a DB.
        return b'status' in workflow_command(layout,['workflow','--help'],())
    except (OSError,ValueError,KeyError,IndexError,subprocess.SubprocessError): return False

def workflow_command(layout,args,fds):
    import selectors
    acct=pwd.getpwnam(layout[2]); drop=os.geteuid()==0
    if not drop and os.geteuid()!=acct.pw_uid: raise ValueError('cannot run as service user')
    script="import sys; sys.path.insert(0, '/opt/proctor'); from proctor.cli import main; main()"
    proc=subprocess.Popen(['/usr/bin/python3','-I','-c',script,*args],cwd='/',stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,pass_fds=fds,start_new_session=True,env={'HOME':acct.pw_dir,'USER':acct.pw_name,'PATH':'/usr/bin:/bin','LC_ALL':'C.UTF-8'},user=acct.pw_uid if drop else None,group=acct.pw_gid if drop else None,extra_groups=[] if drop else None)
    data=bytearray(); deadline=time.monotonic()+8
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout,selectors.EVENT_READ)
            while True:
                remaining=deadline-time.monotonic()
                if remaining<=0 or not selector.select(remaining): raise ValueError('inspection timed out')
                chunk=os.read(proc.stdout.fileno(),65536)
                if not chunk: break
                data.extend(chunk)
                if len(data)>262144: raise ValueError('inspection output too large')
        if proc.wait(timeout=max(0.01,deadline-time.monotonic())): raise ValueError('inspection failed')
        return bytes(data)
    finally:
        import signal
        try: os.killpg(proc.pid,signal.SIGKILL)
        except ProcessLookupError: pass
        proc.wait()
        proc.stdout.close()

def workflow_status(fd,layout):
    return workflow_command(layout,['--json','workflow','status',f'/proc/self/fd/{fd}'],(fd,))

def workflow_skill_identity(identity,definition,nodes):
    """Validate the CLI advisory report and expose only its public contract."""
    if not isinstance(identity,dict): raise ValueError('invalid skill identity')
    pin=definition.get('skill_manifest_sha256')
    sha=lambda value:isinstance(value,str) and re.fullmatch(r'[0-9a-f]{64}',value,re.ASCII) is not None
    if ('skill_manifest_sha256' in definition and not sha(pin)) or identity.get('declared_sha256')!=pin or 'declared_sha256' not in identity:
        raise ValueError('invalid skill pin')
    if not all(k in identity for k in ('checkout','comparison','job_metadata')): raise ValueError('incomplete skill identity')
    checkout=identity['checkout']
    if checkout is not None:
        if not isinstance(checkout,dict): raise ValueError('invalid skill checkout')
        version=checkout.get('version'); checkout_digest=checkout.get('manifest_sha256')
        if not isinstance(version,str) or len(version)>64 or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',version,re.ASCII) or not sha(checkout_digest):
            raise ValueError('invalid skill checkout')
        checkout=dict(version=version,manifest_sha256=checkout_digest)
    expected=('unpinned' if pin is None else 'unverifiable' if checkout is None else
              'match' if checkout['manifest_sha256']==pin else 'drift')
    if identity['comparison']!=expected: raise ValueError('invalid skill comparison')
    original=definition.get('nodes')
    if not isinstance(original,list) or len(original)!=len(nodes): raise ValueError('invalid definition nodes')
    by_id={}
    for node in original:
        if not isinstance(node,dict) or not isinstance(node.get('id'),str) or node['id'] in by_id: raise ValueError('invalid definition nodes')
        by_id[node['id']]=node
    metadata=identity['job_metadata']
    if not isinstance(metadata,dict) or set(metadata)!=set(by_id): raise ValueError('invalid skill metadata')
    for node in nodes:
        source=by_id.get(node['id'])
        if source is None or node['role']!=source.get('role') or node['depends_on']!=source.get('depends_on'): raise ValueError('node mismatch')
        status=metadata[node['id']]; eligibility=node['eligibility']; job_id=node['job_id']
        if (eligibility=='submitted') != (job_id is not None): raise ValueError('job mismatch')
        allowed=('not_applicable',) if pin is None else (('match','mismatch','unverifiable') if eligibility=='submitted' else ('unverifiable',) if eligibility=='ambiguous' else ('not_submitted',))
        if status not in allowed: raise ValueError('invalid skill metadata status')
    return dict(declared_sha256=pin,checkout=checkout,comparison=expected,job_metadata={node['id']:metadata[node['id']] for node in nodes})

def workflow_item(project,ident,fd,layout):
    raw=os.read(fd,131073)
    if len(raw)>131072: raise ValueError('definition too large')
    def unique(pairs):
        out={}
        for k,v in pairs:
            if k in out: raise ValueError('duplicate JSON key')
            out[k]=v
        return out
    definition=json.loads(raw,object_pairs_hook=unique)
    digest=hashlib.sha256(json.dumps(definition,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()).hexdigest()
    os.lseek(fd,0,os.SEEK_SET)
    data=json.loads(workflow_status(fd,layout),object_pairs_hook=unique)
    if not isinstance(data,dict) or data.get('project')!=project or data.get('definition_sha256')!=digest: raise ValueError('inspection mismatch')
    entries=data.get('nodes')
    if not isinstance(entries,list) or not 1<=len(entries)<=32: raise ValueError('invalid nodes')
    nodes=[]; seen=set()
    for n in entries:
        if not isinstance(n,dict): raise ValueError('invalid node')
        ident_node=n.get('id'); role=n.get('role'); deps=n.get('depends_on'); eligibility=n.get('eligibility'); job=n.get('job')
        valid_eligibility=('eligible','blocked','submitted','ambiguous') if 'skill_identity' in data else ('eligible','blocked','submitted')
        if not isinstance(ident_node,str) or not WORKFLOW_ID.fullmatch(ident_node) or ident_node in seen or not isinstance(role,str) or not WORKFLOW_ID.fullmatch(role) or not isinstance(deps,list) or len(deps)>32 or any(not isinstance(d,str) or not WORKFLOW_ID.fullmatch(d) for d in deps) or eligibility not in valid_eligibility: raise ValueError('invalid node')
        seen.add(ident_node); job_id=job.get('id') if isinstance(job,dict) else None
        if 'skill_identity' in data and ((eligibility=='submitted' and (not isinstance(job,dict) or job_id is None)) or (eligibility!='submitted' and job is not None)):
            raise ValueError('invalid node job')
        if job_id is not None and (not isinstance(job_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,96}',job_id,re.ASCII)): raise ValueError('invalid job')
        reason=n.get('reason')
        if reason is not None and not isinstance(reason,str): raise ValueError('invalid reason')
        nodes.append(dict(id=ident_node,role=role,depends_on=deps,eligibility=eligibility,reason=clean_message(reason[:500]) if reason else None,job_id=job_id))
    item=dict(project=project,id=ident,title=ident,definition_sha256=digest,nodes=nodes)
    if 'skill_identity' in data: item['skill_identity']=workflow_skill_identity(data['skill_identity'],definition,nodes)
    return item

@router.get('/workflows')
def workflows(instance: str):
    path,inst=pinned(instance); layout=installation(path,inst)
    if (path == Path('/var/lib/swe-pilot/db/swe.db') and inst.get('unit') == 'swe-supervisor.service'
            and inst.get('status') == 'running' and layout and layout[0] == Path('/etc/swe-pilot')):
        result=legacy_workflows.inspect_registered()
        pinned(instance)
        return result
    if not workflow_runtime(path,inst,layout):
        return dict(supported=False,reason='Cannot verify the active supervisor and its matching workflow CLI.',workflows=[],can_advance=False)
    items=[]; attempts=0
    try:
        with closing_fd(workflow_root(layout[0]/'projects')) as root:
            for project in workflow_entries(root,128):
                if not PROJECT.fullmatch(project): continue
                try:
                    with closing_fd(workflow_open(root,project,True)) as p:
                        with closing_fd(workflow_open(p,'project.toml')) as config:
                            cfg=os.read(config,256001)
                            if len(cfg)>256000 or tomllib.loads(cfg.decode()).get('id')!=project: continue
                        try: directory=workflow_open(p,'workflows',True)
                        except FileNotFoundError: continue
                        with closing_fd(directory) as d:
                            for name in workflow_entries(d,32):
                                if not name.endswith('.json') or not WORKFLOW_ID.fullmatch(name[:-5]): continue
                                attempts+=1
                                if attempts>16: raise OverflowError('workflow limit')
                                try:
                                    with closing_fd(workflow_open(d,name)) as fd: item=workflow_item(project,name[:-5],fd,layout)
                                except (OSError,ValueError,TypeError,KeyError,UnicodeError,RecursionError,subprocess.SubprocessError): continue
                                items.append(item)
                                if len(items)>16 or sum(len(i['nodes']) for i in items)>128: raise OverflowError('workflow limit')
                except (OSError,ValueError,UnicodeError): continue
        pinned(instance)
        return dict(supported=True,reason='Dependency eligibility only; admission is disabled because immutable CLI admission cannot be proven.',workflows=items,can_advance=False)
    except (OSError,ValueError,UnicodeError,OverflowError):
        return dict(supported=False,reason='Workflow registration directory unavailable or exceeds limits.',workflows=[],can_advance=False)

@router.get('/console')
def console():
    path,inst=discover(); layout=installation(path,inst); reg=registry(layout); states={}; projects={}
    def project(pid):
        return projects.setdefault(pid, dict(id=pid,name=pid,registered=False,total=0,states={},requests=0,cost_usd=None) | reg.get(pid,{}))
    for pid in reg: project(pid)
    if path:
        with ledger(path) as db:
            for pid,state,n in db.execute('SELECT project,state,count(*) FROM jobs GROUP BY project,state'):
                p=project(pid);p['total']+=n;p['states'][state]=n;states[state]=states.get(state,0)+n
            for pid,n,cost in db.execute('SELECT j.project,count(*),sum(u.cost_usd) FROM usage u JOIN jobs j ON j.id=u.job_id GROUP BY j.project'):
                p=project(pid);p['requests']=n;p['cost_usd']=cost
    controls=can_control(path,inst,layout)
    return dict(instance=inst,ticket=action_ticket(inst) if controls else None,projects=sorted(projects.values(),key=lambda p:p['id']), states=states, controls=controls, observed_at=time.time())

@router.get('/runs')
def runs(instance:str,project:str=Query('',max_length=96),state:str=Query('',max_length=64),q:str=Query('',max_length=120),before:int|None=Query(None,gt=0,le=9223372036854775807)):
    path,_=pinned(instance); where=[];args=[]
    for field,value in [('project',project),('state',state)]:
        if value: where.append(field+'=?');args.append(value)
    if q: where.append('(instr(lower(title),lower(?))>0 OR instr(id,?)>0)');args.extend([q,q])
    if before is not None:where.append('rowid<?');args.append(before)
    sql=f"""SELECT rowid cursor,id,project,substr(title,1,180) title,state,harness,model,created_at,cancel_requested,
           CASE WHEN typeof(round)='integer' AND round BETWEEN 0 AND 2147483647 THEN round END round,
           {ROLE_META_SQL} FROM jobs"""
    with ledger(path) as db:
        rows=[project_role(dict(r)) for r in db.execute(sql+(' WHERE '+' AND '.join(where) if where else '')+' ORDER BY rowid DESC LIMIT 41',args)]
    return dict(rows=rows[:40],next=rows[39]['cursor'] if len(rows)>40 else None)

# Browser clients must have read the authenticated view before an action. Neither
# the browser nor a job gets to choose an executable, state path, uid or provider.
_SECRET=secrets.token_bytes(32)
def action_ticket(inst):
    import hmac
    return hmac.new(_SECRET,inst['key'].encode(),'sha256').hexdigest()

class Action(BaseModel):
    model_config=ConfigDict(extra='forbid')
    project:str=Field(pattern=r'^[a-z0-9][a-z0-9-]{0,40}$')
    instance:str=Field(min_length=1,max_length=64)
    ticket:str=Field(default='', max_length=128)

class Submit(Action):
    title:str=Field(min_length=1,max_length=120)
    goal:str=Field(min_length=15,max_length=4000)
    accept:list[str]=Field(min_length=1,max_length=12)
    key:str=Field(pattern=r'^[a-f0-9-]{36}$')
    role:str=Field(default='',max_length=64)

class Cancel(Action):
    job:str=Field(pattern=r'^j[0-9]{4}-[0-9a-f]{6}$')

def authorize(action,request):
    path,inst=pinned(action.instance);layout=installation(path,inst)
    if not can_control(path,inst,layout):raise HTTPException(403,'This supervisor is in inspection mode.')
    if request.headers.get('content-type','').split(';')[0].strip().lower()!='application/json' or not secrets.compare_digest(action.ticket.encode(),action_ticket(inst).encode()):
        raise HTTPException(403,'Refresh the console and confirm again.')
    return path,layout

def run_cli(layout,argv):
    acct=pwd.getpwnam(layout[2]); drop=os.geteuid()==0
    try:
        result=subprocess.run([layout[1],*argv],cwd='/',stdin=subprocess.DEVNULL,capture_output=True,text=True,
            timeout=20,env={'HOME':acct.pw_dir,'USER':acct.pw_name,'PATH':'/usr/local/bin:/usr/bin:/bin','LC_ALL':'C.UTF-8','PYTHONNOUSERSITE':'1'},user=acct.pw_uid if drop else None,group=acct.pw_gid if drop else None,extra_groups=[] if drop else None)
    except (OSError,subprocess.TimeoutExpired) as e:raise HTTPException(503,'Command outcome not confirmed. Refresh before retrying.') from e
    if result.returncode:raise HTTPException(409,'Proctor refused the action. Check project policy, capacity and job status.')
    return result.stdout

@router.post('/actions/submit')
def submit(action:Submit,request:Request):
    path,layout=authorize(action,request); project=registry(layout).get(action.project)
    if not project or not project['enabled']:raise HTTPException(409,'Project is no longer enabled.')
    title,goal=action.title.strip(),action.goal.strip();accept=[s.strip() for s in action.accept]
    if not title or len(goal)<15 or any(not s or len(s)>1000 for s in accept) or sum(map(len,accept))<10 or any('\x00' in s for s in (title,goal,*accept)):
        raise HTTPException(422,'Provide a title, a scoped goal and concrete acceptance criteria.')
    if action.role and action.role not in project['roles']:raise HTTPException(422,'Unknown project role')
    opts=['--title='+title]+['--accept='+s for s in accept]+(['--role='+action.role] if action.role else [])
    if project['orchestrated']:args=['--json','orch','submit',action.project,'--goal='+goal,*opts]
    else:args=['--json','submit',*opts,'--key=desktop-'+action.key,'--',action.project,goal]
    output=run_cli(layout,args)
    try:jid=json.loads(output)['id']
    except (KeyError,ValueError,TypeError):raise HTTPException(503,'Submission outcome unknown; refresh the run list.')
    if not isinstance(jid,str) or not JOB.fullmatch(jid):raise HTTPException(503,'Invalid CLI receipt; refresh the run list.')
    path,_=pinned(action.instance)
    with ledger(path) as db: row=db.execute('SELECT id,state FROM jobs WHERE id=? AND project=?',(jid,action.project)).fetchone()
    if not row:raise HTTPException(503,'Cannot confirm the submitted run in this ledger.')
    return dict(row)

@router.post('/actions/cancel')
def cancel(action:Cancel,request:Request):
    path,layout=authorize(action,request)
    with ledger(path) as db:row=db.execute('SELECT state,cancel_requested FROM jobs WHERE id=? AND project=?',(action.job,action.project)).fetchone()
    if not row or row['state'] not in ACTIVE+WAITING:raise HTTPException(409,'Run is no longer active or queued in this project.')
    if not row['cancel_requested']:run_cli(layout,['cancel',action.job])
    path,_=pinned(action.instance)
    with ledger(path) as db:row=db.execute('SELECT id,state,cancel_requested FROM jobs WHERE id=? AND project=?',(action.job,action.project)).fetchone()
    if not row or not (row['cancel_requested'] or row['state']=='cancelled'):raise HTTPException(503,'Cancellation request not confirmed.')
    return dict(row)

# The existing owner-card service is the source of durable receipts. Only its
# default-profile, same-ledger installation is supported; never cross profiles.
def approval_paths(path, inst):
    from hermes_constants import get_hermes_home
    layout=installation(path,inst); home=Path(get_hermes_home())
    if not layout or inst.get('unit')!='swe-supervisor.service' or home!=Path(pwd.getpwuid(0).pw_dir)/'.hermes':
        raise HTTPException(503,'No owner approval integration for this ledger/profile.')
    cards=home/'plugin-data/swe-discord-approvals/approvals.db'
    cfg=layout[0]/'discord-approvals.json'
    try: settings=json.loads(cfg.read_text())
    except (OSError,ValueError): raise HTTPException(503,'Approval integration unavailable.')
    if Path(settings.get('state_dir','/var/lib/swe-pilot'))/'db/swe.db'!=path or Path(settings.get('hermes_home',home))!=home or Path(settings.get('data_dir') or cards.parent)!=cards.parent or not cards.is_file():
        raise HTTPException(503,'Approval store does not match this installation.')
    return cards,layout[0]

def owner_access(request, etc, inst):
    session=getattr(request.state,'session',None)
    if inst.get('status')!='running' or getattr(session,'provider',None)!='basic': return False
    try:
        with os.fdopen(os.open(etc/'desktop-approval-owner',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
            st=os.fstat(f.fileno()); owner=f.read(257) if stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 else b''
        return 0<len(owner)<=256 and bool(owner.strip()) and secrets.compare_digest(owner.strip(),session.user_id.encode())
    except (OSError,AttributeError): return False

@router.get('/approvals')
def approvals(request:Request,instance:str,group:str=Query('pending',pattern='^(pending|approved|other)$'),before:int|None=Query(None,gt=0)):
    path,inst=pinned(instance); cards,etc=approval_paths(path,inst); owner=owner_access(request,etc,inst)
    bucket="CASE WHEN c.state='open' AND r.action IS NULL THEN 'pending' WHEN c.state='consumed' AND r.action='approve' THEN 'approved' ELSE 'other' END"
    with ledger(cards) as db:
        totals=dict(db.execute('SELECT '+bucket+' AS bucket,count(*) FROM cards c LEFT JOIN receipts r USING(card_id) GROUP BY bucket'))
        sql='SELECT c.rowid AS cursor,c.card_id,c.project,c.aid,c.digest,substr(c.title,1,180) title,substr(c.body,1,8001) body,substr(c.cands,1,8001) cands,c.state,r.action,c.updated_at FROM cards c LEFT JOIN receipts r USING(card_id) WHERE '+bucket+'=?'
        rows=[dict(r) for r in db.execute(sql+(' AND c.rowid<?' if before else '')+' ORDER BY c.rowid DESC LIMIT 31',([group,before] if before else [group]))]
    return dict(rows=rows[:30],next=rows[29]['cursor'] if len(rows)>30 else None,counts=totals,can_decide=owner,ticket=approval_ticket(inst) if owner else None)

def approval_ticket(inst):return action_ticket(dict(key='owner-approval:'+inst['key']))

class OwnerDecision(Action):
    card:str=Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    aid:str=Field(pattern=r'^A[0-9]{1,12}$')
    digest:str=Field(pattern=r'^[a-f0-9]{64}$')
    decision:str=Field(pattern=r'^(approve|deny)$')

def approval_root(path):return path.parent.parent/'orch'

@contextmanager
def project_lock(root,pid):
    import fcntl
    flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
    try:
        with closing_fd(os.open(root,flags)) as rootfd, closing_fd(os.open(pid,flags,dir_fd=rootfd)) as d, closing_fd(os.open('.lock',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=d)) as lock:
            if not stat.S_ISREG(os.fstat(lock).st_mode): raise HTTPException(409,'Invalid project lock.')
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);yield d
    except BlockingIOError:raise HTTPException(409,'Project is busy. Refresh and try again.')

@contextmanager
def closing_fd(fd):
    try:yield fd
    finally:os.close(fd)

def scoped_text(d,name):
    with os.fdopen(os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=d),'rb') as f:
        st=os.fstat(f.fileno());
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>512000:raise HTTPException(409,'Cannot verify current approval scope.')
        b=f.read(512001)
        if len(b)>512000:raise HTTPException(409,'Cannot verify current approval scope.')
        return b.decode('utf8')

def verify_scope(d,path,a,decisions):
    blocks=re.split(r'(?m)(?=^## )',scoped_text(d,'pending.md'))
    matches=[b for b in blocks if re.match(r'^## '+re.escape(a.aid)+r'\b',b)]
    if len(matches)!=1 or re.search(r'\b(?:approv\w*|den(?:y|ied)|reject\w*)\s+'+re.escape(a.aid)+r'\b',decisions,re.I):raise HTTPException(409,'Request changed, was already answered, or is no longer pending.')
    lines=matches[0].splitlines()
    while lines and not lines[-1].strip():lines.pop()
    raw='\n'.join(lines); jobs=sorted(set(re.findall(r'\bj\d{3,}-[0-9a-f]{4,12}\b',raw)));cands=[]
    with ledger(path) as db:
        for jid in jobs:
            row=db.execute('SELECT candidate_commit FROM jobs WHERE id=? AND project=?',(jid,a.project)).fetchone()
            if not row:raise HTTPException(409,'Referenced job unavailable in this project.')
            cands.append([jid,row[0]])
    raw_hash=hashlib.sha256(json.dumps([a.project,a.aid,raw,cands],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    if raw_hash!=a.digest:raise HTTPException(409,'Request or candidate changed; review the current card.')

@router.post('/approvals/decide')
def decide(a:OwnerDecision,request:Request):
    import uuid
    path,inst=pinned(a.instance);cards,etc=approval_paths(path,inst)
    if not owner_access(request,etc,inst) or request.headers.get('content-type','').split(';')[0]!='application/json' or not secrets.compare_digest(a.ticket.encode(),approval_ticket(inst).encode()):raise HTTPException(403,'Owner sign-in and a fresh approval view required.')
    layout=installation(path,inst)
    if not layout:raise HTTPException(409,'Unknown installation.')
    p=registry(layout).get(a.project,{})
    if not p.get('enabled') or not p.get('orchestrated'):raise HTTPException(409,'Project no longer enabled.')
    try:
        with project_lock(approval_root(path),a.project) as d, closing(sqlite3.connect(cards.absolute().as_uri()+'?mode=rw',uri=True,timeout=2)) as db:
            db.execute('PRAGMA trusted_schema=OFF');db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT c.state,r.action,length(c.body),length(c.cands) FROM cards c LEFT JOIN receipts r USING(card_id) WHERE c.card_id=? AND c.aid=? AND c.project=? AND c.digest=?',(a.card,a.aid,a.project,a.digest)).fetchone()
            if row and row[:2]==('consumed',a.decision):return dict(recorded=True,card=a.card,decision=a.decision)
            if not row or row[:2]!=('open',None) or row[2]>8000 or row[3]>8000:raise HTTPException(409,'Card no longer actionable. Refresh approvals.')
            verify_scope(d,path,a,scoped_text(d,'decisions.md'));rid=uuid.uuid4().hex;now=time.time()
            db.execute("UPDATE cards SET state='claimed', updated_at=? WHERE card_id=?",(now,a.card));db.execute('INSERT INTO receipts(receipt_id,card_id,action,actor_id,created_at) VALUES(?,?,?,?,?)',(rid,a.card,a.decision,'desktop:basic-owner',now));db.commit()
            marker=f'<!-- swa-receipt={rid} action={a.decision} -->';stamp=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(now));entry=f'\n## {stamp} (owner, Hermes Desktop)\n{a.decision} {a.aid}\nproject={a.project} scope={a.digest} card={a.card}\n{marker}\n'
            acct=pwd.getpwnam(layout[2]);drop=os.geteuid()==0
            script=Path(__file__).with_name('decision_writer.py').read_text()
            subprocess.run(['/usr/bin/python3','-I','-S','-c',script,str(d)],input=json.dumps({'entry':entry}),text=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,pass_fds=(d,),cwd='/',env={'LC_ALL':'C.UTF-8'},timeout=8,user=acct.pw_uid if drop else None,group=acct.pw_gid if drop else None,extra_groups=[] if drop else None,check=True)
            if marker not in scoped_text(d,'decisions.md').splitlines():raise HTTPException(503,'Decision not confirmed; refresh before retrying.')
            db.execute("UPDATE cards SET state='consumed',display_synced=0,updated_at=? WHERE card_id=? AND state='claimed'",(time.time(),a.card));db.commit()
            if db.execute('SELECT state FROM cards WHERE card_id=?',(a.card,)).fetchone()!=('consumed',):raise HTTPException(503,'Receipt not confirmed.')
            return dict(recorded=True,card=a.card,decision=a.decision)
    except (OSError,UnicodeError,sqlite3.Error,subprocess.SubprocessError):raise HTTPException(503,'Approval not confirmed. Refresh history before retrying.')
