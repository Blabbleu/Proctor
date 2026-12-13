# Hermes Proctor

Run a fixed local sample and view an operator-provided Proctor sample receipt. The two are **separate**: the demo does not create or modify a supervisor receipt, and `status` does not report demo results. Neither command starts Proctor, Docker, a scheduler, a model, a background job, or a network service. No credentials or elevated privileges are needed.

## Install

On a Linux machine with [Hermes](https://hermes-agent.nousresearch.com/docs/getting-started/installation) and `/usr/bin/git`, run as your regular user:

```sh
hermes plugins install Blabbleu/hermes-proctor --enable
hermes proctor demo
```

Expected result: a candidate commit followed by `PASS: independent committed-content check`. No API key or separate Proctor server is needed for this sample. For a named profile, put `-p PROFILE` after `hermes` on both commands. For a reproducible install, add `--ref FULL_COMMIT_SHA` to the install command. Native plugins run with the user's authority; review the source before enabling it. This is a Git install, not a marketplace listing. To remove it, use `hermes plugins remove proctor`.

## Run the local sample

```sh
hermes proctor demo
hermes proctor status
```

The demo uses a bundled fixed Python worker to write a fixed text file, commits it to a new temporary Git repository, then invokes a **separate bundled checker process** that reads the committed Git tree and validates its exact filename, regular-file mode and contents. It prints the actual commit SHA and check result. The temporary repository is removed on exit, so the SHA identifies that ephemeral run, not a durable artifact. The sample accepts no code, commands or paths from the user. It is **not a sandbox for arbitrary code**, an independent Proctor supervisor run, or a supervisor receipt.

The demo requires POSIX, Python 3 and trusted `/usr/bin/git`. It runs with the ordinary user's privileges. Each child receives a newly constructed environment without inherited credentials, Git configuration, SSH agent or user PATH; Git system/global config and templates are disabled, hooks point to an empty private directory, and no remote operation is invoked. The checker has its own fixed expectation rather than trusting worker output. There are no background processes. This is a narrowly scoped demo, not a security boundary against an attacker who can alter the plugin files, Python, Git, or the user's account.

`status` reports a missing receipt and exits 1 until a trusted operator provides one. A valid receipt is an operator claim, **not a cryptographic attestation, live health check, or independent proof of a worker run**.

### Host-isolation fallback

Hermes skips `register_cli_command` when `plugins.isolation: host`; do not change isolation just to run this plugin. Use the bundled standalone entry point instead (set `HERMES_HOME` to the exact home in which you installed the files):

```sh
python3 -I "$HERMES_HOME/plugins/proctor/__init__.py" demo
python3 -I "$HERMES_HOME/plugins/proctor/__init__.py" status
```

This script runs as your user directly, outside the Hermes plugin host. Its `status` uses `HERMES_HOME` (or `~/.hermes` if unset); it cannot infer a `hermes -p` selection, so set `HERMES_HOME` explicitly for a named profile. It has the same filesystem permissions as your user. Host isolation therefore does **not** isolate this fallback.

## Operator handoff

Refer to `docs/first-run.md` in the Blabbleu/Proctor repository for the operator procedure when available. Obtain a **trusted, sanitized regular JSON file** from the operator, never a live database, secret, log, credential or arbitrary job output. Ensure the intended Hermes home and its `plugin-data` and `proctor` directories are private and controlled by the same user, not symlinks. Set `HERMES_HOME` to that exact home and `RECEIPT` to the trusted file. As that user, hand it off with one command:

```sh
install -d -m 700 -- "$HERMES_HOME/plugin-data/proctor" && install -m 600 -- "$RECEIPT" "$HERMES_HOME/plugin-data/proctor/receipt.json"
```

The handoff overwrites the previous receipt; preserve it first if needed. The operator must verify the source and protect the destination from concurrent modifications. The plugin does not copy or authenticate the receipt. Run `hermes proctor status` using that home, or the fallback above.

## Receipt contract

UTF-8 JSON, maximum 4096 bytes, regular file at exactly `<active Hermes home>/plugin-data/proctor/receipt.json`. The home, each directory component and the file must not be symlinks. The object has exactly these fields, with no duplicates:

- `schema`: integer `1`, not boolean.
- `project`: string `proctor-sample`.
- `job_id`: 1–128 ASCII letters, digits, `.`, `_` or `-`; starts with a letter or digit.
- `candidate_sha`: a string of exactly 40 hexadecimal digits.
- `check`: string `sample`.
- `passed`: boolean `true`.

Unknown fields are rejected to avoid inadvertently displaying extra state. Missing, malformed, oversized, symlinked and non-regular receipts produce a generic error without echoing contents. Valid output contains only these six fields; do not put secrets in them. POSIX secure `openat`/no-follow support is required; unsupported platforms fail closed. The reader does not establish freshness or source identity, and does not protect against a user who can alter the profile or receipt.

## Development and catalog submission

Run `python3 -m unittest discover -s tests -v`, `hermes plugins validate .`, and `hermes plugins doctor . --ci`; also exercise the demo and missing and valid receipts in a fresh isolated `HERMES_HOME`. The plugin has no pip dependencies. The catalog scanner checks code statically; its findings are not a sandbox or a substitute for review.

Catalog submission requires a public repository, an immutable reviewed commit and a pull request adding an entry under Hermes `plugin-catalog/`, with the actual full SHA, community tier, appropriate category, maintainer, repo and accurate capability disclosures. Follow the [catalog rules](https://hermesagent.com/docs/user-guide/features/plugin-catalog) and pass admission checks. Listing is not automatic.
