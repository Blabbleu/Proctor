"""Conservative workflow disk release for accounted pre-launch cancellations.

The caller must invoke sweep outside any SQLite transaction. The project lock
precedes the write transaction, as in workflow admission. Only trusted controller
code may write the SQLite ledger or project state.
"""
import contextlib
import fcntl
import hashlib
import json
import math
import os
import re
import sqlite3
import stat

from . import common, dependency_proof, disk_capacity, orch, workflow_recovery

DDL = 'CREATE TABLE workflow_disk_releases (job TEXT PRIMARY KEY NOT NULL, project TEXT NOT NULL, key TEXT NOT NULL, nonce TEXT NOT NULL, evidence TEXT NOT NULL, UNIQUE(project,key))'


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_canonical(value).encode('utf-8')).hexdigest()


def _validate_config(config):
    if not isinstance(config, dict) or set(config) != {'id', 'base_branch', 'checks', 'roles'}:
        raise ValueError('invalid compact check policy')
    if any(not isinstance(config[k], str) or not config[k] or len(config[k]) > 128 for k in ('id', 'base_branch')):
        raise ValueError('invalid project or branch')
    roles, checks = config['roles'], config['checks']
    if not isinstance(roles, dict) or len(roles) != 1 or not isinstance(checks, list) or len(checks) > 64:
        raise ValueError('invalid compact check policy')
    role, spec = next(iter(roles.items()))
    if (not isinstance(role, str) or not role or len(role) > 128 or not isinstance(spec, dict)
        or set(spec) != {'checks'} or not isinstance(spec['checks'], list) or len(spec['checks']) > 64
        or any(not isinstance(x, str) or not x or len(x) > 128 for x in spec['checks'])):
        raise ValueError('invalid role check policy')
    for check in checks:
        if (not isinstance(check, dict) or set(check) not in ({'name','required'}, {'name','required','command_sha256'})
            or not isinstance(check['name'], str) or not check['name'] or len(check['name']) > 128
            or type(check['required']) is not bool
            or ('command_sha256' in check and (not isinstance(check['command_sha256'], str)
                or not re.fullmatch('[0-9a-f]{64}', check['command_sha256'])))):
            raise ValueError('invalid compact check')
    if len(_canonical(config).encode('utf-8')) > 32768:
        raise ValueError('compact check policy too large')


def _requirements(project, role):
    checks = project['checks']
    selected = project['roles'][role].get('checks', [])
    if (not isinstance(role, str) or not role or len(role) > 128
        or not isinstance(checks, list) or len(checks) > 64
        or not isinstance(selected, list) or len(selected) > 64):
        raise ValueError('invalid check policy')
    compact = []
    for check in checks:
        name = check['name']
        if not isinstance(name, str) or not name or len(name) > 128:
            raise ValueError('invalid check name')
        item = {'name': name, 'required': check.get('required', True)}
        if 'command' in check:
            if not isinstance(check['command'], str):
                raise ValueError('invalid check command')
            item['command_sha256'] = hashlib.sha256(check['command'].encode('utf-8')).hexdigest()
        compact.append(item)
    config = {'id': project['id'], 'base_branch': project['base_branch'],
              'checks': compact, 'roles': {role: {'checks': selected}}}
    _validate_config(config)
    return config


def _merged_evidence(conn, claim, config, after):
    """Reconstruct merged proof only from pinned configuration and ledger rows."""
    project, key, nonce, job = claim
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    try:
        _validate_config(config)
        j = cur.execute('SELECT * FROM jobs WHERE id=?', (job,)).fetchone()
        if j is None:
            raise ValueError('job missing')
        meta = dependency_proof._json(j['meta'])
        accept = dependency_proof._json(j['acceptance'])
        role = meta['role']
        r = cur.execute('SELECT * FROM workflow_accounting_receipts WHERE project=? AND key=?', (project, key)).fetchone()
        if (config['id'] != project or j['project'] != project or j['idem_key'] != key
            or j['state'] != 'ready_for_review' or j['base_branch'] != config['base_branch']
            or not dependency_proof._sha(j['base_commit']) or not dependency_proof._sha(j['candidate_commit'])
            or not dependency_proof._sha(after) or type(j['round']) is not int or j['round'] < 0
            or type(j['finished_at']) not in (int, float) or not math.isfinite(j['finished_at']) or j['finished_at'] <= 0
            or j['current_attempt'] is not None or j['phase_container'] is not None
            or j['phase_deadline'] is not None or j['cancel_requested'] != 0 or 'finish_pending' in meta
            or meta.get('origin') != 'orchestrator' or meta.get('workflow_reservation') != nonce
            or not re.fullmatch('[0-9a-f]{64}', nonce) or not isinstance(accept, list)
            or r is None or r['job'] != job or r['nonce'] != nonce or r['lane'] not in ('main','research')
            or meta.get('workflow_lane') != r['lane'] or type(r['ts']) not in (int,float)
            or not 0 < r['ts'] < float('inf')
            or r['payload'] != workflow_recovery.payload(j['title'], j['goal'], accept, role)):
            raise ValueError('identity or accounting mismatch')
        attempts = cur.execute('SELECT * FROM attempts WHERE job_id=? ORDER BY seq', (job,)).fetchall()
        if type(j['attempt_seq']) is not int or j['attempt_seq'] < 2 or len(attempts) != j['attempt_seq']:
            raise ValueError('incomplete attempt history')
        launches = []
        phases = set()
        identities = set()
        last_end = 0
        previous_round = 0
        for seq, a in enumerate(attempts, 1):
            if (a['seq'] != seq or a['id'] != f'{job}-a{seq}' or a['status'] != 'ok'
                or type(a['exit_code']) is not int or a['exit_code'] != 0
                or type(a['started_at']) not in (int,float) or type(a['ended_at']) not in (int,float)
                or not math.isfinite(a['started_at']) or not math.isfinite(a['ended_at'])
                or not 0 < a['started_at'] <= a['ended_at'] <= j['finished_at']
                or a['started_at'] < last_end or type(a['round']) is not int
                or not 0 <= a['round'] <= j['round']):
                raise ValueError('unverified attempt exit')
            last_end = a['ended_at']
            names = {'baseline': f'proctor-{job}-{seq}-baseline',
                     'worker': f"proctor-{job}-{seq}-worker-r{a['round']}",
                     'validate': f"proctor-{job}-{seq}-validate-r{a['round']}"}
            phase = next((p for p, name in names.items() if a['container'] == name), None)
            expected_kind = ('baseline' if phase == 'baseline' else
                             ('initial' if a['round'] == 0 else 'repair') if phase == 'worker' else
                             f"validate-r{a['round']}" if phase == 'validate' else None)
            if (phase is None or a['kind'] != expected_kind or (phase, a['round']) in phases
                or a['round'] < previous_round or a['round'] > previous_round + 1
                or (a['round'] > previous_round and ('validate', previous_round) not in phases)
                or (phase == 'baseline' and (seq != 1 or a['round'] != 0))
                or (phase == 'validate' and ('worker', a['round']) not in phases)):
                raise ValueError('inconsistent phase sequence')
            previous_round = a['round']
            d = cur.execute('SELECT * FROM detached_launches WHERE attempt_id=?', (a['id'],)).fetchone()
            if (phase is None or d is None or d['retiring'] != 0
                or not isinstance(d['daemon_id'], str) or not re.fullmatch('[A-Za-z0-9_:-]{1,128}', d['daemon_id'])
                or not isinstance(d['container_id'], str) or not re.fullmatch('[0-9a-f]{64}', d['container_id'])):
                raise ValueError('unverified detached launch')
            if (d['daemon_id'], d['container_id']) in identities:
                raise ValueError('duplicate runner identity')
            identities.add((d['daemon_id'], d['container_id']))
            phases.add((phase, a['round']))
            launches.append(dict(d))
        if ('worker', j['round']) not in phases or ('validate', j['round']) not in phases:
            raise ValueError('worker or validation launch missing')
        previous_factory = conn.row_factory
        try:
            conn.row_factory = sqlite3.Row
            checks_config = [{k: v for k, v in item.items() if k != 'command_sha256'} for item in config['checks']]
            dependency_proof._checks(conn, {**config, 'checks': checks_config}, {'role':role}, j, j['candidate_commit'])
        finally:
            conn.row_factory = previous_factory
        checks = [dict(x) for x in cur.execute('SELECT * FROM checks WHERE job_id=? ORDER BY id', (job,)).fetchall()]
        if any(x['status'] not in ('pass', 'fail', 'timeout', 'oom', 'error') for x in checks):
            raise ValueError('active or unknown check')
        command_hashes = {c['name']: c['command_sha256'] for c in config['checks'] if 'command_sha256' in c}
        for check in checks:
            if check['stage'] == f"validate-r{j['round']}" and check['name'] in command_hashes:
                if not isinstance(check['command'], str) or hashlib.sha256(check['command'].encode('utf-8')).hexdigest() != command_hashes[check['name']]:
                    raise ValueError('check command mismatch')
        requests = [dict(x) for x in cur.execute('SELECT * FROM requests WHERE job_id=? ORDER BY id', (job,)).fetchall()]
        if any(x['status'] != 'done' for x in requests):
            raise ValueError('unresolved request')
        valid = []
        for req in requests:
            if req['kind'] == 'merge':
                payload, result = dependency_proof._json(req['payload']), dependency_proof._json(req['result'])
                if (isinstance(payload,dict) and payload.get('job_id') == job and payload.get('project') == project
                    and isinstance(result,dict) and result.get('merged') is True and result.get('base_after') == after
                    and result.get('project') == project and result.get('base_branch') == j['base_branch']
                    and result.get('candidate_commit') == j['candidate_commit']):
                    valid.append(req)
                else:
                    raise ValueError('conflicting merge request')
        if len(valid) != 1:
            raise ValueError('missing or ambiguous merge proof')
        tokens = [dict(x) for x in cur.execute('SELECT * FROM tokens WHERE job_id=? ORDER BY hash', (job,)).fetchall()]
        if any(x['revoked'] != 1 for x in tokens):
            raise ValueError('unrevoked token')
        policy = cur.execute('SELECT policy FROM workflow_disk_policy WHERE id=1').fetchone()[0]
        facts = {'version':1,'kind':'merged','job':dict(j),'accounting':dict(r),'policy':policy,
                 'config':config,'after':after,'attempts':[dict(a) for a in attempts], 'launches':launches,
                 'checks':checks,'requests':requests,'tokens':tokens}
        return _canonical({'version':2, 'kind':'merged', 'sha256':_digest(facts), 'after':after, 'config':config}), dict(r)
    except (ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, orch.OrchError) as exc:
        raise disk_capacity.CapacityError('invalid merged release evidence') from exc


def _evidence(conn, claim):
    project, key, nonce, job = claim
    cursor = conn.cursor()
    cursor.row_factory = sqlite3.Row
    rows = cursor.execute('SELECT * FROM jobs WHERE id=?', (job,)).fetchall()
    if len(rows) != 1:
        raise disk_capacity.CapacityError('release job missing')
    j = rows[0]
    try:
        meta = json.loads(j['meta'])
        accept = json.loads(j['acceptance'])
        role = meta['role']
        if (j['project'] != project or j['idem_key'] != key or j['state'] != 'cancelled'
            or j['attempt_seq'] != 0 or j['round'] != 0 or j['started_at'] is not None
            or type(j['finished_at']) not in (int,float) or not math.isfinite(j['finished_at']) or j['finished_at'] <= 0
            or j['current_attempt'] is not None
            or j['phase_container'] is not None or j['phase_started_at'] is not None
            or j['phase_deadline'] is not None or j['candidate_commit'] is not None
            or j['publication'] is not None or j['session_id'] is not None
            or not isinstance(meta, dict) or meta.get('origin') != 'orchestrator'
            or meta.get('workflow_reservation') != nonce or not isinstance(role, str)
            or not isinstance(nonce, str) or not re.fullmatch('[0-9a-f]{64}', nonce)
            or not isinstance(accept, list) or any(not isinstance(a, str) for a in accept)):
            raise ValueError('not a pre-launch cancellation')
        receipt = cursor.execute('SELECT project,key,job,ts,lane,payload,nonce FROM workflow_accounting_receipts WHERE project=? AND key=?', (project,key)).fetchall()
        if len(receipt) != 1:
            raise ValueError('accounting receipt missing')
        r = receipt[0]
        if (r['job'] != job or r['nonce'] != nonce or r['lane'] not in ('main','research')
            or meta.get('workflow_lane') != r['lane'] or type(r['ts']) not in (int,float)
            or not 0 < r['ts'] < float('inf')
            or r['payload'] != workflow_recovery.payload(j['title'], j['goal'], accept, role)):
            raise ValueError('accounting receipt mismatch')
        for table in ('attempts', 'checks', 'requests', 'tokens', 'usage'):
            if conn.execute('SELECT 1 FROM ' + table + ' WHERE job_id=? LIMIT 1', (job,)).fetchone():
                raise ValueError('job has execution or request evidence')
        policy = conn.execute('SELECT policy FROM workflow_disk_policy WHERE id=1').fetchone()
        if policy is None:
            raise ValueError('policy missing')
        facts = {'version': 1, 'kind': 'prelaunch_cancelled', 'job': dict(j), 'accounting': dict(r), 'policy': policy[0]}
        return _canonical({'version':2, 'kind':'prelaunch_cancelled', 'sha256':_digest(facts)}), dict(r)
    except (ValueError, TypeError, KeyError, AttributeError, sqlite3.Error) as exc:
        raise disk_capacity.CapacityError('invalid release evidence') from exc


def validate_releases(conn, _candidate=None):
    """Validate every release against current ledger facts; return job IDs.

    The caller is responsible for validating the pinned capacity policy first.
    A modified or incomplete release makes accounting fail closed.
    """
    if not disk_capacity._table_exists(conn, 'workflow_disk_releases'):
        return set()
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='workflow_disk_releases'").fetchone()
    if sql is None or sql[0] != DDL:
        raise disk_capacity.CapacityError('release schema mismatch')
    result = set()
    try:
        policy = conn.execute('SELECT id,policy FROM workflow_disk_policy').fetchall()
        if len(policy) != 1 or policy[0][0] != 1 or not isinstance(policy[0][1], str):
            raise disk_capacity.CapacityError('release policy missing')
        disk_capacity._verify_claims(conn, policy[0][1], _candidate)
        for job, project, key, nonce, evidence in conn.execute('SELECT job,project,key,nonce,evidence FROM workflow_disk_releases').fetchall():
            claims = conn.execute('SELECT project,key,nonce,job FROM workflow_disk_claims WHERE job=?', (job,)).fetchall()
            if len(claims) != 1 or tuple(claims[0]) != (project,key,nonce,job):
                raise disk_capacity.CapacityError('release claim mismatch')
            saved = dependency_proof._json(evidence)
            if not isinstance(saved, dict):
                raise disk_capacity.CapacityError('invalid release evidence')
            if saved.get('kind') == 'prelaunch_cancelled':
                actual, _ = _evidence(conn, (project,key,nonce,job))
            elif saved.get('kind') == 'merged':
                actual, _ = _merged_evidence(conn, (project,key,nonce,job), saved.get('config'), saved.get('after'))
            else:
                raise disk_capacity.CapacityError('invalid release evidence kind')
            if evidence != actual or job in result:
                raise disk_capacity.CapacityError('release evidence mismatch')
            result.add(job)
    except (sqlite3.Error, orch.OrchError) as exc:
        raise disk_capacity.CapacityError('release ledger unavailable') from exc
    return result


@contextlib.contextmanager
def _locked_state(project):
    """Read an existing state while holding its existing project flock."""
    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
    directory_flags = flags | os.O_DIRECTORY
    with contextlib.ExitStack() as stack:
        try:
            directory = os.open('/', directory_flags)
            stack.callback(os.close, directory)
            components = os.path.abspath(os.fspath(common.STATE)).split('/')[1:] + ['orch', project]
            ancestors = []
            for component in components:
                if not component:
                    continue
                parent = directory
                directory = os.open(component, directory_flags, dir_fd=parent)
                ancestors.append((parent, component, directory))
                stack.callback(os.close, directory)
            lock = os.open('.lock', flags, dir_fd=directory)
            stack.callback(os.close, lock)
            if not stat.S_ISREG(os.fstat(lock).st_mode):
                raise ValueError('invalid lock')
            fcntl.flock(lock, fcntl.LOCK_EX)
            stack.callback(fcntl.flock, lock, fcntl.LOCK_UN)
            state_fd = os.open('state.json', flags, dir_fd=directory)
            stack.callback(os.close, state_fd)
            info = os.fstat(state_fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > 4 * 1024 * 1024:
                raise ValueError('invalid state file')
            chunks, remaining = [], 4 * 1024 * 1024 + 1
            while remaining:
                part = os.read(state_fd, min(65536, remaining))
                if not part:
                    break
                chunks.append(part)
                remaining -= len(part)
            raw = b''.join(chunks)
            if len(raw) > 4 * 1024 * 1024:
                raise ValueError('state too large')
            def unique(pairs):
                result = {}
                for key, value in pairs:
                    if key in result:
                        raise ValueError('duplicate state key')
                    result[key] = value
                return result
            def invalid_constant(_value):
                raise ValueError('invalid state number')
            def finite_float(value):
                result = float(value)
                if not math.isfinite(result):
                    raise ValueError('invalid state number')
                return result
            state = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid_constant,
                               parse_float=finite_float)
            if (not isinstance(state, dict) or not isinstance(state.get('handled'), dict)
                    or not isinstance(state.get('submitted'), list)
                    or any(not isinstance(item, dict) for item in state['submitted'])):
                raise ValueError('invalid state')
            def verify():
                try:
                    for parent, name, fd in ancestors:
                        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
                        opened = os.fstat(fd)
                        if (not stat.S_ISDIR(current.st_mode)
                                or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)):
                            raise ValueError('project directory changed')
                    for name, fd in (('.lock', lock), ('state.json', state_fd)):
                        current = os.stat(name, dir_fd=directory, follow_symlinks=False)
                        opened = os.fstat(fd)
                        if (not stat.S_ISREG(current.st_mode)
                                or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)):
                            raise ValueError('project state changed')
                        if name == 'state.json' and ((opened.st_size, opened.st_mtime_ns, opened.st_ctime_ns)
                                                     != (info.st_size, info.st_mtime_ns, info.st_ctime_ns)):
                            raise ValueError('project state modified')
                except (OSError, ValueError) as exc:
                    raise disk_capacity.CapacityError('project release state changed') from exc
            verify()
        except FileNotFoundError:
            yield None
            return
        except (OSError, ValueError, UnicodeError, RecursionError) as exc:
            raise disk_capacity.CapacityError('project release state unavailable') from exc
        yield state, verify


def sweep(conn, settings, *, project_id=None):
    """Release proven pre-launch cancellations; return newly released IDs."""
    if conn.in_transaction or conn.isolation_level is not None:
        raise disk_capacity.CapacityError('release requires an idle autocommit connection')
    disk_capacity.check_policy(conn, settings)
    existing = validate_releases(conn)
    if not disk_capacity._table_exists(conn, 'workflow_disk_claims'):
        return set()
    claims = [tuple(r) for r in conn.execute('SELECT project,key,nonce,job FROM workflow_disk_claims').fetchall()]
    released = set()
    for project, key, nonce, job in claims:
        if job in existing or (project_id is not None and project != project_id):
            continue
        # Avoid creating project state for a missing or malformed owner.
        if not isinstance(project, str) or not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_-]*', project):
            raise disk_capacity.CapacityError('invalid release project')
        with _locked_state(project) as locked:
            if locked is None:
                continue
            st, verify = locked
            conn.execute('BEGIN IMMEDIATE')
            try:
                disk_capacity.check_policy(conn, settings)
                existing = validate_releases(conn)
                if job in existing:
                    conn.execute('COMMIT')
                    continue
                handled = st.get('handled')
                decision = handled.get(job) if isinstance(handled, dict) else None
                try:
                    if isinstance(decision, dict) and decision.get('outcome') == 'merged':
                        registered = common.load_project(project)
                        row = conn.execute('SELECT meta,base_commit,candidate_commit FROM jobs WHERE id=?', (job,)).fetchone()
                        role = dependency_proof._json(row[0])['role']
                        config = _requirements(registered, role)
                        after = decision.get('base_after')
                        evidence, receipt = _merged_evidence(conn, (project,key,nonce,job), config, after)
                        branch = config['base_branch']
                        if not isinstance(branch, str) or not branch or branch.startswith('-'):
                            raise disk_capacity.CapacityError('invalid base branch')
                        tip = dependency_proof._git(registered, 'rev-parse', '--verify', 'refs/heads/' + branch + '^{commit}')
                        if not dependency_proof._sha(tip):
                            raise disk_capacity.CapacityError('invalid base tip')
                        for a, b in ((row[1], row[2]), (row[2], after), (after, tip)):
                            dependency_proof._git(registered, 'merge-base', '--is-ancestor', a, b)
                    else:
                        evidence, receipt = _evidence(conn, (project,key,nonce,job))
                except (disk_capacity.CapacityError, orch.OrchError, common.ProjectError, KeyError, TypeError, ValueError):
                    conn.execute('ROLLBACK')
                    continue
                expected = {'job': job, 'ts': receipt['ts'], **({'lane': receipt['lane']} if receipt['lane'] != 'main' else {})}
                submitted = st.get('submitted')
                if ('workflow_pending' in st or not isinstance(submitted, list)
                    or [s for s in submitted if isinstance(s, dict) and s.get('job') == job] != [expected]
                    or not isinstance(handled, dict) or not isinstance(handled.get(job), dict)
                    or handled[job].get('outcome') not in ('cancelled', 'rejected', 'merged')):
                    conn.execute('ROLLBACK')
                    continue
                conn.execute(DDL.replace('CREATE TABLE ', 'CREATE TABLE IF NOT EXISTS ', 1))
                conn.execute('INSERT INTO workflow_disk_releases VALUES (?,?,?,?,?)', (job,project,key,nonce,evidence))
                if job not in validate_releases(conn):
                    raise disk_capacity.CapacityError('new release did not validate')
                verify()
                conn.execute('COMMIT')
                released.add(job)
            except BaseException:
                if conn.in_transaction:
                    conn.execute('ROLLBACK')
                raise
    return released
