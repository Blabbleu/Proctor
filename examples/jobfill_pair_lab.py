#!/usr/bin/env python3
"""Run a fixed JobFill-shaped two-root offline lab; never use a real project."""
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
import time
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from jobfill_lab_transport import LocalTransport, SKILL_SHA256

BASE_FILES = {name: 'def normalize(value):\n    return value\n' for name in ('title', 'company')}
OUTPUTS = {name: 'def normalize(value):\n    return " ".join(value.split())\n' for name in ('title', 'company')}
POLICY = {'enabled': True, 'isolated_lab': True, 'worker_gib': 3, 'validation_gib': 2, 'integration_gib': 1}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*args, input=None, env=None):
    return subprocess.run(args, input=input, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=True, timeout=30).stdout


def queue_snapshot(conn, store, siblings, third, stage, expected_count):
    """Fail closed if the serial job or the exact admitted pair changes."""
    rows = [dict(r) for r in conn.execute(
        'SELECT id,state,current_attempt,attempt_seq,phase_container FROM jobs ORDER BY rowid')]
    third_rows = [row for row in rows if row['id'] == third]
    require(len(rows) == expected_count and third not in siblings and len(set(siblings)) == 2
            and all(sum(row['id'] == jid for row in rows) == 1 for jid in siblings)
            and third_rows == [{'id': third, 'state': 'queued', 'current_attempt': None,
                                'attempt_seq': 0, 'phase_container': None}], 'queued job changed')
    activity = {table: conn.execute('SELECT count(*) FROM ' + table + ' WHERE job_id=?', (third,)).fetchone()[0]
                for table in ('attempts', 'requests', 'usage', 'checks')}
    require(not any(activity.values()), 'queued job has activity')
    claims = [r[0] for r in conn.execute('SELECT job FROM workflow_disk_claims ORDER BY job')]
    receipts = [r[0] for r in conn.execute('SELECT job FROM workflow_accounting_receipts ORDER BY job')]
    debits = sorted(item['job'] for item in store.snapshot(init=False)['submitted'])
    require(claims == receipts == debits == sorted(siblings), 'pair accounting identity changed')
    return {'stage': stage, 'third': third_rows[0], 'activity': activity,
            'claims': claims, 'receipts': receipts, 'debits': debits}


def read_ready(path):
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=directory)
        try:
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 4096, 'invalid ready file')
            data = os.read(fd, 4097)
            require(len(data) <= 4096, 'oversized ready file')
        finally:
            os.close(fd)
    finally:
        os.close(directory)
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            require(key not in obj, 'duplicate ready key')
            obj[key] = value
        return obj
    return json.loads(data.decode('utf-8'), object_pairs_hook=unique), info


def _release_jobfill_pair(gate, ids, roles, workers, attempts, markers, controls, launched_ns, observed, validate,
                          *, release_mode=0o600, before_publish=lambda: None):
    """Shared pair barrier; transport validation must fail closed on unknowns."""
    records = []
    require(len(ids) == len(workers) == len(attempts) == len(markers) == len(observed) == 2
            and len(set(ids)) == len(set(workers)) == len(set(attempts)) == 2,
            'invalid observed pair')
    def check_outputs(jid, marker):
        out = gate.jdir(jid) / 'out/worker-r0'
        output_fd = os.open(out / 'worker.jsonl', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            output_stat = os.fstat(output_fd)
            empty_output = stat.S_ISREG(output_stat.st_mode) and output_stat.st_nlink == 1 and output_stat.st_size == 0 and os.read(output_fd, 1) == b''
        finally:
            os.close(output_fd)
        require(empty_output and not os.path.lexists(out / 'report.json')
                and not os.path.lexists(marker.parent / 'worker.jsonl') and not os.path.lexists(marker.parent / 'report.json')
                and not os.path.lexists(Path(controls[jid]) / 'release'), 'premature result or release')

    for jid, cid, aid, marker, initial in zip(ids, workers, attempts, markers, observed):
        validate(jid, cid, aid, None)
        record, info = read_ready(marker)
        require(record == initial and set(record) == {'sha256', 'verified_ns', 'pid', 'job_id', 'attempt', 'role', 'nonce'}
                and record['job_id'] == jid and record['attempt'] == aid and record['role'] == roles[jid]
                and isinstance(record['nonce'], str) and re.fullmatch('[0-9a-f]{64}', record['nonce'])
                and record['sha256'] == SKILL_SHA256 and type(record['pid']) is int and record['pid'] > 0
                and type(record['verified_ns']) is int and launched_ns <= record['verified_ns'] <= time.time_ns()
                and launched_ns <= info.st_mtime_ns <= time.time_ns(), 'ready identity or freshness mismatch')
        validate(jid, cid, aid, record)
        check_outputs(jid, marker)
        records.append(record)
    require(len({r['nonce'] for r in records}) == 2, 'pair nonce collision')
    # Fully write private temporary files, then link without replacement. Never
    # overwrite an existing release. A publication collision remains a hold.
    temps = []
    try:
        for jid, record in zip(ids, records):
            path = Path(controls[jid]) / 'release.tmp'
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            temps.append(path)
            with os.fdopen(fd, 'w') as stream:
                os.fchmod(stream.fileno(), release_mode)
                json.dump({k: record[k] for k in ('job_id', 'attempt', 'role', 'nonce')}, stream)
        for jid, cid, aid in zip(ids, workers, attempts):
            validate(jid, cid, aid, None)
        for jid, cid, aid, marker, record in zip(ids, workers, attempts, markers, records):
            current, info = read_ready(marker)
            require(current == record and launched_ns <= info.st_mtime_ns <= time.time_ns(),
                    'ready changed before release')
            validate(jid, cid, aid, current)
            check_outputs(jid, marker)
        before_publish()
        for jid, path in zip(ids, temps):
            os.link(path, Path(controls[jid]) / 'release', follow_symlinks=False)
    finally:
        for path in temps:
            path.unlink(missing_ok=True)
    return {'ready': records, 'both_alive': True, 'no_results_before_release': True}


def release_jobfill_pair(conn, gate, adapter, ids, roles, workers, attempts, markers, controls, launched_ns, observed):
    """Existing local-only barrier, including local process-group checks."""
    def validate(jid, cid, aid, record):
        if record is not None:
            require(adapter.children[cid].pid in adapter.detached_groups
                    and os.getpgid(record['pid']) == adapter.children[cid].pid,
                    'ready worker process group mismatch')
            return
        row = conn.execute('SELECT id,job_id,status,container FROM attempts WHERE id=?', (aid,)).fetchone()
        job = conn.execute('SELECT current_attempt,phase_container FROM jobs WHERE id=?', (jid,)).fetchone()
        spec = adapter.created[cid]
        _, _, labels = adapter.options(spec)
        name = spec[spec.index('--name') + 1]
        require(row is not None and tuple(row) == (aid, jid, 'running', name)
                and job is not None and tuple(job) == (aid, name)
                and labels.get('proctor.job') == jid and labels.get('proctor.attempt') == aid
                and labels.get('proctor.phase') == 'worker-r0'
                and adapter.children[cid].poll() is None, 'original worker identity changed')
    require(len({r['pid'] for r in observed}) == 2, 'local pids not distinct')
    return _release_jobfill_pair(gate, ids, roles, workers, attempts, markers, controls, launched_ns, observed, validate)


def release_jobfill_pair_docker(conn, gate, docker, ids, roles, workers, attempts, markers, controls, launched_ns, observed,
                                *, before_publication=lambda: None):
    """Release a trusted disposable lab pair using the supervisor Docker callable.

    Workers are full immutable IDs captured by the trusted caller, not container
    names. The caller owns the disposable ledger, mounts and protocol directories.
    This callable is not wired to the offline CLI and does not launch containers.
    """
    require(len(ids) == len(workers) == len(attempts) == len(markers) == 2,
            'invalid docker pair')
    def observe_daemon():
        result = docker('info', '--format', '{{.ID}}', timeout=10)
        identity = result.stdout.strip() if result.returncode == 0 else ''
        require(isinstance(identity, str) and re.fullmatch('[A-Za-z0-9_:-]{1,128}', identity),
                'docker daemon observation unavailable')
        return identity
    daemon = observe_daemon()
    roots = []
    for jid, aid, marker in zip(ids, attempts, markers):
        jd = Path(gate.jdir(jid))
        expected_marker = jd / 'out/worker-r0' / ('fixture-' + aid) / 'ready'
        require(Path(marker) == expected_marker, 'marker path mismatch')
        for p in (jd / 'work', jd / 'out/worker-r0', Path(controls[jid])):
            resolved = p.resolve(strict=True)
            require(p.is_absolute() and p == resolved and resolved.is_dir(), 'untrusted mount path')
            roots.append(resolved)
    for i, path in enumerate(roots):
        for other in roots[i + 1:]:
            require(not (path == other or path in other.parents or other in path.parents
                         or os.path.samestat(path.stat(), other.stat())), 'overlapping pair mounts')

    root_stats = [(path.stat().st_dev, path.stat().st_ino) for path in roots]

    def check_roots():
        for jid in ids:
            info = Path(controls[jid]).stat()
            require(stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o750
                    and info.st_uid == os.geteuid() and info.st_gid == os.getegid(),
                    'control directory owner, group or mode mismatch')
        for path, identity in zip(roots, root_stats):
            info = path.stat()
            require(path.resolve(strict=True) == path and stat.S_ISDIR(info.st_mode)
                    and (info.st_dev, info.st_ino) == identity, 'mount source replaced')

    def check_ledger(jid, cid, aid):
        require(isinstance(cid, str) and re.fullmatch('[0-9a-f]{64}', cid), 'invalid worker id')
        row = conn.execute('SELECT id,job_id,status,container,seq FROM attempts WHERE id=?', (aid,)).fetchone()
        job = conn.execute('SELECT current_attempt,phase_container FROM jobs WHERE id=?', (jid,)).fetchone()
        claim = conn.execute('SELECT container_id,retiring,daemon_id FROM detached_launches WHERE attempt_id=?', (aid,)).fetchone()
        require(row is not None and job is not None and claim is not None
                and tuple(claim) == (cid, 0, daemon), 'missing or changed ledger worker id or daemon')
        _, row_job, status, name, seq = row
        require(row_job == jid and status == 'running' and type(seq) is int and seq > 0
                and name == f'proctor-{jid}-{seq}-worker-r0' and tuple(job) == (aid, name),
                'ledger worker identity changed')
        return name

    def validate(jid, cid, aid, record):
        if record is not None:
            check_roots()
            return  # pid is container-relative; never compare it with a host PGID
        check_roots()
        name = check_ledger(jid, cid, aid)
        result = docker('inspect', '--type', 'container', '--format',
                        '{{.Id}}\t{{.Name}}\t{{json .State}}\t{{json .Config.Labels}}\t{{json .Mounts}}',
                        cid, timeout=5)
        require(result.returncode == 0, 'docker inspection unavailable')
        try:
            actual, actual_name, state_raw, labels_raw, mounts_raw = result.stdout.strip().split('\t')
            state, labels, mounts = map(json.loads, (state_raw, labels_raw, mounts_raw))
        except (AttributeError, ValueError, TypeError) as exc:
            raise RuntimeError('invalid docker inspection') from exc
        require(actual == cid and actual_name == '/' + name and isinstance(state, dict)
                and state.get('Status') == 'running' and state.get('Running') is True
                and all(state.get(k) is False for k in ('Paused', 'Restarting', 'Dead'))
                and type(state.get('Pid')) is int and state['Pid'] > 0
                and isinstance(labels, dict) and labels.get('proctor.job') == jid
                and labels.get('proctor.attempt') == aid and labels.get('proctor.phase') == 'worker-r0'
                and isinstance(mounts, list), 'docker worker identity changed')
        jd = Path(gate.jdir(jid))
        expected = {'/work': (jd / 'work', True), '/job/out': (jd / 'out/worker-r0', True),
                    '/job/fixture-control': (Path(controls[jid]), False)}
        seen = set()
        for mount in mounts:
            require(isinstance(mount, dict) and isinstance(mount.get('Destination'), str), 'invalid mount')
            dest = mount['Destination']
            if dest not in expected and mount.get('Type') == 'bind':
                source = mount.get('Source')
                require(isinstance(source, str) and Path(source).is_absolute(), 'invalid extra bind source')
                extra = Path(source).resolve(strict=True)
                for protected in roots:
                    require(not (extra == protected or extra in protected.parents or protected in extra.parents
                                 or os.path.samestat(extra.stat(), protected.stat())), 'overlapping bind source')
            for target, (source, writable) in expected.items():
                if dest == target:
                    require(target not in seen and mount.get('Type') == 'bind'
                            and mount.get('Source') == str(source) and mount.get('RW') is writable,
                            'incorrect bind mount')
                    seen.add(target)
                else:
                    require(not (dest.startswith(target + '/') or target.startswith(dest.rstrip('/') + '/')),
                            'overlapping container mounts')
        require(seen == set(expected), 'missing bind mount')

    def before_publish():
        require(observe_daemon() == daemon, 'docker daemon changed')
        check_roots()
        for jid, cid, aid, marker, initial in zip(ids, workers, attempts, markers, observed):
            check_ledger(jid, cid, aid)
            current, info = read_ready(marker)
            require(current == initial and launched_ns <= info.st_mtime_ns <= time.time_ns(),
                    'ready changed before publication')
        before_publication()

    return _release_jobfill_pair(gate, ids, roles, workers, attempts, markers, controls, launched_ns, observed,
                                 validate, release_mode=0o640, before_publish=before_publish)


def _preflight_jobfill_baseline(gate, row):
    """Read-only conservative preview; the real collector still runs in tick."""
    from proctor import check_evidence
    from proctor.lab_supervisor import read_regular_bytes

    project = gate.project_loader(row['project'])
    out = gate.jdir(row['id']) / 'out/baseline'
    report = check_evidence.parse(read_regular_bytes(out / 'checks.json', 2_000_000))
    names = check_evidence.validate(report, {'prepare': project['prepare'], 'checks': project['checks']},
                                    project, row['base_commit'])
    require(all(item['status'] == 'pass' and item['exit'] == 0 for item in report['checks']),
            'baseline check did not pass')
    require(not gate.conn.execute("SELECT 1 FROM checks WHERE job_id=? AND stage='baseline' LIMIT 1",
                                  (row['id'],)).fetchone(), 'baseline already collected')
    for index in range(len(project['prepare'])):
        read_regular_bytes(out / 'logs' / f'prepare-{index}.log', 1_000_000, tail=True)
    for name in names:
        read_regular_bytes(out / 'logs' / (name + '.log'), 1_000_000, tail=True)
        require(not os.path.lexists(gate.jdir(row['id']) / 'artifacts/checks/baseline' / (name + '.log')),
                'baseline artifact already exists')


def tick_jobfill_pair_docker(gate, *, wait_seconds=15):
    """Advance one pinned disposable pair from exited baselines to its barrier.

    The trusted caller owns the ledger, paths and Docker daemon exclusively.
    This is deliberately not exposed by the local lab CLI.
    """
    import math
    from proctor import db, supervisor, workflow
    from proctor.pair_proof import PairProof
    from proctor.running_pair import RunningPairSupervisor

    require(type(gate) is RunningPairSupervisor and gate.startup_ready is True
            and gate.mock_skill_worker is True and gate.jobfill_release_dirs is not None
            and type(gate.verify_pair) is PairProof, 'unbound fixture supervisor')
    require(type(wait_seconds) in (int, float) and math.isfinite(wait_seconds)
            and 0 < wait_seconds <= 60, 'invalid barrier timeout')
    deadline = time.monotonic() + wait_seconds
    conn, proof, ids = gate.conn, gate.verify_pair, tuple(gate.pair)
    record = gate._record()
    require(record is not None and gate._same_run(record, proof), 'pair binding changed')
    requests = json.loads(record[1])
    require(isinstance(requests, list) and len(requests) == 2 and len(set(requests)) == 2,
            'pair requests unavailable')
    digest = workflow.definition_hash(proof.definition)
    nodes = {workflow.node_key(digest, node['id']): node for node in proof.roots}
    rows = [db.job(conn, jid) for jid in ids]
    require(all(row is not None for row in rows) and {r['idem_key'] for r in rows} == set(nodes),
            'pair role binding changed')
    roles = {row['id']: nodes[row['idem_key']]['role'] for row in rows}
    require(set(roles.values()) == {'title', 'company'}, 'invalid fixture roles')
    docker = supervisor.docker
    info = docker('info', '--format', '{{.ID}}', timeout=10)
    daemon = info.stdout.strip() if info.returncode == 0 else ''
    require(isinstance(daemon, str) and re.fullmatch('[A-Za-z0-9_:-]{1,128}', daemon),
            'docker daemon unavailable')
    baseline_evidence = []
    with PairProof.locked(proof):
        require(gate._same_run(record, proof) and gate._verified_rows(proof, requests), 'pair proof changed')
        for row, rid in zip(rows, requests):
            require(row['state'] == 'preparing' and row['step'] == 'baseline'
                    and row['harness'] == 'mock' and not row['cancel_requested']
                    and conn.execute('SELECT 1 FROM running_pair_consumed WHERE job=? AND request=?',
                                     (row['id'], rid)).fetchone(), 'pair not at completed baselines')
            attempt = conn.execute('SELECT id,job_id,status,container,seq FROM attempts WHERE id=?',
                                   (row['current_attempt'],)).fetchone()
            claim = conn.execute('SELECT container_id,retiring,daemon_id FROM detached_launches WHERE attempt_id=?',
                                 (row['current_attempt'],)).fetchone()
            require(attempt is not None and claim is not None and attempt['job_id'] == row['id']
                    and attempt['status'] == 'running' and attempt['container'] == row['phase_container']
                    and type(attempt['seq']) is int and attempt['seq'] > 0
                    and attempt['container'] == f"proctor-{row['id']}-{attempt['seq']}-baseline"
                    and isinstance(claim[0], str) and re.fullmatch('[0-9a-f]{64}', claim[0])
                    and claim[1:] == (0, daemon), 'baseline identity unavailable')
            seen = docker('inspect', '--type', 'container', '--format',
                          '{{.Id}}\t{{.Name}}\t{{json .State}}\t{{json .Config.Labels}}', claim[0], timeout=5)
            require(seen.returncode == 0, 'baseline inspection unavailable')
            try:
                cid, name, state_raw, labels_raw = seen.stdout.strip().split('\t')
                state, labels = json.loads(state_raw), json.loads(labels_raw)
                valid = (cid == claim[0] and name == '/' + attempt['container']
                         and state['Status'] == 'exited' and state['Running'] is False
                         and state['ExitCode'] == 0 and state['Paused'] is False
                         and state['Restarting'] is False and state['Dead'] is False
                         and labels['proctor.job'] == row['id'] and labels['proctor.attempt'] == attempt['id']
                         and labels['proctor.phase'] == 'baseline')
            except (ValueError, TypeError, KeyError, AttributeError):
                valid = False
            require(valid, 'baseline completion unverified')
            baseline_evidence.append((row['current_attempt'], tuple(attempt), tuple(claim)))
        info = docker('info', '--format', '{{.ID}}', timeout=10)
        require(info.returncode == 0 and info.stdout.strip() == daemon, 'baseline daemon changed')
        for aid, attempt, claim in baseline_evidence:
            current_attempt = conn.execute('SELECT id,job_id,status,container,seq FROM attempts WHERE id=?', (aid,)).fetchone()
            current_claim = conn.execute('SELECT container_id,retiring,daemon_id FROM detached_launches WHERE attempt_id=?', (aid,)).fetchone()
            require(current_attempt is not None and tuple(current_attempt) == attempt
                    and current_claim is not None and tuple(current_claim) == claim, 'baseline claim changed')
    for row in rows:
        _preflight_jobfill_baseline(gate, row)
    # Never call tick for an expired or changed pair. Its normal implementation
    # remains responsible for checks, accounting and actual worker launches.
    require(time.monotonic() < deadline and gate._record() == record
            and all(db.job(conn, row['id']) is not None and dict(db.job(conn, row['id'])) == dict(row)
                    for row in rows), 'baseline state changed or timeout')
    launched_ns = time.time_ns()
    gate.tick()
    require(time.monotonic() < deadline, 'barrier timeout')
    rows = [db.job(conn, jid) for jid in ids]
    require(all(row is not None and row['state'] == 'implementing' and row['step'] == 'worker'
                and row['harness'] == 'mock' and not row['cancel_requested'] for row in rows),
            'worker transition incomplete')
    attempts = [row['current_attempt'] for row in rows]
    workers = []
    for row in rows:
        claim = conn.execute('SELECT container_id,retiring,daemon_id FROM detached_launches WHERE attempt_id=?',
                             (row['current_attempt'],)).fetchone()
        require(claim is not None and isinstance(claim[0], str) and re.fullmatch('[0-9a-f]{64}', claim[0])
                and claim[1:] == (0, daemon), 'worker claim unavailable')
        workers.append(claim[0])
    markers = [gate.jdir(jid) / 'out/worker-r0' / ('fixture-' + aid) / 'ready'
               for jid, aid in zip(ids, attempts)]
    controls = dict(gate.jobfill_release_dirs)
    snapshots = [dict(row) for row in rows]
    observed = [None, None]
    def check_state():
        require(time.monotonic() < deadline, 'barrier timeout')
        require(gate._record() == record and all(db.job(conn, jid) is not None
                and dict(db.job(conn, jid)) == snapshot and not snapshot['cancel_requested']
                for jid, snapshot in zip(ids, snapshots)), 'worker job state changed')
    while any(item is None for item in observed):
        check_state()
        for i, marker in enumerate(markers):
            if observed[i] is None:
                try:
                    observed[i] = read_ready(marker)[0]
                except FileNotFoundError:
                    pass
        if any(item is None for item in observed):
            time.sleep(min(.02, max(0, deadline - time.monotonic())))
    with PairProof.locked(proof):
        require(gate._same_run(record, proof) and gate._verified_rows(proof, requests), 'pair proof changed')
        released = release_jobfill_pair_docker(conn, gate, docker, ids, roles, workers, attempts, markers,
                                               controls, launched_ns, observed, before_publication=check_state)
        return dict(released, worker_containers=list(workers))


def run(root, fail_joined=False, *, fault=False, jobfill=False, _test_available_bytes=None):
    if fault and (fail_joined or jobfill):
        raise ValueError('fault and fail-joined are separate modes')
    # Direct all module globals to this disposable private fixture before import.
    # Git honors many redirection variables, including ones unknown to this lab.
    for key in list(os.environ):
        if key.startswith('GIT_'):
            del os.environ[key]
    for name in ('home', 'tmp', 'etc', 'state'):
        (root / name).mkdir(mode=0o700)
    os.environ.update(HOME=str(root / 'home'), TMPDIR=str(root / 'tmp'),
                      PROCTOR_ETC=str(root / 'etc'), PROCTOR_STATE=str(root / 'state'))
    tempfile.tempdir = str(root / 'tmp')
    from proctor import broker, commands, common, db, disk_capacity, lab_sync, orch, portable_skills, private_git_lab, workflow
    from proctor.lab_supervisor import LabSupervisor
    from proctor.pair_proof import PairProof
    from proctor.mock_handoff import stage, reopen
    from proctor.running_pair import RunningPairSupervisor
    from proctor.supervisor import Blocked

    shutil.copytree(ROOT / 'config', root / 'etc', dirs_exist_ok=True)
    state, source = root / 'state', root / 'source'
    (state / 'db').mkdir(parents=True)
    source.mkdir()
    project_file = root / 'etc/projects/example/project.toml'
    text = project_file.read_text().replace('/srv/projects/example', str(source)).replace('enabled = false', 'enabled = true')
    text = 'prepare = ["true"]\n' + text
    text += ('\nday_gap_hours = 0\n[roles.title]\nbrief = "orchestrator.md"\npaths = ["title.py"]\n'
             '[roles.company]\nbrief = "orchestrator.md"\npaths = ["company.py"]\n'
             '[[checks]]\nname = "registered"\ncommand = "git diff --quiet && git diff --cached --quiet && python3 -m py_compile title.py company.py && test ! -e $HOME/fail-check"\nrequired = true\n')
    project_file.write_text(text)
    def git_source(*args):
        return command('git', '-C', str(source), *args).decode().strip()
    git_source('init', '-q', '-b', 'main')
    git_source('config', 'user.name', 'Offline Lab')
    git_source('config', 'user.email', 'lab@localhost')
    for name, content in BASE_FILES.items():
        (source / (name + '.py')).write_text(content)
    git_source('add', '.')
    git_source('commit', '-qm', 'hand-authored fixture base')
    base = git_source('rev-parse', 'HEAD')
    project, settings = common.load_project('example'), common.load_settings()
    settings['workflow_disk_capacity'] = POLICY
    settings.setdefault('runner', {})['min_free_disk_gb'] = 0
    settings['runner']['uid'] = os.getuid()
    settings['harness'] = {'claude_binary': '/nonexistent/claude'}
    manifest, manifest_raw = portable_skills.verify_bundle(ROOT / 'skills')
    manifest_pin = portable_skills.digest(manifest_raw)
    definition = {'project': 'example', 'skill_manifest_sha256': manifest_pin, 'nodes': [
        {'id': role, 'role': role, 'title': 'Normalize ' + role,
         'goal': 'Normalize whitespace in the ' + role + ' field',
         'accept': ['Collapse whitespace and trim ends'], 'depends_on': []}
        for role in ('title', 'company')]}
    conn = sqlite3.connect(state / 'db/proctor.db', isolation_level=None)
    conn.row_factory = sqlite3.Row
    db.init(conn)
    side = sqlite3.connect(root / 'side.sqlite', isolation_level=None)
    private_git_lab.init_ledger(side)
    adapter = None
    try:
        st = source.stat()
        pin = {'digest': workflow.definition_hash(definition), 'nodes': ['title', 'company'],
               'source': str(source), 'source_identity': [st.st_dev, st.st_ino], 'base': base,
               'project_sha256': hashlib.sha256(json.dumps(project, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}
        ids = []
        measurements = []
        # Internal unit-test seam only: main() never passes this argument.
        real_available = disk_capacity.available_bytes if _test_available_bytes is None else _test_available_bytes
        def measured_available():
            value = real_available()
            exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workflow_disk_claims'").fetchone()
            held = sum(row[0] for row in conn.execute('SELECT bytes FROM workflow_disk_claims')) if exists else 0
            measurements.append({'available_bytes': value, 'held_bytes': held,
                                 'proposed_bytes': 6 * disk_capacity.GIB,
                                 'projected_bytes': value - held - 6 * disk_capacity.GIB,
                                 'time_ns': time.time_ns()})
            return value
        with mock.patch.object(orch, 'load_settings', return_value=settings), mock.patch.object(disk_capacity, 'available_bytes', side_effect=measured_available):
            for node in definition['nodes']:
                ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'], role=node['role'], harness='mock', model=None, mock='good', force=False, json=True, workflow_definition=definition, workflow_node=node['id'], workflow_key=workflow.node_key(workflow.definition_hash(definition), node['id']))
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    orch.cmd_submit(ns, conn, **({'lab_pin': pin} if ids else {}))
                ids.append(json.loads(out.getvalue())['id'])
        require(len(set(ids)) == 2 and conn.execute('SELECT count(*) FROM jobs').fetchone()[0] == 2, 'admission failed')
        claims = [dict(row) for row in conn.execute('SELECT job,bytes FROM workflow_disk_claims ORDER BY job')]
        require(len(measurements) == 2 and len(claims) == 2, 'disk admission evidence missing')
        admitted_ids = tuple(ids)
        digest = stage(conn, PairProof(definition, project, base, ids), settings)
        conn.close()
        conn = sqlite3.connect(state / 'db/proctor.db', isolation_level=None)
        conn.row_factory = sqlite3.Row
        ids = list(reopen(conn, digest, definition, project, base, settings))
        require(tuple(ids) == admitted_ids, 'handoff changed admitted job identities')
        identities = {jid: {'job': jid, 'project': 'example', 'source': str(source), 'base': base, 'branch': 'main'} for jid in ids}
        store = root / 'private'
        store.mkdir(mode=0o700)
        controls = None
        if jobfill:
            controls = {}
            for jid in ids:
                control = root / ('control-' + jid)
                control.mkdir(mode=0o700)
                controls[jid] = str(control)
        xfer = root / 'xfer'
        xfer.mkdir(mode=0o700)
        gs = (source / '.git').stat()
        source_identity = {'path': str(source), 'dev': st.st_dev, 'ino': st.st_ino, 'common_dir': str(source / '.git'), 'common_dev': gs.st_dev, 'common_ino': gs.st_ino, 'xfer': str(xfer)}
        def make_gate(c, s):
            obj = RunningPairSupervisor(c, s, store, identities, common.load_project, ids, PairProof(definition, project, base, ids), mock_skill_worker=True, handoff_digest=digest, jobfill_release_dirs=controls)
            obj.startup_inventory = lambda known: set()  # no Docker daemon exists in this lab
            obj.settings = settings
            require(obj.startup_reconcile(), 'startup inventory failed')
            obj.enable_sibling_join_evidence(ids)
            return obj
        roles = dict(zip(ids, ('title', 'company')))
        adapter = LocalTransport(root, roles, OUTPUTS)
        snapshots = []
        if not fault:
            cli = [sys.executable, '-B', '-m', 'proctor.cli', '--json', 'submit', 'example',
                   'Check whitespace on the synthetic title field', '-a', 'Whitespace normalization remains correct',
                   '--role', 'title', '--harness', 'mock', '--mock', 'good', '--key', 'queue-observation', '--quiet']
            first = json.loads(command(*cli))
            repeat = json.loads(command(*cli))
            require(first.get('state') == 'queued' and isinstance(first.get('id'), str)
                    and repeat == {'id': first['id'], 'state': 'queued', 'duplicate': True}, 'serial submit idempotency failed')
            third = first['id']
            def observe(stage, count=3):
                snapshots.append(queue_snapshot(conn, orch.Store('example'), ids, third, stage, count))
            observe('before-tick')
        with mock.patch('proctor.supervisor.load_settings', return_value=settings), mock.patch('grp.getgrnam', side_effect=KeyError('proctor')), mock.patch('proctor.supervisor.proctor_gid', return_value=12345), mock.patch('proctor.supervisor.docker', side_effect=adapter), mock.patch('proctor.supervisor.docker_daemon_id', return_value='offline-daemon'), mock.patch('proctor.supervisor.Supervisor.step_publish', side_effect=AssertionError('publication forbidden')):
            gate = make_gate(conn, side)
            gate.tick()
            def handoff_evidence():
                rows = conn.execute('SELECT digest FROM mock_pair_consumed WHERE id=1').fetchall()
                require(len(rows) == 1 and rows[0][0] == digest, 'handoff consumption mismatch')
                return {'digest': digest, 'jobs': list(ids), 'scope': 'mock-only',
                        'authority': 'none', 'consumed_digest': rows[0][0]}
            handoff = handoff_evidence()
            if not fault:
                observe('sync-requested')
            request_ids = tuple(db.meta(db.job(conn, jid))['sync_req'] for jid in ids)
            dispatch = lab_sync.OfflinePairDispatch(request_ids, identities, source_identity,
                                                    common.load_project, pin['project_sha256'])
            broker.broker_loop(lambda: conn, offline_pair=dispatch)
            broker_sync = []
            for jid, rid in zip(ids, request_ids):
                req = conn.execute('SELECT * FROM requests WHERE id=?', (rid,)).fetchone()
                require(req is not None and req['job_id'] == jid and req['kind'] == 'sync'
                        and req['status'] == 'done', 'broker sync request mismatch')
                result = json.loads(req['result'])
                require(result.get('head') == base and result.get('remote') is None
                        and lab_sync.verify_transfer(conn, jid, rid, result), 'broker sync evidence mismatch')
                transfer = conn.execute('SELECT size,sha256 FROM lab_sync_evidence WHERE job=? AND request=?', (jid, rid)).fetchone()
                broker_sync.append({'job': jid, 'request': rid, 'head': result['head'],
                                    'size': transfer['size'], 'sha256': transfer['sha256']})
            gate.tick()
            if not fault:
                observe('baseline-launched')
            require(len(adapter.starts) == 2, 'baseline launches missing')
            for cid in adapter.starts:
                child = adapter.children[cid]
                require(child.wait(timeout=20) == 0, 'baseline process failed: ' + child.communicate()[1].decode(errors='replace'))
            worker_launch_ns = time.time_ns()
            gate.tick()
            workers = adapter.starts[2:]
            require(len(workers) == 2, 'workers not launched')
            deadline = time.monotonic() + 15
            attempts = [db.job(conn, jid)['current_attempt'] for jid in ids]
            markers = [gate.jdir(jid) / 'out/worker-r0' / (('fixture-' + aid + '/ready') if jobfill else 'ready') for jid, aid in zip(ids, attempts)]
            while not all(p.exists() for p in markers) and time.monotonic() < deadline:
                require(all(adapter.children[c].poll() is None for c in workers), 'worker exited before barrier')
                time.sleep(.02)
            require(all(p.exists() for p in markers) and all(adapter.children[c].poll() is None for c in workers), 'overlap barrier failed')
            barrier_observed_ns = time.time_ns()
            barrier_observed_monotonic_ns = time.monotonic_ns()
            pids = [adapter.children[c].pid for c in workers]
            require(len(set(pids)) == 2, 'worker pids not distinct')
            if not fault:
                observe('barrier')
            skill_evidence = [read_ready(p)[0] if jobfill else json.loads(p.read_text()) for p in markers]
            require(all(record['sha256'] == SKILL_SHA256 and (jobfill or record['pid'] == pid)
                        and record['verified_ns'] <= barrier_observed_ns
                        for record, pid in zip(skill_evidence, pids)), 'skill verification evidence mismatch')
            def public_skill_records():
                records = []
                for jid in ids:
                    inp = gate.jdir(jid) / 'in-worker/r0'
                    out = gate.jdir(jid) / 'out/worker-r0'
                    payload = (inp / 'skill-payload.json').read_bytes()
                    evidence = json.loads((out / 'skill-evidence.json').read_bytes())
                    require((inp / 'skill-pin').read_text() == manifest_pin
                            and set(evidence) == {'manifest', 'files', 'input_sha256', 'pid'}
                            and evidence['manifest'] == manifest_pin and evidence['files'] == manifest['files']
                            and evidence['input_sha256'] == hashlib.sha256(payload).hexdigest()
                            and type(evidence['pid']) is int and evidence['pid'] > 0,
                            'public skill evidence mismatch')
                    records.append({'job': jid, 'payload_sha256': evidence['input_sha256'], 'evidence': evidence})
                require(len({r['evidence']['pid'] for r in records}) == 2, 'verifier pids not distinct')
                return records
            public_workers = public_skill_records()
            def recheck_public_skill():
                binding = json.loads(conn.execute('SELECT binding FROM running_pair_binding').fetchone()[0])
                require(binding.get('mock_skill_worker') is True and binding['jobs'] == ids
                        and binding['definition']['skill_manifest_sha256'] == manifest_pin
                        and all(db.meta(db.job(conn, jid)).get('workflow_skill_manifest_sha256') == manifest_pin for jid in ids)
                        and public_skill_records() == public_workers, 'reopened public skill evidence mismatch')
                return {'manifest_sha256': manifest_pin, 'workers': public_workers, 'reopened_verified': True}
            works = [gate.jdir(jid) / 'work' for jid in ids]
            require(works[0].stat().st_ino != works[1].stat().st_ino, 'worktrees not isolated')
            for jid, work in zip(ids, works):
                role = roles[jid]
                diff = command('git', '-C', str(work), 'diff', '--name-only').decode().splitlines()
                require(diff == [role + '.py'] and (work / (role + '.py')).read_text() == OUTPUTS[role], 'worker scope/output mismatch')
            if fault:
                def attempts():
                    result = []
                    for jid, cid in zip(ids, workers):
                        row = db.job(conn, jid)
                        attempt = conn.execute('SELECT id,job_id,seq,kind,status,container FROM attempts WHERE id=?', (row['current_attempt'],)).fetchone()
                        require(attempt is not None and attempt['job_id'] == jid and attempt['status'] == 'running', 'original attempt not running')
                        require(adapter.children[cid].poll() is None, 'original child not alive')
                        result.append(dict(attempt))
                    return result
                original = attempts()
                attempt_count = conn.execute('SELECT count(*) FROM attempts').fetchone()[0]
                starts_before = list(adapter.starts)
                creates_before = list(adapter.created)
                conn.close(); side.close()
                conn = sqlite3.connect(state / 'db/proctor.db', isolation_level=None); conn.row_factory = sqlite3.Row
                side = sqlite3.connect(root / 'side.sqlite', isolation_level=None)
                gate = make_gate(conn, side)
                inspection_offset = len(adapter.inspections)
                gate.tick()
                require(handoff_evidence() == handoff, 'reopened handoff consumption changed')
                public_skill = recheck_public_skill()
                reopened = attempts()
                inspected = adapter.inspections[inspection_offset:]
                require(reopened == original and adapter.starts == starts_before and list(adapter.created) == creates_before
                        and all(cid in inspected for cid in workers), 'restart did not observe original attempts or duplicated starts')
                sibling_before = dict(db.job(conn, ids[1]))
                with contextlib.redirect_stdout(io.StringIO()):
                    commands.cmd_cancel(argparse.Namespace(id=ids[0]), conn)
                gate.tick()
                cancelled = db.job(conn, ids[0])
                sibling = db.job(conn, ids[1])
                cancelled_attempt = conn.execute('SELECT status FROM attempts WHERE id=?', (original[0]['id'],)).fetchone()
                sibling_attempt = conn.execute('SELECT id,job_id,seq,kind,status,container FROM attempts WHERE id=?', (original[1]['id'],)).fetchone()
                require(cancelled['state'] == 'cancelled' and cancelled_attempt['status'] == 'aborted'
                        and adapter.children[workers[0]].poll() is not None, 'cancellation not verified')
                require(sibling['current_attempt'] == original[1]['id'] and sibling['cancel_requested'] == 0
                        and dict(sibling) == sibling_before and sibling_attempt is not None
                        and dict(sibling_attempt) == original[1] and adapter.children[workers[1]].poll() is None
                        and conn.execute('SELECT count(*) FROM attempts').fetchone()[0] == attempt_count
                        and adapter.starts == starts_before and list(adapter.created) == creates_before,
                        'sibling changed after cancellation')
                try:
                    gate.verify_sibling_join_evidence(ids)
                except Blocked as exc:
                    refusal = str(exc)
                    refusal_cause = str(exc.__cause__) if exc.__cause__ else None
                else:
                    raise RuntimeError('join evidence accepted cancelled incomplete pair')
                return None, {'mode': 'fault', 'base': base, 'jobs': ids, 'handoff': handoff,
                              'original_attempts': original, 'reopened_attempts': reopened, 'broker_sync': broker_sync,
                              'worker_pids': pids, 'starts_before': starts_before, 'starts_after': list(adapter.starts),
                              'reopened_inspections': inspected,
                              'cancelled': {'job': ids[0], 'state': cancelled['state'], 'attempt_status': cancelled_attempt['status']},
                              'sibling': {'job': ids[1], 'attempt': original[1], 'alive': True},
                              'join_refused': True, 'join_refusal': refusal, 'join_refusal_cause': refusal_cause,
                              'fixture_skill': {'trusted_sha256': SKILL_SHA256, 'workers': skill_evidence},
                              'public_skill': public_skill,
                              'disk': {'measurement_source': 'statvfs' if _test_available_bytes is None else 'synthetic-unit-test',
                                       'measurements': measurements, 'claims': claims}}
            barrier_release_ns = time.time_ns()
            barrier_release_monotonic_ns = time.monotonic_ns()
            jobfill_barrier = None
            if jobfill:
                jobfill_barrier = release_jobfill_pair(conn, gate, adapter, ids, roles, workers,
                                                       attempts, markers, controls, worker_launch_ns, skill_evidence)
            for cid in workers:
                if not jobfill:
                    adapter.children[cid].stdin.write(b'release\n')
                    adapter.children[cid].stdin.flush()
                require(adapter.children[cid].wait(timeout=15) == 0, 'worker failed')
            gate.tick()
            observe('validation-launched')
            rows = [db.job(conn, jid) for jid in ids]
            candidates = [r['candidate_commit'] for r in rows]
            require(all(candidates) and len(set(candidates)) == 2 and len(adapter.starts) == 6, 'candidate freeze failed')
            for cid in adapter.starts[4:6]:
                require(adapter.children[cid].wait(timeout=20) == 0, 'validation process failed')
            gate.tick()
            observe('siblings-validated')
            sibling_checks = []
            for row in rows:
                checks = [tuple(r) for r in conn.execute("SELECT commit_sha,exit_code,status,required FROM checks WHERE job_id=? AND stage='validate-r0'", (row['id'],))]
                require(checks == [(row['candidate_commit'], 0, 'pass', 1)], 'sibling validation failed')
                sibling_checks.append({'job': row['id'], 'commit_sha': checks[0][0], 'exit_code': checks[0][1],
                                       'status': checks[0][2], 'required': checks[0][3]})
                mirror = gate.job_mirror(row)
                for name in ('title', 'company'):
                    content = command('git', '--git-dir', str(mirror), 'show', row['candidate_commit'] + ':' + name + '.py').decode()
                    require(content == (OUTPUTS[name] if roles[row['id']] == name else BASE_FILES[name]), 'frozen sibling content mismatch')
                changed = command('git', '--git-dir', str(mirror), 'diff', '--name-only', base, row['candidate_commit']).decode().splitlines()
                require(changed == [roles[row['id']] + '.py'], 'frozen sibling scope mismatch')
            gate.verify_sibling_join_evidence(ids)
            repo = root / 'join.git'
            command('git', 'init', '--bare', '-q', str(repo))
            repo.chmod(0o700)
            def git(*args, input=None, env=None):
                return command('git', '--git-dir', str(repo), *args, input=input, env=env).strip()
            for role, row in zip(('title', 'company'), rows):
                ref = 'refs/proctor/' + row['id'] + '/r0'
                git('fetch', '-q', '--no-tags', str(gate.job_mirror(row)), ref + ':refs/heads/' + role)
            git('update-ref', 'refs/heads/main', base)
            joined_result = gate.join_verified_siblings(ids[0], ids[1], str(repo), 'refs/heads/title', 'refs/heads/company', 'refs/proctor/lab/combined')
            joined = joined_result['commit']
            require(joined_result['parents'] == candidates and joined_result['landing_allowed'] is False, 'join parent mismatch')
            require(git('show', '-s', '--format=%P', joined).decode().split() == candidates, 'join parents mismatch')
            env = dict(os.environ, GIT_INDEX_FILE=str(root / 'independent-index'))
            git('read-tree', base, env=env)
            for role in ('title', 'company'):
                blob = git('hash-object', '-w', '--stdin', input=OUTPUTS[role].encode(), env=env).decode()
                git('update-index', '--add', '--cacheinfo', '100644,' + blob + ',' + role + '.py', env=env)
            require(git('write-tree', env=env).decode() == joined_result['tree'], 'independent tree mismatch')
            jid = gate.joined_validation_id(gate, joined)
            identity = dict(identities[ids[0]], job=jid)
            bundle = root / 'joined-base.bundle'
            command('git', '-C', str(source), 'bundle', 'create', str(bundle), 'refs/heads/main')
            mirror = private_git_lab.import_bundle(side, store, str(bundle), identity)
            command('git', '--git-dir', str(mirror), 'fetch', '-q', '--no-tags', str(repo), 'refs/proctor/lab/combined:refs/proctor/lab/combined')
            validator = LabSupervisor(conn, side, store, {jid: identity}, common.load_project)
            validator.settings = settings
            require(validator.admit_joined_validation(gate, joined) == jid, 'joined admission failed')
            require(validator.admit_joined_validation(gate, joined) == jid, 'joined admission replay failed')
            validator.enable_joined_check_evidence(gate, jid, joined)
            validator.mkdir(validator.jdir(jid) / 'in')
            adapter.joined_job, adapter.fail_joined = jid, fail_joined
            validator.launch_checks(db.job(conn, jid), project, 'validate-r0', joined)
            cid = adapter.starts[-1]
            pin = json.loads(side.execute('SELECT binding FROM lab_joined_launches WHERE job=?', (jid,)).fetchone()[0])
            trusted = {key: pin[key] for key in ('job', 'attempt', 'stage', 'candidate', 'launch_id')}
            require(adapter.children[cid].wait(timeout=20) == 0, 'joined check runner failed')
            try:
                validator.step_container(db.job(conn, jid), project)
            except Exception as exc:
                raise RuntimeError('joined check rejected: ' + str(exc)) from exc
            checks = [tuple(r) for r in conn.execute("SELECT commit_sha,exit_code,status,required FROM checks WHERE job_id=? AND stage='validate-r0'", (jid,))]
            require(checks == [(joined, 0, 'pass', 1)], 'joined check did not pass')
            check_work = Path(next(v[3] for v in adapter.invocations if v[0] == 'validate-r0' and v[1] == jid))
            require(command('git', '-C', str(check_work), 'rev-parse', 'HEAD').decode().strip() == joined, 'joined checkout mismatch')
            for role in ('title', 'company'):
                require((check_work / (role + '.py')).read_text() == OUTPUTS[role], 'joined expected blob mismatch')
            # The expectations are controller-owned and never granted to workers.
            script = "import runpy;\nfor name in ('title','company'):\n f=runpy.run_path(name+'.py')['normalize']; assert f('  Senior  Data\\tEngineer  ') == 'Senior Data Engineer'; assert f('\\n  ') == ''\n"
            subprocess.run(['/usr/bin/python3', '-I', '-c', script], cwd=check_work, env={'PATH': '/usr/bin:/bin', 'HOME': str(root / 'home'), 'PYTHONDONTWRITEBYTECODE': '1'}, check=True, capture_output=True, timeout=20)
            conn.close(); side.close()
            conn = sqlite3.connect(state / 'db/proctor.db', isolation_level=None); conn.row_factory = sqlite3.Row
            side = sqlite3.connect(root / 'side.sqlite', isolation_level=None)
            gate = make_gate(conn, side)
            require(handoff_evidence() == handoff, 'reopened handoff consumption changed')
            validator = LabSupervisor(conn, side, store, {jid: identity}, common.load_project)
            validator.settings = settings
            require(validator.verify_joined_result(gate, trusted), 'reopened joined verification failed')
            public_skill = recheck_public_skill()
            observe('reopened', 4)
            for item in sibling_checks:
                persisted = [tuple(r) for r in conn.execute("SELECT commit_sha,exit_code,status,required FROM checks WHERE job_id=? AND stage='validate-r0'", (item['job'],))]
                require(persisted == [(item['commit_sha'], item['exit_code'], item['status'], item['required'])]
                        and db.job(conn, item['job'])['candidate_commit'] == item['commit_sha'],
                        'reopened sibling validation mismatch')
            require(git_source('rev-parse', 'refs/heads/main') == base, 'source head moved')
            receipt = {'schema': 1, 'project': 'example', 'job_id': jid, 'candidate_sha': joined, 'check': 'joined-registered-and-whitespace', 'passed': True}
            evidence = {'base': base, 'source_head': git_source('rev-parse', 'refs/heads/main'), 'jobs': ids, 'handoff': handoff, 'broker_sync': broker_sync,
                        'candidates': candidates, 'joined': joined, 'parents': joined_result['parents'],
                        'tree': joined_result['tree'], 'worker_pids': pids, 'reopened_verified': True,
                        'barrier': {'observed_ns': barrier_observed_ns, 'release_ns': barrier_release_ns,
                                    'observed_monotonic_ns': barrier_observed_monotonic_ns,
                                    'release_monotonic_ns': barrier_release_monotonic_ns},
                        'disk': {'measurement_source': 'statvfs' if _test_available_bytes is None else 'synthetic-unit-test',
                                 'policy': json.loads(disk_capacity.policy(settings)), 'measurements': measurements,
                                 'claims': claims, 'filesystem_dev': state.stat().st_dev},
                        'fixture_skill': {'trusted_sha256': SKILL_SHA256, 'workers': skill_evidence},
                        'public_skill': public_skill,
                        'registered_check': checks, 'sibling_checks': sibling_checks,
                        **({'jobfill_barrier': jobfill_barrier} if jobfill else {}),
                        'serial_queue': {'first': first, 'repeat': repeat, 'snapshots': snapshots}, 'trusted_launch': trusted,
                        'fixture_sha256': {name: hashlib.sha256(BASE_FILES[name].encode()).hexdigest() for name in BASE_FILES},
                        'output_sha256': {name: hashlib.sha256(OUTPUTS[name].encode()).hexdigest() for name in OUTPUTS},
                        'definition_sha256': workflow.definition_hash(definition), 'project_sha256': pin.get('project_sha256') if 'project_sha256' in pin else hashlib.sha256(json.dumps(project, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}
            return receipt, evidence
    finally:
        if adapter is not None:
            adapter.close()
        conn.close(); side.close()


def write_new(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(value, stream, sort_keys=True)
        stream.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt', type=Path)
    parser.add_argument('--evidence', type=Path)
    parser.add_argument('--fail-joined', action='store_true', help='exercise actual failing registered joined check')
    parser.add_argument('--fault', action='store_true', help='reopen live pair and cancel one; emit fault evidence only')
    parser.add_argument('--jobfill', action='store_true', help='use the detached fixture release barrier')
    args = parser.parse_args()
    if args.fault and (args.receipt is not None or args.fail_joined or args.jobfill):
        parser.error('--fault cannot be combined with --receipt or --fail-joined')
    if not args.fault and args.receipt is None:
        parser.error('--receipt is required outside fault mode')
    if os.geteuid() == 0:
        parser.error('run as an ordinary user')
    for path in (args.receipt, args.evidence):
        if path is not None and (path.exists() or path.is_symlink()):
            parser.error('output already exists')
    with tempfile.TemporaryDirectory(prefix='jobfill-pair-') as tmp:
        receipt, evidence = run(Path(tmp), args.fail_joined, fault=args.fault, jobfill=args.jobfill)
    if args.evidence:
        write_new(args.evidence, evidence)
    if args.fault:
        print(json.dumps(evidence, sort_keys=True))
    else:
        write_new(args.receipt, receipt)
        print(json.dumps(receipt, sort_keys=True))


if __name__ == '__main__':
    main()
