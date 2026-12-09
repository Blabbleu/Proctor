# Proctor

**A supervised execution layer for AI coding agents — they don't grade their own work.**

Turn a scoped task into an isolated worker run, validate the exact resulting commit independently, and retain an auditable review artifact before a human or policy-controlled merge.

Built from a self-hosted deployment; extracted into a public development edition without private project registries, credentials, runtime data, or bundled proprietary harness binaries. This is an early engineering project, not a hosted service or an independently audited sandbox.

## Why it exists

A coding agent saying “tests passed” is not deployment evidence. Proctor separates planning, implementation, validation, and repository publication so that a worker's report cannot substitute for supervisor-run checks.

The interesting work is in the control plane:

- **Durable execution:** SQLite jobs, attempts, events, checks, usage, requests, and notification outbox.
- **Frozen candidates:** export the worker tree into a trusted checkout; validate that candidate rather than trusting the worker's Git metadata.
- **Independent validation:** baseline and candidate checks in fresh offline containers, with bounded repair rounds.
- **Controlled model access:** per-attempt gateway tokens, model allow-lists, usage reservations, metering, and subscription-quota guards.
- **Explicit autonomy:** project-scoped task caps, review capacity, role path restrictions, merge policies, and owner approvals.
- **Recoverability:** container reattachment, stale-attempt rejection, infrastructure retry limits, and best-effort preservation of partial patches.

## Try it in Hermes (Linux)

```sh
hermes plugins install Blabbleu/hermes-proctor --enable
hermes proctor demo
```

This runs a fixed local sample and checks its Git commit; it does **not** install a worker service. To try the actual Docker worker and view its result in Hermes without a model account, see the [disposable-host first run](docs/first-run.md). [Proctor Office](addons/proctor-office/README.md) is the separate Desktop interface. Neither plugin silently enables scheduling, pushes, or merges.

## Try it without credentials

Linux, Python 3.11+, and Git are sufficient for the offline development path. No third-party Python runtime dependencies are required.

```bash
python3 -m unittest discover -s tests -v
python3 examples/control_plane_demo.py
python3 scripts/check_public_release.py
```

The demo exercises real task-intake and policy code against temporary local state. It **does not** run a coding model, start the Docker supervisor, prove firewall isolation, or demonstrate a successful end-to-end worker job. Its output is produced by execution rather than a canned transcript.

The GitHub Actions workflow defines the offline checks for Python 3.11–3.13. A workflow file is not a claim that hosted CI has already run.

## Hermes Desktop

[Proctor Office](addons/proctor-office/README.md) is the optional Desktop console for runs, checks, approvals, and Signal House. The add-on includes its gateway backend and a prebuilt `desktop/plugin.js`; installing the Python CLI alone does not install the console. Get the ready-to-install renderer from the [Proctor Office Desktop release repository](https://github.com/Blabbleu/proctor-office).

## Architecture

```mermaid
flowchart TD
    Owner[Owner / CLI / planner] --> CLI[proctor CLI + orchestrator policies]
    CLI --> DB[(SQLite state and audit events)]
    DB <--> Supervisor[Trusted deterministic supervisor]
    Supervisor --> Worker[Non-root Docker coding worker]
    Worker --> Gateway[Trusted model credential gateway]
    Gateway --> Provider[Configured model provider]
    Gateway --> DB
    Worker --> Export[Export into trusted Git mirror]
    Export --> Check[Fresh offline candidate checks]
    Check --> Evidence[Candidate SHA + check logs + patch]
    Evidence --> Review[Owner / configured model review]
    Review --> Broker[Trusted repository broker]
    Broker --> Branch[Local review branch / optional publication]
```

The worker container is the untrusted execution boundary. The broker, supervisor, Docker daemon, project registry, and host are trusted. Docker access is root-equivalent; separate Unix service users do not establish a strong security boundary between those services.

[Optional OpenCode worker](docs/opencode.md) · [Architecture and trade-offs](docs/architecture.md) · [Threat model](SECURITY.md) · [Operator setup](docs/deployment.md) · [Planner integration](docs/planner-integration.md)

## Job lifecycle

```text
queued → preparing → baseline validation → implementing
    → export/freeze → candidate validation → publishing → ready_for_review
                           ↓
                  bounded repair → revalidation
```

Other outcomes include `needs_input`, `blocked_environment`, `blocked_budget`, `waiting_quota`, `failed`, `cancelled`, and `interrupted`.

Publication and merge are different operations. The public example defaults to **no automatic merging, no remote push, and no autonomous planning**. Enable each deliberately after configuring a disposable project and testing the complete deployment.

## Read the implementation

| Area | Entry point | Engineering concern |
|---|---|---|
| Job engine | [`supervisor.py`](proctor/supervisor.py) | state transitions, containers, frozen candidates, repair, recovery |
| Model/repo broker | [`broker.py`](proctor/broker.py) | credentials, reservations, quotas, publication, owner-run Git |
| Policy layer | [`orch.py`](proctor/orch.py) | capacity, review, approvals, merge controls |
| Harness adapters | [`harness.py`](proctor/harness.py) | Claude Code / Codex / scripted mock normalization |
| Registry | [`common.py`](proctor/common.py) | TOML validation, roles, paths, model approval |
| Persistence | [`db.py`](proctor/db.py) | schema, events, attempts, requests |
| CLI | [`cli.py`](proctor/cli.py) | intake, idempotency, status, cancellation |

## Scope and limitations

- Live execution targets a dedicated Linux host with Docker, systemd, and iptables compatibility. macOS/Windows live deployment is not supported by these service templates.
- The live credential resolver and notification/quota adapters currently integrate with [Hermes Agent](https://github.com/NousResearch/hermes-agent). The core control plane and offline demo do not require Hermes. This is not a general-purpose provider SDK.
- Model names, CLI versions, endpoint behavior, provider terms, and prices must be checked by the operator. No proprietary CLI binaries or provider credentials are redistributed.
- Budget figures are estimated list-price usage equivalents, not hard billing limits. In-flight requests and estimation error can overshoot; disable provider-side extra usage separately.
- Missing quota readings can permit calls unless `require_fresh` is enabled; a present reading is not continuously fresh on every path.
- Policy checks assume trusted control-plane callers and files. An approval string in a writable decision file is not cryptographic owner authentication.
- Tests in this edition cover offline behavior. Live gateway, container recovery, and network isolation still need a dedicated integration test environment.

## Project status

The execution engine comes from a running private deployment. The public edition is intentionally smaller: generic example configuration, an offline demo and regression suite, CI definition, and a documented live-deployment boundary. See the [release checklist](docs/release-checklist.md) for what must be verified before claiming a public release.

[Contributing](CONTRIBUTING.md) · [Portfolio notes](docs/portfolio.md) · [MIT license](LICENSE)
