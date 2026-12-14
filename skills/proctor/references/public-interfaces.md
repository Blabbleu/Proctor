# Public interfaces

- `proctor status <job>` and `proctor logs <job>` inspect a job; keep log reads bounded and redact sensitive content.
- `proctor orch status`, `proctor orch context <project>`, and `proctor orch review <job>` inspect orchestrator state. `proctor orch gate` consumes wake markers; do not use it for casual inspection.
- `proctor orch qa <job>` can invoke a model and consume quota; `proctor orch submit` creates real work. See `docs/planner-integration.md` in the public checkout for their contract and approval boundaries.
- `proctor workflow preview`, `status`, `advance`, and `reconcile` are described in `docs/workflows-draft.md`. Preview and status inspect; advance submits one eligible job; reconcile changes accounting.

Check the installed CLI's help and version against the public documentation before use. A portable skill is not policy, authentication or authorization.
