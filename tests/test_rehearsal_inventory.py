"""Black-box tests for the synthetic, offline inventory preview."""
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'rehearsal_inventory.py'


def sample():
    return {
        'schema_version': 1,
        'inventory_complete': True,
        'backing_chains_complete': True,
        'active_references_complete': True,
        'inactive_references_complete': True,
        'protected_artifacts_complete': True,
        'disks': [
            {'id': 'base', 'backing_id': None, 'type': 'shared_base', 'unused': False},
            {'id': 'mid', 'backing_id': 'base', 'type': 'disposable_leaf', 'unused': True},
            {'id': 'leaf', 'backing_id': 'mid', 'type': 'disposable_leaf', 'unused': True},
            {'id': 'used', 'backing_id': 'base', 'type': 'disposable_leaf', 'unused': False},
            {'id': 'cold', 'backing_id': None, 'type': 'disposable_leaf', 'unused': False},
            {'id': 'rollback', 'backing_id': None, 'type': 'rollback', 'unused': True},
            {'id': 'evidence', 'backing_id': None, 'type': 'evidence', 'unused': True},
            {'id': 'other', 'backing_id': None, 'type': 'other', 'unused': True},
        ],
        'references': [
            {'id': 'ref-active', 'disk_id': 'used', 'state': 'active'},
            {'id': 'ref-inactive', 'disk_id': 'cold', 'state': 'inactive'},
        ],
    }


def run_input(data):
    return subprocess.run([sys.executable, '-B', str(SCRIPT)], input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)


def run_obj(obj):
    return run_input(json.dumps(obj).encode())


class InventoryCLI(unittest.TestCase):
    def test_valid_multilevel_shared_and_inactive_references(self):
        result = run_obj(sample())
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual(out['candidates'], ['leaf'])
        self.assertEqual(out['protected'], ['base', 'cold', 'evidence', 'mid', 'other', 'rollback', 'used'])
        self.assertEqual(out['preview_only'], True)
        self.assertEqual(out['schema_version'], 1)
        self.assertEqual(set(out), {'schema_version', 'preview_only', 'candidates', 'protected'})

    def test_deterministic_order_independent_of_input_order(self):
        first = sample()
        second = copy.deepcopy(first)
        second['disks'].reverse()
        second['references'].reverse()
        self.assertEqual(run_obj(first).stdout, run_obj(second).stdout)

    def assert_closed(self, obj):
        result = run_obj(obj)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b'')
        self.assertNotIn(b'leaf', result.stderr)
        self.assertNotIn(b'/private/path', result.stderr)

    def test_missing_false_or_wrong_type_evidence(self):
        for key in ('inventory_complete', 'backing_chains_complete', 'active_references_complete',
                    'inactive_references_complete', 'protected_artifacts_complete'):
            for val in (False, 1, None):
                with self.subTest(key=key, value=val):
                    obj = sample()
                    obj[key] = val
                    self.assert_closed(obj)
            obj = sample()
            del obj[key]
            self.assert_closed(obj)

    def test_unknown_backing_and_reference(self):
        for field in ('backing', 'reference'):
            obj = sample()
            if field == 'backing':
                obj['disks'][0]['backing_id'] = 'unknown'
            else:
                obj['references'][0]['disk_id'] = 'unknown'
            self.assert_closed(obj)

    def test_cycle_and_self_cycle(self):
        for self_cycle in (False, True):
            obj = sample()
            obj['disks'][0]['backing_id'] = 'base' if self_cycle else 'leaf'
            self.assert_closed(obj)

    def test_strict_types_keys_and_identifiers(self):
        mutations = [
            lambda x: x.update(extra=True),
            lambda x: x.update(schema_version=True),
            lambda x: x['disks'][0].update(type='unknown'),
            lambda x: x['disks'][0].update(unused=1),
            lambda x: x['disks'][0].update(id='/private/path'),
            lambda x: x['disks'][0].update(backing_id=''),
            lambda x: x['disks'][0].update(extra=True),
            lambda x: x['references'][0].update(state='maybe'),
            lambda x: x['references'][0].update(extra=True),
            lambda x: x['disks'].append(copy.deepcopy(x['disks'][0])),
            lambda x: x['references'].append(copy.deepcopy(x['references'][0])),
            lambda x: x['references'][0].update(id='base'),
            lambda x: x['disks'][3].update(unused=True),
        ]
        for mutate in mutations:
            obj = sample()
            mutate(obj)
            with self.subTest(obj=obj):
                self.assert_closed(obj)

    def test_duplicate_json_keys_and_malformed_input(self):
        for data in (b'{"schema_version":1,"schema_version":1}',
                     b'{"x":{"id":"a","id":"b"}}', b'{', b'\xff', b'[]'):
            with self.subTest(data=data):
                result = run_input(data)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b'')

    def test_size_limit(self):
        result = run_input(b' ' * (1024 * 1024 + 1))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b'')

    def test_no_cascade_or_assuming_unreferenced_is_unused(self):
        obj = sample()
        obj['disks'].append({'id': 'not-explicitly-unused', 'backing_id': None,
                             'type': 'disposable_leaf', 'unused': False})
        out = json.loads(run_obj(obj).stdout)
        self.assertEqual(out['candidates'], ['leaf'])
        self.assertIn('mid', out['protected'])
        self.assertIn('not-explicitly-unused', out['protected'])

    def test_documented_synthetic_cli_sample(self):
        payload = (b'{"schema_version":1,"inventory_complete":true,"backing_chains_complete":true,'
                   b'"active_references_complete":true,"inactive_references_complete":true,'
                   b'"protected_artifacts_complete":true,"disks":['
                   b'{"id":"base","backing_id":null,"type":"shared_base","unused":false},'
                   b'{"id":"leaf","backing_id":"base","type":"disposable_leaf","unused":true},'
                   b'{"id":"kept","backing_id":"base","type":"disposable_leaf","unused":false}],'
                   b'"references":[{"id":"ref1","disk_id":"kept","state":"inactive"}]}')
        result = run_input(payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b'{"candidates":["leaf"],"preview_only":true,'
                         b'"protected":["base","kept"],"schema_version":1}\n')

    def test_empty_complete_inventory(self):
        obj = sample()
        obj['disks'] = []
        obj['references'] = []
        out = json.loads(run_obj(obj).stdout)
        self.assertEqual(out['candidates'], [])
        self.assertEqual(out['protected'], [])


if __name__ == '__main__':
    unittest.main()
