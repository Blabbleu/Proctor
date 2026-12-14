"""Shared offline verification for the public portable skill bundle."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys

NAMES = {"proctor", "proctor-swarm", "proctor-orchestrator", "proctor-devops", "proctor-strategy"}
ID = re.compile(r"[0-9a-f]{32}\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")
JSON_LIMIT = 1024 * 1024
FILE_LIMIT = 8 * 1024 * 1024
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")


class Conflict(Exception):
    pass


def fail(message):
    raise Conflict(message)


def object_no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail("duplicate JSON key: " + key)
        result[key] = value
    return result


def read_bounded(path, limit):
    # Never follow the final component or block on a substituted FIFO.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            fail("invalid or oversized file")
        raw = stream.read(limit + 1)
        if len(raw) > limit:
            fail("oversized file")
        return raw


def read_json(path):
    raw = read_bounded(path, JSON_LIMIT)
    try:
        result = json.loads(raw, object_pairs_hook=object_no_duplicates)
    except (ValueError, UnicodeDecodeError) as exc:
        fail("invalid JSON in %s: %s" % (path, exc))
    return result, raw


def require_dir(path):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        fail("missing directory: " + str(path))
    if not stat.S_ISDIR(mode):
        fail("not a real directory: " + str(path))


def require_file(path):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        fail("missing file: " + str(path))
    if not stat.S_ISREG(mode):
        fail("not a regular file: " + str(path))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def files_in(path, prefix):
    require_dir(path)
    result = set()
    with os.scandir(path) as entries:
        for entry in entries:
            rel = prefix + "/" + entry.name
            if entry.is_symlink():
                fail("symlink in skill tree: " + rel)
            if entry.is_dir(follow_symlinks=False):
                nested = files_in(Path(entry.path), rel)
                if not nested:
                    fail("untracked empty directory: " + rel)
                result.update(nested)
            elif entry.is_file(follow_symlinks=False):
                result.add(rel)
            else:
                fail("non-regular entry in skill tree: " + rel)
    return result


def verify_bundle(root, expected_manifest=None, installed=False):
    require_dir(root)
    manifest, raw = read_json(root / "manifest.json")
    if expected_manifest is not None and digest(raw) != expected_manifest:
        fail("installed manifest differs from recorded manifest")
    if not isinstance(manifest, dict) or set(manifest) != {"schema", "version", "compatibility", "skills", "files"}:
        fail("unsupported manifest fields")
    compat = manifest["compatibility"]
    if (type(manifest["schema"]) is not int or manifest["schema"] != 1 or
        not isinstance(manifest["version"], str) or not VERSION.fullmatch(manifest["version"]) or
        not isinstance(compat, dict) or type(compat.get("manifest_schema")) is not int or
        compat != {"manifest_schema": 1, "skill_format": "hermes-skill-md-v1", "minimum_python": "3.11", "platforms": ["linux"]} or
        sys.version_info < (3, 11) or not sys.platform.startswith("linux")):
        fail("incompatible manifest or runtime")
    skills = manifest["skills"]
    if not isinstance(skills, list) or any(not isinstance(x, str) for x in skills) or len(skills) != len(NAMES) or set(skills) != NAMES:
        fail("unexpected skill set")
    files = manifest["files"]
    if not isinstance(files, dict) or not files:
        fail("manifest file list missing")
    for name, value in files.items():
        if not isinstance(name, str) or not isinstance(value, str) or not SHA.fullmatch(value):
            fail("invalid file entry")
        p = PurePosixPath(name)
        if p.is_absolute() or str(p) != name or len(p.parts) < 2 or p.parts[0] not in NAMES or any(part in (".", "..") for part in p.parts):
            fail("unsafe manifest path: " + name)
    actual = set()
    for name in NAMES:
        if name + "/SKILL.md" not in files:
            fail("missing SKILL.md for " + name)
        actual.update(files_in(root / name, name))
    if set(files) != actual:
        fail("file list differs from skill tree (missing or untracked files)")
    if installed:
        allowed = NAMES | {"manifest.json"}
        if {p.name for p in root.iterdir()} != allowed:
            fail("untracked installed generation entry")
    for name, value in files.items():
        p = root.joinpath(*PurePosixPath(name).parts)
        require_file(p)
        if digest(read_bounded(p, FILE_LIMIT)) != value:
            fail("hash mismatch: " + name)
    return manifest, raw
