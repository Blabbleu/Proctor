# Offline upgrade rehearsal

Run from a trusted checkout as an ordinary user, with Linux, Python 3.11+, Git,
`tar`, and a writable TMPDIR with sufficient measured space and inodes:

```sh
TMPDIR=/dev/shm /usr/bin/python3 -B examples/upgrade_rehearsal.py
```

The command creates a fresh private directory under TMPDIR and retains it on
success or failure; it prints that directory to stderr and a JSON summary to
stdout on success. Preflight measurements, package exchange receipts, backup,
CLI transcripts, the registry, planner and WAL ledger remain there. TMPDIR may
be volatile; copy the directory to durable private storage if retention across
reboot is required. It never accepts an existing registry, package slot, or
ledger path. It resets the environment before importing Proctor. Run only
trusted checkout code: this is not a sandbox for hostile Python or Git.

The earlier release is a synthetic modification of the checkout, not a
historical release. The real updater plans and activates copied packages; the
real CLI submits a mock job, and its queued state makes reversal refuse without
changing the release or ledger. A bounded supervisor/broker pass then executes
the fixture worker and registered check locally. The planner records the first
review as rejected. Before reversing, the real updater first measures storage
and must report a compatible reverse plan. The private command then temporarily
injects `f_bavail=0` into its `statvfs` observations while retaining the real
other measurements and thresholds. Both the real plan and activation must
defer for insufficient available **bytes**, before any service hook. The
`low-space-reversal.json` receipt labels the measured and injected plans and
captures matching before/after package identities, ledger contents and schema,
planner and other state, first-job history, backup file hashes and service
calls. SQLite's volatile WAL/shared-memory bytes are not compared directly;
ledger rows, schema and identity are compared instead. No disk is filled.
The injected condition is then removed, and real reversal exchanges the package,
preserving planner bytes, ledger inode and the first job's recorded history. The reversed CLI submits a
second job, which runs through the same checked path. Both jobs reach
`ready_for_review`; publication is a local patch, not a branch or push.

Each job has exactly two check rows: the one required `registered` command at
baseline and candidate validation. Both must pass with exit 0 and match the
registered command and the job's respective, distinct base and candidate
commit SHAs. Before/after JSON snapshots cover the first job, its events,
checks, attempts, detached launches, tokens, usage, gateway blocks, outbox and
requests. The focused regression also reads these records from the WAL ledger.
The third submission is refused by the daily cap when all submissions occur on
the same configured local day. A run crossing local midnight can fail this
assertion; it does not test daily rollover or persistence across days.

For a negative control, append `--fail-candidate-check`: the fixed required
registration passes on the baseline and fails on the fixture's candidate.
The command must exit nonzero without stdout success JSON or `summary.json`;
the retained ledger contains the actual failed validation and check result.
The negative fixture disables repair rounds so that this failure is final.

Service idle/stop/start/health callbacks and Docker transport are **simulated**.
The trusted fixture worker and runner execute locally without container, UID,
mount or network isolation. This is not production upgrade, rollback, service,
real Docker isolation, or historical-version compatibility qualification.
The backup is evidence; it is not restored during reversal.

Run the focused regression with `python3 -B -m unittest discover -s tests -p
test_upgrade_rehearsal.py -v` under the same private environment. Regression
tests inspect their artifacts and then remove their temporary directories;
direct rehearsal invocations retain their artifact directories.
