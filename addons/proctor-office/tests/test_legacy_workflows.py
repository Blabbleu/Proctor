"""Offline tests: only disposable synthetic registrations, never the live registry."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('legacy_workflows', Path(__file__).parents[1] / 'dashboard/legacy_workflows.py')
legacy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(legacy)


class LegacyWorkflows(unittest.TestCase):
    def setUp(self):
        parent = str(Path.home())
        self.tmp = tempfile.TemporaryDirectory(dir=parent)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'projects'
        self.project = self.root / 'example'
        self.folder = self.project / 'workflows'
        self.folder.mkdir(parents=True)
        (self.project / 'project.toml').write_text('id = "example"\n[roles.backend]\n')
        self.node = {'id': 'first', 'role': 'backend', 'title': 'First task', 'goal': 'A safe descriptive example task', 'accept': ['Verify the output exists'], 'depends_on': []}
        self.write([self.node, dict(self.node, id='second', depends_on=['first'])])
        self.path_patch = patch.object(legacy, '_PROJECTS', self.root)
        self.uid_patch = patch.object(legacy, '_TRUSTED_UID', os.geteuid())
        self.path_patch.start(); self.uid_patch.start()
        self.addCleanup(self.path_patch.stop); self.addCleanup(self.uid_patch.stop)

    def write(self, nodes):
        (self.folder / 'example.json').write_text(json.dumps({'project': 'example', 'nodes': nodes}))

    def test_registered_plan_is_inspectable_without_invented_job_or_eligibility(self):
        result = legacy.inspect_registered()
        self.assertTrue(result['supported'])
        self.assertFalse(result['can_advance'])
        self.assertEqual(len(result['workflows']), 1)
        plan = result['workflows'][0]
        self.assertEqual(plan['project'], 'example')
        self.assertEqual([n['id'] for n in plan['nodes']], ['first', 'second'])
        self.assertEqual(plan['nodes'][1]['depends_on'], ['first'])
        for node in plan['nodes']:
            self.assertEqual(node['eligibility'], 'plan-only')
            self.assertIsNone(node['job_id'])
            self.assertIn('unsupported', node['reason'])

    @unittest.skipUnless(os.geteuid() == 0, 'requires root-owned disposable fixture')
    def test_root_owned_fixed_path_fixture_passes_production_trust_policy(self):
        with patch.object(legacy, '_TRUSTED_UID', 0):
            result = legacy.inspect_registered()
        self.assertTrue(result['supported'], result)
        self.assertEqual(result['workflows'][0]['nodes'][1]['id'], 'second')

    def assert_rejected(self):
        result = legacy.inspect_registered()
        self.assertFalse(result['supported'])
        self.assertEqual(result['workflows'], [])
        self.assertFalse(result['can_advance'])

    def test_invalid_graphs_are_rejected_independently(self):
        cases = [
            [dict(self.node, depends_on=['missing'])],
            [dict(self.node, depends_on=['first'])],
            [self.node, dict(self.node)],
            [dict(self.node, role='unregistered')],
            [dict(self.node, goal='short')],
            [dict(self.node, accept=[])],
            [dict(self.node, depends_on=['first', 'first'])],
            [dict(self.node, extra='not allowed')],
            [],
            [dict(self.node, id='n%d' % i) for i in range(33)],
        ]
        for nodes in cases:
            with self.subTest(nodes=nodes):
                self.write(nodes)
                self.assert_rejected()

    def test_malformed_duplicate_keys_and_project_mismatch(self):
        manifest = self.folder / 'example.json'
        for raw in (b'{', b'{"project":"example","project":"example","nodes":[]}',
                    b'{"project":"other","nodes":[]}', b'\xff'):
            with self.subTest(raw=raw):
                manifest.write_bytes(raw)
                self.assert_rejected()

    def test_final_symlink_rejected(self):
        manifest = self.folder / 'example.json'
        target = self.folder / 'other'
        manifest.rename(target)
        manifest.symlink_to(target)
        self.assert_rejected()

    def test_intermediate_symlink_rejected(self):
        self.folder.rename(self.project / 'actual')
        self.folder.symlink_to(self.project / 'actual', target_is_directory=True)
        self.assert_rejected()

    def test_root_ancestor_symlink_rejected(self):
        alias = Path(self.tmp.name) / 'alias'
        alias.symlink_to(self.root, target_is_directory=True)
        with patch.object(legacy, '_PROJECTS', alias):
            self.assert_rejected()

    def test_hardlinked_manifest_rejected(self):
        os.link(self.folder / 'example.json', Path(self.tmp.name) / 'hardlink')
        self.assert_rejected()

    def test_writable_manifest_and_directory_rejected(self):
        for path in (self.folder / 'example.json', self.folder):
            with self.subTest(path=path):
                mode = path.stat().st_mode
                path.chmod(0o777)
                self.assert_rejected()
                path.chmod(mode)

    def test_oversized_manifest_rejected(self):
        (self.folder / 'example.json').write_bytes(b' ' * (legacy._MAX_FILE + 1))
        self.assert_rejected()

    def test_total_workflow_limit_rejected_not_truncated(self):
        content = (self.folder / 'example.json').read_bytes()
        for i in range(16):
            (self.folder / ('x%d.json' % i)).write_bytes(content)
        self.assert_rejected()

    def test_node_total_limit_rejected_not_truncated(self):
        nodes = [dict(self.node, id='n%d' % i) for i in range(32)]
        self.write(nodes)
        content = (self.folder / 'example.json').read_bytes()
        for i in range(4):
            (self.folder / ('x%d.json' % i)).write_bytes(content)
        self.assert_rejected()

    def test_project_config_mismatch_rejected(self):
        (self.project / 'project.toml').write_text('id = "wrong"\n[roles.backend]\n')
        self.assert_rejected()

    def test_read_does_not_modify_registrations(self):
        files = [self.project / 'project.toml', self.folder / 'example.json']
        before = [(p.read_bytes(), p.stat().st_mode, p.stat().st_mtime_ns) for p in files]
        self.assertTrue(legacy.inspect_registered()['supported'])
        self.assertEqual(before, [(p.read_bytes(), p.stat().st_mode, p.stat().st_mtime_ns) for p in files])

    def test_missing_root_fails_closed(self):
        with patch.object(legacy, '_PROJECTS', self.root / 'missing'):
            self.assert_rejected()


if __name__ == '__main__':
    unittest.main()
