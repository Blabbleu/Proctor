import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "portable_skills.py"
SOURCE = ROOT / "skills"


class PortableSkillsTest(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory(prefix="portable-skills-test-")
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.source = self.root / "source"
        shutil.copytree(SOURCE, self.source)
        self.target = self.root / "target"
        self.target.mkdir()

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)],
                                text=True, capture_output=True)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def source_verify(self, ok=True):
        return self.cli("verify", "--source", self.source, ok=ok)

    def update(self, ok=True):
        return self.cli("update", "--source", self.source, "--target", self.target, ok=ok)

    def verify_target(self, ok=True):
        return self.cli("verify", "--target", self.target, ok=ok)

    def state(self):
        return json.loads((self.target / ".proctor-skills" / "state.json").read_text())

    def current(self):
        return self.target / ".proctor-skills" / "generations" / self.state()["current"]

    def modify_source(self, path="proctor/references/public-interfaces.md"):
        p = self.source / path
        p.write_text(p.read_text() + "\nRevision for test.\n")
        manifest_path = self.source / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["files"][path] = hashlib.sha256(p.read_bytes()).hexdigest()
        manifest["version"] = "1.0.1"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    def test_cli_works_outside_checkout(self):
        result = subprocess.run([sys.executable, "-B", str(CLI), "verify", "--source", str(self.source)],
                                cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("verified source core", result.stdout)

    def test_packaged_manifest_and_skills_verify(self):
        manifest = json.loads((self.source / "manifest.json").read_text())
        self.assertEqual(set(manifest["skills"]), {"proctor", "proctor-swarm", "proctor-orchestrator", "proctor-devops", "proctor-strategy"})
        self.assertTrue(any("/references/" in path for path in manifest["files"]))
        self.source_verify()
        self.update()
        self.verify_target()

    def test_tampered_source_reference_and_unlisted_file_rejected(self):
        ref = self.source / "proctor/references/public-interfaces.md"
        ref.write_text(ref.read_text() + "tampered")
        self.source_verify(ok=False)
        self.update(ok=False)
        self.assertFalse((self.target / ".proctor-skills" / "state.json").exists())
        self.source = self.root / "source2"
        shutil.copytree(SOURCE, self.source)
        (self.source / "proctor" / "unexpected.md").write_text("untracked")
        self.source_verify(ok=False)

    def test_update_rollback_preserve_local_and_project_knowledge(self):
        local = self.target / "local" / "notes.md"
        project = self.target / "project" / "knowledge.md"
        for p in (local, project):
            p.parent.mkdir()
            p.write_text("personal knowledge\n")
        self.update()
        original = self.state()["current"]
        self.modify_source()
        self.update()
        updated = self.state()["current"]
        self.assertNotEqual(original, updated)
        local.write_text("changed local knowledge\n")
        self.cli("rollback", "--target", self.target)
        self.assertEqual(self.state()["current"], original)
        self.assertEqual(self.state()["previous"], updated)
        self.assertEqual(local.read_text(), "changed local knowledge\n")
        self.assertEqual(project.read_text(), "personal knowledge\n")
        self.verify_target()

    def test_dirty_current_blocks_update_and_rollback_without_overwrite(self):
        self.update()
        self.modify_source()
        self.update()
        state = self.state()
        ref = self.current() / "proctor/references/public-interfaces.md"
        ref.write_text("local modification")
        self.verify_target(ok=False)
        self.update(ok=False)
        self.cli("rollback", "--target", self.target, ok=False)
        self.assertEqual(self.state(), state)
        self.assertEqual(ref.read_text(), "local modification")

    def test_dirty_rollback_destination_blocks_rollback(self):
        self.update()
        self.modify_source()
        self.update()
        state = self.state()
        previous = self.target / ".proctor-skills" / "generations" / state["previous"]
        ref = previous / "proctor/references/public-interfaces.md"
        ref.write_text("changed backup")
        self.cli("rollback", "--target", self.target, ok=False)
        self.assertEqual(self.state(), state)
        self.assertEqual(ref.read_text(), "changed backup")

    def test_existing_control_directory_and_symlinks_are_conflicts(self):
        control = self.target / ".proctor-skills"
        control.mkdir()
        (control / "notes").write_text("keep")
        self.update(ok=False)
        self.assertEqual((control / "notes").read_text(), "keep")
        other = self.root / "other"
        other.mkdir()
        target2 = self.root / "target2"
        target2.mkdir()
        (target2 / ".proctor-skills").symlink_to(other, target_is_directory=True)
        self.cli("update", "--source", self.source, "--target", target2, ok=False)
        self.assertEqual(list(other.iterdir()), [])

    def test_manifest_path_traversal_and_compatibility_rejected(self):
        manifest_path = self.source / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["files"]["../outside"] = "0" * 64
        manifest_path.write_text(json.dumps(manifest))
        self.source_verify(ok=False)
        del manifest["files"]["../outside"]
        manifest["compatibility"]["manifest_schema"] = 999
        manifest_path.write_text(json.dumps(manifest))
        self.source_verify(ok=False)

    def test_source_symlink_and_dirty_unlisted_installed_file_rejected(self):
        self.update()
        (self.current() / "proctor" / "local.md").write_text("do not erase")
        self.update(ok=False)
        self.assertEqual((self.current() / "proctor" / "local.md").read_text(), "do not erase")
        ref = self.source / "proctor/references/public-interfaces.md"
        ref.unlink()
        ref.symlink_to(self.root / "outside")
        self.source_verify(ok=False)


    def test_identical_update_is_noop_and_changed_same_version_is_refused(self):
        self.update()
        state = self.state()
        self.update()
        self.assertEqual(self.state(), state)
        self.modify_source()
        manifest_path = self.source / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["version"] = "1.0.0"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        self.source_verify()
        self.update(ok=False)
        self.assertEqual(self.state(), state)

    def test_installed_manifest_is_pinned_even_when_file_hash_is_rewritten(self):
        self.update()
        core = self.current()
        ref = core / "proctor/references/public-interfaces.md"
        ref.write_text("tampered and rehashed")
        manifest_path = core / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["files"]["proctor/references/public-interfaces.md"] = hashlib.sha256(ref.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest))
        self.verify_target(ok=False)
        self.update(ok=False)
        self.assertEqual(ref.read_text(), "tampered and rehashed")

    def test_untracked_empty_directory_is_a_conflict(self):
        self.update()
        extra = self.current() / "proctor" / "private-notes"
        extra.mkdir()
        self.verify_target(ok=False)
        self.update(ok=False)
        self.assertTrue(extra.is_dir())

    def test_first_install_has_no_rollback_and_rejects_state_symlink(self):
        self.update()
        state = self.state()
        self.cli("rollback", "--target", self.target, ok=False)
        self.assertEqual(self.state(), state)
        path = self.target / ".proctor-skills" / "state.json"
        path.unlink()
        path.symlink_to(self.root / "outside")
        self.update(ok=False)
        self.assertTrue(path.is_symlink())


    def status(self, expected):
        result = subprocess.run([sys.executable, "-B", str(CLI), "status",
                                 "--source", str(self.source), "--target", str(self.target)],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertNotIn(str(self.root), result.stdout)
        self.assertNotIn("secret private knowledge", result.stdout)
        return json.loads(result.stdout)

    def snapshot(self):
        result = {}
        for p in self.root.rglob("*"):
            key = str(p.relative_to(self.root))
            info = p.lstat()
            metadata = (info.st_mode, info.st_uid, info.st_gid, info.st_mtime_ns, info.st_ctime_ns)
            value = ("symlink", str(p.readlink())) if p.is_symlink() else (
                ("file", p.read_bytes()) if p.is_file() else ("dir",))
            result[key] = (metadata, value)
        return result

    def test_status_missing_current_drift_read_only_and_private(self):
        local = self.target / "local" / "notes.md"
        local.parent.mkdir()
        local.write_text("secret private knowledge")
        before = self.snapshot()
        result = self.status(3)
        self.assertEqual(result["status"], "missing")
        self.assertEqual(result["installed"], None)
        self.assertEqual(result["source"]["version"], "1.0.0")
        self.assertEqual(before, self.snapshot())
        self.update()
        before = self.snapshot()
        result = self.status(0)
        self.assertEqual(result["status"], "current")
        self.assertEqual(result["source"], result["installed"])
        self.assertEqual(result["installed"]["manifest_sha256"], self.state()["manifests"][self.state()["current"]])
        self.assertEqual(before, self.snapshot())
        self.modify_source()
        before = self.snapshot()
        result = self.status(2)
        self.assertEqual(result["status"], "drift")
        self.assertEqual(result["source"]["version"], "1.0.1")
        self.assertEqual(result["installed"]["version"], "1.0.0")
        self.assertEqual(before, self.snapshot())

    def test_status_unverifiable_for_tampering_and_partial_install(self):
        self.update()
        (self.current() / "proctor" / "secret private knowledge").write_text("secret private knowledge")
        before = self.snapshot()
        result = self.status(4)
        self.assertEqual(result["status"], "unverifiable")
        self.assertEqual(before, self.snapshot())
        shutil.rmtree(self.target / ".proctor-skills")
        (self.target / ".proctor-skills").mkdir()
        self.assertEqual(self.status(4)["status"], "unverifiable")
        ref = self.source / "proctor/references/public-interfaces.md"
        ref.write_text("secret private knowledge")
        self.assertEqual(self.status(4)["status"], "unverifiable")

    def test_status_missing_target_and_broken_control_symlink(self):
        self.target.rmdir()
        self.assertEqual(self.status(3)["status"], "missing")
        self.target.mkdir()
        (self.target / ".proctor-skills").symlink_to(self.root / "nonexistent")
        self.assertEqual(self.status(4)["status"], "unverifiable")

    def test_boolean_and_float_schemas_rejected(self):
        path = self.source / "manifest.json"
        original = json.loads(path.read_text())
        for field in ("schema", "manifest_schema"):
            for value in (True, 1.0):
                manifest = json.loads(json.dumps(original))
                if field == "schema":
                    manifest[field] = value
                else:
                    manifest["compatibility"][field] = value
                path.write_text(json.dumps(manifest))
                self.source_verify(ok=False)
                self.assertEqual(self.status(4)["status"], "unverifiable")
        path.write_text(json.dumps(original))
        self.update()
        state_path = self.target / ".proctor-skills" / "state.json"
        state = json.loads(state_path.read_text())
        for value in (True, 1.0):
            state["schema"] = value
            state_path.write_text(json.dumps(state))
            self.verify_target(ok=False)
            self.assertEqual(self.status(4)["status"], "unverifiable")

    def test_update_does_not_switch_to_oversized_expanded_state(self):
        self.update()
        state_path = self.target / ".proctor-skills" / "state.json"
        state = self.state()
        state["manifests"].update({format(i, "032x"): "a" * 64 for i in range(9950)})
        compact = json.dumps(state, separators=(",", ":")).encode()
        self.assertLessEqual(len(compact), 1024 * 1024)
        self.assertGreater(len(json.dumps(state, indent=2).encode()), 1024 * 1024)
        state_path.write_bytes(compact)
        self.verify_target()
        self.modify_source()
        self.update(ok=False)
        self.assertEqual(state_path.read_bytes(), compact)
        self.verify_target()

    def test_oversized_inputs_are_rejected(self):
        path = self.source / "manifest.json"
        original = path.read_bytes()
        path.write_bytes(original + b" " * (1024 * 1024 + 1))
        self.source_verify(ok=False)
        self.assertEqual(self.status(4)["status"], "unverifiable")
        path.write_bytes(original)
        self.update()
        state = self.target / ".proctor-skills" / "state.json"
        state.write_bytes(state.read_bytes() + b" " * (1024 * 1024 + 1))
        self.verify_target(ok=False)
        self.assertEqual(self.status(4)["status"], "unverifiable")



    def test_status_rollback_pin_tampering_and_no_writable_lock(self):
        self.update()
        self.modify_source()
        self.update()
        lock = self.target / ".proctor-skills" / "lock"
        lock.chmod(0o400)
        try:
            first = self.status(0)
            self.assertEqual(first, self.status(0))
        finally:
            lock.chmod(0o600)
        self.cli("rollback", "--target", self.target)
        self.assertEqual(self.status(2)["status"], "drift")
        manifest = self.current() / "manifest.json"
        manifest.write_bytes(manifest.read_bytes() + b" ")
        before = self.snapshot()
        self.assertEqual(self.status(4)["status"], "unverifiable")
        self.assertEqual(before, self.snapshot())

    def test_status_source_tamper_and_oversized_skill(self):
        self.update()
        ref = self.source / "proctor/references/public-interfaces.md"
        original = ref.read_bytes()
        ref.write_bytes(b"secret private knowledge")
        self.assertEqual(self.status(4)["status"], "unverifiable")
        with ref.open("wb") as stream:
            stream.truncate(8 * 1024 * 1024 + 1)
        self.source_verify(ok=False)
        self.assertEqual(self.status(4)["status"], "unverifiable")
        ref.write_bytes(original)
        self.assertEqual(self.status(0)["status"], "current")

    def test_status_rejects_state_and_skill_symlinks(self):
        self.update()
        ref = self.current() / "proctor/references/public-interfaces.md"
        ref.unlink()
        ref.symlink_to(self.root / "private")
        self.assertEqual(self.status(4)["status"], "unverifiable")
        state = self.target / ".proctor-skills" / "state.json"
        state.unlink()
        state.symlink_to(self.root / "private")
        self.assertEqual(self.status(4)["status"], "unverifiable")



    def test_status_rejects_rehashed_installed_manifest_and_invalid_json(self):
        self.update()
        ref = self.current() / "proctor/references/public-interfaces.md"
        ref.write_text("secret private knowledge")
        manifest_path = self.current() / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["files"]["proctor/references/public-interfaces.md"] = hashlib.sha256(ref.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest))
        self.assertEqual(self.status(4)["status"], "unverifiable")
        (self.source / "manifest.json").write_text("secret private knowledge")
        self.assertEqual(self.status(4)["status"], "unverifiable")

    def test_status_unreadable_state_is_unverifiable(self):
        self.update()
        state = self.target / ".proctor-skills" / "state.json"
        state.chmod(0)
        try:
            self.assertEqual(self.status(4)["status"], "unverifiable")
        finally:
            state.chmod(0o600)


if __name__ == "__main__":
    unittest.main()
