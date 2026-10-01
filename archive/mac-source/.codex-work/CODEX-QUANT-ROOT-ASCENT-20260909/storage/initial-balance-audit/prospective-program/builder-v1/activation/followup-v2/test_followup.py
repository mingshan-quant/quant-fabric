import copy
from datetime import datetime, timezone
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import enable_v7 as e

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("frozen_tests", HERE.parent / "test_enable.py")
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
NATIVE = {'TERMINAL': {'completed', 'accepted', 'failed', 'partial', 'superseded', 'stale', 'stale_claim', 'archived'},
          'ACTIVE': {'pending', 'claimed', 'running', 'need_worker_upgrade'}}


class Tests(old.Tests):
    def setUp(self):
        original_temp = tempfile.TemporaryDirectory
        with patch.object(old.tempfile, 'TemporaryDirectory', side_effect=lambda **kwargs: original_temp(dir=HERE, prefix='fixture-')):
            super().setUp()
        (self.root / '10_scripts').mkdir()
        raw = ('TERMINAL = ' + repr(NATIVE['TERMINAL']) + '\nACTIVE = ' + repr(NATIVE['ACTIVE']) + '\nraise RuntimeError("DO_NOT_EXECUTE_POLICY")\n').encode()
        (self.root / e.POLICY).write_bytes(raw)
        self.api.lifecycle_policy_sha256 = e.sha(raw)

    def stale(self, **kwargs):
        row = dict(self.rows[0], id='old-unrelated-research', status='stale_claim',
                   lease_expires_at='2026-09-02T06:00:00+00:00', program='other-lineage')
        row.update(kwargs)
        self.rows.append(row)
        return row

    def test_original_raw_failure_reproduced(self):
        self.stale()
        with self.assertRaisesRegex(ValueError, 'competing_economic_attempt'):
            e.original_recount(self.rows, 'baseline', self.api.dispatch.classify_task_risk)

    def test_native_expired_claim_not_active_or_economic_rejection(self):
        self.stale(seq=1438)
        self.stale(id='old-second-research', seq=1959, lease_expires_at='2026-09-06T02:51:00+00:00')
        result = self.run_helper()['canonical_recount']
        self.assertEqual(result['consumed_attempts'], 3)
        self.assertEqual(len(result['expired_claims']), 2)
        self.assertFalse(result['retry_authorized'])
        self.assertFalse(result['scheduling_terminality_is_economic_rejection'])
        self.assertEqual((self.root / e.REGISTRY).read_bytes(), self.original)

    def test_expired_root_lineage_still_charged(self):
        self.stale(id='root-ascent-extra')
        self.assertEqual(self.run_helper()['canonical_recount']['consumed_attempts'], 4)

    def test_missing_future_naive_invalid_expiry_blocks(self):
        for expiry in (None, '', 'bad', '2099-01-01T00:00:00Z', '2026-09-02T06:00:00'):
            with self.subTest(expiry=expiry):
                row = self.stale(lease_expires_at=expiry)
                with self.assertRaisesRegex(ValueError, 'expiry_unproven'): self.run_helper()
                self.rows.remove(row)

    def test_retry_new_pending_or_reclaimed_same_id_blocks(self):
        row = self.stale()
        for status in ('pending', 'claimed', 'running', 'need_worker_upgrade', 'DEDUPED', 'unknown'):
            with self.subTest(status=status):
                newer = dict(row, status=status, seq=3000)
                self.rows.append(newer)
                with self.assertRaisesRegex(ValueError, 'competing_economic_attempt'): self.run_helper()
                self.rows.remove(newer)

    def test_native_policy_hash_drift_blocks(self):
        (self.root / e.POLICY).write_bytes(b'TERMINAL = {"stale_claim"}')
        with self.assertRaisesRegex(ValueError, 'CAS'): self.run_helper()

    def test_native_policy_omitting_stale_still_blocks(self):
        self.stale()
        native = copy.deepcopy(NATIVE)
        native['TERMINAL'].remove('stale_claim')
        with self.assertRaisesRegex(ValueError, 'competing_economic_attempt'):
            e.recount(self.rows, 'baseline', self.api.dispatch.classify_task_risk, native, datetime.now(timezone.utc))

    def test_worker_stage_failure_still_blocks_after_stale_resolution(self):
        self.stale()
        self.gate.update(dispatch_eligible=False, decision='BLOCK', blockers=['STAGE_FAILED'])
        with self.assertRaisesRegex(ValueError, 'worker_dispatch_gate_not_allow'): self.run_helper(True)
        self.assertEqual((self.root / e.REGISTRY).read_bytes(), self.original)

    def test_reopened_claim_after_preview_blocks_commit(self):
        row = self.stale()
        original_ingest = self.api.ingest
        def ingest(*args, **kwargs):
            result = original_ingest(*args, **kwargs)
            self.rows.append(dict(row, status='pending', seq=3000))
            return result
        self.api.ingest = ingest
        with self.assertRaisesRegex(ValueError, 'competing_economic_attempt'): self.run_helper(True)
        self.assertEqual((self.root / e.REGISTRY).read_bytes(), self.original)

    def test_policy_changed_during_preview_blocks_commit(self):
        original_ingest = self.api.ingest
        def ingest(*args, **kwargs):
            result = original_ingest(*args, **kwargs)
            (self.root / e.POLICY).write_bytes(b'changed')
            return result
        self.api.ingest = ingest
        with self.assertRaisesRegex(ValueError, 'CAS'): self.run_helper(True)
        self.assertEqual((self.root / e.REGISTRY).read_bytes(), self.original)


if __name__ == '__main__':
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    report = {'status': 'PASS' if result.wasSuccessful() else 'FAIL', 'tests': result.testsRun,
              'output': stream.getvalue(), 'scope': 'Local synthetic API/registry/locks plus SQLite; no live enable or economic evidence'}
    (HERE / 'TEST_RESULTS.json').write_bytes(e.encoded(report))
    print(json.dumps(report))
    raise SystemExit(not result.wasSuccessful())
