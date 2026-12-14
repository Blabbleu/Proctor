# Disposable offline pair quota ledger

`proctor.pair_quota.reserve_pair(conn, *, run_id, binding_sha256, jobs, settings, now)` reserves two full per-task dollar ceilings in one caller-owned SQLite transaction. It returns `{'run_id': str, 'binding_sha256': str, 'jobs': (str, str), 'task_usd': str, 'created_at': float}`. Rejections raise `PairQuotaError`; SQLite errors starting the caller's transaction can propagate. The function never commits. It uses a savepoint to undo its own partial changes without undoing earlier caller work.

## Boundary and caller obligations

This is **only** for a disposable, offline standalone lab ledger, exclusively owned by a trusted controller. It is not launch authorization or a broker integration. Never connect it to a broker or upgrade it into a production ledger: its new table intentionally makes the production `ledger_contract` schema inspection reject the ledger. The caller must fence all other activity, own `BEGIN IMMEDIATE` before calling, commit on success or roll back on failure, and obtain `binding_sha256` from trusted PairAuthority evidence. Python's SQLite API only exposes `in_transaction`; it cannot distinguish deferred `BEGIN` from `BEGIN IMMEDIATE`. Controller ownership and transaction mode are therefore preconditions, not proven by the function. SQLite writer contention must be handled as failure. No network, providers, credentials, or Docker are used.

The controller must keep the project registry and settings trustworthy and stable. Each job's registered project is loaded with `common.load_project`, and `common.model_allowed` checks approval and actual `common.price_for` pricing. The disk policy must pass `disk_capacity.policy` with explicit enabled isolated-lab opt-in. Existing restrictions remain independent; this module does not bypass them.

`jobs` must be an ordered tuple of two distinct nonempty IDs. `run_id` is 1–128 ASCII characters: an alphanumeric first character followed by alphanumerics, `_`, `.` or `-`. The binding is exactly 64 lowercase hexadecimal characters. Both job rows must belong to the same project and be untouched, queued, uncancelled Codex jobs using exactly `gpt-6.1-terra`, with no associated attempts, tokens, checks, requests, usage, gateway blocks or outbox rows. Zero events are valid for seeded rows; otherwise exactly one event must match the normal `commands.cmd_submit`/`db.event` submit shape (kind, CLI message and serialized harness/model data). Any other or additional event blocks. This is a shape check, not authentication: a writable ledger can forge events. The project must allow the `codex` harness as well as the model. Any token not explicitly revoked (`revoked = 1`) or any detached launch anywhere blocks the gate.

An OpenAI quota row (id 2) must have source exactly `synthetic` or `gateway`, nonnegative finite complete utilization readings (0% is valid), a nonfuture timestamp at most 600 seconds old, acceptable status, and utilization strictly below the configured limits; limits cannot exceed 0.85/0.90. `hermes usage` is rejected because `handle_quota` fills a missing window with zero; unknown and other derived labels are also rejected. A real zero from both gateway headers remains valid, but either missing window is not. Source is data, not proof of its origin or authentication; the controller must ensure trustworthy evidence within its isolated lab. `credits=false` is accepted as an included-plan reading; `credits=true` is conservatively rejected for this no-paid lane. This gate never authorizes spending and is not a provider-side reservation. Four price components and all three budget ceilings must be positive and finite.

Both full per-task ceilings must fit the shared daily and monthly limits together with existing lab reservations and current-period `usage.cost_usd` plus `usage.reserved_usd`. Every outstanding lab reservation is counted against both periods indefinitely, including across day/month boundaries. This can double-count historical usage or reservations and deliberately fails conservatively; prior usage for either proposed job is rejected. Day/month keys follow the existing broker's local-time convention. No release is implemented; a later independently verified reconciliation mechanism is required.

Each job's metadata must be a strict JSON object with no duplicate keys at any depth or non-finite numbers. Only the six submission fields `origin`, `role`, `workflow_reservation`, `workflow_lane`, `workflow_skill_manifest_sha256`, and `workflow_base_guard` are allowed; the first five, when present, must be strings. Unknown fields and prior lifecycle markers are rejected regardless of value. Empty `{}` remains valid for standalone quota fixtures. The authority gate separately requires all six fields and verifies their exact workflow evidence. Every initial reservation and replay repeats these checks.

Budget sums and quota timestamp differences use exact rational arithmetic derived from the decimal text of accepted values, independent of the ambient Decimal precision and rounding mode, including on replay. To bound conversion and arithmetic, nonzero numeric values must have adjusted decimal exponent between -100 and 100 inclusive, at most 64 coefficient digits and a decimal exponent between -164 and 100 inclusive; invalid or extreme values, including stored reservation amounts, fail closed. This cannot recover precision already lost when a value was originally stored as a SQLite REAL.

## Schema and replay

Created transactionally on first successful reservation:

```sql
CREATE TABLE IF NOT EXISTS pair_quota_reservations (
    run_id TEXT PRIMARY KEY,
    binding_sha256 TEXT NOT NULL,
    job1 TEXT NOT NULL,
    job2 TEXT NOT NULL,
    task_usd TEXT NOT NULL,
    created_at REAL NOT NULL
);
```

The controller's writer fence and transaction serialize all operations. Every call validates every existing record's identity, globally unique binding and jobs, positive finite amount, and nonfuture positive timestamp. Usage dates must be valid calendar dates no later than today. A repeated run with the same binding, ordered jobs and task ceiling returns its original record without inserting another, after rechecking current job, quota and policy evidence and all shared headroom; its existing reservation is counted exactly once. A run with changed identity or ceiling, or another run reusing its binding or either job, is rejected. There is no cleanup, expiry, or implicit release. Schema and data are trusted only within the exclusive disposable lab boundary; do not treat a writable adversarial ledger as an authority.
