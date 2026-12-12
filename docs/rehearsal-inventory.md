# Offline rehearsal inventory preview

This standalone standard-library CLI accepts **synthetic inventory JSON on stdin only**. It never discovers or reads disks, virtual machines, paths, or host state, and it performs no retirement or other action. IDs are opaque labels, not paths. The result is a rehearsal preview, **not authority or a deletion plan**. A caller's completeness and unused assertions are not verified against reality; do not supply real inventory or use this output to authorize a real-world operation.

## Exact synthetic example

Run from the project root (no command-line arguments):

```sh
printf '%s\n' '{"schema_version":1,"inventory_complete":true,"backing_chains_complete":true,"active_references_complete":true,"inactive_references_complete":true,"protected_artifacts_complete":true,"disks":[{"id":"base","backing_id":null,"type":"shared_base","unused":false},{"id":"leaf","backing_id":"base","type":"disposable_leaf","unused":true},{"id":"kept","backing_id":"base","type":"disposable_leaf","unused":false}],"references":[{"id":"ref1","disk_id":"kept","state":"inactive"}]}' | /usr/bin/python3 -B scripts/rehearsal_inventory.py
```

Expected stdout:

```json
{"candidates":["leaf"],"preview_only":true,"protected":["base","kept"],"schema_version":1}
```

`leaf` is explicitly unused, disposable, unreferenced and has no children. `base` is a shared backing ancestor and `kept` has an inactive reference. Sorting is deterministic; the preview describes only the supplied snapshot, not subsequent states.

## Input contract

The entire input is one UTF-8 JSON object, at most 1,048,576 bytes, with at most 10,000 disk and reference records combined. No command-line arguments are accepted. Every object must have exactly the specified keys, and duplicate JSON keys anywhere are invalid. All five completeness fields must be the JSON boolean `true`:

- `schema_version`: integer `1` (not a boolean).
- `inventory_complete`: all disks in this synthetic scope are represented.
- `backing_chains_complete`: all direct backing relationships and their transitive ancestors are represented.
- `active_references_complete` and `inactive_references_complete`: all references in both states are represented.
- `protected_artifacts_complete`: shared bases, rollback and evidence artifacts, and other non-disposable artifacts in scope are represented.
- `disks`: array of disk objects, each exactly `{ "id", "backing_id", "type", "unused" }`. `backing_id` is `null` or the ID of another listed disk. `type` is exactly one of `disposable_leaf`, `shared_base`, `rollback`, `evidence`, or `other`. `unused` is an explicit JSON boolean, not an inference from an empty reference list.
- `references`: array of reference objects, each exactly `{ "id", "disk_id", "state" }`. `disk_id` names a listed disk; `state` is exactly `active` or `inactive`. A disk with any reference cannot also claim `unused: true`.

All disk and reference IDs must be unique across both arrays; every ID is 1–64 ASCII letters, digits, underscores, or hyphens. No path strings are accepted as IDs. Empty arrays are valid only with all completeness assertions true. The complete batch is rejected if any relationship is unknown, a cycle exists, an assertion is absent/false, a type or key is invalid, or a limit is exceeded. Errors return a nonzero status, no stdout, and a generic message without echoing input. Duplicate references have distinct IDs, and both active and inactive references protect their target.

## Interpretation and limits

Only disks explicitly typed `disposable_leaf` and marked `unused: true` can be candidates, and only when no disk points to them as a backing disk and no reference points to them. Every backing ancestor, referenced disk, and non-disposable type is protected, as is any disk not explicitly unused. Ancestors remain protected even when their children are candidates: no cascading or hypothetical retirement is assumed. A `disposable_leaf` label on a disk with children does not override protection. The caller must provide accurate, complete positive evidence; the tool cannot validate that evidence and its schema cannot represent every possible real dependency. Nothing here is suitable for live or actual retirement decisions.
