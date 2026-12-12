#!/usr/bin/env python3
"""Offline Linux-only dependency reuse experiment; not a worker sandbox."""
import argparse
import fcntl
import hashlib
import json
import mmap
import os
from pathlib import Path
import platform
import stat
import struct
import subprocess
import sys
import tempfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def cache_key(lock, platform_id, toolchain):
    identity = {'lock_sha256': digest(lock), 'platform': platform_id,
                'toolchain': toolchain}
    return digest(json.dumps(identity, sort_keys=True, separators=(',', ':')).encode())


def fixture_bytes():
    # Data-only lookup table: 65,536 little-endian unsigned integers.
    return b''.join(struct.pack('<I', i * 2) for i in range(65536))


def authenticate(payload, manifest, requested_key):
    if (requested_key != manifest['key'] or len(payload) != manifest['size']
            or digest(payload) != manifest['sha256']):
        raise ValueError('dependency authentication failed')
    return payload


def read_cache(path, manifest):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise ValueError('invalid cache object') from exc
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or info.st_size != manifest['size']):
            raise ValueError('invalid cache object')
        payload = stream.read(manifest['size'])
        info = os.fstat(fd)
        if info.st_size != manifest['size'] or info.st_nlink != 1:
            raise ValueError('cache object changed')
    return payload


def obtain(cache, fixture, manifest, requested_key):
    if requested_key != manifest['key']:
        raise ValueError('incorrect cache key')
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / requested_key
    try:
        payload = read_cache(path, manifest)
    except FileNotFoundError:
        pass
    else:
        authenticate(payload, manifest, requested_key)
        return path, True
    with fixture.open('rb') as stream:
        if os.fstat(stream.fileno()).st_size != manifest['size']:
            raise ValueError('invalid fixture size')
        payload = stream.read(manifest['size'])
    authenticate(payload, manifest, requested_key)
    # Exclusive creation prevents accidentally replacing an existing cache object.
    with path.open('xb') as stream:
        stream.write(payload)
    return path, False


def sealed_payload(payload, manifest, key):
    authenticate(payload, manifest, key)
    fd = os.memfd_create('verified-dependency', os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    try:
        with os.fdopen(os.dup(fd), 'wb') as stream:
            stream.write(payload)
        seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, seals)
        os.lseek(fd, 0, os.SEEK_SET)
        return fd
    except BaseException:
        os.close(fd)
        raise


def worker(fd, private, expected):
    private = Path(private)
    trusted = fixture_bytes()
    required = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
    try:
        seals = fcntl.fcntl(fd, fcntl.F_GET_SEALS)
    except OSError as exc:
        raise ValueError('descriptor is not sealed') from exc
    if seals & required != required or os.fstat(fd).st_size != len(trusted):
        raise ValueError('descriptor does not have required seals or size')
    if expected != digest(trusted):
        raise ValueError('expected hash is not the fixed trusted fixture')
    data = os.pread(fd, len(trusted), 0)
    if digest(data) != digest(trusted):
        raise ValueError('worker received unexpected bytes')
    rejected = 0
    for attempt in (lambda: os.pwrite(fd, b'X', 0), lambda: os.ftruncate(fd, 0),
                    lambda: mmap.mmap(fd, 0, access=mmap.ACCESS_WRITE)):
        try:
            obj = attempt()
            if isinstance(obj, mmap.mmap):
                obj.close()
        except (PermissionError, OSError):
            rejected += 1
    if rejected != 3:
        raise RuntimeError('kernel did not reject all mutation attempts')
    result = struct.unpack_from('<I', data, 21 * 4)[0]
    if result != 42:
        raise RuntimeError('synthetic dependency returned unexpected result')
    (private / 'cache').mkdir()
    (private / 'output').mkdir()
    (private / 'cache' / 'worker-state').write_text('private cache\n')
    (private / 'output' / 'result').write_text('fixture-result=%d\nsha256=%s\n' % (result, digest(data)))
    print(json.dumps({'pid': os.getpid(), 'sha256': digest(data), 'rejected': rejected}))


def run_workers(fd, root, expected):
    processes = []
    root = root.resolve()
    try:
        for number in (1, 2):
            private = root / ('worker-%d' % number)
            private.mkdir(parents=True)
            processes.append(subprocess.Popen(
                [sys.executable, '-I', '-B', str(Path(__file__).resolve()), '--worker',
                 str(fd), str(private), expected], pass_fds=(fd,), text=True,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=private,
                env={'PATH': '/usr/bin:/bin', 'HOME': str(private), 'TMPDIR': str(private)}))
        results = []
        for process in processes:
            out, err = process.communicate(timeout=30)
            if process.returncode:
                raise RuntimeError('worker failed: ' + err)
            results.append(json.loads(out))
        if len({r['pid'] for r in results}) != 2:
            raise RuntimeError('workers not independent')
        return results
    finally:
        for process in processes:
            if process.poll() is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass  # The child exited between poll and kill.
        for process in processes:
            process.communicate()


def allocated(paths):
    return sum(path.stat().st_blocks * 512 for path in paths)


def demo(root):
    root = Path(root)
    lock = b'synthetic-dependency==1\n'
    platform_id = platform.system() + '/' + platform.machine()
    toolchain = sys.implementation.name + '/' + platform.python_version()
    key = cache_key(lock, platform_id, toolchain)
    payload = fixture_bytes()
    manifest = {'key': key, 'sha256': digest(payload), 'size': len(payload)}
    fixture = root / 'synthetic-dependency.fixture'
    fixture.write_bytes(payload)
    cold = [obtain(root / ('cold-%d' % i), fixture, manifest, key)[0] for i in (1, 2)]
    warm, built_hit = obtain(root / 'warm', fixture, manifest, key)
    _, hit = obtain(root / 'warm', fixture, manifest, key)
    if built_hit or not hit:
        raise RuntimeError('cache miss/hit sequence failed')
    cold_blocks, warm_blocks = allocated(cold), allocated([warm])
    # Exercise corruption and a mismatched key against the trusted manifest.
    warm.write_bytes(b'corrupted' + payload[9:])
    try:
        obtain(root / 'warm', fixture, manifest, key)
    except ValueError:
        pass
    else:
        raise RuntimeError('corrupt cache was accepted')
    try:
        obtain(root / 'warm', fixture, manifest, 'wrong-key')
    except ValueError:
        pass
    else:
        raise RuntimeError('incorrect key was accepted')
    warm.unlink()
    warm, was_hit = obtain(root / 'warm', fixture, manifest, key)
    if was_hit:
        raise RuntimeError('corrupt entry was not rebuilt')
    rebuilds = []
    for changed in ((lock + b'changed', platform_id, toolchain),
                    (lock, platform_id + '-changed', toolchain),
                    (lock, platform_id, toolchain + '-changed')):
        new_key = cache_key(*changed)
        changed_manifest = dict(manifest, key=new_key)
        rebuilt, was_hit = obtain(root / 'warm', fixture, changed_manifest, new_key)
        if was_hit or new_key == key:
            raise RuntimeError('identity change did not rebuild')
        rebuilds.append(rebuilt)
    if len(set(rebuilds)) != 3:
        raise RuntimeError('identity keys collided')
    fd = sealed_payload(read_cache(warm, manifest), manifest, key)
    # Workers receive no path to a writable shared dependency: remove the
    # fixture and all disk copies before spawning either worker.
    fixture.unlink()
    for path in cold + [warm] + rebuilds:
        path.unlink()
    try:
        results = run_workers(fd, root / 'workers', manifest['sha256'])
    finally:
        os.close(fd)
    print('workers: %d' % len(results))
    print('sealed writes rejected: %d' % sum(r['rejected'] == 3 for r in results))
    print('offline cache: miss then authenticated hit')
    print('tamper and wrong key: rejected')
    print('lock, platform, toolchain changes: 3 rebuilds')
    print('dependency allocated bytes: cold=%d warm=%d' % (cold_blocks, warm_blocks))
    print('sealed memfd is RAM-backed; disk counts exclude fixture, private caches and outputs')
    return {'cold': cold_blocks, 'warm': warm_blocks, 'results': results}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker', nargs=3, metavar=('FD', 'PRIVATE', 'HASH'))
    args = parser.parse_args()
    if args.worker:
        worker(int(args.worker[0]), args.worker[1], args.worker[2])
    else:
        with tempfile.TemporaryDirectory(prefix='dependency-reuse-') as root:
            demo(root)


if __name__ == '__main__':
    main()
