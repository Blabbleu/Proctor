"""Scope evidence is not authority to dispatch concurrent workers."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from proctor.sibling_scope import ScopeError, prove_literal_scopes


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()


class SiblingScopeProofTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        git(self.repo, 'init', '-q')
        git(self.repo, 'config', 'user.name', 'Test')
        git(self.repo, 'config', 'user.email', 'test@example.invalid')
        (self.repo / 'src').mkdir()
        (self.repo / 'src/a').write_text('a')
        (self.repo / 'src/b').write_text('b')
        self.commit()
        self.project = {'roles': {'a': {'paths': ['src/a']}, 'b': {'paths': ['src/b']}},
                        'roles_common': {'shared_paths': []}}

    def commit(self):
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-qm', 'fixture')
        self.base = git(self.repo, 'rev-parse', 'HEAD')

    def proof(self):
        return prove_literal_scopes(self.repo, self.base, self.project, 'a', 'b')

    def test_disjoint_existing_regular_files(self):
        self.assertEqual(self.proof(), (('src/a',), ('src/b',)))

    def test_reject_ambiguous_scopes(self):
        for value in ([], ['src/*'], ['src/../src/a'], ['src/missing'], ['src/b'],
                      ['src/a', 'src/a'], 'src/a', ['src/a/']):
            with self.subTest(value=value):
                self.project['roles']['a']['paths'] = value
                with self.assertRaises(ScopeError):
                    self.proof()

    def test_reject_shared_or_unpinned(self):
        self.project['roles_common']['shared_paths'] = ['x']
        with self.assertRaises(ScopeError):
            self.proof()
        self.project['roles_common']['shared_paths'] = []
        with self.assertRaises(ScopeError):
            prove_literal_scopes(self.repo, 'HEAD', self.project, 'a', 'b')

    def test_reject_case_alias_and_symlink(self):
        (self.repo / 'src/A').write_text('alias')
        self.commit()
        with self.assertRaises(ScopeError):
            self.proof()
        (self.repo / 'src/A').unlink()
        (self.repo / 'src/b').unlink()
        (self.repo / 'src/b').symlink_to('a')
        self.commit()
        with self.assertRaises(ScopeError):
            self.proof()
