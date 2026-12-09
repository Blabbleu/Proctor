"""Read-only legacy plan inventory; never open the job ledger or invoke a CLI.

Only the public entry point's fixed, root-controlled registration path is used.
This is an inventory, not an admission or execution engine.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tomllib

_PROJECTS = Path('/etc/swe-pilot/projects')
_TRUSTED_UID = 0
_PROJECT = re.compile(r'[a-z0-9][a-z0-9-]{0,40}', re.ASCII)
_ID = re.compile(r'[a-z][a-z0-9_-]{0,31}', re.ASCII)
_MAX_FILE = 131072
_NOTICE = ('Plan-only: legacy workflow admission is unsupported; no authenticated '
           'job-to-node receipts are available. Dependencies are not enforced.')


class InvalidRegistration(ValueError):
    pass


def _open(parent, name, directory):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    if directory:
        flags |= os.O_DIRECTORY
    fd = os.open(name, flags, dir_fd=parent)
    try:
        st = os.fstat(fd)
        if (st.st_uid not in (0, _TRUSTED_UID) or st.st_mode & 0o022 or
            not (stat.S_ISDIR(st.st_mode) if directory else
                 stat.S_ISREG(st.st_mode) and st.st_nlink == 1)):
            raise InvalidRegistration('untrusted registration')
        return fd
    except BaseException:
        os.close(fd)
        raise


def _open_root(path):
    if not path.is_absolute() or '..' in path.parts:
        raise InvalidRegistration('invalid registration root')
    fd = _open(None, '/', True)
    try:
        for part in path.parts[1:]:
            child = _open(fd, part, True)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _entries(fd, limit):
    names = []
    with os.scandir(fd) as entries:
        for entry in entries:
            names.append(entry.name)
            if len(names) > limit:
                raise InvalidRegistration('registration limit exceeded')
    return sorted(names)


def _read(parent, name, limit):
    fd = _open(parent, name, False)
    try:
        if os.fstat(fd).st_size > limit:
            raise InvalidRegistration('registration too large')
        data = bytearray()
        while len(data) <= limit:
            chunk = os.read(fd, min(65536, limit + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
        if len(data) > limit:
            raise InvalidRegistration('registration too large')
        return bytes(data)
    finally:
        os.close(fd)


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise InvalidRegistration('duplicate JSON key')
        out[key] = value
    return out


def _parse(data, project, roles, ident):
    definition = json.loads(data, object_pairs_hook=_unique,
                            parse_constant=lambda _: (_ for _ in ()).throw(InvalidRegistration('invalid constant')))
    if not isinstance(definition, dict) or set(definition) != {'project', 'nodes'} or definition['project'] != project:
        raise InvalidRegistration('invalid project')
    nodes = definition['nodes']
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 32:
        raise InvalidRegistration('invalid node count')
    indexed = {}
    for node in nodes:
        if not isinstance(node, dict) or set(node) != {'id', 'role', 'title', 'goal', 'accept', 'depends_on'}:
            raise InvalidRegistration('invalid node fields')
        key, role = node['id'], node['role']
        if not isinstance(key, str) or not _ID.fullmatch(key) or key in indexed:
            raise InvalidRegistration('invalid node id')
        if not isinstance(role, str) or not _ID.fullmatch(role) or not isinstance(roles.get(role), dict):
            raise InvalidRegistration('unknown role')
        for field, low, high in (('title', 1, 120), ('goal', 15, 4000)):
            value = node[field]
            if not isinstance(value, str) or len(value) > high or len(value.strip()) < low:
                raise InvalidRegistration('invalid text')
        accept = node['accept']
        if (not isinstance(accept, list) or not 1 <= len(accept) <= 10 or
            any(not isinstance(a, str) or not a.strip() or len(a) > 1000 for a in accept) or
            sum(len(a.strip()) for a in accept) < 10):
            raise InvalidRegistration('invalid acceptance')
        deps = node['depends_on']
        if (not isinstance(deps, list) or len(deps) > 32 or
            any(not isinstance(d, str) or not _ID.fullmatch(d) for d in deps) or len(set(deps)) != len(deps)):
            raise InvalidRegistration('invalid dependencies')
        indexed[key] = node
    done, visiting = set(), set()
    def visit(key):
        if key in visiting or key not in indexed:
            raise InvalidRegistration('cycle or unknown dependency')
        if key in done:
            return
        visiting.add(key)
        for dep in indexed[key]['depends_on']:
            visit(dep)
        visiting.remove(key)
        done.add(key)
    for key in indexed:
        visit(key)
    canonical = json.dumps(definition, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
    return {'project': project, 'id': ident, 'title': ident,
            'definition_sha256': hashlib.sha256(canonical.encode('utf-8')).hexdigest(),
            'nodes': [{'id': n['id'], 'role': n['role'], 'depends_on': n['depends_on'],
                       'eligibility': 'plan-only', 'reason': _NOTICE, 'job_id': None} for n in nodes]}


def inspect_registered():
    """Return bounded inventory of root-owned registrations at the fixed path.

    Fail closed on unreadable, invalid or excessive entries; never return a
    partial inventory as if it were complete. Does not establish service identity.
    """
    items = []
    try:
        root = _open_root(_PROJECTS)
        try:
            for project in _entries(root, 128):
                if not _PROJECT.fullmatch(project):
                    continue
                pfd = _open(root, project, True)
                try:
                    try:
                        wfd = _open(pfd, 'workflows', True)
                    except FileNotFoundError:
                        continue
                    try:
                        config = tomllib.loads(_read(pfd, 'project.toml', 256000).decode('utf-8'))
                        roles = config.get('roles')
                        if config.get('id') != project or not isinstance(roles, dict):
                            raise InvalidRegistration('invalid project registration')
                        for name in _entries(wfd, 32):
                            if not name.endswith('.json') or not _ID.fullmatch(name[:-5]):
                                raise InvalidRegistration('invalid workflow filename')
                            if len(items) >= 16:
                                raise InvalidRegistration('too many workflows')
                            items.append(_parse(_read(wfd, name, _MAX_FILE), project, roles, name[:-5]))
                            if sum(len(item['nodes']) for item in items) > 128:
                                raise InvalidRegistration('too many nodes')
                    finally:
                        os.close(wfd)
                finally:
                    os.close(pfd)
        finally:
            os.close(root)
    except (OSError, ValueError, UnicodeError, RecursionError):
        return {'supported': False, 'reason': 'Legacy registration unavailable, invalid or exceeds limits.',
                'workflows': [], 'can_advance': False}
    return {'supported': True, 'mode': 'plan-only', 'reason': _NOTICE, 'workflows': items, 'can_advance': False}
