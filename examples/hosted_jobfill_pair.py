"""Trusted non-root disposable fixture intake, separate from the ordinary CLI.

This is not a sandbox, production dispatcher, or authorization. The caller owns
all paths, the ledger, the Git source and any daemon exclusively. Start in a
fresh interpreter; never point it at an installed or live environment.
"""
import argparse
import contextlib
import hashlib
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


def prepare(root):
    """Create the fixed source, admit two jobs and stage their mock handoff.

    root must be a new, empty, private directory. This function changes the
    process environment and must run before importing any proctor modules.
    """
    root = Path(root)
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
        runner_uid = 424241 if os.geteuid() != 424241 else 424242
        f.write(f'\n[runner]\nuid = {runner_uid}\nmin_free_disk_gb = 10\n'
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
                'project': project, 'handoff': handoff, 'measurements': measurements}
    finally:
        conn.close()


def reopen(context):
    """Independently reopen and revalidate the pinned handoff and real claims."""
    from proctor import common, disk_capacity
    from proctor.mock_handoff import reopen as reopen_handoff
    root = Path(context['root'])
    settings = common.load_settings()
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

    root = Path(context['root'])
    ids, base = context['jobs'], context['base']
    identities = {jid: {'job': jid, 'project': 'example', 'source': str(root/'source'),
                        'base': base, 'branch': 'main'} for jid in ids}
    controls = {jid: str(root/('control-'+jid)) for jid in ids}
    conn = _connect(root)
    side = sqlite3.connect(root/'side.sqlite', isolation_level=None)
    try:
        proof = PairProof(context['definition'], context['project'], base, ids)
        gate = RunningPairSupervisor(conn, side, root/'private', identities, common.load_project,
                                     ids, proof, mock_skill_worker=True,
                                     handoff_digest=context['handoff'], jobfill_release_dirs=controls,
                                     empty_initial_inventory=True)
        if not gate.startup_reconcile():
            raise RuntimeError('daemon inventory unavailable; pair held')
        gate.settings = common.load_settings()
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


def advance_sibling_checks(gate, context, *, phase, disposable_ack=None):
    """Run exactly one pair tick after both bound children exited successfully.

    Only the exact supervisor yielded by baseline_reopen is accepted. A failed
    preflight or partial tick is a hold, not a retry or recovery interface.
    """
    if type(disposable_ack) is not str or disposable_ack != 'I own this disposable Docker daemon':
        raise ValueError('explicit disposable Docker daemon acknowledgement required')
    from proctor import db, supervisor
    from proctor.running_pair import RunningPairSupervisor
    if (type(gate) is not RunningPairSupervisor or gate.startup_ready is not True
            or getattr(gate, '_hosted_context', None) is not context
            or phase not in ('launch', 'collect')
            or getattr(gate, '_hosted_transition', None) != phase
            or tuple(gate.pair) != tuple(context['jobs'])):
        raise ValueError('unbound or out-of-order pair transition')
    gate._hosted_transition = 'held'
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
        observed = supervisor.docker('inspect', '--type', 'container', '--format',
            '{{.Id}}\t{{.Name}}\t{{json .State}}\t{{json .Config.Labels}}', claim[0], timeout=5)
        try:
            cid, name, raw_state, raw_labels = observed.stdout.strip().split('\t')
            state, labels = json.loads(raw_state), json.loads(raw_labels)
            valid = (observed.returncode == 0 and cid == claim[0] and name == '/' + attempt['container']
                     and supervisor.exit_observed(state) and state['ExitCode'] == 0
                     and labels['proctor.job'] == row['id'] and labels['proctor.attempt'] == attempt['id']
                     and labels['proctor.phase'] == expected[2])
        except (ValueError, TypeError, KeyError, AttributeError):
            valid = False
        if not valid:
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
    gate._hosted_transition = 'collect' if phase == 'launch' else 'done'
