"""Shared paths, settings, project registry and small helpers (stdlib only)."""
from __future__ import annotations

import fnmatch
import json
import os
import re
import secrets
import stat
import time
import tomllib
from pathlib import Path

ETC = Path(os.environ.get("PROCTOR_ETC", "/etc/proctor"))
STATE = Path(os.environ.get("PROCTOR_STATE", "/var/lib/proctor"))
APP = Path(__file__).resolve().parent
SOCKET = Path(os.environ.get("PROCTOR_SOCKET", "/run/proctor/api.sock"))

# Visible job states (design doc vocabulary).
ACTIVE = ("preparing", "implementing", "validating", "repairing", "publishing")
TERMINAL = ("ready_for_review", "needs_input", "blocked_environment", "blocked_budget",
            "failed", "cancelled", "interrupted", "rejected")
WORKER_STATES = ("implementing", "repairing")

PROJECT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
JOB_ID_RE = re.compile(r"^j[0-9]{4}-[0-9a-f]{6}$")


def now() -> float:
    return time.time()


def iso(t: float | None = None) -> str:
    if t is None:
        return "-"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def new_job_id() -> str:
    return "j" + time.strftime("%m%d") + "-" + secrets.token_hex(3)


def load_settings() -> dict:
    with open(ETC / "settings.toml", "rb") as fh:
        return tomllib.load(fh)


class ProjectError(ValueError):
    pass


def load_project(pid: str) -> dict:
    if not PROJECT_ID_RE.match(pid or ""):
        raise ProjectError(f"invalid project id {pid!r}")
    d = ETC / "projects" / pid
    f = d / "project.toml"
    if not f.is_file():
        raise ProjectError(f"project {pid!r} is not registered")
    with open(f, "rb") as fh:
        p = tomllib.load(fh)
    version = p.pop("schema_version", 1)
    if type(version) is not int or version != 1:
        raise ProjectError(f"{f}: unsupported schema_version {version!r}; expected integer 1")
    def reject_nested_version(value, location):
        if isinstance(value, dict):
            if "schema_version" in value:
                raise ProjectError(f"{f}: schema_version ended up inside [{location}]; move it to the top level")
            for key, child in value.items():
                reject_nested_version(child, f"{location}.{key}")
        elif isinstance(value, list):
            for child in value:
                reject_nested_version(child, location)

    for key, value in p.items():
        reject_nested_version(value, key)
    if p.get("id") != pid:
        raise ProjectError(f"{f}: id must be {pid!r}")
    allowed = {"id", "name", "enabled", "base_branch", "source", "harness", "limits", "runner", "publish",
               "protected_paths", "prepare", "instructions", "checks", "data", "orchestrator", "roles", "roles_common"}
    unknown = set(p) - allowed
    if unknown:
        raise ProjectError(f"{f}: unknown top-level keys {sorted(unknown)}")
    misplaced = {"protected_paths", "prepare", "instructions", "checks"}
    for tbl in ("source", "harness", "limits", "runner", "publish", "data", "orchestrator"):
        bad = misplaced & set(p.get(tbl, {}))
        if bad:
            raise ProjectError(f"{f}: {sorted(bad)} ended up inside [{tbl}]; move them above the first [table]")
    src = p.get("source") or {}
    if not src.get("path") or not src.get("owner") or src.get("owner") == "root":
        raise ProjectError(f"{f}: [source] needs path and a non-root owner")
    p["_dir"] = str(d)
    p.setdefault("enabled", True)
    p.setdefault("base_branch", "main")
    p.setdefault("checks", [])
    p.setdefault("prepare", [])
    p.setdefault("protected_paths", [])
    p.setdefault("instructions", "")
    p.setdefault("runner", {})
    p.setdefault("harness", {})
    p.setdefault("limits", {})
    p.setdefault("publish", {})
    p["harness"].setdefault("default", "claude-code")
    p["harness"].setdefault("allowed", [p["harness"]["default"]])
    p["harness"].setdefault("models", [])
    lim = p["limits"]
    lim.setdefault("task_minutes", 45)
    lim.setdefault("worker_minutes", 30)
    lim.setdefault("repair_rounds", 2)
    lim.setdefault("infra_retries", 1)
    lim.setdefault("max_turns", 120)
    lim.setdefault("max_patch_kb", 512)
    r = p["runner"]
    r.setdefault("memory", "2g")
    r.setdefault("cpus", 2.0)
    r.setdefault("pids", 512)
    r.setdefault("tmp_size", "512m")
    r.setdefault("env", {})
    r.setdefault("context_files", [])
    pub = p["publish"]
    pub.setdefault("local_branch", True)
    pub.setdefault("remote_push", False)
    pub.setdefault("draft_pr", False)
    pub.setdefault("remote", "origin")
    for c in p["checks"]:
        if not re.match(r"^[a-z0-9][a-z0-9_-]{0,30}$", c.get("name", "")):
            raise ProjectError(f"bad check name {c.get('name')!r}")
        c.setdefault("timeout", 600)
        c.setdefault("required", True)
        c.setdefault("data", False)
    # [data]: disposable copies of project data for workers / data checks (see docs/orchestrator-spec.md).
    data = p.setdefault("data", {})
    data.setdefault("copy", [])
    data.setdefault("mount_ro", [])
    data.setdefault("lock", None)
    data.setdefault("max_mb", 1024)
    for key in ("copy", "mount_ro"):
        if not isinstance(data[key], list) or not all(isinstance(x, str) for x in data[key]):
            raise ProjectError(f"{f}: [data].{key} must be a list of relative paths")
    for rel in data["copy"] + data["mount_ro"] + ([data["lock"]] if data["lock"] else []):
        if not _safe_rel(rel):
            raise ProjectError(f"{f}: [data] path {rel!r} must be relative without '..'")
    # [orchestrator]: autonomous planning/review on top of proctor; off unless the project opts in.
    o = p.setdefault("orchestrator", {})
    o.setdefault("enabled", False)
    o.setdefault("brief", "orchestrator.md")
    o.setdefault("task_model", "")
    o.setdefault("max_tasks_per_day", 8)
    o.setdefault("max_open_reviews", 3)
    o.setdefault("night", "23-05")
    o.setdefault("day_gap_hours", 3)
    o.setdefault("merge", "none")
    o.setdefault("push", False)
    o.setdefault("approval_paths", [])
    o.setdefault("approval_checks", [])   # check names whose non-pass result needs owner approval to merge
    o.setdefault("post_merge", [])
    o.setdefault("post_merge_path", [])
    if o["merge"] not in ("none", "audit"):
        raise ProjectError(f"{f}: [orchestrator].merge must be 'none' or 'audit'")
    if o["push"] and o["merge"] != "audit":
        raise ProjectError(f"{f}: [orchestrator].push needs merge = 'audit'")
    if not re.match(r"^\d{1,2}-\d{1,2}$", str(o["night"])):
        raise ProjectError(f"{f}: [orchestrator].night must look like '23-05'")
    for step in o["post_merge"]:
        if not isinstance(step, dict) or not isinstance(step.get("run"), str):
            raise ProjectError(f"{f}: [orchestrator].post_merge entries need a 'run' string")
        step.setdefault("when", [])
        step.setdefault("timeout", 900)
    if "/" in o["brief"] or o["brief"].startswith("."):
        raise ProjectError(f"{f}: [orchestrator].brief must be a file name in the registry dir")
    o.setdefault("review", None)   # None = follow [review].enabled in settings.toml; true/false overrides
    # Research lane: up to N tasks per night window with this role, counted apart from the main daily cap/spacing.
    o.setdefault("research_tasks_per_night", 0)
    o.setdefault("research_role", "research")
    if not isinstance(o["research_tasks_per_night"], int) or o["research_tasks_per_night"] < 0:
        raise ProjectError(f"{f}: [orchestrator].research_tasks_per_night must be an integer >= 0")
    if o["review"] is not None and not isinstance(o["review"], bool):
        raise ProjectError(f"{f}: [orchestrator].review must be true or false")
    _load_roles(p, f, d)
    return p


ROLE_RE = re.compile(r"^[a-z][a-z0-9_-]{0,30}$")


def _load_roles(p: dict, f, d: Path) -> None:
    """Validate [roles.<name>] and [roles_common]; fills defaults. Roles restrict which paths a job may change."""
    roles = p.setdefault("roles", {})
    if not isinstance(roles, dict):
        raise ProjectError(f"{f}: [roles] must be a table of [roles.<name>]")
    common_t = p.setdefault("roles_common", {})
    if not isinstance(common_t, dict) or set(common_t) - {"shared_paths"}:
        raise ProjectError(f"{f}: [roles_common] only supports shared_paths")
    shared = common_t.setdefault("shared_paths", [])
    if not isinstance(shared, list) or not all(isinstance(x, str) and x for x in shared):
        raise ProjectError(f"{f}: [roles_common].shared_paths must be a list of glob strings")
    check_names = {c["name"] for c in p["checks"]}
    for name, r in roles.items():
        if not ROLE_RE.match(name):
            raise ProjectError(f"{f}: bad role name {name!r} (use [a-z][a-z0-9_-]{{0,30}})")
        if not isinstance(r, dict):
            raise ProjectError(f"{f}: [roles.{name}] must be a table")
        unknown = set(r) - {"brief", "paths", "model", "fallback_model", "checks"}
        if unknown:
            raise ProjectError(f"{f}: [roles.{name}] unknown keys {sorted(unknown)}")
        paths = r.get("paths")
        if not isinstance(paths, list) or not paths or not all(isinstance(x, str) and x for x in paths):
            raise ProjectError(f"{f}: [roles.{name}].paths must be a non-empty list of glob strings")
        for g in paths + shared:
            if g.startswith("/") or ".." in Path(g).parts:
                raise ProjectError(f"{f}: [roles.{name}] path glob {g!r} must be relative without '..'")
        brief = r.get("brief", "")
        if not isinstance(brief, str) or not brief or brief.startswith("/") or ".." in Path(brief).parts:
            raise ProjectError(f"{f}: [roles.{name}].brief must be a relative file path inside the registry dir")
        bf = (d / brief)
        if not bf.is_file():
            raise ProjectError(f"{f}: [roles.{name}].brief {brief!r} not found in {d}")
        r["_brief_path"] = str(bf)
        r.setdefault("model", "")
        if not isinstance(r["model"], str):
            raise ProjectError(f"{f}: [roles.{name}].model must be a string")
        r.setdefault("fallback_model", "")
        if r["fallback_model"] and not model_allowed(p, load_settings(), r["fallback_model"]):
            raise ProjectError(f"{f}: [roles.{name}].fallback_model {r['fallback_model']!r} is not approved for {p['id']} or has no price entry")
        r.setdefault("checks", [])
        if not isinstance(r["checks"], list) or not all(isinstance(x, str) for x in r["checks"]):
            raise ProjectError(f"{f}: [roles.{name}].checks must be a list of check names")
        for cn in r["checks"]:
            if cn not in check_names:
                raise ProjectError(f"{f}: [roles.{name}].checks names unknown check {cn!r}")
        if r["model"]:
            # Imported lazily: settings.toml is only needed to price/allow the role's default model.
            if not model_allowed(p, load_settings(), r["model"]):
                raise ProjectError(f"{f}: [roles.{name}].model {r['model']!r} is not approved for {p['id']} or has no price entry")


def db_meta_role(job) -> str:
    """The role stored in a job row's meta JSON ('' when none)."""
    try:
        return json.loads(job["meta"] or "{}").get("role") or ""
    except Exception:
        return ""


def review_enabled(project: dict, settings: dict) -> bool:
    """Cross-model review gates orchestrator merges: global [review].enabled, overridable per project."""
    ov = (project.get("orchestrator") or {}).get("review")
    return bool(ov) if ov is not None else bool((settings.get("review") or {}).get("enabled", False))


def role_paths(project: dict, role: str) -> list[str]:
    """Globs a job with this role may change: the role's paths plus the project-wide shared_paths."""
    r = project["roles"][role]
    return list(r["paths"]) + list(project["roles_common"]["shared_paths"])


def role_violations(project: dict, role: str, files: list[str]) -> list[str]:
    allowed = role_paths(project, role)
    return [x for x in files if not any(fnmatch.fnmatch(x, g) for g in allowed)]


class QuotaUnknown(str):
    """Unknown quota is not a reason to select another model."""


def role_model(project: dict, role: str, blocked) -> str:
    """The role's model, or its fallback_model when blocked(provider) says the primary's provider is quota-blocked."""
    r = project["roles"][role]
    m, fb = r.get("model") or "", r.get("fallback_model") or ""
    if m and fb:
        primary = blocked(provider_for(m))
        if isinstance(primary, QuotaUnknown):
            raise ProjectError(str(primary))
        if primary:
            fallback = blocked(provider_for(fb))
            if isinstance(fallback, QuotaUnknown):
                raise ProjectError(str(fallback))
            if not fallback:
                return fb
    return m


def role_brief(project: dict, role: str) -> str:
    return (read_small(Path(project["roles"][role]["_brief_path"]), 64_000) or "").strip()


def _safe_rel(rel: str) -> bool:
    return bool(rel) and not rel.startswith("/") and ".." not in Path(rel).parts


def list_projects() -> list[str]:
    d = ETC / "projects"
    if not d.is_dir():
        return []
    return sorted(x.name for x in d.iterdir() if (x / "project.toml").is_file())


def path_protected(path: str, globs: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, g) for g in globs)


def price_for(settings: dict, model: str) -> dict | None:
    prices = settings.get("prices", {})
    if model in prices:
        return prices[model]
    for pat, p in prices.items():
        if fnmatch.fnmatch(model, pat):
            return p
    return None


# Provider of a model id. Each provider has its own subscription-quota row (quota.id).
QUOTA_ROW = {"anthropic": 1, "openai-codex": 2}
PROVIDER_LABEL = {"anthropic": "Claude", "openai-codex": "ChatGPT"}


def provider_for(model: str) -> str:
    m = (model or "").lower()
    return "openai-codex" if m.startswith(("gpt-", "codex-", "o3", "o4")) else "anthropic"


def model_allowed(project: dict, settings: dict, model: str) -> bool:
    pats = project["harness"].get("models") or []
    return bool(model) and any(fnmatch.fnmatch(model, p) for p in pats) and price_for(settings, model) is not None


def usage_cost(price: dict, u: dict) -> float:
    m = 1e-6
    return (u.get("input", 0) * price["input"] + u.get("output", 0) * price["output"]
            + u.get("cache_read", 0) * price["cache_read"] + u.get("cache_write", 0) * price["cache_write"]) * m


def dumps(o) -> str:
    return json.dumps(o, sort_keys=True, default=str)


def read_regular_bytes(path: Path, max_bytes: int, *, tail: bool = False) -> bytes:
    """Read a single-link regular file via no-follow component walks, bounded by actual bytes.

    Raises OSError for absent, invalid or unreadable inputs. The caller must trust
    the starting root/current directory and any destination used for archival.
    """
    path = Path(path)
    parts = path.parts
    if not parts or '..' in parts or max_bytes < 0:
        raise OSError("invalid output path or size limit")
    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
    directory = os.open('/' if path.is_absolute() else '.', flags | os.O_DIRECTORY)
    try:
        names = parts[1:] if path.is_absolute() else parts
        if not names:
            raise OSError("output path has no file name")
        for component in names[:-1]:
            child = os.open(component, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(names[-1], flags, dir_fd=directory)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise OSError("output is not a single-link regular file")
            if not tail and info.st_size > max_bytes:
                raise OSError("output exceeds size limit")
            if tail:
                os.lseek(fd, max(0, info.st_size - max_bytes), os.SEEK_SET)
            chunks = []
            remaining = max_bytes
            while remaining:
                chunk = os.read(fd, min(65536, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            data = b''.join(chunks)
            final = os.fstat(fd)
            if (final.st_nlink != 1 or final.st_size != info.st_size
                    or final.st_mtime_ns != info.st_mtime_ns
                    or final.st_ctime_ns != info.st_ctime_ns):
                raise OSError("output changed or exceeds size limit")
            return data
        finally:
            os.close(fd)
    finally:
        os.close(directory)


def tail_text(path: Path, max_bytes: int = 4000) -> str:
    try:
        return read_regular_bytes(path, max_bytes, tail=True).decode("utf-8", "replace")
    except OSError:
        return ""


def read_small(path: Path, max_bytes: int = 1_000_000) -> str | None:
    """Read a bounded regular file, or return None if it is unavailable."""
    try:
        return read_regular_bytes(path, max_bytes).decode("utf-8", "replace")
    except OSError:
        return None
