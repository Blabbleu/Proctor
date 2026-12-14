import argparse
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from proctor import common, db, orch, workflow

ROOT = Path(__file__).resolve().parents[1]


class WorkflowSkillPinTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        shutil.copytree(ROOT / "config", self.root / "etc")
        project = self.root / "etc/projects/example/project.toml"
        project.write_text(project.read_text().replace("enabled = false", "enabled = true") +
                           "\n[roles.backend]\nbrief = \"orchestrator.md\"\npaths = [\"src/*\"]\n")
        self.state = self.root / "state"
        (self.state / "db").mkdir(parents=True)
        self.dbpath = self.state / "db/proctor.db"
        self.conn = sqlite3.connect(self.dbpath, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.addCleanup(self.conn.close)
        self.definition = workflow.read_definition(ROOT / "tests/fixtures/workflow-diamond.json")
        self.pin = hashlib.sha256((ROOT / "skills/manifest.json").read_bytes()).hexdigest()
        self.definition["skill_manifest_sha256"] = self.pin
        self.path = self.root / "workflow.json"
        self.path.write_text(json.dumps(self.definition))
        self.env = dict(os.environ, PROCTOR_ETC=str(self.root / "etc"), PROCTOR_STATE=str(self.state))
        self.etc_patch = mock.patch.object(common, "ETC", self.root / "etc")
        self.state_patch = mock.patch.object(common, "STATE", self.state)
        self.etc_patch.start(); self.state_patch.start()
        self.addCleanup(self.etc_patch.stop); self.addCleanup(self.state_patch.stop)

    def dispatch(self, command, node="foundation"):
        out = io.StringIO()
        with redirect_stdout(out):
            workflow.dispatch(argparse.Namespace(workflow_cmd=command, definition=str(self.path), node=node), self.conn)
        return json.loads(out.getvalue())

    def counts(self):
        state = orch.Store("example").snapshot(init=False)
        return self.conn.execute("select count(*) from jobs").fetchone()[0], len(state["submitted"])


    def evidence_connection(self):
        conn = sqlite3.connect(":memory:", isolation_level=None)
        conn.row_factory = sqlite3.Row
        self.conn.backup(conn)
        self.addCleanup(conn.close)
        return conn

    def corrupt_evidence(self, conn, kind, jid, pending=None):
        if kind == "metadata":
            original = conn.execute("SELECT meta FROM jobs WHERE id=?", (jid,)).fetchone()[0]
            bad = original.replace("{", "{\"workflow_skill_manifest_sha256\": \"" + "f" * 64 + "\", ", 1)
            conn.execute("UPDATE jobs SET meta=? WHERE id=?", (bad, jid))
        elif kind.startswith("receipt"):
            from proctor import workflow_recovery
            workflow_recovery.receipts(conn)
            conn.execute("CREATE TEMP TABLE workflow_accounting_receipts AS SELECT * FROM main.workflow_accounting_receipts")
            if pending is not None:
                values = ("example", pending["key"], jid, pending["ts"], pending["lane"], pending["payload"], pending["nonce"])
                conn.execute("INSERT INTO temp.workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)", values)
            if kind == "receipt_duplicate":
                conn.execute("INSERT INTO temp.workflow_accounting_receipts SELECT * FROM temp.workflow_accounting_receipts")
            else:
                conn.execute("UPDATE temp.workflow_accounting_receipts SET nonce=\"bad\"")
        else:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(jobs)")]
            values = ["id || \"-duplicate\"" if c == "id" else c for c in cols]
            conn.execute("INSERT INTO jobs SELECT " + ",".join(values) + " FROM jobs WHERE id=?", (jid,))

    def test_same_node_replay_rejects_ambiguous_evidence(self):
        first = self.dispatch("advance")
        original_conn = self.conn
        for kind in ("metadata", "receipt_duplicate", "receipt_malformed", "job_duplicate"):
            with self.subTest(kind=kind):
                self.conn = self.evidence_connection()
                try:
                    self.corrupt_evidence(self.conn, kind, first["id"])
                    with self.assertRaises(SystemExit): self.dispatch("advance")
                    self.assertEqual(len(orch.Store("example").snapshot(init=False)["submitted"]), 1)
                finally:
                    self.conn = original_conn
        self.assertEqual(self.dispatch("advance")["id"], first["id"])

    def interrupted_evidence(self, kind):
        from proctor import workflow_recovery
        original_submit = orch.submit_as_orchestrator
        def interrupted(*args, **kwargs):
            original_submit(*args, **kwargs)
            raise RuntimeError("interrupted")
        with mock.patch.object(orch, "submit_as_orchestrator", side_effect=interrupted):
            with self.assertRaisesRegex(RuntimeError, "interrupted"): self.dispatch("advance")
        store = orch.Store("example")
        saved = store.snapshot(init=False)
        jid = self.conn.execute("SELECT id FROM jobs").fetchone()[0]
        conn = self.evidence_connection()
        self.corrupt_evidence(conn, kind, jid, saved["workflow_pending"])
        with self.assertRaises(workflow.WorkflowError):
            workflow_recovery.reconcile(self.definition, "foundation", conn)
        self.assertEqual(store.snapshot(init=False), saved)
        self.assertEqual(workflow_recovery.reconcile(self.definition, "foundation", self.conn)["result"], "recovered")
        self.assertEqual(self.counts(), (1, 1))

    def test_interrupted_duplicate_metadata(self): self.interrupted_evidence("metadata")
    def test_interrupted_duplicate_receipt(self): self.interrupted_evidence("receipt_duplicate")
    def test_interrupted_malformed_receipt(self): self.interrupted_evidence("receipt_malformed")
    def test_interrupted_duplicate_job(self): self.interrupted_evidence("job_duplicate")

    def test_cli_skill_identity_is_read_only_and_bounded(self):
        # A disposable package gives the real CLI its own mutable checkout bundle.
        release = self.root / 'cli-release'
        shutil.copytree(ROOT / 'proctor', release / 'proctor', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT / 'skills', release / 'skills')
        env = dict(self.env, PYTHONPATH=str(release))
        manifest = release / 'skills/manifest.json'
        version = json.loads(manifest.read_text())['version']
        secret = 'PRIVATE_SENTINEL_PATH_POLICY'
        key = workflow.node_key(workflow.definition_hash(self.definition), 'foundation')
        meta = json.dumps({'workflow_skill_manifest_sha256': self.pin, 'private': secret})
        self.conn.execute('INSERT INTO jobs (id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)',
                          ('synthetic-job', 'example', 'synthetic', 'synthetic', '[]', 'mock', 'queued', key, 1, meta))
        before = self.conn.execute('SELECT * FROM jobs').fetchall()

        def cli(command):
            result = subprocess.run([sys.executable, '-B', '-m', 'proctor.cli', '--json', 'workflow', command, str(self.path)],
                                    cwd=self.root, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(secret, result.stdout + result.stderr)
            self.assertNotIn(str(self.root), result.stdout + result.stderr)
            data = json.loads(result.stdout)
            identity = data['skill_identity']
            self.assertLess(len(json.dumps(identity)), 1024)
            self.assertEqual(set(identity), {'declared_sha256', 'checkout', 'comparison', 'job_metadata'})
            self.assertEqual(self.conn.execute('SELECT * FROM jobs').fetchall(), before)
            return identity

        for command in ('status', 'preview'):
            identity = cli(command)
            self.assertEqual(identity['declared_sha256'], self.pin)
            self.assertEqual(identity['checkout'], {'version': version, 'manifest_sha256': self.pin})
            self.assertEqual(identity['comparison'], 'match')
            self.assertEqual(identity['job_metadata'], {'foundation': 'match', 'left': 'not_submitted',
                                                        'right': 'not_submitted', 'join': 'not_submitted'})
        for ident, value in (('left', self.pin), ('right', 'f' * 64), ('join', None)):
            node_key = workflow.node_key(workflow.definition_hash(self.definition), ident)
            other_meta = json.dumps({'workflow_skill_manifest_sha256': value, 'private': secret})
            self.conn.execute('INSERT INTO jobs (id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)',
                              ('synthetic-' + ident, 'example', 'synthetic', 'synthetic', '[]', 'mock', 'queued', node_key, 1, other_meta))
        before = self.conn.execute('SELECT * FROM jobs').fetchall()
        self.assertEqual(cli('status')['job_metadata'], {'foundation': 'match', 'left': 'match',
                                                        'right': 'mismatch', 'join': 'unverifiable'})
        self.conn.execute("DELETE FROM jobs WHERE id != 'synthetic-job'")
        for bad in ('{', '[]', '{}', json.dumps({'workflow_skill_manifest_sha256': None}),
                    json.dumps({'workflow_skill_manifest_sha256': 'not-a-digest'}),
                    json.dumps({'workflow_skill_manifest_sha256': self.pin, 'padding': 'x' * 70000})):
            with self.subTest(bad_metadata=bad[:40]):
                self.conn.execute('UPDATE jobs SET meta=?', (bad,))
                before = self.conn.execute('SELECT * FROM jobs').fetchall()
                self.assertEqual(cli('status')['job_metadata']['foundation'], 'unverifiable')
        self.conn.execute("UPDATE jobs SET meta=CAST(x'80' AS TEXT)")
        before = self.conn.execute('SELECT id, hex(meta) FROM jobs').fetchall()
        result = subprocess.run([sys.executable, '-B', '-m', 'proctor.cli', '--json', 'workflow', 'status', str(self.path)],
                                cwd=self.root, env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['skill_identity']['job_metadata']['foundation'], 'unverifiable')
        self.assertEqual(self.conn.execute('SELECT id, hex(meta) FROM jobs').fetchall(), before)
        self.conn.execute('UPDATE jobs SET meta=?', (meta,))
        self.conn.execute('INSERT INTO jobs SELECT id || "-duplicate", project,title,goal,acceptance,harness,model,state,step,reason,idem_key,created_at,started_at,deadline,finished_at,base_branch,base_commit,candidate_commit,round,infra_retries,attempt_seq,current_attempt,session_id,phase_container,phase_started_at,phase_deadline,kill_reason,cancel_requested,notify,retry_of,image,failure_sig,publication,meta FROM jobs WHERE id=?', ('synthetic-job',))
        before = self.conn.execute('SELECT * FROM jobs').fetchall()
        self.assertEqual(cli('preview')['job_metadata']['foundation'], 'unverifiable')
        with self.assertRaisesRegex(workflow.WorkflowError, 'multiple jobs'):
            workflow.inspect_workflow(self.definition, self.conn)
        preview = self.dispatch('preview')
        self.assertEqual(preview['nodes'][0]['eligibility'], 'ambiguous')
        self.assertIsNone(preview['nodes'][0]['job'])
        self.conn.execute('DELETE FROM jobs WHERE id=?', ('synthetic-job-duplicate',))
        self.conn.execute('UPDATE jobs SET meta=?', (json.dumps({'workflow_skill_manifest_sha256': 'f' * 64, 'private': secret}),))
        before = self.conn.execute('SELECT * FROM jobs').fetchall()
        self.assertEqual(cli('status')['job_metadata']['foundation'], 'mismatch')
        self.conn.execute('UPDATE jobs SET meta=?', ('{"workflow_skill_manifest_sha256":"' + self.pin + '","workflow_skill_manifest_sha256":"' + self.pin + '"}',))
        before = self.conn.execute('SELECT * FROM jobs').fetchall()
        self.assertEqual(cli('preview')['job_metadata']['foundation'], 'unverifiable')
        self.conn.execute('UPDATE jobs SET meta=?', (meta,))
        before = self.conn.execute('SELECT * FROM jobs').fetchall()
        changed = json.loads(manifest.read_text()); changed['version'] = '9.9.9'
        manifest.write_text(json.dumps(changed))
        identity = cli('status')
        self.assertEqual(identity['comparison'], 'drift')
        self.assertEqual(identity['checkout'], {'version': '9.9.9', 'manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest()})
        unpinned = dict(self.definition); unpinned.pop('skill_manifest_sha256')
        self.path.write_text(json.dumps(unpinned))
        identity = cli('preview')
        self.assertEqual(identity['comparison'], 'unpinned')
        self.assertEqual(identity['checkout']['version'], '9.9.9')
        self.assertEqual(identity['job_metadata'], dict.fromkeys(('foundation', 'left', 'right', 'join'), 'not_applicable'))
        self.path.write_text(json.dumps(self.definition))
        changed['version'] = '1' * 4096 + '.2.3'
        manifest.write_text(json.dumps(changed))
        identity = cli('preview')
        self.assertIsNone(identity['checkout']); self.assertEqual(identity['comparison'], 'unverifiable')
        changed['version'] = '9.9.9'
        manifest.write_text(json.dumps(changed))
        ref = release / 'skills/proctor/references/public-interfaces.md'
        ref.write_text(secret)
        identity = cli('preview')
        self.assertIsNone(identity['checkout']); self.assertEqual(identity['comparison'], 'unverifiable')
        ref.unlink()
        self.assertEqual(cli('status')['comparison'], 'unverifiable')
        manifest.unlink()
        self.assertEqual(cli('preview')['comparison'], 'unverifiable')
        unpinned = dict(self.definition); unpinned.pop('skill_manifest_sha256')
        self.path.write_text(json.dumps(unpinned))
        identity = cli('status')
        self.assertIsNone(identity['declared_sha256']); self.assertEqual(identity['comparison'], 'unpinned')
        self.assertIsNone(identity['checkout'])
        self.assertTrue(all(value == 'not_applicable' for value in identity['job_metadata'].values()))

    def test_strict_digest_only_definition(self):
        workflow.validate_definition(self.definition, "example", {"backend": {}})
        for bad in (None, True, "A" * 64, "0" * 63, {"sha256": self.pin}, self.pin + "/path"):
            altered = dict(self.definition, skill_manifest_sha256=bad)
            with self.assertRaises(workflow.WorkflowError):
                workflow.validate_definition(altered, "example", {"backend": {}})
        altered = dict(self.definition, skill_source="/tmp/arbitrary")
        with self.assertRaises(workflow.WorkflowError):
            workflow.validate_definition(altered, "example", {"backend": {}})

    def test_real_dispatch_persists_pin_and_refuses_drift_and_metadata_tamper(self):
        from proctor import skill_pin
        core = self.root / "core"
        shutil.copytree(ROOT / "skills", core)
        with mock.patch.object(skill_pin, "CORE_ROOT", core):
            first = self.dispatch("advance")
            row = self.conn.execute("select meta from jobs where id=?", (first["id"],)).fetchone()
            meta = json.loads(row[0])
            self.assertEqual(meta["workflow_skill_manifest_sha256"], self.pin)
            self.assertEqual(self.dispatch("advance")["id"], first["id"])
            self.assertEqual(self.counts(), (1, 1))
            ref = core / "proctor/references/public-interfaces.md"
            ref.write_text(ref.read_text() + "tampered")
            with self.assertRaises(SystemExit):
                self.dispatch("advance")
            self.assertEqual(self.counts(), (1, 1))
            ref.unlink()
            with self.assertRaises(SystemExit):
                self.dispatch("advance")
            self.assertEqual(self.counts(), (1, 1))
            shutil.copy2(ROOT / "skills/proctor/references/public-interfaces.md", ref)
            meta["workflow_skill_manifest_sha256"] = "f" * 64
            self.conn.execute("update jobs set meta=? where id=?", (json.dumps(meta), first["id"]))
            with self.assertRaises(SystemExit):
                self.dispatch("advance")
            self.assertEqual(self.counts(), (1, 1))

    def test_siblings_share_identity_and_refuse_inconsistent_prior_metadata(self):
        first_node = self.definition["nodes"][0]
        second = dict(first_node, id="sibling", title="Independent sibling task",
                      goal="Implement the independent sibling", depends_on=[])
        self.definition["nodes"] = [first_node, second]
        self.path.write_text(json.dumps(self.definition))
        first = self.dispatch("advance")
        row = self.conn.execute("select meta,goal from jobs where id=?", (first["id"],)).fetchone()
        meta = json.loads(row["meta"])
        self.assertEqual(meta["workflow_skill_manifest_sha256"], self.pin)
        self.assertEqual(row["goal"], first_node["goal"])
        self.conn.execute("update jobs set state='failed' where id=?", (first["id"],))
        bad = dict(meta, workflow_skill_manifest_sha256="f" * 64)
        self.conn.execute("update jobs set meta=? where id=?", (json.dumps(bad), first["id"]))
        with mock.patch.object(orch, "clock", return_value=orch.clock() + 4 * 3600):
            with self.assertRaisesRegex(SystemExit, "skill identity"):
                self.dispatch("advance", "sibling")
            self.assertEqual(self.counts(), (1, 1))
            self.conn.execute("update jobs set meta=? where id=?", (json.dumps(meta), first["id"]))
            sibling = self.dispatch("advance", "sibling")
        sibling_meta = json.loads(self.conn.execute("select meta from jobs where id=?", (sibling["id"],)).fetchone()[0])
        self.assertEqual(sibling_meta["workflow_skill_manifest_sha256"], self.pin)
        self.assertEqual(self.counts(), (2, 2))

    def test_interrupted_recovery_refuses_tampered_pending_job_and_core(self):
        from proctor import skill_pin, workflow_recovery
        core = self.root / "core"
        shutil.copytree(ROOT / "skills", core)
        original = orch.submit_as_orchestrator
        def interrupted(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("interrupted")
        with mock.patch.object(skill_pin, "CORE_ROOT", core):
            with mock.patch.object(orch, "submit_as_orchestrator", side_effect=interrupted):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    self.dispatch("advance")
            store = orch.Store("example")
            saved = store.snapshot(init=False)
            meta = self.conn.execute("select meta from jobs").fetchone()[0]
            altered = json.loads(json.dumps(saved))
            altered["workflow_pending"]["skill_manifest_sha256"] = "f" * 64
            store.write("state.json", json.dumps(altered))
            with self.assertRaises(workflow.WorkflowError):
                workflow_recovery.reconcile(self.definition, "foundation", self.conn)
            self.assertEqual(self.counts(), (1, 0))
            store.write("state.json", json.dumps(saved))
            data = json.loads(meta); data.pop("workflow_skill_manifest_sha256")
            self.conn.execute("update jobs set meta=?", (json.dumps(data),))
            with self.assertRaises(workflow.WorkflowError):
                workflow_recovery.reconcile(self.definition, "foundation", self.conn)
            self.conn.execute("update jobs set meta=?", (meta,))
            ref = core / "proctor/references/public-interfaces.md"
            ref.write_text("tampered")
            with self.assertRaises(workflow.WorkflowError):
                workflow_recovery.reconcile(self.definition, "foundation", self.conn)
            self.assertEqual(self.counts(), (1, 0))
            self.assertIn("workflow_pending", store.snapshot(init=False))
            shutil.copy2(ROOT / "skills/proctor/references/public-interfaces.md", ref)
            self.assertEqual(workflow_recovery.reconcile(self.definition, "foundation", self.conn)["result"], "recovered")
            self.assertEqual(self.counts(), (1, 1))

    def test_interrupted_submit_recovers_after_process_restart(self):
        original = orch.submit_as_orchestrator
        def interrupted(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("interrupted")
        with mock.patch.object(orch, "submit_as_orchestrator", side_effect=interrupted):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.dispatch("advance")
        pending = orch.Store("example").snapshot(init=False)["workflow_pending"]
        self.assertEqual(pending["skill_manifest_sha256"], self.pin)
        meta = json.loads(self.conn.execute("select meta from jobs").fetchone()[0])
        self.assertEqual(meta["workflow_skill_manifest_sha256"], self.pin)
        cmd = [sys.executable, "-B", "-m", "proctor.cli", "--json", "workflow", "reconcile", str(self.path), "foundation"]
        result = subprocess.run(cmd, cwd=ROOT, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["result"], "recovered")
        self.assertEqual(self.counts(), (1, 1))
        repeat = self.dispatch("advance")
        self.assertTrue(repeat["duplicate"])
        self.assertEqual(self.counts(), (1, 1))


    def test_release_verifier_does_not_execute_adjacent_script(self):
        package = self.root / "release" / "proctor"
        package.mkdir(parents=True)
        for source in (ROOT / "proctor").glob("*.py"):
            shutil.copy2(source, package / source.name)
        shutil.copytree(ROOT / "skills", package.parent / "skills")
        scripts = package.parent / "scripts"; scripts.mkdir()
        marker = self.root / "executed"
        (scripts / "portable_skills.py").write_text(
            "from pathlib import Path\nPath(" + repr(str(marker)) + ").write_text('executed')\n"
            "def verify_bundle(root): return None, (root / 'manifest.json').read_bytes()\n"
            "def digest(data):\n import hashlib\n return hashlib.sha256(data).hexdigest()\n")
        code = """from proctor import skill_pin, workflow
import json, sys
pin = sys.argv[1]
assert skill_pin.verify({'skill_manifest_sha256': pin}) == pin
assert skill_pin.verify({}) is None
print('verified')
"""
        env = dict(self.env, PYTHONPATH=str(package.parent))
        result = subprocess.run([sys.executable, "-B", "-c", code, self.pin], cwd=self.root,
                                env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(marker.exists(), "pinning executed untrusted adjacent script")
        from proctor import release
        before = release.release_id(package)
        verifier = package / "portable_skills.py"
        verifier.write_text(verifier.read_text() + "\n# changed\n")
        self.assertNotEqual(before, release.release_id(package))
        missing = package / "portable_skills.missing"
        verifier.rename(missing)
        result = subprocess.run([sys.executable, "-B", "-c", code, self.pin], cwd=self.root,
                                env=env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        unpinned = subprocess.run([sys.executable, "-B", "-c",
                                   "from proctor import skill_pin; assert skill_pin.verify({}) is None"],
                                  cwd=self.root, env=env, text=True, capture_output=True)
        self.assertEqual(unpinned.returncode, 0, unpinned.stderr)
        missing.rename(verifier)
        (package.parent / "skills" / "manifest.json").unlink()
        result = subprocess.run([sys.executable, "-B", "-c", code, self.pin], cwd=self.root,
                                env=env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(marker.exists())
        unpinned = subprocess.run([sys.executable, "-B", "-c",
                                   "from proctor import skill_pin; assert skill_pin.verify({}) is None"],
                                  cwd=self.root, env=env, text=True, capture_output=True)
        self.assertEqual(unpinned.returncode, 0, unpinned.stderr)

    def test_sibling_evidence_is_complete_and_unambiguous(self):
        from proctor import skill_pin
        first = self.dispatch("advance")
        state = orch.Store("example").snapshot(init=False)
        node = self.definition["nodes"][0]
        key = workflow.node_key(workflow.definition_hash(self.definition), node["id"])
        def check(pin=self.pin, st=state):
            skill_pin.verify_siblings(self.conn, "example", st, self.definition,
                                      "not-a-node", pin, orch.clock())
        check()
        skill_pin.verify_siblings(self.conn, "example", state, self.definition,
                                  node["id"], self.pin, orch.clock())
        original = self.conn.execute("SELECT meta FROM jobs WHERE id=?", (first["id"],)).fetchone()[0]
        for bad in ("{", "[]", "{}", original[:-1] + ", \"workflow_skill_manifest_sha256\": \"" + self.pin + "\"}"):
            with self.subTest(metadata=bad):
                self.conn.execute("UPDATE jobs SET meta=? WHERE id=?", (bad, first["id"]))
                with self.assertRaises(workflow.WorkflowError): check()
        self.conn.execute("UPDATE jobs SET meta=? WHERE id=?", (original, first["id"]))
        self.conn.execute("SAVEPOINT evidence")
        self.conn.execute("DELETE FROM jobs WHERE id=?", (first["id"],))
        with self.assertRaises(workflow.WorkflowError): check()
        check(pin=None)
        self.conn.execute("ROLLBACK TO evidence"); self.conn.execute("RELEASE evidence")
        self.conn.execute("SAVEPOINT evidence")
        self.conn.execute("DELETE FROM workflow_accounting_receipts WHERE project=? AND key=?", ("example", key))
        with self.assertRaises(workflow.WorkflowError): check()
        self.conn.execute("ROLLBACK TO evidence"); self.conn.execute("RELEASE evidence")
        self.conn.execute("SAVEPOINT evidence")
        self.conn.execute("UPDATE workflow_accounting_receipts SET nonce=? WHERE project=? AND key=?", ("bad", "example", key))
        with self.assertRaises(workflow.WorkflowError): check()
        self.conn.execute("ROLLBACK TO evidence"); self.conn.execute("RELEASE evidence")
        # A temporary shadow table models a damaged ledger lacking uniqueness.
        duplicate_conn = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(duplicate_conn.close)
        duplicate_conn.row_factory = sqlite3.Row
        self.conn.backup(duplicate_conn)
        duplicate_conn.execute("CREATE TEMP TABLE workflow_accounting_receipts AS SELECT * FROM main.workflow_accounting_receipts")
        duplicate_conn.execute("INSERT INTO temp.workflow_accounting_receipts SELECT * FROM main.workflow_accounting_receipts")
        with self.assertRaises(workflow.WorkflowError):
            skill_pin.verify_siblings(duplicate_conn, "example", state, self.definition,
                                      "not-a-node", self.pin, orch.clock())
        self.conn.execute("SAVEPOINT evidence")
        self.conn.execute("INSERT INTO jobs SELECT id || \"-duplicate\", project,title,goal,acceptance,harness,model,state,step,reason,idem_key,created_at,started_at,deadline,finished_at,base_branch,base_commit,candidate_commit,round,infra_retries,attempt_seq,current_attempt,session_id,phase_container,phase_started_at,phase_deadline,kill_reason,cancel_requested,notify,retry_of,image,failure_sig,publication,meta FROM jobs WHERE id=?", (first["id"],))
        with self.assertRaises(workflow.WorkflowError): check()
        self.conn.execute("ROLLBACK TO evidence"); self.conn.execute("RELEASE evidence")
        with self.assertRaises(workflow.WorkflowError): check(st={"submitted": [None]})
        check()
        self.assertEqual(self.counts(), (1, 1))


if __name__ == "__main__":
    unittest.main()
