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

## Service-side intake through the first broker boundary

`examples/hosted_jobfill_pair.py` exposes Python functions for a trusted,
non-root, exclusive disposable lab, separate from the ordinary CLI. In a fresh
interpreter call `prepare(Path(absolute_empty_private_directory))`, then
`first_broker(context, disposable_ack='I own this disposable Docker daemon')`
with the returned in-memory context. The exact acknowledgement is mandatory
before any broker-entry side effect; it is not daemon authentication. `prepare` sets the
process HOME, temporary, settings and state paths before the first Proctor
import; it requires an empty canonical `0700` root owned by the caller. It
creates only the fixed two-file source, loads actual fixture TOML settings,
admits the two workflow roots through `orch.cmd_submit` with real statvfs
capacity and persistent 6 GiB claims, and stages the pinned mock handoff. The
25 GiB start and 10 GiB floor are the capacity policy defaults. Its two returned
measurements are separate samples immediately before each submission, not a
capture of the internal reservation call's exact sample. `reopen(context)`
reopens SQLite and revalidates the handoff, accounting and claims against the
current settings and project. The context is trusted controller data, not an
external authorization or a durable recovery protocol.

`first_broker` reopens that handoff, constructs an inventory-only subclass of
`RunningPairSupervisor`, performs real non-destructive startup inventory and one
pair tick, then invokes the bounded `offline_pair` broker on the exact two sync
requests. It verifies stored transfer evidence and closes both ledgers.

In the same exclusively controlled lab, call
`with baseline_reopen(context, disposable_ack='I own this disposable Docker daemon') as gate:`.
This opens both ledgers again, reconstructs an **exact** `RunningPairSupervisor`,
reconciles startup without orphan removal, verifies the consumed handoff and
pair binding, and checks both transfer requests, payloads and bound bundle bytes
before either can launch. Its normal tick consumes the two transfers, imports
both private mirrors and launches the two baseline attempts. A hold, partial
import or interruption is not a supported retry. The acknowledgement is required
again; it does not authenticate or isolate the daemon. The exact supervisor is
valid only inside the context. Once both baseline containers have independently
exited successfully, the caller can pass it to the existing
`tick_jobfill_pair_docker(gate, wait_seconds=15)` while still inside the context.
That function verifies and collects both baseline reports, launches workers and
performs the existing release barrier; it does not join or produce a receipt.
After both workers exit successfully, `advance_sibling_checks(gate, context,
phase='launch', disposable_ack='I own this disposable Docker daemon')` checks
both bound exit claims and runs one tick to freeze candidates and launch their
checks. After both validation containers exit successfully, call it again with
`phase='collect'`; one tick collects the checks and verifies sibling join
evidence, makes the private join and launches its separate validation. After
that check exits successfully, `phase='joined-collect'` collects it and verifies
its result against freshly reopened ledgers. Each transition is one-shot,
checks daemon identity, and holds on failed preflight or incomplete progress;
it does not wait for children or retry, recover, land, or publish a receipt.
All calls require the same gate and context within `baseline_reopen`.
They assume exclusive trusted access, not an adversarial concurrent writer or
a daemon-authentication mechanism. The caller is responsible for bounded
observation and later disposition of the disposable environment.

### One-shot executable and callable

The one-shot driver requires an externally reviewed complete project runner's
full lowercase `sha256:` image ID. In a fresh non-root interpreter, it inspects
that exact local ID with a five-second timeout before `prepare`; it never builds
or pulls during that preflight. The ID is recorded in fixture settings before
handoff and compared with the expected context on handoff reopening, baseline
reconstruction and joined-result reopening. The hosted gate's
`ensure_project_image` retains its identity and private-mirror checks and
inspects and selects only that ID, rather than a project tag or build. The
joined validator receives the same selector. Trust in image contents is an
external prerequisite; an image ID is not a review or daemon authentication.

For the pinned hosted pair gate only, blocking clone/export first check the
argument and freshly read job image against the reviewed ID, verify the lab
project identity, private mirror and effective runner pin, inspect that exact
local image, then repeat those checks after inspection and reject changes to the
project or effective settings during inspection. They use the supervisor's
normal runner arguments, only the `clone` or `export` mode with network `none`,
`--pull=never`, and `--rm`; they do not force-remove a prior container by name
or build/tag a fallback. A name collision or unavailable image is a hold. This
assumes exclusive trusted control; checks are not atomic against concurrent
writers or daemon replacement. Unpinned legacy fixture gates and ordinary
Proctor are unchanged.

**Not qualified for real Docker use.** The one-shot path binds blocking and
detached launches, including the joined checker, to the reviewed image ID and
checks it again on reopening. Scripted tests exercise those arguments and the
private bind inputs, but do not authenticate a daemon or establish kernel
isolation. The fixture temporarily uses umask `027` in its fresh, single-threaded
process and restores the caller's mask; private host ancestors remain private.
Its direct mirror mounts are inspected for controller ownership, service GID,
secure types and group-readable/searchable modes; each mounted check input is a
new group-readable file in a directory that is not group/world writable. Before
hosted sibling or joined check launch, the fixture holds if the target stage,
hosted mount destination, output, stage spec or check pin already exists,
including dangling links, or if a check parent is unsafe. The shared `checks.json`
alias must be absent for the first check and must thereafter match the safe
single-link inode and bytes saved by this same gate's prior check; this permits
baseline followed by validation,
but not arbitrary pre-existing evidence. Check-parent creation is hardened only
on this hosted gate; writable per-stage output remains unchanged. A hold requires
operator reconciliation and does not remove old evidence. No real separate-UID
read is proven. The inherited supervisor still uses path-based writes and chmods,
so the fixture requires exclusive trusted control of those paths; it does not
prove race safety against concurrent path replacement or support multiple writers.
Unpinned legacy fixture APIs,
`ensure_base`, other lab/ordinary entry points, daemon replacement and the full
launch-intent/recovery protocol remain outside this qualification. Do not infer
real mount access, daemon access or absence of build/pull outside the scripted
hosted path from these tests.

The hosted pair gate retains each sibling's `work` and `home` through terminal
review and never automatically releases them after join. It refuses pre-existing
workspace/home on sync, pre-existing home at worker launch, an unexpected data
snapshot, and privileged tree removal; a hold needs operator disposition. This
retention policy is installed only on the one-shot hosted gate, not on ordinary
supervisors or other lab entry points. Reopened join verification is read-only;
retention is not a general cleanup or race-safety guarantee. The scripted tests
exercise local processes, not Docker or production cleanup.

`hosted_jobfill_pair.py ABSOLUTE_EMPTY_PRIVATE_ROOT --disposable-ack 'I own this disposable Docker daemon' --reviewed-image-id sha256:FULL_REVIEWED_LOWERCASE_ID`
(the final token is a placeholder, not a valid ID) or
`run_docker_once(root, disposable_ack=..., reviewed_image_id=...)` composes these boundaries in a
fresh non-root interpreter. The acknowledgement is checked before identity
lookups or any fixture side effect. Before `prepare` and admission, the driver
requires the OS account database to resolve the `proctor` group to a valid,
nonzero GID equal to the controller's effective GID. It selects the fixed
synthetic runner UID once (424241, or 424242 if the controller UID is 424241),
requires a valid nonzero UID distinct from the controller, and holds if an OS
account already owns that UID or the lookup fails. The selected UID is passed to
`prepare` for the fixture settings. These checks do not create accounts or
change group membership. Ordinary non-Docker `prepare` does not require the
`proctor` group or an unallocated UID. The root must be canonical, empty, caller-owned,
and mode `0700`; it remains in place. The driver does not create or configure
a daemon, grant access to the synthetic runner UID, authenticate the daemon, or
make the private paths accessible to that UID. A real launch is not qualified by
the offline tests. The caller must exclusively control a disposable daemon, its
ledger, and all paths and independently arrange image trust and mount access.

It pins each original attempt and full container ID, waits on those IDs, checks
claim and daemon drift, and runs the existing barrier and three one-shot
transitions. Each wait defaults to 30 seconds, bounded at 60 seconds; the Python
callable can set `wait_seconds`, not the CLI. These are observation deadlines,
not hard limits on an in-progress Docker call, supervisor tick, or join. Any
fault, timeout or interruption is a terminal hold: preserve all evidence and do
not retry, repair, remove containers, or clean up through this driver. It cannot
atomically undo an earlier launch or a partial barrier release. On successful
reconstructed verification only, it returns job and container IDs, sibling
commits, joined SHA and a `landing_allowed: false` marker; it returns no private
paths and grants no publication authority. CLI failures emit only a generic hold
message. The scripted transport test executes the actual callable with local
processes, not Docker, and is not evidence of daemon or UID isolation.

`prepare` pins a synthetic runner UID distinct from the service UID and
`harness.claude_binary = "/bin/false"` before admission, and keeps runner job
and build roots beneath its private state directory. This is configuration for a
fixture, not an allocated host identity or a promise of access by that UID.

The caller must own a dedicated disposable daemon and exclude all other ledger,
filesystem, source and daemon writers. Both startup paths use read-only inventory
and turn unknown containers, malformed response or unavailable inventory into a
hold; neither invokes orphan removal. This does not establish daemon exclusivity:
never point it at a shared or installed daemon. The function sets no service up
and provides no sandbox. The fixture's `0700` ancestors and private HOME are not
arranged for a distinct runner UID. Docker mount readability, group membership,
image trust and kernel isolation require separate design and verification before
any real Docker launch. Focused offline tests substitute a scripted Docker
boundary while using real admission, claims, reopening, Git transfers, private
imports, baseline checking and the release barrier. They do not establish real
daemon or installed-service behavior. Ordinary `jobfill_pair_lab.py` behavior
remains unchanged.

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
