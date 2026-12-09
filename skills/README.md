# Proctor operator skills for Hermes

| Skill | Responsibility |
| --- | --- |
| [Orchestrator](proctor-orchestrator/SKILL.md) | Plan a scoped job, review the candidate and verify any authorized landing. |
| [DevOps](proctor-devops/SKILL.md) | Triage watchdog findings and verify recovery. |
| [Strategy](proctor-strategy/SKILL.md) | Score the week and rank future work without executing it. |

Each directory is a standalone Hermes skill. To try one from a trusted checkout, copy its directory into the active Hermes profile’s `skills/` directory without overwriting any locally customized version. Confirm the name with `hermes skills list` before assigning it to a scheduled job. See the [planner integration guide](../docs/planner-integration.md) for the CLI contract.

These are portable editions of the operator workflows. Project-specific references, schedules, chat targets, approval identities and private deployment state stay on the operator’s host. Installing a skill does not grant permissions, schedule jobs or start the runtime.
