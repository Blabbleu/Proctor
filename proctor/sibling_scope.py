"""Narrow, read-only scope evidence; never an authorization to dispatch.

The caller must independently establish trusted roles, run identity, accounting,
base immutability, runner isolation, and lifecycle safety.
"""
import re
import subprocess


class ScopeError(ValueError):
    pass


def prove_literal_scopes(repo, base, project, left_role, right_role):
    """Prove distinct literal existing regular files in an exact Git commit."""
    try:
        left = project['roles'][left_role]['paths']
        right = project['roles'][right_role]['paths']
        if not isinstance(left, list) or not isinstance(right, list) or not left or not right:
            raise ScopeError('role paths must be nonempty lists')
        if project['roles_common']['shared_paths']:
            raise ScopeError('shared role paths are not supported')
        if not isinstance(base, str) or not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', base):
            raise ScopeError('base must be an exact commit object id')
        env = {'PATH': '/usr/bin:/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null'}
        command = ['git', '--no-replace-objects', '-C', str(repo)]
        commit = subprocess.run(command + ['rev-parse', '--verify', base + '^{commit}'], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20, check=True).stdout.decode('ascii').strip()
        if commit != base:
            raise ScopeError('base does not identify a commit exactly')
        tree = subprocess.run(command + ['ls-tree', '-r', '-z', '--full-tree', base], env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20, check=True).stdout
        blobs = {}
        for entry in tree.split(b'\0'):
            if entry:
                header, name = entry.split(b'\t', 1)
                blobs[name.decode('utf-8')] = header.split()[0]
        paths = left + right
        for path in paths:
            if (not isinstance(path, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*', path)
                    or any(part in ('.', '..') or part.lower() == '.git' for part in path.split('/'))):
                raise ScopeError('scope must be literal normalized paths')
            if blobs.get(path) not in (b'100644', b'100755'):
                raise ScopeError('scope is not an existing regular Git file')
        for claimed in paths:
            parts = claimed.split('/')
            for name in blobs:
                candidate = name.split('/')
                for i in range(1, min(len(parts), len(candidate)) + 1):
                    a, b = '/'.join(parts[:i]), '/'.join(candidate[:i])
                    if a.casefold() == b.casefold() and a != b:
                        raise ScopeError('case alias in base tree')
        if len({p.casefold() for p in paths}) != len(paths):
            raise ScopeError('overlapping paths')
        return tuple(left), tuple(right)
    except ScopeError:
        raise
    except (KeyError, TypeError, ValueError, OSError, UnicodeError, subprocess.SubprocessError) as exc:
        raise ScopeError('scope evidence unavailable') from exc
