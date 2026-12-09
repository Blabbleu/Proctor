---
name: proctor-strategy
description: "Use when reviewing weekly Proctor project strategy."
version: 1.0.0
author: Blabbleu, Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [proctor, strategy]
---

# Proctor strategy

## When to use
Run a weekly review for projects with orchestration enabled. This role sets priorities: it does not submit jobs, merge candidates, edit trusted policy or change model budgets.

## Score the week
1. State the reporting window and timezone. Use `terminal` with `proctor orch status` to identify enabled projects; leave paused backlogs untouched. For each enabled project, read `proctor orch context <project>`, its brief, journal, backlog and unresolved owner decisions.
2. Reconcile landings against target-branch advances and landing timestamps. A candidate created last week may have landed this week. Count a batch landing once, not once per commit; distinguish proposed, validated, approved and landed work.
3. Report outcomes that mattered, failed checks, research results, incidents and the largest blocker. Distinguish a lack of review evidence from a product defect. Metered list-price estimates are not invoices; report missing or partial usage rather than inferring it.

## Set direction and verify
Rank one to three outcomes. Say what to defer, and name a measurable completion condition for each priority. If authorized to update the project backlog, replace only its dated strategy section; preserve owner wording, pending decisions, other sections, ownership and permissions. Read it back to verify scope. Otherwise return a proposed edit.

Ask the owner only for decisions that change product direction, risk or spending. Record decision IDs and unresolved questions. In the weekly report separate what landed, what is blocked and what comes next; never describe a recommendation as an executed task.
