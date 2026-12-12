"""Storage gates exercised through the actual update implementation."""
import os
import unittest
from unittest.mock import Mock, patch

import test_project_update
from proctor import project_update as update
from proctor.release import release_id


class UpgradeSpace(unittest.TestCase):
    setUp = test_project_update.Update.setUp

    def test_insufficient_space_defers_before_admission_or_stop(self):
        old, new = release_id(self.current), release_id(self.next)
        services = Mock()
        stats = os.statvfs(self.root)
        no_space = list(stats)
        no_space[4] = 0  # f_bavail
        with patch('os.statvfs', return_value=os.statvfs_result(no_space)):
            with self.assertRaisesRegex(ValueError, 'storage'):
                update.activate(self.current, self.next, self.etc, self.state,
                                old, new, self.root/'backups', services)
        self.assertEqual(release_id(self.current), old)
        services.stop.assert_not_called()
        self.assertFalse(self.conn.execute("select name from sqlite_master where type='trigger'").fetchall())
        self.assertFalse((self.root/'backups').exists())

    def test_recheck_after_staging_defers_without_fencing(self):
        old, new = release_id(self.current), release_id(self.next)
        services = Mock()
        real_statvfs = os.statvfs
        def falling_space(path):
            result = list(real_statvfs(path))
            if list(self.current.parent.glob('.release-*')):
                result[4] = 0
            return os.statvfs_result(result)
        with patch('os.statvfs', side_effect=falling_space):
            with self.assertRaisesRegex(ValueError, 'storage'):
                update.activate(self.current, self.next, self.etc, self.state,
                                old, new, self.root/'backups', services)
        self.assertEqual(release_id(self.current), old)
        services.stop.assert_not_called()
        self.assertFalse(self.conn.execute("select name from sqlite_master where type='trigger'").fetchall())

    def test_plan_is_read_only_and_groups_shared_space(self):
        def contents():
            return {str(p.relative_to(self.root)): (p.stat().st_size, p.read_bytes())
                    for p in self.root.rglob('*') if p.is_file() and not p.name.endswith('-shm')}
        before = contents()
        result = update.plan(self.current, self.next, self.etc, self.state,
                             release_id(self.next), self.root/'backups')
        self.assertEqual(result['status'], 'compatible')
        self.assertEqual(before, contents())
        storage = result['storage']
        self.assertEqual(len(storage['filesystems']), 1)
        group = storage['filesystems'][0]
        self.assertEqual(len(group['paths']), 3)
        self.assertGreater(group['needed'], 2*(storage['ledger_bytes'] + storage['wal_bytes']))
        self.assertGreaterEqual(group['reserve'], 64*1024*1024)
        self.assertGreater(storage['wal_bytes'], 0)

    def test_unknown_filesystem_identity_never_counts_free_space_twice(self):
        from types import SimpleNamespace
        backup = self.root/'backups'
        backup.mkdir()
        real = os.statvfs
        def probe(path):
            fs = real(path)
            return SimpleNamespace(f_frsize=fs.f_frsize, f_blocks=fs.f_blocks, f_files=fs.f_files,
                                   f_bavail=fs.f_bavail, f_favail=fs.f_favail,
                                   f_fsid=None if path == backup else fs.f_fsid)
        with patch('os.statvfs', side_effect=probe):
            report = update.storage_preflight(self.current, self.next, self.etc, self.state, backup)
        self.assertEqual(len(report['filesystems']), 1)

    def test_same_filesystem_id_is_not_double_counted_across_devices(self):
        backup = self.root/'backups'
        backup.mkdir()
        real_stat = type(self.root).stat
        def other_device(path, *args, **kwargs):
            result = real_stat(path, *args, **kwargs)
            if path == backup:
                values = list(result)
                values[2] = result.st_dev + 123456
                return os.stat_result(values)
            return result
        with patch.object(type(self.root), 'stat', other_device):
            report = update.storage_preflight(self.current, self.next, self.etc, self.state, backup)
        self.assertEqual(len(report['filesystems']), 1)

    def test_recovery_copy_is_reserved_on_backup_filesystem(self):
        # Separated mounts must each budget their own costs; use fake device IDs
        # while preserving real read-only files and capacities.
        real_stat = type(self.root).stat
        backup = self.root/'backups'
        backup.mkdir()
        def separated(path, *args, **kwargs):
            result = real_stat(path, *args, **kwargs)
            if path == backup:
                values = list(result)
                values[2] = result.st_dev + 123456
                return os.stat_result(values)
            return result
        from types import SimpleNamespace
        real_statvfs = os.statvfs
        def separated_fs(path):
            fs = real_statvfs(path)
            return SimpleNamespace(f_frsize=fs.f_frsize, f_blocks=fs.f_blocks, f_files=fs.f_files,
                                   f_bavail=fs.f_bavail, f_favail=fs.f_favail,
                                   f_fsid=fs.f_fsid + (1 if path == backup else 0))
        with patch.object(type(self.root), 'stat', separated), patch('os.statvfs', side_effect=separated_fs):
            report = update.storage_preflight(self.current, self.next, self.etc, self.state, backup)
        self.assertTrue(report['sufficient'])
        group = next(g for g in report['filesystems'] if str(backup) in g['paths'])
        self.assertGreaterEqual(group['needed'], 2*(report['ledger_bytes'] + report['wal_bytes']) + report['archive_bytes'] + 2*1024*1024)

    def test_late_capacity_failure_has_distinct_deferred_error(self):
        old, new = release_id(self.current), release_id(self.next)
        real_statvfs = os.statvfs
        def falling(path):
            result = list(real_statvfs(path))
            if list(self.current.parent.glob('.release-*')):
                result[4] = 0
            return os.statvfs_result(result)
        with patch('os.statvfs', side_effect=falling):
            with self.assertRaises(ValueError) as caught:
                update.activate(self.current, self.next, self.etc, self.state,
                                old, new, self.root/'backups', Mock())
        self.assertEqual(type(caught.exception).__name__, 'StorageDeferred')

    def test_storage_loss_during_backup_restores_cli_before_stop(self):
        old, new = release_id(self.current), release_id(self.next)
        services = Mock()
        real_backup, real_statvfs = update.backup, os.statvfs
        backed_up = False
        def backup_then_fill(*args):
            nonlocal backed_up
            result = real_backup(*args)
            backed_up = True
            return result
        def falling_space(path):
            result = list(real_statvfs(path))
            if backed_up:
                result[4] = 0
            return os.statvfs_result(result)
        with patch.object(update, 'backup', side_effect=backup_then_fill), patch('os.statvfs', side_effect=falling_space):
            with self.assertRaisesRegex(ValueError, 'storage'):
                update.activate(self.current, self.next, self.etc, self.state,
                                old, new, self.root/'backups', services)
        self.assertEqual(release_id(self.current), old)
        services.stop.assert_not_called()
        self.assertFalse(self.conn.execute("select name from sqlite_master where type='trigger'").fetchall())

    def test_operator_check_entrypoint_reports_deferred_without_host_probes(self):
        import contextlib
        import io
        import json
        import runpy
        import sys
        script = test_project_update.ROOT/'scripts/update_runtime.py'
        main = runpy.run_path(str(script))['main']
        host = Mock(current=self.current, etc=self.etc, state=self.state)
        stats = list(os.statvfs(self.root))
        stats[4] = 0
        out = io.StringIO()
        args = [str(script), 'check', str(self.next), '--instance', 'proctor',
                '--to-id', release_id(self.next)]
        with patch.dict(main.__globals__, {'Systemd': Mock(return_value=host)}), \
             patch.object(sys, 'argv', args), patch('os.statvfs', return_value=os.statvfs_result(stats)), \
             contextlib.redirect_stdout(out):
            code = main()
        self.assertEqual(code, 75)
        self.assertEqual(json.loads(out.getvalue())['status'], 'deferred')
        host.idle.assert_not_called()

    def test_indirect_wal_is_unknown_capacity(self):
        wal = self.path.with_name(self.path.name + '-wal')
        wal.unlink()
        wal.symlink_to(self.path)
        report = update.storage_preflight(self.current, self.next, self.etc, self.state, self.root/'backups')
        self.assertFalse(report['sufficient'])
        wal.unlink()

    def test_unknown_and_inode_exhaustion_defer(self):
        for value in ('unknown', 'inodes'):
            with self.subTest(value=value):
                if value == 'unknown':
                    context = patch('os.statvfs', side_effect=OSError('unavailable'))
                else:
                    stats = list(os.statvfs(self.root))
                    stats[7] = 0  # f_favail
                    context = patch('os.statvfs', return_value=os.statvfs_result(stats))
                with context:
                    result = update.plan(self.current, self.next, self.etc, self.state,
                                         release_id(self.next), self.root/'backups')
                self.assertEqual(result['status'], 'deferred')
                self.assertFalse(result['storage']['sufficient'])
