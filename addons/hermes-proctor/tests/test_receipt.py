import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('proctor_adapter', Path(__file__).parents[1] / '__init__.py')
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

class ReceiptTests(unittest.TestCase):
    def test_valid_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = root / 'plugin-data/proctor/receipt.json'
            p.parent.mkdir(parents=True)
            expected = {'schema': 1, 'project': 'proctor-sample', 'job_id': 'job-1', 'candidate_sha': 'a'*40, 'check': 'sample', 'passed': True}
            p.write_text(json.dumps(expected))
            self.assertEqual(plugin.read_receipt(root), expected)

    def test_reject_invalid_receipts(self):
        good = {'schema': 1, 'project': 'proctor-sample', 'job_id': 'job-1', 'candidate_sha': 'a'*40, 'check': 'sample', 'passed': True}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = root / 'plugin-data/proctor/receipt.json'
            p.parent.mkdir(parents=True)
            self.assertRaises(plugin.ReceiptError, plugin.read_receipt, root)
            for key, value in [('schema', True), ('passed', 1), ('project', 'other'), ('check', 'other'), ('candidate_sha', 'x'*40), ('job_id', '\u001b[31m')]:
                bad = dict(good, **{key: value})
                p.write_text(json.dumps(bad))
                with self.subTest(key=key), self.assertRaises(plugin.ReceiptError):
                    plugin.read_receipt(root)
            for raw in ['{"schema":1,"schema":1}', '{', 'x' * 4097, json.dumps(dict(good, extra='secret'))]:
                p.write_text(raw)
                with self.subTest(raw=raw[:25]), self.assertRaises(plugin.ReceiptError):
                    plugin.read_receipt(root)

    def test_symlink_and_fifo_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            parent = root / 'plugin-data/proctor'
            parent.mkdir(parents=True)
            p = parent / 'receipt.json'
            p.symlink_to('/dev/null')
            self.assertRaises(plugin.ReceiptError, plugin.read_receipt, root)
            p.unlink()
            os.mkfifo(p)
            self.assertRaises(plugin.ReceiptError, plugin.read_receipt, root)
            p.unlink()
            parent.rmdir()
            parent.symlink_to('/dev')
            self.assertRaises(plugin.ReceiptError, plugin.read_receipt, root)

if __name__ == '__main__':
    unittest.main()
