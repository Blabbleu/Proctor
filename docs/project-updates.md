# Update one runtime, keep every project

A project belongs to an **instance**, not to a Proctor release. Register it once. The repository, project IDs, effective checks, routing, budgets, orchestrator files, approval decisions, job history, artifacts and Git refs live outside the Python package. The existing CLI, service paths and ledger stay put. No worktree or project needs an updater of its own.

## Compatibility at a glance

| Situation | Path |
| --- | --- |
| Initial installation of the guarded CLI on an older runtime | Coordinated **offline** setup, separately reviewed; the online updater cannot bootstrap itself. |
| Compatible, guarded releases in the same installation layout | Supported Python-only update after the policy, ledger, idle, storage and service checks pass. |
| Different layout, ledger format, policy defaults or incompatible capabilities | Separate reviewed migration; no updater flag converts these. |
| Busy work, insufficient storage or unresolved compatibility evidence | Temporary hold or refusal; preserve state and resolve the cause before a new decision. |

## What changes when

1. A trusted operator selects a tested, compatible release for the instance. There is **no automatic pull from a branch** and no new permission for a planner or worker.
2. The updater compares both policy readers on every registration. It refuses an unknown ledger, another installation layout or a changed effective policy. It reports changed field names, not values. Treat a default change as a migration, not an invisible upgrade.
3. Active jobs, queued work, requests and unaccounted launches hold the switch. `--wait` lets ordinary work finish on its original release; it never kills or replays a task. If the queue stays busy, the updater exits 75 without a cutover. Schedule a quiet window on continuously busy systems.
4. At idle the operator tool holds the project locks, fences the CLI and ledger admissions, verifies a WAL-aware snapshot and the registry/planner archive, stops both consumers and exchanges the Python package in one Linux rename operation. A short service interruption is expected. A client receiving maintenance exit 75 should retry with the same idempotency key; check the ledger first. Unchanged scheduled callers use the same launcher after restart.
5. Health, service identity, Docker inventory, ledger rows and project settings must still agree before admissions reopen. The next job uses the updated code. `proctor --json version` identifies the on-disk Python package, not daemon readiness. The supervisor records the release and effective policy hashes in a `runtime` event with the durable launch claim. Old jobs are not rewritten.

## One-time setup for existing installations

Check `admission_guard.installed` and `admission_guard.candidate` in the report. Both must be true for an online switch, even when the ledger is empty. The small `cli.py` entry point takes a shared lock on the stable parent directory and rejects an old package generation. `commands.py` contains the actual CLI features and can change between releases. The updater takes the exclusive side of the lock, including for projects without a planner directory. Changes to the guard itself need separate review. Do not call the command implementation directly.

If the current CLI predates this protocol, use the **reviewed source tree** to build a copy, not to alter the running installation:

```sh
/usr/bin/python3 -IB scripts/prepare_guarded_cli.py /opt/swe-pilot/swe_pilot ./first-release --from-id "$CURRENT_SHA256"
```

The output is private and **not installed**. It keeps the old command implementations and all other runtime modules. Review and test the copy and stage it in a trusted location readable by the service. The first installation requires one coordinated offline maintenance window: exclude every CLI and scheduler producer, drain jobs, stop both services, verify old clients are gone, preserve backups, then install the guarded package via the site's reviewed offline procedure. Verify service identities, ledger, policy and CLI behavior before reopening. Never use the online updater to bootstrap itself. No project needs to be registered again. This CLI-only setup does not backport new supervisor features.

The online path supports standard package metadata only: administrator ownership, directory mode `0755`, module mode `0644`, and no ACLs or extended attributes. It refuses other layouts rather than widening access. Bytecode caches stay with their old directory. Store releases outside the project registry and keep the original installation path stable.

## Optional workflow ledger structures

The planner recognizes exact versioned accounting-receipt, disk-capacity and release table sets, including empty sets; release tables require both accounting and capacity tables. Compact release receipts require `workflow-release-v2`; experimental v1 declarations are rejected even with empty tables, and v1 evidence is not accepted or automatically migrated. Both packages must declare the **same complete optional capability set**, even when tables do not yet exist: later writers may create them before reversal. `ledger_support.py` may contain only an optional docstring and one literal tuple assignment. Declarations are part of reviewed, digest-pinned packages, not proof that unreviewed code is trustworthy. Additional, partial, changed or unknown structures are refused. Identifiable workflow jobs without matching receipts hold the switch; duplicate JSON keys are rejected.

Within the read transaction, release validation checks retained evidence against ledger facts; accounting receipts must match planner history. For active capacity configuration or capacity tables, both packages' `disk_capacity.py` and `capacity_release.py` must match the trusted updater's copies byte for byte; changes require a separately reviewed updater. The pinned disk policy must match the effective capacity policy. Unreleased claims remain busy, a policy-only row is rejected, and tampering or policy drift blocks switching. An exact empty capacity table pair is eligible only with capacity configured and no jobs or release table; its first reservation initializes the policy. Do not delete claims, evidence or policy to bypass a hold. These checks do not replace the admission, writer, service and runner fences.

A declaration-free baseline is recognized only for an identical-package no-op with no optional tables. It cannot safely switch online to a declared or different undeclared package, even on an empty ledger. To migrate, first review the old runtime's actual readers and writers and the new declaration, then use the separately coordinated offline bootstrap procedure above; preserve the ledger and test forward and reverse compatibility before reopening admissions.

No database downgrade or snapshot restoration occurs on reversal. Reverse only to a package that declares support for every structure currently present, after draining and preserving all subsequent writes. A release lacking declarations needs a separately reviewed offline compatibility migration, not a flag to override the check.

### Pinned workflow skill bundles

The updater reads persisted `workflow_skill_manifest_sha256` values from ledger job metadata in the same read transaction as receipt inspection. When any pins exist, both installed and proposed packages must contain the updater's exact `skill_pin.py` and `portable_skills.py`, and the trusted updater verifies the public bundle at `skills/` beside the **live package slot**. The SHA-256 of the verified manifest bytes must equal every unresolved pin. Only a revalidated v2 disk release (proved prelaunch cancellation or verified merge) moves a job into `historical_pins`; a terminal label alone is insufficient. Historical pins remain intact but need not match the current version. A valid live bundle is still required, and its digest must remain unchanged through reopening. Jobs without release evidence, including older serial jobs, still require their original version; conflicting unresolved pins require offline reconciliation. Missing, invalid or drifted bundles, changed verifier implementations, and incompatible pins defer the switch; malformed pin metadata is rejected. The plan reports the pins and verification result in `skill_bundle`. No pins means no bundle requirement, including for legacy flat Python packages. Runtime release digests identify Python payloads and are never skill identities.

The candidate's adjacent bundle is not installed or used: package exchange replaces only the flat Python directory. The same live-slot bundle is needed for reversal, even when the saved previous package is elsewhere. Install or restore an independently reviewed matching public bundle before retrying; do not alter ledger history to bypass this check. Verification is repeated during fenced preflight and immediately before exchange and reopening admission, but does not lock the bundle against independent writers. Protect the live slot and its parent from untrusted or concurrent modification throughout the operation and runtime. The verifier establishes byte identity, not trust, workflow-definition provenance, or compatibility of arbitrary reviewed code.

## Operator procedure

This is a same-layout **Python-only** upgrade for dedicated Linux/systemd hosts. It is not a bootstrap installer, a hot reload, a cross-namespace conversion or a database migration. The runner image, helper scripts, units, model credentials, API protocol, planner format and firewall must already be compatible and remain unchanged. A change in one of these needs its own reviewed release procedure. Do not substitute a public `proctor/` tree for a `swe_pilot/` installation. Use a release built for the installed namespace, including its existing CLI flags, quota refresh, review policy and runner paths. A bare source checkout is not a trust anchor.

Keep the operator tool outside the runtime being replaced. Install the reviewed `scripts/update_runtime.py` and complete trusted `proctor` Python package with that relative layout in a separate, administrator-owned directory; receipt verification uses the workflow recovery and its dependencies. Use the system Python in isolated mode. Stage the complete flat Python package in a separate, root-owned, service-readable directory. Use immutable build inputs; never execute a candidate from a worker-owned path. `digest` identifies bytes, **not their trustworthiness**. Verify both digests against the approved builds and inspect the exact diff. Rehearse forward and reverse with a disposable worker and production-compatible fixtures first. `plan` executes the trusted candidate configuration reader under the service identity without supplementary groups; do not use this as a sandbox for untrusted code.

```sh
cd /usr/local/lib/proctor-update
update() { /usr/bin/python3 -IB scripts/update_runtime.py "$@"; }
update digest /opt/proctor/proctor
update digest /opt/releases/approved/proctor
update plan /opt/releases/approved/proctor --instance proctor --to-id "$REVIEWED_SHA256"
update check /opt/releases/approved/proctor --instance proctor --to-id "$REVIEWED_SHA256"
update apply /opt/releases/approved/proctor --instance proctor \
  --from-id "$CURRENT_SHA256" --to-id "$REVIEWED_SHA256" --wait 900
```

For an existing legacy service use `--instance swe-pilot` and an approved package directory named `swe_pilot`. `plan` reports compatibility, not readiness: `apply` repeats the checks with actual unit PIDs, locks and Docker. Use exactly one administrator, stop unrelated direct writers, and exclude other deployments, host maintenance and independent Docker controllers during the window. Do not start a second service or change scheduler targets. Verify the receipt, current PIDs, CLI doctor, registrations and the next ordinary run. Running the same update again returns `current` without a restart.

### Storage preflight

For a compatible upgrade, `plan` includes a read-only `storage` estimate; it does not create the backup or staging directory. `check` and `apply` return status `deferred` and exit 75 when available capacity is insufficient or cannot be measured. The same gate runs before staging, again after staging and before the CLI fence, and after backup before the ledger fence and service stop. If space falls during backup, the updater restores the CLI before returning; inspect the receipt and actual fences before retrying. An interruption, filesystem error or inability to write the receipt still requires the incident procedure below. No flag overrides this gate.

The report groups destinations by filesystem ID; if any ID is unavailable, it conservatively combines all destinations against the smallest reported free capacity. The destinations are package staging beside the installed package, the SQLite ledger/WAL directory, and `/var/backups`. Shared free space is counted once and all costs on that device are added. It budgets the staged Python files, a SQLite snapshot bounded by current database plus WAL sizes, the registry/planner tar (logical file sizes, metadata and xattrs), another snapshot-sized recovery copy on the backup filesystem, WAL growth and local recovery capacity on the ledger filesystem, plus receipt overhead. Each filesystem must additionally have at least the larger of 64 MiB or 25% of its estimated need, and spare inodes (at least 128 or 25% of estimated need). The second check excludes the already-written stage; the post-backup check excludes the already-written snapshot and archive. Unsupported archive entries, unreadable sizes and unavailable filesystem statistics defer instead of guessing. The estimate is deliberately conservative, not a reservation or a guarantee against concurrent growth, filesystem errors, quotas, compression/CoW behavior or abrupt power loss. Normal SQLite WAL shared-memory coordination can update the `-shm` file during the read-only ledger inspection; the plan does not write application data.

Before retrying, investigate the reported filesystem and inode headroom, including any per-user/project quotas and other workloads not represented by `statvfs`; arrange additional capacity or an approved quiet window. Do not delete old backups, evidence, WAL files or jobs merely to pass the gate. The free-space figures are point-in-time values, and the host operator must account for quotas and growth that `statvfs` cannot reliably expose. A storage pass is not a recovery test or permission to restore a stale ledger.

## Format compatibility

Old project files need no changes. A top-level integer `schema_version = 1` is equivalent to leaving it out. Do not start writing the key while older readers still need access. The existing legacy runtime retains its own held-review behavior. For a separately migrated public instance only, `PROCTOR_LEGACY_HOLD_RECHECK=1` opts planner invocations into the legacy interval (24 hours by default; zero disables). Keep the setting consistent across scheduled and manual planner invocations. This is not a conversion of a legacy installation.

## Failure and reversal

Before a stop, ordinary failures restore admissions. After the stop, treat a `hold` receipt or any interruption as a maintenance incident. Check `/var/backups/update-*/receipt.json`, process generations, package digests, temporary CLI, `proctor_updating_*` triggers and runner identities before touching anything. The CLI and DB fences are separate; a kill or power loss can leave only one installed. Do not remove them just to get a green status. Under exclusive control, preserve the current ledger, reconcile all outstanding work and complete the verified release or recover the last compatible binaries before reopening. Do not automatically roll back on a failed health check.

The restricted backup directory normally contains `/var/backups/update-*/receipt.json`, `/var/backups/update-*/ledger.sqlite` and `/var/backups/update-*/policies.tar`. The receipt's `previous` points to the separate release location beside the installed package, **not** inside the backup directory. Early failures can leave a directory, staged files, an incomplete snapshot or archive, or no receipt; the presence of any one artifact does not prove backup or switch completion.

If stopping began but did not finish, do not assume either service is stopped, either fence is installed, or the exchange occurred. Preserve the evidence and establish actual service, package, CLI and ledger-fence state under exclusive control. Decide whether to complete the verified release or recover compatible binaries only after reconciling outstanding work and obtaining the appropriate review; keep admissions closed until the chosen path is verified. A receipt alone is not authority to restore or reopen.

Verify retained artifacts using a trusted offline copy: check the receipt and release digests, SQLite integrity and foreign keys, and archive contents against trusted source evidence. Verify ownership, group, mode, setgid, group-write permissions, ACLs and extended attributes on the copy and its extracted files; default tar extraction or umask can drop setgid or group write. A byte match alone does not prove usable permissions. Keep the originals unchanged; this verification is not a restoration procedure.

For a healthy release, the receipt's `previous` directory is a candidate for a new **reverse** plan, not permission to downgrade. Rehearse the old binaries against all post-update writes, check the old reader can still handle them, then use the same plan/apply procedure with reversed digests. **Never restore a pre-update database over the current ledger or newer history.** The restricted backup contains the ledger, registry and planner files; it is not a backup of repositories, external approval stores or the whole host. Retain those separately.
