"""Bounded real-process, offline startup/hold seam for the upgrade rehearsal."""
import hashlib
import json
import subprocess
import time
from pathlib import Path


def run(root, env, current, candidate, etc, state, conn, old, new, project_update, *, kill_broker=False):
    generations = []
    active = {}
    ledger = state / 'db/proctor.db'
    identity = [ledger.stat().st_dev, ledger.stat().st_ino]
    backup = root / 'backups'
    old_commands = hashlib.sha256((current / 'commands.py').read_bytes()).hexdigest()
    new_commands = hashlib.sha256((candidate / 'commands.py').read_bytes()).hexdigest()
    probe = Path(__file__).with_name('upgrade_service_probe.py')
    cli_during_start = None
    health_reason = None

    def cli_status():
        return subprocess.run(['/usr/bin/python3', '-IB', str(current / 'cli.py'), '--json', 'version'],
                              env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=15).returncode

    def stop_children():
        for proc, _, _ in active.values():
            if proc.poll() is None:
                proc.terminate()
        for proc, log, record in active.values():
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=8)
            log.close()
            record['exited'] = proc.poll() is not None
        active.clear()

    class Services:
        def idle(self):
            if len(active) != 2 or any(p.poll() is not None for p, _, _ in active.values()):
                raise RuntimeError('private child exited before stop')
            if any(conn.execute('SELECT 1 FROM ' + table + ' LIMIT 1').fetchone()
                   for table in ('jobs', 'requests', 'outbox')):
                raise RuntimeError('private fixture is not idle')
        def stop(self):
            stop_children()
        def start(self):
            nonlocal cli_during_start
            launch()
            cli_during_start = cli_status()
            if cli_during_start != 75:
                raise RuntimeError('CLI fence absent at startup')
            if kill_broker:
                proc = active['broker'][0]
                proc.kill()
                proc.wait(timeout=8)
        def healthy(self):
            nonlocal health_reason
            # A dead child is a separate refusal from the real inventory hold.
            if len(active) != 2:
                health_reason = 'child missing'
            elif any(p.poll() is not None for p, _, _ in active.values()):
                health_reason = next(role + ' exited' for role, (p, _, _) in active.items() if p.poll() is not None)
            elif generations[-1]['supervisor']['startup_hold']:
                health_reason = 'supervisor inventory hold'
            else:
                health_reason = 'ready'
            return health_reason == 'ready'

    def launch():
        if active:
            raise RuntimeError('duplicate private child start')
        records = {}
        generations.append(records)
        for role in ('supervisor', 'broker'):
            marker = root / ('probe-%d-%s.json' % (len(generations), role))
            logpath = root / ('probe-%d-%s.log' % (len(generations), role))
            log = logpath.open('wb')
            try:
                proc = subprocess.Popen(['/usr/bin/python3', '-IB', str(probe), str(root), role, str(marker)],
                                        env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            except BaseException:
                log.close()
                raise
            record = {}
            records[role] = record
            active[role] = (proc, log, record)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if any(p.poll() is not None for p, _, _ in active.values()):
                logs = {role: (root / ('probe-%d-%s.log' % (len(generations), role))).read_text()
                        for role in active}
                raise RuntimeError('private child exited during startup: ' + repr(logs))
            sup_log = (root / ('probe-%d-supervisor.log' % len(generations))).read_text()
            if all((root / ('probe-%d-%s.json' % (len(generations), r))).is_file()
                   for r in records) and 'startup recovery complete' in sup_log:
                break
            time.sleep(.02)
        else:
            raise RuntimeError('private startup timeout')
        for role, record in records.items():
            record.update(json.loads((root / ('probe-%d-%s.json' % (len(generations), role))).read_text()))
            if (record['pid'] != active[role][0].pid or record['ledger'] != identity
                    or record['module'] != str(current / (role + '.py'))
                    or record['module_sha256'] != hashlib.sha256((current / (role + '.py')).read_bytes()).hexdigest()
                    or record['commands_sha256'] != (old_commands if len(generations) == 1 else new_commands)):
                raise RuntimeError('private child identity mismatch')
        records['supervisor']['startup_hold'] = 'startup hold:' in sup_log
        if not records['supervisor']['startup_hold']:
            raise RuntimeError('offline inventory was not held')

    services = Services()
    try:
        launch()
        # Both no-op and wrong-source refusal occur before any child hook.
        repeat = project_update.activate(current, current, etc, state, old, old, backup, services)
        if repeat['status'] != 'current' or len(generations) != 1:
            raise RuntimeError('repeat started children')
        try:
            project_update.activate(current, candidate, etc, state, new, new, backup, services)
        except ValueError as exc:
            if 'another release is active' not in str(exc):
                raise
        else:
            raise RuntimeError('wrong source unexpectedly accepted')
        if len(generations) != 1:
            raise RuntimeError('early refusal started children')
        try:
            project_update.activate(current, candidate, etc, state, old, new, backup, services)
        except ValueError as exc:
            error = str(exc)
            if 'new runtime not healthy' not in error:
                raise
        else:
            raise RuntimeError('offline startup unexpectedly healthy')
        receipts = list(backup.glob('update-*/receipt.json'))
        if len(receipts) != 1:
            raise RuntimeError('missing hold receipt')
        receipt_status = json.loads(receipts[0].read_text())['status']
        after = cli_status()
        fence_count = conn.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'proctor_updating_%'").fetchone()[0]
        if receipt_status != 'hold' or after != 75 or fence_count != 9:
            raise RuntimeError('failed startup reopened admission')
    finally:
        stop_children()
    return {'outcome': 'hold', 'error': error, 'receipt_status': receipt_status,
            'cli_during_start': cli_during_start, 'cli_after_hold': after,
            'fence_count': fence_count, 'ledger': identity, 'live_package': str(current),
            'generations': generations, 'repeat': repeat['status'], 'early_refusal': True,
            'health_reason': health_reason, 'old_commands_sha256': old_commands,
            'new_commands_sha256': new_commands}
