# Public workflow contract

The JSON workflow contains up to 32 tasks with explicit dependencies and existing project roles; it does not specify shell commands, choose models or grant merge permission. `tests/fixtures/workflow-diamond.json` is a public example.

- `proctor workflow preview FILE` and `proctor workflow status FILE` inspect without submitting.
- `proctor workflow advance FILE NODE` queues one eligible node under normal project controls. Repeat of an accounted submission returns the original job.
- `proctor workflow reconcile FILE NODE` changes accounting for interrupted submissions; it creates no job. Investigate ambiguity rather than forcing progress.

A dependent node requires each direct predecessor's exact job, successful required checks on its candidate, a matching broker merge receipt, recorded merge, and ancestry in the registered target branch. It also checks the child's synced base. The public interface does not itself merge branches or promise parallel execution. See `docs/workflows-draft.md` for the full contract and limitations.
