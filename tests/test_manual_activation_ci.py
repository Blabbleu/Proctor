"""Offline contract for the manual disposable activation staging boundary."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'examples' / 'manual_activation_stage.py'
OLD = '5bea3e6c0871b740e661fa4d2b072979a23b2930'
OLD_DIGEST = '87d881c322b137711f3b5cf112f9ac6dcfc44503b2b5c25fa428f37777899b1c'


def git(*args):
    return subprocess.run(['git', '-C', str(ROOT), *args], check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env=dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0')).stdout


def digest(package):
    values = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
              for p in sorted(package.glob('*.py'))}
    return hashlib.sha256(json.dumps(values, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class ManualStage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.sha = git('rev-parse', 'HEAD').decode().strip()
        archive = self.root / 'reference'
        archive.mkdir()
        raw = git('archive', self.sha, 'proctor')
        subprocess.run(['tar', '-x', '-C', str(archive)], input=raw, check=True)
        self.release = digest(archive / 'proctor')

    def stage(self, **overrides):
        env = dict(os.environ, REVIEWED_SHA=self.sha, EVENT_SHA=self.sha,
                   RELEASE_SHA256=self.release)
        env.update(overrides)
        return subprocess.run(['/usr/bin/python3', '-B', str(HELPER), '--repo', str(ROOT),
                               '--destination', str(self.root / 'stage')],
                              env=env, text=True, capture_output=True)

    def test_stages_exact_tracked_checkout_and_historical_package(self):
        # A shallow checkout may not have the old commit: refusal is the only
        # valid result there, not a network fetch or a discovery-suite failure.
        has_history = subprocess.run(['git', '-C', str(ROOT), 'merge-base', '--is-ancestor', OLD, self.sha],
                                     env=dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0'),
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        result = self.stage()
        if not has_history:
            self.assertNotEqual(result.returncode, 0)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        stage = self.root / 'stage'
        self.assertEqual(digest(stage / 'checkout/proctor'), self.release)
        self.assertEqual(digest(stage / 'prior/proctor'), OLD_DIGEST)
        self.assertFalse((stage / 'checkout/.git').exists())
        self.assertTrue((stage / 'checkout/examples/hosted_first_run.py').is_file())
        records = git('ls-tree', '-rz', '--full-tree', self.sha).split(b'\0')
        expected = {}
        for record in filter(None, records):
            meta, name = record.split(b'\t', 1)
            mode, kind, oid = meta.split(b' ')
            self.assertEqual(kind, b'blob')
            expected[name.decode()] = (mode, oid.decode())
        actual = {str(p.relative_to(stage / 'checkout')) for p in (stage / 'checkout').rglob('*') if p.is_file()}
        self.assertEqual(actual, set(expected))
        for name, (mode, oid) in expected.items():
            path = stage / 'checkout' / name
            self.assertEqual(path.read_bytes(), git('cat-file', 'blob', oid), name)
            self.assertEqual(path.stat().st_mode & 0o777, 0o755 if mode == b'100755' else 0o644)
        self.assertTrue(stage.stat().st_mode & 0o111)
        self.assertTrue((stage / 'checkout/proctor/cli.py').stat().st_mode & 0o044)
        # Invoke the actual hosted argument validator without entering run_host.
        # This exercises its guard and payload checks on the exact staged files.
        code = ("import sys; sys.path.insert(0, sys.argv[1] + '/examples'); "
                "import hosted_first_run as h; "
                "h.validate_activation_inputs(sys.argv[2], sys.argv[3], sys.argv[4])")
        checked = subprocess.run(['/usr/bin/python3', '-B', '-c', code, str(stage / 'checkout'),
                                  str(stage / 'prior/proctor'), OLD_DIGEST, self.release],
                                 text=True, capture_output=True, env=os.environ.copy())
        self.assertEqual(checked.returncode, 0, checked.stderr)
        bad = subprocess.run(['/usr/bin/python3', '-B', '-c', code, str(stage / 'checkout'),
                              str(stage / 'prior/proctor'), OLD_DIGEST, '0' * 64],
                             text=True, capture_output=True, env=os.environ.copy())
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn('target release mismatch', bad.stderr)

    def test_bad_inputs_refuse_before_export(self):
        for values in ({'REVIEWED_SHA': 'f' * 40}, {'EVENT_SHA': 'f' * 40},
                       {'REVIEWED_SHA': self.sha.upper()}, {'RELEASE_SHA256': '0' * 64},
                       {'RELEASE_SHA256': 'x' * 64}, {'REVIEWED_SHA': self.sha + ';id'}):
            with self.subTest(values=values):
                result = self.stage(**values)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertFalse((self.root / 'stage').exists())


class WorkflowContract(unittest.TestCase):
    def test_manual_workflow_is_main_only_and_calls_activation_with_env_pins(self):
        workflow = ROOT / '.github/workflows/manual-disposable-activation.yml'
        self.assertTrue(workflow.exists(), 'manual activation workflow is missing')
        text = workflow.read_text()
        self.assertIn('workflow_dispatch:', text)
        self.assertNotIn('pull_request:', text)
        self.assertNotIn('push:', text)
        self.assertIn("github.repository == 'Blabbleu/Proctor'", text)
        self.assertIn("github.ref == 'refs/heads/main'", text)
        self.assertIn('contents: read', text)
        self.assertIn('runs-on: ubuntu-latest', text)
        self.assertIn('actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683', text)
        self.assertIn('persist-credentials: false', text)
        self.assertIn('fetch-depth: 0', text)
        self.assertIn('REVIEWED_SHA: ${{ inputs.reviewed_main_sha }}', text)
        self.assertIn('RELEASE_SHA256: ${{ inputs.release_sha256 }}', text)
        self.assertIn('EVENT_SHA: ${{ github.sha }}', text)
        # GitHub expression equality is case-insensitive; also check exact bytes
        # in the shell before staging or sudo.
        self.assertIn('REPOSITORY: ${{ github.repository }}', text)
        self.assertIn('EVENT_REF: ${{ github.ref }}', text)
        self.assertIn('EVENT_NAME: ${{ github.event_name }}', text)
        self.assertIn('[[ "$REPOSITORY" == "Blabbleu/Proctor"', text)
        self.assertIn('"$EVENT_REF" == "refs/heads/main"', text)
        self.assertIn('"$EVENT_NAME" == "workflow_dispatch"', text)
        self.assertIn('manual_activation_stage.py', text)
        self.assertIn('hosted_first_run.py', text)
        self.assertIn('--activate-from-package', text)
        self.assertIn('--activate-from-release', text)
        self.assertNotIn('${{ inputs.', text.split('run: |')[-1])
        self.assertNotIn('secrets.', text)
        self.assertNotIn('hermes plugins', text)
        body = text.split('        run: |\n', 1)[1]
        script = '\n'.join(line[10:] for line in body.splitlines()) + '\n'
        syntax = subprocess.run(['/bin/bash', '-n'], input=script, text=True, capture_output=True)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)


if __name__ == '__main__':
    unittest.main()
