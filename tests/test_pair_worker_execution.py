"""Offline worker lifecycle: real mock scripts behind a fake Docker transport.

Baseline reports are synthetic; this does not exercise Docker isolation or checks.
"""
import json
import sqlite3
import subprocess
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import test_pair_execution
from proctor import db
from proctor.pair_proof import PairProof

ROOT = Path(__file__).resolve().parents[1]


class WorkerDocker(test_pair_execution.LocalDocker):
    def __init__(self):
        super().__init__()
        self.unknown = set()
        self.unsupported = []

    def close(self):
        super().close()
        for child in self.children.values():
            if child.stdin is not None:
                child.stdin.close()

    def __call__(self, *args, **kwargs):
        def result(out='', rc=0):
            return subprocess.CompletedProcess(args, rc, out, '')
        if args[0] == 'run' and args[-1] == 'export':
            self.unsupported.append('export')
            return result(rc=1)
        if args[0] == 'inspect':
            cid = args[-1]
            if cid in self.unknown:
                return result(rc=1)
            spec = self.created[cid]
            name = spec[spec.index('--name') + 1]
            labels = dict(spec[i+1].split('=', 1) for i, arg in enumerate(spec[:-1]) if arg == '--label')
            child = self.children[cid]
            code = child.poll()
            running = code is None
            state = {'Status': 'running' if running else 'exited', 'Running': running,
                     'Paused': False, 'Restarting': False, 'Dead': False,
                     'Pid': child.pid if running else 0, 'ExitCode': 0 if running else (137 if code < 0 else code)}
            return result('\t'.join((cid, '/' + name, json.dumps(state), json.dumps(labels))))
        if args[0] == 'wait':
            code = self.children[args[1]].wait(timeout=3)
            return result(str(137 if code < 0 else code))
        if args[0] == 'start':
            cid = args[1]
            if cid in self.children:
                raise AssertionError('duplicate start')
            spec = self.created[cid]
            labels = dict(spec[i+1].split('=', 1) for i, arg in enumerate(spec[:-1]) if arg == '--label')
            mounts = {v[1]: v[0] for v in (spec[i+1].split(':') for i, arg in enumerate(spec[:-1]) if arg == '-v')}
            env = dict(spec[i+1].split('=', 1) for i, arg in enumerate(spec[:-1]) if arg == '-e')
            phase = labels['proctor.phase']
            if phase == 'baseline':
                # Explicit synthetic checks boundary, with the pinned commit and
                # registered check names. Never claim these checks were run.
                data = json.loads((Path(mounts['/job/in']) / 'checks.json').read_text())
                report = {'commit': env['PROCTOR_COMMIT'], 'prepare': [], 'prepare_ok': True, 'checks': []}
                for c in data['checks']:
                    log = 'logs/' + c['name'] + '.log'
                    (Path(mounts['/job/out']) / log).write_text('synthetic baseline\n')
                    report['checks'].append(dict(name=c['name'], command=c['command'], required=c.get('required', True), exit=0, seconds=0, status='pass', log=log))
                (Path(mounts['/job/out']) / 'checks.json').write_text(json.dumps(report))
                child = subprocess.Popen(['/usr/bin/true'])
            elif phase == 'worker-r0':
                work, out = Path(mounts['/work']), Path(mounts['/job/out'])
                child_env = {'PATH': '/usr/bin:/bin', 'PROCTOR_MOCK': env['PROCTOR_MOCK'],
                             'PROCTOR_ROUND': env['PROCTOR_ROUND'], 'PROCTOR_REPORT': str(out / 'report.json'),
                             'PROCTOR_CHECKPOINT': str(out / 'checkpoint.log')}
                # Source the actual mock in this child, then hold that same shell
                # at an stdin barrier after its edit. No timing-dependent sleep.
                script = '. "$1" > "$2/worker.jsonl" 2> "$2/worker.stderr"; rc=$?; [ "$rc" = 0 ] || exit "$rc"; printf ready > "$2/ready"; read -r release'
                child = subprocess.Popen(['/bin/bash', '-c', script, 'worker', str(ROOT / 'runner/mock/mock.sh'), str(out)],
                                         cwd=work, env=child_env, stdin=subprocess.PIPE,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                raise AssertionError('unexpected phase ' + phase)
            self.children[cid] = child
            self.starts.append(cid)
            return result(cid)
        return super().__call__(*args, **kwargs)


class PairWorkerExecutionTests(unittest.TestCase):
    setUp = test_pair_execution.PairExecutionTests.setUp
    dispatch = test_pair_execution.PairExecutionTests.dispatch
    make_runner = test_pair_execution.PairExecutionTests.make_runner

    def test_baseline_completion_launches_two_workers(self):
        self.settings['harness'] = {'claude_binary': '/nonexistent/claude'}
        self.settings['runner']['uid'] = 1000
        adapter = WorkerDocker()
        self.addCleanup(adapter.close)
        with mock.patch('grp.getgrnam', side_effect=KeyError('proctor')), mock.patch('proctor.supervisor.proctor_gid', return_value=12345), mock.patch('proctor.supervisor.docker', side_effect=adapter), mock.patch('proctor.supervisor.docker_daemon_id', return_value='offline-daemon'):
            self.runner.tick()
            self.dispatch()
            self.runner.tick()
            self.assertEqual(len(adapter.starts), 2)
            for cid in adapter.starts:
                self.assertEqual(adapter.children[cid].wait(timeout=10), 0)
            self.runner.tick()
            self.assertEqual([db.job(self.conn, jid)['step'] for jid in self.ids], ['worker', 'worker'])
            self.assertEqual(len(adapter.starts), 4)
            workers = adapter.starts[2:]
            self.assertEqual(len({adapter.children[c].pid for c in workers}), 2)
            deadline = time.monotonic() + 10
            ready = [self.runner.jdir(jid) / 'out/worker-r0/ready' for jid in self.ids]
            while not all(p.exists() for p in ready) and time.monotonic() < deadline:
                self.assertTrue(all(adapter.children[c].poll() is None for c in workers))
                threading.Event().wait(0.02)
            self.assertTrue(all(p.exists() for p in ready))
            works = [self.runner.jdir(jid) / 'work' for jid in self.ids]
            for work in works:
                self.assertIn('assert sum(range(5)) == 10', (work / 'tests/test_proctor_mock.py').read_text())
            self.assertNotEqual(works[0].stat().st_ino, works[1].stat().st_ino)
            (works[0] / 'only-first').write_text('private')
            self.assertFalse((works[1] / 'only-first').exists())
            for jid, cid in zip(self.ids, workers):
                row = db.job(self.conn, jid)
                claim = self.conn.execute('SELECT a.id,a.job_id,a.container,d.container_id,d.daemon_id FROM attempts a JOIN detached_launches d ON d.attempt_id=a.id WHERE a.id=?', (row['current_attempt'],)).fetchone()
                self.assertEqual(tuple(claim), (jid + '-a2', jid, row['phase_container'], cid, 'offline-daemon'))
            self.assertEqual(db.job(self.conn, 'j-third')['state'], 'queued')
            self.conn.close()
            self.side.close()
            self.conn = sqlite3.connect(self.state / 'db/proctor.db', isolation_level=None)
            self.conn.row_factory = sqlite3.Row
            self.side = sqlite3.connect(Path(self.tmp.name) / 'side.sqlite', isolation_level=None)
            self.addCleanup(self.conn.close)
            self.addCleanup(self.side.close)
            restarted = self.make_runner(PairProof(self.definition, self.project, self.base, self.ids))
            adapter.unknown.add(workers[0])
            restarted.tick()
            self.assertIn('observation pending', db.job(self.conn, self.ids[0])['reason'])
            self.assertEqual(len(adapter.starts), 4)
            self.assertTrue(all(adapter.children[c].poll() is None for c in workers))
            adapter.unknown.clear()
            restarted.tick()
            for jid, cid in zip(self.ids, workers):
                row = db.job(self.conn, jid)
                self.assertEqual(restarted.cancel_observation(cid, row, restarted.phase_attempt(row))[0], cid)
                claim = self.conn.execute('SELECT a.id,a.job_id,a.container,d.container_id,d.daemon_id FROM attempts a JOIN detached_launches d ON d.attempt_id=a.id WHERE a.id=?', (row['current_attempt'],)).fetchone()
                self.assertEqual(tuple(claim), (jid + '-a2', jid, row['phase_container'], cid, 'offline-daemon'))
                self.assertNotIn('internal_errors', db.meta(row))
            self.settings['runner']['min_free_disk_gb'] = 1
            with mock.patch.object(restarted, 'advance') as advance:
                restarted.tick()
                advance.assert_not_called()
            self.assertEqual(len(adapter.starts), 4)
            self.settings['runner']['min_free_disk_gb'] = 0
            self.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (self.ids[0],))
            restarted.tick()
            self.assertEqual(db.job(self.conn, self.ids[0])['state'], 'cancelled')
            self.assertIsNotNone(adapter.children[workers[0]].poll())
            self.assertIsNone(adapter.children[workers[1]].poll())
            self.assertEqual(len(adapter.starts), 4)
            self.assertEqual(db.job(self.conn, 'j-third')['state'], 'queued')
            # Cancellation may also attempt a best-effort export. Isolate the
            # surviving worker's first missing candidate boundary.
            adapter.unsupported.clear()
            adapter.children[workers[1]].stdin.write(b'release' + bytes([10]))
            adapter.children[workers[1]].stdin.flush()
            self.assertEqual(adapter.children[workers[1]].wait(timeout=10), 0)
            with self.assertLogs('proctor-supervisor', level='ERROR'):
                restarted.tick()
            self.assertEqual(adapter.unsupported, ['export'])
            row = db.job(self.conn, self.ids[1])
            self.assertIn('export failed', db.meta(row)['last_error'])
            self.assertIsNone(row['candidate_commit'])
            self.assertEqual(len(adapter.starts), 4)
