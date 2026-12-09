# First run: mock-only

There are two different exercises. Neither installs a service, connects a real project, enables a model, schedules jobs, pushes, or merges.

## Real supervisor on a disposable Linux host

**Hosted execution is pending.** The `Disposable mock supervisor` GitHub Actions workflow is supplied for a fresh hosted Ubuntu runner; a workflow definition is not evidence that the job has passed. Do not run the host test on a production or shared machine. Docker daemon access is root-equivalent.

On a **fresh disposable** Linux VM with Python 3.11+, Git, Docker, `sudo`, `runuser`, and network access to build the runner image, an operator can run from the checkout:

```sh
sudo /usr/bin/python3 examples/hosted_first_run.py \
  --i-understand-this-host-is-disposable \
  --receipt /absolute/path/to/a-new-receipt.json
```

Choose a new file in an existing directory. The command creates temporary system accounts and a group, runs the real supervisor and broker request loop as processes, builds Docker images, and uses an ephemeral local registry, Git source and SQLite database. The supervisor has a private service-owned home; the broker uses a separate root-owned home. The test refuses existing Proctor users, groups, or Docker resources and requires symlink-resistant directory cleanup. It never installs systemd units or touches firewall rules. It removes its accounts, group, job containers and temporary files on ordinary exit. If container cleanup cannot be verified, it retains the workspace instead of recursively deleting it as root. Built images may remain, and interruption can leave resources behind. Destroy the VM afterward. The supervisor invokes its ordinary container and isolation logic, not a test bypass. This exercises the mock path only, not a security audit of production isolation.

The intended path is CLI submission → supervisor tick → broker sync → runner image build and clone → independent baseline container → mock worker container → exported patch and frozen candidate → independent validation container → no-branch publication and `ready_for_review`. Before writing the receipt, the script checks the exact candidate SHA, baseline and candidate check records, three successful attempts, and the candidate's worker-produced change. It fails closed on a missing or mismatched record. The receipt contains only `schema`, `project`, `job_id`, `candidate_sha`, `check` and `passed`. Its SHA is a snapshot of an ephemeral repository, not a commit retained in this checkout. The script prints the JSON for a reproducible handoff; the workflow prints it in the job log and does not upload an artifact. Save it only after a successful run and verify it against the intended job. No GitHub credentials are persisted by checkout.

The broker's request loop is exercised for local sync, but its HTTP gateway and provider credential resolver are not started. Image builds fetch public dependencies; worker and check containers use the supervisor's `network=none`. The host is trusted and the test does not prove isolation against adversarial code, firewall correctness, service installation, planner integration, network restrictions outside those containers, or behavior on an existing installation.

## Ordinary-user local fixture

Linux, Python 3.11+, Git and Bash are sufficient:

```sh
python3 examples/first_run.py --receipt /absolute/path/to/a-new-receipt.json
```

This runs the actual mock script and supervisor candidate-freezing methods in a fixed temporary fixture, with a separate checkout and process for its candidate check. It does **not** run the full supervisor lifecycle, Docker, broker, or baseline check. It is not a sandbox and must not be adapted for untrusted workers or projects. The destination is exclusive-create and the temporary candidate objects are deleted on exit.

## Offline regression tests

```sh
python3 -m unittest discover -s tests -p 'test*first_run.py' -v
```

The command above passed **5 tests** locally; it checks the ordinary-user fixture, configuration and receipt gates. A full isolated `python3 -m unittest discover -s tests -v` run passed **47 tests** before the final Git-command environment hardening. To run the full suite without touching live state, set `HOME`, `TMPDIR`, `PROCTOR_STATE` and `PROCTOR_ETC` to fresh disposable directories. A previous full-suite run without `PROCTOR_STATE` failed on an inaccessible default state path; an isolated run passed. The Docker lifecycle itself remains **TBD until the hosted workflow actually runs**.
