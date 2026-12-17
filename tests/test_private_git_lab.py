"""Offline-only private Git primitive; no scheduler or Docker access."""
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest

from proctor import private_git_lab as lab


def git(path, *args):
    return subprocess.check_output(['git', '-C', str(path), *args], text=True).strip()


class PrivateGitLabTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        git(self.source, 'init', '-q', '-b', 'main')
        git(self.source, 'config', 'user.name', 'Test')
        git(self.source, 'config', 'user.email', 'test@example.invalid')
        (self.source / 'file').write_text('original')
        git(self.source, 'add', 'file')
        git(self.source, 'commit', '-qm', 'base')
        self.base = git(self.source, 'rev-parse', 'HEAD')
        self.bundle = self.root / 'source.bundle'
        git(self.source, 'bundle', 'create', str(self.bundle), 'refs/heads/main')
        self.stores = self.root / 'stores'
        self.stores.mkdir(mode=0o700)
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.db.close)
        lab.init_ledger(self.db)
        self.identity = {'job': 'j-one', 'project': 'project', 'source': str(self.source),
                         'base': self.base, 'branch': 'main'}

    def materialize(self):
        return lab.import_bundle(self.db, self.stores, self.bundle, self.identity)

    def test_hosted_import_is_readable_by_service_group_under_restrictive_umask(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'examples'))
        import hosted_jobfill_pair as hosted
        old = os.umask(0o077)
        try:
            importer = getattr(hosted, '_hosted_import_bundle', lab.import_bundle)
            mirror = importer(self.db, self.stores, self.bundle, self.identity)
        finally:
            os.umask(old)
        self.assertEqual(mirror.parent.stat().st_mode & 0o077, 0)
        for current, dirs, files in os.walk(mirror):
            for path in [Path(current), *(Path(current) / name for name in files)]:
                mode = path.stat().st_mode
                self.assertTrue(mode & 0o040, str(path))
                if path.is_dir():
                    self.assertTrue(mode & 0o010, str(path))
                else:
                    self.assertFalse(mode & 0o020, str(path))

    def test_hosted_mirror_preflight_rejects_unsafe_entries_without_mutation(self):
        import sys
        from unittest import mock
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'examples'))
        import hosted_jobfill_pair as hosted
        mirror = hosted._hosted_import_bundle(self.db, self.stores, self.bundle, self.identity)
        preflight = getattr(hosted, '_hosted_mirror_preflight', lambda path: None)
        preflight(mirror)
        victim = mirror / 'HEAD'
        victim.chmod(0o600)
        before = victim.stat().st_mode
        with self.assertRaises(ValueError):
            preflight(mirror)
        self.assertEqual(victim.stat().st_mode, before)
        victim.chmod(0o640)
        for kind in ('symlink', 'fifo', 'gid', 'uid'):
            with self.subTest(kind=kind):
                path = mirror / 'unsafe'
                if kind == 'symlink':
                    path.symlink_to(victim)
                elif kind == 'fifo':
                    os.mkfifo(path)
                with mock.patch.object(hosted.os, 'getegid', return_value=os.getegid() + 1 if kind == 'gid' else os.getegid()), \
                     mock.patch.object(hosted.os, 'geteuid', return_value=os.geteuid() + 1 if kind == 'uid' else os.geteuid()):
                    with self.assertRaises(ValueError):
                        preflight(mirror)
                if kind in ('symlink', 'fifo'):
                    path.unlink()

    def test_hosted_mount_input_rejects_unsafe_file_and_accepts_read_only_control(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'examples'))
        import hosted_jobfill_pair as hosted
        mirror = hosted._hosted_import_bundle(self.db, self.stores, self.bundle, self.identity)
        directory = self.root / 'input'
        directory.mkdir(mode=0o750)
        directory.chmod(0o750)
        f = directory / 'checks.json'
        f.write_text('{}')
        f.chmod(0o640)
        args = ['create', '-v', str(mirror)+':/mirror:ro', '-v', str(directory)+':/job/in:ro']
        hosted._hosted_check_mounts(args, 'checks')
        f.chmod(0o660)
        with self.assertRaises(ValueError):
            hosted._hosted_check_mounts(args, 'checks')
        self.assertEqual(f.stat().st_mode & 0o777, 0o660)
        f.unlink()
        f.symlink_to(mirror / 'HEAD')
        with self.assertRaises(ValueError):
            hosted._hosted_check_mounts(args, 'checks')
        self.assertTrue(f.is_symlink())

    def test_import_and_reopen_exact_store(self):
        path = self.materialize()
        self.assertEqual(lab.resolve(self.db, self.stores, self.identity), path)
        self.assertEqual(git(path, 'rev-parse', 'refs/remotes/source/main'), self.base)
        with self.assertRaises(lab.PrivateGitError):
            self.materialize()

    def test_changed_identity_and_absent_records_hold(self):
        self.materialize()
        for key, value in [('job', 'j-two'), ('project', 'other'), ('source', '/other'),
                           ('base', '0' * 40), ('branch', 'other')]:
            with self.subTest(key=key):
                identity = dict(self.identity, **{key: value})
                with self.assertRaises(lab.PrivateGitError):
                    lab.resolve(self.db, self.stores, identity)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute('DELETE FROM private_git_stores')

    def test_marker_and_git_store_replacement_hold(self):
        path = self.materialize()
        marker = path.parent / 'owner.json'
        marker.write_text('{}')
        with self.assertRaises(lab.PrivateGitError):
            lab.resolve(self.db, self.stores, self.identity)

    def test_links_and_alternates_hold(self):
        path = self.materialize()
        (path / 'objects/info/alternates').write_text('/elsewhere\n')
        with self.assertRaises(lab.PrivateGitError):
            lab.resolve(self.db, self.stores, self.identity)
        (path / 'objects/info/alternates').unlink()
        (path / 'linked').symlink_to('HEAD')
        with self.assertRaises(lab.PrivateGitError):
            lab.resolve(self.db, self.stores, self.identity)

    def test_replaced_store_and_moved_ref_hold(self):
        path = self.materialize()
        git(path, 'update-ref', '-d', 'refs/remotes/source/main')
        with self.assertRaises(lab.PrivateGitError):
            lab.resolve(self.db, self.stores, self.identity)
        path.rename(path.parent / 'old.git')
        path.mkdir()
        with self.assertRaises(lab.PrivateGitError):
            lab.resolve(self.db, self.stores, self.identity)

    def test_interrupted_import_is_not_retried(self):
        with self.assertRaises(lab.PrivateGitError):
            lab.import_bundle(self.db, self.stores, self.bundle, dict(self.identity, base='0' * 40))
        with self.assertRaises(lab.PrivateGitError):
            self.materialize()
        with self.assertRaises(lab.PrivateGitError):
            lab.resolve(self.db, self.stores, self.identity)

    def test_head_mismatch_and_symlinked_bundle_rejected(self):
        bad = dict(self.identity, base='0' * 40)
        with self.assertRaises(lab.PrivateGitError):
            lab.import_bundle(self.db, self.stores, self.bundle, bad)
        link = self.root / 'linked.bundle'
        link.symlink_to(self.bundle)
        with self.assertRaises(lab.PrivateGitError):
            lab.import_bundle(self.db, self.stores, link, dict(self.identity, job='j-two'))
