import argparse
import json
import sqlite3
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from proctor import harness


class OpenCodeHarnessTests(unittest.TestCase):
    def test_project_default_wins_for_same_provider_only(self):
        project = {"harness": {"default": "opencode", "allowed": ["codex", "opencode", "claude-code"]}}
        self.assertEqual(harness.default_harness_for("gpt-test", project), "opencode")
        self.assertEqual(harness.default_harness_for("claude-test", project), "claude-code")
        project["harness"]["default"] = "codex"
        self.assertEqual(harness.default_harness_for("gpt-test", project), "codex")
        project["harness"]["allowed"] = ["opencode", "codex", "claude-code"]
        self.assertEqual(harness.default_harness_for("gpt-test", project), "codex")

    def test_submit_records_selection_and_refuses_missing_binary(self):
        from proctor import commands as cli, db
        conn = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        db.init(conn)
        project = {"id": "demo", "enabled": True, "roles": {}, "harness": {"default": "opencode",
                   "allowed": ["codex", "opencode"], "models": ["gpt-test"], "default_model": "gpt-test"}}
        settings = {"harness": {"opencode_binary": "/bin/true"}, "prices": {"gpt-test": {
                    "input": 1, "output": 1, "cache_write": 1, "cache_read": 1}},
                    "budget": {"per_task_usd": 1, "per_day_usd": 1, "per_month_usd": 1}}
        args = argparse.Namespace(project="demo", role=None, harness=None, model=None, mock="good",
                    goal="Create a useful example file", accept=["The example file is present"], title=None,
                    quiet=True, key=None, retry_of=None, json=True)
        with patch.object(cli, "load_settings", return_value=settings), patch.object(cli, "load_project", return_value=project), patch.object(cli, "out"):
            cli.cmd_submit(args, conn)
            row = conn.execute("SELECT harness,model,state FROM jobs").fetchone()
            self.assertEqual(tuple(row), ("opencode", "gpt-test", "queued"))
            settings["harness"]["opencode_binary"] = ""
            with self.assertRaisesRegex(SystemExit, "opencode_binary"):
                cli.cmd_submit(args, conn)
            self.assertEqual(conn.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)

    def test_gateway_config_and_events(self):
        adapter = harness.ADAPTERS["opencode"]
        env = adapter.env({"model": "gpt-test"}, "attempt", "temporary-token", {"gateway": {"bind": "127.0.0.1", "port": 8133}})
        config = json.loads(env["OPENCODE_CONFIG_CONTENT"])
        self.assertNotIn("temporary-token", env["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual(config["enabled_providers"], ["openai"])
        self.assertEqual(config["model"], "openai/gpt-test")
        self.assertEqual(env["OPENCODE_DISABLE_PROJECT_CONFIG"], "1")
        with TemporaryDirectory() as d:
            f = Path(d) / "worker.jsonl"
            f.write_text('bad json\nnull\n[]\n' + '\n'.join(json.dumps(e) for e in [
                {"type":"step_start", "sessionID":"ses_test01"}, {"type":"tool_use", "part":{}},
                {"type":"text", "part":{"text":"edited"}}, {"type":"step_finish", "part":{"reason":"stop"}}]))
            parsed = adapter.parse(Path(d))
            self.assertEqual((parsed["session_id"], parsed["subtype"], parsed["tools"], parsed["num_turns"]),
                             ("ses_test01", "success", 1, 1))
            with f.open('a') as fw:
                fw.write('\n{"type":"error","sessionID":"--bad"}\n')
            self.assertTrue(adapter.parse(Path(d))["is_error"])
            self.assertEqual(adapter.parse(Path(d))["session_id"], "ses_test01")


    def test_parser_uses_independent_reader_and_handles_missing(self):
        adapter = harness.ADAPTERS["opencode"]
        with TemporaryDirectory() as d, patch.object(harness, "read_small", side_effect=AssertionError("unsafe reader")):
            self.assertEqual(adapter.parse(Path(d))["subtype"], "no_result")
            (Path(d) / "worker.jsonl").write_text('{"type":"step_finish","part":{"reason":"stop"}}\n')
            self.assertEqual(adapter.parse(Path(d))["subtype"], "success")

    def test_missing_settings_harness_rejected_without_keyerror(self):
        from proctor import commands as cli, db
        conn = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        db.init(conn)
        project = {"id":"demo", "enabled":True, "roles":{}, "harness":{"default":"opencode", "allowed":["opencode"], "models":["gpt-test"], "default_model":"gpt-test"}}
        args = argparse.Namespace(project="demo", role=None, harness=None, model=None, mock="good", goal="Create a useful example file", accept=["The example file is present"], title=None, quiet=True, key=None, retry_of=None, json=True)
        with patch.object(cli, "load_settings", return_value={}), patch.object(cli, "load_project", return_value=project):
            with self.assertRaisesRegex(SystemExit, "opencode_binary"):
                cli.cmd_submit(args, conn)


    def test_reader_uses_nofollow_nonblocking_and_bounds_actual_bytes(self):
        import os
        with TemporaryDirectory() as d:
            (Path(d) / "worker.jsonl").write_text("abcdefgh")
            original = os.open
            observed = []
            def checked_open(path, flags, *args, **kwargs):
                observed.append(flags)
                return original(path, flags, *args, **kwargs)
            with patch.object(harness.os, "open", side_effect=checked_open):
                self.assertIsNone(harness._read_opencode_events(Path(d), 4))
            self.assertTrue(observed)
            self.assertTrue(all(f & os.O_NOFOLLOW and f & os.O_NONBLOCK for f in observed))
            # Simulate growth after the metadata check, without creating hostile files.
            from types import SimpleNamespace
            original_stat = os.fstat
            def old_size(fd):
                st = original_stat(fd)
                return SimpleNamespace(st_mode=st.st_mode, st_nlink=st.st_nlink, st_size=0)
            with patch.object(harness.os, "fstat", side_effect=old_size):
                self.assertIsNone(harness._read_opencode_events(Path(d), 4))
            with patch.object(harness.os, "open", side_effect=PermissionError):
                self.assertIsNone(harness._read_opencode_events(Path(d)))
            self.assertIsNone(harness._read_opencode_events(Path(d) / ".."))

    def test_reader_rejects_multiple_links_without_creating_one(self):
        import os
        from types import SimpleNamespace
        with TemporaryDirectory() as d:
            (Path(d) / "worker.jsonl").write_text("ordinary data")
            original = os.fstat
            def multiple(fd):
                st = original(fd)
                return SimpleNamespace(st_mode=st.st_mode, st_nlink=2, st_size=st.st_size)
            with patch.object(harness.os, "fstat", side_effect=multiple):
                self.assertIsNone(harness._read_opencode_events(Path(d)))

    def test_opencode_rejects_non_openai_explicit_or_role_model(self):
        from proctor import commands as cli, db
        conn = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        db.init(conn)
        project = {"id":"demo", "enabled":True, "roles":{"dev":{"model":"claude-test"}},
                   "harness":{"default":"opencode", "allowed":["opencode"], "models":["*"], "default_model":"gpt-test"}}
        settings = {"harness":{"opencode_binary":"/bin/true"}, "prices":{"*":{"input":1, "output":1, "cache_write":1, "cache_read":1}}, "budget":{"per_task_usd":1, "per_day_usd":1, "per_month_usd":1}}
        for role, model in [(None,"claude-test"), ("dev",None)]:
            args = argparse.Namespace(project="demo", role=role, harness="opencode", model=model, mock="good", goal="Create a useful example file", accept=["The example file is present"], title=None, quiet=True, key=None, retry_of=None, json=True)
            with patch.object(cli,"load_settings",return_value=settings), patch.object(cli,"load_project",return_value=project):
                with self.assertRaisesRegex(SystemExit, "cannot run in harness opencode"):
                    cli.cmd_submit(args,conn)
        project["roles"]["dev"] = {"model":"gpt-test", "fallback_model":"claude-test"}
        args = argparse.Namespace(project="demo", role="dev", harness="opencode", model=None, mock="good", goal="Create a useful example file", accept=["The example file is present"], title=None, quiet=True, key=None, retry_of=None, json=True)
        with patch.object(cli,"load_settings",return_value=settings), patch.object(cli,"load_project",return_value=project), patch.object(cli,"quota_selection_reason", side_effect=lambda conn, settings, provider: provider == "openai-codex"):
            with self.assertRaisesRegex(SystemExit, "cannot run in harness opencode"):
                cli.cmd_submit(args,conn)
        self.assertEqual(conn.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)

    def test_staging_detects_bytes_changed_during_copy(self):
        from proctor import supervisor
        import shutil
        from types import SimpleNamespace
        with TemporaryDirectory() as d:
            root = Path(d)
            binary = root / "binary"
            binary.write_bytes(b"original")
            binary.chmod(0o755)
            obj = object.__new__(supervisor.Supervisor)
            obj.settings = {"harness":{"claude_binary":"/bin/true", "opencode_binary":str(binary)}}
            copy = shutil.copy2
            def altered(source, dest, *args, **kwargs):
                result = copy(source, dest, *args, **kwargs)
                if Path(dest).name == "opencode":
                    Path(dest).write_bytes(b"different")
                return result
            with patch.object(supervisor,"STATE",root / "state"), patch.object(supervisor,"docker",return_value=SimpleNamespace(returncode=1)), patch.object(supervisor.shutil,"copy2",side_effect=altered):
                with self.assertRaisesRegex(supervisor.Blocked,"changed during image staging"):
                    obj.ensure_base(with_opencode=True)
