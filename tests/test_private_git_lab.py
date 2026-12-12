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
