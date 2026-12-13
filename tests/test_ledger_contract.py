import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from proctor import db


class ContractTests(unittest.TestCase):
    def test_cancelled_pre_claim_history_does_not_pin_instance(self):
        from proctor.ledger_contract import inspect_ledger
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'ledger'
            with closing(sqlite3.connect(path)) as c, c:
                c.executescript(db.SCHEMA)
                c.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES ('j','p','t','g','[]','mock','cancelled',1)")
                c.execute("INSERT INTO attempts(id,job_id,seq,round,kind,started_at,ended_at,status) VALUES ('a','j',1,0,'initial',1,2,'lost')")
            self.assertFalse(any(inspect_ledger(path, db.SCHEMA)['busy'].values()))
            with closing(sqlite3.connect(path)) as c, c:
                c.execute("UPDATE jobs SET current_attempt='a',attempt_seq=1")
            self.assertTrue(any(inspect_ledger(path, db.SCHEMA)['busy'].values()))
            with closing(sqlite3.connect(path)) as c, c:
                c.execute('pragma application_id=42')
            with self.assertRaises(ValueError):
                inspect_ledger(path, db.SCHEMA)

    def test_empty_ledger(self):
        from proctor.ledger_contract import inspect_ledger
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            path = Path(d) / "synthetic.db"
            with closing(sqlite3.connect(path)) as conn, conn:
                conn.executescript(db.SCHEMA)
            result = inspect_ledger(path, db.SCHEMA)
            self.assertEqual(result["counts"]["jobs"], 0)
            self.assertEqual(sum(result["busy"].values()), 0)
            self.assertEqual(len(result["schema_sha256"]), 64)

    def test_settled_history_and_busy_claims(self):
        from proctor.ledger_contract import inspect_ledger
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            path = Path(d) / "synthetic.db"
            with closing(sqlite3.connect(path)) as c, c:
                c.executescript(db.SCHEMA)
                c.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES ('j','p','t','g','[]','mock','failed',1)")
                c.execute("INSERT INTO attempts(id,job_id,seq,round,kind,started_at,ended_at,status) VALUES ('a','j',1,0,'initial',1,2,'done')")
                c.execute("INSERT INTO detached_launches(attempt_id,daemon_id) VALUES ('a','daemon')")
                c.execute("INSERT INTO requests(kind,payload,status,created_at) VALUES ('sync','{}','error',1)")
                c.execute("INSERT INTO outbox(created_at,body,status) VALUES (1,'x','skipped')")
            self.assertEqual(sum(inspect_ledger(path, db.SCHEMA)['busy'].values()), 0)
            with closing(sqlite3.connect(path)) as c, c:
                c.execute("UPDATE jobs SET phase_container='runner', current_attempt='missing', attempt_seq=1")
            self.assertGreater(inspect_ledger(path, db.SCHEMA)['busy']['inconsistent_claims'], 0)
            with closing(sqlite3.connect(path)) as c, c:
                c.execute("UPDATE jobs SET current_attempt='a'")
            self.assertGreater(inspect_ledger(path, db.SCHEMA)['busy']['inconsistent_claims'], 0)

    def test_schema_rejection_and_missing_file(self):
        from proctor.ledger_contract import inspect_ledger
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            path = Path(d) / "synthetic.db"
            with self.assertRaises(ValueError):
                inspect_ledger(path, db.SCHEMA)
            self.assertFalse(path.exists())
            with closing(sqlite3.connect(path)) as c, c:
                c.executescript(db.SCHEMA)
                c.execute("PRAGMA user_version=7")
            with self.assertRaises(ValueError):
                inspect_ledger(path, db.SCHEMA)
            with closing(sqlite3.connect(path)) as c, c:
                c.execute("PRAGMA user_version=0")
                c.execute("CREATE TRIGGER extra AFTER INSERT ON jobs BEGIN SELECT 1; END")
            with self.assertRaises(ValueError):
                inspect_ledger(path, db.SCHEMA)
            with self.assertRaises(ValueError):
                inspect_ledger(path, "not sql")

    def test_wal_snapshot_and_no_mutation(self):
        from proctor.ledger_contract import inspect_ledger
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            path = Path(d) / "synthetic.db"
            c = sqlite3.connect(path)
            try:
                c.execute("PRAGMA journal_mode=WAL")
                c.executescript(db.SCHEMA)
                c.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES ('j','p','t','g','[]','mock','queued',1)")
                c.commit()
                before = path.read_bytes(), Path(str(path) + '-wal').read_bytes(), path.stat().st_mode
                result = inspect_ledger(path, db.SCHEMA)
                after = path.read_bytes(), Path(str(path) + '-wal').read_bytes(), path.stat().st_mode
                self.assertEqual(before, after)
                self.assertEqual(result['counts']['jobs'], 1)
                self.assertEqual(result['busy']['nonterminal_jobs'], 1)
            finally:
                c.close()

    def test_every_busy_category_and_schema_drift(self):
        from proctor.ledger_contract import inspect_ledger
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            path = Path(d) / "synthetic.db"
            with closing(sqlite3.connect(path)) as c, c:
                c.executescript(db.SCHEMA)
                c.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,current_attempt,attempt_seq,phase_container) VALUES ('j','p','t','g','[]','mock','queued',1,'a',1,'container')")
                c.execute("INSERT INTO attempts(id,job_id,seq,round,kind,started_at,container) VALUES ('a','j',1,0,'initial',1,'container')")
                c.execute("INSERT INTO detached_launches(attempt_id,daemon_id) VALUES ('a','daemon')")
                c.execute("INSERT INTO tokens(hash,job_id,attempt_id,created_at) VALUES ('hash','j','a',1)")
                c.execute("INSERT INTO outbox(created_at,body) VALUES (1,'x')")
                c.execute("INSERT INTO requests(kind,payload,created_at) VALUES ('sync','{}',1)")
            result = inspect_ledger(path, db.SCHEMA)
            for category in ('nonterminal_jobs','open_attempts','unreconciled_launches','pending_requests','pending_outbox','unrevoked_tokens'):
                self.assertEqual(result['busy'][category], 1, category)
            self.assertEqual(result['busy']['inconsistent_claims'], 0)
            with closing(sqlite3.connect(path)) as c, c:
                c.execute("CREATE INDEX extra_idx ON jobs(title)")
            with self.assertRaises(ValueError):
                inspect_ledger(path, db.SCHEMA)
            with closing(sqlite3.connect(path)) as c, c:
                c.execute("DROP INDEX extra_idx")
                c.execute("ALTER TABLE jobs ADD COLUMN extra TEXT")
            with self.assertRaises(ValueError):
                inspect_ledger(path, db.SCHEMA)

    def test_invalid_database_and_unrecognized_expected_version(self):
        from proctor.ledger_contract import inspect_ledger
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            path = Path(d) / 'synthetic.db'
            path.write_bytes(b'not a sqlite database')
            with self.assertRaises(ValueError):
                inspect_ledger(path, db.SCHEMA)
            with self.assertRaises(ValueError):
                inspect_ledger(path, db.SCHEMA + '\nPRAGMA user_version=3;')
