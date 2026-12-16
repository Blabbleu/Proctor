"""Actual subprocess contracts for the fixed JobFill fixture worker."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / 'examples/jobfill_fixture_worker.py'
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
