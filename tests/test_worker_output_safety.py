import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
import os
import stat

from proctor.common import read_small
from proctor import supervisor


class WorkerOutputSafetyTests(unittest.TestCase):
    def test_read_rejects_oversized_file_instead_of_partial_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'worker.jsonl'
            path.write_bytes(b'12345')
            self.assertIsNone(read_small(path, 4))
            self.assertEqual(read_small(path, 5), '12345')
            self.assertIsNone(read_small(path.parent / 'missing', 5))

    def test_archive_regular_and_missing_inputs_replace_stale_destinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / 'out'
            art = root / 'art'
            out.mkdir()
            art.mkdir()
            (out / 'worker.jsonl').write_text('{"type":"result","result":"ok"}\n')
            (out / 'checkpoint.log').write_text('checkpoint')
            (art / 'worker-r1.stderr').write_text('stale')
            collected = supervisor.collect_worker_output(out, art, 1, 1)
            self.assertEqual(collected['worker.jsonl'], 'collected')
            self.assertEqual(collected['worker.stderr'], 'missing')
            self.assertFalse((art / 'worker-r1.stderr').exists())
            self.assertEqual((art / 'worker-r1-a1.checkpoint.log').read_text(), 'checkpoint')
            self.assertEqual((art / 'worker-r1.jsonl').read_text(), (out / 'worker.jsonl').read_text())
            self.assertEqual(stat.S_IMODE((art / 'worker-r1.jsonl').stat().st_mode), 0o660)

    def test_unreadable_input_is_not_success_and_stale_file_is_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, art = Path(tmp) / 'out', Path(tmp) / 'art'
            out.mkdir(); art.mkdir()
            (art / 'worker-r1.jsonl').write_text('stale')
            with patch.object(supervisor, 'read_regular_bytes', side_effect=PermissionError('denied')):
                states = supervisor.collect_worker_output(out, art, 1, 1)
            self.assertEqual(states['worker.jsonl'], 'unreadable')
            self.assertFalse((art / 'worker-r1.jsonl').exists())

    def test_metadata_policy_and_actual_read_limit(self):
        from proctor import common
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'input'
            path.write_bytes(b'abcde')
            real_fstat = os.fstat
            real_read = os.read
            info = path.stat()
            def fake_stat(fd):
                s = real_fstat(fd)
                if s.st_ino == info.st_ino:
                    return SimpleNamespace(st_mode=stat.S_IFREG, st_nlink=2, st_size=5,
                                           st_mtime_ns=s.st_mtime_ns, st_ctime_ns=s.st_ctime_ns)
                return s
            with patch.object(common.os, 'fstat', side_effect=fake_stat):
                self.assertIsNone(read_small(path, 10))
            reads = []
            def count_read(fd, n):
                reads.append(n)
                return real_read(fd, n)
            with patch.object(common.os, 'read', side_effect=count_read):
                self.assertEqual(common.read_regular_bytes(path, 3, tail=True), b'cde')
            self.assertLessEqual(sum(reads), 3)

    def test_invalid_report_and_missing_log_clear_only_current_round(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out, art = root / 'out', root / 'art'
            out.mkdir(); art.mkdir()
            (art / 'worker-r2.jsonl').write_text('stale')
            (art / 'worker-r2.report.json').write_text('stale')
            (art / 'worker-r1.jsonl').write_text('prior')
            (out / 'report.json').write_text('not json')
            states = supervisor.collect_worker_output(out, art, 2, 2)
            self.assertEqual(states['report.json'], 'invalid')
            self.assertEqual(states['worker.jsonl'], 'missing')
            self.assertFalse((art / 'worker-r2.jsonl').exists())
            self.assertFalse((art / 'worker-r2.report.json').exists())
            self.assertEqual((art / 'worker-r1.jsonl').read_text(), 'prior')

    def test_after_worker_mock_uses_snapshot_and_records_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / 'out' / 'worker-r1'
            out.mkdir(parents=True)
            (out / 'worker.jsonl').write_text('{"type":"result","result":"ok"}\n')
            (out / 'report.json').write_text('{"status":"done"}')
            job = {'id': 'j', 'round': 1, 'harness': 'mock', 'current_attempt': 1, 'attempt_seq': 1}
            s = object.__new__(supervisor.Supervisor)
            s.jdir = lambda _: root
            s.mkdir = lambda p: (p.mkdir(exist_ok=True) or p)
            s.conn = Mock()
            s.conn.execute.return_value.fetchone.return_value = None
            s.set_meta = Mock()
            s.ev = Mock()
            s.export = Mock(side_effect=RuntimeError('stop after collection'))
            with patch.object(supervisor.db, 'job', return_value=job):
                with self.assertRaisesRegex(RuntimeError, 'stop after collection'):
                    s.after_worker(job, {}, 0)
            data = s.set_meta.call_args.kwargs
            self.assertEqual(data['worker']['result'], 'ok')
            self.assertEqual(data['report']['status'], 'done')
            self.assertEqual(data['worker_output']['worker.stderr'], 'missing')
            self.assertEqual(data['worker_output']['worker.jsonl'], 'collected')

    def test_invalid_event_removes_diagnostic_and_marks_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / 'out' / 'worker-r1'
            out.mkdir(parents=True)
            (out / 'worker.jsonl').write_text('42\n')
            job = {'id': 'j', 'round': 1, 'harness': 'mock', 'current_attempt': 1, 'attempt_seq': 1}
            s = object.__new__(supervisor.Supervisor)
            s.jdir = lambda _: root
            s.mkdir = lambda p: (p.mkdir(exist_ok=True) or p)
            s.conn = Mock()
            s.conn.execute.return_value.fetchone.return_value = None
            s.set_meta = Mock(); s.ev = Mock()
            s.export = Mock(side_effect=RuntimeError('stop after collection'))
            with patch.object(supervisor.db, 'job', return_value=job):
                with self.assertRaisesRegex(RuntimeError, 'stop after collection'):
                    s.after_worker(job, {}, 0)
            self.assertEqual(s.set_meta.call_args.kwargs['worker_output']['worker.jsonl'], 'invalid')
            self.assertFalse((root / 'artifacts' / 'worker-r1.jsonl').exists())
