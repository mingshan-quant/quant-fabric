import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / '10_scripts'))
import research_development_supply as S


class CanonicalRequest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / '14_ledgers').mkdir()
        self.db = sqlite3.connect(self.root / '14_ledgers/v8_canonical_core.sqlite3')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE outbox (ledger_path TEXT, payload_json TEXT, commit_seq INTEGER, ordinal INTEGER)')

    def row(self, name, seq, value, ordinal=0):
        self.db.execute('INSERT INTO outbox VALUES (?,?,?,?)',
            (str(self.root / '14_ledgers' / (name + '.jsonl')), json.dumps(value), seq, ordinal))
        self.db.commit()

    def test_own_rows_below_floor_order_and_exact_identity(self):
        task = 'finite-test-idea-01'
        self.row('tasks', 8, {'task_id': task, 'status': 'FINISHED'})
        self.row('tasks', 2, {'task_id': task, 'status': 'CLAIMED'})
        self.row('tasks', 5, {'task_id': task + '-other', 'nested': {'task_id': task}})
        self.row('evidence_index', 9, {'task_id': task, 'evidence_id': 'original'})
        self.row('evidence_index', 10, {'task_id': 'unrelated', 'graph': {'task_id': task}})
        actual = S.canonical_request(self.root, task, 1000)
        self.assertEqual([r['_v8_commit_seq'] for r in actual['tasks']], [2, 8])
        self.assertEqual([r['evidence_id'] for r in actual['evidence_index']], ['original'])
        self.assertEqual(actual, S.canonical_request(self.root, task, 0))

    def test_excessive_history_fails_closed(self):
        for i in range(101):
            self.row('tasks', i, {'task_id': 'finite-test-01'})
        with self.assertRaisesRegex(ValueError, 'history_limit'):
            S.canonical_request(self.root, 'finite-test-01', 1000)

    def test_invalid_identity_rejected_before_read(self):
        for value in (None, '', '../task', 'bad task', 'x' * 162):
            with self.assertRaisesRegex(ValueError, 'task_identity'):
                S.canonical_request(self.root, value, 0)


if __name__ == '__main__':
    unittest.main()
