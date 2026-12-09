---
name: proctor-devops
description: "Use when the Proctor watchdog reports a change."
version: 1.0.0
author: Blabbleu, Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [proctor, devops]
---

# Proctor devops

## When to use
Use on a new, persistent or recovered watchdog alert. The watchdog writes monitoring state; do not run it just to see what it does. Read its existing report first. Identify which service, project or job it names and when it last passed.

## Diagnose before acting
- Use `terminal` to inspect the installed supervisor unit's `ActiveState`, `MainPID`, `User` and `ExecStart`; confirm that process has the expected ledger open. A database on disk is not evidence a supervisor is using it. If competing instances exist, do not restart either.
- For a slow job, inspect `proctor status <job>` and bounded `proctor logs <job>`. Compare phase transitions, usage and container activity. Job creation time includes queueing; it does not prove the worker stalled.
- For a scheduler failure, inspect the latest run outcome, not just its timestamp. Use `proctor orch status` for blockers; do not consume scheduler wake markers. For quota alerts, distinguish the age of the last reading, authentication failures and exhausted quota. Do not refresh, reroute or spend just to test.
- Use bounded reads and redact private data. Separate command stdout from diagnostic stderr before parsing JSON. A parse error is unknown status, not recovery.

## Intervention and verification
Use only repairs explicitly authorized by the site's runbook. Before any restart or cancellation, check for active work and explain the impact. Never relax firewall rules, alter billing, delete job artifacts or modify project code as a watchdog repair. Escalate with the affected unit or job, evidence and the smallest decision needed. After an authorized repair, repeat the failing check and verify the underlying service or job independently before reporting recovery.
