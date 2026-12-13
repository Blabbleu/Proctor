#!/usr/bin/env python3
"""Offline, non-authoritative portable skill bundle manager."""
import argparse
import fcntl
import json
import os
from pathlib import Path, PurePosixPath
import sys
import uuid

# Resolve the package relative to this script, including when invoked elsewhere.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from proctor.portable_skills import (Conflict, FILE_LIMIT, ID, JSON_LIMIT, NAMES,
    SHA, digest, fail, read_bounded, read_json, require_dir, require_file,
    verify_bundle)


def control_root(target):
    require_dir(target)
    return target / ".proctor-skills"


def read_state(control):
    require_dir(control)
    require_dir(control / "generations")
    require_file(control / "lock")
    state, _ = read_json(control / "state.json")
    if not isinstance(state, dict) or set(state) != {"schema", "current", "previous", "manifests"} or type(state["schema"]) is not int or state["schema"] != 1:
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
    raw = (json.dumps(state, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if len(raw) > JSON_LIMIT:
        fail("oversized state")
    temporary = control / (".state-" + uuid.uuid4().hex)
    with temporary.open("xb") as stream:
        stream.write(raw)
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
                stream.write(read_bounded(src, FILE_LIMIT))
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


def status(source, target):
    # Expose only reviewed version and manifest digest; never emit paths, names,
    # error text or file contents. This does not lock or modify the store.
    result = {"status": "unverifiable", "source": None, "installed": None}
    code = 4
    try:
        manifest, raw = verify_bundle(source)
        result["source"] = {"version": manifest["version"], "manifest_sha256": digest(raw)}
        try:
            target.lstat()
        except FileNotFoundError:
            result["status"], code = "missing", 3
        else:
            require_dir(target)
            control = target / ".proctor-skills"
            try:
                control.lstat()
            except FileNotFoundError:
                result["status"], code = "missing", 3
            else:
                state = read_state(control)
                installed, _ = verify_generation(control, state, state["current"])
                pin = state["manifests"][state["current"]]
                result["installed"] = {"version": installed["version"], "manifest_sha256": pin}
                if pin == digest(raw):
                    result["status"], code = "current", 0
                else:
                    result["status"], code = "drift", 2
    except (Conflict, OSError, ValueError, RecursionError):
        pass
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return code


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
    report = sub.add_parser("status", help="report verified versions and drift without writes")
    report.add_argument("--source", type=Path, required=True)
    report.add_argument("--target", type=Path, required=True)
    back = sub.add_parser("rollback", help="swap current and previous generations")
    back.add_argument("--target", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "status":
            return status(args.source, args.target)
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
