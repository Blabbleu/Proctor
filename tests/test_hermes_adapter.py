import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / 'addons/hermes-proctor'
SCRIPT = ROOT / 'scripts/hermes_adapter_export.py'
CATALOG = ROOT / 'scripts/hermes_adapter_catalog.json'


def cli(*args):
    return subprocess.run([sys.executable, '-B', str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, timeout=30)


class AdapterTest(unittest.TestCase):
    def test_offline_export_reproducible_and_verify(self):
        with tempfile.TemporaryDirectory() as d:
            first, second = Path(d) / 'one.tar', Path(d) / 'two.tar'
            for output in (first, second):
                result = cli('export', '--output', output)
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            result = cli('verify', '--archive', first)
            self.assertEqual(result.returncode, 0, result.stderr)
            with tarfile.open(first) as archive:
                members = archive.getmembers()
                self.assertEqual(set(m.name for m in members), {
                    'LICENSE', 'README.md', '__init__.py', 'plugin.yaml',
                    'sample_check.py', 'sample_worker.py',
                    'tests/test_demo.py', 'tests/test_receipt.py'})
                self.assertTrue(all(m.isfile() and m.mode == 0o644 and m.mtime == 0
                                    and m.uid == m.gid == 0 for m in members))
                for member in members:
                    self.assertEqual(archive.extractfile(member).read(), (ADDON / member.name).read_bytes())
            first.write_bytes(first.read_bytes() + b'tamper')
            self.assertNotEqual(cli('verify', '--archive', first).returncode, 0)

    def test_modified_missing_unexpected_and_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'addon'
            shutil.copytree(ADDON, p)
            self.assertEqual(cli('verify', '--source', p).returncode, 0)
            f = p / 'sample_worker.py'
            original = f.read_bytes()
            f.write_bytes(original + b'\n# changed\n')
            self.assertNotEqual(cli('verify', '--source', p).returncode, 0)
            f.write_bytes(original)
            f.unlink()
            self.assertNotEqual(cli('verify', '--source', p).returncode, 0)
            f.write_bytes(original)
            (p / 'unexpected').write_text('unexpected')
            output = Path(d) / 'bad.tar'
            self.assertNotEqual(cli('export', '--source', p, '--output', output).returncode, 0)
            self.assertFalse(output.exists())
            (p / 'unexpected').unlink()
            f.unlink()
            f.symlink_to(ADDON / 'sample_worker.py')
            self.assertNotEqual(cli('verify', '--source', p).returncode, 0)

    def test_catalog_matches_known_public_git_blobs(self):
        import hashlib
        obj = json.loads(CATALOG.read_text())
        self.assertEqual(obj['commit'], 'ac343efdfa2a686194c8ef71906d7eda7fb2d4e9')
        self.assertEqual(obj['tree'], '9588a7da570d3be61b9ed4db334858841b8def26')
        expected = {'LICENSE': '43f73dd51d9a939f46152431b59fa58288abd49c',
                    'README.md': '2998e8bbc814b2d95ae270b1044cbbeae4d7bf4e',
                    '__init__.py': '19e6999cb1a1cb3f408e5104ffc57c3718bb162c',
                    'plugin.yaml': '672dcfb00d2b2c67ac48e41d69fc80495134c00b',
                    'sample_check.py': 'baa26e12d23e43c3aa3d327a15981283c2be4ac8',
                    'sample_worker.py': 'd934cf65eb098c43e457714d6d482e29e9b449c1',
                    'tests/test_demo.py': 'd6ab3a8a79790be9735456934322e04234330d15',
                    'tests/test_receipt.py': '76fb1ed60457e53816c52b3337fa77e13d46eaef'}
        for name, oid in expected.items():
            data = (ADDON / name).read_bytes()
            self.assertEqual(hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest(), oid)
        self.assertEqual(set(obj['files']), set(expected))

    def test_compact_catalog_and_pinned_archive(self):
        obj = json.loads(CATALOG.read_bytes())
        self.assertLess(CATALOG.stat().st_size, 5000)
        self.assertEqual(obj['archive_sha256'], '65cc5109fdfeceeea715ce25fd2da2b7d122f43bc1868fe0dcec5bc2c972abcf')
        for name, record in obj['files'].items():
            data = (ADDON / name).read_bytes()
            self.assertEqual(set(record), {'size', 'sha256', 'git_blob'})
            self.assertEqual(record['size'], len(data))
            self.assertEqual(record['sha256'], hashlib.sha256(data).hexdigest())
            self.assertEqual(record['git_blob'], hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest())
        with tempfile.TemporaryDirectory() as d:
            tar = Path(d) / 'export.tar'
            result = cli('export', '--output', tar)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(hashlib.sha256(tar.read_bytes()).hexdigest(), obj['archive_sha256'])

    def test_private_modes_same_size_tampering_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'addon'
            shutil.copytree(ADDON, p)
            for i, f in enumerate(sorted(x for x in p.rglob('*') if x.is_file())):
                f.chmod(0o600 if i % 2 else 0o644)
            out = Path(d) / 'bundle.tar'
            result = cli('export', '--source', p, '--output', out)
            self.assertEqual(result.returncode, 0, result.stderr)
            with tarfile.open(out) as archive:
                self.assertTrue(all(m.mode == 0o644 for m in archive))
            before = out.read_bytes()
            self.assertNotEqual(cli('export', '--source', p, '--output', out).returncode, 0)
            self.assertEqual(out.read_bytes(), before)
            link = Path(d) / 'output-link.tar'
            link.symlink_to(out)
            self.assertNotEqual(cli('export', '--source', p, '--output', link).returncode, 0)
            self.assertEqual(out.read_bytes(), before)
            f = p / 'sample_worker.py'
            old_mode = f.stat().st_mode & 0o777
            f.chmod(0o755)
            self.assertNotEqual(cli('verify', '--source', p).returncode, 0)
            f.chmod(old_mode)
            data = f.read_bytes()
            f.write_bytes(bytes([data[0] ^ 1]) + data[1:])
            self.assertEqual(f.stat().st_size, len(data))
            self.assertNotEqual(cli('verify', '--source', p).returncode, 0)

    def test_nonregular_inputs_and_bounded_reads(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            p = base / 'addon'
            shutil.copytree(ADDON, p)
            f = p / 'sample_worker.py'
            f.unlink()
            os.mkfifo(f)
            self.assertNotEqual(cli('verify', '--source', p).returncode, 0)
            archive = base / 'fifo.tar'
            os.mkfifo(archive)
            try:
                result = subprocess.run([sys.executable, '-B', str(SCRIPT), 'verify', '--archive', str(archive)],
                                        capture_output=True, text=True, timeout=2)
            except subprocess.TimeoutExpired:
                self.fail('archive FIFO blocked rather than being rejected')
            self.assertNotEqual(result.returncode, 0)
            archive.unlink()
            archive.symlink_to(ADDON / 'LICENSE')
            self.assertNotEqual(cli('verify', '--archive', archive).returncode, 0)
            archive.unlink()
            with archive.open('wb') as fp:
                fp.truncate(10000000)
            self.assertNotEqual(cli('verify', '--archive', archive).returncode, 0)
            # A copied verifier isolates a malicious catalog without touching the index.
            scripts = base / 'scripts'
            scripts.mkdir()
            shutil.copy2(SCRIPT, scripts / SCRIPT.name)
            catalog = scripts / CATALOG.name
            os.mkfifo(catalog)
            try:
                result = subprocess.run([sys.executable, '-B', str(scripts / SCRIPT.name), 'verify', '--source', str(ADDON)],
                                        capture_output=True, text=True, timeout=2)
            except subprocess.TimeoutExpired:
                self.fail('catalog FIFO blocked rather than being rejected')
            self.assertNotEqual(result.returncode, 0)
            catalog.unlink()
            catalog.symlink_to(CATALOG)
            result = subprocess.run([sys.executable, '-B', str(scripts / SCRIPT.name), 'verify', '--source', str(ADDON)],
                                    capture_output=True, text=True, timeout=2)
            self.assertNotEqual(result.returncode, 0)
            catalog.unlink()
            with catalog.open('wb') as fp:
                fp.truncate(10000000)
            result = subprocess.run([sys.executable, '-B', str(scripts / SCRIPT.name), 'verify', '--source', str(ADDON)],
                                    capture_output=True, text=True, timeout=2)
            self.assertNotEqual(result.returncode, 0)

    def test_registered_sample_and_synthetic_profile_receipt(self):
        # Import only from a disposable copy: normal CI may omit -B.
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        copy = Path(temporary.name) / 'addon'
        shutil.copytree(ADDON, copy)
        spec = importlib.util.spec_from_file_location('adapter_under_test', copy / '__init__.py')
        plugin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plugin)
        class Context:
            def register_cli_command(self, name, help, setup, handler):
                self.name, self.setup, self.handler = name, setup, handler
        ctx = Context()
        plugin.register(ctx)
        self.assertEqual(ctx.name, 'proctor')
        parser = argparse.ArgumentParser()
        ctx.setup(parser)
        with tempfile.TemporaryDirectory() as d:
            profile = Path(d) / 'profile'
            receipt = profile / 'plugin-data/proctor/receipt.json'
            receipt.parent.mkdir(parents=True)
            value = {'schema': 1, 'project': 'proctor-sample', 'job_id': 'synthetic-1',
                     'candidate_sha': 'a' * 40, 'check': 'sample', 'passed': True}
            receipt.write_text(json.dumps(value))
            config = types.ModuleType('hermes_cli.config')
            config.get_hermes_home = lambda: profile
            parent = types.ModuleType('hermes_cli')
            with mock.patch.dict(sys.modules, {'hermes_cli': parent, 'hermes_cli.config': config}):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    ctx.handler(parser.parse_args(['demo']))
                self.assertIn('PASS: independent committed-content check', output.getvalue())
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    ctx.handler(parser.parse_args(['status']))
                lines = output.getvalue().splitlines()
                self.assertEqual(lines[0], 'Operator-provided supervisor sample receipt (not independently verified):')
                self.assertEqual(len(lines), 2)
                self.assertEqual(json.loads(lines[1]), value)
                self.assertEqual(json.loads(receipt.read_text()), value)
                receipt.write_text('{"secret":"not for output"}')
                output = io.StringIO()
                with contextlib.redirect_stdout(output), self.assertRaises(SystemExit):
                    ctx.handler(parser.parse_args(['status']))
                self.assertNotIn('not for output', output.getvalue())

if __name__ == '__main__':
    unittest.main()
