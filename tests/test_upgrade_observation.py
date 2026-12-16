import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'upgrade_observation.py'
sys.path.insert(0, str(ROOT))
from proctor.db import SCHEMA

class ObservationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / 'ledger.db'
        self.c = sqlite3.connect(self.db)
        self.addCleanup(self.c.close)
        self.c.executescript(SCHEMA)
        self.db.chmod(0o600)

    def job(self, ident, harness='codex', created=1, retry=None, meta='{}', round=0, candidate='sha', project='project', goal='goal', key=None):
        self.c.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,finished_at,meta,retry_of,round,candidate_commit,idem_key) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (ident,project,'secret title',goal,'[]',harness,'ready_for_review',created,10,meta,retry,round,candidate,key))

    def check(self, ident, stage, status, sha='sha', exit_code=0):
        self.c.execute("INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) VALUES (?,?,?,?,?,?,?,?,?)", (ident,stage,'check','secret command',1,sha,exit_code,status,9))

    def run_report(self, path=None):
        self.c.commit()
        return subprocess.run([sys.executable, str(SCRIPT), '--ledger', str(path or self.db), '--start', '0', '--end', '86400'], capture_output=True, text=True)

    def test_mock_and_workflow_excluded(self):
        self.job('ordinary'); self.job('mock', harness='mock'); self.job('workflow', key='workflow-node')
        p = self.run_report(); self.assertEqual(p.returncode, 0, p.stderr)
        r = json.loads(p.stdout)
        self.assertEqual(r['completed_ordinary'], 1)
        self.assertEqual(r['completed_mock'], 1)
        self.assertEqual(r['completed_workflow'], 1)
        self.assertNotIn('secret', p.stdout + p.stderr)
        self.assertEqual(r['observation'], 'INCONCLUSIVE')

    def test_only_current_round_validation_counts(self):
        self.job('repaired', round=1, goal='one'); self.check('repaired','validate-r0','fail',exit_code=1); self.check('repaired','validate-r1','pass')
        p = self.run_report(); self.assertEqual(p.returncode, 0, p.stderr); self.assertEqual(json.loads(p.stdout)['missing_validation_evidence'], 0)
        self.c.execute('DELETE FROM jobs'); self.c.execute('DELETE FROM checks')
        self.job('wrong', round=1, goal='two'); self.check('wrong','validate-r0','pass')
        p = self.run_report(); self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)['missing_validation_evidence'], 1)

    def test_strict_metadata_refuses_duplicate_and_nonfinite(self):
        for meta in ('{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}', '{"x":1e999}'):
            with self.subTest(meta=meta):
                self.c.execute('DELETE FROM jobs'); self.job('a',meta=meta)
                p = self.run_report(); self.assertEqual(p.returncode, 2); self.assertNotIn(meta,p.stderr)

    def test_retry_parent_order_project_and_duplicate_ties(self):
        self.job('a', created=1, goal='same'); self.job('tie',created=1,goal='same')
        self.job('retry',created=1,retry='a',goal='r')
        self.job('foreign',created=0,project='other',goal='f'); self.job('retry2',created=2,retry='foreign',goal='r2')
        p=self.run_report(); self.assertEqual(p.returncode,0,p.stderr); r=json.loads(p.stdout)
        self.assertEqual(r['retry_link_ambiguous'],2)
        self.assertEqual(r['duplicate_order_ambiguous'],2)

    def test_wal_visible_and_source_unchanged(self):
        self.c.execute('PRAGMA journal_mode=WAL'); self.job('a'); self.c.commit()
        paths = sorted(self.root.iterdir()); before = {p.name:p.read_bytes() for p in paths}
        p=self.run_report(); self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(json.loads(p.stdout)['completed_ordinary'],1)
        self.assertEqual(before,{p.name:p.read_bytes() for p in sorted(self.root.iterdir())})

    def test_missing_wal_sidecar_refused_without_creating_it(self):
        self.c.execute('PRAGMA journal_mode=WAL'); self.job('a'); self.c.commit()
        (self.root/'ledger.db-shm').unlink()
        p=self.run_report(); self.assertEqual(p.returncode,2)
        self.assertFalse((self.root/'ledger.db-shm').exists())

    def test_symlinks_and_nonprivate_files_refused(self):
        self.c.commit(); link=self.root/'link'; link.symlink_to(self.db)
        self.assertEqual(self.run_report(link).returncode,2)
        self.db.chmod(0o644); self.assertEqual(self.run_report().returncode,2)

    def test_missing_is_not_created(self):
        missing=self.root/'sensitive'; p=self.run_report(missing)
        self.assertEqual(p.returncode,2); self.assertFalse(missing.exists()); self.assertNotIn('sensitive',p.stderr)

    def test_workflow_metadata_and_valid_retry(self):
        self.job('first',created=1,goal='a'); self.job('retry',created=2,retry='first',goal='a')
        self.job('workflow',meta='{"workflow_reservation":"x"}',goal='w')
        p=self.run_report(); self.assertEqual(p.returncode,0,p.stderr); r=json.loads(p.stdout)
        self.assertEqual((r['completed_ordinary'],r['completed_workflow'],r['explicit_retries'],r['retry_link_ambiguous'],r['duplicate_work_candidates']),(2,1,1,0,0))

    def test_symlink_sidecar_is_refused(self):
        self.c.commit(); sidecar=self.root/'ledger.db-wal'; sidecar.symlink_to(self.db)
        p=self.run_report(); self.assertEqual(p.returncode,2)
        self.assertTrue(sidecar.is_symlink())

    def test_wal_missing_wal_is_refused_without_creation(self):
        self.c.execute('PRAGMA journal_mode=WAL'); self.job('a'); self.c.commit()
        wal=self.root/'ledger.db-wal'; wal.unlink()
        p=self.run_report(); self.assertEqual(p.returncode,2); self.assertFalse(wal.exists())

if __name__ == '__main__': unittest.main()
