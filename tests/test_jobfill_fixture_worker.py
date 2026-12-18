"""Actual subprocess contracts for the fixed JobFill fixture worker."""
import json
import os
import stat
from pathlib import Path
import shlex
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / 'examples/jobfill_fixture_worker.py'
RUNNER_ADAPTER = ROOT / 'examples/jobfill_fixture_runner.sh'
BASE = b'def normalize(value):\n    return value\n'
OUTPUT = b'def normalize(value):\n    return " ".join(value.split())\n'
SKILL = b'Offline fixture instruction: normalize whitespace.\n'


class FixtureWorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = self.root / 'work'
        self.out = self.root / 'out'
        self.work.mkdir()
        self.out.mkdir()
        for role in ('title', 'company'):
            (self.work / (role + '.py')).write_bytes(BASE)
        self.skill = self.root / 'skill'
        self.skill.write_bytes(SKILL)
        self.children = []

    def tearDown(self):
        for child in self.children:
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=5)
        self.tmp.cleanup()

    def start(self, role):
        self.assertTrue(WORKER.is_file(), 'fixture worker executable missing')
        self.assertTrue(os.access(WORKER, os.X_OK), 'fixture worker must be executable')
        child = subprocess.Popen([str(WORKER), role, str(self.out), str(self.skill)], cwd=self.work,
                                 env={'PATH': '/usr/bin:/bin'}, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.children.append(child)
        return child

    def ready(self, child):
        deadline = time.monotonic() + 5
        while not (self.out / 'ready').exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue((self.out / 'ready').exists(), 'child failed to reach ready barrier')

    def start_detached(self, control, *, job='job-1', attempt='attempt-1', timeout='2', role='title'):
        child = subprocess.Popen([str(WORKER), role, str(self.out), str(self.skill),
                                  '--detached', str(control), job, attempt, timeout],
                                 cwd=self.work, env={'PATH': '/usr/bin:/bin'},
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 preexec_fn=lambda: os.close(0))
        self.children.append(child)
        return child

    def assert_no_completion(self):
        self.assertFalse((self.out / 'report.json').exists())
        self.assertFalse((self.out / 'worker.jsonl').exists())

    def start_runner_adapter(self, control, role='title', attempt='attempt-1', restrictive=False):
        self.assertTrue(RUNNER_ADAPTER.is_file(), 'fixture runner adapter missing')
        self.assertTrue(os.access(RUNNER_ADAPTER, os.X_OK), 'fixture runner adapter must be executable')
        # A fixed launcher plays original.sh; the runner invokes bash with no
        # worker arguments and opens both redirections before launching it.
        launcher = self.root / 'mock.sh'
        argv = [str(RUNNER_ADAPTER), role, 'job-1', str(self.out), str(self.skill), str(control), '2']
        launcher.write_text('#!/bin/bash\nexec bash ' + ' '.join(shlex.quote(a) for a in argv) + '\n')
        script = 'bash "$1" > "$2/worker.jsonl" 2> "$2/worker.stderr"'
        child = subprocess.Popen(['bash', '-c', script, 'runner', str(launcher), str(self.out)],
                                 cwd=self.work, env={'PATH': '/usr/bin:/bin', 'PROCTOR_ATTEMPT': attempt},
                                 stdin=subprocess.DEVNULL,
                                 preexec_fn=(lambda: os.umask(0o077)) if restrictive else None)
        self.children.append(child)
        return child

    def test_runner_group_readable_under_restrictive_umask(self):
        control = self.root / 'control'
        control.mkdir(mode=0o750)
        control.chmod(0o750)
        # Mirror the real launch's setgid output mount so child group ownership
        # propagates to the adapter's attempt directory and protocol files.
        self.out.chmod(0o2770)
        child = self.start_runner_adapter(control, restrictive=True)
        ready_path = self.adapter_ready(child)
        self.assertEqual(stat.S_IMODE(ready_path.parent.stat().st_mode), 0o2750)
        self.assertEqual(ready_path.stat().st_gid, self.out.stat().st_gid)
        self.assertEqual(stat.S_IMODE(ready_path.stat().st_mode), 0o640)
        ready = json.loads(ready_path.read_text())
        release = control / 'release.tmp'
        release.write_text(json.dumps({k: ready[k] for k in ('job_id', 'attempt', 'role', 'nonce')}))
        release.chmod(0o640)
        release.replace(control / 'release')
        self.assertEqual(stat.S_IMODE((control / 'release').stat().st_mode), 0o640)
        self.assertEqual(child.wait(timeout=5), 0, (self.out / 'worker.stderr').read_text())
        self.assertEqual(stat.S_IMODE((self.out / 'report.json').stat().st_mode), 0o640)
        self.assertEqual(stat.S_IMODE(control.stat().st_mode), 0o750)
        self.assertEqual(json.loads((self.out / 'report.json').read_text()), {'status': 'done'})
        art = self.root / 'artifacts'; art.mkdir(mode=0o700)
        from proctor.supervisor import collect_worker_output
        self.assertEqual(collect_worker_output(self.out, art, 0, 1)['report.json'], 'collected')
        self.assertEqual(stat.S_IMODE((art / 'worker-r0.report.json').stat().st_mode), 0o660)

    def test_runner_redirection_waits_for_bound_release_then_publishes(self):
        control = self.root / 'control'
        control.mkdir()
        child = self.start_runner_adapter(control)
        ready_path = self.out / 'fixture-attempt-1' / 'ready'
        deadline = time.monotonic() + 5
        while not ready_path.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(ready_path.exists(), (self.out / 'worker.stderr').read_text())
        ready = json.loads(ready_path.read_text())
        self.assertEqual((ready['job_id'], ready['attempt'], ready['role']), ('job-1', 'attempt-1', 'title'))
        self.assertIsNone(child.poll())
        self.assertEqual((self.out / 'worker.jsonl').read_bytes(), b'')
        self.assertFalse((self.out / 'report.json').exists())
        self.assertFalse((ready_path.parent / 'worker.jsonl').exists())
        (control / 'release.tmp').write_text(json.dumps({k: ready[k] for k in ('job_id', 'attempt', 'role', 'nonce')}))
        (control / 'release.tmp').replace(control / 'release')
        self.assertEqual(child.wait(timeout=5), 0, (self.out / 'worker.stderr').read_text())
        self.assertEqual(json.loads((self.out / 'report.json').read_text()), {'status': 'done'})
        self.assertEqual(json.loads((self.out / 'worker.jsonl').read_text()), {'type': 'result', 'subtype': 'mock'})
        self.assertTrue((self.out / 'worker.jsonl').read_bytes().endswith(b'\n'))
        # Exercise the production snapshot consumer, including its hardlink check.
        from proctor.supervisor import collect_worker_output
        art = self.root / 'artifacts'
        art.mkdir(mode=0o700)
        states = collect_worker_output(self.out, art, 0, 1)
        self.assertEqual(states['worker.jsonl'], 'collected')
        self.assertEqual(states['report.json'], 'collected')
        self.assertEqual(json.loads((art / 'worker-r0.jsonl').read_text()),
                         {'type': 'result', 'subtype': 'mock'})
        self.assertEqual(json.loads((art / 'worker-r0.report.json').read_text()), {'status': 'done'})

    def adapter_ready(self, child, attempt='attempt-1'):
        ready_path = self.out / ('fixture-' + attempt) / 'ready'
        deadline = time.monotonic() + 5
        while not ready_path.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(ready_path.exists(), (self.out / 'worker.stderr').read_text())
        return ready_path

    def test_runner_rejects_wrong_attempt_release_without_publication(self):
        control = self.root / 'control'
        control.mkdir()
        child = self.start_runner_adapter(control)
        ready_path = self.adapter_ready(child)
        ready = json.loads(ready_path.read_text())
        release = {k: ready[k] for k in ('job_id', 'attempt', 'role', 'nonce')}
        release['attempt'] = 'other-attempt'
        (control / 'release.tmp').write_text(json.dumps(release))
        (control / 'release.tmp').replace(control / 'release')
        self.assertNotEqual(child.wait(timeout=5), 0)
        self.assertFalse((self.out / 'report.json').exists())
        self.assertEqual((self.out / 'worker.jsonl').read_bytes(), b'')
        self.assertFalse((ready_path.parent / 'worker.jsonl').exists())
        self.assertFalse((ready_path.parent / 'report.json').exists())

    def test_runner_preserves_inner_report_if_publish_target_appears(self):
        control = self.root / 'control'
        control.mkdir()
        child = self.start_runner_adapter(control)
        ready_path = self.adapter_ready(child)
        ready = json.loads(ready_path.read_text())
        # Appears after preflight: ln must not treat a directory as a target dir.
        target = self.out / 'report.json'
        target.mkdir()
        (target / 'sentinel').write_text('preserve')
        (control / 'release.tmp').write_text(json.dumps({k: ready[k] for k in ('job_id', 'attempt', 'role', 'nonce')}))
        (control / 'release.tmp').replace(control / 'release')
        self.assertNotEqual(child.wait(timeout=5), 0)
        self.assertEqual((target / 'sentinel').read_text(), 'preserve')
        self.assertEqual([p.name for p in target.iterdir()], ['sentinel'])
        self.assertEqual(json.loads((ready_path.parent / 'report.json').read_text()), {'status': 'done'})
        self.assertEqual((self.out / 'worker.jsonl').read_bytes(), b'')

    def test_runner_refuses_stale_attempt_directory(self):
        control = self.root / 'control'
        control.mkdir()
        attempt_dir = self.out / 'fixture-attempt-1'
        attempt_dir.mkdir()
        (attempt_dir / 'sentinel').write_text('preserve')
        child = self.start_runner_adapter(control)
        self.assertNotEqual(child.wait(timeout=5), 0)
        self.assertEqual((attempt_dir / 'sentinel').read_text(), 'preserve')
        self.assertEqual([p.name for p in attempt_dir.iterdir()], ['sentinel'])
        self.assertEqual((self.work / 'title.py').read_bytes(), BASE)
        self.assertFalse((self.out / 'report.json').exists())
        self.assertEqual((self.out / 'worker.jsonl').read_bytes(), b'')

    def test_runner_company_and_actual_supervisor_attempt(self):
        control = self.root / 'control'
        control.mkdir()
        child = self.start_runner_adapter(control, role='company', attempt='42')
        ready_path = self.adapter_ready(child, attempt='42')
        ready = json.loads(ready_path.read_text())
        self.assertEqual((ready['job_id'], ready['attempt'], ready['role']), ('job-1', '42', 'company'))
        self.assertEqual((self.work / 'title.py').read_bytes(), BASE)
        self.assertEqual((self.work / 'company.py').read_bytes(), OUTPUT)
        (control / 'release.tmp').write_text(json.dumps({k: ready[k] for k in ('job_id', 'attempt', 'role', 'nonce')}))
        (control / 'release.tmp').replace(control / 'release')
        self.assertEqual(child.wait(timeout=5), 0)
        self.assertEqual(json.loads((self.out / 'report.json').read_text()), {'status': 'done'})
        self.assertEqual(json.loads((self.out / 'worker.jsonl').read_text())['type'], 'result')

    def test_runner_requires_valid_attempt_and_separate_control(self):
        control = self.root / 'control'
        control.mkdir()
        for attempt in ('', '../escape'):
            with self.subTest(attempt=attempt):
                child = self.start_runner_adapter(control, attempt=attempt)
                self.assertNotEqual(child.wait(timeout=5), 0)
                self.assertFalse((self.out / 'report.json').exists())
                self.assertEqual((self.out / 'worker.jsonl').read_bytes(), b'')
        nested = self.out / 'control'
        nested.mkdir()
        child = self.start_runner_adapter(nested)
        self.assertNotEqual(child.wait(timeout=5), 0)
        self.assertFalse((self.out / 'fixture-attempt-1').exists())
        self.assertEqual((self.work / 'title.py').read_bytes(), BASE)

    def test_runner_refuses_bad_skill_and_stale_report(self):
        control = self.root / 'control'
        control.mkdir()
        report = self.out / 'report.json'
        report.write_text('old report')
        child = self.start_runner_adapter(control)
        self.assertNotEqual(child.wait(timeout=5), 0)
        self.assertEqual(report.read_text(), 'old report')
        self.assertFalse((self.out / 'fixture-attempt-1').exists())
        report.unlink()
        self.skill.write_text('bad skill')
        child = self.start_runner_adapter(control)
        self.assertNotEqual(child.wait(timeout=5), 0)
        self.assertFalse(report.exists())
        self.assertEqual((self.out / 'worker.jsonl').read_bytes(), b'')
        self.assertFalse((self.out / 'fixture-attempt-1' / 'ready').exists())
        self.assertEqual((self.work / 'title.py').read_bytes(), BASE)

    def test_detached_worker_requires_matching_release(self):
        control = self.root / 'control'
        control.mkdir()
        child = self.start_detached(control)
        self.ready(child)
        # The closed descriptor may be reused for the control directory by os.open.
        fd0 = Path('/proc', str(child.pid), 'fd', '0')
        self.assertTrue(not fd0.exists() or fd0.samefile(control), 'unexpected stdin descriptor')
        ready = json.loads((self.out / 'ready').read_text())
        self.assertEqual((ready['job_id'], ready['attempt'], ready['role']), ('job-1', 'attempt-1', 'title'))
        self.assertRegex(ready['nonce'], r'^[0-9a-f]{64}$')
        self.assertEqual((self.work / 'title.py').read_bytes(), OUTPUT)
        self.assertIsNone(child.poll())
        self.assertFalse((self.out / 'report.json').exists())
        release = {key: ready[key] for key in ('job_id', 'attempt', 'role', 'nonce')}
        (control / 'release.tmp').write_text(json.dumps(release))
        (control / 'release.tmp').replace(control / 'release')
        self.assertEqual(child.wait(timeout=5), 0)
        self.assertEqual(json.loads((self.out / 'report.json').read_text()), {'status': 'done'})
        self.assertEqual(json.loads((self.out / 'worker.jsonl').read_text()), {'type': 'result', 'subtype': 'mock'})

    def test_detached_company_role_releases_with_bound_identity(self):
        control = self.root / 'control'
        control.mkdir()
        child = self.start_detached(control, role='company', job='job-2', attempt='2')
        self.ready(child)
        ready = json.loads((self.out / 'ready').read_text())
        self.assertEqual((ready['job_id'], ready['attempt'], ready['role']), ('job-2', '2', 'company'))
        self.assertEqual((self.work / 'title.py').read_bytes(), BASE)
        self.assertEqual((self.work / 'company.py').read_bytes(), OUTPUT)
        release = {key: ready[key] for key in ('job_id', 'attempt', 'role', 'nonce')}
        (control / 'release.tmp').write_text(json.dumps(release))
        (control / 'release.tmp').replace(control / 'release')
        self.assertEqual(child.wait(timeout=5), 0)
        self.assertEqual(json.loads((self.out / 'report.json').read_text()), {'status': 'done'})

    def test_detached_rejects_bad_releases(self):
        control = self.root / 'control'
        control.mkdir()
        for case in ('job_id', 'attempt', 'role', 'nonce', 'extra', 'missing',
                     'duplicate', 'invalid_utf8', 'oversize', 'symlink', 'fifo'):
            with self.subTest(case=case):
                child = self.start_detached(control)
                self.ready(child)
                ready = json.loads((self.out / 'ready').read_text())
                release = {key: ready[key] for key in ('job_id', 'attempt', 'role', 'nonce')}
                if case in release:
                    release[case] = 'wrong'
                elif case == 'extra':
                    release['extra'] = 'wrong'
                elif case == 'missing':
                    del release['role']
                if case == 'duplicate':
                    data = (json.dumps(release)[:-1] + ', "role": "title"}').encode()
                elif case == 'invalid_utf8':
                    data = b'\xff'
                elif case == 'oversize':
                    data = b' ' * 4097
                else:
                    data = json.dumps(release).encode()
                path = control / 'release'
                if case == 'symlink':
                    target = control / 'target'
                    target.write_bytes(data)
                    path.symlink_to(target)
                elif case == 'fifo':
                    os.mkfifo(path)
                else:
                    temp = control / 'release.tmp'
                    temp.write_bytes(data)
                    temp.replace(path)
                self.assertNotEqual(child.wait(timeout=5), 0)
                self.assert_no_completion()
                path.unlink()
                if (control / 'target').exists():
                    (control / 'target').unlink()
                (self.out / 'ready').unlink()
                (self.work / 'title.py').write_bytes(BASE)

    def test_detached_timeout_produces_no_completion(self):
        control = self.root / 'control'
        control.mkdir()
        child = self.start_detached(control, timeout='.15')
        self.ready(child)
        self.assertNotEqual(child.wait(timeout=3), 0)
        self.assert_no_completion()

    def test_detached_refuses_outputs_created_after_ready(self):
        control = self.root / 'control'
        control.mkdir()
        for name in ('worker.jsonl', 'report.json'):
            with self.subTest(name=name):
                child = self.start_detached(control)
                self.ready(child)
                ready = json.loads((self.out / 'ready').read_text())
                late = self.out / name
                late.write_text('preserve')
                release = {k: ready[k] for k in ('job_id', 'attempt', 'role', 'nonce')}
                (control / 'release.tmp').write_text(json.dumps(release))
                (control / 'release.tmp').replace(control / 'release')
                try:
                    self.assertNotEqual(child.wait(timeout=5), 0)
                    self.assertEqual(late.read_text(), 'preserve')
                finally:
                    for path in self.out.iterdir():
                        path.unlink()
                    (control / 'release').unlink()
                    (self.work / 'title.py').write_bytes(BASE)

    def test_detached_refuses_preexisting_release_before_edit(self):
        control = self.root / 'control'
        control.mkdir()
        (control / 'release').write_text('{}')
        child = self.start_detached(control)
        self.assertNotEqual(child.wait(timeout=3), 0)
        self.assertFalse((self.out / 'ready').exists())
        self.assertEqual((self.work / 'title.py').read_bytes(), BASE)
        self.assert_no_completion()

    def test_ready_is_valid_at_first_visibility(self):
        import contextlib
        import sys
        from unittest import mock
        from examples import jobfill_fixture_worker as worker
        with mock.patch.object(sys, 'path', [str(ROOT / 'examples'), *sys.path]):
            from examples.jobfill_pair_lab import read_ready

        control = self.root / 'control'
        control.mkdir()
        ready = self.out / 'ready'
        argv = [str(WORKER), 'title', str(self.out), str(self.skill),
                '--detached', str(control), 'job-1', 'attempt-1', '2']
        seen = []

        # Simulate a controller scheduled immediately after publication,
        # before the worker can perform another operation (e.g. unlink).
        def observe(frame, event, arg):
            if frame.f_globals is not vars(worker):
                return None
            if not seen and event == 'line' and ready.exists():
                info = ready.lstat()
                self.assertTrue(stat.S_ISREG(info.st_mode))
                self.assertLessEqual(info.st_size, 4096)
                self.assertEqual(info.st_nlink, 1)
                record, info = read_ready(ready)
                seen.append(record)
                release = {key: record[key] for key in ('job_id', 'attempt', 'role', 'nonce')}
                (control / 'release').write_text(json.dumps(release))
            return observe

        with contextlib.chdir(self.work), mock.patch.object(sys, 'argv', argv):
            previous = sys.gettrace()
            try:
                sys.settrace(observe)
                worker.main()
            finally:
                sys.settrace(previous)
        self.assertEqual(seen, [json.loads(ready.read_text())])
        self.assertFalse((self.out / 'ready.tmp').exists())
        self.assertEqual(json.loads((self.out / 'report.json').read_text()), {'status': 'done'})

    def test_ready_publication_does_not_replace_late_arrival(self):
        import contextlib
        import sys
        from unittest import mock
        from examples import jobfill_fixture_worker as worker

        control = self.root / 'control'
        control.mkdir()
        argv = [str(WORKER), 'title', str(self.out), str(self.skill),
                '--detached', str(control), 'job-1', 'attempt-1', '2']
        write = worker.write_exclusive
        def collide(path, data):
            write(path, data)
            (self.out / 'ready').write_text('existing')
        with contextlib.chdir(self.work), mock.patch.object(sys, 'argv', argv), \
                mock.patch.object(worker, 'write_exclusive', collide):
            with self.assertRaises(FileExistsError):
                worker.main()
        self.assertEqual((self.out / 'ready').read_text(), 'existing')
        self.assertEqual(json.loads((self.out / 'ready.tmp').read_text())['job_id'], 'job-1')
        self.assert_no_completion()

    def test_detached_refuses_stale_output_without_overwriting(self):
        control = self.root / 'control'
        control.mkdir()
        for name in ('ready', 'ready.tmp', 'report.json', 'worker.jsonl'):
            with self.subTest(name=name):
                stale = self.out / name
                stale.write_text('stale')
                child = self.start_detached(control)
                self.assertNotEqual(child.wait(timeout=3), 0)
                self.assertEqual(stale.read_text(), 'stale')
                self.assertEqual((self.work / 'title.py').read_bytes(), BASE)
                self.assertEqual(sorted(p.name for p in self.out.iterdir()), [name])
                stale.unlink()

    def test_detached_skill_and_edit_failure_never_publish_ready(self):
        control = self.root / 'control'
        control.mkdir()
        self.skill.write_bytes(b'wrong')
        child = self.start_detached(control)
        self.assertNotEqual(child.wait(timeout=3), 0)
        self.assertFalse((self.out / 'ready').exists())
        self.assertEqual((self.work / 'title.py').read_bytes(), BASE)
        self.assert_no_completion()
        self.skill.write_bytes(SKILL)
        (self.work / 'title.py').chmod(0o444)
        try:
            child = self.start_detached(control)
            self.assertNotEqual(child.wait(timeout=3), 0)
            self.assertFalse((self.out / 'ready').exists())
            self.assertEqual((self.work / 'title.py').read_bytes(), BASE)
            self.assert_no_completion()
        finally:
            (self.work / 'title.py').chmod(0o644)

    def test_detached_nonce_is_fresh_for_same_attempt(self):
        control = self.root / 'control'
        control.mkdir()
        first = self.start_detached(control, timeout='.15')
        self.ready(first)
        old = json.loads((self.out / 'ready').read_text())
        self.assertNotEqual(first.wait(timeout=3), 0)
        self.assert_no_completion()
        (self.out / 'ready').unlink()
        (self.work / 'title.py').write_bytes(BASE)
        second = self.start_detached(control)
        self.ready(second)
        ready = json.loads((self.out / 'ready').read_text())
        self.assertNotEqual(old['nonce'], ready['nonce'])
        replay = {key: old[key] for key in ('job_id', 'attempt', 'role', 'nonce')}
        (control / 'release.tmp').write_text(json.dumps(replay))
        (control / 'release.tmp').replace(control / 'release')
        self.assertNotEqual(second.wait(timeout=3), 0)
        self.assert_no_completion()

    def test_detached_rejects_invalid_timeouts_and_control_alias(self):
        control = self.root / 'control'
        control.mkdir()
        for timeout in ('0', '-1', 'nan', 'inf', '61', 'bad'):
            with self.subTest(timeout=timeout):
                child = self.start_detached(control, timeout=timeout)
                self.assertNotEqual(child.wait(timeout=3), 0)
                self.assertFalse((self.out / 'ready').exists())
                self.assertEqual((self.work / 'title.py').read_bytes(), BASE)
                self.assert_no_completion()
        child = self.start_detached(self.out)
        self.assertNotEqual(child.wait(timeout=3), 0)
        self.assertFalse((self.out / 'ready').exists())
        self.assert_no_completion()

    def test_title_worker_holds_until_explicit_release(self):
        child = self.start('title')
        self.ready(child)
        self.assertIsNone(child.poll())
        self.assertFalse((self.out / 'report.json').exists())
        self.assertEqual((self.work / 'title.py').read_bytes(), OUTPUT)
        self.assertEqual((self.work / 'company.py').read_bytes(), BASE)
        self.assertEqual(json.loads((self.out / 'ready').read_text())['pid'], child.pid)
        child.stdin.write(b'release\n'); child.stdin.flush()
        self.assertEqual(child.wait(timeout=5), 0)
        self.assertEqual(json.loads((self.out / 'report.json').read_text()), {'status': 'done'})

    def test_company_worker_only_changes_company(self):
        child = self.start('company')
        self.ready(child)
        self.assertEqual((self.work / 'title.py').read_bytes(), BASE)
        self.assertEqual((self.work / 'company.py').read_bytes(), OUTPUT)
        child.stdin.write(b'release\n'); child.stdin.flush()
        self.assertEqual(child.wait(timeout=5), 0)

    def test_wrong_role_fails_without_edit_or_ready(self):
        child = self.start('title.py')
        self.assertNotEqual(child.wait(timeout=5), 0)
        self.assertEqual((self.work / 'title.py').read_bytes(), BASE)
        self.assertEqual((self.work / 'company.py').read_bytes(), BASE)
        self.assertFalse((self.out / 'ready').exists())

    def test_changed_sibling_rejected_before_edit(self):
        (self.work / 'company.py').write_bytes(b'unexpected\n')
        child = self.start('title')
        self.assertNotEqual(child.wait(timeout=5), 0)
        self.assertEqual((self.work / 'title.py').read_bytes(), BASE)
        self.assertFalse((self.out / 'ready').exists())

    def test_wrong_release_fails_without_completion(self):
        child = self.start('title')
        self.ready(child)
        child.stdin.write(b'not-release\n'); child.stdin.flush()
        self.assertNotEqual(child.wait(timeout=5), 0)
        self.assertFalse((self.out / 'report.json').exists())
        self.assertFalse((self.out / 'worker.jsonl').exists())

    def test_transport_executes_same_worker(self):
        import sys
        sys.path.insert(0, str(ROOT / 'examples'))
        from jobfill_lab_transport import LocalTransport
        adapter = LocalTransport(self.root, {'job': 'title'}, {'title': OUTPUT.decode()})
        self.addCleanup(adapter.close)
        cid = 'fixture-child'
        adapter.created[cid] = ('create', '-v', str(self.work) + ':/work',
                                '-v', str(self.out) + ':/job/out',
                                '--label', 'proctor.phase=worker-r0',
                                '--label', 'proctor.job=job')
        adapter('start', cid)
        child = adapter.children[cid]
        self.ready(child)
        cmdline = Path('/proc', str(child.pid), 'cmdline').read_bytes().split(b'\0')
        self.assertIn(os.fsencode(WORKER), cmdline)
        self.assertIsNone(child.poll())
        child.stdin.write(b'release\n'); child.stdin.flush()
        self.assertEqual(child.wait(timeout=5), 0)
