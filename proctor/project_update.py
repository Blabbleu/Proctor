"""Compare reviewed, same-layout Python releases against a single persistent registry.

Never import an arbitrary candidate into the operator's Python interpreter.
The input pin authorizes executing a *reviewed* release, not a sandbox.
"""
import ast
import contextlib
import ctypes
import fcntl
import hashlib
import json
import os
import pwd
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from .release import fingerprint, release_id

REQUIRED = {'common.py', 'db.py', 'supervisor.py', 'broker.py', 'harness.py', 'cli.py', 'orch.py'}
GUARD_SHA256 = '3db24f37eef8e3f53816d9443486b52b9e3b5e283e617c4e10b539657eafa504'


def guarded(package):
    return ((package/'commands.py').is_file() and
            hashlib.sha256((package/'cli.py').read_bytes()).hexdigest() == GUARD_SHA256)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def payload(path):
    check(path.name in ('proctor', 'swe_pilot') and path.resolve() == path.absolute(), 'invalid package path')
    names = set()
    for p in path.iterdir():
        if p.name == '__pycache__' and not p.is_symlink() and p.is_dir():
            continue
        st = p.lstat()
        check(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= 2_000_000
              and re.fullmatch(r'[a-zA-Z_][a-zA-Z_0-9]*[.]py', p.name), 'unexpected package entry')
        names.add(p.name)
        compile(p.read_bytes(), p.name, 'exec')
    check(REQUIRED <= names, 'incomplete runtime')
    check((path / "cli.py").read_bytes() != STUB, "maintenance in progress: inspect the previous receipt")
    return release_id(path)


def schema(package):
    for node in ast.parse((package / 'db.py').read_bytes()).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'SCHEMA' for t in node.targets):
            value = ast.literal_eval(node.value)
            check(isinstance(value, str), 'nonliteral schema')
            return value
    raise ValueError('schema not found')


# Use a separate process per version. No gateway credentials, no Docker group,
# no imports from the calling directory, no service startup or ledger open.
PROBE = """
import sys, json, importlib.util, pathlib
path=pathlib.Path(sys.argv[1])/'common.py'
spec=importlib.util.spec_from_file_location('project_reader', path)
m=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=m
spec.loader.exec_module(m)
assert m.ETC == pathlib.Path(sys.argv[2]) and m.STATE == pathlib.Path(sys.argv[3])
projects={name:m.load_project(name) for name in m.list_projects()}
print(json.dumps([projects, m.load_settings()], sort_keys=True, default=str, allow_nan=False))
"""


def effective(path, etc, state):
    prefix, user = ('SWE', 'swe') if path.name == 'swe_pilot' else ('PROCTOR', 'proctor')
    env = {'PATH':'/usr/bin:/bin', prefix+'_ETC':str(etc), prefix+'_STATE':str(state)}
    user_id = group_id = groups = None
    if os.geteuid() == 0:
        account = pwd.getpwnam(user)
        user_id, group_id, groups = account.pw_uid, account.pw_gid, []
    result = subprocess.run([sys.executable, '-IB', '-X', 'pycache_prefix=/dev/null', '-c',
                             PROBE, str(path), str(etc), str(state)], env=env, cwd='/', timeout=15,
                            stdin=subprocess.DEVNULL, capture_output=True, user=user_id, group=group_id, extra_groups=groups)
    check(result.returncode == 0, 'project or settings reader rejected this installation: ' + str(path))
    return json.loads(result.stdout)


def changes(a, b, prefix=''):
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(a.keys() | b.keys()):
            field = prefix + '.' + key if prefix else key
            if key not in a or key not in b:
                yield field
            else:
                yield from changes(a[key], b[key], field)
    elif fingerprint(a) != fingerprint(b):
        yield prefix


def compare(current, candidate, etc, state, expected, _settings_snapshot=None):
    check(current.name == candidate.name, 'different instance layouts require a bridge')
    before = payload(current)
    after = payload(candidate)
    check(after == expected, 'candidate digest changed')
    check(schema(current) == schema(candidate), 'ledger migration required')
    projects, settings = effective(current, etc, state)
    future, config = effective(candidate, etc, state)
    inventory = sorted(p.name for p in (etc / 'projects').iterdir() if p.is_dir())
    check(inventory == sorted(projects) == sorted(future), 'registration missing or unexpected')
    check(all(p['id'] == key == future[key]['id'] for key,p in projects.items()), 'project identity changed')
    check(payload(candidate) == expected and payload(current) == before, 'source changed during comparison')
    if _settings_snapshot is not None:
        _settings_snapshot.append(settings)
    return dict(current=before, target=after, projects=inventory, policy_sha256=fingerprint([projects, settings]),
                policy_changes=list(changes(projects, future)) + list(changes(settings, config, 'settings')))

def optional_support(package):
    """Read declarations as literals, never execute candidate code."""
    path = package / 'ledger_support.py'
    if not path.exists():
        return None
    nodes = ast.parse(path.read_bytes()).body
    if nodes and isinstance(nodes[0], ast.Expr) and isinstance(nodes[0].value, ast.Constant) and isinstance(nodes[0].value.value, str):
        nodes = nodes[1:]
    check(len(nodes) == 1 and isinstance(nodes[0], ast.Assign) and len(nodes[0].targets) == 1
          and isinstance(nodes[0].targets[0], ast.Name) and nodes[0].targets[0].id == 'LEDGER_SUPPORT'
          and isinstance(nodes[0].value, ast.Tuple)
          and all(isinstance(item, ast.Constant) and isinstance(item.value, str) for item in nodes[0].value.elts),
          'invalid ledger support declaration')
    try:
        value = ast.literal_eval(nodes[0].value)
    except (ValueError, TypeError, SyntaxError) as exc:
        raise ValueError('invalid ledger support declaration') from exc
    check(isinstance(value, tuple) and all(isinstance(v, str) for v in value) and
          len(set(value)) == len(value), 'invalid ledger support declaration')
    from .ledger_contract import OPTIONAL
    check(set(value) <= set(OPTIONAL), 'unknown ledger support declaration')
    return set(value)


def ledger_path(current, state):
    return state / 'db' / ('swe.db' if current.name == 'swe_pilot' else 'proctor.db')


class StorageDeferred(ValueError):
    """Capacity is insufficient or cannot be established safely."""


def require_storage(report, message):
    if not report['sufficient']:
        raise StorageDeferred(message)


def _existing_directory(path):
    """Locate the filesystem of a not-yet-created destination, without writes."""
    path = path.absolute()
    while not path.exists():
        check(path != path.parent, 'storage destination unavailable')
        path = path.parent
    check(path.is_dir() and path.resolve() == path, 'storage destination indirect or not a directory')
    return path


def _archive_size(root):
    # Tar stores logical file contents (including sparse holes), names, ACLs and
    # xattrs. Reject special files rather than reading devices or guessing.
    total = 0
    stack = [root]
    while stack:
        path = stack.pop()
        st = path.lstat()
        check(stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode),
              'storage estimate: unsupported archive entry')
        attrs = sum(len(os.fsencode(name)) + len(os.getxattr(path, name, follow_symlinks=False))
                    for name in os.listxattr(path, follow_symlinks=False))
        total += (st.st_size if stat.S_ISREG(st.st_mode) else 0) + 16384 + 2 * attrs
        if stat.S_ISDIR(st.st_mode):
            with os.scandir(path) as entries:
                stack.extend(Path(entry.path) for entry in entries)
    return total


def storage_preflight(current, candidate, etc, state, backups, staged=False, backup_done=False):
    """Conservative additional space by filesystem; no filesystem writes."""
    try:
        ledger = ledger_path(current, state)
        db_stat = ledger.lstat()
        check(stat.S_ISREG(db_stat.st_mode), 'storage ledger is not regular')
        db_bytes = db_stat.st_size
        wal = Path(str(ledger) + '-wal')
        try:
            wal_stat = wal.lstat()
        except FileNotFoundError:
            wal_bytes = 0
        else:
            check(stat.S_ISREG(wal_stat.st_mode), 'storage WAL is not regular')
            wal_bytes = wal_stat.st_size
        check(db_bytes > 0 and wal_bytes >= 0, 'storage ledger size unknown')
        snapshot = db_bytes + wal_bytes
        archive = _archive_size(etc) + _archive_size(state/'orch') + 10240
        package_files = list(candidate.glob('*.py'))
        stage_bytes = 0 if staged else sum(p.stat().st_size + 16384 for p in package_files) + 65536
        # WAL may grow during fencing/recovery. Keep room for a further complete
        # database copy for manual recovery; never restore that copy automatically.
        costs = [(current.parent, stage_bytes, 8 + len(package_files)),
                 (backups, snapshot + (0 if backup_done else snapshot + archive) + 2*1024*1024, 8),
                 (ledger.parent, 2*snapshot + 16*1024*1024, 8)]
        groups = {}
        observations = []
        for destination, amount, inodes in costs:
            directory = _existing_directory(destination)
            st, fs = directory.stat(), os.statvfs(directory)
            check(fs.f_frsize > 0 and fs.f_blocks > 0 and fs.f_files > 0 and
                  fs.f_bavail >= 0 and fs.f_favail >= 0, 'storage capacity unknown')
            observations.append((destination, amount, inodes, st, fs))
        unknown_identity = any(getattr(fs, 'f_fsid', None) is None for _, _, _, _, fs in observations)
        for destination, amount, inodes, st, fs in observations:
            fsid = getattr(fs, 'f_fsid', None)
            key = ('conservative', 0) if unknown_identity else ('fsid', fsid)
            item = groups.setdefault(key, {'paths': [], 'needed': 0, 'inodes': 0,
                                                 'device': st.st_dev, 'filesystem_id': None if unknown_identity else fsid,
                                                 'available': fs.f_bavail * fs.f_frsize,
                                                 'available_inodes': fs.f_favail})
            item['paths'].append(str(destination))
            item['needed'] += amount
            item['inodes'] += inodes
            item['available'] = min(item['available'], fs.f_bavail * fs.f_frsize)
            item['available_inodes'] = min(item['available_inodes'], fs.f_favail)
        filesystems = []
        for _, item in sorted(groups.items()):
            item['reserve'] = max(64*1024*1024, (item['needed'] + 3)//4)
            item['inode_reserve'] = max(128, (item['inodes'] + 3)//4)
            item['sufficient'] = (item['available'] >= item['needed'] + item['reserve'] and
                                  item['available_inodes'] >= item['inodes'] + item['inode_reserve'])
            filesystems.append(item)
        return {'sufficient': all(item['sufficient'] for item in filesystems),
                'filesystems': filesystems, 'ledger_bytes': db_bytes, 'wal_bytes': wal_bytes,
                'archive_bytes': archive, 'staged': staged}
    except (OSError, ValueError, OverflowError) as exc:
        return {'sufficient': False, 'error': 'storage capacity or estimate unavailable: ' + str(exc)}


def skill_bundle_status(current, candidate, pins, historical_pins):
    """Verify the bundle beside the live slot using this updater's verifier."""
    report = dict(pins=pins, historical_pins=historical_pins, verified=False, manifest=None)
    if not pins and not historical_pins:
        return report
    try:
        from . import portable_skills
        for module in ('skill_pin.py', 'portable_skills.py'):
            trusted = Path(__file__).with_name(module).read_bytes()
            if any((package / module).read_bytes() != trusted for package in (current, candidate)):
                return report
        _, raw = portable_skills.verify_bundle(current.parent / 'skills')
        digest = portable_skills.digest(raw)
        report.update(manifest=digest, verified=all(pin == digest for pin in pins))
    except Exception:
        # Unverifiable is never permission to switch.
        return report
    return report


def recheck_skills(current, other, approved, phase):
    saved = approved['skill_bundle']
    check(skill_bundle_status(current, other, saved['pins'], saved['historical_pins']) == saved,
          'workflow skill bundle unavailable ' + phase)


def plan(current, candidate, etc, state, expected, backups=Path('/var/backups'), staged=False):
    from .ledger_contract import inspect_ledger, parse_planner_state
    snapshot = []
    result = compare(current, candidate, etc, state, expected, snapshot)
    path = ledger_path(current, state)
    check(path.is_file() and path.resolve() == path.absolute(), 'ledger missing or indirect')
    busy = {}
    planner_states = {}
    orch = state / 'orch'
    for directory in orch.iterdir():
        check(directory.is_dir() and not directory.is_symlink() and directory.name in result['projects'],
              'unexpected planner directory')
        saved = directory / 'state.json'
        if saved.exists():
            check(not saved.is_symlink() and saved.is_file() and saved.stat().st_size <= 16_000_000,
                  'invalid planner state')
            record = parse_planner_state(saved.read_bytes())
            planner_states[directory.name] = record
            if 'workflow_pending' in record:
                busy['workflow_pending'] = busy.get('workflow_pending', 0) + 1
    settings = snapshot[0]
    ledger = inspect_ledger(path, schema(current), planner_states, settings)
    if settings.get('workflow_disk_capacity') is not None or 'workflow-capacity-v1' in ledger['optional']:
        try:
            for module in ('disk_capacity.py', 'capacity_release.py'):
                trusted = Path(__file__).with_name(module).read_bytes()
                check(all((package/module).read_bytes() == trusted for package in (current, candidate)),
                      'capacity implementation differs from trusted updater: ' + module)
        except OSError as exc:
            raise ValueError('capacity policy implementation unavailable') from exc
    supports = [optional_support(package) for package in (current, candidate)]
    if supports == [None, None]:
        # A declaration-free baseline is safe for a no-op only; a switch could
        # create tables whose reverse compatibility cannot be established.
        check(result['current'] == result['target'] and not ledger['optional'],
              'legacy package support requires offline migration')
    else:
        check(None not in supports and supports[0] == supports[1],
              'package support capabilities do not match for reversal')
        check(set(ledger['optional']) <= supports[0],
              'package does not declare support for ledger schema')
    busy.update({k:v for k,v in ledger['busy'].items() if v})
    storage = storage_preflight(current, candidate, etc, state, backups, staged)
    pins = ledger['skill_pins']
    bundle = skill_bundle_status(current, candidate, pins, ledger['historical_pins'])
    bundle_ready = bundle['verified'] or not (pins or ledger['historical_pins'])
    status = ('blocked' if result['policy_changes'] else 'deferred' if not bundle_ready
              else 'current' if result['current'] == expected else 'busy' if busy
              else 'deferred' if not storage['sufficient'] else 'compatible')
    return dict(result, status=status, busy=busy, rows=ledger['counts'], schema_sha256=ledger['schema_sha256'],
                storage=storage, skill_bundle=bundle, admission_guard={'installed':guarded(current),'candidate':guarded(candidate)})


def exchange(left, right):
    # One namespace operation, even on interruption. No symlinks or partial tree.
    fn = ctypes.CDLL(None, use_errno=True).renameat2
    if fn(-100, os.fsencode(left), -100, os.fsencode(right), 2):
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))
    for parent in {left.parent, right.parent}:
        fd = os.open(parent, os.O_DIRECTORY | os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


@contextlib.contextmanager
def lock(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as handle:
        check(stat.S_ISREG(os.fstat(fd).st_mode), 'invalid lock')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield handle


@contextlib.contextmanager
def exclusive(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield
        db.execute('COMMIT')
    finally:
        if db.in_transaction:
            db.execute('ROLLBACK')


def fence(conn, enable):
    for table in ('jobs', 'tokens', 'requests'):
        for verb in ('insert','update','delete'):
            name = f'proctor_updating_{table}_{verb}'
            conn.execute(f"create trigger {name} before {verb} on {table} begin select raise(abort,'maintenance'); end"
                         if enable else f'drop trigger {name}')


def contents(conn):
    tables = conn.execute("select name from sqlite_master where type='table' order by name")
    result = {}
    for name, in tables:
        check(re.fullmatch('[a-z_]+',name), 'unexpected table')
        h = hashlib.sha256()
        for row in conn.execute(f'select * from {name} order by rowid'):
            h.update(repr(tuple(row)).encode() + b'\0')
        result[name] = h.hexdigest()
    return result


def verify_files(directory, etc, state, save=False):
    args = ['tar', '--acls', '--xattrs', '-cpf', str(directory/'policies.tar'), '-C', '/',
            str(etc.absolute().relative_to('/')), str((state/'orch').absolute().relative_to('/'))]
    if save:
        subprocess.run(args, check=True, timeout=60)
    subprocess.run(['tar','-df',str(directory/'policies.tar'),'-C','/'], check=True, timeout=60)


def backup(source, directory, etc, state):
    with contextlib.closing(sqlite3.connect(directory / 'ledger.sqlite')) as out:
        source.backup(out)
        check(out.execute('pragma integrity_check').fetchall() == [('ok',)] and not
              out.execute('pragma foreign_key_check').fetchall(), 'backup failed verification')
        original = contents(out)
    check(contents(source) == original, 'snapshot changed')
    verify_files(directory, etc, state, save=True)
    return original


def evidence_digest(directory_fd, name):
    """Hash a stable regular recovery file without following its final symlink."""
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
        try:
            before = os.fstat(fd)
            check(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, 'invalid recovery evidence')
            digest = hashlib.sha256()
            remaining = before.st_size
            while remaining:
                block = os.read(fd, min(remaining, 1024 * 1024))
                check(block, 'recovery evidence changed')
                digest.update(block)
                remaining -= len(block)
            check(not os.read(fd, 1), 'recovery evidence changed')
            after = os.fstat(fd)
            named = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
            identity = lambda st: (st.st_dev, st.st_ino, st.st_mode, st.st_nlink,
                                   st.st_size, st.st_mtime_ns, st.st_ctime_ns)
            check(identity(before) == identity(after) == identity(named), 'recovery evidence changed')
            return identity(after), digest.digest()
        finally:
            os.close(fd)
    except OSError as exc:
        raise ValueError('recovery evidence unavailable') from exc


def evidence_snapshot(directory, directory_fd):
    try:
        opened = os.fstat(directory_fd)
        named = directory.lstat()
        check(stat.S_ISDIR(named.st_mode) and (opened.st_dev, opened.st_ino) ==
              (named.st_dev, named.st_ino), 'recovery directory changed')
        return tuple(evidence_digest(directory_fd, name) for name in ('ledger.sqlite', 'policies.tar'))
    except OSError as exc:
        raise ValueError('recovery evidence unavailable') from exc


def standard_metadata(path, mode):
    st = path.lstat()
    check(not stat.S_ISLNK(st.st_mode) and stat.S_IMODE(st.st_mode) == mode
          and st.st_uid == os.geteuid() and st.st_gid == os.getegid()
          and not os.listxattr(path, follow_symlinks=False),
          'nonstandard security metadata: ' + str(path))


def package_metadata(package):
    standard_metadata(package, 0o755)
    # Bytecode is never staged, copied or chmodded. It stays with the old
    # directory and the interpreter regenerates it under the service umask.
    for p in package.iterdir():
        if p.name == '__pycache__' and not p.is_symlink() and p.is_dir():
            continue
        standard_metadata(p, 0o644)


def stage(package, target):
    target.mkdir(mode=0o755)
    for src in package.glob('*.py'):
        dest = target / src.name
        with dest.open('xb') as f:
            f.write(src.read_bytes())
            os.fchmod(f.fileno(), 0o644)
            f.flush()
            os.fsync(f.fileno())
    target.chmod(0o755)


STUB = b'import sys\nsys.exit(75)  # Proctor update: retry shortly\n'


def activate(current, candidate, etc, state, source, expected, backups, services):
    """One operator, one installation. Never restore a previous database."""
    info = plan(current, candidate, etc, state, expected, backups)
    if info['status'] == 'current':
        return info
    check(info['current'] == source, 'another release is active')
    require_storage(info['storage'], 'storage preflight deferred')
    check(info['status'] == 'compatible', 'upgrade ' + info['status'])
    package_metadata(current)
    # Only this reviewed admission protocol is eligible for an online switch.
    # Installing it on an older runtime requires separately coordinated downtime.
    for package in (current, candidate):
        check(guarded(package), 'unguarded or unrecognized CLI; coordinated bootstrap required')
    path = ledger_path(current, state)
    backups.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.ExitStack() as stack:
        slot_fd = os.open(current.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, slot_fd)
        fcntl.flock(slot_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stack.enter_context(lock(current / 'supervisor.py'))
        for project in info['projects']:
            directory = state / 'orch' / project
            if directory.exists():
                stack.enter_context(lock(directory / '.lock'))
        services.idle()
        fresh = plan(current, candidate, etc, state, expected, backups)
        require_storage(fresh['storage'], 'storage preflight deferred')
        check({k:v for k,v in fresh.items() if k != 'storage'} ==
              {k:v for k,v in info.items() if k != 'storage'}, 'plan changed')
        directory = Path(tempfile.mkdtemp(prefix='update-', dir=backups))
        standard_metadata(directory, 0o700)
        # Staging must be on the same mount. Retain the previous, complete
        # package outside the private ledger backup for a verified reverse plan.
        slot = Path(tempfile.mkdtemp(prefix='.release-', dir=current.parent))
        slot.chmod(0o755)
        standard_metadata(slot, 0o755)
        staged = slot / current.name
        stage(candidate, staged)
        package_metadata(staged)
        check(payload(staged) == expected, 'staged payload mismatch')
        previous = slot / 'previous-cli'
        incoming = slot / 'next-cli'
        for p in [previous, incoming]:
            p.write_bytes(STUB)
            p.chmod(0o644)
            standard_metadata(p, 0o644)
        package_metadata(current)
        package_metadata(staged)
        exchange(incoming, staged / 'cli.py')
        writer = stack.enter_context(contextlib.closing(sqlite3.connect(path.as_uri()+'?mode=rw', uri=True, isolation_level=None)))
        reader = stack.enter_context(contextlib.closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, isolation_level=None)))
        reader.execute('pragma query_only=on')
        check(reader.execute('pragma journal_mode').fetchone()[0] == 'wal', 'expected WAL ledger')
        approved = dict(info)
        info.update(previous=str(staged), backup=str(directory))
        def note(status):
            info['status'] = status
            tmp = directory / 'progress.tmp'
            tmp.write_text(json.dumps(info, sort_keys=True, indent=2))
            os.replace(tmp, directory/'receipt.json')
        note('prepared')
        gated = stopping = False
        try:
            with exclusive(writer):
                fresh = plan(current, candidate, etc, state, expected, backups, staged=True)
                require_storage(fresh['storage'], 'storage preflight deferred before fencing')
                check({k:v for k,v in fresh.items() if k != 'storage'} ==
                      {k:v for k,v in approved.items() if k != 'storage'},
                      'unexpected plan before fencing')
                standard_metadata(slot, 0o755)
                standard_metadata(directory, 0o700)
                standard_metadata(previous, 0o644)
                standard_metadata(incoming, 0o644)
                package_metadata(current)
                package_metadata(staged)
                exchange(previous, current / 'cli.py')
                original = backup(reader, directory, etc, state)
                evidence_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                stack.callback(os.close, evidence_fd)
                evidence = evidence_snapshot(directory, evidence_fd)
                services.idle()
                remaining = storage_preflight(current, candidate, etc, state, backups,
                                              staged=True, backup_done=True)
                require_storage(remaining, 'storage preflight deferred before stop')
                check(evidence_snapshot(directory, evidence_fd) == evidence, 'recovery evidence changed before stop')
                fence(writer, True)
            gated = True
            note('fenced')
            stopping = True
            services.stop()
            with lock(state/'run/supervisor.lock'), exclusive(writer):
                check(contents(reader) == original, 'ledger changed during drain')
                check(evidence_snapshot(directory, evidence_fd) == evidence, 'recovery evidence changed before switch')
                verify_files(directory, etc, state)
                standard_metadata(slot, 0o755)
                standard_metadata(previous, 0o644)
                standard_metadata(incoming, 0o644)
                package_metadata(current)
                package_metadata(staged)
                recheck_skills(current, staged, approved, 'before switch')
                check(evidence_snapshot(directory, evidence_fd) == evidence, 'recovery evidence changed before switch')
                exchange(current, staged)
                exchange(previous, staged/'cli.py')
                check(payload(staged) == source, 'old package drift')
            note('switched')
            services.start()
            check(services.healthy(), 'new runtime not healthy')
            with exclusive(writer):
                check(contents(reader) == original, 'unexpected writes at startup')
                check(evidence_snapshot(directory, evidence_fd) == evidence, 'recovery evidence changed before reopening')
                verify_files(directory, etc, state)
                check(fingerprint(effective(current, etc, state)) == info['policy_sha256'], 'policy changed at restart')
                exchange(incoming, current/'cli.py')
                try:
                    check(payload(current) == expected, 'installed package drift')
                    recheck_skills(current, staged, approved, 'before reopening')
                    check(evidence_snapshot(directory, evidence_fd) == evidence, 'recovery evidence changed before reopening')
                    fence(writer, False)
                except BaseException:
                    exchange(incoming, current/'cli.py')
                    raise
            note('updated')
            return info
        except BaseException:
            if not stopping:
                if gated:
                    with exclusive(writer):
                        fence(writer, False)
                if (current/'cli.py').read_bytes() == STUB:
                    exchange(previous, current/'cli.py')
                note('aborted')
            else:
                note('hold')
            raise
