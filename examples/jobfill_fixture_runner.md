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

## Future host launch arrangement

No launch integration is supplied or enabled here. A future trusted host must
explicitly opt in and arrange all mounts and fixed values; current
`RunningPairSupervisor` mounts the ordinary mock as `original.sh`, **not** this
adapter. The host must preserve the existing public skill-verifier wrapper at
`/opt/proctor/mock/mock.sh`: it verifies the pinned public skill payload first,
writes `/job/out/skill-evidence.json`, exits on failure, then executes
`bash /opt/proctor/mock/original.sh`. Do not bypass or replace that wrapper.
For a separately authorized fixture launch, mount a trusted read-only launcher
at `/opt/proctor/mock/original.sh` instead of the regular mock, with literal,
independently bound job and role values. For example, for one title job only:

```bash
#!/bin/bash
exec bash /opt/proctor/fixture/jobfill_fixture_runner.sh \
  title job-1 /job/out /opt/proctor/fixture/skill.txt /fixture-control 60
```

The host must substitute the exact real job ID as a fixed literal for that job,
and use `company` instead of `title` for the other role. Never derive the job
or role from untrusted workspace content. Mount these trusted files read-only:

* `examples/jobfill_fixture_runner.sh` at
  `/opt/proctor/fixture/jobfill_fixture_runner.sh`;
* `examples/jobfill_fixture_worker.py` next to it at
  `/opt/proctor/fixture/jobfill_fixture_worker.py` (executable);
* the fixed fixture skill bytes at `/opt/proctor/fixture/skill.txt`: exactly
  `Offline fixture instruction: normalize whitespace.\n` (including newline).
  The worker independently checks its built-in SHA-256. This fixture skill is
  separate from the public skill bundle verified by the outer wrapper.

The normal supervisor must supply the **actual** `PROCTOR_ATTEMPT` environment
value; the launcher must not set or guess it. Provision `/job/out` writable by
the worker and initially free of `report.json` and the attempt subdirectory.
Provision `/fixture-control` as a separate controller-owned directory, not
under or containing `/work` or `/job/out`; the worker needs read-only access,
while the controller writes the host side. The output directory and control
directory must be private, trusted fixture paths, with the expected mount and
ownership boundaries independently enforced. `/work` must contain the exact
fixture files expected by the worker. The adapter cannot establish container,
UID, mount, controller or network isolation.

After the outer public wrapper succeeds, runner `bash .../mock.sh >
/job/out/worker.jsonl 2> /job/out/worker.stderr` invokes the launcher and
adapter. The controller waits for
`/job/out/fixture-$PROCTOR_ATTEMPT/ready`, checks the expected job, role and
actual supervisor attempt, then atomically renames a UTF-8 JSON file into
`/fixture-control/release` containing exactly `job_id`, `attempt`, `role`, and
`nonce` from that ready marker. A mismatch, invalid release, preexisting
release or timeout fails closed and publishes neither the report nor a result.
The detached timeout is bounded to 0.05–60 seconds. Before release, the ready
marker and fixture edit exist, but the runner's JSONL is empty and there is no
report. This is an offline subprocess contract, not proof of a live host launch
or public-wrapper-to-controller integration.
