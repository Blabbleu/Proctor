# First run: mock-only

There are two different exercises. Neither installs a service, connects a real project, enables a model, schedules jobs, pushes, or merges.

## Real supervisor on a disposable Linux host

The `Disposable mock supervisor` GitHub Actions workflow runs on a fresh hosted Ubuntu runner. Do not run the host test on a production or shared machine. Docker daemon access is root-equivalent.

On a **fresh disposable** Linux VM with Python 3.11+, Git, Docker, `sudo`, `runuser`, and network access to build the runner image, an operator can run from the checkout:

```sh
sudo /usr/bin/python3 examples/hosted_first_run.py \
  --i-understand-this-host-is-disposable \
  --receipt /absolute/path/to/a-new-receipt.json
```

Add `--rehearse-start-crash` on the disposable host to test restart at the launch boundary. The first supervisor exits before starting its created baseline container. A second supervisor must retire that exact ID without starting it, retry the baseline once, and finish the mock job with independent checks on the exact candidate. The receipt format is unchanged.

### Staged runtime startup (not an upgrade switch)

For the same disposable-host lifecycle, an operator can opt in to a separately copied runtime package. Obtain the expected release digest from the **reviewed source checkout** using its stable CLI, compare it with the independently approved value, then pass that approved value explicitly:

```sh
/usr/bin/python3 -IB proctor/cli.py --json version
sudo /usr/bin/python3 examples/hosted_first_run.py \
  --i-understand-this-host-is-disposable \
  --staged-release APPROVED_64_CHARACTER_LOWERCASE_SHA256 \
  --receipt /absolute/path/to/a-new-receipt.json
```

The digest is Proctor's release identity for the flat `proctor/*.py` files, **not** a Git commit, signature, or hash of the runner, image files, or configuration. Review those inputs separately. The script compares that digest with the source and the copied package, checks the staged CLI and module paths in fresh interpreters, starts the actual supervisor and broker from the copied runtime, and submits through that runtime's stable CLI. Before the unchanged receipt can be written, it checks the ordinary job and candidate evidence and requires exactly one matching release event for every attempt; it rechecks the staged package and CLI. A mismatch fails the run. The runner and base-image inputs are copied into the disposable workspace as well.

With only `--staged-release`, this remains **staged startup**, not a `project_update` activation. It does not combine with `--rehearse-start-crash`.

### Experimental activation and reversal

The host script also has an opt-in forward activation path; **the hosted activation and its real Docker/process hooks have not been exercised or verified**. Do not treat the offline result as evidence of service continuity or production readiness. Review and test it only on a trusted fresh disposable CI host; it must never be run on a shared or installed system.

The proposed `Manual disposable activation` workflow is manual-only and runs only in `Blabbleu/Proctor` on `main`, on a GitHub-hosted ephemeral Ubuntu runner. Once reviewed and merged, select `main` in Actions and supply both the full reviewed main commit and the separately approved target flat-package SHA256 (obtain the latter from the reviewed checkout's `python3 -IB proctor/cli.py --json version`). Review the runner, image and configuration bytes too: the package digest covers only `proctor/*.py`. The workflow requires the commit to equal both the dispatch SHA and checkout HEAD, fetches full history, and independently verifies staged bytes before invoking sudo. It uses prior commit `5bea3e6c0871b740e661fa4d2b072979a23b2930` (#44), package tree `2fc73f69e3e27e61aa5df572263d0535a6ab6702`, and release digest `87d881c322b137711f3b5cf112f9ac6dcfc44503b2b5c25fa428f37777899b1c`; missing history or a non-ancestor holds the run. It exports only tracked bytes, does not persist checkout credentials, and does not install Hermes. The host script's real cleanup and receipt checks gate publication; the public job log contains the receipt only after success. A workflow definition or offline preflight is not a hosted run. This path remains experimental, and an interrupted run may leave resources until the disposable runner is destroyed.

It requires all three independently reviewed inputs: `--staged-release TARGET_SHA256` for this checkout, `--activate-from-package /absolute/path/to/prior/proctor` for a distinct reviewed flat package, and `--activate-from-release PRIOR_SHA256` for that package. Digests identify only flat Python release files; they do not authenticate either package. Prior and target must support the updater's same-layout, schema and CLI guard requirements. Missing or mismatched pins are refused before accounts or Docker operations. This is not a historical-release selection mechanism; obtain and review the prior package separately.

The intended path starts private supervisor and broker processes on the prior package and disposable WAL, checks their module and ledger identities, and requires real Docker startup inventory readiness. It calls the real update planner and activation with private process stop/start hooks and checks a repeat is a no-op. It then submits and verifies a mock job through the switched CLI before reversing to the retained prior package. After checking the ledger is unchanged across reversal, it submits and verifies a distinct job through the prior CLI and revalidates the first receipt and ledger identity. The emitted receipt still describes the first job and uses the unchanged schema. Evidence or container, account, or workspace cleanup failures prevent receipt creation; activation failures retain the disposable workspace, and both job IDs are tracked for container cleanup. After workspace cleanup, the command writes a complete private temporary file in the destination directory and publishes it via a no-overwrite hard link; the destination filesystem must support hard links. A failed temporary-file removal after publication can leave an additional complete private file in that directory. An interrupted run may leave other resources. Offline tests use synthetic packages, jobs and process hooks: they do not prove Docker inventory, hosted supervisor job execution, historical upgrade compatibility or recovery from interruption. Destroy the test host afterward.

On successful activation only, after workspace cleanup and no-clobber receipt publication, stderr includes one `ACTIVATION_EVIDENCE ` line followed by JSON. The manual workflow log captures this separate line; it is not part of the schema-1 receipt or ordinary/crash stdout. It contains exactly two distinct job IDs with each candidate SHA and verified `sample` check, the forward and reversal flat-package SHA256 values, the effective sample-project policy SHA256, and forward, repeat, busy and reversal outcomes. `limited_backup` is `observed` only when that optional rehearsal succeeded, otherwise `not_requested`. Per-phase `plans` include only available nonnegative storage measurement fields (bytes and inode counts) from the actual plans; multiple entries preserve the initial and fresh limited-backup readings. Paths, filesystem identities, errors and arbitrary plan contents are omitted. Missing measurements are omitted, not zero. The line is absent on lifecycle, cleanup or publication failure; other diagnostic output is not covered by this redaction guarantee. This is unsigned self-reported disposable-run evidence, not a hosted execution or production-continuity claim.

Before polling the first job, the activation path observes the real reversal planner against the retained prior package. The submitted job must be nonterminal on both sides of a `busy` plan with `nonterminal_jobs` present; normal progression within the busy window is allowed. A missed window is a hold, not evidence of refusal. The observation checks the same healthy private processes, package digests and recovery files before and after; it does not stop or start services, activate, or write application state. SQLite WAL reader coordination is not an application-state write. A dry run or an offline fixture is not hosted proof; actual hosted evidence requires a separately authorized successful disposable-host run.

For an additional **optional** low-space reversal observation, supply `--low-space-backup /absolute/path/to/limited-empty-directory` along with all three activation inputs above. On the disposable host, independently prepare a root-owned mode-0700 empty directory on a filesystem distinct from both the runtime and ledger; all ancestors must be root- or operator-owned and not group/world writable. The limited filesystem must already have insufficient available bytes or inodes for the updater’s measured backup requirements. Do not fill a filesystem or mount one for this exercise. If no qualifying directory is available, omit the option; the ordinary activation/reversal does not count as low-space evidence.

After the first job is acknowledged by the planner and services are idle, the rehearsal requires a `deferred` plan with an identifiable, nonzero measured backup-filesystem shortfall, then calls the real activator and requires `StorageDeferred`. Its fresh activation plan is guarded again: a sufficient, unknown or inconsistent reading aborts before activation can write or stop services. Readings may change if they still show a valid shortfall. On successful publication, the activation evidence line includes the initial and fresh limited-backup plan measurements and an explicit `backup_shortfall` with nonnegative integer `bytes` and `inodes`, at least one positive, for the verified limited filesystem on each observation. Missing or incomplete observations are rejected; `not_requested` carries no such observations. These fields identify the limited filesystem's deficit even when it is not the first filesystem in the plan; paths and filesystem identities are omitted. The ledger contents and identity, planner tree, both packages, ordinary recovery tree, limited directory and private service identities/health must remain unchanged before normal reversal continues. A failed check retains the workspace and prevents receipt publication. The directory must remain exclusively controlled and unmodified by others throughout; this is not protection against a hostile privileged host. Neither this option nor the receipt proves a hosted rehearsal occurred unless the optional observation actually ran. Focused offline tests use mocked filesystem identities and/or capacity readings, not real low-space evidence. No live hosted low-space exercise has been verified.

Choose a new file in an existing directory. The command creates temporary system accounts and a group, runs the real supervisor and broker request loop as processes, builds Docker images, and uses an ephemeral local registry, Git source and SQLite database. The supervisor has a private service-owned home; the broker uses a separate root-owned home. The test refuses existing Proctor users, groups, or Docker resources and requires symlink-resistant directory cleanup. It never installs systemd units or touches firewall rules. It removes its accounts, group, job containers and temporary files on ordinary exit. If container cleanup cannot be verified, it retains the workspace instead of recursively deleting it as root. Built images may remain, and interruption can leave resources behind. Destroy the VM afterward. The supervisor invokes its ordinary container and isolation logic, not a test bypass. This exercises the mock path only, not a security audit of production isolation.

The intended path is CLI submission → supervisor tick → broker sync → runner image build and clone → independent baseline container → mock worker container → exported patch and frozen candidate → independent validation container → no-branch publication and `ready_for_review`. Before writing the receipt, the script checks the exact candidate SHA, baseline and candidate check records, three successful attempts, and the candidate's worker-produced change. It fails closed on a missing or mismatched record. The receipt contains only `schema`, `project`, `job_id`, `candidate_sha`, `check` and `passed`. Its SHA is a snapshot of an ephemeral repository, not a commit retained in this checkout. The script prints the JSON for a reproducible handoff; the workflow prints it in the job log and does not upload an artifact. Save it only after a successful run and verify it against the intended job. No GitHub credentials are persisted by checkout.

The broker's request loop is exercised for local sync, but its HTTP gateway and provider credential resolver are not started. Image builds fetch public dependencies; worker and check containers use the supervisor's `network=none`. The host is trusted and the test does not prove isolation against adversarial code, firewall correctness, service installation, planner integration, network restrictions outside those containers, or behavior on an existing installation.

## View the verified worker receipt in Hermes

Install [the Hermes plugin](https://github.com/Blabbleu/hermes-proctor) in the intended Linux Hermes profile. As its ordinary user, set `HERMES_HOME` to that profile's home and `RECEIPT` to the verified file transferred from the disposable host. Start with a fresh profile or back up a previous receipt before replacing it. Transfer only this small JSON file, not the ledger, Docker socket or credentials.

```sh
hermes plugins install Blabbleu/hermes-proctor --enable
install -d -m 700 -- "${HERMES_HOME:?}/plugin-data/proctor"
install -m 600 -- "${RECEIPT:?}" "$HERMES_HOME/plugin-data/proctor/receipt.json"
hermes proctor status
```

Check that the displayed job ID, candidate commit and `sample` result match the operator's receipt. This is a local receipt viewer, not a live connection or a signature. The CI workflow compares the complete status payload against the receipt from the same supervisor run. OpenClaw integration is not verified by this test.

## Ordinary-user local fixture

Linux, Python 3.11+, Git and Bash are sufficient:

```sh
python3 examples/first_run.py --receipt /absolute/path/to/a-new-receipt.json
```

This runs the actual mock script and supervisor candidate-freezing methods in a fixed temporary fixture, with a separate checkout and process for its candidate check. It does **not** run the full supervisor lifecycle, Docker, broker, or baseline check. It is not a sandbox and must not be adapted for untrusted workers or projects. The destination is exclusive-create and the temporary candidate objects are deleted on exit.

## Offline regression tests

```sh
python3 -m unittest discover -s tests -p 'test*first_run.py' -v
python3 -m unittest discover -s tests -p 'test_hosted_staged_runtime.py' -v
```

These tests cover the ordinary-user fixture, configuration, cleanup and receipt gates, and staged-package/CLI identity using disposable fixtures. They do not execute the hosted lifecycle. Set `HOME`, `TMPDIR`, `PROCTOR_STATE` and `PROCTOR_ETC` to fresh disposable directories to avoid live state.

Hosted Actions run **48244789666** passed on source revision `d059237a0ccdef7745f9abc1e5419231e9a54d7d` (PR test merge checkout). Its real supervisor job `j1209-4ffe2c` produced candidate `40217b7c643dbb8ce0e75731806cb36ebf3188d8` and the `sample` check passed on that candidate. This is disposable mock-only evidence, not validation of an installation, planner or model-backed job.
