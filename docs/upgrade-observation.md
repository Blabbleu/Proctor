# Offline upgrade observation (M1)

Run only against an explicitly exported, private, quiescent ledger, never a live database. The operator must produce a consistent export: a bare database copied without its committed WAL may silently lose data. This program cannot prove provenance or completeness. Use a private owner-only directory and owner-only regular files, an absolute path without symlinks, and matching WAL/SHM files if the database is in WAL mode. Missing or unsafe sidecars and rollback journals are refused. Each source file is limited to 128 MiB. The program copies source files into a private temporary directory, queries the copy read-only (including committed WAL), and compares source bytes and sidecar inventory before emitting results; it does not open the source with SQLite. Concurrent writers remain out of scope: matching bytes cannot establish export consistency or absence of transient changes. The temporary directory must be private and have adequate space.

```
python3 -B scripts/upgrade_observation.py --ledger /absolute/private/export.db --start 1700000000 --end 1700086400
```

Times are Unix seconds UTC; the interval is half-open and at most 24 hours. Exit 0 means the aggregate was produced, not qualification; 2 means refusal. Invalid, duplicate-key or nonfinite metadata for selected jobs (and matching historical candidates) causes refusal. No source path, job identifier, goal, command or metadata is included in the report.

Counts concern jobs in `ready_for_review` whose `finished_at` falls in the interval. Workflow jobs (idempotency key prefixed `workflow-` or metadata containing a `workflow_` field) are counted as `completed_workflow` first. Remaining `mock` harness jobs are `completed_mock`. Remaining `codex`, `claude-code` or `opencode` jobs are `completed_ordinary`; unknown harnesses are `classification_ambiguous`. These categories are disjoint. Workflow and mock jobs do not contribute to the following ordinary-job counts:

* `explicit_retries`: jobs with nonempty `retry_of`. `retry_link_ambiguous`: such jobs whose parent is missing, in a different project, has an invalid creation timestamp, or was not created strictly earlier (including ties).
* `duplicate_work_candidates`: non-retries having an earlier-created non-retry, non-workflow, non-mock job with exactly matching project, goal and acceptance anywhere in the export. This is a heuristic, not proof of duplicated work. `duplicate_order_ambiguous` counts selected non-retries with matching jobs at the same creation timestamp. The source history is streamed; only matching timestamps are retained.
* `missing_validation_evidence`: ordinary jobs without a candidate and at least one required check for the exact current `validate-r{round}`, all recorded required checks in that stage passing with exit zero on that candidate. Other rounds are not credited or treated as current failures. A check row alone does not prove the configured required-check list is complete.

The ledger alone does not establish uninterrupted observation, scheduler coverage, restart recovery, export provenance, complete history or semantic duplicate-work absence. Scheduler and restart evidence are always INCOMPLETE and observation always INCONCLUSIVE. Independent evidence and owner review remain necessary; no overall upgrade completion is asserted.
