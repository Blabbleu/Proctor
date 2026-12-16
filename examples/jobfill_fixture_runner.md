# JobFill fixed fixture runner adapter (offline, opt-in)

This is a fixture for the two fixed `title.py`/`company.py` edits, not a
model worker, general shell, controller, or production integration. It preserves
the detached worker's skill digest, input, nonce, release and stale-output
checks. The real runner opens `/job/out/worker.jsonl` before invoking its mock;
the adapter therefore puts detached worker files in a newly created, exclusive
`/job/out/fixture-$PROCTOR_ATTEMPT/` directory. It emits the one final JSONL
record to stdout and publishes the worker's report at `/job/out/report.json` only
after the detached worker accepts a matching release. Publication creates a
non-replacing hard link, then removes the inner report name before emitting
stdout, so the collector sees one link. If linking fails, the inner report is
preserved; interruption between link and unlink leaves an unreadable two-link
report that must not be treated as collected. Failure emits no result;
the runner-created stdout file will still exist and be empty. Existing report
or attempt directory is never replaced. An attempt directory remains after
failure; reuse is refused, not cleaned up. A new attempt needs a new control
directory with no `release` and fresh output state.

## Lab-only launch seam

The default remains the ordinary mock. A trusted, exclusive offline lab caller
may construct `RunningPairSupervisor` with `mock_skill_worker=True` and
`jobfill_release_dirs={job_id: absolute_directory, ...}` for exactly the two
admitted jobs. The pinned workflow roots must have the distinct roles `title`
and `company`. Each directory must already exist, be canonical, distinct,
owned by the controller UID and not group/world writable. The caller must
provide trusted ancestors and arrange worker read/search access; a `0700`
directory is not readable by a different runner UID. Read-only bind mounts,
UID separation, kernel isolation and ancestor trust are **not** established by
the offline tests.

For worker mode only, the existing public verifier wrapper runs first and
executes a generated fixed launcher after verification. The launcher uses the
workflow-bound job and role; the real supervisor supplies `PROCTOR_ATTEMPT`.
It mounts the fixed adapter and worker under `/opt/proctor/jobfill/`, the fixed
fixture skill at `/job/in/fixture-skill.txt`, and the job's release directory at
`/job/fixture-control`, all read-only. The fixture skill is separate from the
public skill bundle. The lab rejects non-mock or networked workers, unexpected
mounts and environment overrides. The run binding records mode, directory
identity and fixture/wrapper source hashes; reopening with missing or changed
inputs holds rather than changing mode. These checks assume exclusive trusted
control of the paths, source files, ledger and host while the lab runs; they
are not a defense against a hostile same-UID process or path replacement race.

The offline `jobfill_pair_lab.py --jobfill --receipt PATH` opt-in uses a trusted
local release controller for both actually admitted jobs. It exercises the real
pair gate, broker, generated verifier and fixture runner, using local processes
in place of Docker and a fixed two-file workspace. It validates both live
attempts and bounded fresh ready records before publishing either release; its
exclusive hard links never replace an existing release. Publication across two
directories is not atomic: a collision after the first link can leave a partial
release and is a hold, not permission to retry. No release controller is wired
into the production dispatcher. Each release directory is bound for the lifetime of the
pair, and the adapter refuses a preexisting release: retry/repair with a fresh
directory within that bound run is not supported. Do not remove the release
or change the binding to force a retry. No Docker launch or runner-UID access
has been verified for this seam.

For a separately controlled disposable Docker lab, Python callers can invoke
`release_jobfill_pair_docker(conn, gate, docker, ids, roles, workers, attempts,
markers, controls, launched_ns, observed)` from `jobfill_pair_lab`. Supply the
supervisor's `docker` callable; `workers` are the two full IDs committed in
`detached_launches`, and `observed` is the pair of ready records captured when
both workers first became ready (`read_ready(path)[0]`). The callable rereads
ledger claims and inspects the exact IDs twice, checks mount and ready bindings,
and only then publishes. The injected Docker callable checks the daemon ID
before and after inspections against both stored launch claims; unavailable or
changed identity holds the pair. Container PIDs are not compared with host PGIDs.
The trusted controller must exclusively control the disposable ledger and
paths, run with the service primary group as its effective group, and provide
controller-owned control directories with that group and mode `0750`. Docker
releases are created as `0640` for a distinct runner UID in the service group;
local releases stay `0600`. The callable refuses mismatched directory metadata
and never changes directory permissions. Two filesystem links are not
an atomic transaction: a collision during publication can leave one slot set.
The CLI remains local-only; this interface is not a production dispatcher.

After the outer public wrapper succeeds, runner `bash .../mock.sh >
/job/out/worker.jsonl 2> /job/out/worker.stderr` invokes the launcher and
adapter. The controller waits for
`/job/out/fixture-$PROCTOR_ATTEMPT/ready`, checks the expected job, role and
actual supervisor attempt, then publishes a UTF-8 JSON file without replacement into
`/job/fixture-control/release` containing exactly `job_id`, `attempt`, `role`, and
`nonce` from that ready marker. A mismatch, invalid release, preexisting
release or timeout fails closed and publishes neither the report nor a result.
The detached timeout is bounded to 0.05–60 seconds. Before release, the ready
marker and fixture edit exist, but the runner's JSONL is empty and there is no
report. Offline tests exercise the actual create arguments at a scripted Docker
boundary and execute translated wrappers as local children; they do not prove
container enforcement or an installed host launch. The tmpfs acceptance test
uses synthetic capacity in the test-only seam; the CLI has no capacity override.
