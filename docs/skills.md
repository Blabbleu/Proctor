# Portable core skills

The checkout ships five standalone Linux Hermes-style skills: `proctor`, `proctor-swarm`, `proctor-orchestrator`, `proctor-devops`, and `proctor-strategy`. They describe public interfaces only, not local scheduling, credentials, decisions, project knowledge, approvals or trusted policy. In particular, `proctor-swarm` describes operator-driven workflow nodes, not automatic parallel execution. Skills are guidance, **not authority** to submit work, spend, approve, merge or change configuration.

`skills/manifest.json` is schema 1 and names the core bundle version, exact skill set, Linux/Python 3.11+ and `hermes-skill-md-v1` compatibility, and SHA-256 for every file inside each skill, including references. Changing a core file requires updating its hash and bundle version. Unknown file paths, unlisted files, empty extra directories, symlinks and incompatible manifests are rejected. `skills/README.md`, this document and the manager are outside the manifest. The manager checks consistency, **not provenance**: hashes are not signatures. An attacker able to replace a source manifest and files together can make them match; obtain and review the source and manager from a trusted release. The installed manifest digest is recorded separately so modifying an installed manifest and rehashing its files is detected unless the state is also modified. This is not protection from a user with write access to the whole target.

## Verify, update, rollback offline

Run these as the ordinary account that owns an existing, writable target directory, from a trusted checkout. The manager has no network or external dependencies. Replace `TARGET` with a dedicated directory; do not use a live profile without a separate backup and review.

```sh
TARGET=/path/to/your/portable-skill-store  # must already exist
python3 -B scripts/portable_skills.py verify --source skills
python3 -B scripts/portable_skills.py update --source skills --target "$TARGET"
python3 -B scripts/portable_skills.py verify --target "$TARGET"
python3 -B scripts/portable_skills.py status --source skills --target "$TARGET"
# After a second successful update, if needed:
python3 -B scripts/portable_skills.py rollback --target "$TARGET"
python3 -B scripts/portable_skills.py verify --target "$TARGET"
```

`status` verifies the source and the installed current generation, then prints one compact JSON object with keys `status`, `source`, and `installed`. Each verified bundle is represented by `version` and `manifest_sha256` (the installed value is the digest pinned in state); an unavailable or unverified bundle is `null`. Output never contains paths, file names, file contents or diagnostic details. Exit codes are **0 current** (same manifest digest), **2 drift** (both verify but manifest digests differ), **3 missing** (target or control directory absent), and **4 unverifiable** (invalid, incomplete, inaccessible, oversized or tampered source/store). Source verification precedes missing-store detection. Argument errors use argparse's exit code 2 and are not status reports. A present but incomplete control directory is unverifiable, not missing. This command does not create a store, acquire a write lock, or alter files. Filesystem access-time metadata may be updated by the operating system on reads. It compares the source only with the current generation, not rollback history, downstream copies or running agents. A concurrent update may change the pointer while status runs; run against a quiescent store for a consistent operational snapshot.

JSON files are limited to 1 MiB and individual skill files to 8 MiB. State updates are serialized and size-checked before switching the pointer; excessive history may leave an unreferenced generation, but the previous state remains readable. The source and target directory hierarchies must remain trusted against concurrent hostile modification; bounded, no-follow final-component reads do not make untrusted parent directories safe. SHA-256 pins establish consistency, not independent provenance or authenticity of a mutable state file.

The update prints the active generation's path. The target layout is:

```text
TARGET/
  .proctor-skills/state.json             # current and previous generation IDs
  .proctor-skills/generations/ID/        # five immutable managed skill trees + manifest
  local/                                 # optional, user-owned knowledge
  project/                               # optional, project-owned knowledge
```

The manager does not create or read `local/` or `project/`; put site/project learning there or elsewhere outside managed generations. It never edits them. A changed update creates a separate core generation and atomically switches the state file; old generations are retained, not deleted. An identical manifest is a no-op; changed content cannot reuse the active version. Version ordering and reuse across older history are not enforced. The immediate previous generation is the rollback destination. Rollback checks both current and previous and swaps them, so a second rollback swaps back. Older generations remain on disk but the CLI does not provide arbitrary-history selection or garbage collection. Verify reads only the current generation; rollback additionally verifies its destination.

This is a **bundle store**, not an automatic Hermes profile installer or loader. Update/rollback change the state pointer only; they do not reconfigure a running agent, refresh a copied skill, install anything into a profile, or modify existing project skills. The printed generation path identifies the selected trees for an operator to inspect and integrate using their agent's supported mechanisms without overwriting local customizations. If a consumer copies rather than reads these trees, the operator must separately arrange and verify deployment; rolling back the bundle store will not roll back those copies. No live profile integration is claimed.

Updates refuse a modified current generation; rollback refuses a modified current or destination generation. An already existing `.proctor-skills` directory without valid state is a conflict, never an invitation to adopt or overwrite it. Resolve conflicts by inspecting and preserving the files elsewhere; the tool has no force flag. A failed/interrupted operation can leave an unreferenced generation or incomplete new control directory; no cleanup is automatic. Back up and inspect before manual recovery. The lock serializes cooperating updates/rollbacks; the target/source and parent paths must be trusted against concurrent hostile modification. Atomic state replacement is not a guarantee of power-loss durability. Do not run as root or against a shared untrusted directory.

To exercise only the offline skill tests, set `TMPDIR` to a private disposable directory first. The tests remove the temporary fixtures they create:

```sh
python3 -B -m unittest discover -s tests -p test_portable_skills.py -q
```

## Optional workflow identity pin

A workflow definition may opt in to a single top-level `"skill_manifest_sha256"` value: the 64 lowercase hexadecimal SHA-256 of the **raw** trusted checkout's `skills/manifest.json`. For example, compute it with `sha256sum skills/manifest.json` after separately reviewing and verifying the public bundle. The definition accepts no skill path, source selector, or skill text. The one definition-level digest applies to every node; it is part of the workflow definition hash and therefore its existing node idempotency keys. Definitions without the field retain their previous behavior.

For pinned admission and reconciliation, Proctor verifies the checkout's public `skills/` bundle using the shared `proctor/portable_skills.py` verifier in the flat Python release payload: the exact manifest, five core trees, and every listed file including references must match. It does not read learned `local/` or `project/` material. Admission checks under the project lock and again in its SQLite insertion transaction. The digest is recorded in the durable reservation and admitted job metadata; existing sibling metadata and accounting receipts are checked before another sibling is admitted or recovered. Duplicate admission and restart reconciliation also check the persisted digest. Missing files, tampering, drift, or inconsistent evidence refuse the operation rather than admitting or charging twice. A failed interrupted admission can leave the existing durable hold requiring reconciliation once the original verified inputs are restored; do not erase the hold to bypass checks.

`proctor --json workflow status DEFINITION` and `preview DEFINITION` add a read-only `skill_identity` report. `declared_sha256` is the definition pin or `null`; `checkout` is either `null` or the adjacent verified bundle's raw `manifest_sha256` and numeric dotted `version` (at most 64 characters). `comparison` is `match`, `drift`, `unverifiable`, or `unpinned`; unpinned definitions can still report a verified checkout. For every node, `job_metadata` is `match`, `mismatch`, `not_submitted`, `unverifiable`, or `not_applicable` for an unpinned definition. Missing/invalid digest, malformed or duplicate JSON keys, invalid UTF-8, metadata over 64 KiB, and multiple matching jobs are `unverifiable`. Duplicate jobs also appear as an ambiguous node in these two read-only views, not as an eligible node; admission and reconciliation retain their existing fail-closed checks. No metadata contents, paths or verifier errors are included in this identity report. The views do not update application ledger or state data, though SQLite may use WAL shared-memory coordination and filesystem reads may update access times. They are not a transaction across the checkout, ledger and state: concurrent changes can produce a mixed snapshot.

This report is advisory only: job metadata comparison does not verify receipts, a successful admission, runtime skill use, or provenance, and it grants no authority. The checkout must still be trusted as described below. Identity results do not change scheduling or substitute for admission and recovery checks.

This is **metadata-only identity checking**, not skill installation, prompt injection, runtime loading, or proof of what a harness actually launched or used. It does not grant permission, change policy, or authenticate a release: a digest is not a signature. The operator must obtain and review a trusted checkout, its verifier, and manifest; protect their parent directories from concurrent hostile modification. The verifier must be present in the running Proctor package and the bundle must be present adjacent to that package; installations that omit either cannot use this opt-in and fail closed. The verifier is covered by the flat package `release_id` digest, but that digest is an identity measurement, not authentication or protection against a malicious package or import environment. The public CLI delegates to the same verifier; the CLI script itself is outside the release digest and must be trusted separately when invoked. There is no automatic skill provisioning, profile selection, or enforcement during a later job launch, and changing the checkout bundle makes an older pin unavailable until its exact reviewed bundle is restored.
