import copy
import contextlib
import hashlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from semantic_custody_r2 import main, projection, strict_json


class CustodyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).parent / 'handoff-semantic-r9-20260929'
        old = strict_json((root / 'receiving.json').read_bytes())
        cls.result = strict_json((root / next(s['member'] for s in old['sources']
                                            if s['member'].endswith('/result.jsonl'))).read_bytes())
        cls.receipt = strict_json((root / next(s['member'] for s in old['sources']
                                             if s['member'].endswith('/receipt.json'))).read_bytes())

    def test_actual_completed_native_is_custody_only(self):
        out = projection(self.result, self.receipt)
        self.assertEqual(out['economic_evidence_delta'], 0)
        self.assertFalse(out['resource_registration'])
        self.assertFalse(out['engineering_acceptance'])
        self.assertFalse(out['economic_execution_authorized'])
        self.assertGreater(out['native_usage']['total'], 0)
        self.assertEqual(out['native_correction'], json.loads(self.result['text']))

    def test_legacy_integer_delta(self):
        result = copy.deepcopy(self.result)
        obj = json.loads(result['text']); obj['economic_delta'] = 0
        result['text'] = json.dumps(obj)
        self.assertEqual(projection(result, self.receipt)['economic_evidence_delta'], 0)

    def test_native_failure_families(self):
        for field, value in [('exit_code', 1), ('exit_code', False), ('session_id', 'wrong')]:
            with self.subTest(field=field, value=value):
                result = copy.deepcopy(self.result); result[field] = value
                with self.assertRaises(ValueError):
                    projection(result, self.receipt)
        for field, value in [('raw_complete', False), ('native_exit_code', 1), ('native_exit_code', False)]:
            with self.subTest(field=field, value=value):
                receipt = copy.deepcopy(self.receipt); receipt['execution'][field] = value
                with self.assertRaises(ValueError):
                    projection(self.result, receipt)

    def test_semantic_mutations_fail_closed(self):
        for field, value in [('schema', 'other'), ('not_engineering_acceptance', False),
                             ('supersedes', 'wrong'), ('economic_delta', True),
                             ('economic_delta', 1), ('economic_delta', {'value': 0}),
                             ('economic_delta', {'value': False, 'basis': 'a', 'not_pnl': 'b'})]:
            with self.subTest(field=field, value=value):
                result = copy.deepcopy(self.result)
                obj = json.loads(result['text']); obj[field] = value
                result['text'] = json.dumps(obj)
                with self.assertRaises(ValueError):
                    projection(result, self.receipt)

    def test_duplicate_and_nonfinite_refused(self):
        for raw in ['{"x":0,"x":1}', '{"x":NaN}', '{"x":Infinity}']:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                strict_json(raw)

    def test_replay_is_identical(self):
        self.assertEqual(projection(self.result, self.receipt), projection(self.result, self.receipt))

    def test_file_receipt_replay_and_mutation(self):
        source = Path(__file__).parent / 'handoff-semantic-r9-20260929'
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / source.name
            shutil.copytree(source, root)
            old_hash = hashlib.sha256((root / 'receiving.json').read_bytes()).hexdigest()
            with contextlib.redirect_stdout(io.StringIO()):
                main(root)
                first = (root / 'semantic-receiving-r2.json').read_bytes()
                main(root)
            self.assertEqual(first, (root / 'semantic-receiving-r2.json').read_bytes())
            self.assertEqual(old_hash, hashlib.sha256((root / 'receiving.json').read_bytes()).hexdigest())
            index = strict_json((root / 'receiving.json').read_bytes())
            member = next(s['member'] for s in index['sources'] if s['member'].endswith('/result.jsonl'))
            path = root / member
            path.write_bytes(path.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'source_integrity_mismatch'):
                main(root)
            self.assertEqual(first, (root / 'semantic-receiving-r2.json').read_bytes())


if __name__ == '__main__':
    unittest.main()
