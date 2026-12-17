#!/usr/bin/env python3
"""Offline package exchange and checked-job rehearsal; no service is launched.

Creates and retains a private, new directory beneath TMPDIR. Only fixed fixture
inputs are used. The earlier release is synthetic, not a historical build.
Service hooks and Docker transport are simulated; trusted fixture workers and
registered checks run locally without container isolation. Not production qualification.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HISTORICAL_PAIR = (
    ('5bea3e6c0871b740e661fa4d2b072979a23b2930', '2fc73f69e3e27e61aa5df572263d0535a6ab6702'),
    ('8c9ac9e50f63aa61b7e627f811cd4327b599cb87', '3d68b5cbac390d8393225fcea8868f67c4228391'),
)
HISTORICAL_RELEASES = (
    '87d881c322b137711f3b5cf112f9ac6dcfc44503b2b5c25fa428f37777899b1c',
    '4e6f796456ea80f97f2ffd81ac60dab627b47d77ff77627a826c270fbc170390',
)


def verify_attempt_releases(conn, job, expected, expected_policy=None):
    attempts = [row[0] for row in conn.execute(
        'SELECT id FROM attempts WHERE job_id=? ORDER BY id', (job,))]
    label = 'attempt release and policy' if expected_policy is not None else 'attempt release'
    try:
        events = [json.loads(data) for (data,) in conn.execute(
            "SELECT data FROM events WHERE job_id=? AND kind='runtime'", (job,))]
        identities = [item['attempt'] for item in events]
        if (not attempts or len(set(attempts)) != len(attempts)
                or len(events) != len(attempts) or len(set(identities)) != len(identities)
                or set(identities) != set(attempts)
                or any(item['release_sha256'] != expected or
                       (expected_policy is not None and item['policy_sha256'] != expected_policy)
                       for item in events)):
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise RuntimeError(label + ' evidence mismatch') from None
    return attempts


def verify_final_attempts(conn, jobs, expected_policy):
    return {job: verify_attempt_releases(conn, job, release, expected_policy)
            for job, release in jobs}


def prepare_fixture_settings(path, uid):
    """Put fixture-only execution settings on disk before policy is pinned."""
    path = Path(path)
    text = path.read_text()
    settings = tomllib.loads(text)
    if 'runner' in settings or 'harness' in settings or type(uid) is not int or uid <= 0:
        raise RuntimeError('unexpected fixture settings')
    path.write_text(text + '\n[runner]\nuid = %d\nmin_free_disk_gb = 0.001\n'
                    '[harness]\nclaude_binary = "/nonexistent/claude"\n' % uid)


def installed_policy(project_update, current, etc, state):
    """Read the active package's effective policy, never runtime events."""
    try:
        projects, settings = project_update.effective(Path(current), Path(etc), Path(state))
        inventory = sorted(p.name for p in (Path(etc) / 'projects').iterdir() if p.is_dir())
        if inventory != ['example'] or sorted(projects) != inventory or projects['example']['id'] != 'example':
            raise ValueError('registration mismatch')
        return project_update.fingerprint([projects['example'], settings])
    except Exception as exc:
        raise RuntimeError('installed policy could not be verified') from exc


def load_historical_pair(repo, old_dir, new_dir):
    """Read only regular, flat blobs from the two fixed local Git trees."""
    def git(*args):
        result = subprocess.run(['git', '-C', str(repo), *args], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=60,
                                env=dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0'))
        if result.returncode:
            raise RuntimeError('historical Git objects missing or unavailable')
        return result.stdout

    packages = []
    for commit, tree in HISTORICAL_PAIR:
        entry = git('ls-tree', commit, '--', 'proctor').decode('ascii').strip()
        if entry != '040000 tree ' + tree + '\tproctor':
            raise RuntimeError('historical commit tree mismatch')
        blobs = []
        for entry in git('ls-tree', '-z', tree).split(b'\0'):
            if not entry:
                continue
            meta, name = entry.split(b'\t', 1)
            mode, kind, oid = meta.split(b' ')
            if mode != b'100644' or kind != b'blob' or not name.endswith(b'.py') or b'/' in name:
                raise RuntimeError('historical package contains non-regular or unexpected entry')
            blobs.append((name.decode('ascii'), git('cat-file', 'blob', oid.decode('ascii'))))
        if not blobs:
            raise RuntimeError('historical package is empty')
        packages.append(blobs)
    for destination, blobs in zip((old_dir, new_dir), packages):
        destination.mkdir()
        for name, data in blobs:
            (destination / name).write_bytes(data)


def main():
    if sys.argv[1:] not in ([], ['--fail-candidate-check'], ['--real-startup-probe'],
                            ['--real-startup-kill-broker'], ['--real-startup-healthy'],
                            ['--real-startup-checked'],
                            ['--real-startup-checked', '--fail-candidate-check'],
                            ['--real-startup-checked', '--notify-first'],
                            ['--real-startup-checked', '--historical-pair'],
                            ['--real-startup-checked', '--historical-pair', '--fail-candidate-check'],
                            ['--real-startup-checked', '--historical-pair', '--notify-first']):
        raise SystemExit('usage: upgrade_rehearsal.py [--fail-candidate-check|--real-startup-probe|--real-startup-kill-broker|--real-startup-healthy|--real-startup-checked]')
    fail_candidate = '--fail-candidate-check' in sys.argv[1:]
    notify_first = '--notify-first' in sys.argv[1:]
    checked = sys.argv[1:2] == ['--real-startup-checked']
    historical = '--historical-pair' in sys.argv[1:]
    real_probe = sys.argv[1:] in (['--real-startup-probe'], ['--real-startup-kill-broker'], ['--real-startup-healthy'])
    if os.geteuid() == 0:
        raise RuntimeError('run as an ordinary user')
    os.umask(0o022)  # package exchange verifies standard package modes
    root = Path(tempfile.mkdtemp(prefix='proctor-upgrade-rehearsal-')).resolve()
    root.chmod(0o700)
    print('Retained rehearsal artifacts: ' + str(root), file=sys.stderr, flush=True)
    for name in ('home', 'tmp', 'state', 'live', 'release', 'source'):
        (root / name).mkdir(mode=0o700)
    state, etc = root / 'state', root / 'etc'
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(root / 'home'), 'TMPDIR': str(root / 'tmp'),
           'PROCTOR_ETC': str(etc), 'PROCTOR_STATE': str(state),
           'GIT_CONFIG_NOSYSTEM': '1', 'GIT_TERMINAL_PROMPT': '0', 'LANG': 'C.UTF-8'}
    os.environ.clear()
    os.environ.update(env)
    tempfile.tempdir = str(root / 'tmp')
    sys.path.insert(0, str(ROOT))
    from proctor import db, project_update
    from proctor.release import release_id

    sequence = 0
    def command(*args, cwd=None):
        nonlocal sequence
        sequence += 1
        p = subprocess.run(args, cwd=cwd or root, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=60)
        (root / ('command-%02d.json' % sequence)).write_text(json.dumps(
            {'args': args, 'returncode': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr}, indent=2))
        if p.returncode:
            raise RuntimeError('command failed (%d): %s' % (p.returncode, p.stderr))
        return p.stdout

    current, candidate = root / 'live/proctor', root / 'release/proctor'
    if historical:
        load_historical_pair(ROOT, current, candidate)
    else:
        shutil.copytree(ROOT / 'proctor', current, ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT / 'proctor', candidate, ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(ROOT / 'runner', root / 'live/runner', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(ROOT / 'images/base', root / 'live/images/base')
    if not historical:
        with (current / 'commands.py').open('ab') as f:
            f.write(b'\n# synthetic earlier release for offline rehearsal\n')
    shutil.copytree(ROOT / 'config', etc)
    prepare_fixture_settings(etc / 'settings.toml', os.getuid())
    project = etc / 'projects/example/project.toml'
    text = project.read_text().replace('/srv/projects/example', str(root / 'source'))
    text = text.replace('[orchestrator]\nenabled = false', '[orchestrator]\nenabled = true')
    check = 'git diff --quiet && git diff --cached --quiet && python3 -m py_compile title.py company.py'
    if fail_candidate:
        check += " && ! grep -Fq 'join(value.split())' title.py"
    text += '\nday_gap_hours = 0\n'
    if fail_candidate:
        text += '[limits]\nrepair_rounds = 0\n'
    text += ('[[checks]]\nname = "registered"\n'
             + 'command = "' + check + '"\nrequired = true\n')
    project.write_text(text)
    source = root / 'source'
    command('git', 'init', '-q', '-b', 'main', str(source))
    for name in ('title', 'company'):
        (source / (name + '.py')).write_text('def normalize(value):\n    return value\n')
    command('git', '-C', str(source), 'add', 'title.py', 'company.py')
    command('git', '-C', str(source), '-c', 'user.name=Offline', '-c',
            'user.email=offline@localhost', 'commit', '-qm', 'fixture')
    (state / 'db').mkdir()
    (state / 'orch').mkdir()
    (state / 'run').mkdir()
    (state / 'run/supervisor.lock').touch()
    ledger = state / 'db/proctor.db'
    conn = sqlite3.connect(ledger, isolation_level=None)
    probe_stack = ExitStack()
    try:
        if conn.execute('PRAGMA journal_mode=WAL').fetchone()[0] != 'wal':
            raise RuntimeError('WAL unavailable')
        db.init(conn)
        identity = (ledger.stat().st_dev, ledger.stat().st_ino)
        old, new = release_id(current), release_id(candidate)
        if historical and (old, new) != HISTORICAL_RELEASES:
            raise RuntimeError('historical package release identity mismatch')
        if old == new:
            raise RuntimeError('release identities must differ')
        expected_policy = installed_policy(project_update, current, etc, state) if checked else None
        def check_policy():
            if checked and installed_policy(project_update, current, etc, state) != expected_policy:
                raise RuntimeError('installed policy continuity changed')
        if real_probe:
            from upgrade_probe import run
            report = run(root, env, current, candidate, etc, state, conn, old, new, project_update,
                         kill_broker=sys.argv[1:] == ['--real-startup-kill-broker'],
                         healthy_inventory=sys.argv[1:] == ['--real-startup-healthy'])
            (root / 'real-startup-probe.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
            print(json.dumps(report, sort_keys=True))
            return
        real_services = handoff = recover = generations = ledger_identity = None
        handoffs = []
        recovered = False
        if checked:
            from upgrade_probe import checked_context
            (real_services, handoff, recover, generations, ledger_identity,
             old_commands, new_commands) = probe_stack.enter_context(
                checked_context(root, env, current, candidate, etc, state, conn, old, new, project_update))
        calls = []
        class SimulatedServices:
            def idle(self):
                calls.append('idle')
                if real_services: return real_services.idle()
            def stop(self):
                calls.append('stop')
                if real_services: return real_services.stop()
            def start(self):
                calls.append('start')
                if real_services: return real_services.start()
            def healthy(self):
                calls.append('healthy')
                return real_services.healthy() if real_services else True
        services = SimulatedServices()
        backups = root / 'backups'
        def plan(package, digest):
            return project_update.plan(current, package, etc, state, digest, backups)
        def activate(package, before, after):
            return project_update.activate(current, package, etc, state, before, after, backups, services)
        def cli(*args):
            return command('/usr/bin/python3', '-IB', str(current / 'cli.py'), *args)
        def submit(title):
            if notify_first and title == 'offline first':
                return json.loads(cli('--json', 'submit', 'example', 'offline fixture',
                                      '-a', 'fixture only', '--title', title,
                                      '--harness', 'mock', '--mock', 'good'))['id']
            return json.loads(cli('--json', 'orch', 'submit', 'example', '--title', title,
                                  '--goal', 'offline fixture', '-a', 'fixture only',
                                  '--harness', 'mock', '--mock', 'good'))['id']
        initial = plan(candidate, new)
        (root / 'preflight.json').write_text(json.dumps(initial, indent=2, sort_keys=True))
        if initial['status'] != 'compatible':
            raise RuntimeError('preflight refused: ' + initial['status'])
        forward = activate(candidate, old, new)
        if forward['status'] != 'updated':
            raise RuntimeError('forward switch did not complete')
        calls_after_forward = list(calls)
        repeat = activate(candidate, new, new)
        if repeat['status'] != 'current' or calls != calls_after_forward:
            raise RuntimeError('repeat activation was not a no-op')
        if json.loads(cli('--json', 'version'))['release_sha256'] != new:
            raise RuntimeError('CLI did not report target release')
        check_policy()
        if checked:
            handoffs.append(handoff())
        first = submit('offline first')
        busy = plan(Path(forward['previous']), old)
        (root / 'busy-preflight.json').write_text(json.dumps(busy, indent=2, sort_keys=True))
        if busy['status'] != 'busy':
            raise RuntimeError('queued job did not block reversal')
        before_busy, before_calls = project_update.contents(conn), list(calls)
        try:
            activate(Path(forward['previous']), new, old)
        except ValueError as exc:
            if 'busy' not in str(exc):
                raise
        else:
            raise RuntimeError('busy update unexpectedly succeeded')
        if (project_update.contents(conn) != before_busy or calls != before_calls
                or release_id(current) != new):
            raise RuntimeError('busy refusal changed state')
        first_checks = json.loads(command('/usr/bin/python3', '-IB',
                                            str(ROOT / 'examples/upgrade_checked_baseline.py'),
                                            str(root), str(root / 'live'), first, str(ROOT / 'examples')))
        check_policy()
        first_attempts = verify_attempt_releases(conn, first, new, expected_policy) if checked else []
        cli('--json', 'orch', 'reject', first, '--reason', 'offline fixture review')
        planner = state / 'orch/example/state.json'
        planner_before = planner.read_bytes()
        recorded = json.loads(planner_before)
        if recorded['handled'][first]['outcome'] != 'rejected':
            raise RuntimeError('planner decision missing')
        def job_history(jid):
            tables = ('events', 'checks', 'attempts', 'tokens', 'usage', 'gateway_blocks', 'outbox', 'requests')
            history = {'jobs': conn.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchall()}
            for table in tables:
                history[table] = conn.execute('SELECT * FROM ' + table + ' WHERE job_id=? ORDER BY rowid', (jid,)).fetchall()
            history['detached_launches'] = conn.execute(
                'SELECT * FROM detached_launches WHERE attempt_id IN (SELECT id FROM attempts WHERE job_id=?) ORDER BY rowid', (jid,)).fetchall()
            return history
        history_before = job_history(first)
        (root / 'first-history-before-reverse.json').write_text(json.dumps(history_before, indent=2))
        reverse_plan = plan(Path(forward['previous']), old)
        (root / 'reverse-preflight.json').write_text(json.dumps(reverse_plan, indent=2, sort_keys=True))
        outbox_hold = {'pending': conn.execute("SELECT count(*) FROM outbox WHERE status NOT IN ('sent','skipped')").fetchone()[0],
                       'transport': 'notifications held by offline probe' if checked else 'bounded job pass'}
        (root / 'outbox-hold.json').write_text(json.dumps(outbox_hold, indent=2, sort_keys=True))
        if reverse_plan['status'] != 'compatible':
            raise RuntimeError('reverse refused: ' + reverse_plan['status'] + ' ' + repr(reverse_plan['busy']))
        # Keep the real updater and its estimates; change only the available-byte
        # observation for this private fixture while exercising both entry points.
        previous = Path(forward['previous'])
        def manifest(base, exclude=()):
            return {str(p.relative_to(base)): (hashlib.sha256(p.read_bytes()).hexdigest()
                    if p.is_file() else 'directory') for p in sorted(base.rglob('*'))
                    if p not in exclude}
        def reversal_snapshot():
            return {'ledger': project_update.contents(conn), 'ledger_identity': list(identity),
                    'current_ledger_identity': [ledger.stat().st_dev, ledger.stat().st_ino],
                    'ledger_schema': conn.execute('SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name').fetchall(),
                    'planner_sha256': hashlib.sha256(planner.read_bytes()).hexdigest(),
                    'first_history': job_history(first), 'active_release': release_id(current),
                    'previous_release': release_id(previous), 'backups': manifest(backups),
                    'other_state': manifest(state, (ledger, Path(str(ledger) + '-wal'),
                                                    Path(str(ledger) + '-shm'))),
                    'service_calls': list(calls)}
        before_space = reversal_snapshot()
        real_statvfs = os.statvfs
        def low_available(path):
            if not Path(path).resolve().is_relative_to(root):
                raise RuntimeError('space injection escaped private rehearsal')
            fs = real_statvfs(path)
            return SimpleNamespace(f_frsize=fs.f_frsize, f_blocks=fs.f_blocks,
                                   f_files=fs.f_files, f_bavail=0, f_favail=fs.f_favail,
                                   f_fsid=getattr(fs, 'f_fsid', None))
        with patch.object(project_update.os, 'statvfs', side_effect=low_available):
            low_plan = plan(previous, old)
            if low_plan['status'] != 'deferred' or low_plan['storage']['sufficient']:
                raise RuntimeError('low-space plan did not defer')
            try:
                activate(previous, new, old)
            except ValueError as exc:
                activation_error = str(exc)
                if 'storage preflight deferred' not in activation_error:
                    raise
            else:
                raise RuntimeError('low-space activation unexpectedly succeeded')
        after_space = reversal_snapshot()
        if before_space != after_space:
            raise RuntimeError('low-space refusal changed package, state, history, backups or service calls')
        space = {'injection': 'f_bavail=0; other statvfs fields measured',
                 'measured_plan': reverse_plan, 'injected_plan': low_plan,
                 'activation_error': activation_error, 'unchanged': before_space == after_space,
                 'before': before_space, 'after': after_space}
        (root / 'low-space-reversal.json').write_text(json.dumps(space, indent=2, sort_keys=True))
        if checked:
            recovered = recover()
        reverse = activate(Path(forward['previous']), new, old)
        retained = planner.read_bytes() == planner_before
        if reverse['status'] != 'updated' or not retained or release_id(current) != old:
            raise RuntimeError('reverse or planner retention failed')
        if json.loads(cli('--json', 'version'))['release_sha256'] != old:
            raise RuntimeError('CLI did not report reversed release')
        check_policy()
        history_after = job_history(first)
        (root / 'first-history-after-reverse.json').write_text(json.dumps(history_after, indent=2))
        history_retained = history_before == history_after
        if not history_retained:
            raise RuntimeError('first job history changed during reversal')
        if checked:
            handoffs.append(handoff())
        second = submit('offline after reversal')
        second_checks = json.loads(command('/usr/bin/python3', '-IB',
                                             str(ROOT / 'examples/upgrade_checked_baseline.py'),
                                             str(root), str(root / 'live'), second, str(ROOT / 'examples')))
        check_policy()
        second_attempts = verify_attempt_releases(conn, second, old, expected_policy) if checked else []
        row = conn.execute('SELECT state FROM jobs WHERE id=?', (second,)).fetchone()
        same = identity == (ledger.stat().st_dev, ledger.stat().st_ino)
        if not same or not row or row[0] != 'ready_for_review' or first == second:
            raise RuntimeError('post-reversal admission failed')
        if conn.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('ledger integrity check failed')
        cap = subprocess.run(['/usr/bin/python3', '-IB', str(current / 'cli.py'), '--json',
                              'orch', 'submit', 'example', '--title', 'offline third',
                              '--goal', 'offline fixture', '-a', 'fixture only',
                              '--harness', 'mock', '--mock', 'good'], env=env,
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        (root / 'cap-refusal.json').write_text(json.dumps(
            {'returncode': cap.returncode, 'stdout': cap.stdout, 'stderr': cap.stderr}, indent=2))
        if cap.returncode == 0 or 'tasks submitted today' not in cap.stdout + cap.stderr:
            raise RuntimeError('daily cap did not refuse third job')
        if conn.execute('SELECT count(*) FROM jobs').fetchone()[0] != 2:
            raise RuntimeError('cap refusal changed job history')
        report = {'artifact_root': str(root), 'forward': forward['status'], 'reverse': reverse['status'],
                  'old_release': old, 'new_release': new, 'first_job': first, 'first_checks': first_checks,
                  'post_reverse_checks': second_checks,
                  'post_reverse_job': second, 'post_reverse_state': row[0], 'same_ledger': same,
                  'planner_retained': retained, 'first_job_history_retained': history_retained,
                  'low_space_reversal': space,
                  'repeat': repeat['status'], 'cap_refused': True, 'service_hooks': 'simulated',
                  'job_execution': 'local simulated transport and trusted fixture worker', 'service_calls': calls}
        if historical:
            report['package_provenance'] = [
                {'commit': commit, 'proctor_tree': tree, 'release_sha256': digest}
                for (commit, tree), digest in zip(HISTORICAL_PAIR, HISTORICAL_RELEASES)]
        if checked:
            probe_stack.close()
            report.update(handoffs=handoffs, ledger=ledger_identity, generations=generations,
                          pre_reverse_recovery_healthy=recovered, service_hooks='private processes',
                          outbox_hold=outbox_hold, probe_cleanup_complete=True,
                          old_commands_sha256=old_commands, new_commands_sha256=new_commands)
        if checked:
            check_policy()
            final_attempts = verify_final_attempts(conn, [(first, new), (second, old)], expected_policy)
            if final_attempts != {first: first_attempts, second: second_attempts}:
                raise RuntimeError('attempt inventory changed after verification')
            report['policy_sha256'] = expected_policy
            report['attempt_releases'] = {
                first: {'release_sha256': new, 'policy_sha256': expected_policy, 'attempts': final_attempts[first]},
                second: {'release_sha256': old, 'policy_sha256': expected_policy, 'attempts': final_attempts[second]}}
        (root / 'summary.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
        print(json.dumps(report, sort_keys=True))
    finally:
        try:
            probe_stack.close()
        finally:
            conn.close()


if __name__ == '__main__':
    main()
