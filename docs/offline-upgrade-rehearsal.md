# Offline upgrade rehearsal

Run from a trusted checkout as an ordinary user, with Linux, Python 3, Git,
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
historical release. The real updater plans and activates copied packages, the
real CLI admits a mock job, the queued job makes reversal refuse, and the
real queued-cancellation handler and planner handling command record a
cancelled decision. The updater then reverses the package only, preserving
planner bytes and the same ledger inode, and the reversed CLI admits another
job. Both jobs remain fixture data. Service idle/stop/start/health callbacks
are **simulated**; the first job is cancelled and the second is queued. No
worker is launched and no registered check is run. This is not a supervisor,
worker, runner, check, service, production upgrade, or rollback qualification.
The backup is evidence; it is not restored during reversal.

Run the focused regression with `python3 -B -m unittest discover -s tests -p
test_upgrade_rehearsal.py -v` under the same private environment. Each run
creates a separate retained artifact directory.
