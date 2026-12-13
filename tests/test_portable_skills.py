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
        # Keep private test fixtures for inspection; do not delete user data.
        self.root = Path(tempfile.mkdtemp(prefix="portable-skills-test-"))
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

if __name__ == "__main__":
    unittest.main()
