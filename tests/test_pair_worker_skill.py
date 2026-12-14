"""Offline mock-pair worker input at the real detached-launch boundary."""
import base64
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_pair_skill_pin
from proctor import common, db, lab_sync, portable_skills, supervisor
from proctor.pair_proof import PairProof
from proctor.running_pair import RunningPairSupervisor

ROOT = Path(__file__).resolve().parents[1]


class FakeDocker:
    """Only replaces Docker; executes the mounted mock wrapper as local children."""
    def __init__(self, root, corrupt=False):
        self.root = root
        self.corrupt = corrupt
        self.items = {}
        self.starts = []
        self.clones = []
        self.children = []
        self.release = root / 'release'

    @staticmethod
    def opts(args, flag):
        return [args[i + 1] for i, item in enumerate(args[:-1]) if item == flag]

    def __call__(self, *args, **kwargs):
        def result(out='', code=0):
            return SimpleNamespace(returncode=code, stdout=out, stderr='')
        command = args[0]
        if command == 'info':
            return result('fixture-daemon\n')
        if command == 'image':
            return result()
        if command == 'ps':
            return result(''.join(x['name'] + '\n' for x in self.items.values() if not x.get('removed')))
        if command == 'rm':
            for x in self.items.values():
                if args[-1] in (x['name'], x['cid']):
                    x['removed'] = True
            return result()
        if command == 'run':
            self.clones.append(args)
            mounts = {v.split(':')[1]: v.split(':')[0] for v in self.opts(args, '-v')}
            if args[-1] != 'clone':
                return result(code=1)
            env = dict(x.split('=', 1) for x in self.opts(args, '-e'))
            safe_env = {'PATH': '/usr/bin:/bin', 'HOME': str(self.root),
                        'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
                        'GIT_TERMINAL_PROMPT': '0'}
            subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', 'clone', '-q',
                            '--no-hardlinks', '--no-checkout', mounts['/mirror'], mounts['/work']],
                           check=True, env=safe_env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            subprocess.run(['git', '-C', mounts['/work'], '-c', 'core.hooksPath=/dev/null',
                            'checkout', '-q', '-B', env['PROCTOR_BRANCH'], env['PROCTOR_COMMIT']],
                           check=True, env=safe_env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            return result()
        if command == 'create':
            cid = format(len(self.items) + 1, '064x')
            labels = dict(x.split('=', 1) for x in self.opts(args, '--label'))
            mounts = {v.split(':')[1]: (v.split(':')[0], v.split(':')[2]) for v in self.opts(args, '-v')}
            env = dict(x.split('=', 1) for x in self.opts(args, '-e'))
            self.items[cid] = {'cid': cid, 'name': args[args.index('--name') + 1],
                               'labels': labels, 'mounts': mounts, 'env': env, 'args': args,
                               'mode': args[-1], 'started': False}
            return result(cid + '\n')
        if command == 'start':
            x = self.items[args[1]]
            if x['started']:
                raise AssertionError('duplicate Docker start')
            x['started'] = True
            self.starts.append(x['cid'])
            if x['mode'] == 'checks':
                self.start_checks(x)
            elif x['mode'] == 'worker':
                self.start_worker(x)
            else:
                raise AssertionError(x['mode'])
            return result(x['cid'] + '\n')
        if command == 'inspect':
            x = self.items.get(args[-1])
            if x is None or x.get('removed'):
                return result(code=1)
            proc = x.get('process')
            running = proc is not None and proc.poll() is None
            rc = 0 if proc is None else proc.poll()
            state = {'Status': 'running' if running else 'exited', 'Running': running,
                     'Paused': False, 'Restarting': False, 'Dead': False,
                     'Pid': proc.pid if running else 0, 'ExitCode': rc or 0,
                     'OOMKilled': False}
            return result('\t'.join((x['cid'], '/' + x['name'], json.dumps(state), json.dumps(x['labels']))) + '\n')
        raise AssertionError('unexpected fake Docker command: ' + repr(args))

    @staticmethod
    def safe_paths(*paths):
        for path in paths:
            if not re.fullmatch(r"/[A-Za-z0-9_./-]+", str(path)):
                raise ValueError("unsafe fixture path")

    def start_checks(self, x):
        mounts = x['mounts']
        self.safe_paths(self.root, *(value[0] for value in mounts.values()))
        assert mounts['/mirror'][1] == mounts['/job/in'][1] == 'ro'
        out = Path(mounts['/job/out'][0])
        work = self.root / ('checks-work-' + x['cid'])
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(self.root),
               'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
               'GIT_TERMINAL_PROMPT': '0'}
        subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', 'clone', '-q',
                        '--no-hardlinks', '--no-checkout', mounts['/mirror'][0], str(work)],
                       check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        subprocess.run(['git', '-C', str(work), '-c', 'core.hooksPath=/dev/null',
                        'checkout', '-q', '--detach', x['env']['PROCTOR_COMMIT']],
                       check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        head = subprocess.check_output(['git', '-C', str(work), 'rev-parse', 'HEAD'], env=env, text=True).strip()
        assert head == x['env']['PROCTOR_COMMIT']
        assert not subprocess.check_output(['git', '-C', str(work), 'status', '--porcelain'], env=env)
        # Execute the real checker with its sole hard-coded /work cwd translated
        # to the disposable clone; its mounted spec and output are unchanged.
        text = (ROOT / 'runner/checks.py').read_text()
        assert text.count('cwd="/work"') == 1
        text = text.replace('cwd="/work"', 'cwd=' + repr(str(work)))
        text = text.replace('/sys/fs/cgroup/memory.peak', str(self.root / 'no-memory-peak'))
        checker = out / 'fixture-checks.py'; checker.write_text(text)
        (out / 'logs').mkdir(exist_ok=True)
        subprocess.run(['/usr/bin/python3', '-B', str(checker),
                        str(Path(mounts['/job/in'][0]) / 'checks.json'), str(out), head],
                       check=True, env=env, cwd=str(work), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    def start_worker(self, x):
        mounts = x['mounts']
        self.safe_paths(self.root, *(value[0] for value in mounts.values()))
        if '/opt/proctor/mock/mock.sh' not in mounts:
            self.start_runner_worker(x, ROOT / 'runner/mock/mock.sh')
            return
        for name in ('/job/in', '/opt/proctor/mock/mock.sh', '/opt/proctor/mock/original.sh',
                     '/opt/proctor/mock/skill-verifier.py'):
            assert mounts[name][1] == 'ro'
        inp = Path(mounts['/job/in'][0]); out = Path(mounts['/job/out'][0])
        if self.corrupt:
            payload = json.loads((inp / 'skill-payload.json').read_bytes())
            name = next(iter(payload['files']))
            replacement = base64.b64decode(payload['files'][name]) + b'\nfixture replacement\n'
            payload['files'][name] = base64.b64encode(replacement).decode()
            if self.corrupt == 'replace-both':
                manifest = json.loads(base64.b64decode(payload['manifest']))
                manifest['version'] = '1.0.1'
                manifest['files'][name] = hashlib.sha256(replacement).hexdigest()
                raw = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
                alternate = self.root / 'alternate-core'
                shutil.copytree(ROOT / 'skills', alternate)
                (alternate / name).write_bytes(replacement)
                (alternate / 'manifest.json').write_bytes(raw)
                verified, verified_raw = portable_skills.verify_bundle(alternate)
                assert verified == manifest and verified_raw == raw
                payload['manifest'] = base64.b64encode(raw).decode()
                (inp / 'skill-pin').write_text(hashlib.sha256(raw).hexdigest())
            (inp / 'skill-payload.json').write_text(json.dumps(payload))
            self.corrupt = False
        # Translate the exact container wrapper paths to private fixture paths.
        # The gate is a Docker substitute, after verification and before the
        # unchanged mock script, so both real children can overlap.
        gate = out / 'fixture-gate.sh'
        gate.write_text('#!/bin/bash\n: > ' + shlex.quote(str(out / 'verified')) + '\n'
                        'while [ ! -e ' + shlex.quote(str(self.release)) + ' ]; do sleep 0.02; done\n'
                        'exec bash ' + shlex.quote(mounts['/opt/proctor/mock/original.sh'][0]) + '\n')
        text = Path(mounts['/opt/proctor/mock/mock.sh'][0]).read_text()
        for source, target in (('/opt/proctor/mock/skill-verifier.py', mounts['/opt/proctor/mock/skill-verifier.py'][0]),
                               ('/opt/proctor/mock/original.sh', str(gate)),
                               ('/job/in', str(inp)), ('/job/out', str(out))):
            text = text.replace(source, target)
        wrapper = out / 'fixture-wrapper.sh'; wrapper.write_text(text)
        self.start_runner_worker(x, wrapper)

    def start_runner_worker(self, x, wrapper):
        mounts = x['mounts']
        self.safe_paths(self.root, wrapper, *(value[0] for value in mounts.values()))
        inp = Path(mounts['/job/in'][0]); out = Path(mounts['/job/out'][0])
        work = Path(mounts['/work'][0])
        # Execute the real worker-mode entrypoint. Only absolute container paths
        # are translated; no clone, export, provider, or network branch runs.
        text = (ROOT / 'runner/run.sh').read_text()
        text = re.sub(r'/work(?=/|["\s;)]|$)', lambda _: str(work), text)
        substitutions = (('/opt/proctor/mock/mock.sh', str(wrapper)),
                         ('/opt/proctor/gitconfig', '/dev/null'),
                         ('/sys/fs/cgroup/memory.peak', str(self.root / 'no-memory-peak')),
                         ('/job/data', str(self.root / 'no-job-data')),
                         ('/job/in', str(inp)), ('/job/out', str(out)),
                         )
        for source, target in substitutions:
            assert shlex.quote(target) == target
            assert source in text
            text = text.replace(source, target)
        entry = out / 'fixture-run.sh'; entry.write_text(text)
        env = {'PATH': '/usr/bin:/bin', 'PROCTOR_MOCK': x['env']['PROCTOR_MOCK'],
               'PROCTOR_ROUND': x['env']['PROCTOR_ROUND'],
               'PROCTOR_HARNESS': 'mock',
               'PROCTOR_REPORT': str(out / 'report.json'),
               'PROCTOR_CHECKPOINT': str(out / 'checkpoint.log')}
        proc = subprocess.Popen(['/bin/bash', str(entry), 'worker'], cwd=str(work), env=env,
                                start_new_session=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        x['process'] = proc
        self.children.append(proc)

    def finish_children(self):
        self.release.touch()
        for proc in self.children:
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL); proc.wait(timeout=3)


class MockWorkerSkillTests(unittest.TestCase):
    def setUp(self):
        copytree = shutil.copytree
        def configured_copy(src, dst, *args, **kwargs):
            result = copytree(src, dst, *args, **kwargs)
            if Path(src) == ROOT / 'config':
                project = Path(dst) / 'projects/example/project.toml'
                text = project.read_text()
                text = text.replace('[source]', '[[checks]]\nname = "fixture"\ncommand = "test -f left.txt && printf fixture-ok"\nrequired = true\n\n[source]')
                project.write_text(text)
            return result
        with mock.patch.object(shutil, 'copytree', side_effect=configured_copy):
            test_pair_skill_pin.PinnedPairTests.setUp(self)
        self.settings['harness'] = {'claude_binary': '/usr/bin/false'}
        self.settings['runner']['uid'] = 424241
        missing_group = mock.patch.object(supervisor.grp, 'getgrnam', side_effect=KeyError('proctor'))
        missing_group.start(); self.addCleanup(missing_group.stop)
        fake_gid = mock.patch.object(supervisor, 'proctor_gid', return_value=424242)
        fake_gid.start(); self.addCleanup(fake_gid.stop)
        self.identities = {k: dict(v) for k, v in self.sup.identities.items()}
        self.xfer = Path(self.tmp.name) / 'xfer'; self.xfer.mkdir(mode=0o700)
        s = self.source.stat(); g = (self.source / '.git').stat()
        self.source_identity = {'path': str(self.source), 'dev': s.st_dev, 'ino': s.st_ino,
                                'common_dir': str(self.source / '.git'), 'common_dev': g.st_dev,
                                'common_ino': g.st_ino, 'xfer': str(self.xfer)}
        self.fake = FakeDocker(Path(self.tmp.name))
        patcher = mock.patch.object(supervisor, 'docker', side_effect=self.fake)
        patcher.start(); self.addCleanup(patcher.stop)
        self.addCleanup(self.fake.finish_children)
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,created_at) VALUES ('j-third','example','third','goal','[]','mock','mock','queued',0)")

    def runner(self, definition=None, enabled=True):
        proof = PairProof(definition or self.definition, common.load_project('example'), self.base, self.ids)
        r = RunningPairSupervisor(self.conn, self.side, self.sup.root, self.identities,
                                  common.load_project, self.ids, proof, mock_skill_worker=enabled)
        self.assertTrue(r.startup_reconcile())
        return r

    def sync(self, jid):
        lab_sync.dispatch_sync(self.conn, jid, identities=self.identities,
                               source_identity=self.source_identity, project_loader=common.load_project)

    def reopen_ledgers(self):
        main = self.conn.execute('PRAGMA database_list').fetchone()[2]
        side = self.side.execute('PRAGMA database_list').fetchone()[2]
        self.conn.close(); self.side.close()
        self.conn = sqlite3.connect(main, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.side = sqlite3.connect(side, isolation_level=None)
        self.addCleanup(self.conn.close); self.addCleanup(self.side.close)

    def wait_for(self, predicate):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            if predicate(): return
            time.sleep(.02)
        self.fail('fixture worker did not reach expected state')

    def test_pinned_sync_advances_through_normal_worker_lifecycle(self):
        r = self.runner(); r.tick(); self.sync(self.ids[0]); r.tick()
        self.assertEqual(db.job(self.conn, self.ids[0])['step'], 'baseline')
        checks = [x for x in self.fake.items.values() if x['mode'] == 'checks']
        self.assertEqual(len(checks), 1)
        out = Path(checks[0]['mounts']['/job/out'][0])
        result = json.loads((out / 'checks.json').read_text())
        self.assertEqual(result['commit'], self.base)
        self.assertIs(result['prepare_ok'], True)
        self.assertTrue((out / 'logs').is_dir())
        self.assertEqual(len(result['checks']), 1)
        check = result['checks'][0]
        self.assertEqual((check['name'], check['status'], check['exit']), ('fixture', 'pass', 0))
        self.assertEqual((out / check['log']).read_text(), 'fixture-ok')
        self.assertEqual(self.conn.execute("SELECT count(*) FROM detached_launches").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM running_pair_consumed").fetchone()[0], 1)
        self.assertFalse(self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='running_pair_worker_claim'").fetchone())

    def test_overlapping_real_mock_workers_and_reconstruction(self):
        r = self.runner(); r.tick()
        local = Path(self.tmp.name) / 'local'; local.mkdir()
        project = Path(self.tmp.name) / 'project'; project.mkdir()
        (local / 'knowledge.md').write_text('local-only-first')
        (project / 'knowledge.md').write_text('project-only-first')
        self.sync(self.ids[0])
        r.tick()  # real sync/import/clone and detached baseline
        r.tick()  # real baseline consumption and first launch_worker
        first = [x for x in self.fake.items.values() if x['mode'] == 'worker']
        self.assertEqual(len(first), 1)
        self.assertTrue(self.fake.clones)
        for args in [*self.fake.clones, *(x['args'] for x in self.fake.items.values())]:
            self.assertEqual(FakeDocker.opts(args, '--user'), ['424241:424242'])
        self.wait_for(lambda: (Path(first[0]['mounts']['/job/out'][0]) / 'verified').exists())
        self.assertIsNone(first[0]['process'].poll())
        (local / 'knowledge.md').write_text('local-only-changed')
        (project / 'knowledge.md').write_text('project-only-changed')
        self.sync(self.ids[1])
        r.tick(); r.tick()  # second baseline and worker while first is alive
        workers = [x for x in self.fake.items.values() if x['mode'] == 'worker']
        self.assertEqual(len(workers), 2)
        self.wait_for(lambda: all((Path(x['mounts']['/job/out'][0]) / 'verified').exists() for x in workers))
        self.assertEqual(len({x['process'].pid for x in workers}), 2)
        self.assertTrue(all(x['process'].poll() is None for x in workers))
        payloads = []
        verifier_pids = []
        for x in workers:
            inp = Path(x['mounts']['/job/in'][0]); out = Path(x['mounts']['/job/out'][0])
            raw = (inp / 'skill-payload.json').read_bytes(); payloads.append(raw)
            data = json.loads(raw); evidence = json.loads((out / 'skill-evidence.json').read_text())
            manifest = json.loads(base64.b64decode(data['manifest']))
            expected = {k: hashlib.sha256(base64.b64decode(v)).hexdigest() for k, v in data['files'].items()}
            self.assertEqual(expected, manifest['files'])
            self.assertEqual(evidence['files'], expected)
            self.assertEqual(evidence['manifest'], self.pin)
            self.assertEqual(evidence['input_sha256'], hashlib.sha256(raw).hexdigest())
            verifier_pids.append(evidence['pid'])
            prompt = (inp / 'prompt.md').read_bytes()
            invocation = json.dumps(x['args']).encode()
            for encoded in data['files'].values():
                content = base64.b64decode(encoded)
                self.assertNotIn(b'local-only-', content)
                self.assertNotIn(b'project-only-', content)
                if len(content) > 64:
                    self.assertNotIn(content, prompt)
                    self.assertNotIn(content, invocation)
            self.assertFalse((Path(x['mounts']['/work'][0]) / 'tests/test_proctor_mock.py').exists())
        self.assertEqual(len(set(verifier_pids)), 2)
        self.assertEqual(payloads[0], payloads[1])
        self.assertEqual(db.job(self.conn, 'j-third')['state'], 'queued')
        self.assertEqual(self.conn.execute("SELECT count(*) FROM detached_launches d JOIN attempts a ON a.id=d.attempt_id WHERE a.kind='initial'").fetchone()[0], 2)
        starts = list(self.fake.starts)
        claims = self.conn.execute('SELECT count(*) FROM detached_launches').fetchone()[0]
        self.reopen_ledgers()
        r = self.runner(); r.recover(); r.tick(); r.tick()
        self.assertEqual(starts, self.fake.starts)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM detached_launches').fetchone()[0], claims)
        self.assertEqual(db.job(self.conn, 'j-third')['state'], 'queued')
        self.assertTrue(all(x['process'].poll() is None for x in workers))
        self.fake.release.touch()
        for x in workers:
            self.assertEqual(x['process'].wait(timeout=8), 0)
            self.assertEqual(json.loads((Path(x['mounts']['/job/out'][0]) / 'worker-exit.json').read_text())['exit'], 0)
            self.assertTrue((Path(x['mounts']['/work'][0]) / 'tests/test_proctor_mock.py').is_file())

    def test_tampered_worker_payload_fails_before_edit_without_restart(self):
        self.fake.corrupt = True
        r = self.runner(); r.tick(); self.sync(self.ids[0]); r.tick(); r.tick()
        workers = [x for x in self.fake.items.values() if x['mode'] == 'worker']
        self.assertEqual(len(workers), 1)
        worker = workers[0]
        self.assertEqual(worker['process'].wait(timeout=8), 78)
        self.assertFalse((Path(worker['mounts']['/work'][0]) / 'tests/test_proctor_mock.py').exists())
        self.assertFalse((Path(worker['mounts']['/job/out'][0]) / 'verified').exists())
        starts = list(self.fake.starts)
        r = self.runner(); r.recover(); r.tick(); r.tick()
        self.assertEqual(starts, self.fake.starts)
        self.assertEqual(db.job(self.conn, self.ids[0])['state'], 'failed')
        self.assertEqual(self.conn.execute("SELECT count(*) FROM attempts WHERE kind='initial'").fetchone()[0], 1)

    def test_replaced_payload_and_pin_fail_before_edit(self):
        self.fake.corrupt = 'replace-both'
        r = self.runner(); r.tick(); self.sync(self.ids[0]); r.tick(); r.tick()
        workers = [x for x in self.fake.items.values() if x['mode'] == 'worker']
        self.assertEqual(len(workers), 1)
        worker = workers[0]
        self.fake.release.touch()
        self.assertEqual(worker['process'].wait(timeout=8), 78)
        self.assertEqual(json.loads((Path(worker['mounts']['/job/out'][0]) / 'worker-exit.json').read_text())['exit'], 78)
        self.assertFalse((Path(worker['mounts']['/work'][0]) / 'tests/test_proctor_mock.py').exists())
        self.assertFalse((Path(worker['mounts']['/job/out'][0]) / 'verified').exists())
        starts = list(self.fake.starts)
        self.reopen_ledgers()
        r = self.runner(); r.recover(); r.tick(); r.tick()
        self.assertEqual(starts, self.fake.starts)
        self.assertEqual(db.job(self.conn, self.ids[0])['state'], 'failed')
        self.assertEqual(db.job(self.conn, 'j-third')['state'], 'queued')

    def test_bundle_drift_holds_second_worker_until_restored(self):
        r = self.runner(); r.tick(); self.sync(self.ids[0]); r.tick(); r.tick()
        first = [x for x in self.fake.items.values() if x['mode'] == 'worker']
        self.assertEqual(len(first), 1)
        self.wait_for(lambda: (Path(first[0]['mounts']['/job/out'][0]) / 'verified').exists())
        self.sync(self.ids[1])
        ref = self.core / 'proctor/references/public-interfaces.md'
        original = ref.read_bytes()
        try:
            ref.write_bytes(original + b'drift')
            before = list(self.fake.starts)
            self.runner().tick()
            self.assertEqual(before, self.fake.starts)
        finally:
            ref.write_bytes(original)
        r = self.runner(); r.tick(); r.tick()
        workers = [x for x in self.fake.items.values() if x['mode'] == 'worker']
        self.assertEqual(len(workers), 2)
        self.wait_for(lambda: all((Path(x['mounts']['/job/out'][0]) / 'verified').exists() for x in workers))
        self.assertTrue(all(x['process'].poll() is None for x in workers))
        self.fake.release.touch()
        for x in workers: self.assertEqual(x['process'].wait(timeout=8), 0)

    def test_default_worker_has_no_skill_input_or_wrapper(self):
        r = self.runner(enabled=False); r.tick(); self.sync(self.ids[0]); r.tick(); r.tick()
        workers = [x for x in self.fake.items.values() if x['mode'] == 'worker']
        self.assertEqual(len(workers), 1)
        worker = workers[0]
        self.assertNotIn('/opt/proctor/mock/mock.sh', worker['mounts'])
        inp = Path(worker['mounts']['/job/in'][0])
        self.assertFalse((inp / 'skill-payload.json').exists())
        self.assertEqual(worker['process'].wait(timeout=8), 0)
        self.assertTrue((Path(worker['mounts']['/work'][0]) / 'tests/test_proctor_mock.py').is_file())

    def test_unpinned_and_mode_switch_are_rejected(self):
        unpinned = dict(self.definition); unpinned.pop('skill_manifest_sha256')
        with self.assertRaises(ValueError): self.runner(unpinned)
        r = self.runner(); r.tick(); self.sync(self.ids[0])
        other = self.runner(enabled=False)
        other.tick()
        self.assertEqual(self.fake.starts, [])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0], 0)


class PathTranslationSafetyTests(unittest.TestCase):
    def test_reject_unsafe_paths_before_translation(self):
        for unsafe in ('/tmp/unsafe path', '/tmp/unsafe;command', '/tmp/unsafe:mount',
                       '/tmp/unsafe$(command)', '/tmp/unsafe\ncommand'):
            with self.subTest(path=unsafe):
                fake = FakeDocker(Path(unsafe))
                checks = {'cid': '1', 'mounts': {'/mirror': ('/safe/mirror', 'ro'),
                          '/job/in': ('/safe/input', 'ro'), '/job/out': ('/safe/output', 'rw')},
                          'env': {'PROCTOR_COMMIT': 'a'}}
                with self.assertRaises(ValueError):
                    fake.start_checks(checks)
                wrapper = {'mounts': {'/job/in': (unsafe, 'ro'), '/job/out': ('/safe/output', 'rw'),
                           '/opt/proctor/mock/mock.sh': ('/safe/mock.sh', 'ro'),
                           '/opt/proctor/mock/original.sh': ('/safe/original.sh', 'ro'),
                           '/opt/proctor/mock/skill-verifier.py': ('/safe/verifier.py', 'ro')}}
                with self.assertRaises(ValueError):
                    fake.start_worker(wrapper)
                runner = {'mounts': {'/job/in': ('/safe/input', 'ro'),
                          '/job/out': ('/safe/output', 'rw'), '/work': (unsafe, 'rw')}}
                with self.assertRaises(ValueError):
                    fake.start_runner_worker(runner, '/safe/wrapper.sh')

    def test_rejection_survives_python_optimization(self):
        code = ("import sys, unittest; sys.path.insert(0, 'tests'); "
                "from test_pair_worker_skill import PathTranslationSafetyTests; "
                "r=unittest.TextTestRunner().run(PathTranslationSafetyTests("
                "'test_reject_unsafe_paths_before_translation')); sys.exit(not r.wasSuccessful())")
        result = subprocess.run(['/usr/bin/python3', '-B', '-O', '-c', code],
                                cwd=ROOT, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
