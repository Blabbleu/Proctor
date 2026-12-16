# Proctor for Hermes Desktop

One sidebar entry, **Proctor**, with six views:

- **Runs:** searchable full history, project and state filters, keyset pagination, run goals and acceptance criteria, branch/commit identity, role, harness, worker attempts, supervisor checks, paginated logs, per-model worker/review requests and estimated cost.
- **Approvals:** Needs approval, Approved work (confirmed owner receipts), and Other history. Each card includes its project, scope and referenced job candidates. Desktop and Discord share the same receipt; neither merges a job. On the default profile with the matching swe-discord-approvals integration, a root-owned, non-group/world-writable `/etc/swe-pilot/desktop-approval-owner` containing the exact verified Basic dashboard user ID allows only that account to record decisions. No other run controls are enabled by this marker. Treat shared sign-in credentials as shared authority; leave unbound on a shared account. Text decisions without a confirmed card receipt are not inferred as approvals.
- **Projects:** includes registered projects with no jobs, plus ledger-only historical projects. Pick a project to see its configured checks, roles, default routing and runs. A configured model is not evidence of which model a particular run used.
- **Usage:** recorded gateway requests and list-price estimates per project, not an invoice. Missing usage is unknown, not zero dollars.
- **Workflows:** inspect trusted registered DAGs. This view is read-only; it cannot advance a node or submit jobs. On legacy swe-pilot every node is **plan-only**, with no associated job, because authenticated job-to-node receipts are unavailable; dependencies are not enforced. On a verified compatible Proctor runtime it reports dependency status, not permission or capacity to run. Skill identity compares the declared pin with the available checkout; per-node pin metadata is advisory, not proof a model used a skill. Missing, older or invalid reports display unknown rather than assuming a match.
- **Signal House:** the furnished pixel office, including its separate, read-only demo. Workers represent active job phases, not private transcripts. A ready-for-review state does not imply an unmerged branch or a pending approval.

The unified package keeps the `proctor-office` ID and `/proctor-office` route so an existing installation upgrades in place. Install `plugin.yaml`, `__init__.py`, `dashboard/` and `desktop/plugin.js` under `$HERMES_HOME/plugins/proctor-office/` on the gateway; enable with `hermes plugins enable proctor-office --no-allow-tool-override`. On a separate Desktop machine install the Desktop-only release from [Blabbleu/proctor-office](https://github.com/Blabbleu/proctor-office) via **Capabilities → Plugins → Install from Git → Desktop**. Updating the gateway does not replace the PC’s local renderer. No new port or supervisor restart.

### Offline bundle staging (no installation)

From a reviewed Proctor checkout, as an ordinary user, choose a **new** bundle
path in a private directory outside the checkout. For an upgrade, first obtain
an operator-verified, complete copy of the *currently paired* Office gateway
package and Desktop renderer in the same `plugin.yaml`, `__init__.py`,
`dashboard/`, `desktop/plugin.js` layout. This copy must be outside the checkout;
do not point the command at an active profile. Then run this one command:

```sh
python3 -B scripts/office_bundle_stage.py --output /path/to/private/new-bundle --previous-office /path/to/private/previous-office
```

For a clean client omit `--previous-office`. The output contains
`candidate/proctor-office/` (gateway backend and Desktop renderer), the pinned
adapter under `candidate/proctor/`, and, when supplied, the paired previous
Office files under `previous/proctor-office/`. The manifest records hashes,
original source modes and the stable Office identity `proctor-office`; the
adapter is a separate CLI plugin, not a second Office navigation entry. The
renderer bytes are copied unchanged. The previous copy is only as trustworthy
and correctly paired as the operator's source; identity checks do not establish
provenance or compatibility. Protect the bundle and its manifest together;
hashes are not signatures. Private bundle files are mode 0600; `source_modes`
records the source modes, not the staging modes.

This is **staging, not an installer or rollback operation**. It does not read or
edit a Hermes profile, enable plugins, change existing permissions, connect to a
server, install a worker, or invoke Desktop. It refuses an existing output or an
incomplete/wrong-ID previous package. Use trusted, non-concurrently-changing
local source and output directories; it is not a defense against a hostile user
with access to those directories. A fake-client test exercises replacement by
ID and restoration of both old renderer and backend without altering fixture
settings or existing file modes; it does not establish real Hermes upgrade,
atomicity, enablement or rollback behavior.

Before claiming an actual install/upgrade, qualify the reviewed bundle with the
real, pinned Hermes installer and Desktop in disposable clean and existing
profiles: compare exact settings and modes before/after, one navigation entry,
repeated upgrade, and a paired backend/renderer restoration; separately verify
an authenticated connected instance and wrong-instance holds. Do not equate
local staging with publication, deployment, or an operational worker. Follow
the existing install instructions above only after that qualification and
explicit authorization. Local demo data is synthetic, a saved receipt is an
unverified snapshot, and the connected experience is a separate live view.

### Local first-run experiences

**Explore locally**, above the existing workspace, offers a synthetic **Local demo**, a **Saved receipt**, and a return to the **Connected experience**. The connected workspace remains the default. Local modes unmount the connected workspace: they do not upload or persist the selection, query the gateway, or offer live controls. The demo reuses Signal House sample assignments; it is not a real supervisor. Returning to connected mode resumes its normal reads and permissions. Already in-flight connected requests may finish after switching.

A receipt is explicitly selected on this device, parsed in memory, and discarded when leaving the mode or changing profile or connection. This is an inert, unauthenticated snapshot, not proof of a run or a live ledger; do not use it for operational decisions. Files must be JSON of at most 65,536 bytes with exactly the keys shown and schema 1. Project and check are 1–64 ASCII letters, digits, underscores or hyphens, starting with a letter or digit. The job ID must match `j` plus four digits, a hyphen and six lowercase hex digits, or `sample-` plus 32 lowercase hex digits; the candidate SHA must be 40 lowercase hex digits, and passed must be a boolean. Extra fields, invalid values and unsupported schemas are rejected; no raw data or file path is displayed. This matches the receipts from the repository's `examples/hosted_first_run.py` and `examples/first_run.py`, not an arbitrary Proctor API response or gateway export:

```json
{"schema":1,"project":"proctor-sample","job_id":"j0101-abcdef","candidate_sha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","check":"sample","passed":true}
```

### Storage capacity in Runs

The Runs view shows a read-only, instance-pinned storage reading for an authenticated session and a selected running supervisor. It reports available filesystem capacity and the configured minimum in GiB, with low/ok/unknown status; readings older than 60 seconds, from the future, or from a different instance are discarded. Reserved, preview-eligible and last-recovered amounts are explicitly unknown when unavailable. This is not a cleanup preview or a guarantee that a job can run, and provides no cleanup or other write action.

The backend only measures the default Proctor or legacy swe-pilot runtime and state filesystem when it can verify the exact running service profile, its environment and its open ledger identity, plus trusted settings and their age relative to the process. Custom or mixed paths, missing authentication, inaccessible process observations or unverifiable settings produce an unavailable or unknown reading; filesystem capacity can change immediately after sampling. Verification requires access to the service process environment and open file descriptors; restricted proc access can leave the reading unknown. This feature needs no privileged installation or enablement marker.

## Trusted workflow registration

The Workflows tab reads operator-provided JSON definitions from the selected running installation's default registry: `/etc/proctor/projects/<project>/workflows/<name>.json` or, for legacy, `/etc/swe-pilot/projects/<project>/workflows/<name>.json`. Register a plan only with the operator's authorization; nothing here submits work. The project must already have a matching `project.toml` and role. Registration and all ancestors must be root-owned and not group/world writable, without symlinks; definition files must be regular single-link files. The gateway must have read access. The legacy reader fails closed rather than returning a partial inventory for invalid, unreadable or oversized registrations. It validates the project ID, role membership and static DAG; it does not fully validate the project configuration. It does not infer that an unlinked job does or does not exist. Changes during a read are not an atomic registry snapshot; refresh after an operator edit.

**Template only — not active work:** Replace the project and role with registered values if separately authorized. Do not install a sample solely to populate the UI.

```json
{"project":"example","nodes":[
  {"id":"inspect","role":"backend","title":"Inspect example","goal":"Inspect a disposable example fixture only.","accept":["Record the example observations"],"depends_on":[]},
  {"id":"report","role":"backend","title":"Summarize example","goal":"Summarize the disposable fixture observations.","accept":["Describe the fixture observations"],"depends_on":["inspect"]}
]}
```

The legacy view allows at most 128 project entries, 32 workflow entries per project, 16 definitions and 128 total nodes; each definition is at most 128 KiB and 32 nodes. It never invokes the legacy CLI or opens its ledger for this view. A full runtime workflow backport would need authenticated receipts, admission, recovery and enforcement and is not included.

## Operator controls

Inspection works immediately on a readable ledger. For **New run** and **Cancel run**, the authenticated gateway must see the local systemd supervisor running with its standard database open and have access to the service CLI. A host administrator must explicitly opt in by creating a root-owned, non-group/world-writable regular file:

```sh
# Choose ONLY the installation you want controlled by authenticated Hermes clients.
sudo install -o root -g root -m 0644 /dev/null /etc/proctor/desktop-actions.enabled
# Legacy swe-pilot uses /etc/swe-pilot/desktop-actions.enabled instead.
```

Remove that marker to disable actions. This is an installation-wide capability, not a per-user ACL: enable only on a trusted operator gateway. There are no browser-supplied commands, DB paths, shell arguments, or configuration editors. Browser controls ask for confirmation. The backend pins instance and project, checks a scoped action ticket, invokes the installed CLI as the service user (never root), and reads back the receipt from the selected ledger. Submit uses `orch submit` for orchestrated projects (including its normal gates) and idempotent `submit` otherwise. No force, custom model/harness, quota refresh, retry-with-branch-cleanup, merge, publishing, registry edits, or service controls are exposed. On ambiguous failures, inspect the ledger before retrying. Archived or custom ledgers are always read-only.

Discovery checks `proctor-supervisor.service` and `swe-supervisor.service`; `PROCTOR_OFFICE_DB` may point at a stored ledger for inspection. Latest runs and logs refresh while visible. Only bounded human-readable event messages and selected metadata are exposed. Pattern-based masking is best effort; use the same access restrictions you would use for Proctor itself.

## Development

Edit `art/`, not `desktop/plugin.js`. `python art/build.py` concatenates the ordered source and stylesheet manifests, plus the vendored Markdown parser with its license notice, into the single Hermes entry point. Source files share one ESM scope; the only runtime imports are React and the Hermes SDK. Add files to the manifests in dependency order.

From this directory, with Python 3.13 and Node 24:

```sh
python -m pip install -r requirements-test.txt
python art/build.py
git diff --exit-code -- desktop/plugin.js
python -m unittest discover -s tests -v
npm ci
npx --no-install playwright-core install --with-deps chromium
npm test
```

After an intentional UI change, commit the regenerated bundle together with its sources. CI's diff check rejects stale bundles. The browser suite uses synthetic data; backend write tests use disposable ledgers. `CHROME` can point to an existing Chromium executable for a local smoke test.

**Desktop releases are automatic.** Edit the source here and commit the rebuilt bundle. After both **Offline checks** and **Proctor Office** pass for the same push to `main`, **Publish Desktop renderer** copies only `desktop/plugin.js` to the [Desktop release repo](https://github.com/Blabbleu/proctor-office) as `plugin.js`. Identical bytes do not create a release commit. PRs and superseded commits do not publish. In Hermes Desktop use **Update** when offered; gateway code and permissions are never deployed by this workflow.

The publisher has a dedicated write deploy key for the Desktop repository, stored in the source repo's `desktop-publish` GitHub environment (branch `main` only). It does not run project code. To stop releases, disable the publisher workflow and revoke the destination deploy key. To retry after a transient failure, rerun the failed publish run while its source commit is still current.

Client sources live in `art/src/core/` (shared primitives, formatting and REST diagnostics), `art/src/console/` (workspace and views), `art/src/approvals/` (inert Markdown brief), `art/src/house/` (room data, samples, map and components), and `art/src/entry.js` (registration). Styles live in `art/styles/` as shared tokens, House, console and approval-brief sheets. Room geometry, desk locations and colours are in `house/rooms.js`. Signal House is drawn procedurally on a canvas by `house/office-art.js`, generated by `art/tools/port_sketch.py` from the approved sketch `art/sketch/signal-house-v3.html` (checksum-pinned); do not hand-edit it.
