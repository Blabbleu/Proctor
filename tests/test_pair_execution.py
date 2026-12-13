"""Offline real pair dispatch through a test-only Docker transport."""
import json
import sqlite3
import subprocess
import time
from pathlib import Path
import unittest
from unittest import mock

import test_running_pair
from proctor import db, supervisor
from proctor.pair_proof import PairProof


class LocalDocker:
    def __init__(self):
        self.created = {}
        self.children = {}
        self.starts = []

    def close(self):
        for child in self.children.values():
            if child.poll() is None:
                child.terminate()
        for child in self.children.values():
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=3)

    def __call__(self, *args, **kwargs):
        def result(out='', rc=0):
            return subprocess.CompletedProcess(args, rc, out, '')
        if args[:2] == ('image', 'inspect'):
            return result()
        if args[0] == 'rm':
            return result()
        if args[0] == 'run' and args[-1] == 'clone':
            mounts = [args[i+1].split(':') for i, arg in enumerate(args[:-1]) if arg == '-v']
            paths = {parts[1]: parts[0] for parts in mounts}
            env = dict(args[i+1].split('=', 1) for i, arg in enumerate(args[:-1]) if arg == '-e')
            for cmd in (['git', 'clone', '-q', '--no-hardlinks', '--no-checkout', paths['/mirror'], paths['/work']],
                        ['git', '-C', paths['/work'], 'checkout', '-q', '-b', env['PROCTOR_BRANCH'], env['PROCTOR_COMMIT']]):
                subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=20)
            return result()
        if args[0] == 'inspect':
            cid = args[-1]
            spec = self.created[cid]
            name = spec[spec.index('--name') + 1]
            labels = dict(spec[i+1].split('=', 1) for i, arg in enumerate(spec[:-1]) if arg == '--label')
            child = self.children[cid]
            running = child.poll() is None
            state = {'Status': 'running' if running else 'exited', 'Running': running,
                     'Paused': False, 'Restarting': False, 'Dead': False,
                     'Pid': child.pid if running else 0, 'ExitCode': 0 if running else 137}
            return result('\t'.join((cid, '/' + name, json.dumps(state), json.dumps(labels))))
        if args[0] == 'kill':
            self.children[args[1]].kill()
            return result()
        if args[0] == 'wait':
            self.children[args[1]].wait(timeout=3)
            return result('137')
        if args[0] == 'create':
            cid = format(len(self.created) + 1, '064x')
            self.created[cid] = args
            return result(cid)
        if args[0] == 'start':
            cid = args[1]
            if cid in self.children:
                raise AssertionError('duplicate start')
            spec = self.created[cid]
            labels = dict(spec[i+1].split('=', 1) for i, arg in enumerate(spec[:-1]) if arg == '--label')
            mounts = [spec[i+1].split(':') for i, arg in enumerate(spec[:-1]) if arg == '-v']
            writable = [parts[0] for parts in mounts if parts[1:] == ['/job/out', 'rw']]
            if len(writable) != 1 or labels.get('proctor.phase') != 'baseline':
                raise AssertionError('expected one baseline writable output mount')
            child_code = ("import json,os,sys,time; "
                          "data={'job':sys.argv[1],'cid':sys.argv[2],"
                          "'pid':os.getpid(),'cwd':os.getcwd()}; "
                          "open('child-ready.tmp','w').write(json.dumps(data)); "
                          "os.replace('child-ready.tmp','child-ready.json'); time.sleep(600)")
            self.children[cid] = subprocess.Popen(
                ['/usr/bin/python3', '-c', child_code, labels['proctor.job'], cid],
                cwd=writable[0], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.starts.append(cid)
            return result(cid)
        raise AssertionError('unexpected Docker command: ' + repr(args))


class PairExecutionTests(unittest.TestCase):
    dispatch = test_running_pair.RunningPairTests.dispatch
    make_runner = test_running_pair.RunningPairTests.make_runner

    def setUp(self):
        test_running_pair.RunningPairTests.setUp(self)

    def test_two_detached_children_reconstruct_without_duplicate_start(self):
        self.settings['harness'] = {'claude_binary': '/nonexistent/claude'}
        self.settings['runner']['uid'] = 1000
        adapter = LocalDocker()
        self.addCleanup(adapter.close)
        with mock.patch('grp.getgrnam', side_effect=KeyError('proctor')), mock.patch('proctor.supervisor.proctor_gid', return_value=12345), mock.patch('proctor.supervisor.docker', side_effect=adapter), mock.patch('proctor.supervisor.docker_daemon_id', return_value='offline-daemon'):
            self.runner.tick()
            self.dispatch()
            self.runner.tick()
            rows = [db.job(self.conn, jid) for jid in self.ids]
            self.assertEqual(len(adapter.starts), 2, [(r['step'], r['reason'], db.meta(r)) for r in rows])
            self.assertEqual(len({p.pid for p in adapter.children.values()}), 2)
            self.assertTrue(all(p.poll() is None for p in adapter.children.values()))
            works = [self.runner.jdir(jid) / 'work' for jid in self.ids]
            self.assertNotEqual(works[0].stat().st_ino, works[1].stat().st_ino)
            self.assertTrue(all((w / 'left.txt').exists() for w in works))
            # Baseline has a private writable /job/out mount, not the worker's
            # /work mount. Each child itself must signal from that exact mount.
            deadline = time.monotonic() + 10
            markers = [self.runner.jdir(jid) / 'out' / 'baseline' / 'child-ready.json' for jid in self.ids]
            while not all(p.exists() for p in markers) and time.monotonic() < deadline:
                self.assertTrue(all(p.poll() is None for p in adapter.children.values()))
                time.sleep(0.02)
            for jid, cid, marker in zip(self.ids, adapter.starts, markers):
                self.assertTrue(marker.exists(), f'child did not reach barrier: {jid}')
                self.assertEqual(json.loads(marker.read_text()), {'job': jid, 'cid': cid,
                                 'pid': adapter.children[cid].pid, 'cwd': str(marker.parent)})
            self.assertNotEqual(markers[0].parent.stat().st_ino, markers[1].parent.stat().st_ino)
            self.assertTrue(all(p.poll() is None for p in adapter.children.values()))
            (works[0] / 'barrier-marker').write_text('private')
            self.assertFalse((works[1] / 'barrier-marker').exists())
            for jid, cid in zip(self.ids, adapter.starts):
                row = db.job(self.conn, jid)
                claim = self.conn.execute('SELECT a.id,a.job_id,a.container,d.container_id,d.daemon_id FROM attempts a JOIN detached_launches d ON d.attempt_id=a.id WHERE a.id=?', (row['current_attempt'],)).fetchone()
                self.assertEqual(tuple(claim), (jid + '-a1', jid, row['phase_container'], cid, 'offline-daemon'))
            self.assertEqual(db.job(self.conn, 'j-third')['state'], 'queued')
            self.assertEqual(self.conn.execute('SELECT count(*) FROM detached_launches WHERE container_id IS NOT NULL').fetchone()[0], 2)
            self.conn.close()
            self.side.close()
            self.conn = sqlite3.connect(self.state / 'db/proctor.db', isolation_level=None)
            self.conn.row_factory = sqlite3.Row
            self.side = sqlite3.connect(Path(self.tmp.name) / 'side.sqlite', isolation_level=None)
            self.addCleanup(self.conn.close)
            self.addCleanup(self.side.close)
            restarted = self.make_runner(PairProof(self.definition, self.project, self.base, self.ids))
            observations = []
            observe = restarted.cancel_observation
            def capture_observation(*args):
                value = observe(*args)
                observations.append((args[0], value))
                return value
            with mock.patch.object(restarted, 'cancel_observation', side_effect=capture_observation):
                restarted.tick()
            self.assertEqual({target for target, value in observations if value is not None
                              and value[0] == target and value[1].get('Running') is True}, set(adapter.starts))
            for jid, cid in zip(self.ids, adapter.starts):
                row = db.job(self.conn, jid)
                claim = self.conn.execute('SELECT a.id,a.job_id,a.container,d.container_id,d.daemon_id FROM attempts a JOIN detached_launches d ON d.attempt_id=a.id WHERE a.id=?', (row['current_attempt'],)).fetchone()
                self.assertEqual(tuple(claim), (jid + '-a1', jid, row['phase_container'], cid, 'offline-daemon'))
                observed = restarted.cancel_observation(cid, row, restarted.phase_attempt(row))
                self.assertIsNotNone(observed)
                self.assertEqual(observed[0], cid)
                self.assertEqual((observed[1]['Status'], observed[1]['Running']), ('running', True))
            self.assertEqual(len(adapter.starts), 2)
            self.assertTrue(all(p.poll() is None for p in adapter.children.values()))
            self.assertTrue(all('internal_errors' not in db.meta(db.job(self.conn, jid)) for jid in self.ids))
            first, second = adapter.starts
            self.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (self.ids[0],))
            restarted.tick()
            self.assertEqual(db.job(self.conn, self.ids[0])['state'], 'cancelled')
            self.assertIsNotNone(adapter.children[first].poll())
            self.assertIsNone(adapter.children[second].poll())
            self.assertEqual(len(adapter.starts), 2)
            self.assertEqual(db.job(self.conn, 'j-third')['state'], 'queued')
