#!/usr/bin/env python3
"""Offline, preview-only BuildKit retention assessment; never invokes Docker."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import re
import sys

IDENTITY = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')


def timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z', value, flags=re.ASCII):
        raise ValueError('invalid timestamp')
    parsed = datetime.fromisoformat(value[:-1] + '+00:00')
    return parsed.astimezone(timezone.utc)


def preview(data, name, builder_id):
    if not all(isinstance(value, str) and IDENTITY.fullmatch(value) for value in (name, builder_id)):
        raise ValueError('invalid builder identity')
    if name.lower() == 'default' or builder_id.lower() == 'default':
        raise ValueError('default builder forbidden')
    if not isinstance(data, dict):
        raise ValueError('invalid input')
    before = data.get('builder_before')
    after = data.get('builder_after')
    expected = {'name': name, 'id': builder_id, 'driver': 'docker-container', 'endpoint': 'local', 'dedicated': True}
    if not isinstance(before, dict) or not isinstance(after, dict) or before != after:
        raise ValueError('builder snapshots differ or are missing')
    if any(before.get(k) != v for k, v in expected.items()) or before.get('dedicated') is not True or after.get('dedicated') is not True:
        raise ValueError('unverified builder identity')
    now = timestamp(data.get('now'))
    entries = data.get('entries')
    if not isinstance(entries, list):
        raise ValueError('invalid entries')
    # Duplicate or malformed IDs cannot establish a unique cache record.
    ids = Counter(e.get('id') for e in entries if isinstance(e, dict) and isinstance(e.get('id'), str))
    count = size = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        rid = entry.get('id')
        amount = entry.get('size_bytes')
        if not isinstance(rid, str) or not IDENTITY.fullmatch(rid) or ids[rid] != 1:
            continue
        if type(amount) is not int or amount < 0:
            continue
        if any(entry.get(k) is not value for k, value in (('shared', False), ('mutable', False), ('in_use', False), ('reclaimable', True))):
            continue
        try:
            last_used = timestamp(entry.get('last_used_at'))
        except (ValueError, TypeError, OverflowError):
            continue
        if last_used >= now - timedelta(days=30):
            continue
        count += 1
        size += amount
    return {'schema_version': 1, 'mode': 'preview-only', 'candidate_count': count,
            'excluded_count': len(entries) - count, 'estimated_reclaimable_bytes': size,
            'measured_free_bytes_before': None, 'measured_free_bytes_after': None,
            'measurement_note': 'Not measured: offline preview performs no cleanup or filesystem measurement.',
            'identity_note': 'Fixture assertions only; no live builder identity was verified.'}


def wire_time(value):
    """Parse Go RFC3339Nano timestamps without losing sub-microsecond precision."""
    if not isinstance(value, str):
        raise ValueError('invalid timestamp')
    match = re.fullmatch(r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})', value, flags=re.ASCII)
    if not match:
        raise ValueError('invalid timestamp')
    zone = match.group(3)
    if zone != 'Z' and (int(zone[1:3]) > 23 or int(zone[4:]) > 59):
        raise ValueError('invalid offset')
    fraction = (match.group(2) or '').ljust(9, '0')
    date = datetime.fromisoformat(match.group(1) + '.' + fraction[:6] + ('+00:00' if zone == 'Z' else zone)).astimezone(timezone.utc)
    return date, int(fraction[6:])


def preview_buildctl(data, as_of):
    if data is None:  # A nil []*UsageInfo serializes to null.
        data = []
    if not isinstance(data, list):
        raise ValueError('expected usage list')
    now, now_ns = wire_time(as_of) if as_of else (datetime.now(timezone.utc), 0)
    cutoff = (now - timedelta(days=30), now_ns)
    ids = Counter(e.get('id') for e in data if isinstance(e, dict) and isinstance(e.get('id'), str))
    count = size = 0
    for entry in data:
        if not isinstance(entry, dict):
            continue
        rid, amount = entry.get('id'), entry.get('size')
        if not isinstance(rid, str) or not rid or ids[rid] != 1:
            continue
        if type(amount) is not int or not 0 <= amount <= 9223372036854775807:
            continue
        if any(entry.get(k) is not False for k in ('shared', 'mutable', 'inUse')):
            continue
        try:
            last_used = wire_time(entry.get('lastUsedAt'))
        except (ValueError, TypeError, OverflowError):
            continue
        if last_used[0] == datetime.min.replace(tzinfo=timezone.utc) or last_used >= cutoff:
            continue
        count += 1
        size += amount
    return {'schema_version': 1, 'mode': 'preview-only', 'candidate_count': count,
            'excluded_count': len(data) - count, 'estimated_reclaimable_bytes': size,
            'measured_free_bytes_before': None, 'measured_free_bytes_after': None,
            'measurement_note': 'Not measured: offline preview performs no cleanup or filesystem measurement.',
            'identity_note': 'Unverified provenance: no live builder identity, ownership, or data authenticity was verified.'}


class RedactedParser(argparse.ArgumentParser):
    def error(self, message):
        print(json.dumps({'error': 'invalid arguments'}))
        self.exit(2)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


def main():
    parser = RedactedParser(description=__doc__)
    parser.add_argument('--builder')
    parser.add_argument('--builder-id')
    parser.add_argument('--buildctl-json', action='store_true', help='read unverified buildctl du JSON export')
    parser.add_argument('--as-of', help='override current time for buildctl preview (RFC3339)')
    parser.add_argument('--apply', action='store_true', help='always refused: apply is not implemented')
    args = parser.parse_args()
    if args.apply:
        print(json.dumps({'error': 'apply unavailable; preview only'}))
        return 2
    try:
        if args.buildctl_json:
            if args.builder is not None or args.builder_id is not None:
                raise ValueError('builder identity cannot be verified')
        elif args.as_of is not None:
            raise ValueError('as-of is for buildctl mode')
        raw = sys.stdin.buffer.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError('input too large')
        data = json.loads(raw, object_pairs_hook=unique_object)
        result = preview_buildctl(data, args.as_of) if args.buildctl_json else preview(data, args.builder, args.builder_id)
    except (ValueError, TypeError, OverflowError, RecursionError, UnicodeError):
        print(json.dumps({'error': 'invalid or unverifiable input; preview refused'}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
