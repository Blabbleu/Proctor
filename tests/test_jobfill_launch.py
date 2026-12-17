"""Offline create-boundary tests for the opt-in detached fixture wiring."""
import copy
import json
import os
import stat
import shlex
import subprocess
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_pair_worker_skill
from proctor import common, db, supervisor, workflow
from proctor.pair_proof import PairProof
from proctor.running_pair import RunningPairSupervisor


class FixtureLaunchTests(unittest.TestCase):
    def setUp(self):
        test_pair_worker_skill.MockWorkerSkillTests.setUp(self)
        # Exercise the launch boundary with isolated rows; this does not claim
        # workflow admission or that the fixture runs inside a real container.
        definition = copy.deepcopy(self.definition)
        project = common.load_project('example')
        for node, role in zip(definition['nodes'], ('title', 'company')):
            node['role'] = role
            project['roles'][role] = copy.deepcopy(project['roles']['left'])
        self.fixture_proof = PairProof(definition, project, self.base, self.ids)
        digest = workflow.definition_hash(definition)
        for jid, node in zip(self.ids, definition['nodes']):
            row = db.job(self.conn, jid)
            meta = json.loads(row['meta']); meta['role'] = node['role']
            self.conn.execute("UPDATE jobs SET idem_key=?, meta=?, state='implementing', step='worker', image='fixture-image' WHERE id=?",
                              (workflow.node_key(digest, node['id']), json.dumps(meta), jid))
        self.controls = {}
        for jid in self.ids:
            path = Path(self.tmp.name) / ('release-' + jid)
            path.mkdir(mode=0o700)
            self.controls[jid] = str(path)
        self.calls = []
        def scripted(*args, **kwargs):
            self.calls.append(args)
            if args[0] == 'info': return SimpleNamespace(returncode=0, stdout='fixture-daemon\n', stderr='')
            if args[0] == 'create': return SimpleNamespace(returncode=0, stdout='a' * 64 + '\n', stderr='')
            if args[0] == 'start': return SimpleNamespace(returncode=0, stdout='a' * 64 + '\n', stderr='')
            raise AssertionError(args)
        patcher = mock.patch.object(supervisor, 'docker', side_effect=scripted)
        patcher.start(); self.addCleanup(patcher.stop)

    def fixture_runner(self, **kwargs):
        r = RunningPairSupervisor(self.conn, self.side, self.sup.root, self.identities,
                                  common.load_project, self.ids, self.fixture_proof,
                                  mock_skill_worker=True, **kwargs)
        r.settings = self.settings
        return r

    def launch(self, r, jid, env=None, extra_mounts=(), project=None):
        inp = Path(self.tmp.name) / ('input-' + jid); inp.mkdir(exist_ok=True)
        out = Path(self.tmp.name) / ('output-' + jid); out.mkdir(exist_ok=True)
        work = Path(self.tmp.name) / ('work-' + jid); work.mkdir(exist_ok=True)
        row = db.job(self.conn, jid)
        return r.launch(row, project if project is not None else common.load_project('example'), 'worker-r0', 'worker',
                        [(str(inp), '/job/in', 'ro'), (str(out), '/job/out', 'rw'),
                         (str(work), '/work', 'rw'), *extra_mounts], env or {'PROCTOR_HARNESS': 'mock'})

    def test_fixture_launch_inputs_are_group_readable_with_restrictive_umask(self):
        r = self.fixture_runner(jobfill_release_dirs=self.controls)
        jid = self.ids[0]
        old = os.umask(0o077)
        try:
            self.launch(r, jid)
        finally:
            os.umask(old)
        inp = Path(self.tmp.name) / ('input-' + jid)
        for name in ('skill-payload.json', 'skill-pin', 'fixture-skill.txt',
                     'jobfill-original.sh', 'mock-skill-wrapper.sh'):
            with self.subTest(name=name):
                mode = stat.S_IMODE((inp / name).stat().st_mode)
                self.assertEqual(mode, 0o640)
        out = Path(self.tmp.name) / ('output-' + jid)
        self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o2770)
        create = next(x for x in self.calls if x[0] == 'create')
        volumes = [create[i+1] for i, x in enumerate(create[:-1]) if x == '-v']
        self.assertIn(self.controls[jid] + ':/job/fixture-control:ro', volumes)
        mounts = {v.split(':')[1]: (Path(v.split(':')[0]), v.split(':')[2]) for v in volumes}
        source = Path(__file__).resolve().parents[1]
        for destination, original, mode in (
            ('/opt/proctor/jobfill/jobfill_fixture_runner.sh', source / 'examples/jobfill_fixture_runner.sh', 0o640),
            ('/opt/proctor/jobfill/jobfill_fixture_worker.py', source / 'examples/jobfill_fixture_worker.py', 0o750),
            ('/opt/proctor/mock/skill-verifier.py', source / 'proctor/mock_skill_worker.py', 0o640),
        ):
            path, access = mounts[destination]
            with self.subTest(destination=destination):
                self.assertEqual(path.parent, inp)
                self.assertEqual(access, 'ro')
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)
                self.assertEqual(path.read_bytes(), original.read_bytes())
        self.assertEqual((inp / 'jobfill-original.sh').read_text(),
                         '#!/bin/bash\nexec bash /opt/proctor/jobfill/jobfill_fixture_runner.sh '
                         f'title {jid} /job/out /job/in/fixture-skill.txt /job/fixture-control 60\n')
        wrapper = (inp / 'mock-skill-wrapper.sh').read_text()
        self.assertLess(wrapper.index('skill-verifier.py'), wrapper.index('original.sh'))

    def test_opt_in_create_contains_bound_read_only_fixture_after_skill_verifier(self):
        r = self.fixture_runner(jobfill_release_dirs=self.controls)
        jid = self.ids[0]
        aid = self.launch(r, jid)
        create = next(x for x in self.calls if x[0] == 'create')
        volumes = [create[i+1] for i, x in enumerate(create[:-1]) if x == '-v']
        self.assertIn(self.controls[jid] + ':/job/fixture-control:ro', volumes)
        self.assertTrue(any(v.endswith(':/opt/proctor/jobfill/jobfill_fixture_runner.sh:ro') for v in volumes))
        self.assertTrue(any(v.endswith(':/opt/proctor/jobfill/jobfill_fixture_worker.py:ro') for v in volumes))
        self.assertIn('PROCTOR_ATTEMPT=' + aid, [create[i+1] for i,x in enumerate(create[:-1]) if x == '-e'])
        wrapper = Path(self.tmp.name) / ('input-' + jid) / 'mock-skill-wrapper.sh'
        text = wrapper.read_text()
        self.assertLess(text.index('skill-verifier.py'), text.index('original.sh'))
        original = Path(self.tmp.name) / ('input-' + jid) / 'jobfill-original.sh'
        self.assertIn('title', original.read_text())
        self.assertIn(jid, original.read_text())
        self.assertIn('/job/fixture-control', original.read_text())
        self.assertEqual(create[-3:], ('bash', '/opt/proctor/run.sh', 'worker'))

    def test_default_does_not_mount_fixture_and_invalid_harness_refuses(self):
        r = self.fixture_runner()
        project = common.load_project('example')
        project['runner']['env'] = {'BASH_ENV': '/job/in/injected'}
        self.launch(r, self.ids[0], project=project)
        create = next(x for x in self.calls if x[0] == 'create')
        self.assertIn('BASH_ENV=/job/in/injected', create)
        self.assertNotIn('/job/fixture-control', ' '.join(create))
        r = self.fixture_runner(jobfill_release_dirs=self.controls)
        before = len(self.calls)
        with self.assertRaises(ValueError):
            self.launch(r, self.ids[1], {'PROCTOR_HARNESS': 'not-mock'})
        self.assertEqual(len(self.calls), before)

    def test_reopen_binding_changes_for_mode_and_release_directory_identity(self):
        first = self.fixture_runner(jobfill_release_dirs=self.controls)
        binding = first._binding(self.fixture_proof)
        default = self.fixture_runner()
        self.assertNotEqual(binding, default._binding(self.fixture_proof))
        self.assertEqual(binding, self.fixture_runner(jobfill_release_dirs=self.controls)._binding(self.fixture_proof))
        with mock.patch('proctor.running_pair.mock_handoff.verify'), \
             mock.patch.object(PairProof, 'matches_identities', return_value=True), \
             mock.patch.object(PairProof, 'verify_environment', return_value=True):
            self.assertTrue(first._same_run((binding, '[]'), self.fixture_proof))
            self.assertFalse(default._same_run((binding, '[]'), self.fixture_proof))
        path = Path(self.controls[self.ids[0]])
        path.rename(path.with_name(path.name + '-old'))
        path.mkdir(mode=0o700)
        self.assertNotEqual(binding, self.fixture_runner(jobfill_release_dirs=self.controls)._binding(self.fixture_proof))
        with mock.patch('proctor.running_pair.mock_handoff.verify'), \
             mock.patch.object(PairProof, 'matches_identities', return_value=True), \
             mock.patch.object(PairProof, 'verify_environment', return_value=True):
            self.assertFalse(first._same_run((binding, '[]'), self.fixture_proof))
        path.rmdir()
        with mock.patch('proctor.running_pair.mock_handoff.verify'):
            self.assertFalse(first._same_run((binding, '[]'), self.fixture_proof))
        with self.assertRaises((ValueError, OSError)):
            self.fixture_runner(jobfill_release_dirs=self.controls)

    def test_created_company_wrapper_executes_bound_adapter_offline(self):
        r = self.fixture_runner(jobfill_release_dirs=self.controls)
        jid = self.ids[1]
        old = os.umask(0o077)
        try:
            aid = self.launch(r, jid)
        finally:
            os.umask(old)
        create = next(x for x in self.calls if x[0] == 'create')
        volumes = [create[i + 1] for i, x in enumerate(create[:-1]) if x == '-v']
        mounts = {v.split(':')[1]: (v.split(':')[0], v.split(':')[2]) for v in volumes}
        self.assertEqual(mounts['/job/fixture-control'], (self.controls[jid], 'ro'))
        work = Path(mounts['/work'][0]); out = Path(mounts['/job/out'][0])
        inp = Path(mounts['/job/in'][0])
        for name in ('title', 'company'):
            (work / (name + '.py')).write_bytes(b'def normalize(value):\n    return value\n')
        # Translate only container mount paths; run both generated wrappers and
        # the actual fixed adapter/worker with the runner's redirections.
        original = Path(mounts['/opt/proctor/mock/original.sh'][0]).read_text()
        for src, dst in (('/opt/proctor/jobfill/jobfill_fixture_runner.sh', mounts['/opt/proctor/jobfill/jobfill_fixture_runner.sh'][0]),
                         ('/job/fixture-control', mounts['/job/fixture-control'][0]),
                         ('/job/out', str(out)), ('/job/in', str(inp))):
            original = original.replace(src, shlex.quote(dst))
        translated = out / 'original-translated.sh'; translated.write_text(original)
        wrapper = Path(mounts['/opt/proctor/mock/mock.sh'][0]).read_text()
        for src, dst in (('/opt/proctor/mock/original.sh', str(translated)),
                         ('/opt/proctor/mock/skill-verifier.py', mounts['/opt/proctor/mock/skill-verifier.py'][0]),
                         ('/job/in', str(inp)), ('/job/out', str(out))):
            wrapper = wrapper.replace(src, shlex.quote(dst))
        wrapper_file = out / 'wrapper-translated.sh'; wrapper_file.write_text(wrapper)
        cmd = 'bash "$1" > "$2/worker.jsonl" 2> "$2/worker.stderr"'
        proc = subprocess.Popen(['/bin/bash', '-c', cmd, 'runner', str(wrapper_file), str(out)],
                                cwd=work, env={'PATH': '/usr/bin:/bin', 'PROCTOR_ATTEMPT': aid},
                                stdin=subprocess.DEVNULL, preexec_fn=lambda: os.umask(0o077))
        try:
            ready_path = out / ('fixture-' + aid) / 'ready'
            deadline = time.monotonic() + 5
            while not ready_path.exists() and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(ready_path.exists(), (out / 'worker.stderr').read_text())
            ready = json.loads(ready_path.read_text())
            self.assertEqual((ready['job_id'], ready['attempt'], ready['role']), (jid, aid, 'company'))
            self.assertEqual((out / 'worker.jsonl').read_bytes(), b'')
            control = Path(self.controls[jid])
            (control / 'release.tmp').write_text(json.dumps({k: ready[k] for k in ('job_id', 'attempt', 'role', 'nonce')}))
            (control / 'release.tmp').replace(control / 'release')
            self.assertEqual(proc.wait(timeout=5), 0, (out / 'worker.stderr').read_text())
            self.assertEqual(json.loads((out / 'report.json').read_text()), {'status': 'done'})
            self.assertEqual(json.loads((out / 'worker.jsonl').read_text())['type'], 'result')
            art = Path(self.tmp.name) / 'collected'; art.mkdir()
            states = supervisor.collect_worker_output(out, art, 0, 1)
            self.assertEqual(states['worker.jsonl'], 'collected')
            self.assertEqual(states['report.json'], 'collected')
        finally:
            if proc.poll() is None:
                proc.kill(); proc.wait(timeout=5)

    def test_unexpected_writable_parent_mount_is_refused_before_create(self):
        r = self.fixture_runner(jobfill_release_dirs=self.controls)
        rogue = Path(self.tmp.name) / 'rogue'; rogue.mkdir()
        with self.assertRaises(ValueError):
            self.launch(r, self.ids[0], extra_mounts=[(str(rogue), '/opt/proctor', 'rw')])
        self.assertFalse(any(x[0] == 'create' for x in self.calls))

    def test_project_runner_env_override_is_refused_before_create(self):
        r = self.fixture_runner(jobfill_release_dirs=self.controls)
        project = common.load_project('example')
        project['runner']['env'] = {'BASH_ENV': '/job/in/injected'}
        with self.assertRaises(ValueError):
            self.launch(r, self.ids[0], project=project)
        self.assertFalse(any(x[0] == 'create' for x in self.calls))

    def test_shell_environment_override_is_refused_before_create(self):
        r = self.fixture_runner(jobfill_release_dirs=self.controls)
        with self.assertRaises(ValueError):
            self.launch(r, self.ids[0], {'PROCTOR_HARNESS': 'mock', 'BASH_ENV': '/job/in/injected'})
        self.assertFalse(any(x[0] == 'create' for x in self.calls))

    def test_reopen_rejects_changed_wrapper_source(self):
        r = self.fixture_runner(jobfill_release_dirs=self.controls)
        record = (r._binding(self.fixture_proof), '[]')
        with mock.patch('proctor.running_pair.mock_handoff.verify'), \
             mock.patch.object(PairProof, 'matches_identities', return_value=True), \
             mock.patch.object(PairProof, 'verify_environment', return_value=True):
            self.assertTrue(r._same_run(record, self.fixture_proof))
            original = Path.read_bytes
            def changed(path):
                data = original(path)
                return data + b'changed' if path.name == 'running_pair.py' else data
            with mock.patch.object(Path, 'read_bytes', changed):
                self.assertFalse(r._same_run(record, self.fixture_proof))

    def test_sibling_control_overlap_with_any_writable_mount_is_refused(self):
        parent = Path(self.tmp.name) / 'sibling-parent'; parent.mkdir(mode=0o700)
        sibling = parent / 'control'; sibling.mkdir(mode=0o700)
        child = sibling / 'child'; child.mkdir(mode=0o700)
        alias = Path(self.tmp.name) / 'sibling-alias'; alias.symlink_to(sibling, target_is_directory=True)
        own = Path(self.controls[self.ids[0]])
        own_child = own / 'child'; own_child.mkdir(mode=0o700)
        controls = dict(self.controls); controls[self.ids[1]] = str(sibling)
        r = self.fixture_runner(jobfill_release_dirs=controls)
        jid = self.ids[0]
        inp = Path(self.tmp.name) / 'input-overlap'; inp.mkdir()
        out = Path(self.tmp.name) / 'output-overlap'; out.mkdir()
        work = Path(self.tmp.name) / 'work-overlap'; work.mkdir()
        home = Path(self.tmp.name) / 'home-overlap'; home.mkdir()
        for dst in ('/job/out', '/work', '/home/proctor'):
            for source in (parent, sibling, child, alias, own, own_child):
                with self.subTest(dst=dst, source=source):
                    mounts = [(str(inp), '/job/in', 'ro'), (str(out), '/job/out', 'rw'),
                              (str(work), '/work', 'rw'), (str(home), '/home/proctor', 'rw')]
                    mounts = [(str(source) if d == dst else s, d, a) for s, d, a in mounts]
                    with self.assertRaises(ValueError):
                        r.launch(db.job(self.conn, jid), common.load_project('example'),
                                 'worker-r0', 'worker', mounts, {'PROCTOR_HARNESS': 'mock'})
                    self.assertFalse(any(x[0] == 'create' for x in self.calls))

    def test_nested_release_directories_are_refused_before_create(self):
        outer = Path(self.controls[self.ids[0]])
        inner = outer / 'nested'; inner.mkdir(mode=0o700)
        for pair in ((str(outer), str(inner)), (str(inner), str(outer))):
            with self.subTest(pair=pair):
                with self.assertRaises(ValueError):
                    self.fixture_runner(jobfill_release_dirs=dict(zip(self.ids, pair)))
                self.assertFalse(any(x[0] == 'create' for x in self.calls))

    def test_release_path_with_volume_separator_is_refused(self):
        bad = Path(self.tmp.name) / 'control:other'; bad.mkdir()
        controls = dict(self.controls); controls[self.ids[0]] = str(bad)
        with self.assertRaises(ValueError):
            self.fixture_runner(jobfill_release_dirs=controls)


if __name__ == '__main__':
    unittest.main()
