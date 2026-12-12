# Build cache retention: offline preview only

This is an **offline preview**, not an operational garbage collector. It never contacts Docker or BuildKit, reads Docker configuration or credentials, measures a filesystem, or removes anything. It reads bounded JSON from stdin and prints one JSON result; `--apply` always fails. It supports synthetic fixtures and a separate mode for an operator-exported BuildKit inventory. Neither mode verifies the data's origin, builder identity, ownership or freshness. It must not be used as authorization to prune a real builder. The synthetic snapshots and all cache properties are untrusted assertions.

## Why apply is blocked

[Docker's buildx prune reference](https://docs.docker.com/reference/cli/docker/buildx/prune/) says prune operates on the selected builder and supports `until`, `id`, `inuse`, `mutable`, `immutable`, `shared`, and `private` selectors; multiple filters are ANDed. `until` uses a duration such as `720h`. The [buildx du reference](https://docs.docker.com/reference/cli/docker/buildx/du/) describes record fields including last use, shared, mutable, and reclaimability. These capabilities alone do not establish that an operator-supplied builder is dedicated and local, that a cache record remains safe between inspection and deletion, or that reported candidate sizes equal disk space recovered. We have no verified, race-safe live identity/ownership and record revalidation mechanism. Consequently there is no prune command, no global prune, and no cleanup mode here. Enabling one requires a separately reviewed design and live verification on a disposable host; do not infer safety from this offline result.

## Fixture contract and output

Invoke with an explicit non-default builder name and separate ID. Both accept only ASCII letters, digits, `_`, `-`, and `.` (starting with an alphanumeric); `default` is forbidden case-insensitively. The fixture must have matching `builder_before` and `builder_after` objects with the exact supplied `name` and `id`, `driver: "docker-container"`, `endpoint: "local"`, and Boolean `dedicated: true`. This comparison is only fixture consistency, not real-world revalidation. `now` and each `last_used_at` must be UTC timestamps in the form `YYYY-MM-DDTHH:MM:SSZ`, optionally with one to six fractional-second digits before `Z`.

An entry is counted only with a unique syntactically valid `id`, a nonnegative integer `size_bytes`, `shared: false`, `mutable: false`, `in_use: false`, `reclaimable: true`, and last use strictly more than 30 days before `now` (exactly 30 days is excluded). Missing, duplicate, malformed, recent, shared, mutable, in-use and otherwise ambiguous entries are excluded. Estimates sum the fixture sizes and may double-count underlying storage. The output intentionally omits identifiers, paths, and descriptions. `estimated_reclaimable_bytes` is **not a measurement**; `measured_free_bytes_before` and `measured_free_bytes_after` are JSON null because neither free space nor cleanup is measured. A future real apply would need separately measured before/after values on the same relevant filesystem, with failures represented as unknown, not as an estimate.

Example synthetic stdin fixture (not actual Docker output):

```json
{
  "builder_before": {"name":"isolated-ci","id":"builder-123","driver":"docker-container","endpoint":"local","dedicated":true},
  "builder_after": {"name":"isolated-ci","id":"builder-123","driver":"docker-container","endpoint":"local","dedicated":true},
  "now":"2026-12-01T00:00:00Z",
  "entries":[{"id":"record-1","size_bytes":1024,"last_used_at":"2026-10-01T00:00:00Z","shared":false,"mutable":false,"in_use":false,"reclaimable":true}]
}
```

Run the script with `--builder isolated-ci --builder-id builder-123` and supply this fixture on stdin. A successful result reports one candidate and an estimate of 1024 bytes; it does not identify or remove any actual cache. Invalid input or identity returns nonzero and a redacted JSON error. Duplicate JSON keys are rejected. Standard input is limited to 1 MiB.

## Operator-exported BuildKit inventory (unverified)

Separately, an operator can export inventory from a BuildKit daemon they select. This command makes a **live connection** when the operator runs it; the Python preview itself never does. With `buildctl` v0.25.2 and connection options appropriate to the operator's environment, for example:

```sh
umask 077
buildctl --addr "$BUILDKIT_HOST" du --format '{{json .}}' > buildkit-du.json
python3 -B scripts/build_cache_retention.py --buildctl-json < buildkit-du.json
```

Choose and verify the address and credentials independently; do not assume this tool establishes them. The export may contain sensitive descriptions and paths: protect the file under your normal data-handling policy. The preview does not echo record IDs, descriptions, or paths. It reports aggregate counts and estimated bytes only, with unverified provenance and null measurements. Inventory can become stale immediately and the estimate is not actual reclaimable disk space. No live inspection or deletion safety is established. `--builder` and `--builder-id` are not accepted in this mode: they cannot prove identity. `--as-of 2026-12-01T00:00:00Z` optionally supplies a reproducible reference time; otherwise the UTC system clock is used. Incorrect clock or reference time invalidates the age assessment.

The pinned upstream [v0.25.2 command](https://github.com/moby/buildkit/blob/v0.25.2/cmd/buildctl/diskusage.go) applies the template once to the complete `[]*client.UsageInfo`, and its [template helper](https://github.com/moby/buildkit/blob/v0.25.2/cmd/buildctl/common/common.go) JSON-encodes that slice. The [client struct](https://github.com/moby/buildkit/blob/v0.25.2/client/diskusage.go) defines `id`, `mutable`, `inUse`, `size`, `createdAt`, `lastUsedAt`, `usageCount`, `parents`, `description`, `recordType`, `shared`: size is an int64 byte count; times are Go timestamps with up to nine fractional digits and an RFC3339 offset; `lastUsedAt` may be null. An empty nil slice is `null`; an empty array is also accepted. This is not the human-readable `buildx du` format, whose size and time display strings are unsuitable here. Do not add a filter to the export if you want a complete inventory. Source inspection is not proof that a particular export came from this version or daemon.

The raw mode requires a unique nonempty string `id`, nonnegative int64 `size`, explicit Boolean `shared: false`, `mutable: false`, and `inUse: false`, and a nonzero `lastUsedAt` strictly older than 30 days. All occurrences of duplicate IDs are excluded, as are missing, malformed, ambiguous, unknown-size, in-use, shared, mutable, zero-time, recent or exactly-boundary records. BuildKit's displayed reclaimable value is `!inUse`; there is no separate reclaimable field in the upstream JSON struct. Missing last use is not inferred from creation time. Unrecognized fields are ignored, and duplicate JSON keys are rejected. Input is capped at 1 MiB; malformed input or incompatible mode flags fail closed.

## Offline evidence

The unit tests feed clearly synthetic JSON to the Python script as a subprocess, including records shaped like the pinned `UsageInfo` wire fields, byte sizes, nanosecond timestamps, and timezone offsets. They cover the age boundary, shared/mutable/in-use flags, unknown sizes, zero timestamps, malformed and duplicate records, duplicate JSON keys, builder mismatch, refusal of apply, redaction, and the distinction between estimate and unknown measurements. Upstream source was inspected, but Go was unavailable for an upstream-struct serialization check. No live Docker or BuildKit connection was made; the tests do not prove the provenance of an export or deletion safety.

From the checkout, with `ISOLATED_DIR` set to a disposable directory owned by the test user:

```sh
env HOME="$ISOLATED_DIR" TMPDIR="$ISOLATED_DIR" PROCTOR_ETC="$ISOLATED_DIR/etc" PROCTOR_STATE="$ISOLATED_DIR/state" /usr/bin/python3 -B -m unittest discover -s tests -p test_build_cache_retention.py -v
```

The offline tests are fixture-based and do not prove compatibility with a live BuildKit version or actual deletion safety.
