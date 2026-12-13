#!/usr/bin/env python3
"""Preview disposable synthetic disk leaves; never inspect or modify a host."""
import json
import re
import sys

MAX_INPUT = 1024 * 1024
MAX_RECORDS = 10000
ID = re.compile(r'[A-Za-z0-9_-]{1,64}\Z', re.ASCII)
TOP_KEYS = frozenset(('schema_version', 'inventory_complete',
                      'backing_chains_complete', 'active_references_complete',
                      'inactive_references_complete', 'protected_artifacts_complete',
                      'disks', 'references'))
EVIDENCE = ('inventory_complete', 'backing_chains_complete',
            'active_references_complete', 'inactive_references_complete',
            'protected_artifacts_complete')
DISK_KEYS = frozenset(('id', 'backing_id', 'type', 'unused'))
REFERENCE_KEYS = frozenset(('id', 'disk_id', 'state'))
DISK_TYPES = frozenset(('disposable_leaf', 'shared_base', 'rollback', 'evidence', 'other'))


class InvalidInventory(Exception):
    pass


def fail():
    raise InvalidInventory()


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            fail()
        obj[key] = value
    return obj


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        fail()
    return value


def exact_object(value, keys):
    if type(value) is not dict or value.keys() != keys:
        fail()


def preview(data):
    exact_object(data, TOP_KEYS)
    if type(data['schema_version']) is not int or data['schema_version'] != 1:
        fail()
    if any(data[key] is not True for key in EVIDENCE):
        fail()
    disks, references = data['disks'], data['references']
    if type(disks) is not list or type(references) is not list:
        fail()
    if len(disks) + len(references) > MAX_RECORDS:
        fail()

    all_ids = set()
    by_id = {}
    for disk in disks:
        exact_object(disk, DISK_KEYS)
        disk_id = identifier(disk['id'])
        if disk_id in all_ids:
            fail()
        all_ids.add(disk_id)
        if disk['backing_id'] is not None:
            identifier(disk['backing_id'])
        if not isinstance(disk['type'], str) or disk['type'] not in DISK_TYPES:
            fail()
        if type(disk['unused']) is not bool:
            fail()
        by_id[disk_id] = disk

    parents = set()
    for disk in disks:
        backing = disk['backing_id']
        if backing is not None:
            if backing not in by_id:
                fail()
            parents.add(backing)

    referenced = set()
    for ref in references:
        exact_object(ref, REFERENCE_KEYS)
        ref_id = identifier(ref['id'])
        if ref_id in all_ids:
            fail()
        all_ids.add(ref_id)
        disk_id = identifier(ref['disk_id'])
        if disk_id not in by_id or ref['state'] not in ('active', 'inactive'):
            fail()
        referenced.add(disk_id)
    if any(by_id[disk_id]['unused'] for disk_id in referenced):
        fail()

    # Follow every backing chain iteratively; never assume removal of a child.
    done = set()
    for disk_id in by_id:
        chain = set()
        current = disk_id
        while current is not None and current not in done:
            if current in chain:
                fail()
            chain.add(current)
            current = by_id[current]['backing_id']
        done.update(chain)

    candidates = sorted(disk_id for disk_id, disk in by_id.items()
                        if disk['type'] == 'disposable_leaf' and disk['unused']
                        and disk_id not in referenced and disk_id not in parents)
    candidate_set = set(candidates)
    return {'schema_version': 1, 'preview_only': True, 'candidates': candidates,
            'protected': sorted(set(by_id) - candidate_set)}


def main():
    try:
        if len(sys.argv) != 1:
            fail()
        raw = sys.stdin.buffer.read(MAX_INPUT + 1)
        if len(raw) > MAX_INPUT:
            fail()
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object,
                          parse_constant=lambda _value: fail())
        result = preview(data)
    except (InvalidInventory, ValueError, UnicodeError, RecursionError, TypeError):
        sys.stderr.write('Invalid or incomplete inventory.\n')
        return 1
    sys.stdout.write(json.dumps(result, sort_keys=True, separators=(',', ':')) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
