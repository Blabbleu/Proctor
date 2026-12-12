"""The serial admission hook preserves existing queue semantics."""
import json
import sqlite3
import unittest
from unittest.mock import Mock

from proctor import db
from proctor.supervisor import Supervisor


class SerialAdmissionHookTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.addCleanup(self.conn.close)
        self.sup = Supervisor.__new__(Supervisor)
        self.sup.conn = self.conn
        self.sup.start_job = Mock()
        self.sup.step_waiting = Mock()
        self.sup.guard = Mock(side_effect=lambda job, fn: fn(job))
        from proctor.common import TERMINAL
        self.pending = "cancel_requested=1 AND state NOT IN (%s)" % ','.join('?' * len(TERMINAL))

    def add(self, jid, state='queued', cancel=0, created=1):
        self.conn.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,created_at,cancel_requested,meta) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                          (jid, 'sample', 'title', 'goal', '[]', 'mock', 'mock', state, created, cancel, json.dumps({})))

    def test_serial_starts_only_first_queued_job(self):
        self.add('j-one')
        self.add('j-two', created=2)
        self.sup.admit_jobs([], self.pending)
        self.sup.start_job.assert_called_once()
        self.assertEqual(self.sup.start_job.call_args.args[0]['id'], 'j-one')

    def test_existing_active_or_pending_cancellation_blocks_admission(self):
        self.add('j-one')
        self.sup.admit_jobs([object()], self.pending)
        self.sup.start_job.assert_not_called()
        self.add('j-cancel', state='preparing', cancel=1)
        self.sup.admit_jobs([], self.pending)
        self.sup.start_job.assert_not_called()
