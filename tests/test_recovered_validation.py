import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from proctor import check_evidence, supervisor


class RecoveredValidation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.s = supervisor.Supervisor.__new__(supervisor.Supervisor)
        self.s.conn = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.s.conn.close)
        self.s.conn.execute("CREATE TABLE checks (job_id,stage,name,command,required,commit_sha,exit_code,duration,status,log_path,ts)")
        self.s.conn.execute("CREATE TABLE attempts (id,job_id,seq,round,kind,status,exit_code,ended_at)")
        self.s.jdir = lambda _: self.root
        self.project = {"prepare": [], "checks": [{"name": "unit", "command": "true", "required": True, "timeout": 1}], "roles": {}}
        self.job = {"id": "job", "round": 0, "candidate_commit": "a" * 40, "base_commit": "b" * 40, "meta": "{}", "attempt_seq": 0, "current_attempt": None}
        self.stage = "validate-r0"
        self.s.checks_spec(self.job, self.project, self.stage)
        self.job.update(attempt_seq=1, current_attempt="job-a1")
        self.s.conn.execute("INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?)", ("job-a1", "job", 1, 0, self.stage, "ok", 0, 1))
        self.out = self.root / "out" / self.stage
        (self.out / "logs/unit.log").write_text("ok")
        self.report = {"commit": "a" * 40, "prepare_ok": True, "prepare": [], "checks": [{"name": "unit", "command": "true", "required": True, "status": "pass", "exit": 0, "seconds": 0.1, "log": "logs/unit.log"}]}
        (self.out / "checks.json").write_text(json.dumps(self.report))

    def collect(self):
        return self.s.collect_checks_for_project(self.job, self.stage, self.job["candidate_commit"], self.project)

    def test_valid_runner_report_is_accepted(self):
        self.assertEqual(self.collect()["checks"][0]["status"], "pass")
        self.assertEqual(self.s.conn.execute("SELECT count(*) FROM checks").fetchone()[0], 1)

    def test_launch_spec_boolean_cannot_replace_integer(self):
        path = self.root / "in" / ("checks-" + self.stage + ".json")
        spec = json.loads(path.read_text())
        spec["checks"][0]["timeout"] = True
        path.write_text(json.dumps(spec))
        with self.assertRaises(supervisor.Blocked):
            self.collect()
        self.assertEqual(self.s.conn.execute("SELECT count(*) FROM checks").fetchone()[0], 0)
        self.assertFalse((self.root / "artifacts").exists())

    def test_current_policy_boolean_cannot_replace_integer(self):
        self.project["checks"][0]["timeout"] = True
        with self.assertRaises(supervisor.Blocked):
            self.collect()
        self.assertEqual(self.s.conn.execute("SELECT count(*) FROM checks").fetchone()[0], 0)

    def test_nonfinite_and_mislabeled_missing_command_rejected(self):
        spec = {"prepare": [], "checks": copy.deepcopy(self.project["checks"])}
        for change in ({"seconds": float("nan")}, {"status": "fail", "exit": 127}):
            report = copy.deepcopy(self.report)
            report["checks"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_evidence.validate(report, spec, self.project, self.job["candidate_commit"])
