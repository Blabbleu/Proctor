---
name: proctor-swarm
description: "Use when planning or running a bounded Proctor workflow."
version: 1.0.0
author: Blabbleu, Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [proctor, workflow]
---

# Proctor swarm

This is guidance for the public, operator-driven workflow interface, not a claim of autonomous parallel swarming. Read [workflow reference](references/workflows.md) and the checkout's `docs/workflows-draft.md` before use.

1. Define a bounded set of tasks, dependencies, configured project and roles. Specify acceptance evidence and non-goals. Do not choose or change provider routes, budgets, trusted checks or merge policy.
2. Preview the definition and inspect status. Separate eligibility, submission, independent validation, approval and landing. Preview does not start work.
3. Only with appropriate authorization, advance one eligible node. Existing locks, capacity, budget and review limits still apply. Record the exact definition, node, returned job and candidate identifiers; do not repeat to force progress.
4. Review each candidate independently and follow the existing authorized landing process. Dependencies require the recorded predecessor evidence and target-branch ancestry; a passing check or unrecorded manual merge is not enough.
5. If submission is interrupted, inspect and use documented reconciliation only when authorized. Report ambiguity or missing evidence instead of deleting holds or bypassing policy.

This skill grants no authority and does not configure a scheduler. Keep site-specific or project learning separate from portable core.
