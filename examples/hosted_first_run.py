#!/usr/bin/env python3
"""Disposable-host Docker smoke for the real mock-only supervisor lifecycle."""
import argparse
import grp
import hashlib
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


def activate_staged(current, candidate, etc, state, prior, expected, backups, services, plan_evidence=None):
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
    if plan_evidence is not None:
        plan_evidence.append(plan)
    if plan['status'] not in ('compatible', 'current'):
        raise ValueError('activation plan ' + plan['status'])
    if isinstance(services, PrivateServices) and plan['status'] != 'current':
        from proctor.release import fingerprint
        target = package_generation(candidate)
        if fingerprint(target) != expected:
            raise ValueError('target generation does not match release')
        target['cli.py'] = hashlib.sha256(project_update.STUB).hexdigest()
        services.expected_generation = target
        try:
            return project_update.activate(current, candidate, etc, state, active, expected, backups, services)
        finally:
            services.expected_generation = None
    return project_update.activate(current, candidate, etc, state, active, expected, backups, services)


ACTIVATION_NOTE = 'Disposable activation lifecycle acknowledgement'


def validate_limited_backup(limited, current, state):
    """Require a separately supplied, empty private filesystem destination."""
    import stat
    limited = Path(limited)
    if not limited.is_absolute() or limited.resolve() != limited:
        raise ValueError("limited backup must be an absolute direct path")
    for ancestor in limited.parents:
        parent_st = ancestor.lstat()
        if (not stat.S_ISDIR(parent_st.st_mode) or parent_st.st_uid not in (0, os.geteuid())
                or parent_st.st_mode & 0o022):
            raise ValueError("limited backup ancestor is not trusted")
    st = limited.lstat()
    if (not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid()
            or stat.S_IMODE(st.st_mode) != 0o700 or os.listxattr(limited)):
        raise ValueError("limited backup must be private and owned by the operator")
    if any(limited.iterdir()):
        raise ValueError("limited backup must be empty")
    fs = os.statvfs(limited)
    fsid = getattr(fs, "f_fsid", None)
    if type(fsid) is not int:
        raise ValueError("limited backup filesystem identity unknown")
    for path in (Path(current), Path(state)):
        other = path.stat()
        other_id = getattr(os.statvfs(path), "f_fsid", None)
        if type(other_id) is not int or st.st_dev == other.st_dev or fsid == other_id:
            raise ValueError("limited backup filesystem must be distinct")
    return st.st_dev, st.st_ino, fsid


def require_measured_backup_shortfall(plan, limited, identity):
    """Refuse unknown, inconsistent or non-backup capacity observations."""
    try:
        storage = plan["storage"]
        if plan["status"] != "deferred" or plan["busy"] or storage["sufficient"] is not False:
            raise ValueError()
        filesystems = storage["filesystems"]
        if not isinstance(filesystems, list) or not filesystems:
            raise ValueError()
        matches = [fs for fs in filesystems if str(limited) in fs["paths"]]
        if len(matches) != 1:
            raise ValueError()
        fs = matches[0]
        if (fs["paths"] != [str(limited)] or fs["device"] != identity[0]
                or fs["filesystem_id"] != identity[2] or fs["sufficient"] is not False):
            raise ValueError()
        fields = ("device", "filesystem_id", "needed", "reserve", "available",
                  "inodes", "inode_reserve", "available_inodes")
        if any(type(fs[k]) is not int or fs[k] < 0 for k in fields):
            raise ValueError()
        if not all(fs[k] > 0 for k in ("needed", "reserve", "inodes", "inode_reserve")):
            raise ValueError()
        shortfall = max(fs["needed"] + fs["reserve"] - fs["available"], 0)
        inode_shortfall = max(fs["inodes"] + fs["inode_reserve"] - fs["available_inodes"], 0)
        if not (shortfall or inode_shortfall):
            raise ValueError()
        return shortfall, inode_shortfall
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("measured backup shortfall unavailable or inconsistent") from exc


def observe_low_space_reversal(current, previous, etc, state, prior, expected,
                               backups, services, limited, plan_evidence=None):
    """Observe actual planner and activation refusal without a service stop."""
    import hashlib
    import stat
    from proctor import db, project_update

    current, previous, etc, state, backups, limited = map(Path, (current, previous, etc, state, backups, limited))
    ledger = state / "db/proctor.db"
    children = list(services.processes)
    identity = validate_limited_backup(limited, current, state)

    def tree(root):
        result = []
        def visit(path):
            st = path.lstat()
            if stat.S_ISDIR(st.st_mode):
                digest = None
            elif stat.S_ISREG(st.st_mode):
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
            else:
                raise RuntimeError("unsupported rehearsal entry")
            result.append((str(path.relative_to(root)), st.st_dev, st.st_ino, st.st_mode, st.st_size, digest))
            if stat.S_ISDIR(st.st_mode):
                for child in sorted(path.iterdir()):
                    visit(child)
        visit(root)
        return result

    def snapshot():
        st = ledger.stat()
        if (len(services.processes) != len(children) or
                any(a is not b for a, b in zip(services.processes, children)) or not services.healthy()):
            raise RuntimeError("low-space rehearsal services changed")
        conn = db.connect_readonly(ledger)
        try:
            rows = project_update.contents(conn)
        finally:
            conn.close()
        return ((st.st_dev, st.st_ino), rows, tree(state / "orch"), tree(current),
                tree(previous), tree(backups), tree(limited))

    before = snapshot()
    if project_update.payload(current) != expected or project_update.payload(previous) != prior:
        raise RuntimeError("low-space rehearsal release changed")
    real_plan = project_update.plan
    measured = []
    def guarded_plan(*args, **kwargs):
        result = real_plan(*args, **kwargs)
        if result.get("current") != expected or result.get("target") != prior:
            raise ValueError("low-space rehearsal release mismatch")
        shortfall = require_measured_backup_shortfall(result, limited, identity)
        if validate_limited_backup(limited, current, state) != identity:
            raise ValueError("limited backup identity changed")
        measured.append(shortfall)
        if plan_evidence is not None:
            evidence = dict(result)
            evidence["backup_shortfall"] = {"bytes": shortfall[0], "inodes": shortfall[1]}
            plan_evidence.append(evidence)
        return result
    try:
        guarded_plan(current, previous, etc, state, prior, limited)
        if snapshot() != before:
            raise RuntimeError("low-space plan changed state")
        # The real activation re-plans; guard that fresh reading before it can
        # create a directory, fence a ledger, stop a process, or exchange files.
        project_update.plan = guarded_plan
        try:
            try:
                project_update.activate(current, previous, etc, state, expected, prior, limited, services)
            except project_update.StorageDeferred:
                if len(measured) < 2:
                    raise RuntimeError("low-space activation replan missing")
            else:
                raise RuntimeError("low-space activation did not defer")
        finally:
            project_update.plan = real_plan
    finally:
        if (snapshot() != before or validate_limited_backup(limited, current, state) != identity
                or project_update.payload(current) != expected or project_update.payload(previous) != prior):
            raise RuntimeError("low-space rehearsal changed state")
    if plan_evidence is None:
        byte_shortfall, inode_shortfall = measured[-1]
        print(f"Low-space reversal deferred: shortfall bytes={byte_shortfall} inodes={inode_shortfall}; private services unchanged", file=sys.stderr, flush=True)


def observe_busy_reversal(current, previous, etc, state, prior, expected, backups, services, jid, plan_evidence=None):
    """Read-only observation; a missed busy window is a hold, not a pass."""
    import hashlib
    import stat
    from proctor import db, project_update
    from proctor.common import TERMINAL

    current, previous, backups = Path(current), Path(previous), Path(backups)
    ledger = Path(state) / 'db/proctor.db'
    children = list(services.processes)
    identity = ledger.stat().st_dev, ledger.stat().st_ino

    def check_processes():
        st = ledger.stat()
        if ((st.st_dev, st.st_ino) != identity or services.processes != children
                or not services.healthy()):
            raise RuntimeError('busy observation services or ledger changed')

    def recovery():
        entries = []
        def visit(path):
            st = path.lstat()
            if stat.S_ISDIR(st.st_mode):
                digest = None
            elif stat.S_ISREG(st.st_mode):
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
            else:
                raise RuntimeError('unsupported recovery entry')
            entries.append((str(path.relative_to(backups)), st.st_dev, st.st_ino,
                            st.st_mode, st.st_size, digest))
            if stat.S_ISDIR(st.st_mode):
                for child in sorted(path.iterdir()):
                    visit(child)
        visit(backups)
        return entries

    def job_busy():
        conn = db.connect_readonly(ledger)
        try:
            row = conn.execute('SELECT project,state FROM jobs WHERE id=?', (jid,)).fetchone()
            return bool(row and row['project'] == 'proctor-sample' and row['state'] not in TERMINAL)
        finally:
            conn.close()

    check_processes()
    before = recovery()
    if (project_update.payload(current) != expected or project_update.payload(previous) != prior
            or not job_busy()):
        raise RuntimeError('submitted job busy window missed or release changed')
    plan = project_update.plan(current, previous, Path(etc), Path(state), prior, backups)
    if plan_evidence is not None:
        plan_evidence.append(plan)
    if (plan.get('status') != 'busy' or not plan.get('busy', {}).get('nonterminal_jobs')
            or not job_busy()):
        raise RuntimeError('submitted job busy reversal not observed')
    if (project_update.payload(current) != expected or project_update.payload(previous) != prior
            or recovery() != before):
        raise RuntimeError('busy observation changed packages or recovery')
    check_processes()
    return jid


def checked_activation_lifecycle(current, candidate, etc, state, prior, expected, backups,
                                 services, job, revalidate, acknowledge=None, limited_backup=None, evidence=None):
    """Exercise both releases against the same ledger before returning a receipt."""
    from proctor import db, project_update
    from proctor.ledger_contract import parse_planner_state
    ledger = Path(state) / 'db/proctor.db'
    st = ledger.stat()
    identity = (st.st_dev, st.st_ino)
    def snapshot():
        st = ledger.stat()
        if (st.st_dev, st.st_ino) != identity or not services.healthy():
            raise RuntimeError('ledger or private services changed')
        conn = db.connect_readonly(ledger)
        try:
            return project_update.contents(conn)
        finally:
            conn.close()
    def history(jid):
        # Keep all rows belonging to the first job, while allowing a second job
        # to append its own rows. Read all tables from one SQLite snapshot.
        conn = db.connect_readonly(ledger)
        try:
            conn.execute('BEGIN')
            result = {'jobs': [tuple(row) for row in conn.execute(
                'SELECT * FROM jobs WHERE id=? ORDER BY rowid', (jid,))]}
            for table in ('events', 'checks', 'attempts', 'tokens', 'usage',
                          'gateway_blocks', 'outbox', 'requests'):
                result[table] = [tuple(row) for row in conn.execute(
                    'SELECT * FROM ' + table + ' WHERE job_id=? ORDER BY rowid', (jid,))]
            result['detached_launches'] = [tuple(row) for row in conn.execute(
                'SELECT * FROM detached_launches WHERE attempt_id IN '
                '(SELECT id FROM attempts WHERE job_id=?) ORDER BY rowid', (jid,))]
            return result
        finally:
            conn.close()
    def policy():
        try:
            projects, settings = project_update.effective(Path(current), Path(etc), Path(state))
            inventory = sorted(p.name for p in (Path(etc) / 'projects').iterdir() if p.is_dir())
            if inventory != sorted(projects) or any(projects[key]['id'] != key for key in inventory):
                raise ValueError('registration mismatch')
            return (project_update.fingerprint([projects, settings]),
                    project_update.fingerprint([projects['proctor-sample'], settings]))
        except Exception as exc:
            raise RuntimeError('policy continuity could not be verified') from exc
    baseline = policy()
    def check_policy():
        if policy() != baseline:
            raise RuntimeError('policy continuity changed')
    def check_attempts(receipt, release):
        conn = db.connect_readonly(ledger)
        try:
            verify_attempt_releases(conn, receipt['job_id'], release, baseline[1])
        finally:
            conn.close()
    plans = {name: [] for name in ('forward', 'repeat', 'busy', 'limited_backup', 'reversal')}
    def plan_arg(name):
        return {'plan_evidence': plans[name]} if evidence is not None else {}
    forward = activate_staged(current, candidate, etc, state, prior, expected, backups, services, **plan_arg('forward'))
    if forward.get('status') != 'updated' or not services.healthy():
        raise RuntimeError('private activation did not complete')
    children = list(services.processes)
    repeat = activate_staged(current, candidate, etc, state, prior, expected, backups, services, **plan_arg('repeat'))
    if repeat.get('status') != 'current' or services.processes != children or not services.healthy():
        raise RuntimeError('activation repeat was not a no-op')
    check_policy()
    observations = []
    def observe(jid):
        if observations:
            raise RuntimeError('busy observation repeated')
        if services.processes != children or not services.healthy():
            raise RuntimeError('busy observation services changed')
        observed = observe_busy_reversal(current, Path(forward['previous']), etc, state,
                                         prior, expected, backups, services, jid, **plan_arg('busy'))
        observations.append(observed)
    first = job(expected, observe)
    if observations != [first.get('job_id')]:
        raise RuntimeError('busy observation missing or wrong job identity')
    check_policy()
    check_attempts(first, expected)
    if acknowledge is None:
        raise RuntimeError('planner acknowledgement required')
    acknowledge(first)
    planner_state = Path(state) / 'orch/proctor-sample/state.json'
    try:
        planner_bytes = planner_state.read_bytes()
        handled = parse_planner_state(planner_bytes)['handled'][first['job_id']]
        conn = db.connect_readonly(ledger)
        try:
            row = conn.execute('SELECT project,title FROM jobs WHERE id=?', (first['job_id'],)).fetchone()
        finally:
            conn.close()
        if (not row or row['project'] != 'proctor-sample' or 'ts' not in handled or handled['outcome'] != 'noted'
                or handled['note'] != ACTIVATION_NOTE or handled['title'] != row['title']):
            raise ValueError('planner acknowledgement mismatch')
    except (OSError, KeyError, TypeError, ValueError, RecursionError, OverflowError) as exc:
        raise RuntimeError('planner acknowledgement invalid') from exc
    check_policy()
    services.idle()
    before = snapshot()
    first_history = history(first['job_id'])
    def check_history():
        if history(first['job_id']) != first_history:
            raise RuntimeError('first job history changed')
    if limited_backup is not None:
        observe_low_space_reversal(current, Path(forward['previous']), etc, state,
                                   prior, expected, backups, services, limited_backup, **plan_arg('limited_backup'))
    reverse = activate_staged(current, Path(forward['previous']), etc, state, expected, prior, backups, services, **plan_arg('reversal'))
    if reverse.get('status') != 'updated' or snapshot() != before:
        raise RuntimeError('reversal changed ledger or failed')
    if planner_state.read_bytes() != planner_bytes:
        raise RuntimeError('reversal changed planner state')
    check_policy()
    second = job(prior)
    check_policy()
    check_history()
    check_attempts(second, prior)
    if planner_state.read_bytes() != planner_bytes:
        raise RuntimeError('second job changed planner state')
    if first['job_id'] == second['job_id']:
        raise ValueError('reversal job must be distinct')
    if revalidate(first, expected) != first:
        raise ValueError('first receipt changed after reversal')
    check_attempts(first, expected)
    check_attempts(second, prior)
    snapshot()
    check_policy()
    check_history()
    if planner_state.read_bytes() != planner_bytes:
        raise RuntimeError('revalidation changed planner state')
    if evidence is not None:
        evidence.update(jobs=[first, second], forward_release_sha256=expected,
                        reversal_release_sha256=prior, policy_sha256=baseline[1],
                        forward="updated", repeat="current", busy="observed", reversal="updated",
                        limited_backup="observed" if limited_backup is not None else "not_requested",
                        plans=plans)
    return first


def activation_evidence(raw):
    """Project verified lifecycle observations to a fixed, path-free schema."""
    jobs = raw["jobs"]
    if not isinstance(jobs, list) or len(jobs) != 2:
        raise ValueError("activation evidence requires two jobs")
    projected = []
    for job in jobs:
        if (not isinstance(job, dict) or not isinstance(job.get("job_id"), str)
                or not re.fullmatch(r"j[0-9]{4}-[0-9a-f]{6}", job["job_id"])
                or not isinstance(job.get("candidate_sha"), str)
                or not re.fullmatch(r"[0-9a-f]{40}", job["candidate_sha"])
                or job.get("check") != "sample" or job.get("passed") is not True):
            raise ValueError("invalid activation job evidence")
        projected.append({key: job[key] for key in ("job_id", "candidate_sha", "check", "passed")})
    if projected[0]["job_id"] == projected[1]["job_id"]:
        raise ValueError("activation jobs must be distinct")
    result = {"jobs": projected}
    for key in ("forward_release_sha256", "reversal_release_sha256", "policy_sha256"):
        value = raw.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("invalid activation digest")
        result[key] = value
    if result["forward_release_sha256"] == result["reversal_release_sha256"]:
        raise ValueError("activation releases must be distinct")
    for key, expected in (("forward", "updated"), ("repeat", "current"),
                          ("busy", "observed"), ("reversal", "updated")):
        if raw.get(key) != expected:
            raise ValueError("invalid activation outcome")
        result[key] = expected
    if raw.get("limited_backup") not in ("observed", "not_requested"):
        raise ValueError("invalid limited backup outcome")
    result["limited_backup"] = raw["limited_backup"]
    result["plans"] = {}
    plans = raw.get("plans", {})
    if not isinstance(plans, dict):
        raise ValueError("invalid activation plans")
    limited = plans.get("limited_backup", [])
    if not isinstance(limited, list):
        raise ValueError("invalid limited backup observations")
    if raw["limited_backup"] == "observed":
        if len(limited) < 2:
            raise ValueError("limited backup requires initial and fresh observations")
        for plan in limited:
            shortfall = plan.get("backup_shortfall") if isinstance(plan, dict) else None
            if (not isinstance(shortfall, dict)
                    or any(type(shortfall.get(key)) is not int or shortfall[key] < 0
                           for key in ("bytes", "inodes"))
                    or not (shortfall["bytes"] or shortfall["inodes"])):
                raise ValueError("invalid limited backup shortfall")
    elif limited:
        raise ValueError("unrequested limited backup observations")
    for phase in ("forward", "repeat", "busy", "limited_backup", "reversal"):
        observations = plans.get(phase, [])
        if isinstance(observations, dict):
            observations = [observations]
        safe = []
        for plan in observations:
            if not isinstance(plan, dict):
                continue
            entry = {}
            if phase == "limited_backup":
                entry["backup_shortfall"] = {key: plan["backup_shortfall"][key] for key in ("bytes", "inodes")}
            storage = plan.get("storage")
            if not isinstance(storage, dict):
                storage = {}
            entry.update({key: storage[key] for key in ("ledger_bytes", "wal_bytes", "archive_bytes")
                     if type(storage.get(key)) is int and storage[key] >= 0}
                         )
            filesystems = storage.get("filesystems", [])
            if isinstance(filesystems, list):
                numbers = []
                for fs in filesystems:
                    if isinstance(fs, dict):
                        numbers.append({key: fs[key] for key in ("needed", "reserve", "available", "inodes", "inode_reserve", "available_inodes")
                                        if type(fs.get(key)) is int and fs[key] >= 0})
                if numbers:
                    entry["filesystems"] = numbers
            if entry:
                safe.append(entry)
        if safe:
            result["plans"][phase] = safe
    return result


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


def verify_attempt_releases(conn, jid, expected, expected_policy=None):
    """Require unambiguous release and, when pinned, policy for every attempt."""
    attempts = [row['id'] for row in conn.execute('SELECT id FROM attempts WHERE job_id=?', (jid,))]
    rows = conn.execute("SELECT data FROM events WHERE job_id=? AND kind='runtime'", (jid,)).fetchall()
    try:
        events = [json.loads(row['data']) for row in rows]
        identities = [event['attempt'] for event in events]
        if (not attempts or len(events) != len(attempts) or len(set(identities)) != len(identities)
                or set(identities) != set(attempts)
                or any(event['release_sha256'] != expected or
                       (expected_policy is not None and event['policy_sha256'] != expected_policy)
                       for event in events)):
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


def cleanup_job_containers(job_ids):
    for job_id in dict.fromkeys(job_ids):
        cleanup_containers(job_id)
    cleanup_containers(None)  # fail closed on unidentifiable submissions


def cleanup_accounts(created, cmd):
    for operation in reversed(created):
        if operation[0] == 'groupdel':
            try:
                grp.getgrnam(operation[1])
            except KeyError:
                continue  # userdel can remove its now-empty primary group
        cmd(*operation, stdout=subprocess.DEVNULL)


def project_config(source, activation=False):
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
enabled = {str(activation).lower()}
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


def package_generation(package):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(package).glob('*.py'))}


# Activation children run the real supervisor and broker, including Docker
# inventory. This instrumentation verifies their package and open ledger only.
ACTIVATION_CHILD = '''
import hashlib, json, os, pathlib, sys
package = pathlib.Path.cwd() / "proctor"
def generation():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(package.glob("*.py"))}
before = generation()
from proctor import db, supervisor, broker
if generation() != before:
    raise RuntimeError("package changed during imports")
role = sys.argv[1]
module = supervisor if role == "supervisor" else broker
connect = db.connect
reported = False
def observed(*args, **kwargs):
    global reported
    conn = connect(*args, **kwargs)
    if reported:
        return conn
    ledger = pathlib.Path(os.environ["PROCTOR_STATE"]) / "db/proctor.db"
    st = ledger.stat()
    if not any(os.path.exists(p) and os.stat(p).st_ino == st.st_ino and os.stat(p).st_dev == st.st_dev
               for p in pathlib.Path("/proc/self/fd").iterdir()):
        raise RuntimeError("open ledger descriptor missing")
    current = generation()
    if current != before:
        raise RuntimeError("package changed before readiness")
    print("ACTIVATION_CHILD " + json.dumps({"module": str(pathlib.Path(module.__file__).resolve()),
          "sha256": hashlib.sha256(pathlib.Path(module.__file__).read_bytes()).hexdigest(),
          "generation": current, "ledger": [st.st_dev, st.st_ino]}), flush=True)
    reported = True
    return conn
db.connect = observed
if role == "supervisor": supervisor.main()
else: broker.broker_loop(db.connect)
'''


class PrivateServices:
    """Own and verify both private children; never treat old log lines as readiness."""
    def __init__(self, runtime, ledger, logs, environments, processes=None,
                 command=None, popen=subprocess.Popen, timeout=60):
        self.runtime, self.ledger = Path(runtime), Path(ledger)
        self.logs, self.environments = logs, environments
        self.processes = processes if processes is not None else []
        self.command = command or self._command
        self.popen, self.timeout = popen, timeout
        st = self.ledger.stat()
        self.identity = [st.st_dev, st.st_ino]
        self.ready = False
        self.expected_generation = None
        self.offsets, self.markers = {}, {}

    @staticmethod
    def _command(role):
        argv = ['/usr/bin/python3', '-u', '-c', ACTIVATION_CHILD, role]
        return ['runuser', '-u', 'proctor', '--', *argv] if role == 'supervisor' else argv

    def start(self):
        if self.processes:
            raise RuntimeError('private processes already running')
        self.ready = False
        offsets = {}
        package = self.runtime / 'proctor'
        pinned_generation = self.expected_generation or package_generation(package)
        try:
            if package_generation(package) != pinned_generation:
                raise RuntimeError('private package generation mismatch before startup')
            for role in ('supervisor', 'broker'):
                stream = self.logs[role]
                stream.flush()
                offsets[role] = os.fstat(stream.fileno()).st_size
                self.processes.append(self.popen(self.command(role), cwd=self.runtime,
                    env=self.environments[role], stdout=stream, stderr=subprocess.STDOUT,
                    start_new_session=True))
            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                if any(p.poll() is not None for p in self.processes):
                    raise RuntimeError('private process exited during startup')
                texts = {}
                for role, stream in self.logs.items():
                    stream.flush()
                    with open(stream.name, encoding='utf-8', errors='replace') as source:
                        source.seek(offsets[role])
                        texts[role] = source.read()
                if 'startup hold:' in texts['supervisor']:
                    raise RuntimeError('real Docker startup inventory held')
                if ('startup recovery complete' in texts['supervisor'] and
                        all('ACTIVATION_CHILD ' in texts[role] for role in ('supervisor', 'broker'))):
                    if package_generation(package) != pinned_generation:
                        raise RuntimeError('private package generation changed during startup')
                    for role in ('supervisor', 'broker'):
                        lines = [line.split('ACTIVATION_CHILD ', 1)[1] for line in texts[role].splitlines()
                                 if line.startswith('ACTIVATION_CHILD ')]
                        if len(lines) != 1:
                            raise RuntimeError('private child marker count mismatch')
                        observed = json.loads(lines[0])
                        module = self.runtime / 'proctor' / (role + '.py')
                        expected = {'module': str(module.resolve()), 'sha256': hashlib.sha256(module.read_bytes()).hexdigest(),
                                    'generation': pinned_generation,
                                    'ledger': self.identity}
                        if observed != expected:
                            raise RuntimeError('private child identity mismatch')
                        self.markers[role] = lines[0]
                    self.offsets = offsets
                    self.ready = True
                    if not self.healthy():
                        raise RuntimeError('private processes not healthy')
                    return
                time.sleep(.1)
            raise RuntimeError('private process startup timeout')
        except BaseException:
            self.stop()
            raise

    def idle(self):
        from proctor import ledger_contract, project_update
        if not self.healthy():
            raise RuntimeError('private processes not healthy')
        snapshot = ledger_contract.inspect_ledger(self.ledger, project_update.schema(self.runtime / 'proctor'))
        if any(snapshot['busy'].values()):
            raise RuntimeError('private registry is not idle')

    def healthy(self):
        try:
            current = self.ledger.stat()
            if not (self.ready and len(self.processes) == 2 and all(p.poll() is None for p in self.processes)
                    and self.identity == [current.st_dev, current.st_ino]):
                return False
            for role, stream in self.logs.items():
                stream.flush()
                with open(stream.name, encoding='utf-8', errors='replace') as source:
                    source.seek(self.offsets[role])
                    lines = [line.split('ACTIVATION_CHILD ', 1)[1]
                             for line in source.read().splitlines() if line.startswith('ACTIVATION_CHILD ')]
                if lines != [self.markers[role]]:
                    return False
            return True
        except (OSError, KeyError):
            return False

    def stop(self):
        self.ready = False
        for proc in self.processes:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        for proc in list(self.processes):
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait(timeout=15)
            self.processes.remove(proc)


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


def run_host(receipt_path, rehearse_start_crash=False, staged_release=None, prior_package=None, prior_release=None, limited_backup=None):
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
    job_ids = []
    receipt = None
    activation_done = False
    activation_observations = {}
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
            (project / 'project.toml').write_text(project_config(source, activation=prior_package is not None))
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
                    services = PrivateServices(runtime, state / 'db/proctor.db',
                                               {'supervisor': log, 'broker': broker_log},
                                               {'supervisor': env, 'broker': broker_env}, processes)
                    from proctor.release import fingerprint
                    services.expected_generation = package_generation(prior_package)
                    if fingerprint(services.expected_generation) != prior_release:
                        raise ValueError('prior generation does not match release')
                    services.start()
                    services.expected_generation = None
                    first = processes[0]
                def execute_job(expected_release, observe=None):
                    nonlocal jid
                    if expected_release is not None:
                        verify_runtime(runtime, expected_release, env)
                    cli = [str(runtime / 'proctor' / 'cli.py')] if staged_release is not None else ['-m', 'proctor.cli']
                    submitted = cmd('runuser', '-u', 'proctor', '--', '/usr/bin/python3', *cli, '--json', 'submit', 'proctor-sample', 'Add a mock regression test', '--accept', 'The sample regression passes', '--harness', 'mock', '--mock', 'good', '--quiet', cwd=runtime, env=env, capture_output=True)
                    payload = json.loads(submitted.stdout)
                    jid = payload['id']
                    job_ids.append(jid)
                    if payload['state'] != 'queued':
                        raise RuntimeError(f'submit did not queue: {payload}')
                    if observe is not None:
                        observe(jid)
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
                        result = verified_receipt(conn, jid, state / 'repos' / 'proctor-sample.git', retired_attempt=retired_attempt, expected_release=expected_release)
                        if expected_release is not None:
                            verify_runtime(runtime, expected_release, env)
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
                        return result
                    finally:
                        conn.close()
                if prior_package is None:
                    receipt = execute_job(staged_release)
                else:
                    def revalidate(original, expected_release):
                        conn = db.connect_readonly(state / 'db/proctor.db')
                        try:
                            return verified_receipt(conn, original['job_id'], state / 'repos' / 'proctor-sample.git', expected_release=expected_release)
                        finally:
                            conn.close()
                    def acknowledge(original):
                        result = cmd('runuser', '-u', 'proctor', '--', '/usr/bin/python3', '-B',
                                     str(runtime / 'proctor/cli.py'), '--json', 'orch', 'handled',
                                     original['job_id'], '--outcome', 'noted', '--note', ACTIVATION_NOTE,
                                     cwd=runtime, env=env, capture_output=True)
                        if json.loads(result.stdout) != {'job': original['job_id'], 'outcome': 'noted'}:
                            raise RuntimeError('planner CLI acknowledgement mismatch')
                    receipt = checked_activation_lifecycle(runtime / 'proctor', candidate / 'proctor', etc, state,
                        prior_release, staged_release, root / 'backups', services, execute_job, revalidate, acknowledge,
                        evidence=activation_observations,
                        **({'limited_backup': limited_backup} if limited_backup is not None else {}))
                    activation_done = True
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
            failed = sys.exc_info()[0] is not None
            cleanup_job_containers(job_ids)
            cleanup_accounts(created, cmd)
            workspace.safe = prior_package is None or (activation_done and not failed)
    # Publish only after workspace cleanup: link a complete private file without
    # replacing an existing destination, even if another writer wins the race.
    evidence_line = None
    if activation_done:
        projected = activation_evidence(activation_observations)
        if (any(projected["jobs"][0][key] != receipt.get(key) for key in ("job_id", "candidate_sha", "check", "passed"))
                or projected["forward_release_sha256"] != staged_release
                or projected["reversal_release_sha256"] != prior_release):
            raise ValueError("activation evidence does not match receipt or release pins")
        evidence_line = json.dumps(projected, sort_keys=True)
    serialized = json.dumps(receipt, sort_keys=True) + '\n'
    fd, temporary = tempfile.mkstemp(prefix='.proctor-receipt-', dir=Path(receipt_path).parent)
    published = False
    try:
        with os.fdopen(fd, 'w') as out:
            if os.environ.get('SUDO_UID') and os.environ.get('SUDO_GID'):
                os.fchown(out.fileno(), int(os.environ['SUDO_UID']), int(os.environ['SUDO_GID']))
            out.write(serialized)
        os.link(temporary, receipt_path)
        published = True
    finally:
        try:
            os.unlink(temporary)
        except OSError:
            if not published:
                raise
            # Publication already succeeded; an orphaned complete private file
            # must not turn success into an exception after the commit point.
    print(serialized, end='')
    if evidence_line is not None:
        print('ACTIVATION_EVIDENCE ' + evidence_line, file=sys.stderr, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt', required=True, type=Path)
    parser.add_argument('--i-understand-this-host-is-disposable', action='store_true')
    parser.add_argument('--rehearse-start-crash', action='store_true', help='crash before first detached start and verify recovery')
    parser.add_argument('--staged-release', metavar='SHA256', help='start a private staged runtime pinned to this flat Python release digest')
    parser.add_argument('--activate-from-package', type=Path, help='reviewed prior flat proctor package (absolute path)')
    parser.add_argument('--activate-from-release', metavar='SHA256', help='approved prior package digest')
    parser.add_argument('--low-space-backup', type=Path, help='private empty limited backup directory on a separate filesystem')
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
    if args.low_space_backup is not None and (args.activate_from_package is None or not args.low_space_backup.is_absolute()):
        parser.error('low-space backup requires activation and an absolute path')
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
                 prior_package=args.activate_from_package, prior_release=args.activate_from_release,
                 **({'limited_backup': args.low_space_backup} if args.low_space_backup is not None else {}))


if __name__ == '__main__':
    main()
