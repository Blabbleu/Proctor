"""Offline candidate lifecycle; Docker is replaced, runner programs are not.

Requires git, bash and Python; not a container-isolation test.
"""
import json
import os
import hashlib
import re
import shutil
import copy
from contextlib import closing, contextmanager
import sqlite3
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

import test_pair_worker_execution as previous
from proctor import common, db, lab_join, private_git_lab
from proctor.lab_supervisor import LabSupervisor
from proctor.pair_proof import PairProof
from proctor.supervisor import Blocked

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def rollback_savepoint(conn):
    conn.execute("SAVEPOINT gate_drift")
    try:
        yield
    finally:
        conn.execute("ROLLBACK TO gate_drift")
        conn.execute("RELEASE gate_drift")


class CandidateDocker(previous.WorkerDocker):
    def __init__(self, root, ids):
        super().__init__()
        self.root = root
        self.ids = ids
        self.invocations = []
        self.fail_phases = set()
        self.hold_phases = set()
        self.rsync = os.environ.get("PROCTOR_PAIR_TEST_RSYNC")
        if self.rsync:
            binary = Path(self.rsync)
            if not binary.is_absolute() or not binary.is_file() or not os.access(binary, os.X_OK):
                raise ValueError("explicit rsync must be an absolute executable")
            if hashlib.sha256(binary.read_bytes()).hexdigest() != "43f5a68c1ecfe295022fd2b413f4388e9b331c0bd708b6b39867d901b22b908d":
                raise ValueError("unexpected rsync binary")

    @staticmethod
    def options(spec):
        mounts = {v[1]: v[0] for v in (spec[i+1].split(":") for i, a in enumerate(spec[:-1]) if a == "-v")}
        env = dict(spec[i+1].split("=", 1) for i, a in enumerate(spec[:-1]) if a == "-e")
        labels = dict(spec[i+1].split("=", 1) for i, a in enumerate(spec[:-1]) if a == "--label")
        return mounts, env, labels

    def translated_runner(self, mounts, env, name):
        # Translate container mount names into private host paths. Do not alter
        # the logic of runner/run.sh or runner/checks.py.
        directory = self.root / ("transport-" + name)
        directory.mkdir(mode=0o700)
        work = directory / "check-work"
        work.mkdir()
        paths = dict(mounts)
        paths.setdefault("/work", str(work))
        paths.setdefault("/job/data", str(directory / "no-data"))
        paths.setdefault("/job/ro", str(directory / "no-ro"))
        runner = directory / "run.sh"
        checks = directory / "checks.py"
        # Shell translation fails closed on metacharacters, rather than
        # interpolating arbitrary host paths into the script.
        for path in [*paths.values(), str(runner), str(checks), str(ROOT)]:
            if not re.fullmatch(r"/[A-Za-z0-9_./-]+", path):
                raise ValueError("unsafe translated fixture path")
        text = (ROOT / "runner/run.sh").read_text()
        transfer = '  rsync -a --delete --no-specials --no-devices "${excludes[@]}" /w/ "$clean/" || exit 52'
        if self.rsync:
            # The binary path is supplied as data, never interpolated into shell.
            replacement = '  "$PAIR_RSYNC" -a --delete --no-specials --no-devices "${excludes[@]}" /w/ "$clean/" || exit 52'
        else:
            # Deliberately narrower than rsync: only the two known fixture files.
            replacement = '  python3 "$PAIR_TRANSFER" "$PAIR_SOURCE" "$clean" || exit 52'
            helper = directory / "transfer.py"
            helper.write_text("import pathlib,shutil,sys\nsrc,dst=map(pathlib.Path,sys.argv[1:])\nfor name in ('left.txt','right.txt'):\n p=src/name\n if not p.is_file() or p.is_symlink(): raise SystemExit(1)\n shutil.copyfile(p,dst/name)\n")
        if text.count(transfer) != 1:
            raise AssertionError("runner export command changed")
        text = text.replace(transfer, replacement)
        text = text.replace("/opt/proctor/run.sh", str(runner))
        text = text.replace("/opt/proctor/checks.py", str(checks))
        text = text.replace("/opt/proctor/gitconfig", str(ROOT / "runner/gitconfig"))
        pattern = re.compile("|".join(re.escape(x) for x in sorted(paths, key=len, reverse=True)))
        text = pattern.sub(lambda m: paths[m.group()], text)
        runner.write_text(text)
        checks.write_text((ROOT / "runner/checks.py").read_text().replace("cwd=\"/work\"", "cwd=" + repr(paths["/work"])))
        process_env = {"PATH": "/usr/bin:/bin", "HOME": str(directory), "GIT_CONFIG_NOSYSTEM": "1"}
        process_env.update({k: v for k, v in env.items() if k != "HOME"})
        if self.rsync:
            process_env["PAIR_RSYNC"] = self.rsync
        else:
            process_env["PAIR_TRANSFER"] = str(directory / "transfer.py")
            process_env["PAIR_SOURCE"] = paths.get("/w", "")
        return runner, process_env, work

    def __call__(self, *args, **kwargs):
        if args[0] == "run" and args[-1] == "export":
            mounts, env, labels = self.options(args)
            assert set(("/w", "/mirror", "/job/in", "/job/out")) <= set(mounts)
            runner, procenv, work = self.translated_runner(mounts, env, labels["proctor.job"] + "-export")
            proc = subprocess.run(["/bin/bash", str(runner), "export"], env=procenv, text=True, capture_output=True, timeout=30)
            self.invocations.append(("export", labels["proctor.job"], env["PROCTOR_BASE"], proc.returncode, mounts))
            return subprocess.CompletedProcess(args, proc.returncode, proc.stdout, proc.stderr)
        if args[0] == "start":
            cid = args[1]
            spec = self.created[cid]
            mounts, env, labels = self.options(spec)
            phase = labels["proctor.phase"]
            if cid in self.children:
                raise AssertionError("duplicate start")
            if phase == "baseline" or phase.startswith("validate-"):
                runner, procenv, work = self.translated_runner(mounts, env, cid)
                if phase in self.fail_phases:
                    (Path(procenv['HOME']) / 'fail-check').write_text('fixture')
                if phase in self.hold_phases:
                    (Path(procenv['HOME']) / 'hold-check').write_text('fixture')
                child = subprocess.Popen(["/bin/bash", str(runner), "checks"], env=procenv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.children[cid] = child
                self.starts.append(cid)
                self.invocations.append((phase, labels["proctor.job"], env["PROCTOR_COMMIT"], str(work)))
                return subprocess.CompletedProcess(args, 0, cid, "")
            if phase == "worker-r0":
                out = Path(mounts["/job/out"])
                role = self.ids[labels["proctor.job"]]
                # A real, separate, test-only mock child edits exactly one scope.
                script = 'printf %s "$2-changed" > "$2.txt"; printf %s ready > "$1/ready"; read -r release; printf %s \'{"type":"result","subtype":"mock"}\' > "$1/worker.jsonl"; printf %s \'{"status":"done"}\' > "$1/report.json"'
                child = subprocess.Popen(["/bin/bash", "-c", script, "worker", str(out), role], cwd=mounts["/work"], env={"PATH": "/usr/bin:/bin"}, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.children[cid] = child
                self.starts.append(cid)
                return subprocess.CompletedProcess(args, 0, cid, "")
        return super().__call__(*args, **kwargs)


class PairCandidateExecutionTests(unittest.TestCase):
    setUp = previous.PairWorkerExecutionTests.setUp
    dispatch = previous.PairWorkerExecutionTests.dispatch
    make_runner = previous.PairWorkerExecutionTests.make_runner

    @contextmanager
    def copied_state(self, name):
        state = Path(self.tmp.name) / name
        (state / "db").mkdir(parents=True, mode=0o700)
        shutil.copytree(self.state / "orch", state / "orch")
        with closing(sqlite3.connect(state / "db" / "proctor.db", isolation_level=None)) as trial:
            self.conn.backup(trial)
            trial.row_factory = sqlite3.Row
            with mock.patch.object(common, "STATE", state):
                yield trial

    def joined_same_sha_replay(self, runner, jid, project, stage, commit, *, pristine):
        # Launch once on a disposable pre-launch fork. It has the same visible
        # attempt ID but a different controller nonce. A post-launch copy with
        # a deleted pin must not launch another attempt at all.
        alt = Path(self.tmp.name) / ('joined-replay' if pristine else 'joined-interrupted')
        alt.mkdir(mode=0o700)
        shutil.copytree(runner.jdir(jid), alt / jid)
        transport = CandidateDocker(alt, {jid: "left"})
        self.addCleanup(transport.close)
        with self.copied_state(alt.name + '-state') as trial, closing(sqlite3.connect(":memory:", isolation_level=None)) as side:
            self.side.backup(side)
            if not pristine:
                for name, in side.execute("SELECT name FROM sqlite_master WHERE type=? AND tbl_name=?", ("trigger", "lab_joined_launches")).fetchall():
                    side.execute("DROP TRIGGER " + name)
                side.execute("DELETE FROM lab_joined_launches WHERE job=?", (jid,))
                trial.execute("UPDATE jobs SET phase_container=NULL WHERE id=?", (jid,))
            gate = copy.copy(runner._joined_gate)
            gate.conn, gate.side_ledger = trial, side
            shadow = copy.copy(runner)
            shadow.conn, shadow.side_ledger, shadow._joined_gate = trial, side, gate
            shadow.jdir = lambda name: alt / name
            with mock.patch("proctor.supervisor.docker", side_effect=transport):
                if pristine:
                    shadow.launch_checks(db.job(trial, jid), project, stage, commit)
                    self.assertEqual(transport.children[transport.starts[0]].wait(timeout=10), 0)
                    raw = (shadow.jdir(jid) / 'out' / stage / 'checks.json').read_bytes()
                    shadow.step_container(db.job(trial, jid), project)
                    self.assertEqual(trial.execute('SELECT count(*) FROM checks WHERE job_id=? AND stage=?', (jid, stage)).fetchone()[0], 1)
                    return raw
                with self.assertRaises(Blocked):
                    shadow.launch_checks(db.job(trial, jid), project, stage, commit)
                self.assertEqual(transport.starts, [])

    def probe_joined_collection(self, runner, job, stage, commit, replay):
        path = runner.jdir(job["id"]) / "out" / stage / "checks.json"
        raw = path.read_bytes()
        report, stale = json.loads(raw), json.loads(replay)
        self.assertEqual(stale["commit"], report["commit"])
        self.assertEqual(stale["lab_launch"]["attempt"], report["lab_launch"]["attempt"])
        self.assertNotEqual(stale["lab_launch"]["launch_id"], report["lab_launch"]["launch_id"])
        wrong_attempt = copy.deepcopy(report)
        wrong_attempt['lab_launch']['attempt'] += '-stale'
        failed = copy.deepcopy(report)
        failed["checks"][0].update(status="fail", exit=1)
        try:
            for variant in (replay, json.dumps(wrong_attempt).encode(), json.dumps(failed).encode()):
                path.write_bytes(variant)
                with self.assertRaises(Blocked):
                    runner.collect_checks(job, stage, commit)
                self.assertEqual(self.conn.execute("SELECT count(*) FROM checks WHERE job_id=? AND stage=?", (job["id"], stage)).fetchone()[0], 0)
        finally:
            path.write_bytes(raw)
        # Evidence mutations are made only in disposable copies.
        with self.copied_state("joined-probe-state") as trial, closing(sqlite3.connect(":memory:", isolation_level=None)) as side:
            self.side.backup(side)
            for table in ("lab_join_results", "lab_verified_joins", "lab_joined_admissions", "lab_joined_checks", "lab_joined_launches"):
                for name, in side.execute("SELECT name FROM sqlite_master WHERE type=? AND tbl_name=?", ("trigger", table)).fetchall():
                    side.execute("DROP TRIGGER " + name)
            gate = copy.copy(runner._joined_gate)
            gate.conn, gate.side_ledger = trial, side
            shadow = copy.copy(runner)
            shadow.conn, shadow.side_ledger, shadow._joined_gate = trial, side, gate
            shadow.collect_checks = LabSupervisor.collect_checks.__get__(shadow)
            self.assertEqual(shadow._joined_report_binding(db.job(trial, job["id"]), stage, commit, shadow.project_loader(job["project"])), report["lab_launch"])
            # A lost opt-in cannot downgrade an inflight pinned launch even
            # if its companion check-binding row is missing.
            with rollback_savepoint(side):
                side.execute("DELETE FROM lab_joined_checks WHERE job=?", (job["id"],))
                plain = LabSupervisor(trial, side, self.root, {job["id"]: dict(runner.identities[job["id"]])}, common.load_project)
                plain.settings = self.settings
                plain.jdir = runner.jdir
                with self.assertRaises(Blocked):
                    plain.collect_checks(db.job(trial, job["id"]), stage, commit)
                self.assertEqual(trial.execute("SELECT count(*) FROM checks WHERE job_id=? AND stage=?", (job["id"], stage)).fetchone()[0], 0)
            mutations = (
                (trial, "UPDATE checks SET command=command || ? WHERE job_id=? AND stage=?", (" drift", self.ids[0], stage)),
                (trial, "UPDATE jobs SET state=? WHERE id=?", ("queued", job["id"])),
                (trial, "UPDATE jobs SET step=? WHERE id=?", ("worker", job["id"])),
                (trial, "UPDATE jobs SET base_commit=? WHERE id=?", ("0" * 40, job["id"])),
                (trial, "UPDATE jobs SET image=? WHERE id=?", ("fixture-image-drift", job["id"])),
                (side, "UPDATE lab_join_results SET checks=? WHERE job=?", ("[]", self.ids[0])),
                (side, "DELETE FROM lab_verified_joins WHERE commit_sha=?", (commit,)),
                (side, "DELETE FROM lab_joined_admissions WHERE job=?", (job["id"],)),
                (side, "DELETE FROM lab_joined_checks WHERE job=?", (job["id"],)),
                (side, "DELETE FROM lab_joined_launches WHERE job=?", (job["id"],)),
                (trial, "UPDATE attempts SET kind=? WHERE id=?", ("worker-r0", job["current_attempt"])),
            )
            for index, (database, sql, params) in enumerate(mutations):
                isolated = Path(self.tmp.name) / ("joined-drift-" + str(index))
                shutil.copytree(runner.jdir(job["id"]), isolated)
                shadow.jdir = lambda name: isolated
                with self.subTest(joined_drift=sql), rollback_savepoint(trial), rollback_savepoint(side):
                    database.execute(sql, params)
                    with self.assertRaises(Blocked):
                        shadow.collect_checks(db.job(trial, job["id"]), stage, commit)
                    self.assertEqual(trial.execute("SELECT count(*) FROM checks WHERE job_id=? AND stage=?", (job["id"], stage)).fetchone()[0], 0)
        return runner.collect_checks(job, stage, commit)

    def verify_persisted_joined_result(self, runner, gate, trusted, adapter, replay):
        # The caller retained this identity before result collection; it must
        # not be reconstructed from the result being verified.
        starts = len(adapter.starts)
        before = (self.conn.total_changes, self.side.total_changes)
        self.assertTrue(runner.verify_joined_result(gate, trusted))
        self.assertEqual(before, (self.conn.total_changes, self.side.total_changes))
        self.assertEqual(starts, len(adapter.starts))
        for field, value in (('launch_id', '0' * 64), ('attempt', 'stale-attempt'),
                             ('candidate', '0' * 40), ('stage', 'validate-r9')):
            changed = dict(trusted, **{field: value})
            with self.subTest(untrusted=field), self.assertRaises(Blocked):
                runner.verify_joined_result(gate, changed)
        with self.copied_state('joined-result-consumer-state') as trial, closing(sqlite3.connect(':memory:', isolation_level=None)) as side:
            # Materialize only table contents into a disposable, unconstrained
            # ledger; do not alter any evidence triggers, even in a copy.
            for table, in self.side.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
                columns = [row[1] for row in self.side.execute('PRAGMA table_info("' + table + '")')]
                quoted = ','.join('"' + name.replace('"', '""') + '"' for name in columns)
                table_name = '"' + table.replace('"', '""') + '"'
                side.execute('CREATE TABLE ' + table_name + ' (' + quoted + ')')
                rows = self.side.execute('SELECT * FROM ' + table_name).fetchall()
                if rows:
                    side.executemany('INSERT INTO ' + table_name + ' VALUES (' + ','.join('?' for _ in columns) + ')', rows)
            shadow_gate = copy.copy(gate)
            shadow_gate.conn, shadow_gate.side_ledger = trial, side
            shadow = copy.copy(runner)
            shadow.conn, shadow.side_ledger = trial, side
            jid, stage, attempt = trusted['job'], trusted['stage'], trusted['attempt']
            self.assertTrue(shadow.verify_joined_result(shadow_gate, trusted))
            sealed = json.loads(side.execute('SELECT binding FROM lab_joined_results WHERE job=?', (jid,)).fetchone()[0])
            typed = copy.deepcopy(sealed)
            typed['checks'][0][7] = 0.0  # JSON float must not equal the integer exit code.
            sealed['launch'] = json.loads(replay)['lab_launch']
            self.assertEqual(sealed['launch']['candidate'], trusted['candidate'])
            self.assertNotEqual(sealed['launch'], trusted)
            mutations = (
                (trial, 'UPDATE checks SET status=? WHERE job_id=? AND stage=?', ('fail', jid, stage)),
                (trial, 'DELETE FROM checks WHERE job_id=? AND stage=?', (jid, stage)),
                (trial, 'INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,duration,status,log_path,ts) SELECT job_id,stage,name,command,required,commit_sha,exit_code,duration,status,log_path,ts FROM checks WHERE job_id=? AND stage=?', (jid, stage)),
                (trial, 'UPDATE attempts SET status=? WHERE id=?', ('failed', attempt)),
                (trial, 'UPDATE attempts SET exit_code=1 WHERE id=?', (attempt,)),
                (trial, 'DELETE FROM attempts WHERE id=?', (attempt,)),
                (trial, 'UPDATE attempts SET ended_at=NULL WHERE id=?', (attempt,)),
                (trial, 'UPDATE jobs SET cancel_requested=1 WHERE id=?', (jid,)),
                (trial, 'UPDATE jobs SET current_attempt=? WHERE id=?', ('stale-attempt', jid)),
                (trial, 'UPDATE jobs SET state=? WHERE id=?', ('validating', jid)),
                (trial, 'UPDATE jobs SET image=? WHERE id=?', ('fixture-image-drift', jid)),
                (trial, 'UPDATE jobs SET candidate_commit=? WHERE id=?', ('0' * 40, jid)),
                (trial, 'UPDATE checks SET command=command || ? WHERE job_id=? AND stage=?', (' drift', self.ids[0], stage)),
                (trial, "UPDATE requests SET result=? WHERE job_id=? AND kind='sync'", ('{}', self.ids[0])),
                (side, 'UPDATE lab_join_results SET checks=? WHERE job=?', ('[]', self.ids[0])),
                (side, 'DELETE FROM lab_verified_joins WHERE commit_sha=?', (trusted['candidate'],)),
                (side, 'DELETE FROM lab_joined_admissions WHERE job=?', (jid,)),
                (side, 'INSERT INTO lab_joined_admissions SELECT * FROM lab_joined_admissions WHERE job=?', (jid,)),
                (side, 'DELETE FROM lab_joined_checks WHERE job=?', (jid,)),
                (side, 'DELETE FROM lab_joined_launches WHERE job=?', (jid,)),
                (side, 'INSERT INTO lab_joined_launches SELECT * FROM lab_joined_launches WHERE job=?', (jid,)),
                (side, 'DELETE FROM lab_joined_results WHERE job=?', (jid,)),
                (side, 'INSERT INTO lab_joined_results SELECT * FROM lab_joined_results WHERE job=?', (jid,)),
                (side, 'UPDATE lab_joined_results SET binding=? WHERE job=?', (runner._join_json(sealed), jid)),
                (side, 'UPDATE lab_joined_results SET binding=? WHERE job=?', (runner._join_json(typed), jid)),
                (side, 'UPDATE lab_joined_results SET binding=? WHERE job=?', ('{}', jid)),
            )
            for database, sql, params in mutations:
                with self.subTest(drift=sql), rollback_savepoint(trial), rollback_savepoint(side):
                    self.assertGreater(database.execute(sql, params).rowcount, 0)
                    before = (trial.total_changes, side.total_changes)
                    with self.assertRaises(Blocked):
                        shadow.verify_joined_result(shadow_gate, trusted)
                    self.assertEqual(before, (trial.total_changes, side.total_changes))
                    self.assertEqual(starts, len(adapter.starts))
            # A real Git lookup against a store lacking the joined object must
            # fail; no refs, objects, parents or triggers are modified.
            sibling_store = shadow_gate.job_mirror(db.job(trial, self.ids[0]))
            with mock.patch.object(shadow, 'job_mirror', return_value=sibling_store):
                with self.assertRaises(Blocked):
                    shadow.verify_joined_result(shadow_gate, trusted)
            self.assertEqual(starts, len(adapter.starts))

    def run_supervised_join_checks(self, adapter, repo, joined, project, original, fail):
        # Each joined check gets its own mock-only job, private Git store,
        # attempt, outputs and independently cloned checkout. Never rebind a
        # sibling's job, candidate, attempt or evidence.
        jid = self.runner.joined_validation_id(self.runner, joined)
        identity = dict(self.runner.identities[original['id']])
        identity['job'] = jid
        bundle = Path(self.tmp.name) / (jid + '.bundle')
        subprocess.run(['git', '-C', str(self.source), 'bundle', 'create', str(bundle),
                        'refs/heads/' + identity['branch']], check=True)
        mirror = private_git_lab.import_bundle(self.side, self.root, str(bundle), identity)
        subprocess.run(['git', '--git-dir', str(mirror), 'fetch', '-q', '--no-tags',
                        str(repo), 'refs/proctor/lab/combined:refs/proctor/lab/combined'], check=True)
        runner = LabSupervisor(self.conn, self.side, self.root, {jid: identity}, common.load_project)
        runner.settings = self.settings
        for sql, args in (
                ('UPDATE jobs SET cancel_requested=1 WHERE id=?', (self.ids[0],)),
                ('UPDATE jobs SET candidate_commit=? WHERE id=?', ('0' * 40, self.ids[0])),
                ("UPDATE checks SET status='fail' WHERE job_id=? AND stage='validate-r0'", (self.ids[0],))):
            with rollback_savepoint(self.conn):
                self.conn.execute(sql, args)
                with self.assertRaises(Blocked):
                    runner.admit_joined_validation(self.runner, joined)
                self.assertIsNone(db.job(self.conn, jid))
                self.assertEqual(self.side.execute('SELECT count(*) FROM lab_joined_admissions WHERE job=?', (jid,)).fetchone()[0], 0)
        self.assertEqual(runner.admit_joined_validation(self.runner, joined), jid)
        self.assertEqual(runner.admit_joined_validation(self.runner, joined), jid)
        runner.enable_joined_check_evidence(self.runner, jid, joined)
        runner.mkdir(runner.jdir(jid) / 'in')
        stage = 'validate-r0'
        if fail:
            adapter.fail_phases.add(stage)
        else:
            replay = self.joined_same_sha_replay(runner, jid, project, stage, joined, pristine=True)
            adapter.hold_phases.add(stage)
        starts_before = len(adapter.starts)
        try:
            runner.launch_checks(db.job(self.conn, jid), project, stage, joined)
            cid = adapter.starts[-1]
            with self.assertRaises(Blocked):
                runner.admit_joined_validation(self.runner, joined)
            self.assertEqual(len(adapter.starts), starts_before + 1)
            pin = json.loads(self.side.execute("SELECT binding FROM lab_joined_launches WHERE job=?", (jid,)).fetchone()[0])
            trusted_launch = {key: pin[key] for key in ("job", "attempt", "stage", "candidate", "launch_id")}
            if not fail:
                home = Path(self.tmp.name) / ("transport-" + cid)
                deadline = time.monotonic() + 10
                while not (home / "check-ready").exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue((home / "check-ready").exists())
                starts = len(adapter.starts)
                adapter.unknown.add(cid)
                runner.step_container(db.job(self.conn, jid), project)
                self.assertIn("observation pending", db.job(self.conn, jid)["reason"])
                unenabled = LabSupervisor(self.conn, self.side, self.root, {jid: identity}, common.load_project)
                unenabled.settings = self.settings
                with self.assertRaises(Blocked):
                    unenabled.step_container(db.job(self.conn, jid), project)
                # Reopen both durable ledgers and reconstruct both controllers.
                self.conn.close()
                self.side.close()
                self.conn = sqlite3.connect(self.state / "db/proctor.db", isolation_level=None)
                self.conn.row_factory = sqlite3.Row
                self.side = sqlite3.connect(Path(self.tmp.name) / "side.sqlite", isolation_level=None)
                self.addCleanup(self.conn.close)
                self.addCleanup(self.side.close)
                gate = self.make_runner(PairProof(self.definition, project, self.base, self.ids))
                gate.enable_sibling_join_evidence(self.ids)
                self.runner = gate
                gate.settings = self.settings
                runner = LabSupervisor(self.conn, self.side, self.root, {jid: identity}, common.load_project)
                runner.settings = self.settings
                runner.enable_joined_check_evidence(gate, jid, joined)
                pin_after_reopen = json.loads(self.side.execute("SELECT binding FROM lab_joined_launches WHERE job=?", (jid,)).fetchone()[0])
                self.assertEqual(trusted_launch, {key: pin_after_reopen[key] for key in trusted_launch})
                runner.step_container(db.job(self.conn, jid), project)
                self.assertEqual(len(adapter.starts), starts)
                self.assertEqual(self.conn.execute("SELECT count(*) FROM checks WHERE job_id=?", (jid,)).fetchone()[0], 0)
                with self.assertRaises(Blocked):
                    runner.launch_checks(db.job(self.conn, jid), project, stage, joined)
                self.assertEqual(len(adapter.starts), starts)
                adapter.unknown.clear()
                (home / "release-check").touch()
            self.assertEqual(adapter.children[cid].wait(timeout=10), 0)
            work = Path(next(v[3] for v in reversed(adapter.invocations) if v[0] == stage and v[1] == jid))
            inp = runner.jdir(jid) / 'in' / f'checks-{stage}.json'
            self.assertEqual(json.loads(inp.read_text()), {'prepare': project['prepare'], 'checks': project['checks']})
            out = runner.jdir(jid) / 'out' / stage
            report = json.loads((out / 'checks.json').read_text())
            identity = report["lab_launch"]
            self.assertEqual(identity["job"], jid)
            self.assertEqual(identity["candidate"], joined)
            self.assertEqual(identity["attempt"], db.job(self.conn, jid)["current_attempt"])
            self.assertRegex(identity["launch_id"], r"^[0-9a-f]{64}$")
            if fail:
                with self.assertRaises(Blocked):
                    runner.step_container(db.job(self.conn, jid), project)
                self.assertEqual(self.conn.execute('SELECT count(*) FROM checks WHERE job_id=? AND stage=?', (jid, stage)).fetchone()[0], 0)
                self.assertEqual(self.side.execute('SELECT count(*) FROM lab_joined_results WHERE job=?', (jid,)).fetchone()[0], 0)
                before = (self.conn.total_changes, self.side.total_changes, len(adapter.starts))
                with self.assertRaises(Blocked):
                    runner.verify_joined_result(self.runner, trusted_launch)
                self.assertEqual(before, (self.conn.total_changes, self.side.total_changes, len(adapter.starts)))
                self.assertNotEqual(db.job(self.conn, jid)['step'], 'publish')
            else:
                self.joined_same_sha_replay(runner, jid, project, stage, joined, pristine=False)
                collect = runner.collect_checks
                def probe(job, phase, commit):
                    with mock.patch.object(runner, "collect_checks", side_effect=collect):
                        return self.probe_joined_collection(runner, job, phase, commit, replay)
                with mock.patch.object(runner, "collect_checks", side_effect=probe):
                    runner.step_container(db.job(self.conn, jid), project)
                evidence = self.conn.execute('SELECT commit_sha,status,exit_code FROM checks WHERE job_id=? AND stage=?', (jid, stage)).fetchall()
                self.assertEqual([tuple(row) for row in evidence], [(joined, 'pass', 0)])
                result_rows = self.side.execute('SELECT binding FROM lab_joined_results WHERE job=?', (jid,)).fetchall()
                self.assertEqual(len(result_rows), 1)
                sealed = json.loads(result_rows[0][0])
                self.assertEqual(trusted_launch, report['lab_launch'])
                self.assertEqual(sealed['launch'], trusted_launch)
                checks = [list(row) for row in self.conn.execute('SELECT * FROM checks WHERE job_id=? AND stage=? ORDER BY id', (jid, stage))]
                self.assertEqual(sealed['checks'], checks)
                # Reopen after sealing, then verify via a fresh consumer, not
                # the collecting instance or its in-memory launch state.
                validator_identity = dict(runner.identities[jid])
                self.conn.close()
                self.side.close()
                self.conn = sqlite3.connect(self.state / 'db/proctor.db', isolation_level=None)
                self.conn.row_factory = sqlite3.Row
                self.side = sqlite3.connect(Path(self.tmp.name) / 'side.sqlite', isolation_level=None)
                self.addCleanup(self.conn.close)
                self.addCleanup(self.side.close)
                gate = self.make_runner(PairProof(self.definition, project, self.base, self.ids))
                gate.enable_sibling_join_evidence(self.ids)
                gate.settings = self.settings
                self.runner = gate
                runner = LabSupervisor(self.conn, self.side, self.root, {jid: validator_identity}, common.load_project)
                runner.settings = self.settings
                self.verify_persisted_joined_result(runner, gate, trusted_launch, adapter, replay)
                with self.assertRaises(Blocked):
                    runner.collect_checks(db.job(self.conn, jid), stage, joined)
                self.assertEqual(self.side.execute('SELECT count(*) FROM lab_joined_results WHERE job=?', (jid,)).fetchone()[0], 1)
                self.assertEqual(self.conn.execute('SELECT count(*) FROM checks WHERE job_id=? AND stage=?', (jid, stage)).fetchone()[0], len(checks))
                self.assertEqual(db.job(self.conn, jid)['step'], 'publish')
                # Isolate this independent validator from the other fixture
                # jobs while retaining the ordinary Supervisor.tick path.
                plain = LabSupervisor(self.conn, self.side, self.root, {jid: dict(runner.identities[jid])}, common.load_project)
                plain.settings = self.settings
                refs_before = subprocess.check_output(['git', '--git-dir', str(mirror), 'show-ref'])
                requests_before = [tuple(r) for r in self.conn.execute('SELECT * FROM requests ORDER BY id')]
                files_before = sorted(str(p.relative_to(self.state)) for p in self.state.rglob('*') if p.is_file() and (p.suffix == '.bundle' or p.name == 'candidate.patch'))
                starts = len(adapter.starts)
                for controller in (plain, runner):
                    guard = controller.guard
                    with mock.patch.object(controller, 'guard', side_effect=lambda job, fn: guard(job, fn) if job['id'] == jid else None), mock.patch.object(controller, 'admit_jobs'), mock.patch('proctor.supervisor.Supervisor.step_publish', side_effect=AssertionError('unexpected publication')) as publish:
                        controller.tick()
                        publish.assert_not_called()
                self.assertEqual(db.job(self.conn, jid)['step'], 'publish')
                self.assertEqual(len(adapter.starts), starts)
                self.assertEqual(self.side.execute('SELECT count(*) FROM lab_joined_results WHERE job=?', (jid,)).fetchone()[0], 1)
                self.assertEqual(requests_before, [tuple(r) for r in self.conn.execute('SELECT * FROM requests ORDER BY id')])
                self.assertEqual(refs_before, subprocess.check_output(['git', '--git-dir', str(mirror), 'show-ref']))
                self.assertEqual(files_before, sorted(str(p.relative_to(self.state)) for p in self.state.rglob('*') if p.is_file() and (p.suffix == '.bundle' or p.name == 'candidate.patch')))
            return work, report
        finally:
            for started in adapter.starts[starts_before:]:
                (Path(self.tmp.name) / ('transport-' + started) / 'release-check').touch()
                adapter.children[started].wait(timeout=10)
            adapter.fail_phases.discard(stage)
            adapter.hold_phases.discard(stage)

    def test_publication_hold_is_durable_and_non_opted_is_unchanged(self):
        job = db.job(self.conn, self.ids[0])
        # No lab evidence: the ordinary publication boundary is unchanged.
        with closing(sqlite3.connect(':memory:', isolation_level=None)) as side:
            runner = copy.copy(self.runner)
            runner.side_ledger = side
            with mock.patch.object(runner, '_identity'), mock.patch.object(runner, 'job_mirror'), mock.patch('proctor.supervisor.Supervisor.step_publish', return_value='ordinary') as publish:
                self.assertEqual(runner.step_publish(job, self.project), 'ordinary')
                publish.assert_called_once()
            # Partial, malformed pins still hold even on a reconstructed
            # instance without opt-in; no parsing can turn them into permission.
            side.execute('CREATE TABLE lab_join_results (job TEXT, checks TEXT)')
            side.execute('INSERT INTO lab_join_results VALUES (?,?)', (job['id'], 'not json'))
            with mock.patch.object(runner, 'job_mirror', side_effect=AssertionError('unexpected mirror')), mock.patch('proctor.supervisor.Supervisor.step_publish') as publish:
                runner.step_publish(job, self.project)
                runner.advance(dict(job, step='publish'))
                publish.assert_not_called()
        # A malformed evidence schema is ambiguous and therefore also held.
        with closing(sqlite3.connect(':memory:', isolation_level=None)) as side:
            runner = copy.copy(self.runner)
            runner.side_ledger = side
            side.execute('CREATE TABLE lab_join_launches (wrong_column TEXT)')
            with mock.patch('proctor.supervisor.Supervisor.step_publish') as publish:
                runner.step_publish(job, self.project)
                publish.assert_not_called()

    def test_two_candidates_are_frozen_and_validated(self):
        self.project_file.write_text('prepare = ["true"]\n' + self.project_file.read_text())
        self.project_file.write_text(self.project_file.read_text() + "\n[[checks]]\nname = \"clean\"\ncommand = \"if [ -e $HOME/hold-check ]; then touch $HOME/check-ready; while [ ! -e $HOME/release-check ]; do sleep 0.02; done; fi; git diff --quiet && git diff --cached --quiet && test -f left.txt && test -f right.txt && test ! -e $HOME/fail-check\"\nrequired = true\n")
        project = common.load_project("example")
        self.runner = self.make_runner(PairProof(self.definition, project, self.base, self.ids))
        self.runner.enable_sibling_join_evidence(self.ids)
        self.settings["harness"] = {"claude_binary": "/nonexistent/claude"}
        self.settings["runner"]["uid"] = 1000
        adapter = CandidateDocker(Path(self.tmp.name), {jid: db.meta(db.job(self.conn, jid))["role"] for jid in self.ids})
        self.addCleanup(adapter.close)
        with mock.patch("grp.getgrnam", side_effect=KeyError("proctor")), mock.patch("proctor.supervisor.proctor_gid", return_value=12345), mock.patch("proctor.supervisor.docker", side_effect=adapter), mock.patch("proctor.supervisor.docker_daemon_id", return_value="offline-daemon"):
            self.runner.tick()
            self.dispatch()
            self.runner.tick()
            for cid in adapter.starts:
                self.assertEqual(adapter.children[cid].wait(timeout=10), 0)
            self.runner.tick()
            for jid in self.ids:
                baseline = self.conn.execute("SELECT commit_sha,exit_code,status,required FROM checks WHERE job_id=? AND stage=?", (jid, "baseline")).fetchall()
                self.assertEqual([tuple(c) for c in baseline], [(self.base, 0, "pass", 1)])
                self.assertNotIn('lab_launch', json.loads((self.runner.jdir(jid) / 'out/baseline/checks.json').read_text()))
            workers = adapter.starts[2:]
            self.assertEqual(len(workers), 2)
            deadline = time.monotonic() + 10
            ready = [self.runner.jdir(jid) / "out/worker-r0/ready" for jid in self.ids]
            while not all(p.exists() for p in ready) and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(all(p.exists() for p in ready))
            self.assertEqual(len({adapter.children[c].pid for c in workers}), 2)
            for jid in self.ids:
                role = db.meta(db.job(self.conn, jid))["role"]
                work = self.runner.jdir(jid) / "work"
                diff = subprocess.check_output(["git", "-C", str(work), "diff", "--name-only"], text=True).splitlines()
                self.assertEqual(diff, [role + ".txt"])
                self.assertEqual((work / (role + ".txt")).read_bytes(), (role + "-changed").encode())
                status = subprocess.check_output(["git", "-C", str(work), "status", "--porcelain", "--untracked-files=all"], text=True).splitlines()
                self.assertEqual(status, [" M " + role + ".txt"])
            adapter.hold_phases.add('validate-r0')
            for cid in workers:
                adapter.children[cid].stdin.write(b"release\n")
                adapter.children[cid].stdin.flush()
                self.assertEqual(adapter.children[cid].wait(timeout=10), 0)
            self.runner.tick()
            rows = [db.job(self.conn, jid) for jid in self.ids]
            self.assertTrue(all(row["candidate_commit"] for row in rows), [(row["step"], db.meta(row)) for row in rows])
            self.assertEqual([row["step"] for row in rows], ["validate", "validate"])
            self.assertNotEqual(rows[0]["candidate_commit"], rows[1]["candidate_commit"])
            validators = adapter.starts[4:]
            self.assertEqual(len(validators), 2)
            homes = [Path(self.tmp.name) / ('transport-' + cid) for cid in validators]
            # Release barriers even on assertion failure, then let adapter.close
            # reap the translated processes and their shell children.
            def release_validators():
                for home in homes:
                    (home / 'release-check').touch()
                for cid in validators:
                    try:
                        adapter.children[cid].wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        pass
            self.addCleanup(release_validators)
            deadline = time.monotonic() + 10
            while not all((home / 'check-ready').exists() for home in homes) and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(all((home / 'check-ready').exists() for home in homes))
            self.assertTrue(all(adapter.children[cid].poll() is None for cid in validators))
            self.conn.close()
            self.side.close()
            self.conn = sqlite3.connect(self.state / 'db/proctor.db', isolation_level=None)
            self.conn.row_factory = sqlite3.Row
            self.side = sqlite3.connect(Path(self.tmp.name) / 'side.sqlite', isolation_level=None)
            self.addCleanup(self.conn.close)
            self.addCleanup(self.side.close)
            self.runner = self.make_runner(PairProof(self.definition, project, self.base, self.ids))
            self.runner.enable_sibling_join_evidence(self.ids)
            adapter.unknown.add(validators[0])
            self.runner.tick()
            self.assertIn('observation pending', db.job(self.conn, self.ids[0])['reason'])
            self.assertEqual(len(adapter.starts), 6)
            self.assertEqual(self.conn.execute("SELECT count(*) FROM checks WHERE stage='validate-r0'").fetchone()[0], 0)
            self.assertEqual(db.job(self.conn, 'j-third')['state'], 'queued')
            adapter.unknown.clear()
            self.runner.tick()
            self.assertTrue(all(adapter.children[cid].poll() is None for cid in validators))
            self.assertEqual(len(adapter.starts), 6)
            self.assertEqual(self.conn.execute("SELECT count(*) FROM checks WHERE stage='validate-r0'").fetchone()[0], 0)
            for home in homes:
                (home / 'release-check').touch()
            for cid in validators:
                self.assertEqual(adapter.children[cid].wait(timeout=10), 0)
            adapter.hold_phases.clear()

            # Probe real raw runner output at the pre-persistence boundary.
            originals = {jid: (self.runner.jdir(jid) / 'out/validate-r0/checks.json').read_bytes()
                         for jid in self.ids}
            # Launch the same job/phase/SHA again in copied fixture ledgers
            # and a separate output tree. This is a distinct real supervisor
            # attempt and translated check, not a manufactured report.
            jid = self.ids[0]
            alt_root = Path(self.tmp.name) / 'same-sha-replay'
            alt_root.mkdir(mode=0o700)
            shutil.copytree(self.runner.jdir(jid), alt_root / jid)
            replay_adapter = CandidateDocker(alt_root, {jid: db.meta(db.job(self.conn, jid))['role']})
            self.addCleanup(replay_adapter.close)
            with closing(sqlite3.connect(':memory:', isolation_level=None)) as replay_db, closing(sqlite3.connect(':memory:', isolation_level=None)) as replay_side:
                self.conn.backup(replay_db)
                self.side.backup(replay_side)
                replay_db.row_factory = sqlite3.Row
                for name, in replay_side.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='lab_join_launches'").fetchall():
                    replay_side.execute('DROP TRIGGER ' + name)
                replay_side.execute('DELETE FROM lab_join_launches WHERE job=?', (jid,))
                replay_db.execute('UPDATE jobs SET phase_container=NULL WHERE id=?', (jid,))
                shadow = copy.copy(self.runner)
                shadow.conn, shadow.side_ledger = replay_db, replay_side
                shadow.jdir = lambda job_id: alt_root / job_id
                candidate = db.job(replay_db, jid)['candidate_commit']
                with mock.patch('proctor.supervisor.docker', side_effect=replay_adapter):
                    shadow.launch_checks(db.job(replay_db, jid), project, 'validate-r0', candidate)
                    self.assertEqual(len(replay_adapter.starts), 1)
                    replay_cid = replay_adapter.starts[0]
                    self.assertEqual(replay_adapter.children[replay_cid].wait(timeout=10), 0)
                    replay_path = shadow.jdir(jid) / 'out/validate-r0/checks.json'
                    same_sha_replay = replay_path.read_bytes()
                    shadow.step_container(db.job(replay_db, jid), project)
                    self.assertEqual(replay_db.execute("SELECT count(*) FROM checks WHERE job_id=? AND stage='validate-r0'", (jid,)).fetchone()[0], 1)
                replay = json.loads(same_sha_replay)
                original = json.loads(originals[jid])
                self.assertEqual(replay['commit'], original['commit'])
                self.assertEqual(replay['lab_launch']['candidate'], original['lab_launch']['candidate'])
                self.assertNotEqual(replay['lab_launch']['attempt'], original['lab_launch']['attempt'])
                self.assertNotEqual(replay['lab_launch']['launch_id'], original['lab_launch']['launch_id'])
            collect = self.runner.collect_checks
            probed = []
            def probe(job, stage, commit):
                if stage != 'validate-r0':
                    return collect(job, stage, commit)
                path = self.runner.jdir(job['id']) / 'out' / stage / 'checks.json'
                raw = originals[job['id']]
                report = json.loads(raw)
                pin = json.loads(self.side.execute('SELECT binding FROM lab_join_launches WHERE job=?', (job['id'],)).fetchone()[0])
                identity = report['lab_launch']
                self.assertEqual(identity, {k: pin[k] for k in ('job', 'attempt', 'stage', 'candidate', 'launch_id')})
                other = next(j for j in self.ids if j != job['id'])
                variants = [originals[other]]  # unmodified sibling report replay
                if job['id'] == jid:
                    variants.append(same_sha_replay)  # unmodified same-SHA attempt replay
                for key in identity:
                    changed = copy.deepcopy(report)
                    changed['lab_launch'][key] = 'wrong'
                    variants.append(json.dumps(changed).encode())
                extra = copy.deepcopy(report)
                extra['lab_launch']['unexpected'] = 'value'
                variants.append(json.dumps(extra).encode())
                for value in (None, [], {}, 'bad'):
                    changed = copy.deepcopy(report)
                    changed['lab_launch'] = value
                    variants.append(json.dumps(changed).encode())
                changed = copy.deepcopy(report)
                del changed['lab_launch']
                variants.append(json.dumps(changed).encode())
                duplicate_outer = raw.replace(b'{', b'{"lab_launch":{},', 1)
                duplicate_inner = raw.replace(b'"lab_launch": {', b'"lab_launch": {"job":"forged",', 1)
                self.assertNotEqual(duplicate_outer, raw)
                self.assertNotEqual(duplicate_inner, raw)
                variants.extend((duplicate_outer, duplicate_inner))
                try:
                    for bad in variants:
                        path.write_bytes(bad)
                        from proctor import lab_supervisor
                        with mock.patch.object(lab_supervisor, 'read_regular_bytes', wraps=lab_supervisor.read_regular_bytes) as reads:
                            with self.assertRaises(Blocked):
                                collect(job, stage, commit)
                        self.assertEqual([call.args[0] for call in reads.call_args_list], [path])
                        self.assertEqual(self.conn.execute('SELECT count(*) FROM checks WHERE job_id=? AND stage=?', (job['id'], stage)).fetchone()[0], 0)
                        self.assertEqual(self.side.execute('SELECT count(*) FROM lab_join_results WHERE job=?', (job['id'],)).fetchone()[0], 0)
                        self.assertFalse((self.runner.jdir(job['id']) / 'artifacts/checks' / stage).exists())
                finally:
                    path.write_bytes(raw)
                # Matching report bytes are insufficient when the trusted
                # launch or authoritative attempt has changed.
                with closing(sqlite3.connect(':memory:', isolation_level=None)) as trial, closing(sqlite3.connect(':memory:', isolation_level=None)) as trial_side:
                    trial.deserialize(self.conn.serialize())
                    trial_side.deserialize(self.side.serialize())
                    trial.row_factory = sqlite3.Row
                    shadow = copy.copy(self.runner)
                    shadow.conn, shadow.side_ledger = trial, trial_side
                    for name, in trial_side.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='lab_join_launches'").fetchall():
                        trial_side.execute('DROP TRIGGER ' + name)
                    changes = (
                        ('UPDATE jobs SET idem_key=? WHERE id=?', ('forged', job['id'])),
                        ('UPDATE jobs SET meta=? WHERE id=?', (json.dumps({**db.meta(job), 'role': 'forged'}), job['id'])),
                        ('UPDATE jobs SET current_attempt=? WHERE id=?', ('forged', job['id'])),
                        ('UPDATE jobs SET attempt_seq=attempt_seq+1 WHERE id=?', (job['id'],)),
                        ('UPDATE jobs SET candidate_commit=? WHERE id=?', ('f' * 40, job['id'])),
                        ('UPDATE jobs SET round=round+1 WHERE id=?', (job['id'],)),
                        ('UPDATE jobs SET cancel_requested=1 WHERE id=?', (job['id'],)),
                        ('UPDATE jobs SET phase_container=? WHERE id=?', ('still-running', job['id'])),
                        ('UPDATE attempts SET kind=? WHERE id=?', ('worker-r0', pin['attempt'])),
                        ('UPDATE attempts SET status=? WHERE id=?', ('lost', pin['attempt'])),
                        ('UPDATE attempts SET exit_code=1 WHERE id=?', (pin['attempt'],)),
                        ('UPDATE attempts SET ended_at=NULL WHERE id=?', (pin['attempt'],)),
                    )
                    for sql, args in changes:
                        with self.subTest(launch_drift=sql), rollback_savepoint(trial):
                            trial.execute(sql, args)
                            with mock.patch.object(shadow, 'mkdir', side_effect=AssertionError('unexpected persistence')):
                                with self.assertRaises(Blocked):
                                    LabSupervisor.collect_checks(shadow, db.job(trial, job['id']), stage, commit)
                            self.assertEqual(trial.execute('SELECT count(*) FROM checks WHERE job_id=? AND stage=?', (job['id'], stage)).fetchone()[0], 0)
                    for field in ('job', 'idem_key', 'role', 'base', 'attempt', 'stage', 'candidate', 'launch_id', 'policy'):
                        with self.subTest(pin_drift=field), rollback_savepoint(trial_side):
                            altered = copy.deepcopy(pin)
                            altered[field] = 'wrong'
                            trial_side.execute('UPDATE lab_join_launches SET binding=? WHERE job=?', (json.dumps(altered), job['id']))
                            with mock.patch.object(shadow, 'mkdir', side_effect=AssertionError('unexpected persistence')):
                                with self.assertRaises(Blocked):
                                    LabSupervisor.collect_checks(shadow, db.job(trial, job['id']), stage, commit)
                            self.assertEqual(trial.execute('SELECT count(*) FROM checks WHERE job_id=? AND stage=?', (job['id'], stage)).fetchone()[0], 0)
                    with rollback_savepoint(trial_side):
                        trial_side.execute('DELETE FROM lab_join_launches WHERE job=?', (job['id'],))
                        with self.assertRaises(Blocked):
                            LabSupervisor.collect_checks(shadow, db.job(trial, job['id']), stage, commit)
                probed.append(job['id'])
                return collect(job, stage, commit)
            # Complete only the first validator, then exercise actual scheduler
            # ticks while the sibling is still observed as pending.
            adapter.unknown.add(validators[1])
            with mock.patch.object(self.runner, 'collect_checks', side_effect=probe):
                self.runner.tick()
                self.assertEqual(probed, [self.ids[0]])
                self.assertEqual(db.job(self.conn, self.ids[0])['step'], 'publish')
                self.assertEqual(db.job(self.conn, self.ids[1])['step'], 'validate')
                refs = {jid: subprocess.check_output(['git', '--git-dir', str(self.runner.job_mirror(db.job(self.conn, jid))), 'show-ref']) for jid in self.ids}
                requests = [tuple(r) for r in self.conn.execute('SELECT * FROM requests ORDER BY id')]
                artifacts = {jid: sorted(str(p.relative_to(self.state)) for p in self.state.rglob('*') if p.is_file() and (p.suffix == '.bundle' or p.name == 'candidate.patch')) for jid in self.ids}
                restarted = self.make_runner(PairProof(self.definition, project, self.base, self.ids))
                # Block the dangerous method during RED: no publication is ever
                # actually attempted, but an invocation still fails the test.
                with mock.patch('proctor.supervisor.Supervisor.step_publish', side_effect=AssertionError('unexpected publication')) as publish:
                    restarted.tick()  # durable hold without re-enabling
                    restarted.enable_sibling_join_evidence(self.ids)
                    restarted.tick()  # and with explicit opt-in
                    publish.assert_not_called()
                self.assertEqual(db.job(self.conn, self.ids[0])['step'], 'publish')
                self.assertEqual(db.job(self.conn, self.ids[1])['step'], 'validate')
                self.assertEqual(db.job(self.conn, 'j-third')['state'], 'queued')
                self.assertEqual(len(adapter.starts), 6)
                self.assertEqual(requests, [tuple(r) for r in self.conn.execute('SELECT * FROM requests ORDER BY id')])
                self.assertEqual(refs, {jid: subprocess.check_output(['git', '--git-dir', str(self.runner.job_mirror(db.job(self.conn, jid))), 'show-ref']) for jid in self.ids})
                self.assertEqual(artifacts, {jid: sorted(str(p.relative_to(self.state)) for p in self.state.rglob('*') if p.is_file() and (p.suffix == '.bundle' or p.name == 'candidate.patch')) for jid in self.ids})
                adapter.unknown.clear()
                self.runner.tick()
            self.assertCountEqual(probed, self.ids)
            rows = [db.job(self.conn, jid) for jid in self.ids]
            self.assertEqual([(r["state"], r["step"]) for r in rows], [("publishing", "publish"), ("publishing", "publish")])
            self.assertEqual(len(adapter.starts), 6)
            self.assertEqual(len(set(adapter.starts)), 6)
            validate_runs = [call for call in adapter.invocations if call[0] == "validate-r0"]
            self.assertEqual(len(validate_runs), 2)
            self.assertEqual({(v[1], v[2]) for v in validate_runs}, {(r["id"], r["candidate_commit"]) for r in rows})
            self.assertEqual(db.job(self.conn, "j-third")["state"], "queued")
            # Once both results are sealed, further real ticks still cannot
            # publish, repeat validation, or disturb the evidence for a join.
            before_rows = {table: [tuple(r) for r in self.conn.execute('SELECT * FROM ' + table)] for table in ('requests', 'checks', 'attempts')}
            before_seals = {table: [tuple(r) for r in self.side.execute('SELECT * FROM ' + table)] for table in ('lab_join_launches', 'lab_join_results')}
            before_refs = {r['id']: subprocess.check_output(['git', '--git-dir', str(self.runner.job_mirror(r)), 'show-ref']) for r in rows}
            before_files = sorted(str(p.relative_to(self.state)) for p in self.state.rglob('*') if p.is_file() and (p.suffix == '.bundle' or p.name == 'candidate.patch'))
            with mock.patch('proctor.supervisor.Supervisor.step_publish', side_effect=AssertionError('unexpected publication')) as publish:
                self.runner.tick()
                self.runner.tick()
                publish.assert_not_called()
            self.assertEqual(before_rows, {table: [tuple(r) for r in self.conn.execute('SELECT * FROM ' + table)] for table in before_rows})
            self.assertEqual(before_seals, {table: [tuple(r) for r in self.side.execute('SELECT * FROM ' + table)] for table in before_seals})
            self.assertEqual(before_refs, {r['id']: subprocess.check_output(['git', '--git-dir', str(self.runner.job_mirror(r)), 'show-ref']) for r in rows})
            self.assertEqual(before_files, sorted(str(p.relative_to(self.state)) for p in self.state.rglob('*') if p.is_file() and (p.suffix == '.bundle' or p.name == 'candidate.patch')))
            self.assertEqual(len(adapter.starts), 6)
            self.assertEqual(db.job(self.conn, 'j-third')['state'], 'queued')
            # Cancellation remains available even when publication is held.
            with self.copied_state('cancel-hold') as trial:
                shadow = copy.copy(self.runner)
                shadow.conn = trial
                trial.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (self.ids[0],))
                with mock.patch.object(shadow, 'export', return_value=None), mock.patch.object(shadow, 'notify'), mock.patch.object(shadow, 'write_summary'):
                    shadow.tick()
                self.assertEqual(db.job(trial, self.ids[0])['state'], 'cancelled')
            for row in rows:
                checks = self.conn.execute("SELECT commit_sha,exit_code,status,required FROM checks WHERE job_id=? AND stage=?", (row["id"], "validate-r0")).fetchall()
                self.assertEqual([tuple(c) for c in checks], [(row["candidate_commit"], 0, "pass", 1)])
                mirror = self.runner.job_mirror(row)
                actual = subprocess.check_output(["git", "--git-dir", str(mirror), "rev-parse", "refs/proctor/"+row["id"]+"/r0"], text=True).strip()
                self.assertEqual(actual, row["candidate_commit"])
                role = db.meta(row)["role"]
                other = "right" if role == "left" else "left"
                for name, expected in ((role, (role + "-changed").encode()), (other, other.encode())):
                    data = subprocess.check_output(["git", "--git-dir", str(mirror), "show", actual + ":" + name + ".txt"])
                    self.assertEqual(data, expected)
                work = next(v[3] for v in validate_runs if v[1] == row["id"])
                self.assertEqual(subprocess.check_output(["git", "-C", work, "rev-parse", "HEAD"], text=True).strip(), actual)
                self.assertEqual((Path(work) / (role + ".txt")).read_bytes(), (role + "-changed").encode())

            # Import each exact frozen ref into a separate owner-private bare
            # repository; do not publish or land on the source branch.
            repo = Path(self.tmp.name) / "join.git"
            subprocess.run(["git", "init", "--bare", "-q", str(repo)], check=True)
            repo.chmod(0o700)
            def git(*args, input=None, env=None):
                return subprocess.check_output(["git", "--git-dir", str(repo), *args], input=input, env=env).strip()
            by_role = {db.meta(r)["role"]: r for r in rows}
            for role, row in by_role.items():
                ref = "refs/proctor/" + row["id"] + "/r0"
                subprocess.run(["git", "--git-dir", str(repo), "fetch", "-q", "--no-tags", str(self.runner.job_mirror(row)), ref + ":refs/heads/" + role], check=True)
                self.assertEqual(git("rev-parse", "refs/heads/" + role).decode(), row["candidate_commit"])
            git("update-ref", "refs/heads/main", self.base)
            left, right = (by_role[r]["candidate_commit"] for r in ("left", "right"))
            args = (str(repo), self.base, "refs/heads/left", left, ["left.txt"], "refs/heads/right", right, ["right.txt"], "refs/proctor/lab/combined")
            with self.assertRaises(lab_join.JoinError):
                lab_join.join(*args[:3], right, *args[4:])
            # Bind each successful validation to its original launch policy and
            # current private ref, before computing the synthetic merge.
            self.runner.verify_sibling_join_evidence(self.ids)
            # Pre-upgrade or malformed pins must not be grandfathered into
            # the join gate as if their reports had been launch-bound.
            with closing(sqlite3.connect(':memory:', isolation_level=None)) as old_side:
                self.side.backup(old_side)
                shadow = copy.copy(self.runner)
                shadow.side_ledger = old_side
                for name, in old_side.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='lab_join_launches'").fetchall():
                    old_side.execute('DROP TRIGGER ' + name)
                for nonce in (None, '', 'bad', 7):
                    with self.subTest(old_launch_id=nonce), rollback_savepoint(old_side):
                        jid = self.ids[0]
                        pin = json.loads(old_side.execute('SELECT binding FROM lab_join_launches WHERE job=?', (jid,)).fetchone()[0])
                        if nonce is None:
                            del pin['launch_id']
                        else:
                            pin['launch_id'] = nonce
                        old_side.execute('UPDATE lab_join_launches SET binding=? WHERE job=?', (json.dumps(pin), jid))
                        with self.assertRaises(Blocked):
                            shadow.verify_sibling_join_evidence(self.ids)
                with rollback_savepoint(old_side):
                    jid = self.ids[0]
                    raw_pin = old_side.execute('SELECT binding FROM lab_join_launches WHERE job=?', (jid,)).fetchone()[0]
                    old_side.execute('UPDATE lab_join_launches SET binding=? WHERE job=?',
                                     (raw_pin.replace('{', '{"job":"forged",', 1), jid))
                    with self.assertRaises(Blocked):
                        shadow.verify_sibling_join_evidence(self.ids)
            verified_args = (by_role["left"]["id"], by_role["right"]["id"], str(repo),
                             "refs/heads/left", "refs/heads/right", "refs/proctor/lab/combined")
            # Mutate only request rows in a disposable ledger. Exercise the real
            # join entry point, not its admission helper in isolation.
            with self.copied_state('sync-join-drift') as trial, closing(sqlite3.connect(':memory:', isolation_level=None)) as side_copy:
                self.side.backup(side_copy)
                shadow = copy.copy(self.runner)
                shadow.conn, shadow.side_ledger = trial, side_copy
                self.assertTrue(shadow.verify_sibling_join_evidence(self.ids))
                request_ids = json.loads(trial.execute('SELECT requests FROM running_pair_binding').fetchone()[0])
                tables = ('jobs', 'attempts', 'checks', 'requests', 'running_pair_binding',
                          'running_pair_consumed', 'lab_sync_evidence', 'workflow_accounting_receipts', 'workflow_disk_claims')
                side_tables = ('lab_join_launches', 'lab_join_results', 'lab_verified_joins')
                for jid, rid in zip(self.ids, request_ids):
                    request = trial.execute('SELECT * FROM requests WHERE id=?', (rid,)).fetchone()
                    result = json.loads(request['result'])
                    mutations = [
                        ('status', 'UPDATE requests SET status=? WHERE id=?', ('running', rid)),
                        ('kind', 'UPDATE requests SET kind=? WHERE id=?', ('publish', rid)),
                        ('job', 'UPDATE requests SET job_id=? WHERE id=?', ('foreign', rid)),
                        ('payload', 'UPDATE requests SET payload=? WHERE id=?', (json.dumps({'project': 'wrong'}), rid)),
                        ('payload-extra', 'UPDATE requests SET payload=? WHERE id=?', (json.dumps({'project': project['id'], 'extra': 1}), rid)),
                        ('payload-duplicate', 'UPDATE requests SET payload=? WHERE id=?', ('{"project":"wrong","project":' + json.dumps(project['id']) + '}', rid)),
                        ('result-head', 'UPDATE requests SET result=? WHERE id=?', (json.dumps({**result, 'head': '0' * 40}), rid)),
                        ('result-bundle', 'UPDATE requests SET result=? WHERE id=?', (json.dumps({**result, 'bundle': result['bundle'] + '-wrong'}), rid)),
                        ('result-remote', 'UPDATE requests SET result=? WHERE id=?', (json.dumps({**result, 'remote': 'wrong'}), rid)),
                        ('result-extra', 'UPDATE requests SET result=? WHERE id=?', (json.dumps({**result, 'extra': 1}), rid)),
                        ('result-missing', 'UPDATE requests SET result=? WHERE id=?', (json.dumps({k: v for k, v in result.items() if k != 'remote'}), rid)),
                        ('result-duplicate', 'UPDATE requests SET result=? WHERE id=?', ('{"head":"wrong",' + request['result'][1:], rid)),
                        ('duplicate-sync', 'INSERT INTO requests(kind,job_id,payload,status,created_at,result) SELECT kind,job_id,payload,status,created_at,result FROM requests WHERE id=?', (rid,)),
                        ('missing', 'DELETE FROM requests WHERE id=?', (rid,)),
                    ]
                    for name, sql, params in mutations:
                        with self.subTest(sync_request_drift=(jid, name)), rollback_savepoint(trial):
                            trial.execute(sql, params)
                            before = {table: [tuple(r) for r in trial.execute('SELECT * FROM ' + table)] for table in tables}
                            side_before = {table: [tuple(r) for r in side_copy.execute('SELECT * FROM ' + table)] for table in side_tables}
                            refs, starts = git('show-ref'), len(adapter.starts)
                            with mock.patch('proctor.lab_join.join', side_effect=AssertionError('unexpected join')) as join_call:
                                with self.assertRaises(Blocked):
                                    shadow.join_verified_siblings(*verified_args)
                                join_call.assert_not_called()
                            self.assertEqual(before, {table: [tuple(r) for r in trial.execute('SELECT * FROM ' + table)] for table in tables})
                            self.assertEqual(side_before, {table: [tuple(r) for r in side_copy.execute('SELECT * FROM ' + table)] for table in side_tables})
                            self.assertEqual(refs, git('show-ref'))
                            self.assertEqual(starts, len(adapter.starts))
                # Simulate unavailable immutable evidence at the read boundary,
                # without disabling or modifying its triggers or ledger rows.
                class MissingEvidence:
                    def __init__(self, conn, table):
                        self.conn, self.table, self.intercepted = conn, table, 0

                    def __getattr__(self, name):
                        return getattr(self.conn, name)

                    def execute(self, sql, params=()):
                        if sql.startswith('SELECT job,request') and (' FROM ' + self.table + ' ') in sql:
                            self.intercepted += 1
                            return self.conn.execute('SELECT * FROM (' + sql + ') WHERE 0', params)
                        return self.conn.execute(sql, params)

                for table in ('running_pair_consumed', 'lab_sync_evidence'):
                    with self.subTest(unavailable_evidence=table):
                        missing = MissingEvidence(trial, table)
                        shadow.conn = missing
                        refs, starts = git('show-ref'), len(adapter.starts)
                        before = {name: [tuple(r) for r in trial.execute('SELECT * FROM ' + name)] for name in tables}
                        side_before = {name: [tuple(r) for r in side_copy.execute('SELECT * FROM ' + name)] for name in side_tables}
                        with mock.patch('proctor.lab_join.join', side_effect=AssertionError('unexpected join')) as join_call:
                            with self.assertRaises(Blocked):
                                shadow.join_verified_siblings(*verified_args)
                            join_call.assert_not_called()
                        self.assertGreater(missing.intercepted, 0)
                        self.assertEqual(before, {name: [tuple(r) for r in trial.execute('SELECT * FROM ' + name)] for name in tables})
                        self.assertEqual(side_before, {name: [tuple(r) for r in side_copy.execute('SELECT * FROM ' + name)] for name in side_tables})
                        self.assertEqual((refs, starts), (git('show-ref'), len(adapter.starts)))
                shadow.conn = trial
                # Fingerprint mismatch is checked at the dispatch transfer read.
                with mock.patch('proctor.lab_sync.transfer_evidence', return_value=('wrong', 1, '0' * 64)) as fingerprint, mock.patch('proctor.lab_join.join', side_effect=AssertionError('unexpected join')) as join_call:
                    with self.assertRaises(Blocked):
                        shadow.join_verified_siblings(*verified_args)
                    fingerprint.assert_called()
                    join_call.assert_not_called()
            # Corrupt only a copy of otherwise immutable admission evidence.
            with closing(sqlite3.connect(":memory:", isolation_level=None)) as trial:
                trial.row_factory = sqlite3.Row
                self.conn.backup(trial)
                shadow = copy.copy(self.runner)
                shadow.conn = trial
                for name, in trial.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name IN ('running_pair_binding','workflow_accounting_receipts')").fetchall():
                    trial.execute("DROP TRIGGER " + name)
                original = json.loads(trial.execute("SELECT binding FROM running_pair_binding").fetchone()[0])
                for scenario in ("source", "identities", "settings_hash", "definition_binding", "disk_policy", "extra", "settings", "fresh_settings", "definition", "accounting", "disk_claim", "requests", "missing_check", "source_inode"):
                    with self.subTest(gate_drift=scenario), rollback_savepoint(trial):
                        shadow.settings = copy.deepcopy(self.runner.settings)
                        shadow.verify_pair = copy.copy(self.runner.verify_pair)
                        binding = copy.deepcopy(original)
                        if scenario == "source":
                            binding["source"][2] += 1
                        elif scenario == "identities":
                            binding["identities"][self.ids[0]]["job"] = "wrong"
                        elif scenario == "settings_hash":
                            binding["settings_sha256"] = "0" * 64
                        elif scenario == "definition_binding":
                            binding["definition"]["nodes"][0]["title"] += " drift"
                        elif scenario == "disk_policy":
                            binding["disk_policy"] = None
                        elif scenario == "extra":
                            binding["unexpected"] = True
                        elif scenario == "settings":
                            shadow.settings["runner"]["uid"] += 1
                        elif scenario == "definition":
                            shadow.verify_pair.definition = copy.deepcopy(shadow.verify_pair.definition)
                            shadow.verify_pair.definition["nodes"][0]["title"] += " drift"
                        elif scenario == "accounting":
                            trial.execute("DELETE FROM workflow_accounting_receipts WHERE job=?", (self.ids[0],))
                        elif scenario == "disk_claim":
                            trial.execute("DELETE FROM workflow_disk_claims WHERE job=?", (self.ids[0],))
                        elif scenario == "requests":
                            trial.execute("UPDATE running_pair_binding SET requests=?", (json.dumps([1, 1]),))
                        elif scenario == "missing_check":
                            trial.execute("DELETE FROM checks WHERE job_id=? AND stage=?", (self.ids[0], "validate-r0"))
                        trial.execute("UPDATE running_pair_binding SET binding=?", (json.dumps(binding, sort_keys=True, separators=(",", ":")),))
                        tables = ("jobs", "attempts", "checks", "requests", "running_pair_binding", "workflow_accounting_receipts", "workflow_disk_claims")
                        before = {table: [tuple(r) for r in trial.execute("SELECT * FROM " + table)] for table in tables}
                        refs = git("show-ref")
                        side_before = {table: self.side.execute("SELECT * FROM " + table).fetchall() for table in ("lab_join_launches", "lab_join_results")}
                        starts = len(adapter.starts)
                        fresh_settings = copy.deepcopy(self.runner.settings)
                        if scenario == "fresh_settings":
                            fresh_settings["runner"]["uid"] += 1
                        from proctor import pair_proof
                        identity = pair_proof._source_identity
                        source = list(self.runner.verify_pair._source_pin)
                        source[2] += 1
                        source_patch = (mock.patch.object(pair_proof, "_source_identity", return_value=tuple(source)) if scenario == "source_inode" else mock.patch.object(pair_proof, "_source_identity", wraps=identity))
                        with source_patch, mock.patch("proctor.supervisor.load_settings", return_value=fresh_settings), mock.patch("proctor.lab_join.join") as joined_call:
                            with self.assertRaises(Blocked):
                                shadow.join_verified_siblings(*verified_args)
                            joined_call.assert_not_called()
                        self.assertEqual(git("show-ref"), refs)
                        self.assertEqual(len(adapter.starts), starts)
                        self.assertEqual(side_before, {table: self.side.execute("SELECT * FROM " + table).fetchall() for table in side_before})
                        self.assertEqual(before, {table: [tuple(r) for r in trial.execute("SELECT * FROM " + table)] for table in tables})
            # Drift tests operate on a copied ledger, never the siblings'.
            with closing(sqlite3.connect(':memory:', isolation_level=None)) as trial:
                trial.row_factory = sqlite3.Row
                self.conn.backup(trial)
                shadow = copy.copy(self.runner)
                shadow.conn = trial
                for sql, params in (
                    ("UPDATE jobs SET cancel_requested=1 WHERE id=?", (self.ids[0],)),
                    ("UPDATE jobs SET base_commit=? WHERE id=?", (right, self.ids[0])),
                    ("UPDATE jobs SET candidate_commit=? WHERE id=?", (right, self.ids[0])),
                    ("UPDATE jobs SET current_attempt=? WHERE id=?", ('replayed', self.ids[0])),
                    ("UPDATE attempts SET exit_code=1 WHERE id=?", (rows[0]['current_attempt'],)),
                    ("UPDATE attempts SET kind='worker-r0' WHERE id=?", (rows[0]['current_attempt'],)),
                    ("UPDATE checks SET command=command || ? WHERE job_id=? AND stage=?", (' drift', self.ids[0], 'validate-r0')),
                    ("DELETE FROM checks WHERE job_id=? AND stage=?", (self.ids[0], 'validate-r0')),
                    # Semantically identical check replay with a fresh row ID.
                    ("UPDATE checks SET id=id+10000 WHERE job_id=? AND stage=?", (self.ids[0], 'validate-r0')),
                ):
                    with self.subTest(drift=sql):
                        trial.execute('SAVEPOINT drift_test')
                        trial.execute(sql, params)
                        with self.assertRaises(Blocked):
                            shadow.verify_sibling_join_evidence(self.ids)
                        trial.execute('ROLLBACK TO drift_test')
                        trial.execute('RELEASE drift_test')
            # The independent gate re-reads durable accounting, not just the
            # immutable SQL receipt and the proof object cached by the caller.
            state_path = self.runner.verify_pair.store.path("state.json")
            state_text = state_path.read_text()
            altered = json.loads(state_text)
            altered["submitted"] = [entry for entry in altered["submitted"] if entry.get("job") != self.ids[0]]
            try:
                state_path.write_text(json.dumps(altered))
                before_state = state_path.read_bytes()
                refs = git("show-ref")
                starts = len(adapter.starts)
                with mock.patch("proctor.lab_join.join") as joined_call:
                    with self.assertRaises(Blocked):
                        self.runner.join_verified_siblings(*verified_args)
                    joined_call.assert_not_called()
                self.assertEqual(state_path.read_bytes(), before_state)
                self.assertEqual(git("show-ref"), refs)
                self.assertEqual(len(adapter.starts), starts)
            finally:
                state_path.write_text(state_text)
            # Reconstruct after the source path is replaced by a same-content
            # repository with a different inode; the old admission must not bind.
            held_source = self.source.with_name(self.source.name + "-held")
            replacement = self.source.with_name(self.source.name + "-replacement")
            self.source.rename(held_source)
            try:
                shutil.copytree(held_source, self.source, symlinks=True)
                fresh_proof = PairProof(self.definition, project, self.base, self.ids)
                self.assertNotEqual(fresh_proof._source_pin, self.runner.verify_pair._source_pin)
                reconstructed = self.make_runner(fresh_proof)
                reconstructed.enable_sibling_join_evidence(self.ids)
                reconstructed.settings = self.settings
                refs = git("show-ref")
                with mock.patch("proctor.lab_join.join") as joined_call:
                    with self.assertRaises(Blocked):
                        reconstructed.join_verified_siblings(*verified_args)
                    joined_call.assert_not_called()
                self.assertEqual(git("show-ref"), refs)
            finally:
                if self.source.exists():
                    self.source.rename(replacement)
                held_source.rename(self.source)

            # Recovery holds ambiguous evidence rather than joining or relaunching.
            with closing(sqlite3.connect(":memory:", isolation_level=None)) as side_copy:
                self.side.backup(side_copy)
                for name, in side_copy.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='lab_join_results'").fetchall():
                    side_copy.execute("DROP TRIGGER " + name)
                side_copy.execute("DELETE FROM lab_join_results WHERE job=?", (self.ids[0],))
                recovered = self.make_runner(PairProof(self.definition, project, self.base, self.ids))
                recovered.side_ledger = side_copy
                recovered.enable_sibling_join_evidence(self.ids)
                recovered.settings = self.settings
                before_starts = len(adapter.starts)
                refs = git("show-ref")
                with mock.patch("proctor.lab_join.join") as joined_call:
                    with self.assertRaises(Blocked):
                        recovered.join_verified_siblings(*verified_args)
                    joined_call.assert_not_called()
                self.assertEqual(len(adapter.starts), before_starts)
                self.assertEqual(git("show-ref"), refs)
            # A stale private ref is simulated in a separate bare clone.
            stale = Path(self.tmp.name) / 'stale.git'
            sibling_mirror = self.runner.job_mirror(rows[0])
            subprocess.run(['git', 'clone', '-q', '--bare', '--no-hardlinks', str(sibling_mirror), str(stale)], check=True)
            ref = 'refs/proctor/' + self.ids[0] + '/r0'
            subprocess.run(['git', '--git-dir', str(stale), 'update-ref', ref, self.base], check=True)
            shadow = copy.copy(self.runner)
            shadow.job_mirror = lambda row: stale if row['id'] == self.ids[0] else self.runner.job_mirror(row)
            with self.assertRaises(Blocked):
                shadow.verify_sibling_join_evidence(self.ids)
            empty = copy.deepcopy(project)
            empty['checks'] = []
            shadow = copy.copy(self.runner)
            shadow.project_loader = lambda _: empty
            with self.assertRaises(Blocked):
                shadow.verify_sibling_join_evidence(self.ids)
            for table in ('lab_join_launches', 'lab_join_results'):
                for operation in ('UPDATE', 'REPLACE'):
                    with self.subTest(table=table, operation=operation), self.assertRaises(sqlite3.IntegrityError):
                        if operation == 'UPDATE':
                            self.side.execute(f'UPDATE {table} SET job=job WHERE job=?', (self.ids[0],))
                        else:
                            self.side.execute(f'INSERT OR REPLACE INTO {table} SELECT * FROM {table} WHERE job=?', (self.ids[0],))
            # A reconstructed controller can read the durable pins without
            # relaunching either validation or recollecting its rows.
            restarted = self.make_runner(PairProof(self.definition, project, self.base, self.ids))
            restarted.enable_sibling_join_evidence(self.ids)
            restarted.settings = self.settings
            before_starts = len(adapter.starts)
            self.assertTrue(restarted.verify_sibling_join_evidence(self.ids))
            with self.assertRaises(Blocked):
                restarted.collect_checks(db.job(self.conn, self.ids[0]), 'validate-r0', rows[0]['candidate_commit'])
            self.assertEqual(len(adapter.starts), before_starts)
            # Source policy drift fails closed.
            original_project_text = self.project_file.read_text()
            try:
                self.project_file.write_text(original_project_text.replace('name = "clean"', 'name = "changed"'))
                with self.assertRaises(Blocked):
                    restarted.verify_sibling_join_evidence(self.ids)
            finally:
                self.project_file.write_text(original_project_text)
            self.assertTrue(self.runner.verify_sibling_join_evidence(self.ids))
            verified_args = (by_role['left']['id'], by_role['right']['id'], str(repo),
                             'refs/heads/left', 'refs/heads/right', 'refs/proctor/lab/combined')
            with self.assertRaises(lab_join.JoinError):
                self.runner.join_verified_siblings(verified_args[0], verified_args[1], verified_args[2],
                                                   verified_args[4], verified_args[3], verified_args[5])
            result = self.runner.join_verified_siblings(*verified_args)
            self.assertFalse(result["landing_allowed"])
            self.assertEqual(result["parents"], [left, right])
            self.assertEqual(result["changed_paths"], {"left": ["left.txt"], "right": ["right.txt"]})
            joined = result["commit"]
            self.assertEqual(git("show", "-s", "--format=%P", joined).decode(), left + " " + right)
            for role in ("left", "right"):
                self.assertEqual(git("show", joined + ":" + role + ".txt"), (role + "-changed").encode())
            # Compute the expected combined tree independently from base bytes.
            index_env = dict(os.environ, GIT_INDEX_FILE=str(Path(self.tmp.name) / "independent-index"))
            git("read-tree", self.base, env=index_env)
            for role in ("left", "right"):
                blob = git("hash-object", "-w", "--stdin", input=(role + "-changed").encode(), env=index_env).decode()
                git("update-index", "--add", "--cacheinfo", "100644," + blob + "," + role + ".txt", env=index_env)
            self.assertEqual(git("write-tree", env=index_env).decode(), result["tree"])
            raw_commit = git("cat-file", "commit", joined) + b"\n"
            self.assertEqual(git("hash-object", "-t", "commit", "--stdin", input=raw_commit).decode(), joined)
            self.assertEqual(git("rev-parse", "refs/heads/main").decode(), self.base)
            self.assertEqual(git("rev-parse", "refs/proctor/lab/combined").decode(), joined)

            # Run the same registered candidate spec, not a replacement test,
            # on two disposable independent checkouts of the joined object.
            expected_spec = json.loads((self.runner.jdir(rows[0]['id']) / 'in' / 'checks-validate-r0.json').read_text())
            self.assertEqual(expected_spec, {'prepare': project['prepare'], 'checks': project['checks']})
            other_spec = json.loads((self.runner.jdir(rows[1]['id']) / 'in' / 'checks-validate-r0.json').read_text())
            self.assertEqual(other_spec, expected_spec)
            before_siblings = {table: [tuple(r) for r in self.conn.execute(f'SELECT * FROM {table} WHERE '+('id' if table == 'jobs' else 'job_id')+' IN (?,?) ORDER BY 1', self.ids)] for table in ('jobs', 'attempts', 'checks')}
            # Failure and success use separate disposable ledger histories;
            # one pair run cannot own two validation jobs.
            jid = self.runner.joined_validation_id(self.runner, joined)
            original_conn, original_side, original_runner = self.conn, self.side, self.runner
            with self.copied_state('joined-failure-state') as trial, closing(sqlite3.connect(':memory:', isolation_level=None)) as side:
                original_side.backup(side)
                self.conn, self.side, self.runner = trial, side, copy.copy(original_runner)
                self.runner.conn, self.runner.side_ledger = trial, side
                try:
                    bad_work, bad = self.run_supervised_join_checks(adapter, repo, joined, project, rows[0], True)
                finally:
                    self.conn, self.side, self.runner = original_conn, original_side, original_runner
            shutil.rmtree(self.root / jid)
            shutil.rmtree(self.runner.jdir(jid))
            (Path(self.tmp.name) / (jid + '.bundle')).unlink()
            good_work, good = self.run_supervised_join_checks(adapter, repo, joined, project, rows[0], False)
            after_siblings = {table: [tuple(r) for r in self.conn.execute(f'SELECT * FROM {table} WHERE '+('id' if table == 'jobs' else 'job_id')+' IN (?,?) ORDER BY 1', self.ids)] for table in ('jobs', 'attempts', 'checks')}
            self.assertEqual(after_siblings, before_siblings)
            self.assertEqual(self.conn.execute('SELECT count(*) FROM requests WHERE job_id=?', (jid,)).fetchone()[0], 0)
            self.assertNotEqual(good_work.stat().st_ino, bad_work.stat().st_ino)
            for work, report in ((good_work, good), (bad_work, bad)):
                self.assertEqual(subprocess.check_output(['git', '-C', str(work), 'rev-parse', 'HEAD'], text=True).strip(), joined)
                self.assertEqual(report['commit'], joined)
                self.assertEqual([(c['name'], c['command'], c['required']) for c in report['checks']],
                                 [(c['name'], c['command'], c['required']) for c in expected_spec['checks']])
                for role in ('left', 'right'):
                    self.assertEqual((work / (role + '.txt')).read_bytes(), (role + '-changed').encode())
            self.assertEqual([(c['status'], c['exit']) for c in good['checks']], [('pass', 0)])
            self.assertEqual([(c['status'], c['exit']) for c in bad['checks']], [('fail', 1)])
            self.assertEqual(git('rev-parse', 'refs/heads/main').decode(), self.base)
            self.assertEqual(git('rev-parse', 'refs/proctor/lab/combined').decode(), joined)
