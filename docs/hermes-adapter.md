# Hermes Proctor adapter: pinned local bundle

`addons/hermes-proctor/` contains the MIT-licensed `proctor` plugin from
[Blabbleu/hermes-proctor](https://github.com/Blabbleu/hermes-proctor) commit
`ac343efdfa2a686194c8ef71906d7eda7fb2d4e9`, tree
`9588a7da570d3be61b9ed4db334858841b8def26`. Its source bytes, manifest,
plugin ID, README, upstream tests and license are unchanged. The explicit
bundle allowlist omits the upstream `.github/workflows/first-run.yml` and
`.gitignore`; no workflows are exported.

`scripts/hermes_adapter_catalog.json` is the **local pinned reference artifact**,
not a claim of a published Hermes catalog listing. It records the byte size, SHA-256 and Git blob ID for each of the eight
included files, plus the SHA-256 of the canonical tar. The export script pins
the catalog SHA-256, validates each source file against all three values, and
checks the generated tar against the independently pinned digest
`65cc5109fdfeceeea715ce25fd2da2b7d122f43bc1868fe0dcec5bc2c972abcf`.
The catalog does not contain a second copy of the source bytes. At import, each file
was independently fetched from the public commit's `raw.githubusercontent.com`
URL and compared byte-for-byte with `git cat-file` from the public repository;
the commit tree ID and each Git blob ID were also checked. Neither offline
verification nor export contacts the network. Trust still depends on reviewing
the pinned artifact, script and provenance; this is not a signature or an
independent attestation of the plugin's behavior.

## Verify and export locally

From the Proctor repository root, using Python 3.9+:

```sh
python3 -B scripts/hermes_adapter_export.py verify
python3 -B scripts/hermes_adapter_export.py export --output /tmp/hermes-proctor-pinned.tar
python3 -B scripts/hermes_adapter_export.py verify --archive /tmp/hermes-proctor-pinned.tar
```

Choose a new output path outside `addons/hermes-proctor`; export refuses to
overwrite a file or follow a destination symlink. Each command requires the
source inventory and contents to match the local catalog, including rejection
of unexpected files, empty directories, nonregular files and symlinks. Source
files may have mode 0600 or 0644, accommodating private Git copies without
accepting executable files. `verify --archive` compares every archive byte
with the deterministic tar generated from the validated source bytes (sorted
paths, regular mode 0644, uid/gid 0, empty owner names, mtime 0). Catalog,
source and archive reads are bounded and reject nonregular final path components. To verify a separate copy,
add `--source /path/to/copy` to either command. Generated caches such as
`__pycache__` inside the addon are unexpected files; use `-B` for local Python
invocations. These checks assume a trusted, non-concurrently-changing local
filesystem and do not protect against modification of both the verifier and its
pinned artifact.

## Run the fixed sample and an offline synthetic receipt

The standalone fallback runs as the current user, **outside** the Hermes plugin
host. It needs POSIX and trusted `/usr/bin/git`; it does not require a model,
network, Docker, a Proctor server or credentials. In a private disposable
profile, from the repository root:

```sh
PROFILE=$(mktemp -d)
export HERMES_HOME="$PROFILE"
python3 -I -B addons/hermes-proctor/__init__.py demo
mkdir -p "$PROFILE/plugin-data/proctor"
printf '%s\n' '{"schema":1,"project":"proctor-sample","job_id":"synthetic-1","candidate_sha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","check":"sample","passed":true}' > "$PROFILE/plugin-data/proctor/receipt.json"
python3 -I -B addons/hermes-proctor/__init__.py status
```

The sample prints `PASS: independent committed-content check` and removes its
disposable Git repository. The example status displays a **synthetic operator
claim**, not a real Proctor run or cryptographic proof. The sample and receipt
are separate; the demo does not create or change the receipt. See the bundled
README for the actual operator handoff, profile selection, plugin registration,
security limits and missing/invalid receipt behavior. For the registered CLI
path, the focused test registers the real plugin with a test context and drives
both subcommands against a synthetic profile; it does not require a Hermes
installation.

## Focused offline tests

```sh
python3 -B -m unittest discover -s tests -p 'test_hermes_adapter*.py' -v
```

Tests use temporary local data and cover the pinned blobs and tar digest, exact
and reproducible export, same-size modifications, private modes,
missing/unexpected/symlinked and FIFO source, bounded catalog/archive reads,
no-overwrite, registered demo and exact synthetic receipt output. The plugin is
imported from a temporary copy so test runs without `-B` do not create caches
inside the pinned addon. They invoke the fixed sample, which
creates and removes a temporary Git repository; no network is used.
