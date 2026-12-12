import os
import importlib.util
import tempfile
import subprocess
import sys
import unittest
from unittest import mock
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'examples' / 'dependency_reuse.py'


class DependencyReuseTests(unittest.TestCase):
    def test_worker_rejects_unsealed_fd_without_modifying_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'payload'
            original = b'ordinary file must remain unchanged'
            path.write_bytes(original)
            import hashlib
            fd = os.open(path, os.O_RDWR)
            try:
                result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--worker', str(fd),
                                         str(root), hashlib.sha256(original).hexdigest()],
                                        pass_fds=(fd,), capture_output=True)
            finally:
                os.close(fd)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(path.read_bytes(), original)

    def test_wrong_sealed_fixture_is_rejected(self):
        spec = importlib.util.spec_from_file_location('reuse', SCRIPT)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        data = b'X' * len(mod.fixture_bytes())
        key = mod.cache_key(b'lock', 'platform', 'toolchain')
        manifest = {'key': key, 'size': len(data), 'sha256': mod.digest(data)}
        fd = mod.sealed_payload(data, manifest, key)
        self.addCleanup(os.close, fd)
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--worker',
                                     str(fd), tmp, manifest['sha256']],
                                    pass_fds=(fd,), capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(os.pread(fd, len(data), 0), data)

    def test_timeout_kills_and_reaps_both_children(self):
        spec = importlib.util.spec_from_file_location('reuse', SCRIPT)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        original = subprocess.Popen
        children, directories = [], []
        def spawn(*args, **kwargs):
            directories.append(kwargs['cwd'])
            child = original([sys.executable, '-c', 'import time; time.sleep(60)'])
            communicate = child.communicate
            def timed_communicate(*args, **kwargs):
                if kwargs.get('timeout'):
                    raise subprocess.TimeoutExpired(child.args, kwargs['timeout'])
                return communicate(*args, **kwargs)
            child.communicate = timed_communicate
            children.append(child)
            return child
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(mod.subprocess, 'Popen', side_effect=spawn):
            try:
                with self.assertRaises(subprocess.TimeoutExpired):
                    mod.run_workers(0, Path(tmp), 'unused')
                self.assertEqual(len(children), 2)
                self.assertNotEqual(directories[0], directories[1])
                self.assertTrue(all(child.poll() is not None for child in children))
            finally:
                for child in children:
                    if child.poll() is None:
                        child.kill()
                        child.wait()

    def test_cache_rejects_hardlinked_and_oversized_entries(self):
        spec = importlib.util.spec_from_file_location('reuse', SCRIPT)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = mod.fixture_bytes()
            fixture = root / 'fixture'
            fixture.write_bytes(payload)
            key = mod.cache_key(b'lock', 'platform', 'toolchain')
            manifest = {'key': key, 'size': len(payload), 'sha256': mod.digest(payload)}
            cache = root / 'cache'
            cache.mkdir()
            os.link(fixture, cache / key)
            with self.assertRaises(ValueError):
                mod.obtain(cache, fixture, manifest, key)
            (cache / key).unlink()
            (cache / key).write_bytes(payload + b'oversized')
            with self.assertRaises(ValueError):
                mod.obtain(cache, fixture, manifest, key)

    def test_partial_spawn_terminates_and_reaps_first_child(self):
        spec = importlib.util.spec_from_file_location('reuse', SCRIPT)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        original = subprocess.Popen
        children = []
        def spawn(*args, **kwargs):
            if children:
                raise OSError('synthetic spawn failure')
            child = original([sys.executable, '-c', 'import time; time.sleep(60)'])
            children.append(child)
            return child
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(mod.subprocess, 'Popen', side_effect=spawn):
            with self.assertRaises(OSError):
                mod.run_workers(0, Path(tmp), 'unused')
            try:
                self.assertIsNotNone(children[0].poll())
            finally:
                if children[0].poll() is None:
                    children[0].kill()
                    children[0].wait()

    def test_cache_symlink_is_rejected_even_if_target_matches(self):
        spec = importlib.util.spec_from_file_location('dependency_reuse', SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = module.fixture_bytes()
            fixture = root / 'fixture'
            fixture.write_bytes(payload)
            key = module.cache_key(b'lock', 'platform', 'toolchain')
            manifest = {'key': key, 'size': len(payload), 'sha256': module.digest(payload)}
            cache = root / 'cache'
            cache.mkdir()
            (cache / key).symlink_to(fixture)
            with self.assertRaises(ValueError):
                module.obtain(cache, fixture, manifest, key)

    def test_authentication_and_invalidation(self):
        spec = importlib.util.spec_from_file_location('dependency_reuse', SCRIPT)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        payload = mod.fixture_bytes()
        key = mod.cache_key(b'lock', 'platform', 'toolchain')
        manifest = {'key': key, 'size': len(payload), 'sha256': mod.digest(payload)}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / 'fixture'
            fixture.write_bytes(payload)
            path, hit = mod.obtain(root / 'cache', fixture, manifest, key)
            self.assertFalse(hit)
            self.assertTrue(mod.obtain(root / 'cache', fixture, manifest, key)[1])
            for bad in (b'X' + payload[1:], payload[:-1], payload + b'X'):
                path.write_bytes(bad)
                with self.assertRaises(ValueError):
                    mod.obtain(root / 'cache', fixture, manifest, key)
            path.write_bytes(payload)
            with self.assertRaises(ValueError):
                mod.obtain(root / 'cache', fixture, manifest, 'not-the-key')
            keys = [mod.cache_key(b'other', 'platform', 'toolchain'),
                    mod.cache_key(b'lock', 'other', 'toolchain'),
                    mod.cache_key(b'lock', 'platform', 'other')]
            self.assertEqual(len(set(keys + [key])), 4)
            for changed in keys:
                changed_manifest = dict(manifest, key=changed)
                changed_path, hit = mod.obtain(root / 'cache', fixture, changed_manifest, changed)
                self.assertFalse(hit)
                self.assertEqual(changed_path.read_bytes(), payload)

    def test_workers_share_seals_but_not_private_files(self):
        spec = importlib.util.spec_from_file_location('dependency_reuse', SCRIPT)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        payload = mod.fixture_bytes()
        key = mod.cache_key(b'lock', 'platform', 'toolchain')
        manifest = {'key': key, 'size': len(payload), 'sha256': mod.digest(payload)}
        fd = mod.sealed_payload(payload, manifest, key)
        self.addCleanup(os.close, fd)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            results = mod.run_workers(fd, root, manifest['sha256'])
            self.assertEqual(len({item['pid'] for item in results}), 2)
            self.assertEqual([item['rejected'] for item in results], [3, 3])
            one, two = root / 'worker-1', root / 'worker-2'
            self.assertIn('fixture-result=42', (one / 'output/result').read_text())
            self.assertEqual((one / 'output/result').read_bytes(),
                             (two / 'output/result').read_bytes())
            (one / 'cache/worker-state').write_text('changed by worker one')
            self.assertEqual((two / 'cache/worker-state').read_text(), 'private cache\n')
            self.assertNotEqual((one / 'cache/worker-state').stat().st_ino,
                                (two / 'cache/worker-state').stat().st_ino)

    def test_offline_demo_executes_two_workers(self):
        result = subprocess.run([sys.executable, '-B', str(SCRIPT)], text=True,
                                capture_output=True, env=os.environ.copy())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('workers: 2', result.stdout)
        self.assertIn('sealed writes rejected: 2', result.stdout)
        self.assertIn('tamper and wrong key: rejected', result.stdout)
        self.assertIn('lock, platform, toolchain changes: 3 rebuilds', result.stdout)


if __name__ == '__main__':
    unittest.main()
