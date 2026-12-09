import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class FirstRunTest(unittest.TestCase):
    def test_failing_mock_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); from examples.first_run import run_fixture; run_fixture(Path(sys.argv[2]), scenario='bad')"
            env = {'PATH': os.environ['PATH'], 'HOME': tmp, 'TMPDIR': tmp}
            result = subprocess.run([sys.executable, '-c', script, str(ROOT), tmp], cwd=tmp, env=env, text=True, capture_output=True, timeout=60)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('validation still failing', result.stderr)

    def test_operator_gets_verified_receipt_and_cannot_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / 'receipt.json'
            cmd = [sys.executable, str(ROOT / 'examples/first_run.py'), '--receipt', str(receipt)]
            env = {'PATH': os.environ['PATH'], 'HOME': tmp, 'TMPDIR': tmp}
            result = subprocess.run(cmd, cwd=tmp, env=env, text=True, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            data = json.loads(receipt.read_text())
            self.assertEqual(set(data), {'schema', 'project', 'job_id', 'candidate_sha', 'check', 'passed'})
            self.assertEqual((data['schema'], data['project'], data['check'], data['passed']), (1, 'proctor-sample', 'sample', True))
            self.assertRegex(data['candidate_sha'], r'^[0-9a-f]{40}$')
            self.assertTrue(data['job_id'])
            original = receipt.read_bytes()
            again = subprocess.run(cmd, cwd=tmp, env=env, text=True, capture_output=True, timeout=60)
            self.assertNotEqual(again.returncode, 0)
            self.assertEqual(receipt.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
