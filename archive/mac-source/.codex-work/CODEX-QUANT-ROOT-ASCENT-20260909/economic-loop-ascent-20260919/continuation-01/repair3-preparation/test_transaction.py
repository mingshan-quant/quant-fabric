import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import transaction as tx


class AtomicIO:
    """Temp-root-only doubles of existing immutable writer and exact CAS."""
    def __init__(self, fail_at=None, timing='after'):
        self.fail_at = fail_at
        self.timing = timing
        self.steps = []
        self.cas_count = 0

    def _event(self, kind, path, fn):
        self.steps.append((kind, str(path)))
        crash = len(self.steps) == self.fail_at
        if crash and self.timing == 'before': raise RuntimeError('INJECTED_CRASH')
        fn()
        if crash and self.timing == 'after': raise RuntimeError('INJECTED_CRASH')

    def frozen(self, path, raw):
        def write():
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                if path.read_bytes() != raw: raise ValueError('IMMUTABLE_CONFLICT')
                return
            temporary = path.with_name('.' + path.name + '.test-temp')
            temporary.write_bytes(raw)
            try: os.link(temporary, path)
            finally: temporary.unlink()
        self._event('frozen', path, write)

    def replace_checked(self, path, before, after):
        def write():
            if path.read_bytes() != before: raise ValueError('CAS_CONFLICT')
            tmp = path.with_name('.test-cas')
            tmp.write_bytes(after)
            if path.read_bytes() != before: raise ValueError('CAS_RACE')
            os.replace(tmp, path)
            self.cas_count += 1
        self._event('cas', path, write)


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='qf-repair3-transaction-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.reg = self.root/'09_configs/research_programs_v1.json'
        self.policy_path = self.root/'11_packages/research_supply'/tx.POLICY_ID/'policy.json'
        self.directory = self.root/'04_reports/repair3-test'
        self.pins = {'active_root_sha256': 'a'*64, 'receiver_sha256': 'b'*64}
        old_ref = {'enabled': True, 'path': '11_packages/research_supply/' + tx.OLD_ID + '/policy.json',
                   'sha256': tx.OLD_SHA}
        before = {'development_supply': old_ref, 'programs': [{'path': 'prior', 'enabled': True}],
                  'other_settings': {'untouched': True}}
        self.before = tx.encoded(before)
        policy = {'policy_id': tx.POLICY_ID, 'expires_at': '2026-09-26T20:41:29.012197+00:00',
            'budget': {'max_proposals': 3, 'max_economic_executions': 4},
            'resource_bound': {'maximum_reserved_worker_seconds': 8100},
            'research_profile': {'required_route_selection_basis': 'TEST_REVIEWED_FINAL_ROUTE_NO_PROVIDER_CHANGE'}}
        self.policy = tx.encoded(policy)
        identity = tx.sha(json.dumps(policy, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode())
        new_ref = dict(old_ref, path='11_packages/research_supply/' + tx.POLICY_ID + '/policy.json',
                       sha256=tx.sha(self.policy))
        after = copy.deepcopy(before); after['development_supply'] = new_ref
        self.after = tx.encoded(after)
        prepared = {'status': 'CANDIDATE_ONLY_NOT_ACTIVATED', 'policy': policy,
            'policy_file_sha256': tx.sha(self.policy), 'policy_identity_sha256': identity,
            'budget_remaining': {'proposals': 3, 'economic': 4, 'worker_seconds': 8100},
            'expires_at': policy['expires_at'], 'helper_before_addition_sha256': 'c'*64}
        self.prepared = tx.encoded(prepared)
        receipt = {'status': 'SAME_ALLOCATION_REPAIR3_ACTIVE', 'old_policy': old_ref,
            'new_policy': new_ref, 'registry_before_sha256': tx.sha(self.before),
            'registry_after_sha256': tx.sha(self.after), 'policy_identity': identity,
            'reservation_refunded': False, 'direct_dispatch': False, 'economic_acceptance': False,
            'total_failed_reservations_retained': 3,
            'expiry_unchanged': policy['expires_at']}
        self.receipt = tx.encoded(receipt)
        self.reg.parent.mkdir(parents=True); self.reg.write_bytes(self.before)
        self.plan = self.build()

    def build(self, **changes):
        args = dict(registry_path=self.reg, policy_path=self.policy_path, transaction_dir=self.directory,
                    before=self.before, after=self.after, prepared=self.prepared, receipt=self.receipt,
                    policy=self.policy, pins=self.pins)
        args.update(changes)
        return tx.build_plan(**args)

    def run_tx(self, io=None, recovery=False, **changes):
        io = io or AtomicIO()
        args = dict(registry_path=self.reg, policy_path=self.policy_path, transaction_dir=self.directory,
                    pins=self.pins, frozen=io.frozen, replace_checked=io.replace_checked,
                    expected_plan_sha256=tx.sha(self.plan))
        if not recovery: args['plan_raw'] = self.plan
        args.update(changes)
        return tx.apply_or_recover(**args)

    def assert_done(self):
        self.assertEqual(self.policy_path.read_bytes(), self.policy)
        self.assertEqual((self.directory/'receipt.json').read_bytes(), self.receipt)
        self.assertEqual((self.directory/'transaction-plan.json').read_bytes(), self.plan)

    def test_success_plan_first_and_exact_final_route_bytes(self):
        io = AtomicIO()
        result = self.run_tx(io)
        self.assertEqual(io.steps[0][1], str(self.directory/'transaction-plan.json'))
        self.assertEqual(io.cas_count, 1)
        self.assertEqual(self.reg.read_bytes(), self.after)
        self.assert_done()
        self.assertFalse(result['allocation_recomputed'])
        self.assertFalse(result['direct_dispatch'])

    def test_interruption_before_and_after_every_step_recovers(self):
        # Seven durable mutations: plan, before, after, prepared, policy, CAS, receipt.
        for timing in ('before', 'after'):
            for step in range(1, 8):
                with self.subTest(timing=timing, step=step):
                    case = TransactionTests('test_success_plan_first_and_exact_final_route_bytes')
                    case.setUp()
                    try:
                        failing = AtomicIO(step, timing)
                        with self.assertRaisesRegex(RuntimeError, 'INJECTED_CRASH'): case.run_tx(failing)
                        plan_exists = (case.directory/'transaction-plan.json').exists()
                        recovery_io = AtomicIO()
                        with patch.object(tx, 'build_plan', side_effect=AssertionError('NO_REALLOCATION')):
                            result = case.run_tx(recovery_io, recovery=plan_exists)
                        case.assert_done()
                        self.assertEqual(case.reg.read_bytes(), case.after)
                        self.assertEqual(failing.cas_count + recovery_io.cas_count, 1)
                        self.assertFalse(result['reservation_refunded'])
                    finally: case.doCleanups()

    def test_after_cas_no_receipt_preserves_later_program_changes(self):
        with self.assertRaises(RuntimeError): self.run_tx(AtomicIO(6))
        current = tx.load(self.reg.read_bytes())
        current['programs'] = [{'path': 'prior', 'enabled': False}, {'path': 'newer', 'enabled': True}]
        current['new_governance_setting'] = {'value': 'legitimate-later-change'}
        later = tx.encoded(current); self.reg.write_bytes(later)
        io = AtomicIO(); result = self.run_tx(io, recovery=True)
        self.assertEqual(self.reg.read_bytes(), later)
        self.assertEqual(io.cas_count, 0)
        self.assertTrue(result['later_registry_changes_preserved'])
        self.assertNotEqual(result['observed_registry_sha256'], result['planned_registry_after_sha256'])
        self.assert_done()

    def test_completed_replay_no_cas_no_new_allocation(self):
        self.run_tx()
        io = AtomicIO(); result = self.run_tx(io, recovery=True)
        self.assertEqual(io.cas_count, 0)
        self.assertEqual(result['status'], 'TRANSACTION_ALREADY_APPLIED_RECONCILED')
        self.assert_done()

    def test_foreign_policy_ref_rejected_without_any_mutation(self):
        with self.assertRaises(RuntimeError): self.run_tx(AtomicIO(1))
        foreign = tx.load(self.before); foreign['development_supply']['sha256'] = 'f'*64
        raw = tx.encoded(foreign); self.reg.write_bytes(raw)
        io = AtomicIO()
        with self.assertRaisesRegex(ValueError, 'FOREIGN_REGISTRY_REFERENCE'): self.run_tx(io, recovery=True)
        self.assertEqual(io.steps, [])
        self.assertEqual(self.reg.read_bytes(), raw)

    def test_old_reference_with_other_changes_is_not_exact_preimage(self):
        with self.assertRaises(RuntimeError): self.run_tx(AtomicIO(1))
        changed = tx.load(self.before); changed['programs'].append({'path': 'later'})
        self.reg.write_bytes(tx.encoded(changed))
        with self.assertRaisesRegex(ValueError, 'FOREIGN_REGISTRY_REFERENCE'): self.run_tx(recovery=True)

    def test_active_policy_wrong_bytes_or_missing_fail(self):
        self.run_tx()
        self.policy_path.write_bytes(self.policy + b' ')
        io = AtomicIO()
        with self.assertRaisesRegex(ValueError, 'IMMUTABLE_CONFLICT'): self.run_tx(io, recovery=True)
        self.assertEqual(io.steps, [])
        self.policy_path.unlink()
        with self.assertRaisesRegex(ValueError, 'ACTIVE_POLICY_BYTES'): self.run_tx(io, recovery=True)
        self.assertEqual(io.steps, [])

    def test_immutable_audit_conflict_fails_before_write(self):
        with self.assertRaises(RuntimeError): self.run_tx(AtomicIO(2))
        (self.directory/'registry.preimage.json').write_bytes(b'corrupted')
        io = AtomicIO()
        with self.assertRaisesRegex(ValueError, 'IMMUTABLE_CONFLICT'): self.run_tx(io, recovery=True)
        self.assertEqual(io.steps, [])
        self.assertEqual(self.reg.read_bytes(), self.before)

    def test_plan_content_hash_mutation_and_out_of_band_digest(self):
        self.directory.mkdir(parents=True)
        plan = tx.load(self.plan); plan['blobs']['policy']['sha256'] = '0'*64
        (self.directory/'transaction-plan.json').write_bytes(tx.encoded(plan))
        with self.assertRaisesRegex(ValueError, 'PLAN_EXPECTED_HASH'): self.run_tx(recovery=True)
        with self.assertRaisesRegex(ValueError, 'PLAN_CONTENT_HASH_policy'):
            self.run_tx(recovery=True, expected_plan_sha256=None)

    def test_new_plan_cannot_replace_original_recovery_intent(self):
        with self.assertRaises(RuntimeError): self.run_tx(AtomicIO(1))
        with self.assertRaisesRegex(ValueError, 'RECOVERY_PLAN_CHANGED'):
            self.run_tx(plan_raw=self.plan + b' ')

    def test_root_receiver_or_target_path_conflict(self):
        with self.assertRaises(RuntimeError): self.run_tx(AtomicIO(1))
        for key in self.pins:
            pins = dict(self.pins); pins[key] = 'f'*64
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'PINS_CHANGED'):
                self.run_tx(recovery=True, pins=pins)
        with self.assertRaisesRegex(ValueError, 'REGISTRY_PATH_SCOPE'):
            self.run_tx(recovery=True, registry_path=self.root/'09_configs/foreign.json')

    def test_unplanned_existing_partial_state_not_auto_adopted(self):
        self.directory.mkdir(parents=True)
        (self.directory/'registry.preimage.json').write_bytes(self.before)
        with self.assertRaisesRegex(ValueError, 'UNPLANNED_PRIOR_MUTATIONS'): self.run_tx()

    def test_killed_first_atomic_plan_write_temp_is_preserved_not_adopted(self):
        self.directory.mkdir(parents=True)
        orphan = self.directory/'.transaction-plan.json.interrupted'
        orphan.write_bytes(b'unfinished nonauthoritative plan bytes')
        self.run_tx()
        self.assertEqual(orphan.read_bytes(), b'unfinished nonauthoritative plan bytes')
        self.assert_done()

    def test_missing_plan_cannot_recreate_intent_after_active_cas(self):
        self.run_tx()
        (self.directory/'transaction-plan.json').unlink()
        with self.assertRaisesRegex(ValueError, 'UNPLANNED_PRIOR_MUTATIONS'): self.run_tx()

    def test_success_receipt_plus_explicit_rollback_not_reactivated(self):
        self.run_tx(); self.reg.write_bytes(self.before)
        with self.assertRaisesRegex(ValueError, 'REGISTRY_ROLLED_BACK'): self.run_tx(recovery=True)

    def test_registry_race_at_cas_fails_without_overwriting_foreign(self):
        io = AtomicIO()
        def racing(path, before, after):
            value = tx.load(before); value['development_supply']['sha256'] = 'f'*64
            path.write_bytes(tx.encoded(value))
            io.replace_checked(path, before, after)
        with self.assertRaisesRegex(ValueError, 'CAS_CONFLICT'): self.run_tx(io, replace_checked=racing)
        self.assertEqual(tx.load(self.reg.read_bytes())['development_supply']['sha256'], 'f'*64)
        self.assertFalse((self.directory/'receipt.json').exists())

    def test_final_prepared_receipt_and_unrelated_registry_bindings(self):
        for target in ('prepared', 'receipt', 'after'):
            value = tx.load(getattr(self, target))
            if target == 'prepared': value['policy_file_sha256'] = 'f'*64
            if target == 'receipt': value['reservation_refunded'] = True
            if target == 'after': value['programs'] = []
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.build(**{target: tx.encoded(value)})

    def test_symlink_rejected_no_alias_writes(self):
        other = self.reg.with_name('other.json'); other.write_bytes(self.before)
        self.reg.unlink(); self.reg.symlink_to(other)
        with self.assertRaisesRegex(ValueError, 'SYMLINK'): self.run_tx()
        self.assertFalse(self.directory.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
