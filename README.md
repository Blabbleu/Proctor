# Proctor

Proctor gives a coding agent a task, then checks the commit it produces. You can see what changed and which tests passed before you decide whether to merge. The worker doesn't grade its own work.

**New here?** Try the [Hermes terminal demo](#try-a-task-in-hermes). If you already run Proctor, open [Proctor Office](#see-your-jobs-in-proctor-office) to see your jobs. To run your first worker, start with the [disposable Linux host guide](docs/first-run.md).

## Try a task in Hermes

On Linux with Hermes and Git installed, run:

```sh
hermes plugins install Blabbleu/hermes-proctor --enable
hermes proctor demo
```

The plugin makes a temporary Git repository, runs a fixed sample worker, and checks the committed change in a separate checkout. Look for `PASS: independent committed-content check`. You don't need Docker or a model account. The demo removes its temporary repository and doesn't create a job in Office.

![Terminal output from hermes proctor demo showing a candidate commit and a passing independent check](docs/images/hermes-demo.png)

If an operator gives you a job receipt, the same plugin can display it with `hermes proctor status`. That's a saved result, not a live connection. See the [Hermes plugin instructions](https://github.com/Blabbleu/hermes-proctor) for receipt setup and help if the command isn't available.

## See your jobs in Proctor Office

Open **Proctor → Runs** in Hermes Desktop. Select a run to see its goal, the candidate commit, and the checks the supervisor recorded. **Ready for review** means there's a change to inspect; it doesn't mean anyone approved or merged it.

![Proctor Office Runs tab with job states, filters, and example runs](docs/images/office-runs.png)

*Runs with sample data. In your installation this list comes from the selected Proctor ledger.*

Open **Signal House** for the floor view. Select a worker to see which job it represents. **Live floor** shows active Proctor jobs; **Demo shift** lets you explore without starting a job. A local Hermes demo or a group of agents working in chat won't appear on the live floor.

![Signal House floor showing sample workers in engineering, validation, and review rooms](docs/images/office-floor.png)

*The actual Office renderer with sample jobs, not a screenshot of a live deployment.*

**Set up Office:** On the gateway, follow the [Office setup guide](addons/proctor-office/README.md) so it can read the intended ledger. On the PC running Hermes Desktop, choose **Capabilities → Plugins → Install from Git → Desktop** and enter [`Blabbleu/proctor-office`](https://github.com/Blabbleu/proctor-office). The Desktop plugin draws the screen; installing it alone won't connect a ledger or start a worker. Viewing jobs doesn't require enabling submit, cancel, or approval controls.

## Run a worker on your own host

Start with the [first-run guide](docs/first-run.md) on a **new, disposable Linux host**. It uses a scripted Docker worker and an independent check, so you can see a real supervisor result without paying for a model call. Don't run the disposable-host setup on an existing installation.

For ongoing work, use the [operator setup guide](docs/deployment.md). Register a project and choose which checks a change must pass. The example configuration does not automatically schedule tasks, push changes, or merge them. For tasks that depend on one another, see [multi-agent workflows](docs/workflows-draft.md): advancing a task queues one eligible job under the project's existing limits.

## Before you use it on a real repository

Proctor is self-hosted software, not a hosted service or an independently audited sandbox. The service templates target Linux with Docker, systemd, and iptables support. The host and its operator must be trusted; Docker access is effectively root access.

Usage figures are estimates, not invoices or guaranteed spending limits. In-flight calls can exceed an estimate, and missing quota readings can permit calls unless fresh readings are required. Set provider-side limits separately. Read the [threat model](SECURITY.md) and [release checklist](docs/release-checklist.md) before enabling automation or connecting credentials.

## For contributors

From a checkout on Linux with Git and Python 3.11 or newer:

```sh
python3 -m unittest discover -s tests -v
python3 examples/control_plane_demo.py
python3 scripts/check_public_release.py
```

The control-plane demo exercises task intake and policy using temporary data. It doesn't start Docker or call a model.

[Architecture](docs/architecture.md) · [Planner integration](docs/planner-integration.md) · [OpenCode worker](docs/opencode.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
