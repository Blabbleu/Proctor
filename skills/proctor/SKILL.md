---
name: proctor
description: "Use when inspecting or operating a Proctor job."
version: 1.0.0
author: Blabbleu, Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [proctor, jobs]
---

# Proctor

Use the public CLI to inspect a job and the evidence for its candidate. Start with the [public interface reference](references/public-interfaces.md); confirm the intended project and ledger before acting. For planning and review use the separate `proctor-orchestrator` skill.

1. Read status and bounded logs; distinguish queued, running, checked, and ready-for-review from approved or landed. Report unknown or missing evidence as such.
2. Inspect the exact candidate, required check results and baseline; do not treat a worker report as an independent check. Keep identifiers and evidence together.
3. Submit, cancel, approve or merge only when explicitly authorized under the site's policy. Commands can create real work or spend quota. Do not change trusted settings, bypass checks, or infer approval from a pass.
4. Verify the resulting state independently and report remaining blockers. Never disclose credentials or private transcripts.

This portable guidance grants no authority and does not install, start or configure a service. Keep site-specific instructions and project learning outside this core.
