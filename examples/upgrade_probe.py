"""Bounded real-process, offline startup/hold seam for the upgrade rehearsal."""
import hashlib
import json
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path


def run(*args, **kwargs):
    probe = _run(*args, **kwargs)
    try:
        next(probe)
    except StopIteration as result:
        return result.value
    finally:
        probe.close()
    raise RuntimeError('unexpected checked probe yield')


@contextmanager
def checked_context(*args):
    probe = _run(*args, healthy_inventory=True, checked_workflow=True)
    try:
        yield next(probe)
    finally:
        probe.close()


def _run(root, env, current, candidate, etc, state, conn, old, new, project_update, *, kill_broker=False, healthy_inventory=False, checked_workflow=None):
    generations = []
    active = {}
    ledger = state / 'db/proctor.db'
    identity = [ledger.stat().st_dev, ledger.stat().st_ino]
    backup = root / 'backups'
    old_commands = hashlib.sha256((current / 'commands.py').read_bytes()).hexdigest()
    new_commands = hashlib.sha256((candidate / 'commands.py').read_bytes()).hexdigest()
    def manifest(package):
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(package.glob('*.py'))}
    old_manifest, new_manifest = manifest(current), manifest(candidate)
    fence_sha256 = hashlib.sha256(project_update.STUB).hexdigest()
    probe = Path(__file__).with_name('upgrade_service_probe.py')
    cli_during_start = None
    cli_starts, admission_starts, fence_starts, partial_admissions, admission_before = [], [], [], [], []
    health_reason = None

    def admission_status():
        return subprocess.run(['/usr/bin/python3', '-IB', str(current / 'cli.py'), '--json',
                               'orch', 'submit', 'example', '--title', 'blocked fixture',
                               '--goal', 'offline fixture', '-a', 'fixture only',
                               '--harness', 'mock', '--mock', 'good'], env=env,
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=15).returncode

    def cli_version():
        result = subprocess.run(['/usr/bin/python3', '-IB', str(current / 'cli.py'), '--json', 'version'],
                                env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15)
        if result.returncode:
            raise RuntimeError('released CLI unavailable: ' + result.stderr)
        return json.loads(result.stdout)['release_sha256']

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
            record['exit_code'] = proc.returncode
        active.clear()

    class Services:
        def idle(self):
            if len(active) != 2 or any(p.poll() is not None for p, _, _ in active.values()):
                raise RuntimeError('private child exited before stop')
            if checked_workflow is None and any(conn.execute('SELECT 1 FROM ' + table + ' LIMIT 1').fetchone()
                   for table in ('jobs', 'requests', 'outbox')):
                raise RuntimeError('private fixture is not idle')
            if checked_workflow is not None:
                for query in ("SELECT 1 FROM jobs WHERE state != 'ready_for_review' LIMIT 1",
                              "SELECT 1 FROM requests WHERE status NOT IN ('done','error') LIMIT 1",
                              "SELECT 1 FROM outbox WHERE status NOT IN ('sent','skipped') LIMIT 1",
                              "SELECT 1 FROM attempts WHERE ended_at IS NULL OR status IN ('running','lost') LIMIT 1",
                              "SELECT 1 FROM tokens WHERE revoked != 1 LIMIT 1"):
                    if conn.execute(query).fetchone():
                        raise RuntimeError('private fixture is not idle')
        def stop(self):
            stop_children()
        def start(self):
            nonlocal cli_during_start
            if healthy_inventory:
                admission_before.append(admission_status())
                if admission_before[-1] != 75:
                    raise RuntimeError('admission opened before children started')
            launch(fenced=True)
            cli_during_start = cli_status()
            if cli_during_start != 75:
                raise RuntimeError('CLI fence absent at startup')
            if healthy_inventory:
                cli_starts.append(cli_during_start)
                admission_starts.append(admission_status())
                fence_starts.append(conn.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'proctor_updating_%'").fetchone()[0])
                if admission_starts[-1] != 75 or fence_starts[-1] != 9:
                    raise RuntimeError('admission fence absent during startup')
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

    def launch(fenced=False):
        if active:
            raise RuntimeError('duplicate private child start')
        records = {}
        generations.append(records)
        for role in ('supervisor', 'broker'):
            marker = root / ('probe-%d-%s.json' % (len(generations), role))
            logpath = root / ('probe-%d-%s.log' % (len(generations), role))
            log = logpath.open('wb')
            try:
                args = ['/usr/bin/python3', '-IB', str(probe), str(root), role, str(marker)]
                if healthy_inventory:
                    args.append('--empty-inventory')
                proc = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            except BaseException:
                log.close()
                raise
            record = {}
            records[role] = record
            active[role] = (proc, log, record)
            if healthy_inventory and fenced and role == 'supervisor':
                partial_admissions.append(admission_status())
                if partial_admissions[-1] != 75:
                    raise RuntimeError('admission opened before both children started')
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
            expected_release = ((old, new, new, old) if checked_workflow is not None
                                else (old, new, old))[len(generations) - 1]
            expected_manifest = dict(old_manifest if expected_release == old else new_manifest)
            if fenced:
                expected_manifest['cli.py'] = fence_sha256
            if record['package_files_sha256'] != expected_manifest:
                raise RuntimeError('private child package identity mismatch')
            record['package_identity'] = expected_release
            record['cli_fenced'] = fenced
            if (record['pid'] != active[role][0].pid or record['ledger'] != identity
                    or record['module'] != str(current / (role + '.py'))
                    or record['module_sha256'] != hashlib.sha256((current / (role + '.py')).read_bytes()).hexdigest()
                    or record['commands_sha256'] != ((old_commands, new_commands, new_commands, old_commands)
                        if checked_workflow is not None else (old_commands, new_commands, old_commands))[len(generations) - 1]):
                raise RuntimeError('private child identity mismatch')
        records['supervisor']['startup_hold'] = 'startup hold:' in sup_log
        if healthy_inventory:
            inventory = root / ('probe-%d-supervisor.inventory' % len(generations))
            records['supervisor']['inventory_lookups'] = len(inventory.read_text().splitlines()) if inventory.exists() else 0
            if records['supervisor']['startup_hold'] or not records['supervisor']['inventory_lookups']:
                raise RuntimeError('private empty inventory did not establish readiness')
        elif not records['supervisor']['startup_hold']:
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
        if checked_workflow is not None:
            if not healthy_inventory:
                raise RuntimeError('checked workflow requires healthy inventory')
            def handoff():
                if not services.healthy():
                    raise RuntimeError('unhealthy children at handoff')
                records = generations[-1]
                stop_children()
                if active or set(records) != {'supervisor', 'broker'} or not all(
                        child.get('exited') and isinstance(child.get('exit_code'), int)
                        for child in records.values()):
                    raise RuntimeError('private children not reaped at handoff')
                if identity != [ledger.stat().st_dev, ledger.stat().st_ino]:
                    raise RuntimeError('ledger changed at handoff')
                return {'children': records, 'ledger': identity}
            def recover():
                launch()
                if not services.healthy():
                    raise RuntimeError('pre-reverse recovery not healthy')
                return True
            yield services, handoff, recover, generations, identity, old_commands, new_commands
            return
        if healthy_inventory:
            before = project_update.contents(conn)
            schema_before = conn.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name').fetchall()
            versions = [cli_version()]
            forward = project_update.activate(current, candidate, etc, state, old, new, backup, services)
            versions.append(cli_version())
            if forward['status'] != 'updated' or project_update.contents(conn) != before:
                raise RuntimeError('forward activation changed ledger or failed')
            repeat = project_update.activate(current, candidate, etc, state, new, new, backup, services)
            if repeat['status'] != 'current' or len(generations) != 2:
                raise RuntimeError('repeat started children')
            reverse = project_update.activate(current, Path(forward['previous']), etc, state, new, old, backup, services)
            versions.append(cli_version())
            after_contents = project_update.contents(conn)
            fences_after = conn.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'proctor_updating_%'").fetchone()[0]
            if (reverse['status'] != 'updated' or versions != [old, new, old]
                    or before != after_contents or fences_after or partial_admissions != [75, 75]
                    or admission_before != [75, 75]
                    or schema_before != conn.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name').fetchall()
                    or identity != [ledger.stat().st_dev, ledger.stat().st_ino]):
                raise RuntimeError('reverse activation failed or changed private ledger')
            return {'outcome': 'updated', 'forward': forward['status'], 'repeat': repeat['status'],
                    'reverse': reverse['status'], 'old_release': old, 'new_release': new,
                    'cli_versions': versions, 'cli_during_start': cli_starts,
                    'admission_during_start': admission_starts, 'partial_admissions': partial_admissions,
                    'admission_before_children': admission_before,
                    'fence_counts_during_start': fence_starts, 'fence_count_after': fences_after,
                    'ledger_unchanged': before == after_contents, 'ledger_before': before,
                    'ledger_after': after_contents, 'ledger': identity, 'artifact_root': str(root),
                    'live_package': str(current), 'generations': generations,
                    'old_commands_sha256': old_commands, 'new_commands_sha256': new_commands}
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
