# Portable Proctor skills

| Skill | Responsibility |
| --- | --- |
| [Proctor](proctor/SKILL.md) | Inspect jobs and evidence using public interfaces. |
| [Swarm](proctor-swarm/SKILL.md) | Plan and operate bounded, dependency-aware workflows. |
| [Orchestrator](proctor-orchestrator/SKILL.md) | Plan a scoped job, review the candidate and verify any authorized landing. |
| [DevOps](proctor-devops/SKILL.md) | Triage watchdog findings and verify recovery. |
| [Strategy](proctor-strategy/SKILL.md) | Score the week and rank future work without executing it. |

Each directory is a standalone Hermes-style skill. See [portable skills](../docs/skills.md) for the versioned manifest, offline verification, update/rollback, integration limits and safe separation of local and project knowledge. The manager maintains a separate bundle store; it does not automatically install or update a live profile.

These are portable editions of the operator workflows. Project-specific references, schedules, chat targets, approval identities and private deployment state stay on the operator's host. A skill is guidance, not policy or authorization; it does not schedule jobs or start the runtime. See the [planner integration guide](../docs/planner-integration.md) for the public CLI contract.
