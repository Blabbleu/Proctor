---
name: proctor-orchestrator
description: "Use when planning or reviewing Proctor jobs."
version: 1.0.0
author: Blabbleu, Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [proctor, orchestrator]
---

# Proctor orchestrator

## When to use
Use this for a scheduler wake or a manual review. A scheduler may call `proctor orch gate` once to select a project; the gate consumes wake markers. For manual inspection use `terminal` with `proctor orch status` and `proctor orch context <project>` instead.

## Plan one task
1. Confirm the CLI and active supervisor address the same ledger. If two supervisors appear active, stop before writing. Identify the selected project, its brief, recent decisions, open jobs and waiting reviews. Do not start disabled projects.
2. Review finished work first. If capacity, budget, or quota blocks new work, record the reason rather than changing models or retrying. Follow the configured worker and independent reviewer routes; no paid fallback by default.
3. Pick one backlog outcome. Specify the allowed scope, non-goals, observable acceptance criteria and checks. Search for an existing job for the same work before using `proctor orch submit`. Record the returned job ID.

## Review and verify
Use `proctor orch review <job>` to inspect the evidence, required checks and baseline failures. If the displayed diff is truncated, inspect the full patch from the recorded base to the exact candidate before allowing a merge. A worker report is not an independent check. `proctor orch qa` may consume model quota; run it only under the project's policy. If evidence is missing, keep the candidate and state what is missing. Never weaken a check to get a pass.

Where owner approval is required, ask for a scoped decision naming the project, action and full candidate SHA. Verify the authenticated decision and its receipt; a chat quote, closed card or QA pass is not approval. An approval is not a merge. If the base or candidate changed, re-check scope and obtain fresh evidence. After an authorized landing, verify the target branch, then journal only the outcome, identifiers and remaining blocker. Never print credentials or raw worker transcripts.
