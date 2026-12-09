import unittest
from pathlib import Path

from scripts.check_public_release import inspect_content


class ReadmeImageTest(unittest.TestCase):
    def test_only_reviewed_images_at_original_paths(self):
        root = Path(__file__).resolve().parents[1]
        for name in ('hermes-demo', 'office-floor', 'office-runs'):
            rel = Path('docs/images', name + '.png')
            with self.subTest(path=rel):
                data = (root / rel).read_bytes()
                self.assertTrue(data.startswith(b'\x89PNG\r\n\x1a\n'))
                self.assertEqual(inspect_content(rel, data), [])
                self.assertIn('binary file requires manual review', inspect_content(rel, data + b'x'))
                self.assertIn('binary file requires manual review', inspect_content(rel.with_suffix('.bak'), data))
                self.assertIn('sensitive or private filename', inspect_content(rel, data, (name,)))
