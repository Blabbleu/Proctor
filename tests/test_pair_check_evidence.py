"""Lab-only check evidence must be complete and pinned before persistence."""
import copy
import json
import sqlite3
import unittest
from unittest import mock

import test_pair_execution as previous
from proctor import common, db
from proctor.supervisor import Blocked
from proctor.pair_proof import PairProof


class LabCheckEvidenceTests(unittest.TestCase):
    setUp = previous.PairExecutionTests.setUp
    dispatch = previous.PairExecutionTests.dispatch
    make_runner = previous.PairExecutionTests.make_runner

    def setup_evidence(self):
        self.project_file.write_text(self.project_file.read_text() + "\n[[checks]]\nname = \"alpha\"\ncommand = \"true\"\nrequired = true\n\n[[checks]]\nname = \"beta\"\ncommand = \"true\"\nrequired = true\n")
        project = common.load_project("example")
        job = db.job(self.conn, self.ids[0])
        stage = "validate-r0"
        out = self.runner.jdir(job["id"]) / "out" / stage
        (out / "logs").mkdir(parents=True)
        report = {"commit": self.base, "prepare": [], "prepare_ok": True, "checks": []}
        for c in project["checks"]:
            name = c["name"]
            (out / "logs" / (name + ".log")).write_text(name)
            report["checks"].append({"name": name, "command": c["command"], "required": c["required"], "exit": 0, "seconds": 0.1, "status": "pass", "log": "logs/" + name + ".log"})
        return project, job, stage, out, report

    def test_complete_report_persists_exact_inventory(self):
        project, job, stage, out, report = self.setup_evidence()
        (out / "checks.json").write_text(json.dumps(report))
        result = self.runner.collect_checks(job, stage, self.base)
        self.assertEqual(len(result["checks"]), 2)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM checks WHERE job_id=? AND stage=?", (job["id"], stage)).fetchone()[0], 2)

    def test_bad_evidence_never_persists_partial_rows(self):
        project, job, stage, out, valid = self.setup_evidence()
        def stale(r): r.update(commit="f" * 40)
        def missing(r): r["checks"].pop()
        def duplicate(r): r["checks"][1] = copy.deepcopy(r["checks"][0])
        def command(r): r["checks"][1]["command"] = "false"
        def required(r): r["checks"][1]["required"] = False
        def log(r): r["checks"][1]["log"] = "../../outside"
        def inconsistent(r): r["checks"][1]["exit"] = 1
        def prepare(r): r["prepare_ok"] = False
        def failure(r): r["checks"][1].update(exit=1, status="fail")
        for mutate in (stale, missing, duplicate, command, required, log, inconsistent, prepare, failure):
            with self.subTest(case=mutate.__name__):
                self.conn.execute("DELETE FROM checks WHERE job_id=? AND stage=?", (job["id"], stage))
                report = copy.deepcopy(valid)
                mutate(report)
                (out / "checks.json").write_text(json.dumps(report))
                with self.assertRaises((Blocked, ValueError, RuntimeError)):
                    self.runner.collect_checks(job, stage, self.base)
                self.assertEqual(self.conn.execute("SELECT count(*) FROM checks WHERE job_id=? AND stage=?", (job["id"], stage)).fetchone()[0], 0)

    def test_nonzero_validator_exit_cannot_persist_or_advance_after_restart(self):
        project, job, stage, out, report = self.setup_evidence()
        (out / "checks.json").write_text(json.dumps(report))
        self.conn.execute("UPDATE jobs SET step=?, candidate_commit=? WHERE id=?", ("validate", self.base, job["id"]))
        restarted = self.make_runner(PairProof(self.definition, project, self.base, self.ids))
        job = db.job(self.conn, job["id"])
        with self.assertRaises(Blocked):
            restarted.after_validate(job, project, 3)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM checks WHERE job_id=? AND stage=?", (job["id"], stage)).fetchone()[0], 0)
        self.assertNotEqual(db.job(self.conn, job["id"])["step"], "publish")

    def test_stale_report_rejected_before_touching_any_report_log(self):
        project, job, stage, out, report = self.setup_evidence()
        report['commit'] = 'f' * 40
        report['checks'][0]['log'] = '../../outside'
        (out / 'checks.json').write_text(json.dumps(report))
        from proctor import lab_supervisor
        read = lab_supervisor.read_regular_bytes
        with mock.patch.object(lab_supervisor, 'read_regular_bytes', wraps=read) as calls:
            with self.assertRaises(Blocked):
                self.runner.collect_checks(job, stage, self.base)
        self.assertEqual([args.args[0] for args in calls.call_args_list], [out / 'checks.json'])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM checks').fetchone()[0], 0)

    def test_missing_or_linked_log_and_duplicate_json_keys_are_rejected(self):
        project, job, stage, out, report = self.setup_evidence()
        path = out / 'logs' / 'beta.log'
        for kind in ('missing', 'symlink', 'duplicate-key'):
            with self.subTest(kind=kind):
                if path.exists() or path.is_symlink():
                    path.unlink()
                if kind == 'symlink':
                    path.symlink_to(out / 'logs' / 'alpha.log')
                elif kind == 'duplicate-key':
                    path.write_text('beta')
                raw = json.dumps(report)
                if kind == 'duplicate-key':
                    raw = raw.replace('{', '{"commit":"forged",', 1)
                (out / 'checks.json').write_text(raw)
                with self.assertRaises(Blocked):
                    self.runner.collect_checks(job, stage, self.base)
                self.assertEqual(self.conn.execute('SELECT count(*) FROM checks').fetchone()[0], 0)

    def test_database_failure_rolls_back_all_rows_and_restart_holds(self):
        project, job, stage, out, report = self.setup_evidence()
        (out / 'checks.json').write_text(json.dumps(report))
        self.conn.execute("CREATE TRIGGER reject_beta BEFORE INSERT ON checks WHEN NEW.name='beta' BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.runner.collect_checks(job, stage, self.base)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM checks').fetchone()[0], 0)
        restarted = self.make_runner(PairProof(self.definition, project, self.base, self.ids))
        with self.assertRaises((Blocked, OSError, sqlite3.Error)):
            restarted.collect_checks(job, stage, self.base)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM checks').fetchone()[0], 0)

    def test_failed_check_after_restart_never_advances_or_persists_passes(self):
        project, job, stage, out, report = self.setup_evidence()
        report['checks'][1].update(exit=1, status='fail')
        (out / 'checks.json').write_text(json.dumps(report))
        self.conn.execute('UPDATE jobs SET step=?, candidate_commit=? WHERE id=?', ('validate', self.base, job['id']))
        restarted = self.make_runner(PairProof(self.definition, project, self.base, self.ids))
        with self.assertRaises(Blocked):
            restarted.after_validate(db.job(self.conn, job['id']), project, 0)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM checks').fetchone()[0], 0)
        self.assertNotEqual(db.job(self.conn, job['id'])['step'], 'publish')

    def test_prepare_log_inventory_is_required_and_never_report_directed(self):
        project, job, stage, out, report = self.setup_evidence()
        project['prepare'] = ['true']
        report['prepare'] = [{'command': 'true', 'exit': 0, 'seconds': 0.1,
                              'status': 'pass', 'log': '../../outside'}]
        (out / 'checks.json').write_text(json.dumps(report))
        with mock.patch.object(self.runner, 'project_loader', return_value=project):
            with self.assertRaises(Blocked):
                self.runner.collect_checks(job, stage, self.base)
            self.assertEqual(self.conn.execute('SELECT count(*) FROM checks').fetchone()[0], 0)
            report['prepare'][0]['log'] = 'prepare-0.log'
            (out / 'checks.json').write_text(json.dumps(report))
            with self.assertRaises(Blocked):
                self.runner.collect_checks(job, stage, self.base)
            (out / 'logs' / 'prepare-0.log').write_text('prepared')
            self.assertEqual(len(self.runner.collect_checks(job, stage, self.base)['checks']), 2)
