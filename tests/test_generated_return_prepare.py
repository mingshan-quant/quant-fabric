"""Generated returns must match the existing native ledger before signing."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO/'core/producer')]
import refresh_hub_status as H
import supply_core as S
from producer import generated_return_probe as rule
from producer.forward_paper_eligibility import PROBE_KIND


class GeneratedReturnPrepare(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        row = dict(experiment_id='test-rule', record_id='a'*64)
        path = self.root/'test-row.json'
        raw = json.dumps(row).encode()
        path.write_bytes(raw)
        self.ledger = self.root/'records/qfthin_research.jsonl'
        S.append_once(self.ledger, row, 'record_id', row['record_id'])
        self.inputs = dict(
            strategy_class=rule.STRATEGY_CLASS, package_version='TEST',
            eligibility_inputs={'ledger_path': str(self.ledger)},
            execution_probe=dict(experiment_id=row['experiment_id'], origin_trial_record_id=row['record_id'],
                                 purpose=PROBE_KIND, source='TEST_ONLY'),
            generated_return_selection=dict(family='GENERATED_PAST_RETURN_1H', prereg_path=str(path),
                                            prereg_sha256=S.digest(raw), paper_root=str(self.root)))

    def assert_rejected_before_signing(self, reason):
        S.atomic(self.root/'config/forward_prepare.json', self.inputs)
        with patch('pack_new.publish_frozen', side_effect=AssertionError('unexpected sign')) as publish:
            result = H.native_prepare_forward_paper(self.root, signer=object())
        self.assertEqual(result['state'], 'NEEDS_EVIDENCE')
        self.assertEqual(result['missing'], [reason])
        self.assertIsNone(result['package_id'])
        publish.assert_not_called()
        self.assertFalse((self.root/'packages').exists())
        self.assertFalse((self.root/'outbox').exists())

    def test_replaced_or_corrected_trial_stops_at_registration(self):
        with self.ledger.open('ab') as ledger:
            ledger.write(S.canonical(dict(experiment_id='test-rule', correction_of='a'*64)) + b'\n')
        self.assert_rejected_before_signing('prepare_return_current_registration')

    def test_pin_is_verified_before_reading_paper_or_contacting_fee_provider(self):
        self.inputs['generated_return_selection']['prereg_sha256'] = '0'*64
        self.assert_rejected_before_signing('prepare_return_prereg_pin')

    def test_ridge_shadow_cannot_replace_the_registered_rule(self):
        self.inputs['paper_shadow'] = {'selection_id': 'a'*64}
        self.assert_rejected_before_signing('native_return_mixed_selection')

    def test_native_paper_owner_must_match_for_both_empty_and_nonempty_books(self):
        import sqlite3
        from contextlib import closing
        from generated_return_package import _check_owner

        for nonempty in (False, True):
            with self.subTest(nonempty=nonempty), closing(sqlite3.connect(':memory:')) as db:
                db.executescript("""
                    CREATE TABLE KeyValueStore(key TEXT, string_value TEXT);
                    CREATE TABLE trades(id INTEGER PRIMARY KEY);
                    CREATE TABLE orders(id INTEGER PRIMARY KEY);
                    INSERT INTO KeyValueStore VALUES ('qf_generated_return_owner','original');
                """)
                if nonempty:
                    db.execute('INSERT INTO trades VALUES(1)')
                _check_owner(db, 'original')
                with self.assertRaisesRegex(ValueError, 'return_prepare_native_owner'):
                    _check_owner(db, 'other')

    def test_observed_drawdown_stays_bound_to_sampling_start_and_last_closed_mark(self):
        from generated_return_package import _check_sampling_coverage

        sampling = dict(start='2026-11-30T16:00:00Z', end='2026-12-01T16:00:00Z')
        last = dict(last='2026-11-30T17:00:33.824225201Z')
        _check_sampling_coverage(last, sampling, '2026-11-30T17:01:00Z')
        for mark in ('2026-11-30T15:59:59Z', '2026-11-30T17:02:00Z'):
            with self.assertRaisesRegex(ValueError, 'return_prepare_current_paper_observation_missing'):
                _check_sampling_coverage(dict(last=mark), sampling, '2026-11-30T17:01:00Z')
        with self.assertRaisesRegex(ValueError, 'return_prepare_current_paper_observation_missing'):
            _check_sampling_coverage(last, sampling, '2026-11-30T17:05:12Z')

    def test_archived_log_reuses_original_decompressed_bytes(self):
        import gzip
        from generated_return_package import _risk_source

        raw = b'2026-11-30T17:00:33Z original paper log\n'
        path = self.root / 'paper.log.gz'
        path.write_bytes(gzip.compress(raw,mtime=0))
        self.assertEqual(_risk_source('log', dict(path=str(path), sha256=S.file_hash(path))), raw)
        with self.assertRaisesRegex(ValueError, 'return_prepare_equity_original_changed'):
            _risk_source('log', dict(path=str(path), sha256=S.digest(raw)))
