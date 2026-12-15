#!/usr/bin/env python3
"""Offline package exchange and admission rehearsal; no service or worker is launched.

Creates and retains a private, new directory beneath TMPDIR. Only fixed fixture
inputs are used. The earlier release is synthetic, not a historical build.
Service hooks and cancellation lifecycle are simulated; queued jobs are not
checked and this is not launch, worker, or production cutover qualification.
"""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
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
    shutil.copytree(ROOT / 'proctor', current, ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(ROOT / 'proctor', candidate, ignore=shutil.ignore_patterns('__pycache__'))
    with (current / 'commands.py').open('ab') as f:
        f.write(b'\n# synthetic earlier release for offline rehearsal\n')
    shutil.copytree(ROOT / 'config', etc)
    project = etc / 'projects/example/project.toml'
    text = project.read_text().replace('/srv/projects/example', str(root / 'source'))
    text = text.replace('[orchestrator]\nenabled = false', '[orchestrator]\nenabled = true')
    text += '\nday_gap_hours = 0\n'
    project.write_text(text)
    source = root / 'source'
    command('git', 'init', '-q', '-b', 'main', str(source))
    (source / 'README').write_text('Offline fixture\n')
    command('git', '-C', str(source), 'add', 'README')
    command('git', '-C', str(source), '-c', 'user.name=Offline', '-c',
            'user.email=offline@localhost', 'commit', '-qm', 'fixture')
    (state / 'db').mkdir()
    (state / 'orch').mkdir()
    (state / 'run').mkdir()
    (state / 'run/supervisor.lock').touch()
    ledger = state / 'db/proctor.db'
    conn = sqlite3.connect(ledger, isolation_level=None)
    try:
        if conn.execute('PRAGMA journal_mode=WAL').fetchone()[0] != 'wal':
            raise RuntimeError('WAL unavailable')
        db.init(conn)
        identity = (ledger.stat().st_dev, ledger.stat().st_ino)
        old, new = release_id(current), release_id(candidate)
        if old == new:
            raise RuntimeError('release identities must differ')
        calls = []
        class SimulatedServices:
            def idle(self): calls.append('idle')
            def stop(self): calls.append('stop')
            def start(self): calls.append('start')
            def healthy(self): calls.append('healthy'); return True
        services = SimulatedServices()
        backups = root / 'backups'
        def plan(package, digest):
            return project_update.plan(current, package, etc, state, digest, backups)
        def activate(package, before, after):
            return project_update.activate(current, package, etc, state, before, after, backups, services)
        def cli(*args):
            return command('/usr/bin/python3', '-IB', str(current / 'cli.py'), *args)
        def submit(title):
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
        if json.loads(cli('--json', 'version'))['release_sha256'] != new:
            raise RuntimeError('CLI did not report target release')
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
        cli('cancel', first)
        # Exercise the real queued-cancellation handler in a fresh interpreter;
        # this is not a supervisor launch or job execution.
        code = '''import sys\nsys.path.insert(0, sys.argv[1])\nfrom proctor import db, supervisor\ns=supervisor.Supervisor()\nj=db.job(s.conn,sys.argv[2])\nassert j['state']=='queued' and j['cancel_requested']\ns.handle_cancel(j)\ns.conn.close()\n'''
        command('/usr/bin/python3', '-IB', '-c', code, str(root / 'live'), first)
        cli('--json', 'orch', 'handled', first, '--outcome', 'cancelled', '--note', 'offline rehearsal')
        planner = state / 'orch/example/state.json'
        planner_before = planner.read_bytes()
        recorded = json.loads(planner_before)
        if recorded['handled'][first]['outcome'] != 'cancelled':
            raise RuntimeError('planner decision missing')
        reverse_plan = plan(Path(forward['previous']), old)
        (root / 'reverse-preflight.json').write_text(json.dumps(reverse_plan, indent=2, sort_keys=True))
        if reverse_plan['status'] != 'compatible':
            raise RuntimeError('reverse refused: ' + reverse_plan['status'])
        reverse = activate(Path(forward['previous']), new, old)
        retained = planner.read_bytes() == planner_before
        if reverse['status'] != 'updated' or not retained or release_id(current) != old:
            raise RuntimeError('reverse or planner retention failed')
        if json.loads(cli('--json', 'version'))['release_sha256'] != old:
            raise RuntimeError('CLI did not report reversed release')
        second = submit('offline after reversal')
        row = conn.execute('SELECT state FROM jobs WHERE id=?', (second,)).fetchone()
        same = identity == (ledger.stat().st_dev, ledger.stat().st_ino)
        if not same or not row or row[0] != 'queued' or first == second:
            raise RuntimeError('post-reversal admission failed')
        if conn.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('ledger integrity check failed')
        report = {'artifact_root': str(root), 'forward': forward['status'], 'reverse': reverse['status'],
                  'old_release': old, 'new_release': new, 'first_job': first,
                  'post_reverse_job': second, 'post_reverse_state': row[0], 'same_ledger': same,
                  'planner_retained': retained, 'service_hooks': 'simulated',
                  'job_execution': 'not launched or checked', 'service_calls': calls}
        (root / 'summary.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
        print(json.dumps(report, sort_keys=True))
    finally:
        conn.close()


if __name__ == '__main__':
    main()
