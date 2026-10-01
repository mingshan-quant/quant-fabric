import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('window', HERE / 'site_window.py')
window = importlib.util.module_from_spec(spec)
spec.loader.exec_module(window)


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.temp.cleanup)
        window.ROOT = Path(self.temp.name)
        self.ledger = window.ROOT / '14_ledgers'
        self.ledger.mkdir()

    def write(self, lines, quarantined=()):
        (self.ledger / 'tasks.jsonl').write_text('\n'.join(lines) + '\n')
        (self.ledger / 'tasks_quarantine_index.json').write_text(json.dumps({
            'quarantined_lines': [{'line_sha256': hashlib.sha256(s.strip().encode()).hexdigest()}
                                  for s in quarantined]}))

    def test_existing_quarantine_is_explicit(self):
        bad = '"timestamp": "historic"'
        self.write([bad, json.dumps({'task_id': 'a', 'status': 'claimed'})], [bad])
        self.assertEqual([r['task_id'] for r in window.active_tasks()], ['a'])
        self.assertEqual(len(window.TASK_READBACK['excluded_existing_quarantine']), 1)

    def test_new_bad_row_fails_closed(self):
        self.write(['{broken'])
        with self.assertRaises(json.JSONDecodeError):
            window.active_tasks()

    def test_wrapped_json_and_latest_state(self):
        self.write([json.dumps(json.dumps({'task_id': 'a', 'status': 'claimed'})),
                    json.dumps({'task_id': 'a', 'status': 'completed'})])
        self.assertEqual(window.active_tasks(), [])

    def test_nonobject_fails_closed(self):
        self.write(['[]'])
        with self.assertRaises(ValueError):
            window.active_tasks()

    def test_same_bad_prefix_different_bytes_not_ignored(self):
        self.write(['bad-new'], ['bad-old'])
        with self.assertRaises(json.JSONDecodeError):
            window.active_tasks()


if __name__ == '__main__':
    unittest.main()
