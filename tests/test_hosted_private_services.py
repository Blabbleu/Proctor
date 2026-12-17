import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from examples import hosted_first_run as hosted
from proctor import db


def synthetic_observed_job(job):
    """Isolate other lifecycle controls from the separately tested busy planner."""
    def run(release, observe=None):
        if observe is not None:
            with mock.patch.object(hosted, 'observe_busy_reversal', side_effect=lambda *args: args[-1]):
                observe('j0101-abcdef')
        return job(release)
    return run


class LimitedBackupValidationTest(unittest.TestCase):
    def test_rejects_nonprivate_nonempty_and_same_filesystem(self):
        with tempfile.TemporaryDirectory(dir=Path.home()) as tmp:
            root = Path(tmp)
            limited = root / "limited"
            limited.mkdir(mode=0o700)
            # An empty private directory on the same filesystem is not a rehearsal.
            with self.assertRaisesRegex(ValueError, "filesystem"):
                hosted.validate_limited_backup(limited, root, root)
            (limited / "entry").write_text("x")
            with self.assertRaisesRegex(ValueError, "empty"):
                hosted.validate_limited_backup(limited, root, root)
            (limited / "entry").unlink()
            limited.chmod(0o755)
            with self.assertRaisesRegex(ValueError, "private"):
                hosted.validate_limited_backup(limited, root, root)


    def test_rejects_writable_ancestor(self):
        with tempfile.TemporaryDirectory(dir=Path.home()) as tmp:
            root = Path(tmp)
            limited = root / "limited"
            limited.mkdir(mode=0o700)
            root.chmod(0o777)
            with self.assertRaisesRegex(ValueError, "ancestor"):
                hosted.validate_limited_backup(limited, root, root)


class MeasuredShortfallTest(unittest.TestCase):
    def test_requires_a_valid_measured_backup_shortfall(self):
        import copy
        fs = {"paths": ["/limited"], "device": 7, "filesystem_id": 9,
              "needed": 100, "reserve": 64, "available": 10,
              "inodes": 8, "inode_reserve": 128, "available_inodes": 1000,
              "sufficient": False}
        plan = {"status": "deferred", "busy": {}, "storage": {"sufficient": False, "filesystems": [fs]}}
        hosted.require_measured_backup_shortfall(plan, Path("/limited"), (7, 123, 9))
        for field, value in (("available", None), ("available", float("nan")),
                             ("available", float("inf")), ("available", -1),
                             ("needed", True), ("reserve", 0), ("device", 8),
                             ("filesystem_id", None), ("sufficient", True),
                             ("paths", ["/other"])):
            with self.subTest(field=field, value=value):
                bad = copy.deepcopy(plan)
                bad["storage"]["filesystems"][0][field] = value
                with self.assertRaises(ValueError):
                    hosted.require_measured_backup_shortfall(bad, Path("/limited"), (7, 123, 9))
        for bad in ({"status": "deferred", "storage": {"sufficient": False, "error": "unknown"}},
                    {"status": "busy", "busy": {"nonterminal_jobs": 1}, "storage": plan["storage"]}):
            with self.assertRaises(ValueError):
                hosted.require_measured_backup_shortfall(bad, Path("/limited"), (7, 123, 9))
        enough = copy.deepcopy(plan)
        enough["storage"]["filesystems"][0]["available"] = 164
        with self.assertRaises(ValueError):
            hosted.require_measured_backup_shortfall(enough, Path("/limited"), (7, 123, 9))


class LowSpaceObservationTest(unittest.TestCase):
    def test_immediate_storage_deferred_without_replan_is_not_evidence(self):
        from proctor import project_update
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            current, previous, backups, limited, etc, state = (root / n for n in ("current", "previous", "backups", "limited", "etc", "state"))
            for path in (current, previous, backups, limited, etc, state / "db", state / "orch"):
                path.mkdir(parents=True)
            (state / "db/proctor.db").touch()
            st = limited.stat()
            identity = (st.st_dev, st.st_ino, 99)
            fs = {"paths": [str(limited)], "device": st.st_dev, "filesystem_id": 99,
                  "needed": 100, "reserve": 64, "available": 10, "inodes": 8,
                  "inode_reserve": 128, "available_inodes": 1000, "sufficient": False}
            report = {"status": "deferred", "current": "new", "target": "old", "busy": {},
                      "storage": {"sufficient": False, "filesystems": [fs]}}
            service = mock.Mock(healthy=mock.Mock(return_value=True), processes=[object(), object()])
            with mock.patch.object(hosted, "validate_limited_backup", return_value=identity), \
                 mock.patch.object(project_update, "payload", side_effect=lambda p: "new" if p == current else "old"), \
                 mock.patch.object(project_update, "plan", return_value=report), \
                 mock.patch.object(project_update, "activate", side_effect=project_update.StorageDeferred("unexpected")), \
                 mock.patch.object(db, "connect_readonly"), \
                 mock.patch.object(project_update, "contents", return_value={}):
                with self.assertRaisesRegex(RuntimeError, "replan"):
                    hosted.observe_low_space_reversal(current, previous, etc, state, "old", "new", backups, service, limited)
            service.stop.assert_not_called()
            service.start.assert_not_called()

    def test_real_activate_defers_without_stopping_or_writing(self):
        from proctor import project_update
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            current, previous = root / "current", root / "previous"
            backups, limited, etc, state = (root / n for n in ("backups", "limited", "etc", "state"))
            for path in (current, previous, backups, limited, etc, state / "db", state / "orch/p"):
                path.mkdir(parents=True)
            for path in (current, previous, backups):
                (path / "entry").write_bytes(b"unchanged")
            planner = state / "orch/p/state.json"
            planner.write_bytes(b"planner")
            conn = db.connect(state / "db/proctor.db")
            db.init(conn)
            conn.close()
            service = mock.Mock(healthy=mock.Mock(return_value=True), processes=[object(), object()])
            st = limited.stat()
            identity = (st.st_dev, st.st_ino, 99)
            fs = {"paths": [str(limited)], "device": st.st_dev, "filesystem_id": 99,
                  "needed": 100, "reserve": 64, "available": 10, "inodes": 8,
                  "inode_reserve": 128, "available_inodes": 1000, "sufficient": False}
            report = {"status": "deferred", "current": "new", "target": "old", "busy": {},
                      "storage": {"sufficient": False, "filesystems": [fs]}}
            import contextlib
            import io
            stdout, stderr = io.StringIO(), io.StringIO()
            plans = []
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), \
                 mock.patch.object(hosted, "validate_limited_backup", return_value=identity), \
                 mock.patch.object(project_update, "payload", side_effect=lambda p: "new" if p == current else "old"), \
                 mock.patch.object(project_update, "plan", return_value=report) as plan, \
                 mock.patch.object(project_update, "activate", wraps=project_update.activate) as activate:
                hosted.observe_low_space_reversal(current, previous, etc, state, "old", "new", backups, service, limited, plan_evidence=plans)
            self.assertEqual(stdout.getvalue(), "")
            self.assertEqual(stderr.getvalue(), "")
            self.assertEqual(len(plans), 2)
            self.assertEqual(plans[-1]["backup_shortfall"], {"bytes": 154, "inodes": 0})
            self.assertIsNot(plans[0], report)
            self.assertNotIn("backup_shortfall", report)
            self.assertNotIn(str(limited), stderr.getvalue())
            self.assertEqual(plan.call_count, 2)
            activate.assert_called_once()
            service.stop.assert_not_called()
            service.start.assert_not_called()
            service.idle.assert_not_called()
            self.assertEqual(planner.read_bytes(), b"planner")
            self.assertEqual(list(limited.iterdir()), [])
            # Changing availability is acceptable if the fresh plan still defers.
            fresh_fs = dict(fs, available=11)
            fresh = dict(report, storage={"sufficient": False, "filesystems": [fresh_fs]})
            for collector in (None, []):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr), \
                     mock.patch.object(hosted, "validate_limited_backup", return_value=identity), \
                     mock.patch.object(project_update, "payload", side_effect=lambda p: "new" if p == current else "old"), \
                     mock.patch.object(project_update, "plan", side_effect=[report, fresh]):
                    hosted.observe_low_space_reversal(current, previous, etc, state, "old", "new", backups, service, limited, plan_evidence=collector)
                if collector is None:
                    self.assertIn("bytes=153", stderr.getvalue())
                    self.assertIn("inodes=0", stderr.getvalue())
                else:
                    self.assertEqual(stderr.getvalue(), "")
                    self.assertEqual([p["backup_shortfall"] for p in collector],
                                     [{"bytes": 154, "inodes": 0}, {"bytes": 153, "inodes": 0}])
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), \
                 mock.patch.object(hosted, "validate_limited_backup", return_value=identity), \
                 mock.patch.object(project_update, "payload", side_effect=lambda p: "new" if p == current else "old"), \
                 mock.patch.object(project_update, "plan", return_value=report):
                hosted.observe_low_space_reversal(current, previous, etc, state, "old", "new", backups, service, limited)
            self.assertIn("bytes=154", stderr.getvalue())
            self.assertIn("inodes=0", stderr.getvalue())
            # A changed second reading must not let the real activator proceed.
            enough = dict(report, status="compatible", storage={"sufficient": True, "filesystems": []})
            with mock.patch.object(hosted, "validate_limited_backup", return_value=identity), \
                 mock.patch.object(project_update, "payload", side_effect=lambda p: "new" if p == current else "old"), \
                 mock.patch.object(project_update, "plan", side_effect=[report, enough]):
                with self.assertRaisesRegex(ValueError, "shortfall"):
                    hosted.observe_low_space_reversal(current, previous, etc, state, "old", "new", backups, service, limited)
            service.stop.assert_not_called()
            service.start.assert_not_called()
            self.assertEqual(list(limited.iterdir()), [])
            def corrupt(*args):
                planner.write_bytes(b"changed")
                return report
            with mock.patch.object(hosted, "validate_limited_backup", return_value=identity), \
                 mock.patch.object(project_update, "payload", side_effect=lambda p: "new" if p == current else "old"), \
                 mock.patch.object(project_update, "plan", side_effect=corrupt):
                with self.assertRaisesRegex(RuntimeError, "changed state"):
                    hosted.observe_low_space_reversal(current, previous, etc, state, "old", "new", backups, service, limited)
            service.stop.assert_not_called()


    def test_real_planner_and_activation_with_mocked_capacity_readings(self):
        from proctor import project_update
        from proctor.release import release_id
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            current, previous = root / "current/proctor", root / "previous/proctor"
            current.parent.mkdir()
            previous.parent.mkdir()
            shutil.copytree(hosted.ROOT / "proctor", current, ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(current, previous)
            with (previous / "commands.py").open("ab") as out:
                out.write(b"\n# prior synthetic package\n")
            expected, prior = release_id(current), release_id(previous)
            backups, limited, etc, state = (root / n for n in ("backups", "limited", "etc", "state"))
            for path in (backups, limited, etc / "projects/proctor-sample", state / "db", state / "orch"):
                path.mkdir(parents=True)
            (etc / "projects/proctor-sample/project.toml").write_text(hosted.project_config(root / "source"))
            (etc / "settings.toml").write_text("[budget]\nper_task_usd=0\n")
            conn = db.connect(state / "db/proctor.db")
            db.init(conn)
            conn.close()
            service = mock.Mock(healthy=mock.Mock(return_value=True), processes=[object(), object()])
            st = limited.stat()
            actual_statvfs = os.statvfs
            def readings(path):
                fs = actual_statvfs(path)
                names = ("f_frsize", "f_blocks", "f_files", "f_bavail", "f_favail", "f_fsid")
                result = {name: getattr(fs, name) for name in names}
                if Path(path) == limited:
                    result.update(f_fsid=fs.f_fsid + 1, f_bavail=0)
                return SimpleNamespace(**result)
            identity = (st.st_dev, st.st_ino, actual_statvfs(limited).f_fsid + 1)
            with mock.patch.object(hosted, "validate_limited_backup", return_value=identity), \
                 mock.patch.object(project_update.os, "statvfs", side_effect=readings):
                hosted.observe_low_space_reversal(current, previous, etc, state, prior, expected, backups, service, limited)
            service.stop.assert_not_called()
            service.start.assert_not_called()
            self.assertEqual(list(limited.iterdir()), [])


class LowSpaceCliTest(unittest.TestCase):
    def test_cli_requires_activation_and_passes_explicit_directory(self):
        import sys
        base = ["hosted", "--i-understand-this-host-is-disposable", "--receipt", "/missing-receipt", "--low-space-backup", "/limited"]
        with mock.patch.object(sys, "argv", base), mock.patch.object(hosted.os, "geteuid", return_value=0):
            with self.assertRaises(SystemExit):
                hosted.main()
        args = base + ["--staged-release", "a" * 64, "--activate-from-package", "/prior/proctor", "--activate-from-release", "b" * 64]
        with mock.patch.object(sys, "argv", args), mock.patch.object(hosted.os, "geteuid", return_value=0), \
             mock.patch.object(hosted, "validate_activation_inputs"), mock.patch.object(hosted, "run_host") as run:
            hosted.main()
        self.assertEqual(run.call_args.kwargs["limited_backup"], Path("/limited"))


class ReceiptPublicationTest(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp)
        self.destination = self.root / 'receipt.json'
        self.prior_package = self.root / 'prior' / 'proctor'
        self.prior_package.mkdir(parents=True)
        (self.prior_package / 'cli.py').write_text('# private receipt fixture\n')
        from proctor.release import release_id
        self.prior_release = release_id(self.prior_package)
        self.receipt = {'schema': 1, 'project': 'proctor-sample', 'job_id': 'j0101-abcdef', 'candidate_sha': 'a'*40, 'check': 'sample', 'passed': True}
        self.workspaces = []
        self.cleanup_error = False
        self.fail_job = False
        self.before_cleanup = None
        self.mode = 'activation'
        self.link_hook = os.link
        self.fdopen_hook = os.fdopen
        self.container_error = False

    def run_fixture(self):
        from types import SimpleNamespace
        from contextlib import ExitStack
        from proctor import project_update
        outer = self
        class Workspace(hosted.ProtectedTemporaryDirectory):
            def __init__(self, **kwargs):
                super().__init__(dir=outer.root, **kwargs)
                outer.workspaces.append(self)
            def cleanup(self):
                if outer.before_cleanup:
                    outer.before_cleanup(self)
                if outer.cleanup_error:
                    raise RuntimeError('workspace cleanup failed')
                super().cleanup()
        class Process:
            pid = 12345
            def __init__(self, kind='normal'):
                self.kind = kind
            def poll(self):
                return None if self.kind == 'restart' else 0
            def wait(self, timeout=None):
                return 86 if self.kind == 'crash' else 0
        class Services:
            def __init__(self, runtime, ledger, logs, environments, processes):
                self.processes = processes
            def start(self):
                self.processes.extend([Process(), Process()])
        cid = 'a' * 64
        def command(args, **kwargs):
            if self.mode == 'crash' and tuple(args[:3]) == ('docker', 'ps', '-aq') and '--no-trunc' in args:
                output = cid if any(str(arg).startswith('label=proctor.job=') for arg in args) else ''
            elif self.mode == 'crash' and tuple(args[:3]) == ('docker', 'inspect', '--type'):
                if kwargs.get('check'):
                    return SimpleNamespace(stdout=json.dumps([{'Name': '/retired'}]), returncode=0)
                return SimpleNamespace(stdout='', stderr='No such object', returncode=1)
            else:
                output = '{"state":"queued","id":"j0101-abcdef"}' if 'submit' in args else ''
            return SimpleNamespace(stdout=output, returncode=0)
        def spawn(args, **kwargs):
            if self.mode == 'crash' and 'crash' in args:
                return Process('crash')
            if self.mode == 'crash' and 'guard' in args:
                kwargs['stdout'].write(f'REHEARSAL_REMOVED {cid}\n')
                kwargs['stdout'].flush()
                return Process('restart')
            return Process()
        # Account discovery must report absent before creation and present afterwards.
        account_calls = {}
        def user(name):
            account_calls[name] = account_calls.get(name, 0) + 1
            if account_calls[name] == 1:
                raise KeyError(name)
            return SimpleNamespace(pw_uid=123, pw_gid=123)
        group_calls = {}
        def group(name):
            group_calls[name] = group_calls.get(name, 0) + 1
            if name == 'proctor' and group_calls[name] == 1:
                raise KeyError(name)
            return SimpleNamespace(gr_gid=123)
        def stage(source, root, expected):
            runtime = root / 'runtime'
            (runtime / 'proctor').mkdir(parents=True)
            return runtime
        def lifecycle(*args, **kwargs):
            if outer.fail_job:
                raise RuntimeError('post-switch job failed')
            if kwargs.get("evidence") is not None:
                kwargs["evidence"].update({"jobs": [outer.receipt, dict(outer.receipt, job_id="j0101-123456")],
                    "forward_release_sha256": "a"*64, "reversal_release_sha256": outer.prior_release,
                    "policy_sha256": "c"*64, "forward": "updated", "repeat": "current",
                    "busy": "observed", "reversal": "updated", "limited_backup": "not_requested",
                    "plans": {"forward": {"storage": {"ledger_bytes": 42, "paths": ["/secret/path"], "arbitrary": "SECRET"}}}})
            return outer.receipt
        with ExitStack() as stack:
            for patcher in (
                mock.patch.object(hosted, 'ProtectedTemporaryDirectory', Workspace),
                mock.patch.object(hosted.pwd, 'getpwnam', side_effect=user),
                mock.patch.object(hosted.grp, 'getgrnam', side_effect=group),
                mock.patch.object(hosted.os, 'chown'),
                mock.patch.object(hosted.os, 'link', side_effect=self.link_hook),
                mock.patch.object(hosted.os, 'fdopen', side_effect=self.fdopen_hook),
                mock.patch.dict(hosted.os.environ, {}, clear=False),
                mock.patch.object(hosted.subprocess, 'run', side_effect=command),
                mock.patch.object(hosted.subprocess, 'Popen', side_effect=spawn),
                mock.patch.object(hosted.os, 'killpg'),
                mock.patch.object(hosted, 'verify_created_snapshot', return_value='retired-attempt'),
                mock.patch.object(hosted, 'cleanup_job_containers', side_effect=(RuntimeError('container cleanup failed') if self.container_error else None)),
                mock.patch.object(hosted, 'cleanup_accounts'),
                mock.patch.object(hosted, 'validate_activation_inputs'),
                mock.patch.object(hosted, 'stage_runtime', side_effect=stage),
                mock.patch.object(hosted, 'verify_runtime'),
                mock.patch.object(hosted, 'PrivateServices', Services),
                mock.patch.object(hosted, 'checked_activation_lifecycle', side_effect=lifecycle),
                mock.patch.object(hosted, 'verified_receipt', return_value=self.receipt),
                mock.patch.object(db, 'job', return_value={'state': 'ready_for_review'}),
                mock.patch.object(project_update, 'stage', side_effect=lambda source, dest: dest.mkdir()),
                mock.patch.object(project_update, 'payload', return_value=self.prior_release),
            ):
                stack.enter_context(patcher)
            if self.mode == 'activation':
                hosted.run_host(self.destination, staged_release='a'*64, prior_package=self.prior_package,
                                prior_release=self.prior_release)
            else:
                hosted.run_host(self.destination, rehearse_start_crash=self.mode == 'crash')

    def test_activation_evidence_publication_and_redaction(self):
        import io
        from contextlib import redirect_stdout, redirect_stderr
        out, err = io.StringIO(), io.StringIO()
        def inspect(workspace):
            self.assertNotIn("ACTIVATION_EVIDENCE ", err.getvalue())
            self.assertFalse(self.destination.exists())
        self.before_cleanup = inspect
        original_link = self.link_hook
        def publish(source, destination):
            self.assertFalse(self.destination.exists())
            self.assertNotIn("ACTIVATION_EVIDENCE ", err.getvalue())
            original_link(source, destination)
            self.assertNotIn("ACTIVATION_EVIDENCE ", err.getvalue())
        self.link_hook = publish
        with redirect_stdout(out), redirect_stderr(err):
            self.run_fixture()
        self.assertEqual(json.loads(out.getvalue()), self.receipt)
        lines = [line for line in err.getvalue().splitlines() if line.startswith("ACTIVATION_EVIDENCE ")]
        self.assertEqual(len(lines), 1)
        evidence = json.loads(lines[0].split(" ", 1)[1])
        self.assertEqual([job["job_id"] for job in evidence["jobs"]], ["j0101-abcdef", "j0101-123456"])
        self.assertEqual(evidence["jobs"][0]["candidate_sha"], "a"*40)
        self.assertEqual(evidence["jobs"][0]["check"], "sample")
        self.assertEqual(evidence["policy_sha256"], "c"*64)
        self.assertEqual(evidence["forward_release_sha256"], "a"*64)
        self.assertEqual(evidence["reversal_release_sha256"], self.prior_release)
        self.assertEqual([evidence[x] for x in ("forward", "repeat", "busy", "reversal", "limited_backup")],
                         ["updated", "current", "observed", "updated", "not_requested"])
        self.assertEqual(evidence["plans"]["forward"][0]["ledger_bytes"], 42)
        self.assertNotIn("SECRET", lines[0])
        self.assertNotIn("/secret/path", lines[0])

    def test_activation_evidence_rejects_invalid_identity_and_digests(self):
        from copy import deepcopy
        base = {"jobs": [dict(self.receipt), dict(self.receipt, job_id="j0101-123456")],
                "forward_release_sha256": "a"*64, "reversal_release_sha256": "b"*64,
                "policy_sha256": "c"*64, "forward": "updated", "repeat": "current",
                "busy": "observed", "reversal": "updated", "limited_backup": "not_requested", "plans": {}}
        self.assertEqual(hosted.activation_evidence(base)["limited_backup"], "not_requested")
        with self.assertRaises(ValueError):
            hosted.activation_evidence(dict(base, limited_backup="observed"))
        for mutation in (lambda d: d["jobs"].append(d["jobs"][0]),
                         lambda d: d["jobs"][1].update(job_id=d["jobs"][0]["job_id"]),
                         lambda d: d["jobs"][0].update(candidate_sha="/private/path"),
                         lambda d: d["jobs"][0].update(check="SECRET"),
                         lambda d: d.update(policy_sha256="SECRET"),
                         lambda d: d.update(limited_backup="SECRET")):
            value = deepcopy(base)
            mutation(value)
            with self.assertRaises(ValueError):
                hosted.activation_evidence(value)

    def test_activation_evidence_rejects_incomplete_or_unrequested_observations(self):
        from copy import deepcopy
        base = {"jobs": [dict(self.receipt), dict(self.receipt, job_id="j0101-123456")],
                "forward_release_sha256": "a"*64, "reversal_release_sha256": "b"*64,
                "policy_sha256": "c"*64, "forward": "updated", "repeat": "current",
                "busy": "observed", "reversal": "updated", "limited_backup": "observed"}
        good = {"backup_shortfall": {"bytes": 0, "inodes": 1}}
        bad_samples = [None, [], [good], [good, {}], [good, None],
                       [good, {"backup_shortfall": None}],
                       [good, {"backup_shortfall": {"bytes": 1}}],
                       [good, {"backup_shortfall": {"bytes": 0, "inodes": 0}}]]
        for value in (True, -1, 1.0, "1", None):
            for field in ("bytes", "inodes"):
                invalid = deepcopy(good)
                invalid["backup_shortfall"][field] = value
                bad_samples.append([good, invalid])
        for observations in bad_samples:
            with self.subTest(observations=observations):
                with self.assertRaises(ValueError):
                    hosted.activation_evidence(dict(base, plans={"limited_backup": observations}))
        with self.assertRaises(ValueError):
            hosted.activation_evidence(dict(base, plans={}))
        for observations in ([good], [good, good], {}, None):
            with self.subTest(unrequested=observations):
                with self.assertRaises(ValueError):
                    hosted.activation_evidence(dict(base, limited_backup="not_requested",
                                                    plans={"limited_backup": observations}))
        result = hosted.activation_evidence(dict(base, plans={"limited_backup": [good, good]}))
        self.assertEqual(result["plans"]["limited_backup"][0]["backup_shortfall"], good["backup_shortfall"])

    def test_activation_evidence_allows_only_measured_fields(self):
        job = dict(self.receipt, secret="SECRET /private/job")
        raw = {"jobs": [job, dict(job, job_id="j0101-123456")],
               "forward_release_sha256": "a"*64, "reversal_release_sha256": "b"*64,
               "policy_sha256": "c"*64, "forward": "updated", "repeat": "current",
               "busy": "observed", "reversal": "updated", "limited_backup": "observed",
               "plans": {"limited_backup": [
                   {"backup_shortfall": {"bytes": 154, "inodes": 0, "private": "SECRET /private/backup"}, "storage": {"ledger_bytes": 12, "wal_bytes": True, "error": "SECRET",
                     "filesystems": [{"paths": ["/private/backup"], "device": 44,
                       "filesystem_id": 77, "needed": 100, "reserve": 64, "available": 10,
                       "inodes": 8, "inode_reserve": 128, "available_inodes": 1000,
                       "unknown": "SECRET"}]}},
                   {"backup_shortfall": {"bytes": 153, "inodes": 0}, "storage": {"filesystems": [{"available": 11}]}}]}}
        evidence = hosted.activation_evidence(raw)
        samples = evidence["plans"]["limited_backup"]
        self.assertEqual(len(samples), 2)
        self.assertEqual([p["backup_shortfall"] for p in samples], [{"bytes": 154, "inodes": 0}, {"bytes": 153, "inodes": 0}])
        self.assertEqual(samples[0]["filesystems"][0]["available"], 10)
        self.assertEqual(samples[1]["filesystems"][0]["available"], 11)
        self.assertEqual(samples[0]["ledger_bytes"], 12)
        self.assertNotIn("wal_bytes", samples[0])
        self.assertNotIn("SECRET", json.dumps(evidence))
        self.assertNotIn("/private", json.dumps(evidence))
        self.assertNotIn("device", json.dumps(evidence))
        self.assertNotIn("filesystem_id", json.dumps(evidence))

    def test_activation_evidence_absent_on_failures_and_other_modes(self):
        import io
        from contextlib import redirect_stdout, redirect_stderr
        for case in ("job", "container", "workspace", "collision", "write", "serialization", "default", "crash"):
            with self.subTest(case=case):
                self.setUp()
                self.fail_job = case == "job"
                self.container_error = case == "container"
                self.cleanup_error = case == "workspace"
                self.mode = case if case in ("default", "crash") else "activation"
                if case == "collision":
                    self.before_cleanup = lambda workspace: self.destination.write_text("winner")
                if case == "write":
                    self.fdopen_hook = lambda *args: (_ for _ in ()).throw(OSError("write failure"))
                if case == "serialization":
                    self.receipt["unserializable"] = object()
                err = io.StringIO()
                with redirect_stdout(io.StringIO()), redirect_stderr(err):
                    if case in ("default", "crash"):
                        self.run_fixture()
                    else:
                        with self.assertRaises((RuntimeError, OSError, TypeError)):
                            self.run_fixture()
                self.assertNotIn("ACTIVATION_EVIDENCE ", err.getvalue())

    def test_receipt_invisible_during_workspace_cleanup(self):
        def inspect(workspace):
            self.assertFalse(self.destination.exists(), 'receipt published before workspace cleanup')
        self.before_cleanup = inspect
        self.run_fixture()
        self.assertEqual(json.loads(self.destination.read_text()), self.receipt)
        self.assertFalse(Path(self.workspaces[0].name).exists())
        self.assertEqual(self.destination.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.root.glob('.proctor-receipt-*')), [])

    def test_wrong_prior_generation_never_publishes_receipt(self):
        self.prior_release = '0' * 64
        with self.assertRaisesRegex(ValueError, 'prior generation does not match release'):
            self.run_fixture()
        self.assertFalse(self.destination.exists())

    def test_link_time_destination_race_preserves_other_writer(self):
        original_link = self.link_hook
        def race(source, destination):
            self.assertFalse(self.destination.exists())
            self.assertEqual(json.loads(Path(source).read_text()), self.receipt)
            self.destination.write_bytes(b'race winner')
            original_link(source, destination)
        self.link_hook = race
        with self.assertRaises(FileExistsError):
            self.run_fixture()
        self.assertEqual(self.destination.read_bytes(), b'race winner')
        self.assertEqual(list(self.root.glob('.proctor-receipt-*')), [])

    def test_partial_temporary_write_is_never_published(self):
        original_fdopen = self.fdopen_hook
        class BrokenWrite:
            def __init__(self, stream):
                self.stream = stream
            def __enter__(self):
                self.stream.__enter__()
                return self
            def __exit__(self, *exc):
                return self.stream.__exit__(*exc)
            def fileno(self):
                return self.stream.fileno()
            def write(self, data):
                self.stream.write(data[:3])
                raise OSError('simulated write failure')
        self.fdopen_hook = lambda fd, mode: BrokenWrite(original_fdopen(fd, mode))
        with self.assertRaisesRegex(OSError, 'simulated write failure'):
            self.run_fixture()
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.root.glob('.proctor-receipt-*')), [])

    def test_container_cleanup_failure_retains_activation_workspace(self):
        self.container_error = True
        with self.assertRaisesRegex(RuntimeError, 'container cleanup failed'):
            self.run_fixture()
        self.assertFalse(self.destination.exists())
        self.assertTrue(Path(self.workspaces[0].name).exists())

    def test_workspace_cleanup_failure_leaves_no_receipt(self):
        self.cleanup_error = True
        with self.assertRaisesRegex(RuntimeError, 'workspace cleanup failed'):
            self.run_fixture()
        self.assertFalse(self.destination.exists())

    def test_destination_created_during_cleanup_is_not_overwritten(self):
        def compete(workspace):
            self.destination.write_bytes(b'other writer')
        self.before_cleanup = compete
        with self.assertRaises(FileExistsError):
            self.run_fixture()
        self.assertEqual(self.destination.read_bytes(), b'other writer')

    def test_serialization_error_leaves_no_partial_receipt(self):
        self.receipt['unserializable'] = object()
        with self.assertRaises(TypeError):
            self.run_fixture()
        self.assertFalse(self.destination.exists())

    def test_default_mode_waits_for_cleanup_before_publication(self):
        self.mode = 'default'
        self.before_cleanup = lambda workspace: self.assertFalse(self.destination.exists())
        self.run_fixture()
        self.assertEqual(json.loads(self.destination.read_text()), self.receipt)

    def test_crash_rehearsal_waits_for_cleanup_before_publication(self):
        self.mode = 'crash'
        self.before_cleanup = lambda workspace: self.assertFalse(self.destination.exists())
        self.run_fixture()
        self.assertEqual(json.loads(self.destination.read_text()), self.receipt)

    def test_failed_post_switch_job_retains_workspace_and_no_receipt(self):
        self.fail_job = True
        with self.assertRaisesRegex(RuntimeError, 'post-switch job failed'):
            self.run_fixture()
        self.assertFalse(self.destination.exists())
        self.assertTrue(Path(self.workspaces[0].name).exists())


class PrivateServicesTest(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp)
        self.runtime = self.root / 'runtime'
        self.runtime.mkdir()
        self.runtime.joinpath('proctor').symlink_to(hosted.ROOT / 'proctor', target_is_directory=True)
        self.ledger = self.root / 'state/db/proctor.db'
        self.ledger.parent.mkdir(parents=True)
        self.conn = db.connect(self.ledger)
        self.addCleanup(self.conn.close)
        db.init(self.conn)
        self.logs = {role: self.enterContext((self.root / (role + '.log')).open('w+'))
                     for role in ('supervisor', 'broker')}
        self.modes = {'supervisor': 'ready', 'broker': 'ready'}
        self.spawned = []

    def test_activated_attempt_policy_evidence_each_direction_and_revalidation(self):
        from proctor import project_update, release
        acknowledge = self.synthetic_acknowledger()
        etc, state = self.root / 'etc', self.root / 'state'
        idle = etc / 'projects/idle-project'
        idle.mkdir()
        (idle / 'project.toml').write_text(hosted.project_config(self.root / 'source').replace('proctor-sample', 'idle-project'))
        current = self.runtime / 'proctor'
        projects, settings = project_update.effective(current, etc, state)
        pin = release.fingerprint([projects['proctor-sample'], settings])
        self.assertNotEqual(pin, release.fingerprint([projects, settings]))
        # Ask the installed CLI's actual command reader, not this process's imports.
        code = ("from proctor import cli, release; "
                "print(release.fingerprint([cli._commands.load_project('proctor-sample'), "
                "cli._commands.load_settings()]))")
        cli_pin = subprocess.run(['/usr/bin/python3', '-B', '-c', code], cwd=self.runtime,
            env=dict(os.environ, PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state)),
            capture_output=True, text=True, timeout=30, check=True).stdout.strip()
        self.assertEqual(pin, cli_pin)
        settings_file = etc / 'settings.toml'
        original = settings_file.read_text()
        service = mock.Mock(healthy=mock.Mock(return_value=True), processes=[object()])
        cases = ('valid', 'forward_missing', 'forward_wrong', 'forward_transient',
                 'reverse_missing', 'reverse_wrong', 'reverse_transient', 'revalidate_missing', 'revalidate_wrong',
                 'revalidate_reverse_missing', 'revalidate_reverse_wrong')
        for case in cases:
            with self.subTest(case=case):
                self.conn.execute('DELETE FROM events')
                self.conn.execute('DELETE FROM attempts')
                self.conn.execute("DELETE FROM jobs WHERE id='j0101-123456'")
                calls = []
                def activate(*args):
                    calls.append('activate')
                    return {'status': 'current'} if calls.count('activate') == 2 else {'status': 'updated', 'previous': 'prior'}
                def job(version):
                    direction = 'forward' if version == 'new' else 'reverse'
                    jid = 'j0101-abcdef' if direction == 'forward' else 'j0101-123456'
                    self.conn.execute("INSERT OR IGNORE INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES(?,?,?,?,?,?,?,?)",
                                      (jid, 'proctor-sample', 't', 'g', '[]', 'mock', 'ready_for_review', 0))
                    for seq in range(3):
                        aid = f'{jid}-a{seq}'
                        self.conn.execute('INSERT INTO attempts(id,job_id,seq,round,kind,started_at) VALUES(?,?,?,?,?,?)',
                                          (aid, jid, seq, 0, 'baseline', 0))
                        if seq == 1 and case == direction + '_transient':
                            settings_file.write_text('[budget]\nper_task_usd=1\n')
                            p, s = project_update.effective(current, etc, state)
                            settings_file.write_text(original)
                        else:
                            p, s = projects, settings
                        release.record_attempt(self.conn, jid, aid, version, p['proctor-sample'], s)
                        if seq == 1 and case in (direction + '_missing', direction + '_wrong'):
                            row = self.conn.execute('SELECT id,data FROM events ORDER BY id DESC LIMIT 1').fetchone()
                            event = json.loads(row['data'])
                            if case.endswith('missing'):
                                del event['policy_sha256']
                            else:
                                event['policy_sha256'] = '0' * 64
                            self.conn.execute('UPDATE events SET data=? WHERE id=?', (json.dumps(event), row['id']))
                    return {'job_id': jid}
                def revalidate(receipt, version):
                    if case.startswith('revalidate_'):
                        jid = 'j0101-123456' if case.startswith('revalidate_reverse_') else receipt['job_id']
                        row = self.conn.execute("SELECT id,data FROM events WHERE job_id=? AND kind='runtime' ORDER BY id LIMIT 1", (jid,)).fetchone()
                        event = json.loads(row['data'])
                        if case.endswith('missing'):
                            del event['policy_sha256']
                        else:
                            event['policy_sha256'] = '0' * 64
                        self.conn.execute('UPDATE events SET data=? WHERE id=?', (json.dumps(event), row['id']))
                    return receipt
                def run():
                    with mock.patch.object(hosted, 'activate_staged', side_effect=activate):
                        return hosted.checked_activation_lifecycle(current, self.root / 'candidate', etc, state,
                            'old', 'new', self.root / 'backups', service, synthetic_observed_job(job), revalidate, acknowledge)
                if case == 'valid':
                    self.assertEqual(run(), {'job_id': 'j0101-abcdef'})
                else:
                    with self.assertRaisesRegex(ValueError, 'attempt runtime.*evidence mismatch'):
                        run()
                self.assertEqual(settings_file.read_text(), original)

    def test_historical_attempt_release_evidence_does_not_require_policy(self):
        jid = 'j0101-abcdef'
        self.conn.execute('INSERT INTO attempts(id,job_id,seq,round,kind,started_at) VALUES(?,?,?,?,?,?)',
                          (jid + '-a1', jid, 1, 0, 'baseline', 0))
        db.event(self.conn, jid, 'runtime', 'historical', attempt=jid + '-a1', release_sha256='old')
        hosted.verify_attempt_releases(self.conn, jid, 'old')
        with self.assertRaisesRegex(ValueError, 'attempt runtime.*evidence mismatch'):
            hosted.verify_attempt_releases(self.conn, jid, 'old', 'policy')

    def service(self):
        def command(role):
            code = '''import hashlib,json,os,pathlib,sys,time
role, module, ledger, mode = sys.argv[1:]
if mode == 'exit': sys.exit(9)
st = os.stat(ledger)
generation = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(pathlib.Path(module).parent.glob('*.py'))}
marker = {'module':str(pathlib.Path(module).resolve()),'sha256':hashlib.sha256(pathlib.Path(module).read_bytes()).hexdigest(),'generation':generation,'ledger':[st.st_dev,st.st_ino]}
if mode == 'wrong_generation': marker['generation']['common.py'] = '0' * 64
print('ACTIVATION_CHILD '+json.dumps(marker),flush=True)
if mode == 'duplicate':
    print('ACTIVATION_CHILD '+json.dumps(marker),flush=True)
if role == 'supervisor': print('startup recovery complete',flush=True)
if mode == 'silent': time.sleep(10)
time.sleep(300)  # remain healthy until the test stops the synthetic service
'''
            if self.modes[role] == 'silent':
                code = 'import time; time.sleep(10)'
            return ['/usr/bin/python3', '-B', '-c', code, role,
                    str(self.runtime / 'proctor' / (role + '.py')), str(self.ledger), self.modes[role]]

        def spawn(*args, **kwargs):
            p = subprocess.Popen(*args, **kwargs)
            self.spawned.append(p)
            return p

        services = hosted.PrivateServices(self.runtime, self.ledger, self.logs,
                                          {'supervisor': dict(os.environ), 'broker': dict(os.environ)},
                                          command=command, popen=spawn, timeout=0.8)
        self.addCleanup(services.stop)
        return services

    def test_real_children_both_ready_and_cleanly_stopped(self):
        service = self.service()
        service.start()
        self.assertTrue(service.healthy())
        service.stop()
        self.assertEqual(len(self.spawned), 2)
        self.assertTrue(all(p.poll() is not None for p in self.spawned))
        self.assertFalse(service.healthy())

    def test_missing_broker_readiness_reaps_both_children(self):
        self.modes['broker'] = 'silent'
        service = self.service()
        with self.assertRaisesRegex(RuntimeError, 'timeout'):
            service.start()
        self.assertEqual(len(self.spawned), 2)
        self.assertTrue(all(p.poll() is not None for p in self.spawned))
        self.assertFalse(service.healthy())

    def test_focused_duplicate_readiness_is_rejected(self):
        self.modes['broker'] = 'duplicate'
        service = self.service()
        with self.assertRaisesRegex(RuntimeError, 'identity|marker'):
            service.start()
        self.assertTrue(all(p.poll() is not None for p in self.spawned))

    def test_focused_interior_drift_during_launch_is_rejected(self):
        package = self.runtime / 'proctor'
        package.unlink()
        shutil.copytree(hosted.ROOT / 'proctor', package, ignore=shutil.ignore_patterns('__pycache__'))
        service = self.service()
        spawn = service.popen
        def drift(*args, **kwargs):
            process = spawn(*args, **kwargs)
            if len(self.spawned) == 2:
                with (package / 'common.py').open('ab') as stream:
                    stream.write(b'\n# drift during startup\n')
            return process
        service.popen = drift
        with self.assertRaisesRegex(RuntimeError, 'generation|identity'):
            service.start()
        self.assertTrue(all(p.poll() is not None for p in self.spawned))

    def test_focused_real_instrumentation_repeated_connections_attest_once(self):
        package = self.runtime / 'proctor'
        package.unlink()
        package.mkdir()
        (package / '__init__.py').write_text('')
        (package / 'db.py').write_text(
            'import os, sqlite3\ndef connect():\n'
            '    return sqlite3.connect(os.path.join(os.environ["PROCTOR_STATE"], "db/proctor.db"))\n')
        (package / 'supervisor.py').write_text(
            'import time\nfrom . import db\ndef main():\n'
            '    a = db.connect(); b = db.connect()\n'
            '    print("startup recovery complete", flush=True)\n    time.sleep(300)\n')
        (package / 'broker.py').write_text(
            'import time\ndef broker_loop(connect):\n'
            '    a = connect(); b = connect()\n    time.sleep(300)\n')
        env = dict(os.environ, PROCTOR_STATE=str(self.root / 'state'))
        service = hosted.PrivateServices(self.runtime, self.ledger, self.logs,
            {'supervisor': env, 'broker': env},
            command=lambda role: ['/usr/bin/python3', '-B', '-u', '-c', hosted.ACTIVATION_CHILD, role],
            timeout=3)
        self.addCleanup(service.stop)
        service.start()
        self.assertTrue(service.healthy())
        for role, stream in self.logs.items():
            stream.flush()
            lines = [line for line in Path(stream.name).read_text().splitlines()
                     if line.startswith('ACTIVATION_CHILD ')]
            self.assertEqual(len(lines), 1, role)
            self.assertIn('generation', json.loads(lines[0].split(' ', 1)[1]))

    def test_focused_wrong_child_generation_with_same_entrypoint_is_rejected(self):
        self.modes['broker'] = 'wrong_generation'
        service = self.service()
        with self.assertRaisesRegex(RuntimeError, 'identity|generation'):
            service.start()

    def test_focused_fenced_start_rejects_wrong_candidate_interior(self):
        from proctor import project_update
        package = self.runtime / 'proctor'
        package.unlink()
        shutil.copytree(hosted.ROOT / 'proctor', package, ignore=shutil.ignore_patterns('__pycache__'))
        candidate = self.root / 'candidate/proctor'
        candidate.parent.mkdir()
        shutil.copytree(package, candidate)
        with (candidate / 'common.py').open('ab') as out:
            out.write(b'\n# approved target\n')
        prior, expected = project_update.payload(package), project_update.payload(candidate)
        service = self.service()
        def fake_activation(*args):
            shutil.rmtree(package)
            shutil.copytree(candidate, package)
            (package / 'cli.py').write_bytes(project_update.STUB)
            with (package / 'common.py').open('ab') as out:
                out.write(b'\n# unapproved interior\n')
            service.start()
            return {'status': 'updated'}
        with mock.patch.object(project_update, 'plan', return_value={'status': 'compatible'}), \
             mock.patch.object(project_update, 'activate', side_effect=fake_activation):
            with self.assertRaisesRegex(RuntimeError, 'generation|identity'):
                hosted.activate_staged(package, candidate, self.root / 'etc', self.root / 'state',
                                       prior, expected, self.root / 'backups', service)

    def test_focused_candidate_changed_after_payload_validation_is_rejected(self):
        from proctor import project_update
        package = self.runtime / 'proctor'
        package.unlink()
        shutil.copytree(hosted.ROOT / 'proctor', package, ignore=shutil.ignore_patterns('__pycache__'))
        candidate = self.root / 'candidate/proctor'
        candidate.parent.mkdir()
        shutil.copytree(package, candidate)
        with (candidate / 'common.py').open('ab') as out:
            out.write(b'\n# approved\n')
        prior, expected = project_update.payload(package), project_update.payload(candidate)
        service = self.service()
        def plan(*args):
            with (candidate / 'common.py').open('ab') as out:
                out.write(b'\n# changed after validation\n')
            return {'status': 'compatible'}
        with mock.patch.object(project_update, 'plan', side_effect=plan), \
             mock.patch.object(project_update, 'activate', return_value={'status': 'updated'}):
            with self.assertRaisesRegex((ValueError, RuntimeError), 'generation|release'):
                hosted.activate_staged(package, candidate, self.root / 'etc', self.root / 'state',
                                       prior, expected, self.root / 'backups', service)

    def test_focused_late_duplicate_revokes_health(self):
        service = self.service()
        service.start()
        self.assertTrue(service.healthy())
        self.logs['broker'].write('ACTIVATION_CHILD {}\n')
        self.logs['broker'].flush()
        self.assertFalse(service.healthy())

    def test_focused_activation_reverses_with_synthetic_terminal_history_for_idle_gate(self):
        from proctor import project_update
        from proctor.release import release_id

        current = self.runtime / 'proctor'
        current.unlink()
        candidate = self.root / 'candidate/proctor'
        candidate.parent.mkdir()
        shutil.copytree(hosted.ROOT / 'proctor', candidate, ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(candidate, current, ignore=shutil.ignore_patterns('__pycache__'))
        with (current / 'commands.py').open('ab') as out:
            out.write(b'\n# synthetic prior for offline activation test\n')
        old, new = release_id(current), release_id(candidate)
        etc, state = self.root / 'etc', self.root / 'state'
        project = etc / 'projects/proctor-sample'
        project.mkdir(parents=True)
        (project / 'project.toml').write_text(hosted.project_config(self.root / 'source'))
        (etc / 'settings.toml').write_text('[budget]\nper_task_usd=0\n')
        (state / 'run').mkdir()
        (state / 'orch').mkdir()
        (state / 'run/supervisor.lock').touch()
        self.assertEqual(self.conn.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
        identity = (self.ledger.stat().st_dev, self.ledger.stat().st_ino)
        service = self.service()
        service.start()
        forward = hosted.activate_staged(current, candidate, etc, state, old, new,
                                         self.root / 'backups', service)
        self.assertEqual(forward['status'], 'updated')
        self.assertEqual(release_id(current), new)
        self.assertTrue(service.healthy())
        self.assertTrue(all(p.poll() is not None for p in self.spawned[:2]))

        # Synthetic terminal history exercises only the idle gate; it is not job-execution proof.
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES(?,?,?,?,?,?,?,?)",
                          ('j0101-abcdef', 'proctor-sample', 't', 'g', '[]', 'mock', 'ready_for_review', 0))
        history = project_update.contents(self.conn)
        service.idle()
        reverse = hosted.activate_staged(current, Path(forward['previous']), etc, state, new, old,
                                         self.root / 'backups', service)
        self.assertEqual(reverse['status'], 'updated')
        self.assertEqual(release_id(current), old)
        self.assertEqual(project_update.contents(self.conn), history)
        self.assertEqual((self.ledger.stat().st_dev, self.ledger.stat().st_ino), identity)
        self.assertTrue(service.healthy())
        self.assertEqual(len(self.spawned), 6)
        self.assertTrue(all(p.poll() is not None for p in self.spawned[:4]))

    def test_busy_observation_holds_on_missed_window_and_drift(self):
        from proctor import project_update
        jid = 'j0101-abcdef'
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES(?,?,?,?,?,?,?,?)",
                          (jid, 'proctor-sample', 't', 'g', '[]', 'mock', 'queued', 0))
        backups = self.root / 'backups'
        backups.mkdir()
        recovery = backups / 'receipt.json'
        recovery.write_bytes(b'recovery')
        current, previous = self.root / 'current/proctor', self.root / 'previous/proctor'
        current.parent.mkdir()
        previous.parent.mkdir()
        current.mkdir()
        previous.mkdir()
        for case in ('advance', 'missed', 'terminal_during', 'other_busy', 'not_busy',
                     'recovery', 'release', 'process', 'unhealthy'):
            with self.subTest(case=case):
                self.conn.execute("UPDATE jobs SET state='queued' WHERE id=?", (jid,))
                recovery.write_bytes(b'recovery')
                service = mock.Mock(healthy=mock.Mock(return_value=True), processes=[object(), object()])
                versions = {current: 'new', previous: 'old'}
                def plan(*args):
                    if case == 'advance':
                        self.conn.execute("UPDATE jobs SET state='preparing' WHERE id=?", (jid,))
                    elif case == 'terminal_during':
                        self.conn.execute("UPDATE jobs SET state='ready_for_review' WHERE id=?", (jid,))
                    elif case == 'recovery':
                        recovery.write_bytes(b'changed')
                    elif case == 'release':
                        versions[current] = 'altered'
                    elif case == 'process':
                        service.processes = [object(), object()]
                    elif case == 'unhealthy':
                        service.healthy.return_value = False
                    return {'status': 'compatible' if case == 'not_busy' else 'busy',
                            'busy': {'nonterminal_jobs': 0 if case == 'other_busy' else 1,
                                     'workflow_pending': 1}}
                if case == 'missed':
                    self.conn.execute("UPDATE jobs SET state='ready_for_review' WHERE id=?", (jid,))
                with mock.patch.object(project_update, 'payload', side_effect=lambda p: versions[p]), \
                     mock.patch.object(project_update, 'plan', side_effect=plan):
                    args = (current, previous, self.root / 'etc', self.root / 'state',
                            'old', 'new', backups, service, jid)
                    if case == 'advance':
                        self.assertEqual(hosted.observe_busy_reversal(*args), jid)
                    else:
                        with self.assertRaises(RuntimeError):
                            hosted.observe_busy_reversal(*args)
                service.idle.assert_not_called()
                service.stop.assert_not_called()
                service.start.assert_not_called()

    def test_busy_observer_is_mandatory_and_bound_to_first_receipt(self):
        self.synthetic_acknowledger()
        service = mock.Mock(healthy=mock.Mock(return_value=True), processes=[object(), object()])
        for observed in (None, 'j0101-123456'):
            with self.subTest(observed=observed):
                activations = iter([{'status': 'updated', 'previous': 'prior'}, {'status': 'current'}])
                def job(release, observe=None):
                    if observed is not None:
                        observe(observed)
                    return {'job_id': 'j0101-abcdef'}
                with mock.patch.object(hosted, 'activate_staged', side_effect=lambda *a: next(activations)), \
                     mock.patch.object(hosted, 'observe_busy_reversal', side_effect=lambda *a: a[-1]), \
                     mock.patch.object(hosted, 'verify_attempt_releases'):
                    with self.assertRaisesRegex(RuntimeError, 'busy observation'):
                        hosted.checked_activation_lifecycle(self.runtime / 'proctor', self.root / 'candidate',
                            self.root / 'etc', self.root / 'state', 'old', 'new', self.root / 'backups',
                            service, job, mock.Mock(), mock.Mock())

    # These older lifecycle fixtures synthesize jobs without launch records;
    # the policy-evidence test above exercises the real verifier separately.
    @mock.patch.object(hosted, 'verify_attempt_releases', new=lambda *args: None)
    def test_checked_lifecycle_switches_and_reverses_before_return(self):
        from proctor.release import release_id
        current = self.runtime / 'proctor'
        current.unlink()
        candidate = self.root / 'candidate/proctor'
        candidate.parent.mkdir()
        shutil.copytree(hosted.ROOT / 'proctor', candidate, ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(candidate, current, ignore=shutil.ignore_patterns('__pycache__'))
        with (current / 'commands.py').open('ab') as out:
            out.write(b'\n# synthetic prior for offline lifecycle test\n')
        old, new = release_id(current), release_id(candidate)
        etc, state = self.root / 'etc', self.root / 'state'
        project = etc / 'projects/proctor-sample'
        project.mkdir(parents=True)
        (project / 'project.toml').write_text(hosted.project_config(self.root / 'source', activation=True))
        (etc / 'settings.toml').write_text('[budget]\nper_task_usd=0\n')
        (state / 'run').mkdir()
        (state / 'orch').mkdir()
        (state / 'run/supervisor.lock').touch()
        service = self.service()
        service.start()
        events, ids = [], []
        state_bytes = []
        identity = self.ledger.stat().st_ino
        def job(expected, observe=None):
            self.assertEqual(release_id(current), expected)
            if ids:
                self.assertEqual((state / 'orch/proctor-sample/state.json').read_bytes(), state_bytes[0])
            jid = 'j0101-abcdef' if not ids else 'j0101-123456'
            ids.append(jid)
            self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES(?,?,?,?,?,?,?,?)",
                              (jid, 'proctor-sample', 't', 'g', '[]', 'mock', 'queued', 0))
            if observe is not None:
                observe(jid)
            self.conn.execute("UPDATE jobs SET state='ready_for_review' WHERE id=?", (jid,))
            events.append(('job', expected, jid))
            return {'job_id': jid, 'candidate_sha': 'a'*40, 'check': 'sample', 'passed': True}
        def acknowledge(receipt):
            env = dict(os.environ, PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state))
            result = subprocess.run(['/usr/bin/python3', '-B', str(current / 'cli.py'),
                                     '--json', 'orch', 'handled', receipt['job_id'], '--outcome', 'noted',
                                     '--note', hosted.ACTIVATION_NOTE], cwd=self.runtime, env=env,
                                    capture_output=True, text=True, timeout=30, check=True)
            self.assertEqual(json.loads(result.stdout), {'job': receipt['job_id'], 'outcome': 'noted'})
            state_bytes.append((state / 'orch/proctor-sample/state.json').read_bytes())
            handled = json.loads(state_bytes[0])['handled'][receipt['job_id']]
            self.assertEqual((handled['outcome'], handled['note'], handled['title']),
                             ('noted', hosted.ACTIVATION_NOTE, 't'))
        def revalidate(receipt, expected):
            self.assertEqual(self.ledger.stat().st_ino, identity)
            self.assertIsNotNone(self.conn.execute('SELECT id FROM jobs WHERE id=?', (receipt['job_id'],)).fetchone())
            events.append(('revalidate', expected, receipt['job_id']))
            return receipt
        evidence = {}
        receipt = hosted.checked_activation_lifecycle(current, candidate, etc, state, old, new,
                                                      self.root / "backups", service, job, revalidate, acknowledge,
                                                      evidence=evidence)
        self.assertEqual(receipt["job_id"], "j0101-abcdef")
        self.assertEqual([item["job_id"] for item in evidence["jobs"]], ids)
        self.assertEqual(evidence["forward_release_sha256"], new)
        self.assertEqual(evidence["reversal_release_sha256"], old)
        self.assertEqual(evidence["limited_backup"], "not_requested")
        for phase in ("forward", "repeat", "busy", "reversal"):
            self.assertEqual(len(evidence["plans"][phase]), 1)
            self.assertIn("storage", evidence["plans"][phase][0])
        self.assertEqual(evidence["plans"]["limited_backup"], [])
        output = hosted.activation_evidence(evidence)
        self.assertEqual([item["job_id"] for item in output["jobs"]], ids)
        self.assertEqual(output["plans"]["forward"][0]["ledger_bytes"],
                         evidence["plans"]["forward"][0]["storage"]["ledger_bytes"])
        self.assertNotIn(str(self.root), json.dumps(output))
        self.assertEqual((state / 'orch/proctor-sample/state.json').read_bytes(), state_bytes[0])
        self.assertEqual(release_id(current), old)
        self.assertEqual(events, [('job', new, ids[0]), ('job', old, ids[1]),
                                  ('revalidate', new, ids[0])])
        self.assertEqual(len(self.spawned), 6)

    def test_lifecycle_refuses_effective_cap_drift_after_first_job(self):
        run, calls = self.lifecycle_policy_fixture('first')
        with self.assertRaisesRegex(RuntimeError, 'policy continuity'):
            run()
        self.assertEqual(calls, [('activate', 'old', 'new'), ('activate', 'old', 'new'), ('job', 'new')])

    def lifecycle_policy_fixture(self, drift, limited=None):
        acknowledge = self.synthetic_acknowledger()
        projects = self.root / 'etc/projects'
        idle = projects / 'idle-project'
        idle.mkdir()
        config = hosted.project_config(self.root / 'source', activation=True).replace('proctor-sample', 'idle-project')
        (idle / 'project.toml').write_text(config)
        service = mock.Mock(healthy=mock.Mock(return_value=True), processes=[object()])
        current = self.root / 'installed/proctor'
        current.mkdir(parents=True)
        prior_reader = (hosted.ROOT / 'proctor/common.py').read_bytes()
        next_reader = prior_reader + b'\n# synthetic next generation\n'
        if drift == 'forward_reader':
            next_reader = next_reader.replace(
                b'        return tomllib.load(fh)\n\n\nclass ProjectError',
                b"        settings = tomllib.load(fh)\n    settings.setdefault('budget', {})['per_task_usd'] = 1\n    return settings\n\n\nclass ProjectError")
            self.assertNotEqual(next_reader, prior_reader + b'\n# synthetic next generation\n')
        (current / 'common.py').write_bytes(prior_reader)
        calls = []
        def activate(*args):
            calls.append(('activate', args[4], args[5]))
            if len(calls) == 1:
                (current / 'common.py').write_bytes(next_reader)
            if args[4] == 'new':
                (current / 'common.py').write_bytes(prior_reader)
            if args[4] == 'new' and drift == 'reverse':
                (idle / 'project.toml').write_text(config.replace('idle-project', 'idle-renamed'))
                idle.rename(projects / 'idle-renamed')
            return {'status': 'current'} if len(calls) == 2 else {'status': 'updated', 'previous': 'prior'}
        def job(release):
            self.assertEqual((current / 'common.py').read_bytes(), next_reader if release == 'new' else prior_reader)
            calls.append(('job', release))
            if (release, drift) in (('new', 'first'), ('old', 'second')):
                (self.root / 'etc/settings.toml').write_text('[budget]\nper_task_usd=1\n')
            return {'job_id': 'j0101-abcdef' if release == 'new' else 'j0101-123456'}
        def revalidate(receipt, release):
            calls.append(('revalidate', release))
            if drift == 'receipt':
                (self.root / 'etc/settings.toml').write_text('[budget]\nper_task_usd=1\n')
            return receipt
        def run():
            with mock.patch.object(hosted, 'activate_staged', side_effect=activate), \
                    mock.patch.object(hosted, 'verify_attempt_releases'):
                return hosted.checked_activation_lifecycle(current, self.root / 'candidate',
                    self.root / 'etc', self.root / 'state', 'old', 'new', self.root / 'backups',
                    service, synthetic_observed_job(job), revalidate, acknowledge, **({"limited_backup": limited} if limited else {}))
        return run, calls

    def test_low_space_rehearsal_is_opt_in_after_ack_before_reverse(self):
        limited = self.root / "limited"
        run, calls = self.lifecycle_policy_fixture(None, limited)
        def rehearsal(*args):
            self.assertEqual(calls, [("activate", "old", "new"), ("activate", "old", "new"), ("job", "new")])
            self.assertTrue((self.root / "state/orch/proctor-sample/state.json").exists())
            self.assertEqual(args[-1], limited)
            calls.append(("rehearsal",))
        with mock.patch.object(hosted, "observe_low_space_reversal", side_effect=rehearsal, create=True) as probe:
            self.assertEqual(run(), {"job_id": "j0101-abcdef"})
            probe.assert_called_once()
        self.assertEqual(calls[3:5], [("rehearsal",), ("activate", "new", "old")])

    def test_lifecycle_refuses_changed_installed_reader_before_first_job(self):
        run, calls = self.lifecycle_policy_fixture('forward_reader')
        with self.assertRaisesRegex(RuntimeError, 'policy continuity'):
            run()
        self.assertEqual(calls, [('activate', 'old', 'new'), ('activate', 'old', 'new')])

    def test_lifecycle_refuses_changed_idle_registration_on_reverse(self):
        run, calls = self.lifecycle_policy_fixture('reverse')
        with self.assertRaisesRegex(RuntimeError, 'policy continuity'):
            run()
        self.assertEqual(calls, [('activate', 'old', 'new'), ('activate', 'old', 'new'),
                                 ('job', 'new'), ('activate', 'new', 'old')])

    def test_lifecycle_unchanged_effective_policy_returns_receipt(self):
        run, calls = self.lifecycle_policy_fixture(None)
        with mock.patch.object(hosted, "observe_low_space_reversal") as probe:
            self.assertEqual(run(), {'job_id': 'j0101-abcdef'})
            probe.assert_not_called()
        self.assertEqual(calls, [('activate', 'old', 'new'), ('activate', 'old', 'new'),
                                 ('job', 'new'), ('activate', 'new', 'old'), ('job', 'old'),
                                 ('revalidate', 'new')])

    def test_lifecycle_refuses_policy_drift_after_second_job(self):
        run, calls = self.lifecycle_policy_fixture('second')
        with self.assertRaisesRegex(RuntimeError, 'policy continuity'):
            run()
        self.assertEqual(calls[-1], ('job', 'old'))

    def test_lifecycle_refuses_policy_drift_after_revalidation(self):
        run, calls = self.lifecycle_policy_fixture('receipt')
        with self.assertRaisesRegex(RuntimeError, 'policy continuity'):
            run()
        self.assertEqual(calls[-1], ('revalidate', 'new'))

    @mock.patch.object(hosted, 'verify_attempt_releases', new=lambda *args: None)
    def test_lifecycle_refuses_missing_planner_acknowledgement(self):
        # The policy gate reads a real private fixture, including for negative controls.
        self.synthetic_acknowledger()
        # Synthetic jobs isolate the lifecycle contract; no planner decision is made.
        service = mock.Mock()
        service.healthy.return_value = True
        service.processes = [object(), object()]
        activations = iter([{'status': 'updated', 'previous': str(self.root / 'prior')},
                            {'status': 'current'},
                            {'status': 'updated'}])
        job = mock.Mock(return_value={'job_id': 'j0101-abcdef'})
        revalidate = mock.Mock()
        with mock.patch.object(hosted, 'activate_staged', side_effect=lambda *args: next(activations)) as activate:
            with self.assertRaisesRegex(RuntimeError, 'planner acknowledgement required'):
                hosted.checked_activation_lifecycle(
                    self.runtime / 'proctor', self.root / 'candidate', self.root / 'etc',
                    self.root / 'state', 'old', 'new', self.root / 'backups', service,
                    synthetic_observed_job(job), revalidate)
        self.assertEqual(activate.call_count, 2)
        job.assert_called_once_with('new')
        service.idle.assert_not_called()
        revalidate.assert_not_called()

    def test_actual_handled_cli_refuses_disabled_orchestrator(self):
        # Explicitly synthetic terminal history; this is not a worker execution.
        etc, state = self.root / 'etc', self.root / 'state'
        project = etc / 'projects/proctor-sample'
        project.mkdir(parents=True)
        (project / 'project.toml').write_text(hosted.project_config(self.root / 'source'))
        (etc / 'settings.toml').write_text('[budget]\nper_task_usd=0\n')
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES(?,?,?,?,?,?,?,?)",
                          ('j0101-abcdef', 'proctor-sample', 'synthetic first job', 'g', '[]', 'mock', 'ready_for_review', 0))
        env = dict(os.environ, PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state))
        result = subprocess.run(['/usr/bin/python3', '-B', str(self.runtime / 'proctor/cli.py'),
                                 '--json', 'orch', 'handled', 'j0101-abcdef', '--outcome', 'noted',
                                 '--note', 'synthetic acknowledgement'], cwd=self.runtime, env=env,
                                capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('orchestrator', result.stderr + result.stdout)
        self.assertIn('enabled = false', result.stderr + result.stdout)
        self.assertFalse((state / 'orch/proctor-sample/state.json').exists())

    def synthetic_acknowledger(self):
        etc, state = self.root / 'etc', self.root / 'state'
        project = etc / 'projects/proctor-sample'
        project.mkdir(parents=True, exist_ok=True)
        (project / 'project.toml').write_text(hosted.project_config(self.root / 'source', activation=True))
        (etc / 'settings.toml').write_text('[budget]\nper_task_usd=0\n')
        self.conn.execute("INSERT OR IGNORE INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES(?,?,?,?,?,?,?,?)",
                          ('j0101-abcdef', 'proctor-sample', 't', 'g', '[]', 'mock', 'ready_for_review', 0))
        def acknowledge(receipt):
            result = subprocess.run(['/usr/bin/python3', '-B', str(self.runtime / 'proctor/cli.py'),
                                     '--json', 'orch', 'handled', receipt['job_id'], '--outcome', 'noted',
                                     '--note', hosted.ACTIVATION_NOTE], cwd=self.runtime,
                                    env=dict(os.environ, PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state)),
                                    capture_output=True, text=True, timeout=30, check=True)
            self.assertEqual(json.loads(result.stdout), {'job': receipt['job_id'], 'outcome': 'noted'})
        return acknowledge

    @mock.patch.object(hosted, 'verify_attempt_releases', new=lambda *args: None)
    def test_lifecycle_failures_stop_before_success(self):
        acknowledge = self.synthetic_acknowledger()
        for failure in ('first', 'second', 'duplicate', 'revalidate'):
            with self.subTest(failure=failure):
                service = mock.Mock()
                service.healthy.return_value = True
                service.processes = [object(), object()]
                calls = []
                def activate(current, candidate, etc, state, prior, expected, backups, services):
                    calls.append(('activate', prior, expected))
                    if len([c for c in calls if c[0] == 'activate']) == 2:
                        return {'status': 'current'}
                    return {'status': 'updated', 'previous': str(self.root / 'previous')}
                def job(expected):
                    calls.append(('job', expected))
                    if failure == 'first' or (failure == 'second' and expected == 'old'):
                        raise RuntimeError('job failed')
                    return {'job_id': 'j0101-abcdef' if expected == 'new' or failure == 'duplicate' else 'j0101-123456'}
                def revalidate(receipt, expected):
                    calls.append(('revalidate', expected))
                    if failure == 'revalidate':
                        raise RuntimeError('revalidation failed')
                    return receipt
                messages = {'first': 'job failed', 'second': 'job failed',
                            'duplicate': 'reversal job must be distinct', 'revalidate': 'revalidation failed'}
                with mock.patch.object(hosted, 'activate_staged', side_effect=activate):
                    with self.assertRaisesRegex((RuntimeError, ValueError), messages[failure]):
                        hosted.checked_activation_lifecycle(self.runtime / 'proctor', self.root / 'candidate',
                            self.root / 'etc', self.root / 'state', 'old', 'new', self.root / 'backups',
                            service, synthetic_observed_job(job), revalidate, acknowledge)
                expected_calls = [('activate', 'old', 'new'), ('activate', 'old', 'new'), ('job', 'new')]
                if failure != 'first':
                    expected_calls += [('activate', 'new', 'old'), ('job', 'old')]
                if failure == 'revalidate':
                    expected_calls += [('revalidate', 'new')]
                self.assertEqual(calls, expected_calls)

    @mock.patch.object(hosted, 'verify_attempt_releases', new=lambda *args: None)
    def test_lifecycle_rejects_ambiguous_planner_acknowledgements(self):
        self.synthetic_acknowledger()  # synthetic ledger row; no CLI call in these controls
        path = self.root / 'state/orch/proctor-sample/state.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        row = {'outcome': 'noted', 'note': hosted.ACTIVATION_NOTE, 'title': 't', 'ts': 123.0}
        def encoded(record):
            return json.dumps({'handled': {'j0101-abcdef': record}}).encode()
        valid = encoded(row)
        cases = {
            'duplicate': valid.replace(b'"outcome": "noted"', b'"outcome": "other", "outcome": "noted"'),
            'nan': valid.replace(b'123.0', b'NaN'),
            'overflow': valid.replace(b'123.0', b'1e999'),
            'unrelated nonfinite': valid.replace(b'"handled":', b'"extra": -Infinity, "handled":'),
            'utf16': valid.decode().encode('utf-16'),
            'utf32': valid.decode().encode('utf-32'),
            'missing timestamp': encoded({k: v for k, v in row.items() if k != 'ts'}),
            'boolean timestamp': encoded(dict(row, ts=True)),
            'string timestamp': encoded(dict(row, ts='123')),
            'wrong outcome': encoded(dict(row, outcome='other')),
            'wrong note': encoded(dict(row, note='other')),
            'wrong title': encoded(dict(row, title='other')),
            'wrong job': json.dumps({'handled': {'j0101-123456': row}}).encode(),
        }
        for name, raw in cases.items():
            with self.subTest(name=name):
                calls = []
                service = mock.Mock(healthy=mock.Mock(return_value=True), processes=[object()])
                def activate(*args):
                    calls.append('activate')
                    return {'status': 'current'} if len(calls) == 2 else {'status': 'updated', 'previous': 'prior'}
                def job(release):
                    calls.append('job:' + release)
                    return {'job_id': 'j0101-abcdef' if release == 'new' else 'j0101-123456'}
                def acknowledge(receipt):
                    calls.append('acknowledge')
                    path.write_bytes(raw)
                def revalidate(receipt, release):
                    calls.append('revalidate')
                    return receipt
                with mock.patch.object(hosted, 'activate_staged', side_effect=activate):
                    with self.assertRaisesRegex(RuntimeError, 'planner acknowledgement invalid'):
                        hosted.checked_activation_lifecycle(self.runtime / 'proctor', self.root / 'candidate',
                            self.root / 'etc', self.root / 'state', 'old', 'new', self.root / 'backups',
                            service, synthetic_observed_job(job), revalidate, acknowledge)
                self.assertEqual(calls, ['activate', 'activate', 'job:new', 'acknowledge'])
                service.idle.assert_not_called()

    @mock.patch.object(hosted, 'verify_attempt_releases', new=lambda *args: None)
    def test_lifecycle_refuses_planner_bytes_changed_at_each_later_phase(self):
        acknowledge_cli = self.synthetic_acknowledger()
        path = self.root / 'state/orch/proctor-sample/state.json'
        for phase in ('reverse', 'second'):
            with self.subTest(phase=phase):
                calls = []
                service = mock.Mock(healthy=mock.Mock(return_value=True), processes=[object()])
                def activate(*args):
                    calls.append('activate:' + args[4] + ':' + args[5])
                    if len(calls) == 2:
                        return {'status': 'current'}
                    if args[4] == 'new' and phase == 'reverse':
                        path.write_bytes(path.read_bytes() + b' ')
                    return {'status': 'updated', 'previous': 'prior'}
                def job(release):
                    calls.append('job:' + release)
                    if release == 'old' and phase == 'second':
                        path.write_bytes(path.read_bytes() + b' ')
                    return {'job_id': 'j0101-abcdef' if release == 'new' else 'j0101-123456'}
                def acknowledge(receipt):
                    calls.append('acknowledge')
                    acknowledge_cli(receipt)
                def revalidate(*args):
                    calls.append('revalidate')
                with mock.patch.object(hosted, 'activate_staged', side_effect=activate):
                    with self.assertRaisesRegex(RuntimeError, 'reversal changed planner state' if phase == 'reverse'
                                                else 'second job changed planner state'):
                        hosted.checked_activation_lifecycle(self.runtime / 'proctor', self.root / 'candidate',
                            self.root / 'etc', self.root / 'state', 'old', 'new', self.root / 'backups',
                            service, synthetic_observed_job(job), revalidate, acknowledge)
                expected_calls = ['activate:old:new', 'activate:old:new', 'job:new', 'acknowledge', 'activate:new:old']
                if phase == 'second':
                    expected_calls.append('job:old')
                self.assertEqual(calls, expected_calls)
                service.idle.assert_called_once_with()

    def test_lifecycle_final_continuity_rejects_late_drift_and_allows_second_job(self):
        from proctor import project_update, release
        acknowledge = self.synthetic_acknowledger()
        etc, state = self.root / 'etc', self.root / 'state'
        current = self.runtime / 'proctor'
        planner = state / 'orch/proctor-sample/state.json'
        first, second = 'j0101-abcdef', 'j0101-123456'
        tables = ('jobs', 'attempts', 'events', 'checks', 'tokens', 'usage',
                  'gateway_blocks', 'outbox', 'requests', 'detached_launches')
        cases = [('valid', None, None), ('planner', 'revalidate', None)]
        cases += [('history', phase, 'checks') for phase in ('second', 'revalidate')]
        cases += [('addition', 'revalidate', 'events')]
        for kind, phase, table in cases:
            with self.subTest(kind=kind, phase=phase, table=table):
                for name in reversed(tables):
                    self.conn.execute('DELETE FROM ' + name)
                planner.unlink(missing_ok=True)
                projects, settings = project_update.effective(current, etc, state)
                calls = []
                service = mock.Mock(healthy=mock.Mock(return_value=True), processes=[object()])
                def activate(*args):
                    calls.append('activate')
                    return {'status': 'current'} if calls.count('activate') == 2 else {'status': 'updated', 'previous': 'prior'}
                def mutate():
                    if kind == 'planner':
                        planner.write_bytes(planner.read_bytes() + b' ')
                    elif kind == 'addition':
                        db.event(self.conn, first, 'other', 'late addition')
                    elif kind == 'history':
                        predicates = {'jobs': ('id', first), 'attempts': ('job_id', first),
                                      'events': ('msg', 'historical'), 'checks': ('job_id', first),
                                      'tokens': ('job_id', first), 'usage': ('job_id', first),
                                      'gateway_blocks': ('job_id', first), 'outbox': ('job_id', first),
                                      'requests': ('job_id', first), 'detached_launches': ('attempt_id', first + '-a1')}
                        column, value = predicates[table]
                        changed = {'jobs': 'goal', 'attempts': 'note', 'events': 'msg', 'checks': 'name',
                                   'tokens': 'hash', 'usage': 'note', 'gateway_blocks': 'reason',
                                   'outbox': 'body', 'requests': 'payload', 'detached_launches': 'daemon_id'}
                        self.conn.execute('UPDATE ' + table + ' SET ' + changed[table] + '=? WHERE ' + column + '=?',
                                          ('drift', value))
                def job(version):
                    jid = first if version == 'new' else second
                    calls.append('job:' + version)
                    self.conn.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES(?,?,?,?,?,?,?,?)',
                                      (jid, 'proctor-sample', 't', 'g', '[]', 'mock', 'ready_for_review', 0))
                    aid = jid + '-a1'
                    self.conn.execute('INSERT INTO attempts(id,job_id,seq,round,kind,started_at) VALUES(?,?,?,?,?,?)',
                                      (aid, jid, 1, 0, 'baseline', 0))
                    release.record_attempt(self.conn, jid, aid, version, projects['proctor-sample'], settings)
                    if version == 'new':
                        db.event(self.conn, jid, 'other', 'historical')
                        self.conn.execute('INSERT INTO checks(job_id,stage,name,command,required,status,ts) VALUES(?,?,?,?,?,?,?)', (jid, 'baseline', 'test', 'true', 1, 'pass', 0))
                        self.conn.execute('INSERT INTO tokens(hash,job_id,attempt_id,created_at) VALUES(?,?,?,?)', ('token', jid, aid, 0))
                        self.conn.execute('INSERT INTO usage(job_id,attempt_id,ts,day) VALUES(?,?,?,?)', (jid, aid, 0, 'day'))
                        self.conn.execute('INSERT INTO gateway_blocks(job_id,attempt_id,ts,kind,reason) VALUES(?,?,?,?,?)', (jid, aid, 0, 'budget', 'test'))
                        self.conn.execute('INSERT INTO outbox(job_id,created_at,body,status) VALUES(?,?,?,?)', (jid, 0, 'test', 'sent'))
                        self.conn.execute('INSERT INTO requests(kind,job_id,payload,status,created_at) VALUES(?,?,?,?,?)', ('sync', jid, '{}', 'done', 0))
                        self.conn.execute('INSERT INTO detached_launches(attempt_id,daemon_id) VALUES(?,?)', (aid, 'test'))
                    elif phase == 'second':
                        mutate()
                    return {'job_id': jid}
                def revalidate(receipt, version):
                    calls.append('revalidate')
                    if phase == 'revalidate':
                        mutate()
                    return dict(receipt)
                with mock.patch.object(hosted, 'activate_staged', side_effect=activate):
                    def run():
                        return hosted.checked_activation_lifecycle(current, self.root / 'candidate', etc, state,
                            'old', 'new', self.root / 'backups', service, synthetic_observed_job(job), revalidate, acknowledge)
                    if kind == 'valid':
                        self.assertEqual(run(), {'job_id': first})
                        self.assertEqual(self.conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 2)
                        self.assertEqual(calls[-1], 'revalidate')
                    else:
                        with self.assertRaisesRegex(RuntimeError, 'planner state|first.job history'):
                            run()
                        if phase == 'revalidate':
                            self.assertEqual(calls[-1], 'revalidate')

    @mock.patch.object(hosted, 'verify_attempt_releases', new=lambda *args: None)
    def test_reversal_refuses_changed_ledger(self):
        acknowledge = self.synthetic_acknowledger()
        service = mock.Mock()
        service.healthy.return_value = True
        service.processes = [object(), object()]
        calls = []
        def activate(current, candidate, etc, state, prior, expected, backups, services):
            calls.append((prior, expected))
            if len(calls) == 2:
                return {'status': 'current'}
            if len(calls) == 3:
                self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES(?,?,?,?,?,?,?,?)",
                                  ('j0101-111111', 'fixture', 't', 'g', '[]', 'mock', 'ready_for_review', 0))
            return {'status': 'updated', 'previous': str(self.root / 'previous')}
        job = mock.Mock(return_value={'job_id': 'j0101-abcdef'})
        with mock.patch.object(hosted, 'activate_staged', side_effect=activate):
            with self.assertRaisesRegex(RuntimeError, 'ledger'):
                hosted.checked_activation_lifecycle(self.runtime / 'proctor', self.root / 'candidate',
                    self.root / 'etc', self.root / 'state', 'old', 'new', self.root / 'backups',
                    service, synthetic_observed_job(job), mock.Mock(), acknowledge)
        self.assertEqual(job.call_count, 1)

    def test_cleanup_tracks_both_jobs_and_checks_for_unknown_containers(self):
        with mock.patch.object(hosted, 'cleanup_containers') as cleanup:
            hosted.cleanup_job_containers(['j0101-abcdef', 'j0101-123456'])
        self.assertEqual(cleanup.call_args_list, [mock.call('j0101-abcdef'), mock.call('j0101-123456'), mock.call(None)])

    def test_idle_allows_terminal_history_but_refuses_pending_work(self):
        service = self.service()
        service.start()
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES(?,?,?,?,?,?,?,?)",
                          ('j0101-abcdef', 'fixture', 't', 'g', '[]', 'mock', 'ready_for_review', 0))
        service.idle()
        self.conn.execute("UPDATE jobs SET state='queued'")
        with self.assertRaisesRegex(RuntimeError, 'idle'):
            service.idle()