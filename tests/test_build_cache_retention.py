import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'build_cache_retention.py'


class RetentionTests(unittest.TestCase):
    def test_error_never_echoes_untrusted_path(self):
        result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--builder', '/secret/location', '--builder-id', 'id'], input='{}', text=True, capture_output=True)
        self.assertNotIn('/secret/location', result.stdout + result.stderr)
        self.assertNotEqual(result.returncode, 0)
        result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--builder', 'test', '--builder-id', 'id', '--unknown=/secret/location'], input='{}', text=True, capture_output=True)
        self.assertNotIn('/secret/location', result.stdout + result.stderr)

    def test_duplicate_json_keys_are_refused(self):
        builder = '{"name":"isolated-ci","id":"builder-123","driver":"docker-container","endpoint":"local","dedicated":false,"dedicated":true}'
        fixture = '{"builder_before":' + builder + ',"builder_after":' + builder + ',"now":"2026-12-01T00:00:00Z","entries":[]}'
        result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--builder', 'isolated-ci', '--builder-id', 'builder-123'], input=fixture, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)

    def test_safety_matrix_and_age_boundary(self):
        builder = {'name': 'isolated-ci', 'id': 'builder-123', 'driver': 'docker-container', 'endpoint': 'local', 'dedicated': True}
        base = {'id': 'a', 'size_bytes': 10, 'last_used_at': '2026-10-31T23:59:59.999999Z', 'shared': False, 'mutable': False, 'in_use': False, 'reclaimable': True}
        entries = [base]
        for index, change in enumerate(({'last_used_at': '2026-11-01T00:00:01Z'}, {'last_used_at': '2026-10-01Z'}, {'last_used_at': None}, {'shared': True}, {'mutable': True}, {'in_use': True}, {'reclaimable': False}, {'shared': None}, {'size_bytes': True}, {'size_bytes': -1}, {'id': 'dup'}, {'id': 'dup'}, {'id': '/path/private'})):
            entries.append(dict(base, id='record-' + str(index), **{k: v for k, v in change.items() if k != 'id'}) | ({'id': change['id']} if 'id' in change else {}))
        entries += [None, {'id': 'incomplete'}]
        fixture = {'builder_before': builder, 'builder_after': builder, 'now': '2026-12-01T00:00:00Z', 'entries': entries}
        result = self.invoke(fixture)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual((data['candidate_count'], data['excluded_count'], data['estimated_reclaimable_bytes']), (1, len(entries) - 1, 10))
        self.assertNotIn('/path/private', result.stdout + result.stderr)

    def invoke(self, fixture, *extra):
        return subprocess.run([sys.executable, '-B', str(SCRIPT), '--builder', 'isolated-ci', '--builder-id', 'builder-123', *extra], input=json.dumps(fixture), text=True, capture_output=True)

    def test_identity_reverification_fails_closed(self):
        base = {'name': 'isolated-ci', 'id': 'builder-123', 'driver': 'docker-container', 'endpoint': 'local', 'dedicated': True}
        for change in ({'name': 'default'}, {'id': 'wrong'}, {'driver': 'docker'}, {'endpoint': 'remote'}, {'dedicated': False}, {'dedicated': 1}):
            with self.subTest(change=change):
                changed = dict(base, **change)
                fixture = {'builder_before': changed, 'builder_after': changed, 'now': '2026-12-01T00:00:00Z', 'entries': []}
                self.assertNotEqual(self.invoke(fixture).returncode, 0)
        fixture = {'builder_before': base, 'builder_after': dict(base, id='other'), 'now': '2026-12-01T00:00:00Z', 'entries': []}
        self.assertNotEqual(self.invoke(fixture).returncode, 0)
        fixture['builder_after'] = dict(base, dedicated=1)
        self.assertNotEqual(self.invoke(fixture).returncode, 0)

    def test_exactly_thirty_days_is_excluded(self):
        builder = {'name': 'isolated-ci', 'id': 'builder-123', 'driver': 'docker-container', 'endpoint': 'local', 'dedicated': True}
        entry = {'id': 'a', 'size_bytes': 10, 'last_used_at': '2026-11-01T00:00:00Z', 'shared': False, 'mutable': False, 'in_use': False, 'reclaimable': True}
        result = self.invoke({'builder_before': builder, 'builder_after': builder, 'now': '2026-12-01T00:00:00Z', 'entries': [entry]})
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)['candidate_count'], 0)

    def test_oversized_input_is_refused(self):
        builder = {'name': 'isolated-ci', 'id': 'builder-123', 'driver': 'docker-container', 'endpoint': 'local', 'dedicated': True}
        fixture = {'builder_before': builder, 'builder_after': builder, 'now': '2026-12-01T00:00:00Z', 'entries': []}
        result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--builder', 'isolated-ci', '--builder-id', 'builder-123'], input=' ' * (1024 * 1024 + 1) + json.dumps(fixture), text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)

    def test_apply_always_refused(self):
        result = self.invoke({}, '--apply')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('preview only', json.loads(result.stdout)['error'])

    def test_preview_selects_only_proven_old_private_immutable_unused_entry(self):
        builder = {'name': 'isolated-ci', 'id': 'builder-123', 'driver': 'docker-container', 'endpoint': 'local', 'dedicated': True}
        entry = {'id': 'record-1', 'size_bytes': 1024, 'last_used_at': '2026-10-01T00:00:00Z', 'shared': False, 'mutable': False, 'in_use': False, 'reclaimable': True}
        fixture = {'builder_before': builder, 'builder_after': builder, 'now': '2026-12-01T00:00:00Z', 'entries': [entry]}
        result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--builder', 'isolated-ci', '--builder-id', 'builder-123'], input=json.dumps(fixture), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data['candidate_count'], 1)
        self.assertEqual(data['estimated_reclaimable_bytes'], 1024)
        self.assertEqual(data['mode'], 'preview-only')
        self.assertIsNone(data['measured_free_bytes_before'])
        self.assertIsNone(data['measured_free_bytes_after'])


class BuildctlExportTests(unittest.TestCase):
    # Synthetic records with the JSON names and units of BuildKit v0.25.2 UsageInfo.
    def invoke_raw(self, raw, *extra):
        return subprocess.run([sys.executable, '-B', str(SCRIPT), '--buildctl-json', '--as-of', '2026-12-01T00:00:00Z', *extra], input=raw, text=True, capture_output=True)

    def test_export_and_nanosecond_age_boundary(self):
        base = {'id': 'a', 'mutable': False, 'inUse': False, 'size': 1024,
                'createdAt': '2026-01-01T00:00:00Z', 'lastUsedAt': '2026-11-01T00:59:59.999999999+01:00',
                'usageCount': 1, 'parents': None, 'description': '', 'recordType': 'regular', 'shared': False}
        records = [base, dict(base, id='boundary', lastUsedAt='2026-11-01T00:00:00Z')]
        result = self.invoke_raw(json.dumps(records))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual((data['candidate_count'], data['excluded_count'], data['estimated_reclaimable_bytes']), (1, 1, 1024))
        self.assertIn('unverified', data['identity_note'].lower())

    def test_export_safety_and_duplicate_records(self):
        base = {'id': 'ok', 'mutable': False, 'inUse': False, 'size': 12, 'lastUsedAt': '2026-01-01T00:00:00Z', 'shared': False}
        changes = [{'shared': True}, {'mutable': True}, {'inUse': True}, {'shared': None},
                   {'mutable': 0}, {'size': -1}, {'size': True}, {'lastUsedAt': None},
                   {'lastUsedAt': '0001-01-01T00:00:00Z'}, {'lastUsedAt': '2026-11-01T00:00:00Z'},
                   {'id': 'duplicate'}, {'id': 'duplicate'}]
        records = [base] + [dict(base, id='r' + str(i), **{k: v for k, v in change.items() if k != 'id'}) | ({'id': change['id']} if 'id' in change else {}) for i, change in enumerate(changes)]
        for field in ('id', 'shared', 'mutable', 'inUse', 'size', 'lastUsedAt'):
            entry = dict(base, id='missing-' + field)
            del entry[field]
            records.append(entry)
        result = self.invoke_raw(json.dumps(records))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((json.loads(result.stdout)['candidate_count'], json.loads(result.stdout)['estimated_reclaimable_bytes']), (1, 12))

    def test_redaction_modes_and_invalid_reference_time(self):
        record = {'id': '/sensitive/id', 'description': '/secret/path', 'size': 5,
                  'lastUsedAt': '2026-01-01T00:00:00-05:00', 'shared': False,
                  'mutable': False, 'inUse': False}
        result = self.invoke_raw(json.dumps([record]))
        self.assertEqual(result.returncode, 0)
        self.assertNotIn('/sensitive', result.stdout + result.stderr)
        self.assertNotIn('/secret', result.stdout + result.stderr)
        self.assertNotEqual(self.invoke_raw('[]', '--builder', 'fake').returncode, 0)
        self.assertNotEqual(self.invoke_raw('[]', '--as-of', 'bad').returncode, 0)

    def test_empty_export_and_invalid_input(self):
        for raw in ('null', '[]'):
            result = self.invoke_raw(raw)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(json.loads(result.stdout)['candidate_count'], 0)
        for raw in ('{}', '[{"id":"x","id":"y"}]', ' ' * (1024 * 1024 + 1)):
            self.assertNotEqual(self.invoke_raw(raw).returncode, 0)
        self.assertNotEqual(self.invoke_raw('[]', '--apply').returncode, 0)


if __name__ == '__main__':
    unittest.main()
