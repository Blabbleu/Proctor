#!/usr/bin/env python3
"""Trusted non-root disposable fixture intake, separate from the ordinary CLI.

This is not a sandbox, production dispatcher, or authorization. The caller owns
all paths, the ledger, the Git source and any daemon exclusively. Start in a
fresh interpreter; never point it at an installed or live environment.
"""
import argparse
import contextlib
import hashlib
import grp
import pwd
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _connect(root):
    conn = sqlite3.connect(root / 'state/db/proctor.db', isolation_level=None)
    conn.row_factory = sqlite3.Row
    return conn


def _reviewed_image_preflight(image_id, inspect):
    """Verify an externally reviewed full local image ID without build or pull."""
    if type(image_id) is not str or re.fullmatch(r'sha256:[0-9a-f]{64}', image_id) is None:
        raise ValueError('full reviewed runner image ID required')
    try:
        result = inspect('image', 'inspect', '--format', '{{.Id}}', image_id, timeout=5)
        if result.returncode != 0 or result.stdout not in (image_id, image_id + '\n'):
            raise ValueError('reviewed runner image unavailable or mismatched')
    except (OSError, subprocess.SubprocessError, AttributeError, TypeError) as exc:
        raise ValueError('reviewed runner image inspection failed') from exc
    return image_id


def _fixture_runner_uid():
    """Select the same fixed synthetic UID for preflight and settings."""
    return 424241 if os.geteuid() != 424241 else 424242


def _docker_identity_preflight(runner_uid):
    """Hold before admission unless the disposable service identity is usable."""
    if type(runner_uid) is not int or not 0 < runner_uid < 2**32 - 1 or runner_uid == os.geteuid():
        raise ValueError('invalid fixture runner UID')
    try:
        group = grp.getgrnam('proctor')
        gid = group.gr_gid
        if (group.gr_name != 'proctor' or type(gid) is not int or not 0 < gid < 2**32 - 1
                or gid != os.getegid()):
            raise ValueError('invalid proctor service group or effective GID')
    except (KeyError, OSError, AttributeError, OverflowError) as exc:
        raise ValueError('proctor service group unavailable') from exc
    try:
        pwd.getpwuid(runner_uid)
    except KeyError:
        return
    except (OSError, OverflowError) as exc:
        raise ValueError('runner UID lookup unavailable') from exc
    raise ValueError('fixture runner UID already allocated')


def prepare(root, *, runner_uid=None, reviewed_image_id=None):
    """Create the fixed source, admit two jobs and stage their mock handoff.

    root must be a new, empty, private directory. This function changes the
    process environment and must run before importing any proctor modules.
    """
    root = Path(root)
    if runner_uid is None:
        runner_uid = _fixture_runner_uid()
    if type(runner_uid) is not int or not 0 < runner_uid < 2**32 - 1 or runner_uid == os.geteuid():
        raise ValueError('invalid fixture runner UID')
    if reviewed_image_id is not None and (type(reviewed_image_id) is not str or re.fullmatch(r'sha256:[0-9a-f]{64}', reviewed_image_id) is None):
        raise ValueError('full reviewed runner image ID required')
    if os.geteuid() == 0 or any(k == 'proctor' or k.startswith('proctor.') for k in sys.modules):
        raise ValueError('requires non-root fresh interpreter')
    if (not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir()
            or root.stat().st_uid != os.geteuid() or stat.S_IMODE(root.stat().st_mode) != 0o700
            or any(root.iterdir())):
        raise ValueError('requires empty private canonical root')
    for key in list(os.environ):
        if key.startswith('GIT_'):
            del os.environ[key]
    for name in ('home', 'tmp', 'etc', 'state'):
        (root / name).mkdir(mode=0o700)
    for name in ('jobs', 'build'):
        (root / 'state' / name).mkdir(mode=0o700)
    os.environ.update(HOME=str(root/'home'), TMPDIR=str(root/'tmp'),
                      PROCTOR_ETC=str(root/'etc'), PROCTOR_STATE=str(root/'state'))
    tempfile.tempdir = str(root/'tmp')
    from proctor import common, db, disk_capacity, orch, portable_skills, workflow
    from proctor.mock_handoff import stage
    from proctor.pair_proof import PairProof

    shutil.copytree(ROOT/'config', root/'etc', dirs_exist_ok=True)
    with (root/'etc/settings.toml').open('a') as f:
        f.write(f'\n[runner]\nuid = {runner_uid}\nmin_free_disk_gb = 10\n'
                + (f'reviewed_image_id = "{reviewed_image_id}"\n' if reviewed_image_id is not None else '') +
                '\n[harness]\nclaude_binary = "/bin/false"\n'
                '\n[workflow_disk_capacity]\nenabled = true\nisolated_lab = true\n'
                'worker_gib = 3\nvalidation_gib = 2\nintegration_gib = 1\n')
    source = root/'source'
    source.mkdir(mode=0o700)
    project_file = root/'etc/projects/example/project.toml'
    text = project_file.read_text().replace('/srv/projects/example', str(source)).replace('enabled = false', 'enabled = true')
    text = 'prepare = ["true"]\n' + text
    text += ('\nday_gap_hours = 0\n[roles.title]\nbrief = "orchestrator.md"\npaths = ["title.py"]\n'
             '[roles.company]\nbrief = "orchestrator.md"\npaths = ["company.py"]\n'
             '[[checks]]\nname = "registered"\ncommand = "git diff --quiet && git diff --cached --quiet && python3 -m py_compile title.py company.py"\nrequired = true\n')
    project_file.write_text(text)
    def git(*args):
        return subprocess.run(['/usr/bin/git', '-C', str(source), *args], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30).stdout.decode().strip()
    git('init', '-q', '-b', 'main')
    git('config', 'user.name', 'Offline Lab')
    git('config', 'user.email', 'lab@localhost')
    for role in ('title', 'company'):
        (source/(role+'.py')).write_text('def normalize(value):\n    return value\n')
    git('add', '.')
    git('commit', '-qm', 'hand-authored fixture base')
    base = git('rev-parse', 'HEAD')
    project, settings = common.load_project('example'), common.load_settings()
    _, manifest_raw = portable_skills.verify_bundle(ROOT/'skills')
    definition = {'project': 'example', 'skill_manifest_sha256': portable_skills.digest(manifest_raw),
                  'nodes': [{'id': role, 'role': role, 'title': 'Normalize '+role,
                             'goal': 'Normalize whitespace in the '+role+' field',
                             'accept': ['Collapse whitespace and trim ends'], 'depends_on': []}
                            for role in ('title', 'company')]}
    (root/'state/db').mkdir()
    conn = _connect(root)
    try:
        db.init(conn)
        st = source.stat()
        pin = {'digest': workflow.definition_hash(definition), 'nodes': ['title', 'company'],
               'source': str(source), 'source_identity': [st.st_dev, st.st_ino], 'base': base,
               'project_sha256': hashlib.sha256(json.dumps(project, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}
        ids, measurements = [], []
        for node in definition['nodes']:
            measurements.append(disk_capacity.available_bytes())
            ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'],
                                    role=node['role'], harness='mock', model=None, mock='good', force=False, json=True,
                                    workflow_definition=definition, workflow_node=node['id'],
                                    workflow_key=workflow.node_key(workflow.definition_hash(definition), node['id']))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                orch.cmd_submit(ns, conn, **({'lab_pin': pin} if ids else {}))
            ids.append(json.loads(out.getvalue())['id'])
        handoff = stage(conn, PairProof(definition, project, base, ids), settings)
        return {'root': str(root), 'base': base, 'jobs': ids, 'definition': definition,
                'reviewed_image_id': reviewed_image_id,
                'project': project, 'handoff': handoff, 'measurements': measurements}
    finally:
        conn.close()


def _check_reviewed_pin(context, settings):
    """Check the caller's reviewed ID against the handoff's settings."""
    expected = context.get('reviewed_image_id')
    runner = settings.get('runner') if isinstance(settings, dict) else None
    actual = runner.get('reviewed_image_id') if isinstance(runner, dict) else None
    if expected is None and actual is None:
        return  # Legacy non-Docker fixture APIs do not carry an image pin.
    if (type(expected) is not str or re.fullmatch(r'sha256:[0-9a-f]{64}', expected) is None
            or actual != expected):
        raise ValueError('reviewed runner image pin changed')


def reopen(context):
    """Independently reopen and revalidate the pinned handoff and real claims."""
    from proctor import common, disk_capacity
    from proctor.mock_handoff import reopen as reopen_handoff
    root = Path(context['root'])
    settings = common.load_settings()
    _check_reviewed_pin(context, settings)
    conn = _connect(root)
    try:
        ids = reopen_handoff(conn, context['handoff'], context['definition'], context['project'],
                             context['base'], settings)
        if list(ids) != context['jobs']:
            raise ValueError('handoff identity changed')
        claims = {r['job']: r['bytes'] for r in conn.execute('SELECT job,bytes FROM workflow_disk_claims')}
        if set(claims) != set(ids):
            raise ValueError('claims changed')
        return {'jobs': list(ids), 'claims': claims, 'handoff': context['handoff'],
                'policy': json.loads(disk_capacity.policy(settings)),
                'available_bytes': disk_capacity.available_bytes()}
    finally:
        conn.close()


def _inventory_gate_class():
    """Use the real reconciliation path without permitting orphan cleanup."""
    from proctor.running_pair import RunningPairSupervisor

    class InventoryOnlyPair(RunningPairSupervisor):
        def startup_inventory(self, known):
            # Inspect all labelled containers, including ledger-known names.
            # Return unknown on any nonempty result so inherited reconciliation
            # never enters its removal branch, even if a later read changes.
            inventory = super().startup_inventory(set())
            return set() if inventory == set() else None

    return InventoryOnlyPair


def first_broker(context, *, disposable_ack=None):
    """Reopen, consume handoff and run only the bounded pair sync broker.

    Never launches a container. Daemon inventory is real; caller must use an
    exclusively owned disposable daemon and arrange any eventual runner access.
    On a hold, retain the lab intact and do not retry or repair it in place.
    """
    if type(disposable_ack) is not str or disposable_ack != 'I own this disposable Docker daemon':
        raise ValueError('explicit disposable Docker daemon acknowledgement required')
    from proctor import broker, common, db, lab_sync, private_git_lab
    from proctor.pair_proof import PairProof

    reopen(context)
    root = Path(context['root'])
    ids, source, base = context['jobs'], root/'source', context['base']
    store, xfer = root/'private', root/'xfer'
    store.mkdir(mode=0o700)
    xfer.mkdir(mode=0o700)
    controls = {}
    for jid in ids:
        path = root/('control-'+jid)
        path.mkdir(mode=0o750)
        path.chmod(0o750)
        controls[jid] = str(path)
    conn = _connect(root)
    side = sqlite3.connect(root/'side.sqlite', isolation_level=None)
    try:
        private_git_lab.init_ledger(side)
        identities = {jid: {'job': jid, 'project': 'example', 'source': str(source),
                            'base': base, 'branch': 'main'} for jid in ids}
        proof = PairProof(context['definition'], context['project'], base, ids)
        gate = _inventory_gate_class()(conn, side, store, identities, common.load_project, ids, proof,
                                     mock_skill_worker=True, handoff_digest=context['handoff'],
                                     jobfill_release_dirs=controls)
        if not gate.startup_reconcile():
            raise RuntimeError('daemon inventory unavailable; pair held')
        gate.tick()
        rows = [db.job(conn, jid) for jid in ids]
        if any(row is None or row['state'] != 'preparing' or row['step'] != 'sync' for row in rows):
            raise RuntimeError('pair admission held before sync')
        request_ids = tuple(db.meta(row)['sync_req'] for row in rows)
        st, gs = source.stat(), (source/'.git').stat()
        source_identity = {'path': str(source), 'dev': st.st_dev, 'ino': st.st_ino,
                           'common_dir': str(source/'.git'), 'common_dev': gs.st_dev,
                           'common_ino': gs.st_ino, 'xfer': str(xfer)}
        project_digest = hashlib.sha256(json.dumps(context['project'], sort_keys=True,
                                                 separators=(',', ':')).encode()).hexdigest()
        dispatch = lab_sync.OfflinePairDispatch(request_ids, identities, source_identity,
                                                common.load_project, project_digest)
        broker.broker_loop(lambda: conn, offline_pair=dispatch)
        transfers = []
        for jid, rid in zip(ids, request_ids):
            req = conn.execute('SELECT * FROM requests WHERE id=?', (rid,)).fetchone()
            if req is None or req['job_id'] != jid or req['kind'] != 'sync' or req['status'] != 'done':
                raise RuntimeError('bounded broker sync incomplete')
            result = json.loads(req['result'])
            if result.get('head') != base or result.get('remote') is not None or not lab_sync.verify_transfer(conn, jid, rid, result):
                raise RuntimeError('bounded broker transfer evidence invalid')
            evidence = conn.execute('SELECT size,sha256 FROM lab_sync_evidence WHERE job=? AND request=?', (jid, rid)).fetchone()
            transfers.append({'job': jid, 'request': rid, 'status': req['status'], 'head': result['head'],
                              'size': evidence['size'], 'sha256': evidence['sha256']})
        return {'handoff': context['handoff'], 'requests': transfers, 'boundary': 'broker-sync-complete'}
    finally:
        conn.close()
        side.close()


def _hosted_import_bundle(conn, root, bundle, identity):
    """Create only this hosted fixture's private Git store for its service GID."""
    from proctor import private_git_lab
    old = os.umask(0o027)
    try:
        return private_git_lab.import_bundle(conn, root, bundle, identity)
    finally:
        os.umask(old)


def _hosted_mirror_preflight(mirror):
    """Inspect the mounted tree only; never repair or follow its entries."""
    from proctor import private_git_lab
    mirror = private_git_lab._path(mirror)
    def check(path):
        st = os.lstat(path)
        directory = stat.S_ISDIR(st.st_mode)
        if (st.st_uid != os.geteuid() or st.st_gid != os.getegid()
                or st.st_mode & 0o027 or not st.st_mode & 0o040
                or (directory and not st.st_mode & 0o010)
                or (not directory and (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1))):
            raise ValueError('unsafe hosted mirror entry')
        return directory
    if not check(mirror):
        raise ValueError('hosted mirror is not a directory')
    def error(exc):
        raise ValueError('cannot inspect hosted mirror') from exc
    for current, dirs, files in os.walk(mirror, followlinks=False, onerror=error):
        for name in dirs + files:
            check(Path(current) / name)


def _hosted_input_preflight(directory, name):
    from proctor import private_git_lab
    directory = private_git_lab._path(directory)
    ds = os.lstat(directory)
    fs = os.lstat(directory / name)
    if (not stat.S_ISDIR(ds.st_mode) or ds.st_uid != os.geteuid() or ds.st_gid != os.getegid()
            or (name == 'checks.json' and ds.st_mode & 0o022)
            or ds.st_mode & 0o050 != 0o050 or not stat.S_ISREG(fs.st_mode)
            or fs.st_uid != os.geteuid() or fs.st_gid != os.getegid() or fs.st_nlink != 1
            or fs.st_mode & 0o027 or not fs.st_mode & 0o040):
        raise ValueError('unsafe hosted input')


def _hosted_check_mounts(args, mode):
    mounts = {}
    for index, arg in enumerate(args[:-1]):
        if arg == '-v':
            source, target, access = args[index + 1].rsplit(':', 2)
            if target in mounts:
                raise ValueError('duplicate hosted mount')
            mounts[target] = (source, access)
    if mode in ('clone', 'export', 'checks'):
        source, access = mounts['/mirror']
        if access != 'ro':
            raise ValueError('hosted mirror must be read-only')
        _hosted_mirror_preflight(source)
    if mode in ('export', 'worker', 'checks'):
        source, access = mounts['/job/in']
        if access != 'ro':
            raise ValueError('hosted inputs must be read-only')
        _hosted_input_preflight(source, 'checks.json' if mode == 'checks' else 'export-exclude.txt')


def _bind_hosted_storage(gate):
    from types import MethodType
    from proctor import private_git_lab
    from proctor.lab_supervisor import LabSupervisor
    from proctor.supervisor import Blocked, Supervisor, STATE
    from proctor.common import read_regular_bytes

    # These parent directories protect check evidence, unlike the writable
    # per-stage output and worker directories. Keep this fixture-local.
    def mkdir(self, p, mode=0o2775):
        p = Path(p)
        try:
            parts = p.relative_to(STATE / 'jobs').parts
        except ValueError:
            parts = ()
        if parts:
            jd = STATE / 'jobs' / parts[0]
            if not os.path.lexists(jd):
                jd.mkdir(mode=0o750, parents=True)
            if len(parts) >= 2 and parts[1] in ('in', 'out', 'in-stage'):
                parent = jd / parts[1]
                if not os.path.lexists(parent):
                    parent.mkdir(mode=0o750)
                if len(parts) == 2 or (parts[1] == 'in-stage' and len(parts) == 3):
                    mode = 0o750
        return Supervisor.mkdir(self, p, mode)

    aliases = {}
    def preflight(self, job, stage):
        try:
            if not isinstance(stage, str) or not stage or Path(stage).name != stage or stage in ('.', '..'):
                raise ValueError('invalid check stage')
            jd = private_git_lab._path(self.jdir(job['id']))
            for path in (jd, jd / 'in', jd / 'out', jd / 'in-stage', jd / 'check-pins'):
                if os.path.lexists(path):
                    st = os.lstat(path)
                    if (not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid()
                            or st.st_gid != os.getegid() or st.st_mode & 0o022):
                        raise ValueError('unsafe check parent')
            for path in (jd / 'in-stage' / stage, jd / 'in-stage' / (stage + '-hosted'),
                         jd / 'out' / stage, jd / 'in' / ('checks-' + stage + '.json'),
                         jd / 'check-pins' / (stage + '.json')):
                if os.path.lexists(path):
                    raise ValueError('existing check evidence')
            alias = jd / 'in' / 'checks.json'
            prior = aliases.get(job['id'])
            if prior is None:
                if os.path.lexists(alias):
                    raise ValueError('unexpected check alias')
            else:
                st = os.lstat(alias)
                if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
                        or st.st_uid != os.geteuid() or st.st_gid != os.getegid()
                        or st.st_mode & 0o027 or not st.st_mode & 0o040
                        or (st.st_dev, st.st_ino) != prior[:2]
                        or read_regular_bytes(alias, 2_000_000) != prior[2]):
                    raise ValueError('prior check alias changed')
        except (OSError, ValueError) as exc:
            raise Blocked('blocked_environment', 'hosted check evidence needs reconciliation') from exc

    def launch_checks(self, job, project, stage, commit):
        preflight(self, job, stage)
        return type(self).launch_checks(self, job, project, stage, commit)

    def checks_spec(self, job, project, stage):
        preflight(self, job, stage)
        result = Supervisor.checks_spec(self, job, project, stage)
        alias = self.jdir(job['id']) / 'in' / 'checks.json'
        os.chmod(alias, 0o640)
        st = os.lstat(alias)
        aliases[job['id']] = (st.st_dev, st.st_ino, read_regular_bytes(alias, 2_000_000))
        return result

    def job_mirror(self, job):
        identity = self._identity(job)
        mirror = private_git_lab._path(Path(self.root) / identity['job'] / 'mirror.git')
        _hosted_mirror_preflight(mirror)
        return LabSupervisor.job_mirror(self, job)
    def import_mirror(self, job, project, res):
        old = os.umask(0o027)
        try:
            return LabSupervisor.import_mirror(self, job, project, res)
        finally:
            os.umask(old)
    def launch(self, job, project, phase, mode, mounts, env, **kwargs):
        if mode == 'checks':
            from proctor.common import read_regular_bytes
            matches = [m for m in mounts if m[1] == '/job/in' and m[2] == 'ro']
            if len(matches) != 1:
                raise ValueError('hosted check input mount invalid')
            source = private_git_lab._path(Path(matches[0][0]) / 'checks.json')
            st = os.lstat(source)
            if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
                    or st.st_uid != os.geteuid() or st.st_gid != os.getegid()):
                raise ValueError('unsafe hosted check source')
            data = read_regular_bytes(source, 2_000_000)
            destination = source.parent.parent / (source.parent.name + '-hosted')
            old = os.umask(0o027)
            try:
                destination.mkdir(mode=0o750)
                fd = os.open(destination / 'checks.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
                with os.fdopen(fd, 'wb') as out:
                    out.write(data)
            finally:
                os.umask(old)
            mounts = [(str(destination), target, access) if (src, target, access) == matches[0]
                      else (src, target, access) for src, target, access in mounts]
        return type(self).launch(self, job, project, phase, mode, mounts, env, **kwargs)
    gate.mkdir = MethodType(mkdir, gate)
    gate.launch_checks = MethodType(launch_checks, gate)
    gate.checks_spec = MethodType(checks_spec, gate)
    gate.job_mirror = MethodType(job_mirror, gate)
    gate.import_mirror = MethodType(import_mirror, gate)
    gate.launch = MethodType(launch, gate)


def _bind_reviewed_project_image(gate, image):
    """Select only the reviewed project image on this hosted supervisor."""
    from types import MethodType
    from proctor import supervisor
    def ensure_project_image(self, job, project):
        _check_reviewed_pin({'reviewed_image_id': image}, self.settings)
        self._identity(job, project)
        self.job_mirror(job)
        return _reviewed_image_preflight(image, supervisor.docker)
    gate.ensure_project_image = MethodType(ensure_project_image, gate)


def _bind_reviewed_blocking(gate, image):
    """Restrict only hosted blocking clone/export to the reviewed local image."""
    from types import MethodType
    from proctor import db, supervisor

    def run_blocking(self, job, project, phase, mode, mounts, env, network='none', timeout=600, tmpfs_work=False):
        def verify():
            _check_reviewed_pin({'reviewed_image_id': image}, self.settings)
            current = db.job(self.conn, job['id'])
            if current is None or job['image'] != image or current['image'] != image:
                raise ValueError('hosted blocking runner image changed')
            self._identity(job, project)
            self.job_mirror(job)
        if mode not in ('clone', 'export') or network != 'none':
            raise ValueError('hosted blocking mode or network forbidden')
        verify()
        policy = supervisor._policy_digest(project, self.settings)
        _reviewed_image_preflight(image, supervisor.docker)
        verify()
        if supervisor._policy_digest(project, self.settings) != policy:
            raise ValueError('hosted blocking policy changed')
        name = f"proctor-{job['id']}-{phase}"
        args = supervisor.run_args(self.settings, project, name,
            {'proctor.job': job['id'], 'proctor.phase': phase, 'proctor.blocking': '1'},
            mounts, env, network, image, tmpfs_work=tmpfs_work)
        args[1:1] = ['--rm', '--pull=never']
        args += ['bash', '/opt/proctor/run.sh', mode]
        _hosted_check_mounts(args, mode)
        result = supervisor.docker(*args, timeout=timeout)
        return result.returncode, (result.stdout + result.stderr)[-2000:]

    gate.run_blocking = MethodType(run_blocking, gate)


def _verify_reviewed_job_images(conn, context, ids):
    """Re-read all bound jobs; legacy non-hosted fixture calls have no pin."""
    image = context.get('reviewed_image_id')
    if image is None:
        return
    from proctor import db
    if type(image) is not str or re.fullmatch(r'sha256:[0-9a-f]{64}', image) is None:
        raise ValueError('invalid reviewed image pin')
    for jid in ids:
        row = db.job(conn, jid)
        if row is None or row['image'] != image:
            raise RuntimeError('hosted job runner image changed')


class _HostedLaunchInvariant(ValueError):
    """A reviewed-image detached launch invariant failed in this fixture."""


def _bind_reviewed_detached(gate, image):
    """Bind this lab's detached claims to the reviewed local runner image."""
    from proctor import supervisor

    def check_pin():
        try:
            _check_reviewed_pin({'reviewed_image_id': image}, gate.settings)
        except ValueError as exc:
            raise _HostedLaunchInvariant(str(exc)) from exc

    def check_mounts(args, mode):
        try:
            _hosted_check_mounts(args, mode)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            raise _HostedLaunchInvariant('hosted detached mounts unavailable or unsafe') from exc

    def prepare(job, project, args):
        check_pin()
        if len(args) < 4 or job['image'] != image or args[-4] != image or args[0] != 'create':
            raise _HostedLaunchInvariant('hosted detached runner image changed')
        args.insert(1, '--pull=never')
        mode = args[-1]
        check_mounts(args, mode)
        expected = tuple(args)
        policy = supervisor._policy_digest(project, gate.settings)
        def verify(current, actual):
            check_pin()
            check_mounts(actual, mode)
            if (current is None or current['image'] != image or job['image'] != image
                    or tuple(actual) != expected or actual.count('--pull=never') != 1
                    or supervisor._policy_digest(project, gate.settings) != policy):
                raise _HostedLaunchInvariant('hosted detached runner claim changed')
        return verify
    gate._lab_detached_prepare = prepare
    gate._lab_launch_invariant_exception = _HostedLaunchInvariant


def _retain_hosted_pair(gate, *, reviewed_image_id=None):
    """Install fixture-only retention on the exact barrier-compatible gate."""
    from types import MethodType
    from proctor.running_pair import RunningPairSupervisor
    from proctor.supervisor import Blocked
    if type(gate) is not RunningPairSupervisor:
        raise ValueError('exact hosted pair supervisor required')
    def root_rm(self, p):
        raise Blocked('blocked_environment', 'hosted pair deletion forbidden')
    def step_sync(self, job, project):
        jd = self.jdir(job['id'])
        if any(os.path.lexists(jd / name) for name in ('work', 'home')):
            raise Blocked('blocked_environment', 'preexisting hosted pair workspace')
        return RunningPairSupervisor.step_sync(self, job, project)
    def launch_worker(self, job, project, prompt, resume):
        if os.path.lexists(self.jdir(job['id']) / 'home'):
            raise Blocked('blocked_environment', 'preexisting hosted pair home')
        return RunningPairSupervisor.launch_worker(self, job, project, prompt, resume)
    def drop_snapshot(self, job_id):
        if os.path.lexists(self.jdir(job_id) / 'data-snapshot'):
            raise Blocked('blocked_environment', 'unexpected hosted pair snapshot')
    def cleanup_workspace(self, job_id):
        if job_id not in self.pair:
            raise Blocked('blocked_environment', 'hosted pair cleanup forbidden')
        self.drop_snapshot(job_id)
        # Keep both trees for inspection, including after a verified join.
    for method in (root_rm, step_sync, launch_worker, drop_snapshot, cleanup_workspace):
        setattr(gate, method.__name__, MethodType(method, gate))
    if reviewed_image_id is not None:
        _bind_hosted_storage(gate)
        _bind_reviewed_project_image(gate, reviewed_image_id)
        _bind_reviewed_blocking(gate, reviewed_image_id)
        _bind_reviewed_detached(gate, reviewed_image_id)
    return gate


@contextlib.contextmanager
def baseline_reopen(context, *, disposable_ack=None):
    """Reopen the consumed pair, preflight both transfers and launch baselines.

    The yielded exact supervisor remains open for the existing Docker barrier.
    A hold or interruption is not a supported retry. The caller owns the daemon
    and all lab paths exclusively for the entire context.
    """
    if type(disposable_ack) is not str or disposable_ack != 'I own this disposable Docker daemon':
        raise ValueError('explicit disposable Docker daemon acknowledgement required')
    from proctor import common, db, lab_sync
    from proctor.pair_proof import PairProof
    from proctor.running_pair import RunningPairSupervisor

    settings = common.load_settings()
    _check_reviewed_pin(context, settings)
    root = Path(context['root'])
    ids, base = context['jobs'], context['base']
    identities = {jid: {'job': jid, 'project': 'example', 'source': str(root/'source'),
                        'base': base, 'branch': 'main'} for jid in ids}
    controls = {jid: str(root/('control-'+jid)) for jid in ids}
    conn = _connect(root)
    side = sqlite3.connect(root/'side.sqlite', isolation_level=None)
    try:
        proof = PairProof(context['definition'], context['project'], base, ids)
        gate = _retain_hosted_pair(RunningPairSupervisor(conn, side, root/'private', identities, common.load_project,
                                     ids, proof, mock_skill_worker=True,
                                     handoff_digest=context['handoff'], jobfill_release_dirs=controls,
                                     empty_initial_inventory=True),
                                   reviewed_image_id=context.get('reviewed_image_id'))
        if not gate.startup_reconcile():
            raise RuntimeError('daemon inventory unavailable; pair held')
        gate.settings = settings
        record = gate._record()
        if record is None or not gate._same_run(record, proof):
            raise RuntimeError('pair binding changed')
        requests = json.loads(record[1])
        if (not isinstance(requests, list) or len(requests) != 2
                or any(type(rid) is not int for rid in requests) or len(set(requests)) != 2):
            raise RuntimeError('pair requests invalid')
        with PairProof.locked(proof):
            if not gate._same_run(record, proof) or not gate._verified_rows(proof, requests):
                raise RuntimeError('pair proof changed')
            if conn.execute('SELECT 1 FROM running_pair_consumed LIMIT 1').fetchone():
                raise RuntimeError('pair sync already consumed')
            for jid, rid in zip(ids, requests):
                row = db.job(conn, jid)
                req = conn.execute('SELECT * FROM requests WHERE id=?', (rid,)).fetchone()
                if (row is None or row['state'] != 'preparing' or row['step'] != 'sync'
                        or row['cancel_requested'] or req is None or req['job_id'] != jid
                        or req['kind'] != 'sync' or req['status'] != 'done'):
                    raise RuntimeError('pair transfer unavailable')
                matching_requests = conn.execute(
                    "SELECT id FROM requests WHERE id=? OR (job_id=? AND kind='sync')", (rid, jid)).fetchall()
                matching_evidence = conn.execute(
                    'SELECT job,request,path FROM lab_sync_evidence WHERE job=? OR request=?', (jid, rid)).fetchall()
                result = gate._join_load(req['result'])
                payload = gate._join_load(req['payload'])
                def verify_transfer():
                    try:
                        return lab_sync.verify_transfer(conn, jid, rid, result)
                    except lab_sync.SyncError as exc:
                        raise RuntimeError('pair transfer drift') from exc
                if (len(matching_requests) != 1 or len(matching_evidence) != 1
                        or tuple(matching_evidence[0][:2]) != (jid, rid)
                        or payload != {'project': row['project']}
                        or not isinstance(result, dict) or set(result) != {'bundle', 'head', 'remote'}
                        or result['bundle'] != matching_evidence[0][2]
                        or result['head'] != base or result['remote'] is not None
                        or not verify_transfer()):
                    raise RuntimeError('pair transfer drift')
        gate.tick()
        rows = [db.job(conn, jid) for jid in ids]
        if any(row is None or row['state'] != 'preparing' or row['step'] != 'baseline'
               or not row['current_attempt'] or not row['phase_container'] for row in rows):
            raise RuntimeError('pair held before both baseline launches')
        gate._hosted_context = context
        gate._hosted_transition = 'launch'
        yield gate
    finally:
        if 'gate' in locals():
            gate._hosted_transition = 'closed'
        conn.close()
        side.close()


def _require_source_base(source, base):
    """Hold if the disposable source's main branch is not the approved base."""
    try:
        result = subprocess.run(['/usr/bin/git', '-C', str(source), 'rev-parse',
                                 '--verify', 'refs/heads/main^{commit}'],
                                env={'PATH': '/usr/bin:/bin', 'HOME': '/dev/null',
                                     'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
                                     'GIT_TERMINAL_PROMPT': '0', 'GIT_OPTIONAL_LOCKS': '0'},
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                check=True, timeout=30)
        if result.stdout.decode('ascii').strip() != base:
            raise ValueError('source base moved')
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError) as exc:
        raise RuntimeError('approved source base unavailable or moved') from exc


def _joined_validator_class():
    """Keep joined collection on the pinned runner, without recovery paths."""
    from proctor import supervisor
    from proctor.lab_supervisor import LabSupervisor

    class HostedJoinedValidator(LabSupervisor):
        def detached_claim(self, job):
            claim = super().detached_claim(job)
            bound = getattr(self, '_hosted_collect', None)
            if bound is not None:
                trusted = bound['trusted']
                if (job['id'] != trusted['job'] or job['current_attempt'] != trusted['attempt']
                        or claim is None or claim['container_id'] != bound['container_id']
                        or claim['retiring'] != 0 or claim['daemon_id'] != bound['daemon']):
                    raise RuntimeError('joined claim changed during collection')
            return claim

        def cancel_observation(self, target, job, attempt):
            observed = super().cancel_observation(target, job, attempt)
            bound = getattr(self, '_hosted_collect', None)
            if bound is not None:
                if (target != bound['container_id'] or not observed or observed[0] != target
                        or not supervisor.exit_observed(observed[1]) or observed[1]['ExitCode'] != 0
                        or observed[1].get('OOMKilled', False)):
                    raise RuntimeError('joined collection exit unverified')
                current = _joined_collect_preflight(bound['gate'], bound['context'], bound['joined'], bound['trusted'])
                if dict(current) != dict(job):
                    raise RuntimeError('joined job changed during observation')
            return observed

        def retire_unstarted(self, *args, **kwargs):
            if getattr(self, '_hosted_collect', None) is not None:
                raise RuntimeError('joined retirement forbidden')
            return super().retire_unstarted(*args, **kwargs)

        def recover_missing(self, *args, **kwargs):
            if getattr(self, '_hosted_collect', None) is not None:
                raise RuntimeError('joined recovery forbidden')
            return super().recover_missing(*args, **kwargs)

        def launch_checks(self, *args, **kwargs):
            if getattr(self, '_hosted_collect', None) is not None:
                raise RuntimeError('joined check retry forbidden')
            return super().launch_checks(*args, **kwargs)

        def launch_worker(self, *args, **kwargs):
            if getattr(self, '_hosted_collect', None) is not None:
                raise RuntimeError('joined worker retry forbidden')
            return super().launch_worker(*args, **kwargs)

    return HostedJoinedValidator


def _pin_joined_container(gate, jid, commit, pin):
    """Bind the just-launched check to its own live ledger and daemon claim."""
    from proctor import db, supervisor
    if (pin.get('job') != jid or pin.get('candidate') != commit or pin.get('stage') != 'validate-r0'
            or not isinstance(pin.get('attempt'), str)
            or not isinstance(pin.get('launch_id'), str) or not re.fullmatch(r'[0-9a-f]{64}', pin['launch_id'])):
        raise RuntimeError('joined launch pin invalid')
    daemon = supervisor.docker_daemon_id()
    if not daemon:
        raise RuntimeError('joined daemon unavailable')
    aid = pin['attempt']
    def snapshot():
        attempts = gate.conn.execute('SELECT id,job_id,status,container,kind FROM attempts WHERE id=?', (aid,)).fetchall()
        claims = gate.conn.execute('SELECT container_id,retiring,daemon_id FROM detached_launches WHERE attempt_id=?', (aid,)).fetchall()
        launches = gate.side_ledger.execute('SELECT binding FROM lab_joined_launches WHERE job=?', (jid,)).fetchall()
        row = db.job(gate.conn, jid)
        try:
            same_pin = len(launches) == 1 and json.loads(launches[0][0]) == pin
        except (TypeError, ValueError):
            same_pin = False
        if (row is None or (row['state'], row['step'], row['round']) != ('validating', 'validate', 0)
                or row['cancel_requested'] or row['harness'] != 'mock' or row['candidate_commit'] != commit
                or row['current_attempt'] != aid or not row['phase_container'] or dict(row).get('kill_reason')
                or not same_pin or len(attempts) != 1 or len(claims) != 1
                or tuple(attempts[0]) != (aid, jid, 'running', row['phase_container'], 'validate-r0')
                or claims[0][1:] != (0, daemon) or not isinstance(claims[0][0], str)
                or not re.fullmatch(r'[0-9a-f]{64}', claims[0][0])):
            raise RuntimeError('joined launch claim unavailable')
        return dict(row), tuple(attempts[0]), tuple(claims[0])
    before = snapshot()
    if supervisor.docker_daemon_id() != daemon or snapshot() != before:
        raise RuntimeError('joined launch changed while pinning')
    return daemon, before[2][0]


def _join_verified_pair(gate, context):
    """Create and independently check the private join, then launch its check.

    The caller owns both ledgers and all fixture paths exclusively; any failure
    leaves the transition held and the partial evidence intact.
    """
    root = Path(context['root'])
    source = root / 'source'
    base = context['base']
    _require_source_base(source, base)
    from proctor import common, db, private_git_lab

    env = {'PATH': '/usr/bin:/bin', 'HOME': '/dev/null', 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0', 'GIT_OPTIONAL_LOCKS': '0'}
    def command(*args, input=None, extra_env=None):
        return subprocess.run(args, input=input, env=dict(env, **(extra_env or {})),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=30, check=True).stdout
    def source_git(*args):
        return command('/usr/bin/git', '-C', str(source), *args)
    def git(*args, input=None, extra_env=None):
        return command('/usr/bin/git', '--no-replace-objects', '--git-dir', str(repo),
                       *args, input=input, extra_env=extra_env)

    if source_git('status', '--porcelain', '-z'):
        raise RuntimeError('source worktree is not clean')
    source_refs = source_git('show-ref')
    ids = context['jobs']
    _verify_reviewed_job_images(gate.conn, context, ids)
    gate.verify_sibling_join_evidence(ids)
    _verify_reviewed_job_images(gate.conn, context, ids)
    rows = [db.job(gate.conn, jid) for jid in ids]
    candidates = [row['candidate_commit'] for row in rows]
    repo = root / 'join.git'
    command('/usr/bin/git', 'init', '--bare', '-q', str(repo))
    repo.chmod(0o700)
    refs = ('refs/heads/title', 'refs/heads/company')
    for row, ref in zip(rows, refs):
        original = 'refs/proctor/' + row['id'] + '/r0'
        git('fetch', '-q', '--no-tags', str(gate.job_mirror(row)), original + ':' + ref)
        if git('rev-parse', '--verify', ref + '^{commit}').decode().strip() != row['candidate_commit']:
            raise RuntimeError('imported sibling ref changed')
    git('update-ref', 'refs/heads/main', base)
    _require_source_base(source, base)
    _verify_reviewed_job_images(gate.conn, context, ids)
    joined = gate.join_verified_siblings(ids[0], ids[1], str(repo), *refs, 'refs/proctor/lab/combined')
    commit = joined['commit']
    if (joined['parents'] != candidates or joined['base'] != base or joined['landing_allowed'] is not False
            or git('show', '-s', '--format=%P', commit).decode().split() != candidates
            or git('show', '-s', '--format=%T', commit).decode().strip() != joined['tree']):
        raise RuntimeError('joined commit identity mismatch')
    # Independently construct the expected tree from the approved base and
    # the exact checked sibling blobs, not from the merge output.
    index_env = {'GIT_INDEX_FILE': str(root / 'independent-index')}
    git('read-tree', base, extra_env=index_env)
    for side, candidate in zip(('left', 'right'), candidates):
        for path in joined['changed_paths'][side]:
            entry = git('ls-tree', '-z', candidate, '--', path)
            header, name = entry.rstrip(b'\0').split(b'\t', 1)
            mode, kind, oid = header.decode('ascii').split()
            if name.decode('utf-8') != path or kind != 'blob' or mode not in ('100644', '100755'):
                raise RuntimeError('sibling tree entry invalid')
            git('update-index', '--add', '--cacheinfo', mode + ',' + oid + ',' + path, extra_env=index_env)
    if git('write-tree', extra_env=index_env).decode().strip() != joined['tree']:
        raise RuntimeError('joined tree mismatch')
    _require_source_base(source, base)
    gate.verify_sibling_join_evidence(ids)
    if source_git('status', '--porcelain', '-z') or source_git('show-ref') != source_refs:
        raise RuntimeError('source changed during join')
    jid = gate.joined_validation_id(gate, commit)
    identity = dict(gate.identities[ids[0]], job=jid)
    bundle = root / 'joined-base.bundle'
    source_git('bundle', 'create', str(bundle), 'refs/heads/main')
    mirror = _hosted_import_bundle(gate.side_ledger, root/'private', str(bundle), identity) if context.get('reviewed_image_id') is not None else private_git_lab.import_bundle(gate.side_ledger, root/'private', str(bundle), identity)
    command('/usr/bin/git', '--git-dir', str(mirror), 'fetch', '-q', '--no-tags', str(repo),
            'refs/proctor/lab/combined:refs/proctor/lab/combined')
    validator = _joined_validator_class()(gate.conn, gate.side_ledger, root/'private', {jid: identity}, common.load_project)
    validator.settings = gate.settings
    if context.get('reviewed_image_id') is not None:
        _bind_hosted_storage(validator)
        _bind_reviewed_project_image(validator, context['reviewed_image_id'])
        _bind_reviewed_detached(validator, context['reviewed_image_id'])
    _require_source_base(source, base)
    gate.verify_sibling_join_evidence(ids)
    if validator.admit_joined_validation(gate, commit) != jid:
        raise RuntimeError('joined admission failed')
    _verify_reviewed_job_images(gate.conn, context, [*ids, jid])
    validator.enable_joined_check_evidence(gate, jid, commit)
    validator.mkdir(validator.jdir(jid) / 'in')
    validator.launch_checks(db.job(gate.conn, jid), context['project'], 'validate-r0', commit)
    launches = gate.side_ledger.execute('SELECT binding FROM lab_joined_launches WHERE job=?', (jid,)).fetchall()
    if len(launches) != 1:
        raise RuntimeError('joined launch pin unavailable')
    pin = json.loads(launches[0][0])
    trusted = {key: pin[key] for key in ('job', 'attempt', 'stage', 'candidate', 'launch_id')}
    # Retain the full ID independently; never recover or collect by name.
    gate._hosted_join_container = _pin_joined_container(gate, jid, commit, pin)
    gate._hosted_join_launch = pin
    gate._hosted_join = (validator, dict(joined, validation_job=jid), trusted, source_refs)
    return dict(joined, validation_job=jid)


def _verify_joined_reopened(gate, context, joined, trusted):
    """Verify the retained launch against newly opened, bound lab ledgers."""
    from proctor import common
    from proctor.lab_supervisor import LabSupervisor
    from proctor.pair_proof import PairProof
    from proctor.running_pair import RunningPairSupervisor

    settings = common.load_settings()
    _check_reviewed_pin(context, settings)
    root = Path(context['root'])
    ids, base = context['jobs'], context['base']
    jid = joined['validation_job']
    if trusted['job'] != jid or trusted['candidate'] != joined['commit']:
        raise RuntimeError('trusted joined launch changed')
    identities = {job: {'job': job, 'project': 'example', 'source': str(root/'source'),
                        'base': base, 'branch': 'main'} for job in ids}
    controls = {job: str(root/('control-'+job)) for job in ids}
    with contextlib.closing(_connect(root)) as conn:
        with contextlib.closing(sqlite3.connect(root/'side.sqlite', isolation_level=None)) as side:
            if conn is gate.conn or side is gate.side_ledger:
                raise RuntimeError('independent ledger connections required')
            proof = PairProof(context['definition'], context['project'], base, ids)
            reopened = RunningPairSupervisor(conn, side, root/'private', identities, common.load_project,
                                             ids, proof, mock_skill_worker=True,
                                             handoff_digest=context['handoff'], jobfill_release_dirs=controls,
                                             empty_initial_inventory=True)
            reopened.settings = settings
            _verify_reviewed_job_images(conn, context, [*ids, jid])
            reopened.enable_sibling_join_evidence(ids)
            _verify_reviewed_job_images(conn, context, [*ids, jid])
            identity = dict(identities[ids[0]], job=jid)
            checker = LabSupervisor(conn, side, root/'private', {jid: identity}, common.load_project)
            checker.settings = reopened.settings
            result = checker.verify_joined_result(reopened, trusted)
            _verify_reviewed_job_images(conn, context, [*ids, jid])
            return result


def _observed_success(supervisor, row, attempt, cid, stage):
    observed = supervisor.docker('inspect', '--type', 'container', '--format',
        '{{.Id}}\t{{.Name}}\t{{json .State}}\t{{json .Config.Labels}}', cid, timeout=5)
    try:
        actual, name, raw_state, raw_labels = observed.stdout.strip().split('\t')
        state, labels = json.loads(raw_state), json.loads(raw_labels)
        return (observed.returncode == 0 and actual == cid and name == '/' + attempt['container']
                and supervisor.exit_observed(state) and type(state['ExitCode']) is int
                and state['ExitCode'] == 0 and not state.get('OOMKilled', False)
                and labels['proctor.job'] == row['id'] and labels['proctor.attempt'] == attempt['id']
                and labels['proctor.phase'] == stage)
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def _joined_collect_preflight(gate, context, joined, trusted):
    from proctor import db, supervisor
    identity = getattr(gate, '_hosted_join_container', None)
    pin = getattr(gate, '_hosted_join_launch', None)
    if (not isinstance(identity, tuple) or len(identity) != 2 or not isinstance(pin, dict)
            or any(pin.get(k) != trusted.get(k) for k in ('job', 'attempt', 'stage', 'candidate', 'launch_id'))
            or trusted.get('job') != joined['validation_job'] or trusted.get('candidate') != joined['commit']
            or trusted.get('stage') != 'validate-r0'):
        raise RuntimeError('joined launch identity unavailable')
    daemon, cid = identity
    if (not daemon or not isinstance(cid, str) or not re.fullmatch(r'[0-9a-f]{64}', cid)
            or supervisor.docker_daemon_id() != daemon):
        raise RuntimeError('joined daemon identity unavailable')
    jid, aid = trusted['job'], trusted['attempt']
    def snapshot():
        attempts = gate.conn.execute('SELECT id,job_id,status,container,kind FROM attempts WHERE id=?', (aid,)).fetchall()
        claims = gate.conn.execute('SELECT container_id,retiring,daemon_id FROM detached_launches WHERE attempt_id=?', (aid,)).fetchall()
        launches = gate.side_ledger.execute('SELECT binding FROM lab_joined_launches WHERE job=?', (jid,)).fetchall()
        row = db.job(gate.conn, jid)
        try:
            same_pin = len(launches) == 1 and json.loads(launches[0][0]) == pin
        except (TypeError, ValueError):
            same_pin = False
        if (row is None or (row['state'], row['step'], row['round']) != ('validating', 'validate', 0)
                or row['cancel_requested'] or row['harness'] != 'mock'
                or row['current_attempt'] != aid or row['candidate_commit'] != trusted['candidate']
                or not row['phase_container'] or dict(row).get('kill_reason')):
            raise RuntimeError('joined job unavailable')
        if (row is None or not same_pin or len(attempts) != 1 or len(claims) != 1
                or tuple(attempts[0]) != (aid, jid, 'running', row['phase_container'], trusted['stage'])
                or tuple(claims[0]) != (cid, 0, daemon)):
            raise RuntimeError('joined attempt or claim unavailable')
        return dict(row), tuple(attempts[0]), tuple(claims[0])
    before = snapshot()
    if not _observed_success(supervisor, before[0], dict(zip(('id','job_id','status','container','kind'), before[1])), cid, trusted['stage']):
        raise RuntimeError('joined exit unverified')
    if supervisor.docker_daemon_id() != daemon:
        raise RuntimeError('joined daemon changed during preflight')
    gate.verify_sibling_join_evidence(context['jobs'])
    after = snapshot()
    if after != before:
        raise RuntimeError('joined launch changed during preflight')
    return after[0]


def advance_sibling_checks(gate, context, *, phase, disposable_ack=None):
    """Advance the bound pair, then collect its separate joined validation.

    Only the exact supervisor yielded by baseline_reopen is accepted. A failed
    preflight or partial tick is a hold, not a retry or recovery interface.
    """
    if type(disposable_ack) is not str or disposable_ack != 'I own this disposable Docker daemon':
        raise ValueError('explicit disposable Docker daemon acknowledgement required')
    from proctor import db, supervisor
    from proctor.running_pair import RunningPairSupervisor
    if (type(gate) is not RunningPairSupervisor or gate.startup_ready is not True
            or getattr(gate, '_hosted_context', None) is not context
            or phase not in ('launch', 'collect', 'joined-collect')
            or getattr(gate, '_hosted_transition', None) != phase
            or tuple(gate.pair) != tuple(context['jobs'])):
        raise ValueError('unbound or out-of-order pair transition')
    gate._hosted_transition = 'held'
    if phase == 'joined-collect':
        validator, joined, trusted, source_refs = gate._hosted_join
        source = Path(context['root']) / 'source'
        _require_source_base(source, context['base'])
        gate.verify_sibling_join_evidence(context['jobs'])
        row = _joined_collect_preflight(gate, context, joined, trusted)
        daemon, cid = gate._hosted_join_container
        validator._hosted_collect = dict(gate=gate, context=context, joined=joined, trusted=trusted,
                                         daemon=daemon, container_id=cid)
        validator.step_container(row, context['project'])
        if not _verify_joined_reopened(gate, context, joined, trusted):
            raise RuntimeError('joined validation not verified')
        _require_source_base(source, context['base'])
        gate.verify_sibling_join_evidence(context['jobs'])
        env = {'PATH': '/usr/bin:/bin', 'HOME': '/dev/null', 'GIT_CONFIG_NOSYSTEM': '1',
               'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0', 'GIT_OPTIONAL_LOCKS': '0'}
        def source_git(*args):
            return subprocess.run(['/usr/bin/git', '-C', str(source), *args], env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  check=True, timeout=30).stdout
        if source_git('status', '--porcelain', '-z') or source_git('show-ref') != source_refs:
            raise RuntimeError('source changed during joined validation')
        gate._hosted_transition = 'done'
        return dict(joined)
    rows = [db.job(gate.conn, jid) for jid in gate.pair]
    expected = ('implementing', 'worker', 'worker-r0') if phase == 'launch' else ('validating', 'validate', 'validate-r0')
    daemon = supervisor.docker_daemon_id()
    if not daemon:
        raise RuntimeError('daemon identity unavailable')
    pending = []
    for row in rows:
        if (row is None or (row['state'], row['step']) != expected[:2]
                or row['round'] != 0 or row['cancel_requested'] or row['harness'] != 'mock'):
            raise RuntimeError('pair transition state unavailable')
        attempt = gate.conn.execute('SELECT id,job_id,status,container,kind FROM attempts WHERE id=?',
                                    (row['current_attempt'],)).fetchone()
        claim = gate.conn.execute('SELECT container_id,retiring,daemon_id FROM detached_launches WHERE attempt_id=?',
                                  (row['current_attempt'],)).fetchone()
        if (attempt is None or claim is None or attempt['job_id'] != row['id']
                or attempt['status'] != 'running' or attempt['kind'] != ('initial' if phase == 'launch' else expected[2])
                or attempt['container'] != row['phase_container'] or claim[1:] != (0, daemon)
                or not isinstance(claim[0], str) or not re.fullmatch(r'[0-9a-f]{64}', claim[0])):
            raise RuntimeError('pair attempt or claim unavailable')
        pending.append((row, attempt, claim))
    if len({claim[0] for _, _, claim in pending}) != 2 or len(pending) != 2:
        raise RuntimeError('pair container identities invalid')
    snapshots = []
    for row, attempt, claim in pending:
        if not _observed_success(supervisor, row, attempt, claim[0], expected[2]):
            raise RuntimeError('pair exit unverified')
        snapshots.append((dict(row), tuple(attempt), tuple(claim)))
    if supervisor.docker_daemon_id() != daemon:
        raise RuntimeError('daemon identity changed')
    for row, attempt, claim in snapshots:
        current = db.job(gate.conn, row['id'])
        a = gate.conn.execute('SELECT id,job_id,status,container,kind FROM attempts WHERE id=?', (row['current_attempt'],)).fetchone()
        c = gate.conn.execute('SELECT container_id,retiring,daemon_id FROM detached_launches WHERE attempt_id=?', (row['current_attempt'],)).fetchone()
        if current is None or dict(current) != row or a is None or tuple(a) != attempt or c is None or tuple(c) != claim:
            raise RuntimeError('pair changed during preflight')
    if phase == 'launch':
        gate.enable_sibling_join_evidence(context['jobs'])
    gate.tick()
    rows = [db.job(gate.conn, jid) for jid in gate.pair]
    target = ('validating', 'validate') if phase == 'launch' else ('publishing', 'publish')
    if any(row is None or (row['state'], row['step']) != target or row['cancel_requested'] for row in rows):
        raise RuntimeError('pair transition incomplete')
    if phase == 'collect':
        gate.verify_sibling_join_evidence(context['jobs'])
        joined = _join_verified_pair(gate, context)
        gate._hosted_transition = 'joined-collect'
        return joined
    gate._hosted_transition = 'collect'


def _driver_snapshot(gate, jobs, stage, daemon):
    """Pin each original phase attempt and its full daemon claim."""
    from proctor import db, supervisor
    if supervisor.docker_daemon_id() != daemon:
        raise RuntimeError('daemon identity changed; held')
    state, step, kind = {'baseline': ('preparing', 'baseline', 'baseline'),
                         'worker-r0': ('implementing', 'worker', 'initial'),
                         'validate-r0': ('validating', 'validate', 'validate-r0')}[stage]
    result = []
    for jid in jobs:
        row = db.job(gate.conn, jid)
        if (row is None or (row['state'], row['step'], row['round']) != (state, step, 0)
                or row['cancel_requested'] or row['harness'] != 'mock' or dict(row).get('kill_reason')):
            raise RuntimeError('phase job changed; held')
        attempts = gate.conn.execute('SELECT id,job_id,status,container,kind FROM attempts WHERE job_id=? AND kind=?',
                                     (jid, kind)).fetchall()
        if len(attempts) != 1:
            raise RuntimeError('original phase attempt unavailable; held')
        attempt = attempts[0]
        claims = gate.conn.execute('SELECT container_id,retiring,daemon_id FROM detached_launches WHERE attempt_id=?',
                                   (attempt['id'],)).fetchall()
        if (attempt['id'] != row['current_attempt'] or attempt['status'] != 'running'
                or attempt['container'] != row['phase_container'] or len(claims) != 1
                or claims[0][1:] != (0, daemon) or not isinstance(claims[0][0], str)
                or not re.fullmatch(r'[0-9a-f]{64}', claims[0][0])):
            raise RuntimeError('phase attempt or claim changed; held')
        result.append((dict(row), tuple(attempt), tuple(claims[0])))
    if len({item[2][0] for item in result}) != len(jobs):
        raise RuntimeError('duplicate container identity; held')
    return result


def _driver_wait(gate, jobs, stage, daemon, claims, seconds):
    """Wait only on pinned IDs, rejecting drift, failed exits and unknown state."""
    import time
    from proctor import supervisor
    snapshots = _driver_snapshot(gate, jobs, stage, daemon)
    def unchanged():
        current = _driver_snapshot(gate, jobs, stage, daemon)
        disk = [tuple(r) for r in gate.conn.execute('SELECT project,key,nonce,job,bytes FROM workflow_disk_claims ORDER BY job')]
        if disk != claims or current != snapshots:
            raise RuntimeError('phase or disk claims changed; held')
    deadline = time.monotonic() + seconds
    while True:
        if time.monotonic() >= deadline:
            raise RuntimeError('phase timeout; held')
        unchanged()
        finished = []
        for row, attempt, claim in snapshots:
            cid = claim[0]
            observed = supervisor.docker('inspect', '--type', 'container', '--format',
                '{{.Id}}\t{{.Name}}\t{{json .State}}\t{{json .Config.Labels}}', cid, timeout=5)
            try:
                actual, name, raw_state, raw_labels = observed.stdout.strip().split('\t')
                state, labels = json.loads(raw_state), json.loads(raw_labels)
                identity = (observed.returncode == 0 and actual == cid and name == '/' + attempt[3]
                            and labels['proctor.job'] == row['id'] and labels['proctor.attempt'] == attempt[0]
                            and labels['proctor.phase'] == stage)
                running = (state['Status'] == 'running' and state['Running'] is True
                           and all(state[k] is False for k in ('Paused', 'Restarting', 'Dead')))
                success = (supervisor.exit_observed(state) and type(state['ExitCode']) is int
                           and state['ExitCode'] == 0 and not state.get('OOMKilled', False))
            except (ValueError, TypeError, KeyError, AttributeError):
                raise RuntimeError('container observation invalid; held') from None
            if not identity or not (running or success):
                raise RuntimeError('container identity or exit invalid; held')
            finished.append(success)
        unchanged()
        if time.monotonic() >= deadline:
            raise RuntimeError('phase timeout; held')
        if all(finished):
            return snapshots
        time.sleep(min(.05, max(0, deadline - time.monotonic())))


def _require_fresh_interpreter():
    if os.geteuid() == 0 or any(k == 'proctor' or k.startswith('proctor.') for k in sys.modules):
        raise ValueError('requires non-root fresh interpreter')


def _run_docker_once(root, *, disposable_ack=None, reviewed_image_id=None, wait_seconds=30):
    """Execute the fixed disposable pair once; every fault is a terminal hold."""
    import math
    if type(disposable_ack) is not str or disposable_ack != 'I own this disposable Docker daemon':
        raise ValueError('explicit disposable Docker daemon acknowledgement required')
    _require_fresh_interpreter()
    if type(wait_seconds) not in (int, float) or not math.isfinite(wait_seconds) or not 0 < wait_seconds <= 60:
        raise ValueError('invalid phase timeout')
    runner_uid = _fixture_runner_uid()
    _docker_identity_preflight(runner_uid)
    def inspect(*args, timeout):
        return subprocess.run(['docker', *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, timeout=timeout, check=False)
    image = _reviewed_image_preflight(reviewed_image_id, inspect)
    context = prepare(root, runner_uid=runner_uid, reviewed_image_id=image)
    first_broker(context, disposable_ack=disposable_ack)
    from proctor import common, supervisor
    from jobfill_pair_lab import tick_jobfill_pair_docker
    with baseline_reopen(context, disposable_ack=disposable_ack) as gate:
        jobs = tuple(context['jobs'])
        if len(jobs) != 2 or len(set(jobs)) != 2 or tuple(gate.pair) != jobs:
            raise RuntimeError('workflow pair identity changed; held')
        daemon = supervisor.docker_daemon_id()
        if not daemon:
            raise RuntimeError('daemon unavailable; held')
        claims = [tuple(r) for r in gate.conn.execute('SELECT project,key,nonce,job,bytes FROM workflow_disk_claims ORDER BY job')]
        if len(claims) != 2 or [r[3] for r in claims] != sorted(jobs):
            raise RuntimeError('workflow claims unavailable; held')
        baseline = _driver_wait(gate, jobs, 'baseline', daemon, claims, wait_seconds)
        barrier = tick_jobfill_pair_docker(gate, wait_seconds=wait_seconds)
        workers = _driver_wait(gate, jobs, 'worker-r0', daemon, claims, wait_seconds)
        if (barrier.get('both_alive') is not True or barrier.get('no_results_before_release') is not True
                or [r.get('job_id') for r in barrier.get('ready', [])] != list(jobs)
                or [r.get('attempt') for r in barrier['ready']] != [s[1][0] for s in workers]
                or barrier.get('worker_containers') != [s[2][0] for s in workers]):
            raise RuntimeError('barrier original pair changed; held')
        advance_sibling_checks(gate, context, phase='launch', disposable_ack=disposable_ack)
        checks = _driver_wait(gate, jobs, 'validate-r0', daemon, claims, wait_seconds)
        joined = advance_sibling_checks(gate, context, phase='collect', disposable_ack=disposable_ack)
        jid = joined['validation_job']
        joined_checks = _driver_wait(gate, (jid,), 'validate-r0', daemon, claims, wait_seconds)
        all_ids = [s[2][0] for group in (baseline, workers, checks, joined_checks) for s in group]
        if len(set(all_ids)) != 7 or gate._hosted_join_container != (daemon, joined_checks[0][2][0]):
            raise RuntimeError('phase container identity collision; held')
        result = advance_sibling_checks(gate, context, phase='joined-collect', disposable_ack=disposable_ack)
        current_daemon = supervisor.docker_daemon_id()
        # Bind the final reads to the original reviewed image, not the mutable
        # handoff context or a settings object that can drift along with it.
        if context.get('reviewed_image_id') != image:
            raise RuntimeError('reviewed image handoff changed; held')
        pinned = {'reviewed_image_id': image}
        _check_reviewed_pin(pinned, gate.settings)
        _check_reviewed_pin(pinned, common.load_settings())
        _verify_reviewed_job_images(gate.conn, pinned, [*jobs, jid])
        current_claims = [tuple(r) for r in gate.conn.execute(
            'SELECT project,key,nonce,job,bytes FROM workflow_disk_claims ORDER BY job')]
        if result != joined or current_daemon != daemon or current_claims != claims:
            raise RuntimeError('joined verification drift; held')
        return {'jobs': list(jobs), 'baseline_containers': [s[2][0] for s in baseline],
                'worker_containers': [s[2][0] for s in workers],
                'worker_attempts': [s[1][0] for s in workers],
                'sibling_check_containers': [s[2][0] for s in checks],
                'sibling_commits': list(joined['parents']), 'joined_job': jid,
                'joined_container': joined_checks[0][2][0], 'joined_commit': joined['commit'],
                'verified': True, 'landing_allowed': False}


def run_docker_once(root, *, disposable_ack=None, reviewed_image_id=None, wait_seconds=30):
    """Single-threaded hosted fixture: group-readable creation under its private root."""
    old = os.umask(0o027)
    try:
        return _run_docker_once(root, disposable_ack=disposable_ack,
                                reviewed_image_id=reviewed_image_id, wait_seconds=wait_seconds)
    finally:
        os.umask(old)


def main():
    parser = argparse.ArgumentParser(description='One-shot trusted disposable Docker fixture; no recovery')
    parser.add_argument('root', type=Path, help='empty canonical private directory')
    parser.add_argument('--disposable-ack', required=True)
    parser.add_argument('--reviewed-image-id', required=True)
    args = parser.parse_args()
    try:
        result = run_docker_once(args.root, disposable_ack=args.disposable_ack,
                                 reviewed_image_id=args.reviewed_image_id)
    except Exception:
        print('Fixture held; preserve evidence and do not retry or clean up.', file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
