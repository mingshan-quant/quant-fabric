"""Replay exact read-only canonical bytes; SQLite fixture is in memory only."""
import copy
import json
from pathlib import Path
import sqlite3
import unittest

import prepare_governance_5984_correction as correction


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        fixture = json.loads((Path(__file__).parent / 'governance-5984-5985-5987-canonical-projections.json').read_text())
        self.raw = {int(seq): row['raw_utf8'].encode() for seq, row in fixture.items()}
        self.accepted = json.loads(self.raw[5984])
        self.current = json.loads(self.raw[5987])
        self.time = '2026-10-07T11:30:00+00:00'

    def prepare(self):
        return correction.prepare(self.raw[5984], self.raw[5987], corrected_at=self.time)

    def test_actual_field_loss_and_exact_restoration_without_new_acceptance(self):
        late = json.loads(self.raw[5985])
        fields = ('result_id', 'result_status', 'result_details_hash', 'result_summary', 'completed_by',
                  'completed_at', 'result_fence_status', 'producer_attestation_status', 'producer_attestation_hash')
        for key in fields:
            self.assertTrue(self.accepted.get(key), key)
            self.assertFalse(late.get(key), key)
            self.assertFalse(self.current.get(key), key)
        before = copy.deepcopy(self.raw)
        prepared = self.prepare()
        record = prepared['record']
        for key in fields:
            self.assertEqual(record[key], self.accepted[key], key)
        for key in correction.RELEASE_FIELDS:
            if key in self.current:
                self.assertEqual(record[key], self.current[key])
        self.assertFalse(any(key.startswith('_v8_') for key in record))
        self.assertEqual(record['timestamp'], self.time)
        self.assertEqual(record['completed_at'], '2026-10-07T11:01:45.597717+00:00')
        self.assertEqual(prepared['ledger_path'], correction.LEDGER)
        self.assertFalse(record['canonical_correction']['new_result_acceptance'])
        self.assertFalse(record['canonical_correction']['new_attestation'])
        self.assertFalse(record['canonical_correction']['new_execution'])
        self.assertEqual(self.raw, before)

    def test_modified_claim_generation_result_fence_or_installer_refused(self):
        for key, value in (('claim_id', 'other'), ('worker_generation', 'other'), ('result_id', 'invented'),
                           ('result_fence_status', 'legacy_claim_without_fence'),
                           ('task_id', 'qf-ft-upgrade-capacity-20261007-candidate-install-001')):
            changed = dict(self.accepted, **{key: value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                correction.prepare(json.dumps(changed).encode(), self.raw[5987], corrected_at=self.time)

    def test_reformatted_or_new_current_bytes_refused(self):
        for raw in (self.raw[5987] + b'\n', self.raw[5985], json.dumps(self.current, indent=2).encode()):
            with self.assertRaises(ValueError):
                correction.prepare(self.raw[5984], raw, corrected_at=self.time)

    def test_fixed_timestamp_is_deterministic_and_not_backdated(self):
        self.assertEqual(self.prepare(), self.prepare())
        for timestamp in ('2026-10-07T11:00:00+00:00', '2026-10-07T11:30:00'):
            with self.assertRaises(ValueError):
                correction.prepare(self.raw[5984], self.raw[5987], corrected_at=timestamp)

    def database(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE outbox(commit_seq INTEGER, ordinal INTEGER, ledger_path TEXT, payload_json TEXT)')
        for seq, raw in self.raw.items():
            db.execute('INSERT INTO outbox VALUES(?,?,?,?)', (seq, 1 if seq == 5984 else 0, correction.LEDGER, raw.decode()))
        db.commit()
        return db

    def test_transaction_guard_accepts_only_current_5987_and_is_read_only(self):
        db = self.database()
        before = db.total_changes
        db.execute('BEGIN IMMEDIATE')
        correction.guard_precommit(db)
        self.assertEqual(db.total_changes, before)
        db.rollback()
        changed = dict(self.current, timestamp='2026-10-07T11:31:00+00:00')
        db.execute('INSERT INTO outbox VALUES(?,?,?,?)', (5990, 0, correction.LEDGER, json.dumps(changed)))
        with self.assertRaises(ValueError):
            correction.guard_precommit(db)

    def test_guard_head_search_is_bounded_not_a_fullscan_fallback(self):
        db = self.database()
        for seq in range(6000, 6256):
            db.execute('INSERT INTO outbox VALUES(?,?,?,?)', (seq, 0, correction.LEDGER, '{"task_id":"other"}'))
        with self.assertRaisesRegex(ValueError, 'bounded_window'):
            correction.guard_precommit(db)


if __name__ == '__main__':
    unittest.main()
