"""Admitted pair through the detached JobFill barrier (offline processes)."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DockerPairReleaseTests(unittest.TestCase):
    def test_docker_release_publishes_both_bound_slots(self):
        self.exercise('ok')

    def test_local_release_keeps_private_mode(self):
        self.exercise('local')

    def test_docker_refuses_uncertain_or_mismatched_pair_without_releasing(self):
        for mode in ('second-failure', 'second-malformed', 'wrong-id', 'wrong-label', 'stopped',
                     'wrong-work', 'wrong-out', 'writable-control', 'overlap', 'source-alias', 'swapped-marker',
                     'nonce-change', 'ledger-attempt', 'ledger-worker-id', 'late-first-ledger',
                     'late-second-ledger', 'claim-daemon-first', 'claim-daemon-second',
                     'daemon-drift', 'daemon-unknown', 'daemon-initial-unknown', 'bad-control-mode',
                     'late-output', 'late-release', 'replaced-work'):
            with self.subTest(mode=mode):
                self.exercise(mode)

    def exercise(self, mode):
        import sqlite3
        import tempfile
        import time
        import os
        from unittest import mock
        from types import SimpleNamespace
        sys.path.insert(0, str(ROOT / 'examples'))
        import jobfill_pair_lab as lab

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            conn = sqlite3.connect(':memory:')
            self.addCleanup(conn.close)
            conn.executescript('CREATE TABLE attempts (id,job_id,status,container,seq);'
                               'CREATE TABLE jobs (id,current_attempt,phase_container);'
                               'CREATE TABLE detached_launches (attempt_id,container_id,daemon_id,retiring);')
            ids, attempts = ['job1', 'job2'], ['attempt1', 'attempt2']
            workers = ['1' * 64, '2' * 64]
            roles = dict(zip(ids, ('title', 'company')))
            controls, markers, ready, replies = {}, [], [], {}
            started = time.time_ns() - 1000000
            for i, (jid, aid, cid) in enumerate(zip(ids, attempts, workers), 1):
                name = f'proctor-{jid}-1-worker-r0'
                conn.execute('INSERT INTO jobs VALUES (?,?,?)', (jid, aid, name))
                conn.execute('INSERT INTO attempts VALUES (?,?,?,?,?)', (aid, jid, 'running', name, 1))
                conn.execute('INSERT INTO detached_launches VALUES (?,?,?,?)', (aid, cid, 'lab-daemon', 0))
                jd = root / jid
                for path in (jd / 'work', jd / 'out/worker-r0' / ('fixture-' + aid), jd / 'control'):
                    path.mkdir(parents=True)
                (jd / 'out/worker-r0/worker.jsonl').write_bytes(b'')
                controls[jid] = jd / 'control'
                controls[jid].chmod(0o750)
                if mode == 'bad-control-mode' and i == 2:
                    controls[jid].chmod(0o700)
                marker = jd / 'out/worker-r0' / ('fixture-' + aid) / 'ready'
                record = {'sha256': lab.SKILL_SHA256, 'verified_ns': time.time_ns(), 'pid': 100 + i if mode == 'local' else 1,
                          'job_id': jid, 'attempt': aid, 'role': roles[jid], 'nonce': str(i) * 64}
                marker.write_text(json.dumps(record))
                markers.append(marker); ready.append(record)
                state = {'Status': 'running', 'Running': True, 'Paused': False, 'Restarting': False,
                         'Dead': False, 'Pid': 100 + i}
                labels = {'proctor.job': jid, 'proctor.attempt': aid, 'proctor.phase': 'worker-r0'}
                mounts = [{'Type': 'bind', 'Source': str(jd / source), 'Destination': dest, 'RW': rw}
                          for source, dest, rw in [('work', '/work', True), ('out/worker-r0', '/job/out', True),
                                                   ('control', '/job/fixture-control', False)]]
                replies[cid] = (cid, '/' + name, state, labels, mounts)
            calls = []
            info_calls = []
            def docker(*args, **kwargs):
                if args[:3] == ('info', '--format', '{{.ID}}'):
                    self.assertEqual(kwargs.get('timeout'), 10)
                    info_calls.append(True)
                    if mode == 'daemon-initial-unknown' or (mode == 'daemon-unknown' and len(info_calls) > 1):
                        return SimpleNamespace(returncode=1, stdout='')
                    return SimpleNamespace(returncode=0, stdout='other-daemon' if mode == 'daemon-drift' and len(info_calls) > 1 else 'lab-daemon')
                cid = args[-1]; calls.append(cid)
                ident, name, state, labels, mounts = replies[cid]
                state, labels = dict(state), dict(labels)
                mounts = [dict(m) for m in mounts]
                if cid == workers[1] and calls.count(cid) == 2:
                    if mode == 'second-failure':
                        return SimpleNamespace(returncode=1, stdout='')
                    if mode == 'second-malformed':
                        return SimpleNamespace(returncode=0, stdout='unknown')
                    if mode == 'wrong-id': ident = workers[0]
                    if mode == 'wrong-label': labels['proctor.job'] = ids[0]
                    if mode == 'stopped': state['Running'] = False
                    if mode == 'wrong-work': mounts[0]['Source'] = str(root / ids[0] / 'work')
                    if mode == 'wrong-out': mounts[1]['Source'] = str(root / ids[0] / 'out/worker-r0')
                    if mode == 'writable-control': mounts[2]['RW'] = True
                    if mode == 'overlap':
                        mounts.append({'Type': 'bind', 'Source': str(root / ids[0] / 'work'),
                                       'Destination': '/job/out/fixture-attempt2', 'RW': True})
                    if mode == 'source-alias':
                        mounts.append({'Type': 'bind', 'Source': str(root / ids[0] / 'work'),
                                       'Destination': '/other-work', 'RW': True})
                    if mode == 'late-first-ledger':
                        conn.execute('UPDATE detached_launches SET container_id=? WHERE attempt_id=?',
                                     (workers[1], attempts[0]))
                    if mode == 'late-second-ledger':
                        conn.execute('UPDATE jobs SET current_attempt=? WHERE id=?', (attempts[0], ids[1]))
                    if mode in ('claim-daemon-first', 'claim-daemon-second'):
                        idx = 0 if mode == 'claim-daemon-first' else 1
                        conn.execute('UPDATE detached_launches SET daemon_id=? WHERE attempt_id=?',
                                     ('other-daemon', attempts[idx]))
                    if mode == 'late-output': (root / ids[1] / 'out/worker-r0/report.json').write_text('{}')
                    if mode == 'late-release': (controls[ids[1]] / 'release').write_bytes(b'old')
                    if mode == 'replaced-work':
                        work = root / ids[1] / 'work'
                        work.rename(work.with_name('old-work'))
                        work.mkdir()
                    if mode == 'swapped-marker': markers[1].write_text(json.dumps(ready[0]))
                    if mode == 'nonce-change':
                        changed = dict(ready[1], nonce='a' * 64)
                        markers[1].write_text(json.dumps(changed))
                    if mode == 'ledger-attempt':
                        conn.execute('UPDATE jobs SET current_attempt=? WHERE id=?', (attempts[0], ids[1]))
                stdout = '\t'.join((ident, name, json.dumps(state), json.dumps(labels), json.dumps(mounts)))
                return SimpleNamespace(returncode=0, stdout=stdout)
            gate = SimpleNamespace(jdir=lambda jid: root / jid)
            if mode in ('ledger-attempt', 'ledger-worker-id'):
                # Mutate the second worker's ledger before its reinspection.
                original = docker
                def docker(*args, **kwargs):
                    response = original(*args, **kwargs)
                    if args[-1] == workers[0] and calls.count(workers[0]) == 2:
                        if mode == 'ledger-attempt':
                            conn.execute('UPDATE jobs SET current_attempt=? WHERE id=?', (attempts[0], ids[1]))
                        else:
                            conn.execute('UPDATE detached_launches SET container_id=? WHERE attempt_id=?',
                                         (workers[0], attempts[1]))
                    return response
            if mode == 'local':
                children = {cid: SimpleNamespace(pid=100 + i, poll=lambda: None)
                            for i, cid in enumerate(workers, 1)}
                created = {cid: ('--name', replies[cid][1][1:]) for cid in workers}
                by_name = {replies[cid][1][1:]: replies[cid][3] for cid in workers}
                adapter = SimpleNamespace(children=children, created=created,
                                          detached_groups={child.pid for child in children.values()},
                                          options=lambda spec: (None, None, by_name[spec[1]]))
                with mock.patch.object(lab.os, 'getpgid', side_effect=lambda pid: pid):
                    lab.release_jobfill_pair(conn, gate, adapter, ids, roles, workers, attempts,
                                             markers, controls, started, ready)
                self.assertTrue(all((controls[jid] / 'release').stat().st_mode & 0o777 == 0o600 for jid in ids))
                return
            args = (conn, gate, docker, ids, roles, workers, attempts, markers, controls, started, ready)
            if mode == 'ok':
                previous_umask = os.umask(0o077)
                try:
                    result = lab.release_jobfill_pair_docker(*args)
                finally:
                    os.umask(previous_umask)
                self.assertTrue(result['both_alive'])
                self.assertTrue(all((controls[jid] / 'release').exists() for jid in ids))
                self.assertTrue(all((controls[jid] / 'release').stat().st_mode & 0o777 == 0o640 for jid in ids))
                self.assertTrue(all((controls[jid] / 'release').stat().st_gid == os.getegid() for jid in ids))
                self.assertTrue(all(calls.count(cid) >= 2 for cid in workers))
                self.assertGreaterEqual(len(info_calls), 2)
            else:
                with self.assertRaises((RuntimeError, ValueError, OSError)):
                    lab.release_jobfill_pair_docker(*args)
                self.assertFalse((controls[ids[0]] / 'release').exists())
                if mode == 'late-release':
                    self.assertEqual((controls[ids[1]] / 'release').read_bytes(), b'old')
                else:
                    self.assertFalse((controls[ids[1]] / 'release').exists())
                self.assertTrue(all(not (controls[jid] / 'release.tmp').exists() for jid in ids))


class DockerTransitionTests(unittest.TestCase):
    def test_real_tick_launches_and_releases_scripted_docker_pair(self):
        for mode in ('ok', 'early-cancel', 'missing-baseline-claim', 'daemon-unavailable',
                     'late-baseline-claim', 'bad-baseline-report', 'early-daemon-drift', 'late-cancel', 'late-state',
                     'missing-worker-claim', 'expired', 'first-ready-changed'):
            with self.subTest(mode=mode):
                self.exercise_transition(mode)

    def exercise_transition(self, mode):
        script = r'''
import json, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, sys.argv[1])
import jobfill_pair_lab as lab
mode = sys.argv[2]

class Complete(Exception): pass
class Scripted(lab.LocalTransport):
    def __init__(self, *args, **kwargs):
        from proctor import db
        from proctor.running_pair import RunningPairSupervisor
        original_init = RunningPairSupervisor.__init__
        def init(obj, *a, **kw):
            for path in (kw.get('jobfill_release_dirs') or {}).values(): Path(path).chmod(0o750)
            original_init(obj, *a, **kw)
        # The supervisor already exists only after this transport is constructed.
        RunningPairSupervisor.__init__ = init
        original_tick = RunningPairSupervisor.tick
        active = False
        def tick(obj):
            nonlocal active
            rows = [db.job(obj.conn, jid) for jid in obj.pair]
            if not active and all(r['step'] == 'baseline' and r['phase_container'] for r in rows):
                active = True
                controls = [Path(obj.jobfill_release_dirs[jid]) for jid in obj.pair]
                starts_before = len(self.starts)
                if mode == 'early-cancel':
                    obj.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (obj.pair[0],))
                if mode == 'missing-baseline-claim':
                    obj.conn.execute('DELETE FROM detached_launches WHERE attempt_id=?', (rows[0]['current_attempt'],))
                if mode == 'bad-baseline-report':
                    (obj.jdir(obj.pair[1])/'out/baseline/checks.json').write_text('{}')
                self.gate = obj
                if mode == 'first-ready-changed':
                    original_read = lab.read_ready
                    first = [None]
                    def read(path):
                        if obj.pair[1] in str(path) and first[0] is None:
                            raise FileNotFoundError(str(path))
                        if obj.pair[1] in str(path) and first[0] is not None:
                            first_path = first[0]
                            data = json.loads(first_path.read_text())
                            data['nonce'] = 'a' * 64 if data['nonce'] != 'a' * 64 else 'b' * 64
                            first_path.write_text(json.dumps(data))
                            first[0] = None  # do this once
                            lab.read_ready = original_read
                        value = original_read(path)
                        if obj.pair[0] in str(path) and first[0] is None:
                            first[0] = path
                        return value
                    lab.read_ready = read
                try:
                    value = lab.tick_jobfill_pair_docker(obj, wait_seconds=1 if mode == 'expired' else 15)
                except (RuntimeError, ValueError, OSError) as exc:
                    assert mode != 'ok', repr(exc)
                    assert all(not (p/'release').exists() for p in controls), mode
                    assert all(not (p/'release.tmp').exists() for p in controls), mode
                    if mode in ('early-cancel', 'missing-baseline-claim', 'daemon-unavailable',
                                'late-baseline-claim', 'bad-baseline-report', 'early-daemon-drift'):
                        assert len(self.starts) == starts_before, mode
                    expected = {'early-cancel':'pair not at completed baselines',
                                'missing-baseline-claim':'baseline identity unavailable',
                                'daemon-unavailable':'docker daemon unavailable',
                                'late-baseline-claim':'baseline claim changed',
                                'bad-baseline-report':'incomplete report',
                                'early-daemon-drift':'baseline daemon changed',
                                'late-cancel':'worker job state changed',
                                'late-state':'worker job state changed',
                                'missing-worker-claim':'worker claim unavailable',
                                'expired':'barrier timeout',
                                'first-ready-changed':'ready identity or freshness mismatch'}
                    assert expected[mode] in str(exc), (mode, repr(exc))
                    result.append(str(exc))
                else:
                    assert mode == 'ok', mode
                    result.append(value)
                    assert all((p/'release').exists() for p in controls)
                raise Complete()
            value = original_tick(obj)
            if active and mode == 'missing-worker-claim':
                row = db.job(obj.conn, obj.pair[0])
                obj.conn.execute('DELETE FROM detached_launches WHERE attempt_id=?', (row['current_attempt'],))
            return value
        RunningPairSupervisor.tick = tick
        self.info_count = 0
        self.worker_inspections = {}
        super().__init__(*args, **kwargs)
    def __call__(self, *args, **kwargs):
        if args[0] == 'info':
            self.info_count += 1
            if mode == 'daemon-unavailable' and hasattr(self, 'gate'):
                return __import__('subprocess').CompletedProcess(args, 1, '', '')
            if mode == 'expired' and self.info_count == 4:
                __import__('time').sleep(1.1)
            identity = 'other-daemon' if mode == 'early-daemon-drift' and self.info_count >= 2 else 'offline-daemon'
            return __import__('subprocess').CompletedProcess(args, 0, identity, '')
        result = super().__call__(*args, **kwargs)
        if args[0] == 'inspect' and hasattr(self, 'gate') and '.Mounts' not in args[-2]:
            _, _, labels = self.options(self.created[args[-1]])
            if mode == 'late-baseline-claim' and labels.get('proctor.job') == self.gate.pair[1]:
                first = __import__('proctor.db', fromlist=['job']).job(self.gate.conn, self.gate.pair[0])
                self.gate.conn.execute('DELETE FROM detached_launches WHERE attempt_id=?', (first['current_attempt'],))
        if args[0] == 'inspect' and '.Mounts' in args[-2]:
            cid = args[-1]
            self.worker_inspections[cid] = self.worker_inspections.get(cid, 0) + 1
            _, _, labels = self.options(self.created[cid])
            if (labels['proctor.job'] == self.gate.pair[1] and self.worker_inspections[cid] == 2):
                if mode == 'late-cancel':
                    self.gate.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (self.gate.pair[0],))
                if mode == 'late-state':
                    self.gate.conn.execute("UPDATE jobs SET state='validating' WHERE id=?", (self.gate.pair[0],))
            spec = self.created[args[-1]]
            mounts = []
            for i, arg in enumerate(spec[:-1]):
                if arg == '-v':
                    src, dest, mount_mode = spec[i+1].split(':')
                    mounts.append({'Type':'bind', 'Source':src, 'Destination':dest, 'RW':mount_mode == 'rw'})
            result.stdout += '\t' + json.dumps(mounts)
        return result

result = []
with tempfile.TemporaryDirectory() as tmp:
    with mock.patch.object(lab, 'LocalTransport', Scripted):
        try: lab.run(Path(tmp), jobfill=True, _test_available_bytes=lambda: 100*1024**3)
        except Complete: pass
assert len(result) == 1 and (result[0]['both_alive'] if mode == 'ok' else isinstance(result[0], str))
'''
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples'), mode],
                              capture_output=True, text=True, timeout=90)
        self.assertEqual(proc.returncode, 0, proc.stderr)


class PairReleaseTests(unittest.TestCase):
    def test_admitted_pair_reaches_release_and_verified_join(self):
        script = '''
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from jobfill_pair_lab import run
with tempfile.TemporaryDirectory() as tmp:
    receipt, evidence = run(Path(tmp), jobfill=True, _test_available_bytes=lambda: 100*1024**3)
    print(json.dumps({'receipt': receipt, 'evidence': evidence}))
'''
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples')],
                              capture_output=True, text=True, timeout=180)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertTrue(result['receipt']['passed'])
        e = result['evidence']
        barrier = e['jobfill_barrier']
        self.assertEqual([x['job_id'] for x in barrier['ready']], e['jobs'])
        self.assertEqual({x['role'] for x in barrier['ready']}, {'title', 'company'})
        self.assertEqual(len({x['attempt'] for x in barrier['ready']}), 2)
        self.assertEqual(len({x['nonce'] for x in barrier['ready']}), 2)
        self.assertTrue(barrier['both_alive'])
        self.assertTrue(barrier['no_results_before_release'])
        self.assertTrue(e['reopened_verified'])
        self.assertEqual(e['parents'], e['candidates'])

    def test_mismatch_withholds_both_releases_and_main_outputs(self):
        script = '''
import contextlib, io, json, os, sys, tempfile, time
from pathlib import Path
from unittest import mock
sys.path.insert(0, sys.argv[1])
import jobfill_pair_lab as lab
mode = sys.argv[2]
original_release, original_run = lab.release_jobfill_pair, lab.run
observed = []
worker_pids = []
closed = []
class TrackedTransport(lab.LocalTransport):
    def close(self):
        super().close()
        assert all(child.poll() is not None for child in self.children.values())
        for pid in worker_pids:
            path = Path('/proc')/str(pid)/'stat'
            deadline = time.monotonic() + 2
            while path.exists() and time.monotonic() < deadline:
                try: state = path.read_text().split(') ', 1)[1].split()[0]
                except (FileNotFoundError, ProcessLookupError): break
                if state == 'Z': break
                time.sleep(.01)
            else:
                assert not path.exists(), 'fixture worker survived cleanup'
        closed.append(True)
def tamper(conn, gate, adapter, ids, roles, workers, attempts, markers, controls, launched, observed_ready):
    worker_pids.extend(json.loads(p.read_text())['pid'] for p in markers)
    data = json.loads(markers[1].read_text())
    if mode == 'job': data['job_id'] = ids[0]
    elif mode == 'attempt': data['attempt'] = attempts[0]
    elif mode == 'role': data['role'] = roles[ids[0]]
    elif mode == 'nonce': data['nonce'] = json.loads(markers[0].read_text())['nonce']
    elif mode == 'nonce-changed': data['nonce'] = 'a' * 64 if data['nonce'] != 'a' * 64 else 'b' * 64
    elif mode == 'pid': data['pid'] = os.getpid()
    markers[1].write_text(json.dumps(data))
    if mode == 'future':
        future = time.time_ns() + 100000000000
        os.utime(markers[1], ns=(future, future))
    elif mode == 'oversize': markers[1].write_bytes(b' ' * 4097)
    elif mode == 'result': (markers[1].parent/'report.json').write_text('{}')
    elif mode == 'result-link':
        outer = markers[1].parent.parent/'worker.jsonl'
        outer.unlink()
        empty = markers[1].parent/'empty'; empty.write_bytes(b'')
        outer.symlink_to(empty)
    elif mode == 'ready-hardlink': os.link(markers[1], markers[1].parent/'ready-alias')
    elif mode == 'output-hardlink': os.link(markers[1].parent.parent/'worker.jsonl', markers[1].parent/'output-alias')
    elif mode == 'attempt-symlink':
        attempt_dir = markers[1].parent
        renamed = attempt_dir.with_name(attempt_dir.name + '-moved')
        attempt_dir.rename(renamed)
        attempt_dir.symlink_to(renamed, target_is_directory=True)
    elif mode == 'collision': (Path(controls[ids[1]])/'release').write_bytes(b'old')
    try:
        with mock.patch.object(os, 'getpgid', return_value=os.getpgrp()) if mode == 'wrong-group' else contextlib.nullcontext():
            original_release(conn, gate, adapter, ids, roles, workers, attempts, markers, controls, launched, observed_ready)
    except (RuntimeError, ValueError, OSError):
        assert not (Path(controls[ids[0]])/'release').exists()
        second = Path(controls[ids[1]])/'release'
        assert second.read_bytes() == b'old' if mode == 'collision' else not second.exists()
        assert all(adapter.children[c].poll() is None for c in workers)
        observed.append(True)
        raise
    raise AssertionError('mismatch released')
def synthetic(root, *args, **kwargs):
    return original_run(root, *args, _test_available_bytes=lambda: 100*1024**3, **kwargs)
with tempfile.TemporaryDirectory() as tmp:
    receipt, evidence = Path(tmp)/'receipt', Path(tmp)/'evidence'
    sys.argv = ['lab', '--jobfill', '--receipt', str(receipt), '--evidence', str(evidence)]
    with mock.patch.object(lab, 'LocalTransport', TrackedTransport), mock.patch.object(lab, 'release_jobfill_pair', tamper), mock.patch.object(lab, 'run', synthetic), contextlib.redirect_stdout(io.StringIO()):
        try: lab.main()
        except (RuntimeError, ValueError, OSError) as exc: error = repr(exc)
        else: raise AssertionError('mismatch accepted')
    assert observed and closed and not receipt.exists() and not evidence.exists(), (mode, observed, closed, receipt.exists(), evidence.exists(), error)
'''
        for mode in ('job', 'attempt', 'role', 'nonce', 'nonce-changed', 'pid', 'wrong-group', 'ready-hardlink', 'output-hardlink', 'attempt-symlink', 'future', 'oversize', 'result', 'result-link', 'collision'):
            with self.subTest(mode=mode):
                proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples'), mode],
                                      capture_output=True, text=True, timeout=60)
                self.assertEqual(proc.returncode, 0, proc.stderr)
