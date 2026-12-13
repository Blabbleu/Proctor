#!/usr/bin/env python3
"""Offline, non-authoritative portable skill bundle manager."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import uuid

NAMES = {"proctor", "proctor-swarm", "proctor-orchestrator", "proctor-devops", "proctor-strategy"}
ID = re.compile(r"[0-9a-f]{32}\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")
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


def read_json(path):
    require_file(path)
    raw = path.read_bytes()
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
    for entry in os.scandir(path):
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
        if digest(p.read_bytes()) != value:
            fail("hash mismatch: " + name)
    return manifest, raw


def control_root(target):
    require_dir(target)
    return target / ".proctor-skills"


def read_state(control):
    require_dir(control)
    require_dir(control / "generations")
    require_file(control / "lock")
    state, _ = read_json(control / "state.json")
    if not isinstance(state, dict) or set(state) != {"schema", "current", "previous", "manifests"} or state["schema"] != 1:
        fail("invalid state")
    current, previous, manifests = state["current"], state["previous"], state["manifests"]
    if (not isinstance(current, str) or not ID.fullmatch(current) or
        (previous is not None and (not isinstance(previous, str) or not ID.fullmatch(previous) or previous == current)) or
        not isinstance(manifests, dict)):
        fail("invalid generation identifiers")
    for key, value in manifests.items():
        if not isinstance(key, str) or not ID.fullmatch(key) or not isinstance(value, str) or not SHA.fullmatch(value):
            fail("invalid manifest digest record")
    if current not in manifests or (previous is not None and previous not in manifests):
        fail("missing manifest digest record")
    return state


def verify_generation(control, state, generation):
    return verify_bundle(control / "generations" / generation, state["manifests"][generation], installed=True)


def write_state(control, state):
    temporary = control / (".state-" + uuid.uuid4().hex)
    with temporary.open("x", encoding="utf-8") as stream:
        json.dump(state, stream, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, control / "state.json")


def initialize(control):
    # Exclusive creation refuses any existing control directory, even an empty one.
    control.mkdir(mode=0o700)
    (control / "generations").mkdir(mode=0o700)
    with (control / "lock").open("x"):
        pass


def locked(control):
    require_dir(control)
    require_file(control / "lock")
    fd = os.open(control / "lock", os.O_RDWR | os.O_NOFOLLOW)
    stream = os.fdopen(fd, "r+")
    fcntl.flock(stream, fcntl.LOCK_EX)
    return stream


def update(source, target):
    manifest, raw = verify_bundle(source)
    control = control_root(target)
    try:
        control.lstat()
    except FileNotFoundError:
        initialize(control)
        fresh = True
    else:
        fresh = False
    with locked(control):
        if fresh:
            state = {"schema": 1, "current": None, "previous": None, "manifests": {}}
        else:
            state = read_state(control)
            current_manifest, _ = verify_generation(control, state, state["current"])
            if state["manifests"][state["current"]] == digest(raw):
                print("core unchanged; active: %s" % (control / "generations" / state["current"]))
                return
            if current_manifest["version"] == manifest["version"]:
                fail("changed bundle reuses the active version")
        gen = uuid.uuid4().hex
        dest = control / "generations" / gen
        dest.mkdir(mode=0o700)
        for name in manifest["files"]:
            src = source.joinpath(*PurePosixPath(name).parts)
            out = dest.joinpath(*PurePosixPath(name).parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            # Exclusive create and re-verification protect against stale copies.
            with out.open("xb") as stream:
                stream.write(src.read_bytes())
        (dest / "manifest.json").write_bytes(raw)
        verify_bundle(dest, digest(raw), installed=True)
        state["manifests"][gen] = digest(raw)
        state["previous"] = state["current"]
        state["current"] = gen
        write_state(control, state)
    print("updated core to %s (%s); active: %s" % (manifest["version"], gen, dest))


def rollback(target):
    control = control_root(target)
    with locked(control):
        state = read_state(control)
        if state["previous"] is None:
            fail("no previous generation")
        verify_generation(control, state, state["current"])
        verify_generation(control, state, state["previous"])
        state["current"], state["previous"] = state["previous"], state["current"]
        write_state(control, state)
    print("rolled back; active: %s" % (control / "generations" / state["current"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify", help="verify a source bundle or installed current generation")
    select = verify.add_mutually_exclusive_group(required=True)
    select.add_argument("--source", type=Path)
    select.add_argument("--target", type=Path)
    install = sub.add_parser("update", help="install or update core, retaining previous generation")
    install.add_argument("--source", type=Path, required=True)
    install.add_argument("--target", type=Path, required=True)
    back = sub.add_parser("rollback", help="swap current and previous generations")
    back.add_argument("--target", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "verify":
            if args.source:
                manifest, _ = verify_bundle(args.source)
                print("verified source core " + manifest["version"])
            else:
                control = control_root(args.target)
                state = read_state(control)
                verify_generation(control, state, state["current"])
                print("verified active core: %s" % (control / "generations" / state["current"]))
        elif args.command == "update":
            update(args.source, args.target)
        else:
            rollback(args.target)
    except (Conflict, OSError, ValueError) as exc:
        print("portable-skills: " + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
