import sqlite3
import unittest
from unittest import mock

import test_running_pair
from proctor import mock_handoff, supervisor


class HandoffTests(unittest.TestCase):
    make_runner = test_running_pair.RunningPairTests.make_runner

    def setUp(self):
        test_running_pair.RunningPairTests.setUp(self)
        self.digest = mock_handoff.stage(self.conn, self.proof, self.settings)
        self.runner.handoff_digest = self.digest

    def reopen(self):
        return mock_handoff.reopen(self.conn, self.digest, self.definition, self.project, self.base, self.settings)

    def test_consumption_rolls_back_with_failed_second_start(self):
        self.assertEqual(tuple(self.reopen()), self.ids)
        start = supervisor.Supervisor.start_job
        def fail_second(instance, job):
            return False if job['id'] == self.ids[1] else start(instance, job)
        with mock.patch.object(supervisor.Supervisor, 'start_job', fail_second):
            self.runner.tick()
        self.assertFalse(self.conn.execute('SELECT * FROM mock_pair_consumed').fetchall())
        self.assertFalse(self.conn.execute('SELECT * FROM requests').fetchall())
        self.runner.tick()
        self.assertEqual(self.conn.execute('SELECT digest FROM mock_pair_consumed').fetchone()[0], self.digest)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM requests').fetchone()[0], 2)
        with self.assertRaises(ValueError):
            self.reopen()
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute('DELETE FROM mock_pair_consumed')

    def test_no_downgrade_or_wrong_digest(self):
        for pin in (None, '0' * 64):
            self.runner.handoff_digest = pin
            self.runner.tick()
            self.assertFalse(self.conn.execute('SELECT * FROM requests').fetchall())

    def test_reopen_never_rolls_back_caller_transaction(self):
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            with self.assertRaises(ValueError):
                self.reopen()
            self.assertTrue(self.conn.in_transaction)
        finally:
            self.conn.rollback()

    def test_missing_handoff_blocks_bound_controller(self):
        self.conn.execute('DROP TABLE mock_pair_handoff')
        self.runner.tick()
        self.assertFalse(self.conn.execute('SELECT * FROM requests').fetchall())

    def test_stale_row_refused_after_reopen(self):
        self.reopen()
        self.conn.execute('UPDATE jobs SET created_at=created_at-1 WHERE id=?', (self.ids[0],))
        with self.assertRaises(ValueError):
            self.reopen()
        self.runner.tick()
        self.assertFalse(self.conn.execute('SELECT * FROM requests').fetchall())
