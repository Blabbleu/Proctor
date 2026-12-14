# Model-pair preflight (experimental, non-launching)

This Python API provides evidence and an offline lab quota reservation for a trusted coordinator, not an authorization service, signature, job queue reservation, provider-side quota reservation, or launcher. No untrusted caller may choose or replace the independently approved binding. The coordinator is responsible for authenticating approval, preserving it across reconstruction, unique/single-use nonce and run ID, its clock and ledger selection, protecting controller state and files, and all later admission and execution gates.

## Interface

```python
a = PairAuthority(definition, project_id, base, (first_node_id, second_node_id),
                  run_id=run_id, nonce=nonce, issued_at=issued, expires_at=expires)
proposal = a.proposal_digest()  # proposal for independent review; grants nothing
# Obtain and retain independent approval of exactly this digest, elsewhere.
a.verify_prequeue(conn, now=now, approved_binding_sha256=approved_digest)
# Once jobs have been queued by a future trusted coordinator:
a.verify_queued(conn, now=now, approved_binding_sha256=approved_digest,
                jobs=(first_job_id, second_job_id), state=planner_state)
reservation = a.reserve_queued(conn, approved_binding_sha256=approved_digest,
                               jobs=(first_job_id, second_job_id),
                               state=planner_state, now=now)
```

Verification returns the binding only on success and otherwise raises. The approved digest must be exactly 64 lowercase hex characters and match the calculated proposal. The proposal digest alone does not prove independent approval or single-use; do not set the approved digest from a fresh proposal and call that approval. A controller may reconstruct `PairAuthority` from its trusted inputs; changed effective project, settings, source identity, briefs, or other bound inputs change the digest or fail policy checks, so an old approval cannot authorize them. `run_id` must match `[A-Za-z0-9][A-Za-z0-9._-]{0,127}`; nonce is 1–256 printable non-space ASCII characters. Times are finite Unix seconds and the current time must be in `[issued_at, expires_at)`.

The version-3 digest is SHA-256 over compact, sorted, ASCII JSON containing the complete validated definition, effective project and one settings snapshot, source and Git common-directory path/device/inode identity, exact base, ordered node IDs and roles, role brief SHA-256 values, run ID, nonce and approval window. It separately binds the ordered price-rule keys because `common.price_for` uses first-match glob precedence; sorted JSON alone loses that order. The cached pin and the settings comparison around project loading preserve the same order. **Version-2 approvals are invalid:** obtain fresh independent approval of a version-3 proposal; do not reuse or silently migrate old digests. The existing skill-bundle verifier checks the exact required workflow manifest digest. Project and settings are loaded twice around project parsing to reject observed changes; one snapshot is used in the binding. Briefs are bounded to 64,000 bytes and opened without following symlinks in any path component.

Each verification rebuilds the complete binding from the live authority inputs and freshly read environment and compares its digest to the independently approved digest. It also checks the internal cached pins; changing a cached pin together with the underlying data cannot authorize drift.

Both checks revalidate the loaded project, workflow, pinned source and Git HEAD/branch, public skill bundle, selected briefs, and the literal disjoint scopes in the base commit. They require an enabled project and orchestrator, codex-only harness, `gpt-6.1-terra` on both distinct-role roots, no fallback, no data copy/mount/lock, isolated disk-capacity policy, and no local/remote publication or orchestrator push/merge. They reject outstanding requests, tokens, attempts, detached launches, cancellations and job claims conservatively, including unrelated projects. Prequeue additionally requires no nonterminal jobs or disk claims anywhere in the ledger.

Queued verification requires `sqlite3.Row` rows, two distinct job IDs in node order, a caller-held planner lock and an existing **BEGIN IMMEDIATE** transaction on the intended shared ledger. `conn.in_transaction` cannot prove the transaction is IMMEDIATE or that the planner lock is held; both are trusted caller preconditions. The function checks exactly two nonterminal untouched queued jobs, exact idempotency keys, project/model/harness, cancellation and lifecycle absence, workflow accounting receipts, skill identity and matching fresh planner debits through the existing verifier, and exact disk claims through `disk_capacity.verify_job`. For a new run, each finite job creation timestamp and receipt timestamp must be at or after issuance and at or before `now` (which is strictly before expiry); receipt freshness is also limited to 48 hours. This rejects retroactive approval of pre-existing jobs and receipts. NULL or invalid token revocation flags and ambiguous cancellation flags fail closed. It does not create or repair evidence. Capacity verification requires the actual configured state ledger and durable SQLite settings.

Queued checks also require distinct receipt nonces and finite, non-boolean numeric debit timestamps. They reject prior usage, retries, finished or candidate state, image and other lifecycle evidence using the same untouched-job check as the quota ledger. A genuine workflow hold/debit may precede job creation; the verifier does not impose an ordering between those two timestamps.

Each root must have exactly the six genuine submission metadata fields: `origin`, `role`, `workflow_reservation`, `workflow_lane`, `workflow_skill_manifest_sha256`, and `workflow_base_guard`. The receipt verifier checks the first five against the pinned workflow and receipt. The base guard must have exactly `key`, `project`, `base_branch`, and `candidates`, matching the workflow node key, project and configured base branch, with an empty candidate list for a dependency-free root. Missing or changed base guards raise `workflow_base.BaseMismatch`. Strict duplicate-free JSON, including nested objects, is required; lifecycle markers and unknown metadata are rejected even when falsy. These checks apply both before and after reservation and on replay.


## Atomic offline quota coordination

`reserve_queued` is only for an exclusively owned, disposable offline lab ledger, never a broker or production ledger. Under the caller-held planner lock and existing `BEGIN IMMEDIATE`, it opens one enclosing savepoint, verifies the approved queued pair, revalidates the environment to obtain its exact bound settings, calls `pair_quota.reserve_pair` using the run ID stored in the approved binding, and verifies the pair and its policy again before release. It does not accept caller-selected settings or a run ID. On any exception it rolls back and releases its savepoint while preserving earlier caller transaction work; it does not commit. The caller decides whether to commit the enclosing transaction. The trusted `now` is reused throughout the call; the caller must supply an appropriate clock and recheck before any later action. The caller must also fence concurrent filesystem/configuration writers: rollback cannot undo their changes and no SQLite transaction locks those files.

On success it returns the quota reservation dictionary documented in `docs/pair-quota.md`. Identical replay returns the existing record after both gates are checked again. The quota gate conservatively accounts for two full task ceilings and requires fresh synthetic lab quota evidence; it is not a real provider hold, proof of billing status, or permission to launch. Its durable `pair_quota_reservations` table is deliberately incompatible with the production ledger-contract inspection. Refer to `docs/pair-quota.md` for the complete constraints and limitations.

Every reservation, including a replay, must have been created no earlier than issuance, each job creation, and each debit. All independent bounds are checked; a replay cannot be backdated to before either side of the workflow. The quota-only API lacks approval and receipt context, so this chronological binding is enforced by `reserve_queued`, not `reserve_pair` alone.

## Boundaries and evidence

The application checkout and its ancestors, registry, Git repository, skill bundle, planner state, SQLite ledger, approval store and coordinator are trusted and must not be writable by adversaries during these reads and the later atomic admission. Git HEAD checking is not proof of a clean worktree, verified Python code checkout, sandbox isolation, or immunity to concurrent filesystem changes. A prequeue success is a point-in-time observation, not an exclusion lock. One-time approval consumption, final synchronized rechecks and dispatch remain coordinator responsibilities. Neither a successful verification nor a quota reservation permits a launch on its own.

Tests use real temporary Git, project configuration and SQLite, but queued jobs, disk claims and accounting receipts are **synthetic fixture records**, not real submitted jobs or proof of a live workflow. No provider, process launch or production data is exercised.
