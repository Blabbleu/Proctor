"""proctor supervisor: deterministic job state machine. Runs as user `proctor` under systemd.

No LLM decides anything here. Process exit codes, check exit codes and file contents produced
by trusted runner scripts drive every transition.
"""
from __future__ import annotations

import fcntl
import grp
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import signal
import datetime
import tempfile
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from proctor import db, harness, check_evidence  # noqa: E402
from proctor.common import (ACTIVE, APP, STATE, TERMINAL, ProjectError, db_meta_role, iso, load_project,  # noqa: E402
                              load_settings, now, path_protected, provider_for, read_small, role_paths,
                              role_violations, tail_text, read_regular_bytes)
from proctor.broker import quota_block_reason, remaining_allowance  # noqa: E402

from proctor.release import record_attempt, release_id

def runtime_id():
    # The CLI is a maintenance stub while the service boots. Fingerprint the
    # complete release only once we can actually admit a launch.
    return release_id(Path(__file__).resolve().parent)


log = logging.getLogger("proctor-supervisor")
RUNNER = APP.parent / "runner"
STOP = False
MAX_CANDIDATE_PATH_BYTES = 1_000_000


def collect_worker_output(out, art, round_no, attempt_seq):
    """Snapshot bounded worker output into a trusted artifacts directory."""
    specs = {
        'worker.jsonl': (f'worker-r{round_no}.jsonl', 50_000_000, False),
        'worker.stderr': (f'worker-r{round_no}.stderr', 200_000, True),
        'checkpoint.log': (f'worker-r{round_no}-a{attempt_seq:d}.checkpoint.log', 200_000, False),
        'report.json': (f'worker-r{round_no}.report.json', 200_000, False),
    }
    # Remove all same-round results first, even if a later read or parse fails.
    for name, _, _ in specs.values():
        (art / name).unlink(missing_ok=True)
    states = {}
    for source, (name, limit, tail) in specs.items():
        try:
            data = read_regular_bytes(out / source, limit, tail=tail)
        except FileNotFoundError:
            states[source] = 'missing'
            continue
        except OSError:
            states[source] = 'unreadable'
            continue
        if source == 'report.json':
            try:
                report = json.loads(data.decode('utf-8', 'replace'))
                if not isinstance(report, dict):
                    raise ValueError('report is not an object')
            except (ValueError, RecursionError):
                states[source] = 'invalid'
                continue
        fd, temp = tempfile.mkstemp(prefix='.worker-output-', dir=art)
        try:
            with os.fdopen(fd, 'wb') as fh:
                os.fchmod(fh.fileno(), 0o660)
                fh.write(data)
            os.replace(temp, art / name)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
        states[source] = 'collected'
    return states


class Blocked(Exception):
    def __init__(self, state, reason):
        super().__init__(reason)
        self.state, self.reason = state, reason


# --------------------------------------------------------------------------- docker helpers
def docker(*args, timeout=120, check=False, input=None):
    r = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, input=input)
    if check and r.returncode != 0:
        raise RuntimeError(f"docker {args[0]} failed: {(r.stderr or r.stdout).strip()[-600:]}")
    return r


def inspect(name):
    if not name:
        return None
    r = docker("inspect", "--format", "{{json .State}}\t{{json .Config.Labels}}", name)
    if r.returncode != 0:
        return None
    st, labels = r.stdout.strip().split("\t", 1)
    return {"state": json.loads(st), "labels": json.loads(labels)}


def exit_observed(st):
    return (isinstance(st, dict) and st.get("Status") == "exited"
            and all(st.get(k) is False for k in ("Running", "Paused", "Restarting", "Dead"))
            and type(st.get("Pid")) is int and st["Pid"] == 0 and type(st.get("ExitCode")) is int)


def created_observed(st):
    return (st.get("Status") == "created" and type(st.get("Pid")) is int and st["Pid"] == 0
            and st.get("StartedAt") == "0001-01-01T00:00:00Z"
            and all(st.get(k) is False for k in ("Running", "Paused", "Restarting", "Dead")))


def docker_daemon_id():
    r = docker("info", "--format", "{{.ID}}", timeout=10)
    ident = r.stdout.strip()
    if not r.returncode and re.fullmatch(r"[A-Za-z0-9_:-]{1,128}", ident):
        return ident
    return None


def proctor_gid():
    return grp.getgrnam("proctor").gr_gid


def run_args(settings, project, name, labels, mounts, env, network, image, tmpfs_work=False):
    r = project["runner"]
    a = ["run", "--name", name, "--user", f"{settings['runner']['uid']}:{proctor_gid()}",
         "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
         "--tmpfs", f"/tmp:rw,exec,nosuid,size={r['tmp_size']},mode=1777",
         "--memory", r["memory"], "--memory-swap", r["memory"], "--cpus", str(r["cpus"]),
         "--pids-limit", str(r["pids"]), "--log-opt", "max-size=5m", "--log-opt", "max-file=1",
         "--network", network, "--hostname", "proctor-runner", "--init"]
    if tmpfs_work:
        a += ["--tmpfs", f"/work:rw,exec,nosuid,size={r.get('work_tmpfs', '1500m')},uid={settings['runner']['uid']},gid={proctor_gid()},mode=2775"]
    for k, v in labels.items():
        a += ["--label", f"{k}={v}"]
    for src, dst, mode in mounts:
        a += ["-v", f"{src}:{dst}:{mode}"]
    base_env = {"HOME": "/home/proctor", "LANG": "C.UTF-8", "CI": "1"}
    base_env.update(r.get("env", {}))
    base_env.update(env)
    for k, v in base_env.items():
        a += ["-e", f"{k}={v}"]
    a.append(image)
    return a


def git(repo, *args, check=True, timeout=300, env=None, input=None):
    e = {"PATH": "/usr/bin:/bin", "HOME": str(STATE), "GIT_TERMINAL_PROMPT": "0", "LANG": "C.UTF-8"}
    e.update(env or {})
    r = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "safe.directory=*", "--git-dir", str(repo), *args],
                       capture_output=True, text=True, timeout=timeout, env=e, input=input)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {r.stderr.strip()[-600:]}")
    return r


def failure_signature(failures):
    """Stable fingerprint of a validation failure: failing-test/error lines with numbers removed."""
    marks = re.compile(r"(FAILED|ERROR|Error|error|assert|✖|not ok|failed)")
    parts = []
    for f in failures:
        lines = [ln.strip() for ln in (f.get("tail") or "").splitlines()]
        hits = sorted({re.sub(r"[0-9]+(\.[0-9]+)?", "#", ln) for ln in lines if marks.search(ln) and len(ln) < 400})
        if not hits:
            hits = [re.sub(r"[0-9]+(\.[0-9]+)?", "#", ln) for ln in lines[-8:] if ln and not set(ln) <= set("_=- ")]
        parts.append((f["name"], f.get("status"), hits))
    return hashlib.sha256(json.dumps(sorted(parts, key=lambda p: p[0])).encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- supervisor
def _typed_policy(value):
    """Canonical, type-tagged representation of TOML and JSON policy values."""
    if value is None:
        return ['null']
    if type(value) in (bool, int, float, str):
        return [type(value).__name__, value]
    if type(value) in (datetime.datetime, datetime.date, datetime.time):
        return [type(value).__name__, value.isoformat()]
    if type(value) is list:
        return ['list', [_typed_policy(v) for v in value]]
    if type(value) is dict and all(type(k) is str for k in value):
        return ['dict', [[k, _typed_policy(value[k])] for k in sorted(value)]]
    raise TypeError('unsupported policy value')


def _policy_digest(project, settings):
    raw = json.dumps(_typed_policy([project, settings]), separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _same_intent(left, right):
    # Python considers False == 0 and True == 1. Canonical JSON does not.
    return json.dumps(left, sort_keys=True, separators=(',', ':'), allow_nan=False) == json.dumps(
        right, sort_keys=True, separators=(',', ':'), allow_nan=False)


class Supervisor:
    def __init__(self):
        self.conn = db.connect()
        db.init(self.conn)
        self.settings = load_settings()

    # ---------------------------------------------------------------- small utils
    def ev(self, job_id, kind, msg, **data):
        log.info("[%s] %s: %s", job_id, kind, msg)
        db.event(self.conn, job_id, kind, msg, **data)

    def upd(self, job_id, **cols):
        sets = ", ".join(f"{k}=?" for k in cols)
        self.conn.execute(f"UPDATE jobs SET {sets} WHERE id=?", (*cols.values(), job_id))

    def set_meta(self, job, **kv):
        m = db.meta(job)
        m.update(kv)
        self.upd(job["id"], meta=json.dumps(m))

    def jdir(self, job_id) -> Path:
        return STATE / "jobs" / job_id

    def mirror(self, pid) -> Path:
        return STATE / "repos" / f"{pid}.git"

    def job_mirror(self, job) -> Path:
        return self.mirror(job['project'])

    def import_mirror(self, job, project, res):
        mirror = self.job_mirror(job)
        if not mirror.exists():
            subprocess.run(["git", "init", "-q", "--bare", str(mirror)], check=True)
        git(mirror, "fetch", "-q", "--no-tags", res["bundle"], f"+refs/heads/{project['base_branch']}:refs/remotes/source/{project['base_branch']}")
        head = git(mirror, "rev-parse", f"refs/remotes/source/{project['base_branch']}").stdout.strip()
        return mirror, head

    def notify(self, job_id, text):
        if self.conn.execute("SELECT notify FROM jobs WHERE id=?", (job_id,)).fetchone()[0]:
            self.conn.execute("INSERT INTO outbox(job_id, created_at, body) VALUES (?,?,?)", (job_id, now(), text))

    def mkdir(self, p: Path, mode=0o2775):
        p.mkdir(parents=True, exist_ok=True)
        os.chmod(p, mode)
        return p

    # ---------------------------------------------------------------- attempts
    def new_attempt(self, job, kind):
        seq = job["attempt_seq"] + 1
        aid = f"{job['id']}-a{seq}"
        self.conn.execute("INSERT INTO attempts(id, job_id, seq, round, kind, started_at) VALUES (?,?,?,?,?,?)",
                          (aid, job["id"], seq, job["round"], kind, now()))
        self.upd(job["id"], attempt_seq=seq, current_attempt=aid)
        return aid, seq

    def end_attempt(self, aid, status, exit_code=None, note=""):
        self.conn.execute("UPDATE attempts SET ended_at=?, status=?, exit_code=?, note=? WHERE id=? AND ended_at IS NULL",
                          (now(), status, exit_code, note[:2000], aid))

    def revoke_tokens(self, job_id):
        self.conn.execute("UPDATE tokens SET revoked=1 WHERE job_id=?", (job_id,))

    # ---------------------------------------------------------------- terminal transitions
    def finish(self, job_id, state, reason, preserve=True):
        job = db.job(self.conn, job_id)
        if job["state"] in TERMINAL:
            return
        self.revoke_tokens(job_id)
        if state != "cancelled" and job["cancel_requested"]:
            return  # Only the explicit cancellation path may complete this request.
        if job["phase_container"]:
            if state != "cancelled":
                intent = {"state": state, "reason": reason[:2000], "preserve": preserve}
                if db.meta(job).get("finish_pending") != intent:
                    self.set_meta(job, finish_pending=intent)
            if not self.retire_phase(job):
                return self.finish_hold(job, state, "runner identity or exit not verified")
            job = db.job(self.conn, job_id)
        if job["current_attempt"] and not self.conn.execute(
            "SELECT 1 FROM attempts WHERE job_id=? AND id=? AND seq=? AND ended_at IS NOT NULL",
            (job_id, job["current_attempt"], job["attempt_seq"]),
        ).fetchone():
            return self.finish_hold(job, state, "open attempt without a recorded runner")
        if self.conn.execute("SELECT 1 FROM attempts WHERE job_id=? AND status='lost' AND container IS NOT NULL LIMIT 1",
                             (job_id,)).fetchone():
            return self.finish_hold(job, state, "previous runner exit was not verified")
        if state != "cancelled" and job["cancel_requested"]:
            return
        if preserve and state != "ready_for_review" and (self.jdir(job_id) / "work" / ".git").exists():
            try:
                p = self.export(job, tag="preserved")
                if p and p.stat().st_size:
                    self.ev(job_id, "preserve", f"work in progress saved to {p}", bytes=p.stat().st_size)
            except Exception as e:
                self.ev(job_id, "preserve", f"could not export work in progress: {e}")
        saved = self.conn.execute("UPDATE jobs SET state=?, reason=?, finished_at=?, phase_deadline=NULL, "
                                  "current_attempt=NULL WHERE id=? AND phase_container IS NULL "
                                  "AND (?='cancelled' OR cancel_requested=0)",
                                  (state, reason[:2000], now(), job_id, state))
        if saved.rowcount != 1:
            return
        self.drop_snapshot(job_id)
        self.ev(job_id, "state", f"{state}: {reason}")
        job = db.job(self.conn, job_id)
        self.write_summary(job)
        self.notify(job_id, self.short_report(job))
        if state == "ready_for_review":
            self.cleanup_workspace(job_id)

    def pr_body(self, job):
        """Draft-PR text from supervisor evidence (not the agent's claims)."""
        lines = [f"**Goal:** {job['goal']}", ""]
        try:
            acc = json.loads(job["acceptance"] or "[]")
        except ValueError:
            acc = []
        if acc:
            lines += ["**Acceptance criteria:**"] + [f"- {a}" for a in acc] + [""]
        lines += [f"Base `{(job['base_commit'] or '')[:12]}` → candidate `{(job['candidate_commit'] or '')[:12]}` · "
                  f"harness {job['harness']} / {job['model']} · job `{job['id']}`", ""]
        lines += ["**Independent validation (supervisor, fresh offline container):**", self.check_line(job["id"])]
        return "\n".join(lines)

    def short_report(self, job):
        icon = {"ready_for_review": "✅", "cancelled": "⏹", "needs_input": "❓"}.get(job["state"], "⚠️")
        cost = self.conn.execute("SELECT COALESCE(SUM(cost_usd),0), COUNT(*) FROM usage WHERE job_id=?", (job["id"],)).fetchone()
        lines = [f"{icon} **proctor {job['id']}** · {job['project']} · {job['state']}", f"{job['title']}"]
        if job["state"] == "ready_for_review":
            pub = json.loads(job["publication"] or "{}")
            lines.append(f"Branch `{pub.get('branch')}` @ {(job['candidate_commit'] or '')[:10]} (base {(job['base_commit'] or '')[:10]})")
            lines.append(self.check_line(job["id"]))
        else:
            lines.append(f"Reason: {job['reason'][:300]}")
        lines.append(f"Model calls: {cost[1]} · usage ≈ ${cost[0]:.2f} list-price · `proctor status {job['id']}`")
        return "\n".join(lines)

    def check_line(self, job_id):
        stage = self.conn.execute("SELECT stage FROM checks WHERE job_id=? AND stage LIKE 'validate%' ORDER BY id DESC LIMIT 1",
                                  (job_id,)).fetchone()
        if not stage:
            return "Checks: none"
        rows = self.conn.execute("SELECT name, status, duration FROM checks WHERE job_id=? AND stage=? ORDER BY id",
                                 (job_id, stage[0])).fetchall()
        return "Checks: " + ", ".join(f"{r['name']} {r['status']}" for r in rows)

    def write_summary(self, job):
        d = self.jdir(job["id"]) / "artifacts"
        if not d.exists():
            return
        m = db.meta(job)
        rep = m.get("report") or {}
        lines = [f"# proctor {job['id']}: {job['title']}", "",
                 f"- Project: {job['project']}  ·  state: **{job['state']}**  ·  reason: {job['reason']}",
                 f"- Harness: {job['harness']} / {job['model']}  ·  rounds: {job['round']}  ·  attempts: {job['attempt_seq']}",
                 f"- Base: {job['base_branch']} @ {job['base_commit']}", f"- Candidate: {job['candidate_commit']}",
                 f"- Publication: {job['publication']}", "", "## Goal", job["goal"], "", "## Acceptance criteria"]
        lines += [f"- {a}" for a in json.loads(job["acceptance"])]
        lines += ["", "## Independent check evidence (supervisor-run)"]
        for r in self.conn.execute("SELECT * FROM checks WHERE job_id=? ORDER BY id", (job["id"],)):
            lines.append(f"- [{r['stage']}] {r['name']}: **{r['status']}** exit={r['exit_code']} {r['duration']:.1f}s "
                         f"commit={(r['commit_sha'] or '')[:10]} log={r['log_path']}")
        u = self.conn.execute("SELECT COUNT(*), COALESCE(SUM(input),0), COALESCE(SUM(output),0), COALESCE(SUM(cache_read),0), "
                              "COALESCE(SUM(cache_write),0), COALESCE(SUM(cost_usd),0) FROM usage WHERE job_id=?", (job["id"],)).fetchone()
        lines += ["", "## Model usage (gateway-metered, every call)",
                  f"{u[0]} calls · in {u[1]} · out {u[2]} · cache read {u[3]} · cache write {u[4]} · ≈ ${u[5]:.3f} at list price",
                  "", "## Worker report (agent's own claims — not evidence)",
                  f"- status: {rep.get('status')}", f"- summary: {rep.get('summary')}"]
        lines += [f"- claimed check: {c}" for c in rep.get("checks_run", [])[:20]]
        lines += [f"- limitation: {c}" for c in rep.get("limitations", [])[:20]]
        lines += [f"- question: {c}" for c in rep.get("questions", [])[:20]]
        (d / "SUMMARY.md").write_text("\n".join(lines) + "\n")

    def drop_snapshot(self, job_id):
        """The [data] copy is disposable: gone as soon as the job is terminal."""
        snap = self.jdir(job_id) / "data-snapshot"
        if snap.exists():
            shutil.rmtree(snap, ignore_errors=True)
            if snap.exists():
                self.root_rm(snap)

    def cleanup_workspace(self, job_id):
        jd = self.jdir(job_id)
        self.drop_snapshot(job_id)
        for sub in ("work", "home"):
            p = jd / sub
            if p.exists():
                self.root_rm(p)

    def root_rm(self, p: Path):
        """Remove a runner-owned tree with a throwaway container (runner uid may own files)."""
        image = self.ensure_base()  # trusted plain image, independent of optional workers
        docker("run", "--rm", "--network", "none", "--cap-drop", "ALL", "--cap-add", "DAC_OVERRIDE", "--cap-add", "FOWNER",
               "--user", "0:0", "-v", f"{p.parent}:/p", image, "rm", "-rf", f"/p/{p.name}", timeout=300)

    # ---------------------------------------------------------------- images
    def base_tag(self, opencode_path=None, *, full=False):
        h = hashlib.sha256()
        for f in sorted((APP.parent / "images" / "base").rglob("*")) + sorted(RUNNER.rglob("*")):
            if f.is_file():
                h.update(f.name.encode())
                h.update(f.read_bytes())
        h.update(Path(self.settings["harness"]["claude_binary"]).name.encode())
        if self.settings["harness"].get("codex_binary"):
            h.update(Path(self.settings["harness"]["codex_binary"]).name.encode())
            h.update(b"code-mode-host")
        if opencode_path is not None:
            h.update(b'\x00opencode\x00')
            with open(opencode_path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(chunk)
        return h.hexdigest() if full else h.hexdigest()[:12]

    def ensure_base(self, *, with_opencode=False):
        oc = self.settings.get('harness', {}).get('opencode_binary') if with_opencode else None
        if with_opencode and not (oc and Path(oc).is_absolute() and Path(oc).is_file() and os.access(oc, os.X_OK)):
            raise Blocked('blocked_environment', 'OpenCode worker needs a configured executable opencode_binary')
        try:
            digest = self.base_tag(opencode_path=oc, full=True)
        except OSError as exc:
            raise Blocked('blocked_environment', 'cannot read configured runner image inputs') from exc
        tag = f"proctor-base:{digest[:12]}"
        if docker("image", "inspect", tag).returncode == 0:
            return tag
        ctx = STATE / "build" / "base"
        if ctx.exists():
            shutil.rmtree(ctx)
        shutil.copytree(APP.parent / "images" / "base", ctx)
        shutil.copytree(RUNNER, ctx / "runner")
        shutil.copy2(self.settings["harness"]["claude_binary"], ctx / "claude")
        if oc:
            shutil.copy2(oc, ctx / "opencode")
        else:
            (ctx / "opencode").write_text("#!/bin/sh\necho 'opencode harness not installed' >&2; exit 127\n")
        if oc and self.base_tag(opencode_path=ctx / "opencode", full=True) != digest:
            shutil.rmtree(ctx, ignore_errors=True)
            raise Blocked("blocked_environment", "OpenCode binary changed during image staging")
        cx = self.settings["harness"].get("codex_binary")
        if cx:
            shutil.copy2(cx, ctx / "codex")
            helper = Path(cx).with_name(Path(cx).name.replace("codex-", "codex-code-mode-host-", 1))
            if helper.exists():
                shutil.copy2(helper, ctx / "codex-code-mode-host")
            else:
                (ctx / "codex-code-mode-host").write_text("#!/bin/sh\nexit 127\n")
        else:
            (ctx / "codex-code-mode-host").write_text("#!/bin/sh\nexit 127\n")
            (ctx / "codex").write_text("#!/bin/sh\necho 'codex harness not installed' >&2; exit 127\n")
        r = docker("build", "-q", "-t", tag, str(ctx), timeout=1800)
        shutil.rmtree(ctx, ignore_errors=True)
        if r.returncode:
            raise Blocked("blocked_environment", f"base image build failed: {r.stderr[-800:]}")
        return tag

    def ensure_project_image(self, job, project):
        base = self.ensure_base(with_opencode=job['harness'] == 'opencode')
        pdir = Path(project["_dir"])
        h = hashlib.sha256(base.encode())
        files = {}
        for rel in project["runner"].get("context_files", []):
            r = git(self.job_mirror(job), "show", f"{job['base_commit']}:{rel}", check=False)
            if r.returncode:
                raise Blocked("blocked_environment", f"context file {rel} missing at base commit")
            files[rel] = r.stdout
            h.update(rel.encode() + r.stdout.encode())
        for f in sorted(pdir.glob("*")):
            if f.is_file() and f.name != "project.toml":
                h.update(f.name.encode() + f.read_bytes())
        tag = f"proctor-{project['id']}:{h.hexdigest()[:12]}"
        if docker("image", "inspect", tag).returncode == 0:
            return tag
        self.ev(job["id"], "image", f"building runner image {tag}")
        ctx = STATE / "build" / project["id"]
        if ctx.exists():
            shutil.rmtree(ctx)
        ctx.mkdir(parents=True)
        for f in pdir.glob("*"):
            if f.is_file() and f.name != "project.toml":
                shutil.copy2(f, ctx / f.name)
        for rel, content in files.items():
            dst = ctx / "ctx" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(content)
        r = docker("build", "-q", "--build-arg", f"BASE={base}", "-t", tag, str(ctx), timeout=1800)
        shutil.rmtree(ctx, ignore_errors=True)
        if r.returncode:
            raise Blocked("blocked_environment", f"runner image build failed: {r.stderr[-1500:]}")
        return tag

    # ---------------------------------------------------------------- blocking helper containers
    def run_blocking(self, job, project, phase, mode, mounts, env, network="none", timeout=600, tmpfs_work=False):
        name = f"proctor-{job['id']}-{phase}"
        docker("rm", "-f", name)
        args = run_args(self.settings, project, name, {"proctor.job": job["id"], "proctor.phase": phase, "proctor.blocking": "1"},
                        mounts, env, network, job["image"], tmpfs_work=tmpfs_work)
        args.insert(1, "--rm")
        args += ["bash", "/opt/proctor/run.sh", mode]
        r = docker(*args, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr)[-2000:]

    def export(self, job, tag):
        """Export the worker tree as a patch against the base commit, computed in a fresh container."""
        project = load_project(job["project"])
        jd = self.jdir(job["id"])
        out = self.mkdir(jd / "out" / f"export-{tag}")
        for f in out.iterdir():
            if f.is_file():
                f.unlink()
        rc, msg = self.run_blocking(job, project, f"export-{tag}", "export",
                                    [(str(jd / "work"), "/w", "ro"), (str(self.job_mirror(job)), "/mirror", "ro"),
                                     (str(jd / "in"), "/job/in", "ro"), (str(out), "/job/out", "rw")],
                                    {"PROCTOR_BASE": job["base_commit"], "HOME": "/tmp"}, timeout=300)
        if rc != 0:
            raise RuntimeError(f"export failed (exit {rc}): {msg}")
        art = self.mkdir(jd / "artifacts")
        dst = art / f"{tag}.patch"
        try:
            data = read_regular_bytes(out / 'candidate.patch', 64 * 1024 * 1024)
        except OSError as exc:
            raise Blocked('failed', 'candidate patch is missing, incomplete, or unreadable') from exc
        dst.write_bytes(data)
        # Human-readable diagnostics only; never authorize paths from these files.
        for extra in ("files.txt", "stat.txt"):
            t = read_small(out / extra)
            (art / f"{tag}.{extra}").write_text(t if t is not None else '[diagnostic unavailable]\n')
        return dst

    # ---------------------------------------------------------------- detached phase containers
    def check_intent(self, job, project, stage):
        """Bind a never-claimed check to its exact job and effective policy."""
        return {"job": job["id"], "project": job["project"], "state": job["state"],
                "next_seq": job["attempt_seq"] + 1, "previous": job["current_attempt"],
                "stage": stage, "base": job["base_commit"], "candidate": job["candidate_commit"],
                "round": job["round"], "image": job["image"], "deadline": job["deadline"],
                "role": db.meta(job).get("role"), "data": db.meta(job).get("data"),
                "policy": _policy_digest(project, self.settings)}

    def check_preclaim_proof(self, job, project, stage):
        if (stage not in ("baseline", f"validate-r{job['round']}")
                or job['state'] != ('preparing' if stage == 'baseline' else 'validating')
                or not job['deadline'] or not job['image'] or not job['base_commit']
                or (stage != 'baseline' and not job['candidate_commit'])
                or job['cancel_requested'] or job['phase_container'] is not None
                or db.meta(job).get('finish_pending')):
            return False
        rows = self.conn.execute(
            "SELECT id,seq,ended_at,status FROM attempts WHERE job_id=? ORDER BY seq", (job['id'],)).fetchall()
        if (len(rows) != job['attempt_seq'] or
                any(row['seq'] != i or row['ended_at'] is None or row['status'] not in ('ok', 'exit', 'oom', 'timeout', 'infra_exit', 'aborted', 'not_started', 'launch_discarded')
                    for i, row in enumerate(rows, 1))):
            return False
        if any(row['id'] != f"{job['id']}-a{row['seq']}" for row in rows):
            return False
        # A create claim without its pinned ID is only resolved by explicit
        # not-started retirement. A retirement fence has its own receipt.
        unresolved = self.conn.execute(
            "SELECT 1 FROM detached_launches d JOIN attempts a ON a.id=d.attempt_id "
            "WHERE a.job_id=? AND ((d.container_id IS NULL AND a.status!='not_started') "
            "OR (d.retiring!=0 AND a.status!='launch_discarded')) LIMIT 1", (job['id'],)).fetchone()
        if unresolved:
            return False
        if rows and job['current_attempt'] != rows[-1]['id']:
            return False
        if not rows and job['current_attempt'] is not None:
            return False
        return True

    def pending_check_valid(self, job, project, stage, *, ignore_policy=False):
        try:
            intent = db.meta(job).get('prelaunch_check')
            expected = self.check_intent(job, project, stage)
            if ignore_policy:
                policy = intent.get('policy') if isinstance(intent, dict) else None
                if not isinstance(policy, str) or not re.fullmatch(r'[0-9a-f]{64}', policy):
                    return False
                expected['policy'] = policy
            return (job['step'] == 'await_' + stage.split('-')[0]
                    and self.check_preclaim_proof(job, project, stage)
                    and _same_intent(intent, expected))
        except (TypeError, ValueError, KeyError):
            return False

    def prepare_check_intent(self, job, project, stage):
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            current = db.job(self.conn, job['id'])
            if current['cancel_requested']:
                self.conn.execute('ROLLBACK')
                return None
            if (any(current[k] != job[k] for k in ('state', 'step', 'project', 'attempt_seq', 'current_attempt',
                    'round', 'base_commit', 'candidate_commit', 'image', 'deadline', 'meta'))
                    or not self.check_preclaim_proof(current, project, stage)
                    or db.meta(current).get('prelaunch_check') is not None
                    or now() >= current['deadline']):
                raise RuntimeError('check prelaunch identity or deadline unverified')
            meta = db.meta(current)
            meta['prelaunch_check'] = self.check_intent(current, project, stage)
            self.upd(current['id'], step='await_' + stage.split('-')[0], meta=json.dumps(meta))
            self.conn.execute('COMMIT')
            return db.job(self.conn, job['id'])
        except BaseException:
            if self.conn.in_transaction:
                self.conn.execute('ROLLBACK')
            raise

    def launch(self, job, project, phase, mode, mounts, env, network="none", minutes=30, tmpfs_work=False, kind=None):
        jid = job["id"]
        seq = job["attempt_seq"] + 1
        aid = f"{jid}-a{seq}"
        name = f"proctor-{job['id']}-{seq}-{phase}"
        labels = {"proctor.job": job["id"], "proctor.attempt": aid, "proctor.phase": phase}
        args = run_args(self.settings, project, name, labels, mounts, {**env, "PROCTOR_ATTEMPT": aid}, network, job["image"],
                        tmpfs_work=tmpfs_work)
        args[0] = "create"
        args += ["bash", "/opt/proctor/run.sh", mode]
        # Optional fixture-only policy; ordinary supervisors have no hook.
        prepare = getattr(self, "_lab_detached_prepare", None)
        verify_lab_claim = prepare(job, project, args) if prepare is not None else None
        deadline = min(job["deadline"] or now() + minutes * 60, now() + minutes * 60)
        pending_check = job['step'] in ('await_baseline', 'await_validate') and mode == 'checks'
        original_intent = db.meta(job).get('prelaunch_check') if pending_check else None
        if pending_check and (not self.pending_check_valid(job, project, phase)
                or not self.pending_check_valid(db.job(self.conn, jid), project, phase)
                or not _same_intent(original_intent, db.meta(db.job(self.conn, jid)).get('prelaunch_check'))
                or env.get('PROCTOR_COMMIT') != (job['base_commit'] if phase == 'baseline' else job['candidate_commit'])
                or env.get('PROCTOR_BASE_COMMIT') != job['base_commit']):
            return self.phase_hold(db.job(self.conn, jid), 'check prelaunch identity or policy changed')
        try:
            daemon_id = docker_daemon_id()
        except subprocess.TimeoutExpired:
            if not pending_check:
                raise
            return self.phase_hold(db.job(self.conn, jid), 'Docker daemon observation unavailable before check claim')
        if daemon_id is None:
            if pending_check:
                return self.phase_hold(db.job(self.conn, jid), 'Docker daemon observation unavailable before check claim')
            raise RuntimeError("could not identify Docker daemon before launch")

        # Build the entire command before opening an attempt. Commit the
        # attempt and its lookup name together before contacting Docker: a
        # crash cannot leave an open attempt with no recorded runner identity.
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            current = db.job(self.conn, jid)
            if verify_lab_claim is not None:
                verify_lab_claim(current, args)
            if current["cancel_requested"]:
                self.conn.execute("ROLLBACK")
                return None
            if (current["state"] not in ACTIVE or current["phase_container"] is not None
                    or current["attempt_seq"] != job["attempt_seq"] or db.meta(current).get("finish_pending")):
                raise RuntimeError("detached launch no longer matches the current job")
            if pending_check:
                if (not self.pending_check_valid(current, project, phase) or now() >= current['deadline']
                        or not _same_intent(original_intent, db.meta(current).get('prelaunch_check'))
                        or _policy_digest(load_project(current['project']), load_settings())
                           != original_intent['policy']):
                    self.conn.execute('ROLLBACK')
                    return self.phase_hold(db.job(self.conn, jid), 'check prelaunch identity, policy or deadline changed before claim')
                meta = db.meta(current)
                del meta['prelaunch_check']
                self.upd(jid, step=phase.split('-')[0], meta=json.dumps(meta))
            self.new_attempt(current, kind or phase)
            self.conn.execute("UPDATE attempts SET container=? WHERE id=?", (name, aid))
            self.upd(jid, phase_container=name, phase_started_at=now(), phase_deadline=deadline, kill_reason=None)
            self.conn.execute("INSERT INTO detached_launches(attempt_id, daemon_id) VALUES (?,?)", (aid, daemon_id))
            record_attempt(self.conn, jid, aid, runtime_id(), project, self.settings)
            self.conn.execute("COMMIT")
        except BaseException:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise

        r = docker(*args, timeout=120)
        cid = r.stdout.strip()
        if r.returncode or not re.fullmatch(r"[0-9a-f]{64}", cid) or docker_daemon_id() != daemon_id:
            self.phase_hold(db.job(self.conn, jid), f"Docker create not confirmed (exit {r.returncode})")
            return None
        # Only this controller can issue start, and only after committing the
        # exact ID. A successor never issues start for a previously claimed ID.
        pinned = self.conn.execute(
            "UPDATE detached_launches SET container_id=? WHERE attempt_id=? AND container_id IS NULL "
            "AND EXISTS (SELECT 1 FROM jobs WHERE id=? AND current_attempt=? AND phase_container=? AND cancel_requested=0)",
            (cid, aid, jid, aid, name),
        )
        if pinned.rowcount != 1:
            return None
        r = docker("start", cid, timeout=120)
        if r.returncode:
            self.phase_hold(db.job(self.conn, jid), f"Docker start not confirmed (exit {r.returncode})")
            return None
        self.ev(jid, "launch", f"{phase} container {name} (attempt {aid})", deadline=iso(deadline))
        return aid

    def data_mounts(self, job, project, checks):
        """Mounts/env for the [data] snapshot: copies at /job/data (ro) plus the read-only source paths. Workers get the
        real bind at /work/<path>; check containers get /job/ro/<n>, which run.sh links into the tmpfs checkout."""
        if not (project["data"]["copy"] or project["data"]["mount_ro"]):
            return [], {}
        dm = db.meta(job).get("data") or {}
        mounts, ro_map = [], []
        if dm.get("snapshot") and Path(dm["snapshot"]).is_dir():
            mounts.append((dm["snapshot"], "/job/data", "ro"))
        for i, m in enumerate(dm.get("mount_ro", [])):
            if checks:
                mounts.append((m["src"], f"/job/ro/{i}", "ro"))
                ro_map.append(f"{m['rel']}={i}")
            else:
                mounts.append((m["src"], f"/work/{m['rel']}", "ro"))
        return mounts, ({"PROCTOR_DATA": "1", "PROCTOR_RO_MAP": "|".join(ro_map)} if checks else {})

    def prepare_mountpoints(self, project, work: Path):
        """Create the proctor-owned mount targets of [data].mount_ro in the task checkout (docker would make them root-owned)."""
        base = work.resolve()
        for m in project["data"]["mount_ro"]:
            tgt = (work / m).resolve()
            if tgt != base and base not in tgt.parents:
                raise Blocked("blocked_environment", f"[data].mount_ro {m!r} resolves outside the checkout")
            if not tgt.exists():
                tgt.mkdir(parents=True, exist_ok=True)
                os.chmod(tgt, 0o2775)

    def checks_spec(self, job, project, stage):
        jd = self.jdir(job["id"])
        out = self.mkdir(jd / "out" / stage)
        for f in out.rglob("*"):
            if f.is_file():
                f.unlink()
        self.mkdir(out / "logs")
        self.mkdir(jd / "in")
        inp = jd / "in" / f"checks-{stage}.json"
        role = db_meta_role(job)
        roles = project.get('roles', {})
        if role and (role not in roles or not isinstance(roles[role].get('checks', []), list)):
            raise Blocked('blocked_environment', 'invalid role check policy')
        required = roles[role].get('checks', []) if role else []
        if any(n not in [c['name'] for c in project['checks']] for n in required):
            raise Blocked('blocked_environment', 'unknown role check')
        spec = {"prepare": project["prepare"], "checks": project["checks"]}
        pin = {"role": role, "role_checks": required, "stage": stage,
               "commit": job["base_commit"] if stage == "baseline" else job["candidate_commit"],
               "round": job["round"], "job": job["id"],
               "attempt": f"{job['id']}-a{job['attempt_seq'] + 1}", "spec": spec}
        pindir = self.mkdir(jd / "check-pins", mode=0o700)
        fd, tmp = tempfile.mkstemp(prefix=".pin-", dir=pindir)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(pin, f)
            os.replace(tmp, pindir / (stage + ".json"))
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
        inp.write_text(json.dumps(spec))
        os.chmod(inp, 0o664)
        shutil.copy2(inp, jd / "in" / "checks.json")
        return out

    def launch_checks(self, job, project, stage, commit):
        if commit != (job["base_commit"] if stage == "baseline" else job["candidate_commit"]):
            raise Blocked("blocked_environment", "check launch commit mismatch")
        # Lab overrides have additional side-ledger launch pins and retain the
        # legacy path until their recovery protocol is independently qualified.
        standard = type(self).launch_checks is Supervisor.launch_checks
        if standard:
            if job['step'] in ('await_baseline', 'await_validate'):
                if not self.pending_check_valid(job, project, stage):
                    return self.phase_hold(job, 'check prelaunch identity or policy changed')
                if now() >= job['deadline']:
                    raise Blocked('interrupted', 'check prelaunch deadline expired')
            else:
                job = self.prepare_check_intent(job, project, stage)
                if job is None:
                    return None
        if standard:
            # Do not discard existing check output while reconstructing a
            # never-claimed launch, including evidence from an earlier attempt.
            previous_out = self.jdir(job['id']) / 'out' / stage
            if previous_out.exists() and any(p.is_file() for p in previous_out.rglob('*')):
                return self.phase_hold(job, 'existing check output needs reconciliation')
        out = self.checks_spec(job, project, stage)
        jd = self.jdir(job["id"])
        stage_in = self.mkdir(jd / "in-stage" / stage)
        shutil.copy2(jd / "in" / f"checks-{stage}.json", stage_in / "checks.json")
        os.chmod(stage_in / "checks.json", 0o664)
        minutes = max(5, sum(c["timeout"] for c in project["checks"]) / 60 + 10)
        if not standard:
            self.upd(job["id"], step=stage.split("-")[0])
        mounts = [(str(self.job_mirror(job)), "/mirror", "ro"), (str(stage_in), "/job/in", "ro"),
                  (str(out), "/job/out", "rw")]
        env = {"PROCTOR_COMMIT": commit, "PROCTOR_BASE_COMMIT": job["base_commit"], "PROCTOR_BRANCH": f"proctor/{job['id']}", "HOME": "/tmp"}
        if any(c.get("data") for c in project["checks"]):
            dmounts, denv = self.data_mounts(job, project, checks=True)
            mounts += dmounts
            env.update(denv)
        return self.launch(job, project, stage, "checks", mounts, env, network="none",
                           minutes=minutes, tmpfs_work=True, kind=stage)

    def launch_worker(self, job, project, prompt, resume):
        jd = self.jdir(job["id"])
        adapter = harness.ADAPTERS[job["harness"]]
        winp = self.mkdir(jd / "in-worker" / f"r{job['round']}")
        (winp / "prompt.md").write_text(prompt)
        os.chmod(winp / "prompt.md", 0o664)
        shutil.copy2(jd / "in" / "export-exclude.txt", winp / "export-exclude.txt")
        (winp / "prepare.sh").write_text("set -e\n" + "\n".join(project["prepare"]) + "\n")
        os.chmod(winp / "prepare.sh", 0o664)
        out = self.mkdir(jd / "out" / f"worker-r{job['round']}")
        for f in out.iterdir():
            if f.is_file():
                f.unlink()
        self.mkdir(jd / "home")
        job = db.job(self.conn, job["id"])
        state = "implementing" if job["round"] == 0 else "repairing"
        self.upd(job["id"], state=state, step="worker")
        job = db.job(self.conn, job["id"])
        # The token is minted for the attempt id the launch will create next.
        token = "proctor-" + secrets.token_urlsafe(32)
        next_aid = f"{job['id']}-a{job['attempt_seq'] + 1}"
        self.conn.execute("INSERT INTO tokens(hash, job_id, attempt_id, created_at) VALUES (?,?,?,?)",
                          (hashlib.sha256(token.encode()).hexdigest(), job["id"], next_aid, now()))
        left, _ = remaining_allowance(self.conn, self.settings, job["id"])
        env = {"PROCTOR_HARNESS": job["harness"], "PROCTOR_MODEL": job["model"] or "", "PROCTOR_SESSION": job["session_id"] or "",
               "PROCTOR_MAX_TURNS": str(project["limits"]["max_turns"]), "PROCTOR_REPORT": "/job/out/report.json",
               "PROCTOR_CHECKPOINT": "/job/out/checkpoint.log", "PROCTOR_MOCK": db.meta(job).get("mock", "good"),
               "PROCTOR_ROUND": str(job["round"]), "PROCTOR_MAX_BUDGET": f"{max(left, 0.01):.2f}" if adapter.network else ""}
        if resume and adapter.resumable and job["session_id"]:
            env["PROCTOR_RESUME"] = job["session_id"]
        env.update(adapter.env(job, next_aid, token, self.settings, max_turns=project["limits"]["max_turns"]))
        network = self.settings["gateway"]["network"] if adapter.network else "none"
        minutes = project["limits"]["worker_minutes"]
        mounts = [(str(jd / "work"), "/work", "rw"), (str(jd / "home"), "/home/proctor", "rw"),
                  (str(winp), "/job/in", "ro"), (str(out), "/job/out", "rw")]
        mounts += self.data_mounts(job, project, checks=False)[0]
        return self.launch(job, project, f"worker-r{job['round']}", "worker", mounts,
                           env, network=network, minutes=minutes, kind="initial" if job["round"] == 0 else "repair")

    # ---------------------------------------------------------------- broker requests
    def request(self, kind, job_id, payload):
        cur = self.conn.execute("INSERT INTO requests(kind, job_id, payload, created_at) VALUES (?,?,?,?)",
                                (kind, job_id, json.dumps(payload), now()))
        return cur.lastrowid

    def request_result(self, rid):
        r = self.conn.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
        if r is None or r["status"] in ("pending", "running"):
            return None, r
        return json.loads(r["result"] or "{}"), r

    # ---------------------------------------------------------------- the state machine
    def start_job(self, job):
        project = load_project(job["project"])
        free = shutil.disk_usage(STATE).free / 2**30
        if free < self.settings["runner"]["min_free_disk_gb"]:
            raise Blocked("blocked_environment", f"only {free:.1f} GiB free under {STATE}")
        if harness.ADAPTERS[job["harness"]].network:
            q = quota_block_reason(self.conn, self.settings, provider_for(job["model"]))
            if q:
                if db.meta(job).get("quota_wait") != q:
                    self.set_meta(job, quota_wait=q)
                    self.ev(job["id"], "wait", f"waiting for subscription quota: {q}")
                return False
            left, parts = remaining_allowance(self.conn, self.settings, job["id"])
            if left <= 0.05:
                raise Blocked("blocked_budget", f"allowance exhausted before start: {parts}")
        t = now()
        lim = project["limits"]
        self.upd(job["id"], state="preparing", step="sync", started_at=t, deadline=t + lim["task_minutes"] * 60,
                 base_branch=project["base_branch"])
        rid = self.request("sync", job["id"], {"project": project["id"]})
        self.set_meta(db.job(self.conn, job["id"]), sync_req=rid)
        self.ev(job["id"], "state", f"preparing: syncing {project['base_branch']} from registered source")
        return True

    def step_sync(self, job, project):
        m = db.meta(job)
        res, row = self.request_result(m["sync_req"])
        if res is None:
            if now() - row["created_at"] > 180:
                raise Blocked("blocked_environment", "repository broker did not answer the sync request")
            return
        if row["status"] != "done":
            raise Blocked("blocked_environment", f"sync failed: {res.get('error')}")
        if (project["data"]["copy"] or project["data"]["mount_ro"]) and "data" not in m:
            if not self.step_snapshot(job, project):
                return
            job = db.job(self.conn, job["id"])
        mirror, head = self.import_mirror(job, project, res)
        if head != res["head"]:
            raise Blocked("blocked_environment", "bundle head does not match reported source head")
        if (job["idem_key"] or "").startswith("workflow-") or "workflow_base_guard" in m:
            from proctor.workflow_base import verify_base, BaseMismatch
            try:
                verify_base(mirror, head, project, job, m)
            except BaseMismatch as exc:
                raise Blocked("blocked_environment", str(exc)) from exc
        self.upd(job["id"], base_commit=head)
        job = db.job(self.conn, job["id"])
        self.set_meta(job, source_remote=res.get("remote"))
        self.ev(job["id"], "base", f"base commit {head} ({project['base_branch']})")
        image = self.ensure_project_image(job, project)
        self.upd(job["id"], image=image)
        job = db.job(self.conn, job["id"])
        jd = self.jdir(job["id"])
        for sub in ("in", "out", "artifacts"):
            self.mkdir(jd / sub)
        excl = list(project["runner"].get("export_exclude", [])) + ["/.proctor-*"]
        excl += ["/" + e.strip("/") for e in project["data"]["copy"] + project["data"]["mount_ro"]]
        (jd / "in" / "export-exclude.txt").write_text("\n".join(excl) + "\n")
        (jd / "in" / "task.json").write_text(json.dumps({k: job[k] for k in ("id", "project", "title", "goal", "acceptance")}))
        work = jd / "work"
        if work.exists():
            self.root_rm(work)
        self.mkdir(work)
        rc, msg = self.run_blocking(job, project, "clone", "clone",
                                    [(str(self.job_mirror(job)), "/mirror", "ro"), (str(work), "/work", "rw"),
                                     (str(self.mkdir(jd / "out" / "clone")), "/job/out", "rw")],
                                    {"PROCTOR_COMMIT": head, "PROCTOR_BRANCH": f"proctor/{job['id']}", "HOME": "/tmp"}, timeout=300)
        if rc:
            raise Blocked("blocked_environment", f"workspace clone failed (exit {rc}): {msg}")
        self.prepare_mountpoints(project, work)
        self.ev(job["id"], "workspace", f"task checkout ready at base {head[:12]}")
        self.launch_checks(job, project, "baseline", head)

    def step_snapshot(self, job, project):
        """Ask the broker for the disposable [data] copy; True once it is recorded in the job meta."""
        m = db.meta(job)
        if "snapshot_req" not in m:
            rid = self.request("snapshot", job["id"], {"project": project["id"]})
            self.set_meta(job, snapshot_req=rid)
            self.ev(job["id"], "data", f"data snapshot request {rid}")
            return False
        res, row = self.request_result(m["snapshot_req"])
        if res is None:
            if now() - row["created_at"] > 600:
                raise Blocked("blocked_environment", "repository broker did not answer the data snapshot request")
            return False
        if row["status"] != "done":
            raise Blocked("blocked_environment", f"data snapshot failed: {res.get('error')}")
        self.set_meta(job, data={"snapshot": res.get("path"), "mount_ro": res.get("mount_ro", []),
                                 "bytes": res.get("bytes", 0), "notes": res.get("notes", [])})
        self.ev(job["id"], "data", f"data snapshot ready: {len(res.get('copied', []))} entries, "
                f"{res.get('bytes', 0) / 2**20:.1f} MiB, {len(res.get('mount_ro', []))} read-only mounts", notes=res.get("notes"))
        return True

    def collect_checks(self, job, stage, commit):
        return self._collect_serial_checks(job, stage, commit, load_project(job["project"]))

    def collect_checks_for_project(self, job, stage, commit, project):
        if type(self).collect_checks is not Supervisor.collect_checks:
            return self.collect_checks(job, stage, commit)
        return self._collect_serial_checks(job, stage, commit, project)

    def _collect_serial_checks(self, job, stage, commit, project):
        out = self.jdir(job['id']) / 'out' / stage
        try:
            spec = check_evidence.parse(read_regular_bytes(self.jdir(job['id']) / 'in' / f'checks-{stage}.json', 2_000_000))
            pin = check_evidence.parse(read_regular_bytes(self.jdir(job['id']) / 'check-pins' / (stage + '.json'), 2_000_000))
            res = check_evidence.parse(read_regular_bytes(out / 'checks.json', 2_000_000))
            role = db_meta_role(job)
            roles = project.get('roles', {})
            if role and (role not in roles or not isinstance(roles[role].get('checks', []), list)):
                raise ValueError('invalid role policy')
            role_checks = roles[role].get('checks', []) if role else []
            expected_pin = {'role': role, 'role_checks': role_checks, 'stage': stage,
                            'commit': commit, 'round': job['round'], 'job': job['id'],
                            'attempt': job['current_attempt'], 'spec': spec}
            if not check_evidence.same_json(pin, expected_pin) or job['current_attempt'] != f"{job['id']}-a{job['attempt_seq']}" or any(n not in [c['name'] for c in project['checks']] for n in role_checks):
                raise ValueError('launch identity or role changed')
            attempt = self.conn.execute(
                "SELECT job_id,seq,round,kind,status,exit_code,ended_at FROM attempts WHERE id=?",
                (job["current_attempt"],)).fetchone()
            if (attempt is None or tuple(attempt[:6]) !=
                    (job["id"], job["attempt_seq"], job["round"], stage, "ok", 0)
                    or attempt[6] is None):
                raise ValueError("check attempt not verified")
            names = check_evidence.validate(res, spec, project, commit)
            if self.conn.execute('SELECT 1 FROM checks WHERE job_id=? AND stage=?', (job['id'],stage)).fetchone():
                raise ValueError('stage already collected')
            for i in range(len(spec['prepare'])):
                read_regular_bytes(out / 'logs' / f'prepare-{i}.log', 1_000_000, tail=True)
            logs = [read_regular_bytes(out / 'logs' / (name + '.log'), 1_000_000, tail=True).decode('utf-8','replace') for name in names]
        except (OSError, ValueError, TypeError, KeyError, UnicodeError, OverflowError, RecursionError) as exc:
            raise Blocked('blocked_environment', 'invalid or incomplete check evidence') from exc
        art = self.mkdir(self.jdir(job['id']) / 'artifacts' / 'checks' / stage)
        self.conn.execute('SAVEPOINT serial_checks')
        try:
            for c, name, text in zip(res['checks'], names, logs):
                dst = art / (name + '.log')
                fd, tmp = tempfile.mkstemp(prefix='.check-', dir=art)
                try:
                    with os.fdopen(fd, 'w', encoding='utf-8') as f:
                        os.fchmod(f.fileno(), 0o660)
                        f.write(text)
                    os.replace(tmp, dst)
                finally:
                    if os.path.exists(tmp): os.unlink(tmp)
                self.conn.execute('INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,duration,status,log_path,ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                                  (job['id'],stage,name,c['command'],int(c['required']),commit,c['exit'],c['seconds'],c['status'],str(dst),now()))
                c['tail'] = text[-4000:]
            self.conn.execute('RELEASE SAVEPOINT serial_checks')
        except Exception:
            self.conn.execute('ROLLBACK TO SAVEPOINT serial_checks')
            self.conn.execute('RELEASE SAVEPOINT serial_checks')
            raise
        res['rows'] = list(res['checks'])
        return res

    def phase_hold(self, job, detail):
        reason = f"runner observation pending: {detail}"
        if job["reason"] != reason:
            self.upd(job["id"], reason=reason)
            self.ev(job["id"], "phase_hold", reason)

    def detached_claim(self, job):
        return self.conn.execute("SELECT * FROM detached_launches WHERE attempt_id=?",
                                 (job["current_attempt"],)).fetchone()

    def phase_attempt(self, job):
        return self.conn.execute("SELECT * FROM attempts WHERE job_id=? AND id=? AND seq=? AND container=?",
                                 (job["id"], job["current_attempt"], job["attempt_seq"], job["phase_container"])).fetchone()

    def retire_unstarted(self, job, attempt, claim, observed):
        """Release create-only attempts, or fence a pinned start by removing its exact ID."""
        cid = claim["container_id"]
        try:
            if cid is None:
                # An old create may still finish, but cannot execute the worker:
                # only start by a committed ID can execute it. Never reuse this name.
                if observed and not created_observed(observed[1]):
                    return False
                if observed and docker_daemon_id() == claim["daemon_id"]:
                    self.remove_stopped_phase(job["id"], observed[0])
                status = "not_started"
            else:
                if not re.fullmatch(r"[0-9a-f]{64}", cid) or docker_daemon_id() != claim["daemon_id"]:
                    return False
                if observed and observed[0] == cid and created_observed(observed[1]):
                    self.conn.execute("UPDATE detached_launches SET retiring=1 WHERE attempt_id=?", (attempt["id"],))
                    # No -f: a concurrent start must either win (remove fails),
                    # or lose to removal (the exact ID can never start again).
                    if docker("rm", cid, timeout=5).returncode:
                        return False
                elif observed is None and claim["retiring"]:
                    # Recover a crash during/after removal. A failed inspect
                    # alone is not absence; require successful exact inventory
                    # on the same daemon before and after the read.
                    listed = docker("ps", "-aq", "--no-trunc", "--filter", f"id={cid}", timeout=5)
                    if listed.returncode or listed.stdout.strip() or docker_daemon_id() != claim["daemon_id"]:
                        return False
                else:
                    return False
                status = "launch_discarded"
        except (OSError, subprocess.TimeoutExpired):
            return False
        self.end_attempt(attempt["id"], status, note="detached launch retired without using runner output")
        self.upd(job["id"], phase_container=None)
        self.ev(job["id"], "recover", f"retired detached launch {attempt['id']} ({status})")
        return True

    def step_container(self, job, project):
        jid, phase_name = job["id"], job["phase_container"]
        if job['step'] in ('await_baseline', 'await_validate'):
            stage = 'baseline' if job['step'] == 'await_baseline' else f"validate-r{job['round']}"
            # Policy drift may block a launch, but a fully proven unclaimed
            # intent can still expire without consuming a retry.
            if (self.pending_check_valid(job, project, stage, ignore_policy=True)
                    and now() >= job['deadline']):
                raise Blocked('interrupted', 'check prelaunch deadline expired')
            if not self.pending_check_valid(job, project, stage):
                return self.phase_hold(job, 'check prelaunch identity or policy changed')
            commit = job['base_commit'] if stage == 'baseline' else job['candidate_commit']
            return self.launch_checks(job, project, stage, commit)
        claim = self.detached_claim(job) if phase_name else None
        attempt = self.phase_attempt(job) if claim is not None else None
        if claim is not None and attempt is None:
            return self.phase_hold(job, "recorded launch does not match its attempt")
        observed = None
        target = (claim["container_id"] or phase_name) if claim is not None else phase_name
        try:
            if attempt is not None:
                observed = self.cancel_observation(target, job, attempt)
                c = {"state": observed[1]} if observed else None
            else:
                c = inspect(phase_name) if phase_name else None
        except (ValueError, OSError, subprocess.TimeoutExpired):
            c = None
        job = db.job(self.conn, jid)
        if job["cancel_requested"] or job["phase_container"] != phase_name:
            return
        if claim is not None and attempt is not None and (
                claim["container_id"] is None or (observed and created_observed(observed[1])) or (not observed and claim["retiring"])):
            if self.retire_unstarted(job, attempt, claim, observed):
                return self.recover_missing(db.job(self.conn, jid), project)
            return self.phase_hold(job, "detached launch retirement is unverified")
        if not phase_name:
            attempt = self.conn.execute("SELECT ended_at, status FROM attempts WHERE job_id=? AND id=?",
                                        (jid, job["current_attempt"])).fetchone()
            if job["current_attempt"] and (attempt is None or attempt["ended_at"] is None or attempt["status"] == "lost"):
                return self.phase_hold(job, "previous runner was not accounted for")
            return self.recover_missing(job, project)
        if not c or not isinstance(c["state"], dict):
            return self.phase_hold(job, "recorded container is unobservable")
        labels = c.get("labels")
        if claim is None and (not isinstance(labels, dict) or labels.get("proctor.job") != jid
                              or not job["current_attempt"] or labels.get("proctor.attempt") != job["current_attempt"]):
            return self.phase_hold(job, "recorded container identity does not match")
        st = c["state"]
        if not st.get("Running") and not exit_observed(st):
            return self.phase_hold(job, "recorded container exit is unverified")
        if (job["reason"] or "").startswith("runner observation pending: "):
            self.upd(jid, reason="")
        if st.get("Running"):
            if now() > (job["phase_deadline"] or 1e18):
                reason = "task time limit reached" if now() >= (job["deadline"] or 1e18) else "phase time limit reached"
                self.upd(job["id"], kill_reason=reason)
                docker("kill", target)
                self.ev(job["id"], "timeout", f"{reason}; stop requested for {phase_name}")
            return
        exit_code = st.get("ExitCode")
        oom = st.get("OOMKilled")
        job = db.job(self.conn, job["id"])
        if self.killed_by_infra(job, st, exit_code, oom):
            # dockerd/host restart stopped the container (SIGTERM/SIGKILL) without us asking: the
            # phase did not finish, so its output must not be judged. Treat it like a lost container.
            self.ev(job["id"], "recover", f"{job['phase_container']} was stopped by a docker/host restart "
                                          f"(exit {exit_code}); not treating it as finished")
            self.end_attempt(job["current_attempt"], "infra_exit", exit_code, note="observed infrastructure exit")
            self.upd(jid, phase_container=None)
            self.remove_stopped_phase(jid, target)
            return self.recover_missing(db.job(self.conn, jid), project)
        aid = job["current_attempt"]
        self.end_attempt(aid, "oom" if oom else ("timeout" if job["kill_reason"] else ("ok" if exit_code == 0 else "exit")),
                         exit_code, note=job["kill_reason"] or "")
        self.upd(job["id"], phase_container=None)
        self.remove_stopped_phase(jid, target)
        job = db.job(self.conn, job["id"])
        if job["cancel_requested"]:
            return
        phase = job["step"]
        if job["kill_reason"]:
            if phase == "worker" and job["kill_reason"].startswith("task"):
                raise Blocked("failed", f"{job['kill_reason']} during {job['state']}")
            if phase == "worker":
                raise Blocked("failed", f"worker exceeded {project['limits']['worker_minutes']} min")
            raise Blocked("blocked_environment", f"{phase} checks exceeded their time limit")
        if oom:
            raise Blocked("blocked_environment", f"{phase} container hit the {project['runner']['memory']} memory limit "
                                                 f"(OOM); raise runner.memory only if the host has headroom")
        getattr(self, f"after_{phase}")(job, project, exit_code)

    def after_baseline(self, job, project, exit_code):
        if type(exit_code) is not int or exit_code != 0:
            raise Blocked("blocked_environment", "baseline runner failed")
        res = self.collect_checks_for_project(job, "baseline", job["base_commit"], project)
        if res is None:
            raise Blocked("blocked_environment", f"baseline produced no report (exit {exit_code})")
        if not res.get("prepare_ok", True):
            raise Blocked("blocked_environment", "baseline prepare step failed: " +
                          "; ".join(f"{p['command']} exit {p['exit']}" for p in res["prepare"] if p["status"] != "pass"))
        bad = [c for c in res["checks"] if c["required"] and c["status"] in ("error", "oom", "timeout")]
        if bad:
            raise Blocked("blocked_environment", "baseline check environment problem: " +
                          ", ".join(f"{c['name']} {c['status']}" for c in bad))
        baseline = {c["name"]: c["status"] for c in res["checks"]}
        job = db.job(self.conn, job["id"])
        self.set_meta(job, baseline=baseline, baseline_rows=[{k: c[k] for k in ("name", "status", "exit", "seconds")} for c in res["checks"]])
        pre = [n for n, s in baseline.items() if s != "pass"]
        self.ev(job["id"], "baseline", "baseline " + ", ".join(f"{n}={s}" for n, s in baseline.items()),
                preexisting_failures=pre)
        job = db.job(self.conn, job["id"])
        prompt = harness.task_prompt(job, project, db.meta(job)["baseline_rows"])
        if harness.ADAPTERS[job["harness"]].resumable and not job["session_id"]:
            import uuid
            # Claude Code accepts a caller-chosen session id; Codex reports its own thread id, which
            # after_worker stores for resume.
            sid = {"claude-code": str(uuid.uuid4()), "mock": "mock"}.get(job["harness"])
            if sid:
                self.upd(job["id"], session_id=sid)
                job = db.job(self.conn, job["id"])
        self.launch_worker(job, project, prompt, resume=False)

    def after_worker(self, job, project, exit_code):
        jd = self.jdir(job["id"])
        out = jd / "out" / f"worker-r{job['round']}"
        adapter = harness.ADAPTERS[job["harness"]]
        art = self.mkdir(jd / "artifacts")
        collected = collect_worker_output(out, art, job['round'], job['attempt_seq'])
        # Adapters retain their parse(out_dir) interface, but see the same
        # bounded trusted snapshot that was archived, never the worker tree.
        with tempfile.TemporaryDirectory(prefix='.worker-parse-', dir=art) as tmp:
            if collected['worker.jsonl'] == 'collected':
                data = read_regular_bytes(art / f"worker-r{job['round']}.jsonl", 50_000_000)
                (Path(tmp) / 'worker.jsonl').write_bytes(data)
            try:
                parsed = adapter.parse(Path(tmp))
            except (ValueError, TypeError, AttributeError, RecursionError):
                (art / f"worker-r{job['round']}.jsonl").unlink(missing_ok=True)
                collected['worker.jsonl'] = 'invalid'
                parsed = {'is_error': True, 'subtype': 'unparseable'}
        report = {}
        if collected['report.json'] == 'collected':
            report = json.loads(read_regular_bytes(art / f"worker-r{job['round']}.report.json", 200_000).decode('utf-8', 'replace'))
        elif collected['report.json'] == 'invalid':
            report = {"status": "unparseable"}
        attempt = job["current_attempt"]
        if parsed.get("session_id") and adapter.resumable and job["harness"] != "mock":
            self.upd(job["id"], session_id=parsed["session_id"])
        self.conn.execute("UPDATE attempts SET note=? WHERE id=?",
                          (json.dumps({k: parsed.get(k) for k in ("subtype", "is_error", "reported_cost_usd", "num_turns", "events")}), attempt))
        job = db.job(self.conn, job["id"])
        self.set_meta(job, report=report, worker=parsed, worker_output=collected)
        self.ev(job["id"], "worker", f"worker exited {exit_code} ({parsed.get('subtype')}); report status {report.get('status')}",
                reported_cost=parsed.get("reported_cost_usd"), output_collection=collected)
        blocks = self.conn.execute("SELECT kind, reason FROM gateway_blocks WHERE attempt_id=? ORDER BY id DESC LIMIT 1",
                                   (attempt,)).fetchone()
        patch = self.export(job, tag=f"round{job['round']}")
        size = patch.stat().st_size
        if blocks and blocks["kind"] == "quota":
            return self.pause_for_quota(job, blocks["reason"])
        if blocks and blocks["kind"] == "budget":
            raise Blocked("blocked_budget", f"gateway refused model call ({blocks['kind']}): {blocks['reason']}")
        if blocks and blocks["kind"] in ("auth", "model"):
            raise Blocked("blocked_environment", f"gateway refused model call ({blocks['kind']}): {blocks['reason']}")
        status = report.get("status")
        if size == 0:
            if status == "needs_input":
                raise Blocked("needs_input", "worker needs input: " + "; ".join(report.get("questions", [])[:5]))
            if status == "blocked":
                raise Blocked("blocked_environment", "worker reported blocked: " + str(report.get("summary"))[:500])
            raise Blocked("failed", f"worker produced no change (exit {exit_code}, {parsed.get('subtype')})")
        if exit_code != 0 and parsed.get("subtype") not in ("success", "error_max_turns", "mock"):
            self.ev(job["id"], "worker", f"worker exit {exit_code} but produced a change; validating it anyway")
        if size > project["limits"]["max_patch_kb"] * 1024:
            raise Blocked("failed", f"candidate patch is {size // 1024} KiB (limit {project['limits']['max_patch_kb']} KiB)")
        tree, files = self.prepare_candidate(job, patch)
        prot = [f for f in files if path_protected(f, project["protected_paths"])]
        if prot:
            raise Blocked("needs_input", f"change touches protected paths {prot[:5]}; review manually (patch kept)")
        rname = db_meta_role(job)
        if rname:
            if rname not in project["roles"]:
                raise Blocked("failed", f"role {rname!r} is no longer defined for {project['id']}")
            bad = role_violations(project, rname, files)
            if bad:
                return self.role_scope_violation(job, project, rname, bad)
        sha = self.freeze_candidate(job, tree)
        self.upd(job["id"], candidate_commit=sha, state="validating")
        job = db.job(self.conn, job["id"])
        self.set_meta(job, candidate_tree=tree)
        self.ev(job["id"], "candidate", f"frozen candidate {sha} ({len(files)} files, {size} bytes)")
        self.launch_checks(db.job(self.conn, job["id"]), project, f"validate-r{job['round']}", sha)

    def role_scope_violation(self, job, project, rname, bad):
        """The change touches files outside the role's paths: a worker mistake, so repair (if rounds remain) or fail."""
        allowed = role_paths(project, rname)
        shown = bad[:20]
        sig = failure_signature([{"name": "role-scope", "status": "fail", "tail": "\n".join(sorted(bad))}])
        self.ev(job["id"], "role-scope", f"{len(bad)} file(s) outside the {rname} role's paths: {shown}", signature=sig,
                allowed=allowed)
        lim = project["limits"]
        why = f"role scope: {len(bad)} file(s) outside the {rname} role's paths {shown}"
        if job["round"] >= lim["repair_rounds"]:
            raise Blocked("failed", f"{why} (after {job['round']} repair round(s))")
        if job["failure_sig"] == sig:
            raise Blocked("failed", f"{why} (same violation repeated without progress)")
        if (job["deadline"] or 0) - now() < 5 * 60:
            raise Blocked("failed", f"{why} (<5 min of task time remains)")
        left, _ = remaining_allowance(self.conn, self.settings, job["id"]) if harness.ADAPTERS[job["harness"]].network else (1e9, None)
        if left < 0.25:
            raise Blocked("blocked_budget", f"{why}; the remaining allowance (${left:.2f}) is too small to repair")
        self.upd(job["id"], round=job["round"] + 1, failure_sig=sig)
        job = db.job(self.conn, job["id"])
        prompt = harness.role_repair_prompt(job, rname, allowed, bad, job["round"], lim["repair_rounds"])
        self.launch_worker(job, project, prompt, resume=True)

    def prepare_candidate(self, job, patch: Path):
        """Apply once; enumerate the exact immutable tree before recording any candidate ref."""
        mirror = self.job_mirror(job)
        with tempfile.TemporaryDirectory(prefix='.candidate-', dir=self.jdir(job['id'])) as tmp:
            env = {'GIT_INDEX_FILE': str(Path(tmp) / 'index')}
            git(mirror, 'read-tree', job['base_commit'], env=env)
            r = git(mirror, 'apply', '--cached', '--binary', '--whitespace=nowarn', str(patch), env=env, check=False)
            if r.returncode:
                raise Blocked('failed', f'candidate patch does not apply cleanly to base: {r.stderr[-400:]}')
            tree = git(mirror, 'write-tree', env=env).stdout.strip()
            manifest = Path(tmp) / 'paths'
            # No rename folding: protected-path and role rules see both the old and new names.
            try:
                git(mirror, 'diff-tree', '-r', '--no-commit-id', '--name-only', '-z', '--no-renames',
                    '--no-ext-diff', '--no-textconv', '--ignore-submodules=none', f'--output={manifest}', job['base_commit'], tree, '--')
                raw = read_regular_bytes(manifest, MAX_CANDIDATE_PATH_BYTES)
                if not raw.endswith(b'\0'):
                    raise ValueError('empty or unterminated path list')
                paths = raw[:-1].decode('utf-8', 'strict').split('\0')
                if not all(paths):
                    raise ValueError('empty path')
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                raise Blocked('failed', 'cannot verify the complete candidate path list') from exc
        return tree, paths

    def freeze_candidate(self, job, tree):
        """Record only the tree whose paths already passed both scope policies."""
        mirror = self.job_mirror(job)
        msg = f"proctor {job['id']}: {job['title']}\n\nTask: {job['goal'][:1500]}\n\nGenerated by proctor ({job['harness']}/{job['model']}), round {job['round']}.\n"
        cenv = {"GIT_AUTHOR_NAME": "proctor", "GIT_AUTHOR_EMAIL": "proctor@localhost",
                "GIT_COMMITTER_NAME": "proctor", "GIT_COMMITTER_EMAIL": "proctor@localhost"}
        sha = git(mirror, "commit-tree", tree, "-p", job["base_commit"], env=cenv, input=msg).stdout.strip()
        git(mirror, "update-ref", f"refs/proctor/{job['id']}/r{job['round']}", sha)
        return sha

    def after_validate(self, job, project, exit_code):
        stage = f"validate-r{job['round']}"
        if type(exit_code) is not int or exit_code != 0:
            raise Blocked("blocked_environment", "validator runner failed")
        res = self.collect_checks_for_project(job, stage, job["candidate_commit"], project)
        if res is None:
            raise Blocked("blocked_environment", f"validation produced no report (exit {exit_code})")
        baseline = db.meta(job).get("baseline", {})
        failures = []
        if not res.get("prepare_ok", True):
            failures += [{"name": "prepare", "command": p["command"], "status": p["status"], "exit": p["exit"], "tail": ""}
                         for p in res["prepare"] if p["status"] != "pass"]
        rname = db_meta_role(job)
        role_checks = set((project["roles"].get(rname) or {}).get("checks") or []) if rname else set()
        for c in res["checks"]:
            if not (c["required"] or c["name"] in role_checks):
                continue
            if c["status"] != "pass":
                failures.append(c)
        pre = [c["name"] for c in res["checks"] if c["status"] != "pass" and baseline.get(c["name"]) != "pass"]
        if not failures:
            self.ev(job["id"], "validate", f"all required checks pass on {job['candidate_commit'][:12]}"
                    + (f"; pre-existing failures unchanged: {pre}" if pre else ""))
            self.upd(job["id"], state="publishing", step="publish")
            return
        sig = failure_signature(failures)
        names = ", ".join(f"{f['name']} {f['status']}" for f in failures)
        self.ev(job["id"], "validate", f"validation failed: {names}", signature=sig)
        lim = project["limits"]
        left, _ = remaining_allowance(self.conn, self.settings, job["id"]) if harness.ADAPTERS[job["harness"]].network else (1e9, None)
        if job["round"] >= lim["repair_rounds"]:
            raise Blocked("failed", f"validation still failing after {job['round']} repair round(s): {names}")
        if job["failure_sig"] == sig:
            raise Blocked("failed", f"same failure repeated without progress: {names}")
        if (job["deadline"] or 0) - now() < 5 * 60:
            raise Blocked("failed", f"validation failed and <5 min of task time remains: {names}")
        if left < 0.25:
            raise Blocked("blocked_budget", f"validation failed and the remaining allowance (${left:.2f}) is too small to repair")
        self.upd(job["id"], round=job["round"] + 1, failure_sig=sig)
        job = db.job(self.conn, job["id"])
        prompt = harness.repair_prompt(job, failures, job["round"], lim["repair_rounds"])
        self.launch_worker(job, project, prompt, resume=True)

    def step_publish(self, job, project):
        m = db.meta(job)
        if job["publication"]:
            pub = json.loads(job["publication"])
            if pub.get("done"):
                return self.finish(job["id"], "ready_for_review", "required checks pass on the frozen candidate")
        mirror = self.job_mirror(job)
        branch = f"proctor/{job['id']}"
        art = self.mkdir(self.jdir(job["id"]) / "artifacts")
        final = art / "candidate.patch"
        if not final.exists():
            r = git(mirror, "format-patch", "--stdout", "--binary", f"{job['base_commit']}..{job['candidate_commit']}")
            final.write_text(r.stdout)
        if "publish_req" not in m:
            tree = git(mirror, "rev-parse", f"{job['candidate_commit']}^{{tree}}").stdout.strip()
            if tree != m.get("candidate_tree"):
                raise Blocked("failed", "candidate tree changed after validation; refusing to publish")
            git(mirror, "update-ref", f"refs/heads/{branch}", job["candidate_commit"])
            b = STATE / "xfer" / f"{job['id']}-candidate.bundle"
            git(mirror, "bundle", "create", "-q", str(b), f"refs/heads/{branch}", f"^{job['base_commit']}")
            os.chmod(b, 0o640)
            if not project["publish"]["local_branch"]:
                self.upd(job["id"], publication=json.dumps({"done": True, "patch": str(final), "branch": None}))
                return
            rid = self.request("publish", job["id"], {"project": project["id"], "branch": branch, "sha": job["candidate_commit"],
                                                      "tree": tree, "bundle": str(b), "title": job["title"],
                                                      "pr_body": self.pr_body(job)})
            self.set_meta(job, publish_req=rid)
            self.ev(job["id"], "publish", f"publish request {rid} for {branch}")
            return
        res, row = self.request_result(m["publish_req"])
        if res is None:
            if now() - row["created_at"] > 600:
                raise Blocked("blocked_environment", "publisher did not answer within 10 min")
            return
        if row["status"] != "done":
            raise Blocked("blocked_environment", f"publication failed (candidate kept as patch): {res.get('error')}")
        res.update(done=True, patch=str(final), repo=project["source"]["path"])
        self.upd(job["id"], publication=json.dumps(res))
        self.ev(job["id"], "publish", f"published {branch}: local={res.get('local')} remote={res.get('remote')}"
                                      + (f" pr={res['draft_pr']}" if res.get("draft_pr") else ""))
        self.finish(job["id"], "ready_for_review", "required checks pass on the frozen candidate")

    def killed_by_infra(self, job, st, exit_code, oom):
        """A phase container that ended by signal (143/137) while nobody (timeout, cancel, quota
        pause) asked for it, and whose stop time is after dockerd last started, was stopped by a
        docker/host restart."""
        if oom or job["kill_reason"] or job["cancel_requested"] or exit_code not in (137, 143):
            return False
        if self.conn.execute("SELECT 1 FROM gateway_blocks WHERE attempt_id=? AND kind='quota'",
                             (job["current_attempt"],)).fetchone():
            return False
        try:
            started = self.dockerd_started()
            fin = st.get("FinishedAt") or ""
            finished = datetime.datetime.fromisoformat(fin[:26].rstrip("Z") + "+00:00").timestamp() if fin else 0
        except Exception:
            return False
        # The container stopped within the minute before dockerd's current start = shutdown of the
        # previous daemon instance.
        return started is not None and 0 <= started - finished <= 120

    def dockerd_started(self):
        r = subprocess.run(["systemctl", "show", "docker.service", "-p", "ActiveEnterTimestamp", "--value",
                            "--timestamp=unix"], capture_output=True, text=True, timeout=10)
        v = r.stdout.strip().lstrip("@")
        return float(v) if v.replace(".", "", 1).isdigit() else None

    def recover_missing(self, job, project):
        """Recover an already cleared phase, not an ambiguous Docker inspection."""
        if job["cancel_requested"]:
            return
        lim = project["limits"]
        if job["infra_retries"] >= lim["infra_retries"] or now() > (job["deadline"] or 0) - 120:
            raise Blocked("interrupted", f"{job['step']} container lost and no infrastructure retry remains")
        self.upd(job["id"], infra_retries=job["infra_retries"] + 1)
        job = db.job(self.conn, job["id"])
        if job["cancel_requested"]:
            return
        self.ev(job["id"], "recover", f"relaunching {job['step']} (infrastructure retry {job['infra_retries']})")
        if job["step"] == "baseline":
            self.launch_checks(job, project, "baseline", job["base_commit"])
        elif job["step"] == "validate":
            self.launch_checks(job, project, f"validate-r{job['round']}", job["candidate_commit"])
        elif job["step"] == "worker":
            note = ("\n\nNOTE: your previous run of this round was interrupted by an infrastructure restart. "
                    "The working tree still contains your earlier edits; inspect `git status`/`git diff` and continue.")
            prev = (self.jdir(job["id"]) / "in-worker" / f"r{job['round']}" / "prompt.md").read_text()
            self.launch_worker(job, project, prev + note, resume=True)

    # ---------------------------------------------------------------- subscription quota pause
    def pause_for_quota(self, job, reason):
        """Worker stopped because the subscription window is near its limit: keep the checkout and
        session, stop the clock, and resume automatically once the window resets."""
        self.revoke_tokens(job["id"])
        remaining = max(600.0, (job["deadline"] or now()) - now())
        m = db.meta(job)
        m.update(paused_at=now(), paused_remaining=remaining, pause_reason=reason,
                 pauses=m.get("pauses", 0) + 1, pause_started=m.get("pause_started") or now())
        self.upd(job["id"], state="waiting_quota", step="worker", current_attempt=None, phase_container=None,
                 phase_deadline=None, meta=json.dumps(m))
        self.ev(job["id"], "pause", f"paused for subscription quota ({reason}); {remaining / 60:.0f} min of task time kept")
        if m["pauses"] == 1:
            self.notify(job["id"], f"⏸ **proctor {job['id']}** paused: {reason}. Resumes automatically when the window resets.")

    def step_waiting(self, job):
        m = db.meta(job)
        max_wait = self.settings.get("quota", {}).get("max_wait_hours", 24) * 3600
        if now() - m.get("pause_started", now()) > max_wait:
            raise Blocked("blocked_budget", f"subscription quota did not recover within {max_wait / 3600:.0f} h: {m.get('pause_reason')}")
        q = quota_block_reason(self.conn, self.settings, provider_for(job["model"]))
        if q:
            return False
        left, parts = remaining_allowance(self.conn, self.settings, job["id"])
        if left <= 0.05:
            raise Blocked("blocked_budget", f"allowance exhausted: {parts}")
        project = load_project(job["project"])
        self.upd(job["id"], deadline=now() + m["paused_remaining"])
        job = db.job(self.conn, job["id"])
        self.ev(job["id"], "resume", "subscription quota available again; resuming the worker")
        prev = (self.jdir(job["id"]) / "in-worker" / f"r{job['round']}" / "prompt.md").read_text()
        note = ("\n\nNOTE: your previous run of this round was paused because the model quota ran low. The working "
                "tree still contains your earlier edits; inspect `git status`/`git diff` and continue from there.")
        self.launch_worker(job, project, prev if "was paused because" in prev else prev + note, resume=True)
        return True

    # ---------------------------------------------------------------- cancellation
    def cancel_observation(self, target, job, attempt):
        """Read a phase's immutable Docker ID only if its name and labels agree."""
        r = docker("inspect", "--type", "container", "--format",
                   "{{.Id}}\t{{.Name}}\t{{json .State}}\t{{json .Config.Labels}}", target, timeout=5)
        if r.returncode:
            return None
        try:
            cid, name, raw_state, raw_labels = r.stdout.strip().split("\t")
            st, labels = json.loads(raw_state), json.loads(raw_labels)
        except (AttributeError, ValueError):
            return None
        if not (re.fullmatch(r"[0-9a-f]{64}", cid) and target in (cid, name.removeprefix("/"))
                and name == "/" + job["phase_container"] and isinstance(st, dict) and isinstance(labels, dict)):
            return None
        phase = labels.get("proctor.phase")
        if not (isinstance(phase, str) and re.fullmatch(r"[a-z0-9-]+", phase)
                and name == f"/proctor-{job['id']}-{attempt['seq']}-{phase}"
                and labels.get("proctor.job") == job["id"] and labels.get("proctor.attempt") == attempt["id"]):
            return None
        return cid, st

    def cancel_exit(self, job, attempt, first):
        phase = job["phase_container"]
        if not phase.startswith(f"proctor-{job['id']}-{attempt['seq']}-") or attempt["container"] != phase:
            return None

        if first is None:
            return None
        cid, st = first
        if st.get("Status") == "running" and st.get("Running") is True:
            # A worker can exit on its own between inspect and kill. Only wait
            # plus a fresh inspect counts as exit evidence, not kill's status.
            docker("kill", cid, timeout=5)
        elif st.get("Status") != "exited":
            return None
        wait = docker("wait", cid, timeout=5)
        code = wait.stdout.strip()
        if wait.returncode or not re.fullmatch(r"[0-9]{1,3}", code):
            return None
        last = self.cancel_observation(cid, job, attempt)
        if last is None:
            return None
        st = last[1]
        if not exit_observed(st) or st["ExitCode"] != int(code):
            return None
        return cid, int(code)

    def remove_stopped_phase(self, jid, target):
        try:
            if docker("rm", target, timeout=5).returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
        self.ev(jid, "cleanup", "confirmed stopped runner container could not be removed")

    def finish_hold(self, job, state, detail):
        kind, prefix = ("cancel_hold", "cancellation") if state == "cancelled" else ("finish_hold", "termination")
        reason = f"{prefix} pending: {detail}"
        if job["reason"] != reason:
            self.upd(job["id"], reason=reason)
            self.ev(job["id"], kind, reason)

    def retire_phase(self, job):
        jid = job["id"]
        attempt = self.phase_attempt(job)
        if attempt is None:
            return False
        try:
            claim = self.detached_claim(job)
            target = (claim["container_id"] or job["phase_container"]) if claim is not None else job["phase_container"]
            try:
                observed = self.cancel_observation(target, job, attempt)
            except (OSError, subprocess.TimeoutExpired):
                observed = None
            if claim is not None and (claim["container_id"] is None or (observed and created_observed(observed[1]))
                                      or (not observed and claim["retiring"])):
                return self.retire_unstarted(job, attempt, claim, observed)
            stopped = self.cancel_exit(job, attempt, observed)
        except (OSError, subprocess.TimeoutExpired):
            return False
        if stopped is None:
            return False
        cid, code = stopped
        # Until the ledger records exit, keep the stopped container available
        # for retry. A crash before removal can only leave an inert orphan.
        self.end_attempt(attempt["id"], "aborted", code, note="runner exit verified before terminal transition")
        self.upd(jid, phase_container=None)
        self.remove_stopped_phase(jid, cid)
        return True

    def handle_cancel(self, job):
        jid = job["id"]
        if job["state"] == "queued" and not (job["phase_container"] or job["current_attempt"]):
            self.ev(jid, "cancel", "cancellation requested")
            self.upd(job["id"], state="cancelled", reason="cancelled before start", finished_at=now())
            self.notify(job["id"], f"⏹ **proctor {job['id']}** cancelled before start")
            return
        self.finish(jid, "cancelled", "cancelled by user")

    # ---------------------------------------------------------------- startup recovery
    def startup_inventory(self, known):
        r = docker("ps", "-a", "--filter", "label=proctor.job", "--format", "{{.Names}}", timeout=15)
        names = r.stdout.splitlines()
        if r.returncode or any(not re.fullmatch(r"proctor-[A-Za-z0-9][A-Za-z0-9_.-]*", name) for name in names):
            return None
        return set(names) - known

    def startup_reconcile(self):
        nonterminal = ",".join("?" * len(TERMINAL))
        known = {r[0] for r in self.conn.execute(
            f"SELECT phase_container FROM jobs WHERE state NOT IN ({nonterminal}) AND phase_container IS NOT NULL "
            f"UNION SELECT a.container FROM attempts a JOIN jobs j ON j.id=a.job_id "
            f"WHERE j.state NOT IN ({nonterminal}) AND a.status='lost' AND a.container IS NOT NULL",
            (*TERMINAL, *TERMINAL))}
        detail = None
        try:
            orphans = self.startup_inventory(known)
            if orphans:
                for name in sorted(orphans):
                    # Dedicated daemon only. Don't forcibly stop an unclaimed
                    # running container or infer its removal from a client result.
                    docker("rm", name, timeout=5)
                orphans = self.startup_inventory(known)
            if orphans is None:
                detail = "Docker inventory unavailable"
            elif orphans:
                detail = "unresolved runner containers: " + ", ".join(sorted(orphans))[:500]
        except (OSError, subprocess.TimeoutExpired):
            detail = "Docker startup reconciliation did not complete"
        self.startup_ready = detail is None
        if detail != getattr(self, "startup_hold_reason", None):
            self.startup_hold_reason = detail
            db.event(self.conn, None, "recover", f"startup hold: {detail}" if detail else "startup inventory reconciled")
            if detail:
                log.warning("startup hold: %s", detail)
        return self.startup_ready

    def recover(self):
        self.startup_reconcile()
        for j in self.conn.execute(f"SELECT * FROM jobs WHERE state IN ({','.join('?' * len(ACTIVE))})", ACTIVE).fetchall():
            self.ev(j["id"], "recover", f"supervisor restart: reconciling {j['state']}/{j['step']}")

    # ---------------------------------------------------------------- main loop
    def tick(self):
        self.settings = load_settings()
        pending = "cancel_requested=1 AND state NOT IN (%s)" % ",".join("?" * len(TERMINAL))
        for j in self.conn.execute(f"SELECT * FROM jobs WHERE {pending}", TERMINAL).fetchall():
            try:
                self.handle_cancel(j)
            except Exception:
                # The ordinary phase error path can finish a job and clear its
                # slot. It is not valid when the stop has not been confirmed.
                log.exception("job %s cancellation not completed", j["id"])
        if not getattr(self, "startup_ready", True) and not self.startup_reconcile():
            return  # No phase advance or new launch until daemon inventory is reconciled.
        active = self.conn.execute(f"SELECT * FROM jobs WHERE state IN ({','.join('?' * len(ACTIVE))}) ORDER BY created_at",
                                   ACTIVE).fetchall()
        for j in active:
            if j["cancel_requested"]:
                continue
            intent = db.meta(j).get("finish_pending")
            if intent:
                try:
                    self.finish(j["id"], **intent)
                except Exception:
                    log.exception("job %s pending termination not completed", j["id"])
            else:
                self.guard(j, self.advance)
        self.admit_jobs(active, pending)

    def admit_jobs(self, active, pending):
        """Default serial admission; subclasses may impose stricter lab policy."""
        if not active and not self.conn.execute(f"SELECT 1 FROM jobs WHERE {pending} LIMIT 1", TERMINAL).fetchone():
            # A job paused on one provider's quota resumes first; while it waits, queued jobs on a
            # provider that is not blocked may run (still one active worker at a time).
            def slot_open():
                return not self.conn.execute(
                    f"SELECT 1 FROM jobs WHERE state IN ({','.join('?' * len(ACTIVE))}) OR ({pending}) LIMIT 1",
                    (*ACTIVE, *TERMINAL)).fetchone()

            for w in self.conn.execute("SELECT * FROM jobs WHERE state='waiting_quota' AND cancel_requested=0 "
                                       "ORDER BY created_at").fetchall():
                if not slot_open():
                    return
                w = db.job(self.conn, w['id'])
                if w['state'] != 'waiting_quota' or w['cancel_requested']:
                    return
                # False means this invocation actually observed a quota hold;
                # a no-op, exception, or other hold is not evidence to skip.
                if self.guard(w, self.step_waiting) is not False:
                    return
                w = db.job(self.conn, w['id'])
                if w['state'] != 'waiting_quota' or w['cancel_requested']:
                    return
            for q in self.conn.execute("SELECT * FROM jobs WHERE state='queued' AND cancel_requested=0 ORDER BY created_at").fetchall():
                if not slot_open():
                    return
                q = db.job(self.conn, q['id'])
                if q['state'] != 'queued' or q['cancel_requested']:
                    return
                if self.guard(q, self.start_job) is not False:
                    return
                q = db.job(self.conn, q['id'])
                if q['state'] != 'queued' or q['cancel_requested']:
                    return

    def guard(self, job, fn):
        try:
            return fn(job)
        except Blocked as b:
            self.finish(job["id"], b.state, b.reason)
        except ProjectError as e:
            self.finish(job["id"], "blocked_environment", f"project registry: {e}")
        except Exception as e:
            if isinstance(e, getattr(self, "_lab_launch_invariant_exception", ())):
                raise
            log.exception("job %s", job["id"])
            j = db.job(self.conn, job["id"])
            n = db.meta(j).get("internal_errors", 0) + 1
            self.set_meta(j, internal_errors=n, last_error=str(e)[:500])
            self.ev(job["id"], "error", f"supervisor error ({n}/3): {e}")
            if n >= 3:
                self.finish(job["id"], "failed", f"supervisor error: {e}")

    def advance(self, job):
        project = load_project(job["project"])
        if job["step"] == "sync":
            return self.step_sync(job, project)
        if job["step"] == "publish":
            return self.step_publish(job, project)
        if job["phase_container"] or job["step"] in ("baseline", "worker", "validate", "await_baseline", "await_validate"):
            return self.step_container(job, project)

    def run(self):
        self.recover()
        # This is after ledger initialization and startup recovery writes, not
        # merely after the jobs table becomes visible to other processes.
        log.info("startup recovery complete")
        while not STOP:
            try:
                self.tick()
            except Exception:
                log.exception("tick")
            for _ in range(4):
                if STOP:
                    break
                time.sleep(0.5)
        log.info("supervisor stopping; running containers are left in place for reattachment")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.umask(0o002)
    lockf = open(STATE / "run" / "supervisor.lock", "w")
    try:
        fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log.error("another supervisor holds the lock; exiting")
        sys.exit(75)

    def stop(*_):
        global STOP
        STOP = True
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    Supervisor().run()


if __name__ == "__main__":
    main()
