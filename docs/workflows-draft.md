# Run a bounded workflow on a registered project

A workflow is a fixed JSON list of up to 32 repository-maintenance tasks with explicit dependencies. Each task names a role already configured on the project. It does not define shell commands, choose models, start a scheduler, or grant merge permission. The operator advances **one node per command**. Eligible does not mean running: the normal project lock, capacity, review limits, routing and budget policies still apply.

Start with `tests/fixtures/workflow-diamond.json` as a format example. Replace `example` and `backend` with your registered project and role. Keep the resulting definition: its canonical content and node ID form the submission key. Changing the definition starts a different run, not a retry of the original.

```sh
proctor workflow preview maintenance.json
proctor workflow advance maintenance.json foundation
proctor workflow status maintenance.json
```

`preview` and `status` report dependency eligibility and the matching job/check identifiers without submitting jobs. `advance` queues a real job; use it only on a project authorized to run. Repeating an accounted submission returns the original job ID. Generic retry is refused for workflow jobs rather than running a child without its dependency guard.

## When can the next task start?

Use the project's existing review and landing process. A candidate, a passing baseline, a held review, or an unrecorded manual merge is insufficient. For **each** direct predecessor, admission checks the exact accounted job, its successful required validation checks (including role checks) on its candidate commit, a matching broker merge receipt, the orchestrator's merged record, and Git ancestry in the registered target branch. A project that does not allow this audited landing path cannot advance dependent nodes. Do not change its policy just to run the sample.

After `foundation` lands, `left` and `right` can both become eligible, but serial capacity still applies. Once both land, `advance maintenance.json join` queues the join. No workflow command merges either branch. Before starting the child worker, the supervisor also verifies that the **actual synced base** contains every recorded predecessor candidate. A target-branch change or rewind that drops a candidate blocks the child. Git ancestry is evidence of landing, not assurance that a later commit did not revert the behavior; the child still needs its own checks and review.

## Interrupted submissions

Run `proctor workflow reconcile maintenance.json NODE` with the original definition and node. Under the project lock, it clears a matching pre-admission reservation with no job, or restores the debit for the matching admitted job at its original time and lane. It never creates a new job. A durable accounting receipt preserves idempotency after the recent submissions list is pruned. Missing legacy receipts, ambiguous jobs or mismatched records require operator investigation; do not delete a hold to force progress.

**Scope:** this is operator-driven dependency scheduling, not a parallel model swarm or automatic landing system. Disposable Git and SQLite tests do not certify production isolation, power-loss recovery, provider quotas, or a live multi-model run.
