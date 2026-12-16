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

Service idle/stop/start/health callbacks and Docker transport are **simulated**
in the default checked-job run. The trusted fixture worker and runner execute
locally without container, UID, mount or network isolation. This is not
production upgrade, rollback, service, real Docker isolation, or historical-version
compatibility qualification. The backup is evidence; it is not restored during reversal.

## Bounded real-process startup hold

`--real-startup-probe` runs a separate, fresh fixture. It launches a private
supervisor using its real `main`/recovery loop and a private broker using its
real `broker_loop`, from each copied package in fresh interpreters. The broker
is **not** its service `main`: it opens no gateway listener and its notification
and request dispatch are blocked. Python audit hooks and a process-launch block
are installed before runtime imports to refuse socket and subprocess transport;
this is a trusted-code fixture, not a kernel sandbox. No installed service is used.
Each child verifies its imported module paths, imported synthetic-release marker,
and an open descriptor to the private WAL ledger. Both original children are
stopped and reaped; replacements start after the real updater's package exchange
while the CLI stub and database fence are in place. A no-op repeat and a
wrong-source refusal cause no additional starts.

The supervisor's real Docker inventory is unavailable because Docker is blocked.
It records a startup hold, so the fixture's health callback must refuse readiness;
the updater leaves a `hold` receipt, the CLI returns 75 and all nine ledger
fence triggers remain. `--real-startup-kill-broker` additionally kills the
replacement broker and verifies that child death is independently rejected. Both
probes reap all children, leave their private hold artifacts for inspection, and
return success only when the expected refusal is observed.

## Bounded healthy private-process exchange

`--real-startup-healthy` opts into a separate, fresh fixture with the same real
supervisor recovery and broker loops and the same transport blocks. At the
narrow Docker transport call used for startup inventory, it supplies an explicitly
empty **isolated lab inventory**, recording each lookup; every other Docker call
remains forbidden. This is not a claim about any real daemon's containers.
Neither runtime recovery nor the health callback is replaced to force success.
The empty result matters: on this release, `startup_reconcile` starts with no
hold reason, so successful inventory does not write the transition event at
`supervisor.py:1612`; the updater's unchanged-ledger gate still applies.

The updater performs forward activation, an idempotent repeat, and an actual
reverse activation. Each released package is checked with its own fresh CLI
interpreter. Three supervisor/broker generations prove their process IDs,
imported module paths and hashes, open descriptor to the same WAL ledger, and
exit/reaping. Before either replacement starts, with only the supervisor started,
and after both have started but before health is accepted, an actual CLI submit
returns 75; the nine database fence triggers remain present. After reversal the
fences are gone. The updater and fixture compare all ledger table digests and
schema before and after, preserving the same ledger inode. The fixture submits
no job and does not show checked work during these private process runs.

This is a **private transport-substituted process rehearsal**, not production
service, real Docker inventory, historical-version compatibility, or checked-job
qualification. The default checked-job rehearsal uses simulated service hooks;
its locally executed jobs are a distinct proof. The two failure probes above
remain fenced holds rather than successful upgrades.

## Historical checked pair (full local history only)

From any working directory, run the checked-out script as an ordinary user in a
private environment with an owner-only HOME, TMPDIR, PROCTOR_ETC and
PROCTOR_STATE, for example:

```sh
/usr/bin/python3 -B /path/to/checkout/examples/upgrade_rehearsal.py --real-startup-checked --historical-pair
```

This opt-in mode reads regular Python blobs from the fixed local Git objects for
merged commits `5bea3e6c0871b740e661fa4d2b072979a23b2930` (#44) and
`8c9ac9e50f63aa61b7e627f811cd4327b599cb87` (#48), checking their respective
`proctor` trees and full release identities. It does not fetch or accept refs;
missing history fails closed. Normal shallow CI uses the synthetic mode and
`test_upgrade_historical.py`'s deterministic missing-history controls. The
historical run requires both complete commits, trees and blobs locally.

The summary records commit/tree/release provenance and validates a release event
for every attempt in both jobs. The two historical `commands.py` files are
identical, so they do not distinguish releases: private child probes compare
all package file hashes. During fenced startup the CLI is the updater's
maintenance stub; the reported raw release hash includes that stub, while the
`package_identity` field is the identity of the verified target with the stub
explicitly accounted for. The controller, runner, configuration and probe code
come from the current checkout, not either historical commit. Cleanup of the
private same-user fixture work/home directories is substituted locally; it does
not test privileged container cleanup. This remains a transport-substituted
offline rehearsal, not installed-service or production qualification. The
`--fail-candidate-check` and `--notify-first` controls may follow
`--historical-pair`.

## Checked private-process exchange

`--real-startup-checked` combines the healthy private-process exchange with
both CLI-admitted, registered-check jobs on the same private WAL ledger. After
each activation it explicitly stops and reaps both probe children before the
fixed local job transport takes ownership. Before actual reversal it starts a
fresh probe generation, waits for recovery and verifies health again. The usual
busy refusal, idempotent activation, planner decision, low-space refusal, release
identities, history comparison and daily cap remain in force. The JSON report
includes child handoffs, ledger identity and pre-reversal recovery; the retained
`outbox-hold.json` records the pending count. The normal orchestrator submissions
are quiet. Probe notifications are held, not sent.

For negative controls append `--fail-candidate-check` or `--notify-first` to
`--real-startup-checked`. The latter submits the first job through the ordinary
notification-enabled CLI; a genuine pending outbox row makes reversal busy and
is retained, not cleared or fabricated. Both negative controls exit without a
success summary. This is an offline trusted fixture with substituted inventory
and local worker transport, not a service, Docker or production qualification.

Run the focused regression with `python3 -B -m unittest discover -s tests -p
test_upgrade_rehearsal.py -v` under the same private environment. Regression
tests inspect their artifacts and then remove their temporary directories;
direct rehearsal invocations retain their artifact directories.
