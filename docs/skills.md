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
# After a second successful update, if needed:
python3 -B scripts/portable_skills.py rollback --target "$TARGET"
python3 -B scripts/portable_skills.py verify --target "$TARGET"
```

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

To exercise only the offline skill tests, set `TMPDIR` to a private disposable directory first. The tests retain their generated fixtures there for inspection; they do not clean up the test directories:

```sh
python3 -B -m unittest discover -s tests -p 'test_*skill*.py' -v
```
