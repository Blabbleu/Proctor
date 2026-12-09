"""Recheck the immutable dependency commits against the broker-synced child base."""
import re
import subprocess


class BaseMismatch(ValueError):
    pass


def verify_base(mirror, head, project, job, meta):
    proof = meta.get('workflow_base_guard')
    if (not isinstance(proof, dict) or set(proof) != {'key', 'project', 'base_branch', 'candidates'}
            or proof['key'] != job['idem_key'] or proof['project'] != job['project']
            or proof['project'] != project['id'] or proof['base_branch'] != project['base_branch']
            or meta.get('origin') != 'orchestrator'):
        raise BaseMismatch('workflow base evidence missing or target changed')
    candidates = proof['candidates']
    oid = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})')
    if (not isinstance(head, str) or not oid.fullmatch(head) or not isinstance(candidates, list)
            or len(candidates) > 31 or any(not isinstance(c, str) or not oid.fullmatch(c) for c in candidates)):
        raise BaseMismatch('invalid workflow base evidence')
    for candidate in candidates:
        try:
            rc = subprocess.run(['git', '--no-replace-objects', '-C', str(mirror), 'merge-base', '--is-ancestor', candidate, head],
                                env={'PATH': '/usr/bin:/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null'},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20).returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise BaseMismatch('cannot verify workflow base ancestry') from exc
        if rc:
            raise BaseMismatch('synced base does not contain every workflow dependency')