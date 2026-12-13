"""A runtime identifies its code, never the projects it may serve."""
import hashlib
import json
from pathlib import Path


def fingerprint(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(data).hexdigest()


def release_id(package):
    """Digest of the complete flat Python payload, independent of location."""
    return fingerprint({p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in sorted(Path(package).glob("*.py"))})


def record_attempt(conn, job_id, attempt, release, project, settings):
    # In the same transaction as the durable launch claim. No secrets or paths
    # from policies are stored, and older binaries already understand events.
    from . import db
    db.event(conn, job_id, "runtime", f"{attempt} on release {release[:12]}",
             attempt=attempt, release_sha256=release,
             policy_sha256=fingerprint([project, settings]))
