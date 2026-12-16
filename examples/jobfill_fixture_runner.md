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
directory with no `release` and fresh output state. The inner marker and
completion files are created exclusively; a late collision fails rather than
replacing it. Ready is linked without replacement and the temporary name then
removed. A reader encountering the brief two-link interval rejects it rather
than accepting an unverified marker; interruption in that interval is a hold.

With the fixture opt-in, the output mount is `2770`, the attempt directory is
`0750` (normally `2750` inherited from its setgid parent), and ready and report
are `0640`, independent of a `077` umask. The parent group must actually be the
service group; permissions alone cannot establish that. The outer runner may
create files with broader mode bits, but the `2770` output directory prevents
world traversal. Collected artifacts have their existing supervisor mode and
require appropriately private ancestors. Control directories remain
controller-owned, group-readable/searchable but not group-writable; no fixture
change grants write access to controls.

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
public skill bundle. Under the fixture opt-in, the launcher, bundle and fixed
skill are mode `0640`; the script snapshots are hash-checked against the bound
sources, with the adapter and verifier `0640` and the directly invoked Python
worker `0750`. The input directory and its group must be arranged so the worker
can read these bind-mounted files. The lab rejects non-mock or networked workers, unexpected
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

For a separately controlled disposable Docker lab, a trusted Python caller may
invoke `tick_jobfill_pair_docker(gate, wait_seconds=15)` at the two completed
baseline containers. The gate must be an actual reconciled
`RunningPairSupervisor` with the pinned mock skill and JobFill directory binding;
this is not a CLI switch. It derives job roles from workflow node keys and obtains
attempts, full container IDs, marker paths and controls from the bound pair and
ledger. It checks both exited baseline claims, daemon identity, and a read-only
preview of both baseline reports before calling the actual `tick`. Tick retains
its normal admission, report collection and launch gates. The controller pins
each ready record as soon as it is observed, then invokes the release barrier;
its final prepublication check refuses expired waits, cancellation or any job-row
drift. A refusal does not invent a completion or retry a launch.

`release_jobfill_pair_docker(conn, gate, docker, ids, roles, workers, attempts,
markers, controls, launched_ns, observed)` is the lower-level barrier. Supply the
supervisor's `docker` callable; `workers` are the two full IDs committed in
`detached_launches`, and `observed` is the pair of ready records individually
captured on first observation (`read_ready(path)[0]`). The callable rereads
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
The read-only report preview is an additional conservative gate, not an atomic
transaction with tick or a replacement for its collector. Tick processes the
siblings sequentially: a new fault after preflight can leave one worker launched
and the other held. The controller neither releases that worker nor repairs,
relaunches or cancels it; the trusted operator must reconcile the disposable
lab. Its deadline prevents a late release, but is not a hard wall-clock bound on
an in-progress tick or Docker call. The control assumes exclusive trusted access;
it does not make a concurrent writer, same-UID adversary, path swap, host crash,
or two release links atomic. The caller must arrange shutdown/cleanup on a hold.

The transition tests use a scripted Docker transport and local fixture children,
with synthetic available capacity inside the test only. They do not establish
real Docker daemon behavior, mount/namespace/kernel enforcement, distinct-UID
readability, installed service behavior, recovery after a crash, or end-to-end
Docker completion and join. No real Docker is invoked by the offline suite.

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
