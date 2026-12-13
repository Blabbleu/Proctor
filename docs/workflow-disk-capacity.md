# Isolated-lab workflow disk reservations

This is an **opt-in for a trusted isolated lab**, not a host-wide disk quota or a
scheduler resource manager. Do not enable it on a shared production system.
The workflow settings accept the `workflow_disk_capacity` table with both
`enabled = true` and `isolated_lab = true`, and positive integer GiB values for
`worker_gib`, `validation_gib` and `integration_gib`. Optional `start_gib`
(default 25, minimum 25) and `floor_gib` (default 10, minimum 10) cannot be
reduced below those minima; start must be at least floor. All keys are strict.
This document does not alter any configuration.

For each new workflow job the claim is `(worker_gib + validation_gib +
integration_gib) * 2^30` bytes. Admission requires fresh STATE filesystem
unprivileged-available bytes >= start, and available bytes minus all unreleased
claims minus the new claim >= floor. The job and claim commit in one SQLite
write transaction on the shared STATE ledger. Active claims count even when
actual usage is already reflected in free space. Other writers can still
consume space between measurement and use.

A terminal status alone never releases a claim. The [release sweep](workflow-disk-release.md)
checks for an accounted, handled cancellation before launch or a verified
merge with completed execution and validation. It records a release receipt
and retains the original claim. This changes reservation accounting, not
physical free space. Investigate ambiguous work; never delete claims.

A definitive low-space refusal rolls back the job and claim and, after checking
that no job, claim or receipt survives, atomically replaces the workflow hold
with a durable advisory capacity wait in the project's existing JSON state. The
command still refuses; no job is queued and no accounting debit occurs. Waits
are deduplicated by definition hash and node, bounded to 128 per project, and
pin the canonical disk policy. At the limit, a new key is refused before
admission. Malformed waits, or changed or removed policy while waits exist,
fail closed, including before the first successful disk claim. Protect the state
file from deletion or replacement: a removed wait cannot be detected.

Workflow status/preview reports `capacity_wait` for the exact definition and
node, separately from dependency eligibility and its reason. A wait is not a
job, admission authorization, queue position, or promise of future capacity.
Use explicit workflow advance to retry once, or start a [bounded drain](workflow-drain.md)
for the pinned definition. Each cycle checks for eligible releases in that project
and retries its matching waits. No permanent scheduler is installed. Every normal
dependency and admission gate and a fresh disk measurement still apply. Successful accounting, including
crash reconciliation, clears only the matching wait; empty reconciliation
preserves it. An unknown measurement or other ambiguous failure
retains the hold and blocks admission; use explicit workflow reconciliation
against the same STATE ledger, inspect the resulting evidence, and resolve
ambiguity operationally rather than blindly retrying. Reconciliation checks
policy, claims and job ownership, and refuses orphan accounting receipts.
Before insertion, a lab admission durably pins its canonical policy in a v2
hold. Reconciliation requires the same policy and the shared STATE ledger,
even if the first admission crashed before either capacity table existed.
Legacy serial v1 holds can be reconciled without reading settings only when
neither capacity table exists; either table makes a v1 hold ambiguous and
recovery is refused. A v2 hold maliciously downgraded before any lab table
exists cannot be distinguished from a genuine serial v1 hold: protect state
from modification. Capacity ledger checks use a short consistent read snapshot
and preserve any caller-owned transaction.
Changing/removing the policy with a surviving policy/claims ledger, missing one
ledger table, inconsistent claims or wrong ledger fails closed. Preserve both
settings and ledger across restart. If both capacity tables and the opt-in are
removed, the system cannot distinguish that destruction from a lab where this
feature was never enabled; protect these records from deletion or replacement.
A same-path wholesale replacement of the database is also not independently
identifiable. Filesystem measurement and ledger durability are assumptions,
not protection against a malicious administrator or external resource use.
