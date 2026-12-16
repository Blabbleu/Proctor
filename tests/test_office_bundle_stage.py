import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/office_bundle_stage.py'
OFFICE = ROOT / 'addons/proctor-office'
FILES = ('plugin.yaml', '__init__.py', 'dashboard/manifest.json',
         'dashboard/plugin_api.py', 'dashboard/decision_writer.py',
         'dashboard/legacy_workflows.py', 'desktop/plugin.js')


def make_previous(path):
    for name in FILES:
        dest = path / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b'previous-' + name.encode())
    (path / 'plugin.yaml').write_text('manifest_version: 1\nname: proctor-office\n')
    (path / 'dashboard/manifest.json').write_text('{"name":"proctor-office","api":"plugin_api.py"}')



def snapshot(path):
    return {n: (path / n).read_bytes() for n in FILES}


class OfficeBundleStage(unittest.TestCase):
    def test_private_adapter_source_mode_recorded(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            clone = base / 'checkout'
            for rel in ('scripts/office_bundle_stage.py', 'scripts/hermes_adapter_export.py',
                        'scripts/hermes_adapter_catalog.json'):
                dest = clone / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / rel, dest)
            shutil.copytree(ROOT / 'addons/hermes-proctor', clone / 'addons/hermes-proctor')
            shutil.copytree(OFFICE, clone / 'addons/proctor-office')
            (clone / 'addons/hermes-proctor/__init__.py').chmod(0o600)
            out = base / 'bundle'
            result = subprocess.run([sys.executable, '-B', str(clone / 'scripts/office_bundle_stage.py'),
                                     '--output', str(out)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = json.loads((out / 'manifest.json').read_text())
            self.assertEqual(manifest['source_modes']['candidate/proctor/__init__.py'], 0o600)

    def test_wrong_previous_identity_is_refused_without_output(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            previous = base / 'previous'
            make_previous(previous)
            (previous / 'dashboard/manifest.json').write_text('{"name":"wrong","api":"plugin_api.py"}')
            output = base / 'bundle'
            result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--output', str(output),
                                     '--previous-office', str(previous)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(output.exists())

    def test_clean_and_existing_profiles_stage_candidate_and_rollback(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            previous = base / 'previous-office'
            make_previous(previous)
            profiles = [base / 'clean', base / 'existing']
            for i, profile in enumerate(profiles):
                profile.mkdir(mode=0o700)
                content = (b'{"enabled":["other"],"custom":true}\n' if not i else
                           b'{"enabled":["other","proctor-office"],"custom":true}\n')
                (profile / 'settings.json').write_bytes(content)
                (profile / 'settings.json').chmod(0o640)
            installed = profiles[1] / 'plugins/proctor-office'
            make_previous(installed)
            old_modes = {n: (installed / n).stat().st_mode for n in FILES}
            original = [(p / 'settings.json').read_bytes() for p in profiles]
            modes = [(p / 'settings.json').stat().st_mode for p in profiles]
            bundle = base / 'bundle'
            result = subprocess.run([sys.executable, '-B', str(SCRIPT), '--output', str(bundle),
                                     '--previous-office', str(previous)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(snapshot(bundle / 'candidate/proctor-office'), snapshot(OFFICE))
            self.assertEqual(snapshot(bundle / 'previous/proctor-office'), snapshot(previous))
            manifest = json.loads((bundle / 'manifest.json').read_text())
            self.assertEqual(manifest['navigation_id'], 'proctor-office')
            for name in FILES:
                self.assertEqual(manifest['source_modes']['previous/proctor-office/' + name],
                                 (previous / name).stat().st_mode & 0o7777)
            for name, digest in manifest['sha256'].items():
                self.assertEqual(hashlib.sha256((bundle / name).read_bytes()).hexdigest(), digest)
            self.assertTrue((bundle / 'candidate/proctor/__init__.py').is_file())
            # A fake client models replace-by-ID on disk; it is not Hermes.
            for i, profile in enumerate(profiles):
                target = profile / 'plugins/proctor-office'
                registry = {'proctor-office': target} if i else {}
                def apply(release):
                    source = release / 'proctor-office'
                    for name in FILES:
                        dest = target / name
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes((source / name).read_bytes())
                    registry['proctor-office'] = target
                def apply_adapter():
                    source = bundle / 'candidate/proctor'
                    for path in source.rglob('*'):
                        if path.is_file():
                            dest = profile / 'plugins/proctor' / path.relative_to(source)
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            dest.write_bytes(path.read_bytes())
                    registry['proctor'] = profile / 'plugins/proctor'
                apply_adapter()
                apply_adapter()
                apply(bundle / 'candidate')
                apply(bundle / 'candidate')
                self.assertEqual(set(registry), {'proctor-office', 'proctor'})
                self.assertEqual((profile / 'plugins/proctor/__init__.py').read_bytes(),
                                 (ROOT / 'addons/hermes-proctor/__init__.py').read_bytes())
                self.assertEqual(snapshot(target), snapshot(OFFICE))
                apply(bundle / 'previous')
                self.assertEqual(snapshot(target), snapshot(previous))
                if i:
                    self.assertEqual({n: (target / n).stat().st_mode for n in FILES}, old_modes)
                self.assertEqual((profile / 'settings.json').read_bytes(), original[i])
                self.assertEqual((profile / 'settings.json').stat().st_mode, modes[i])
            renderer = (OFFICE / 'desktop/plugin.js').read_bytes()
            self.assertEqual(renderer.count(b'id: "nav"'), 1)
            self.assertIn(b'const ID = "proctor-office"', renderer)
            self.assertIn(b'ROUTE = "/proctor-office"', renderer)


if __name__ == '__main__':
    unittest.main()
