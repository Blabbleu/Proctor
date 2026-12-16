"""Admitted pair through the detached JobFill barrier (offline processes)."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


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
