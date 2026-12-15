# Offline sibling join (fixture only)

This command is a local experiment, not dispatch, validation, approval, or landing. Use only a **disposable, private, bare repository owned exclusively by the non-root caller**, populated beforehand with independently verified objects and two direct branch refs. It must not be a source repository or share storage with one. Exclusivity is a caller obligation: the lock only coordinates instances of this command; it cannot fence other processes with write access. Do not use a live repository, untrusted concurrent writer, linked repository, shallow repository, alternates, grafts, custom Git configuration, or links. There is no sandbox or provenance verification.

From this checkout (Git must support `merge-tree --write-tree`):

```sh
/usr/bin/python3 -B -m proctor.lab_join \
  --repo /absolute/private/disposable.git \
  --base "$BASE_SHA" \
  --left-ref refs/heads/left --left "$LEFT_SHA" --left-path path/to/left-file \
  --right-ref refs/heads/right --right "$RIGHT_SHA" --right-path path/to/right-file \
  --lab-ref refs/proctor/lab/example
```

Repeat each `--left-path` or `--right-path` for additional literal grants. Each must be a distinct regular file already present in the base; actual nonempty changes must stay within the corresponding grants. Granted files may not be deleted or have their Git modes changed. Input pins must be full lowercase object IDs; source refs are checked initially and atomically verified again with the lab-ref transaction. A normal default branch may be an input, but the lab ref must not be a symbolic target of bare HEAD. All three trees reject links, submodules, nonliteral paths and case aliases. Internal storage must be owner-controlled and not group- or other-writable. The command never checks out or executes repository code. Git merge conflicts fail closed. A deterministic two-parent commit is recorded only at the specified new `refs/proctor/lab/` ref; replay succeeds only if that ref is already exactly the same commit. Git may write unreachable objects on failure. The caller must ensure no other process touches the repository throughout the operation.

The JSON lists the exact base, ordered parents, tree and commit, changed paths, and checks not run, with `landing_allowed: false`. Independently run trusted checks against each exact sibling and join, establish provenance and review, and obtain separate authorization before any production action; this utility cannot confer it.

The separately constructed offline `LabSupervisor` can admit one validation-only job for a revalidated pair and recorded join. It checks the actual joined object's ordered parents and tree in that job's private mirror, and reserves a deterministic pair-run identity in the side ledger before inserting the job. The reservation binds the full sibling evidence, base, join and project policy; replay returns the same job only while pristine. An interrupted reservation, orphan activity, drift, cancellation, or replay after launch is held rather than repaired or relaunched. Publication and worker execution remain forbidden for this admission. The caller must exclude all other writers to both ledgers and Git stores throughout; this fixture is not a concurrency fence, production admission, sandbox, or landing authority.

Run fixture tests as a non-root user from this checkout, using an isolated temporary environment:

```sh
(
  umask 077
  private=$(mktemp -d "${TMPDIR:-/tmp}/proctor-lab.XXXXXXXX") || exit 1
  trap 'rmdir "$private/tmp" "$private/etc" "$private/state" "$private" 2>/dev/null || :' EXIT
  mkdir "$private/tmp" "$private/etc" "$private/state"
  env -i HOME="$private" TMPDIR="$private/tmp" \
    PROCTOR_ETC="$private/etc" PROCTOR_STATE="$private/state" \
    PATH=/usr/bin:/bin /usr/bin/python3 -B -m unittest discover \
    -s tests -p test_lab_join.py -v
)
```
