import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


class JoinTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / 'fixture.git'
        self.git('init', '--bare', str(self.repo), outside=True)
        self.repo.chmod(0o700)
        self.base = self.commit({'a': 'a', 'b': 'b'})
        self.left = self.commit({'a': 'left', 'b': 'b'}, self.base)
        self.right = self.commit({'a': 'a', 'b': 'right'}, self.base)
        self.git('update-ref', 'refs/heads/left', self.left)
        self.git('update-ref', 'refs/heads/right', self.right)

    def git(self, *args, input=None, outside=False):
        command = ['git'] + ([] if outside else ['--git-dir', str(self.repo)]) + list(args)
        env = dict(os.environ, GIT_AUTHOR_NAME='Fixture', GIT_AUTHOR_EMAIL='fixture@example.invalid', GIT_COMMITTER_NAME='Fixture', GIT_COMMITTER_EMAIL='fixture@example.invalid')
        return subprocess.run(command, input=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, check=True).stdout.decode().strip()

    def commit(self, files, parent=None):
        entries = []
        for path, content in sorted(files.items()):
            oid = self.git('hash-object', '-w', '--stdin', input=content.encode())
            entries.append(f'100644 blob {oid}\t{path}\n')
        tree = self.git('mktree', input=''.join(entries).encode())
        args = ['commit-tree', tree] + (['-p', parent] if parent else [])
        return self.git(*args, input=b'fixture\n')

    def invoke(self, *extra):
        return subprocess.run(['/usr/bin/python3', '-B', '-m', 'proctor.lab_join', '--repo', str(self.repo), '--base', self.base, '--left-ref', 'refs/heads/left', '--left', self.left, '--left-path', 'a', '--right-ref', 'refs/heads/right', '--right', self.right, '--right-path', 'b', '--lab-ref', 'refs/proctor/lab/demo', *extra], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def test_join_replays_without_moving_source_refs(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data['parents'], [self.left, self.right])
        self.assertEqual(data['changed_paths'], {'left': ['a'], 'right': ['b']})
        self.assertFalse(data['landing_allowed'])
        self.assertEqual(self.git('rev-parse', 'refs/heads/left'), self.left)
        self.assertEqual(self.git('rev-parse', 'refs/heads/right'), self.right)
        self.assertEqual(json.loads(self.invoke().stdout)['commit'], data['commit'])
        self.assertEqual(self.git('show', '-s', '--format=%P', data['commit']).split(), [self.left, self.right])
    def test_rejects_changed_mode(self):
        blob_a = self.git('hash-object', '-w', '--stdin', input=b'left')
        blob_b = self.git('hash-object', '-w', '--stdin', input=b'b')
        tree = self.git('mktree', input=f'100755 blob {blob_a}\ta\n100644 blob {blob_b}\tb\n'.encode())
        commit = self.git('commit-tree', tree, '-p', self.base, input=b'mode\n')
        self.git('update-ref', 'refs/heads/left', commit)
        result = self.invoke('--left', commit)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('mode', result.stderr)

    def test_rejects_deletion(self):
        commit = self.commit({'b': 'b'}, self.base)
        self.git('update-ref', 'refs/heads/left', commit)
        result = self.invoke('--left', commit)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('deletion', result.stderr)

    def test_rejects_lab_ref_as_head_symbolic_target(self):
        self.git('symbolic-ref', 'HEAD', 'refs/proctor/lab/demo')
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('HEAD', result.stderr)
        self.assertEqual(self.git('symbolic-ref', 'HEAD'), 'refs/proctor/lab/demo')
        self.assertFalse((self.repo / 'refs/proctor/lab/demo').exists())

    def test_rejects_lab_ref_in_head_symbolic_chain(self):
        self.git('symbolic-ref', 'refs/heads/alias', 'refs/proctor/lab/demo')
        self.git('symbolic-ref', 'HEAD', 'refs/heads/alias')
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('HEAD', result.stderr)
        self.assertFalse((self.repo / 'refs/proctor/lab/demo').exists())

    def test_allows_normal_default_branch_as_input(self):
        self.git('symbolic-ref', 'HEAD', 'refs/heads/left')
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git('symbolic-ref', 'HEAD'), 'refs/heads/left')
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.left)

    def test_rejects_malformed_config(self):
        with (self.repo / 'config').open('a') as config:
            config.write('\n[broken\n')
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertFalse((self.repo / 'refs/proctor/lab/demo').exists())

    def test_rejects_group_or_other_writable_storage(self):
        for path in (self.repo / 'config', self.repo / 'objects'):
            for bit in (0o020, 0o002):
                with self.subTest(path=path, bit=bit):
                    mode = path.stat().st_mode
                    path.chmod(mode | bit)
                    try:
                        result = self.invoke()
                        self.assertNotEqual(result.returncode, 0, result.stdout)
                    finally:
                        path.chmod(mode)

    def test_walk_error_fails_closed(self):
        from unittest.mock import patch
        from proctor.lab_join import join
        def failing_walk(_repo, *, followlinks, onerror=None):
            if onerror is not None:
                onerror(PermissionError('walk denied'))
            return iter(())
        with patch('proctor.lab_join.os.walk', failing_walk):
            with self.assertRaises((ValueError, OSError)):
                join(str(self.repo), self.base, 'refs/heads/left', self.left, ['a'],
                     'refs/heads/right', self.right, ['b'], 'refs/proctor/lab/demo')
        self.assertFalse((self.repo / 'refs/proctor/lab/demo').exists())

    def test_rejects_invalid_inputs_and_mismatched_existing_ref(self):
        for args in [('--left', self.left[:12]), ('--left', self.right),
                     ('--left-path', 'b'), ('--left-path', '../bad'),
                     ('--right-ref', 'refs/heads/left'), ('--lab-ref', 'refs/heads/other')]:
            with self.subTest(args=args):
                self.assertNotEqual(self.invoke(*args).returncode, 0)
        self.git('update-ref', 'refs/proctor/lab/demo', self.base)
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertEqual(self.git('rev-parse', 'refs/proctor/lab/demo'), self.base)

    def test_rejects_empty_scope_violation_and_wrong_parent(self):
        for commit in [self.commit({'a': 'a', 'b': 'b'}, self.base),
                       self.commit({'a': 'changed', 'b': 'changed'}, self.base),
                       self.commit({'a': 'changed', 'b': 'b'}, self.left)]:
            self.git('update-ref', 'refs/heads/left', commit)
            self.assertNotEqual(self.invoke('--left', commit).returncode, 0)

    def test_rejects_links_in_commit_and_repo(self):
        blob = self.git('hash-object', '-w', '--stdin', input=b'target')
        tree = self.git('mktree', input=f'120000 blob {blob}\ta\n100644 blob {blob}\tb\n'.encode())
        commit = self.git('commit-tree', tree, '-p', self.base, input=b'link\n')
        self.git('update-ref', 'refs/heads/left', commit)
        self.assertNotEqual(self.invoke('--left', commit).returncode, 0)
        self.git('update-ref', 'refs/heads/left', self.left)
        (self.repo / 'link').symlink_to('config')
        self.assertNotEqual(self.invoke().returncode, 0)

    def test_rejects_unscoped_link_in_base(self):
        blob = self.git('hash-object', '-w', '--stdin', input=b'target')
        tree = self.git('mktree', input=f'100644 blob {blob}\ta\n100644 blob {blob}\tb\n120000 blob {blob}\tz\n'.encode())
        base = self.git('commit-tree', tree, input=b'base\n')
        left = self.git('commit-tree', tree, '-p', base, input=b'left\n')
        right = self.git('commit-tree', tree, '-p', base, input=b'right\n')
        self.git('update-ref', 'refs/heads/left', left)
        self.git('update-ref', 'refs/heads/right', right)
        result = self.invoke('--base', base, '--left', left, '--right', right)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('unsafe tree', result.stderr)


if __name__ == '__main__':
    unittest.main()
