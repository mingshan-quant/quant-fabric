"""Registry-only CAS failure injection. No network, production or model calls."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from test_reopen import Fixture, supply, contract
import main_adapter as adapter
import transaction as tx


class TransactionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='qf-material-tx-'); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name); self.registry = self.root/'registry.json'; self.out = self.root/'transaction'
        self.before_value = {'programs': [{'name': 'original', 'enabled': True}], 'other': 1,
                             'development_supply': {'enabled': True, 'path': 'policy.json', 'sha256': 'a'*64}}
        self.before = tx.encoded(self.before_value); self.registry.write_bytes(self.before)
        self.ref = {'path': 'descriptor.json', 'sha256': 'b'*64}; self.pins = {'root': 'test'}
        self.plan = tx.build_plan(self.before, self.ref, {'target_sequence': 2}, self.pins)
        self.common = dict(registry_path=self.registry, transaction_dir=self.out, pins=self.pins,
                           frozen=supply.frozen, replace_checked=supply.replace_checked)
        self.checks = 0

    def check(self, plan):
        self.checks += 1
        self.assertEqual(plan['before']['sha256'], tx.sha(self.before))

    def apply(self, **kwargs):
        args = dict(self.common, plan_raw=self.plan, before_cas=self.check); args.update(kwargs)
        return tx.apply_or_recover(**args)

    def test_only_pointer_cas_then_zero_cas_replay(self):
        result = self.apply(); self.assertTrue(result['cas_performed'])
        after = json.loads(self.registry.read_bytes()); expected = copy.deepcopy(self.before_value)
        expected['development_supply']['material_reopen'] = self.ref; self.assertEqual(after, expected)
        self.assertFalse(self.apply()['cas_performed']); self.assertEqual(self.checks, 1)

    def test_crash_after_every_immutable_step_recovers(self):
        for name in ('plan.json', 'registry.preimage.json', 'selection-proof.json', 'receipt.json'):
            with self.subTest(step=name):
                self.setUp()
                def crash(path, raw):
                    supply.frozen(path, raw)
                    if path.name == name: raise RuntimeError(name)
                with self.assertRaisesRegex(RuntimeError, name): self.apply(frozen=crash)
                result = self.apply()
                self.assertEqual(json.loads(self.registry.read_bytes())['development_supply']['material_reopen'], self.ref)
                self.assertTrue((self.out/'receipt.json').exists())

    def test_cas_completed_without_receipt_keeps_later_program_update(self):
        def crash(path, before, after):
            supply.replace_checked(path, before, after); raise RuntimeError('AFTER_CAS')
        with self.assertRaisesRegex(RuntimeError, 'AFTER_CAS'): self.apply(replace_checked=crash)
        later = json.loads(self.registry.read_bytes()); later['programs'] = [{'name': 'newer', 'enabled': True}]
        self.registry.write_bytes(tx.encoded(later))
        def no_rebudget(_): raise AssertionError('recovery must not evaluate fresh budget or idle')
        result = self.apply(before_cas=no_rebudget)
        self.assertFalse(result['cas_performed']); self.assertTrue(result['later_registry_fields_preserved'])
        self.assertEqual(json.loads(self.registry.read_bytes()), later)

    def test_pre_cas_failure_plan_preserved_no_mutation(self):
        def fail(_): raise ValueError('NEW_REQUEST_OR_REVOCATION')
        with self.assertRaisesRegex(ValueError, 'NEW_REQUEST'): self.apply(before_cas=fail)
        self.assertEqual(self.registry.read_bytes(), self.before)
        self.assertTrue((self.out/'plan.json').exists()); self.apply()

    def test_foreign_policy_pointer_or_revocation_fail_no_overwrite(self):
        self.apply()
        selected = json.loads(self.registry.read_bytes())
        for key, value in (('sha256', 'f'*64), ('material_reopen', {'path': 'other', 'sha256': 'c'*64}),
                           ('material_reopen_admission_enabled', False)):
            changed = copy.deepcopy(selected); changed['development_supply'][key] = value
            self.registry.write_bytes(tx.encoded(changed)); raw = self.registry.read_bytes()
            with self.assertRaisesRegex(ValueError, 'foreign_selection'): self.apply()
            self.assertEqual(self.registry.read_bytes(), raw)

    def test_plan_cannot_mutate_budget_or_program_or_enabled(self):
        for mutation in ('programs', 'enabled', 'budget'):
            plan = json.loads(self.plan); value = json.loads(tx.unblob(plan['after']))
            if mutation == 'programs': value['programs'] = []
            else: value['development_supply'][mutation] = False
            plan['after'] = tx.blob(tx.encoded(value))
            with self.assertRaisesRegex(ValueError, 'only_material_pointer'): self.apply(plan_raw=tx.encoded(plan))
        self.assertEqual(self.registry.read_bytes(), self.before)

    def test_competing_plan_cannot_replace_durable_plan(self):
        self.apply(); plan = json.loads(self.plan); plan['proof']['target_sequence'] = 3
        with self.assertRaisesRegex(ValueError, 'competing_plan'): self.apply(plan_raw=tx.encoded(plan))

    def test_rollback_preview_no_write_and_functional_rollback_replay(self):
        self.apply(); selected = json.loads(self.registry.read_bytes()); selected['other'] = 5
        self.registry.write_bytes(tx.encoded(selected))
        args = dict(self.common, target_request_exists=lambda: False)
        tx.rollback(**args, preview=True); self.assertFalse((self.out/'rollback-plan.json').exists())
        self.assertTrue(tx.rollback(**args)['cas_performed'])
        value = json.loads(self.registry.read_bytes())
        expected = copy.deepcopy(selected['development_supply']); expected['material_reopen_revoked'] = [self.ref['sha256']]
        self.assertEqual(value['development_supply'], expected); self.assertEqual(value['other'], 5)
        self.assertFalse(tx.rollback(**args)['cas_performed'])
        with self.assertRaisesRegex(ValueError, 'rollback_started'): self.apply()

    def test_rollback_after_reservation_closes_admission_not_history(self):
        self.apply()
        result = tx.rollback(**self.common, target_request_exists=lambda: True)
        self.assertTrue(result['receipt']['request_preserved'])
        self.assertFalse(result['receipt']['refund']); self.assertFalse(result['receipt']['code_rollback'])
        value = json.loads(self.registry.read_bytes())['development_supply']
        self.assertEqual(value['material_reopen'], self.ref); self.assertEqual(value['material_reopen_revoked'], [self.ref['sha256']])

    def test_rollback_crash_after_cas_recovers_no_new_write(self):
        self.apply()
        def crash(path, before, after):
            supply.replace_checked(path, before, after); raise RuntimeError('AFTER_ROLLBACK_CAS')
        with self.assertRaisesRegex(RuntimeError, 'AFTER_ROLLBACK'):
            tx.rollback(**dict(self.common, replace_checked=crash), target_request_exists=lambda: False)
        result = tx.rollback(**self.common, target_request_exists=lambda: False)
        self.assertFalse(result['cas_performed'])


class AdapterTests(Fixture):
    def setUp(self):
        super().setUp()
        self.registry['development_supply'].pop('material_reopen')
        self.write(str(supply.REGISTRY), contract.encoded(self.registry))
        self.pins = {'descriptor_reference': self.descriptor_ref}
        self.gate = lambda policy: {'canonical_identity': copy.deepcopy(policy['worker_identity'])}
        self.runtime = lambda *args: ({'status': 'PROGRAM_COMPLETE'}, {})

    def test_prepare_binds_original_policy_and_no_reservation(self):
        before, proof = adapter.fresh_preparation(self.root, self.pins, supply, __import__('research_development_material_reopen'), self.gate, self.runtime)
        self.assertEqual(proof['proposals_remaining'], 1); self.assertEqual(proof['economic_remaining'], 4)
        self.assertEqual(proof['worker_reserved_seconds_remaining'], 7500)
        self.assertEqual(proof['total_proposals_reserved_retained'], 5)
        self.assertEqual(proof['policy_reference'], self.policy_ref)
        self.assertEqual(self.registry, json.loads(before)); self.assertFalse((self.prior_dir.parent/'002').exists())

    def test_prepare_does_not_write_state_or_request_or_policy(self):
        before = {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        a = adapter.fresh_preparation(self.root, self.pins, supply, __import__('research_development_material_reopen'), self.gate, self.runtime)
        b = adapter.fresh_preparation(self.root, self.pins, supply, __import__('research_development_material_reopen'), self.gate, self.runtime)
        self.assertEqual(a, b)
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_new_inflight_or_publication_blocks_selection(self):
        self.write(str((self.prior_dir/'publication-intent.json').relative_to(self.root)), b'{}')
        with self.assertRaisesRegex(ValueError, 'pending_or_published'):
            adapter.fresh_preparation(self.root, self.pins, supply, __import__('research_development_material_reopen'), self.gate, self.runtime)

    def test_runtime_pin_checks_all_four_before_import(self):
        pins = {'schema_version': 'material_reopen_main_pins_v1', 'issuer': 'MAIN_REVIEWED_R7_DEPLOYMENT',
            'files': {}, 'qualification_receipt': self.put('04_reports/test-r7/qualification.json', b'{}'),
            'descriptor_reference': self.descriptor_ref}
        from test_reopen import HERE, MATERIAL_CANDIDATE
        for filename in adapter.FILES:
            candidate = HERE/'candidate'/filename
            if not candidate.exists(): candidate = MATERIAL_CANDIDATE/filename
            ref = self.put('10_scripts/'+filename, candidate.read_bytes()); pins['files'][ref['path']] = ref['sha256']
        pinref = self.put('04_reports/test-r7/pins.json', tx.encoded(pins)); pinpath = self.root/pinref['path']
        adapter.runtime_guard(self.root, pinpath, pinref['sha256'])
        (self.root/'10_scripts/research_development_material_reopen.py').write_bytes(b'# wrong source')
        with self.assertRaisesRegex(ValueError, 'hash:research_development_material_reopen'):
            adapter.runtime_guard(self.root, pinpath, pinref['sha256'])

    def test_rollback_reserved_request_reconstructs_and_new_admission_fails(self):
        import research_development_material_reopen as reopen
        before = (self.root/supply.REGISTRY).read_bytes()
        plan = tx.build_plan(before, self.descriptor_ref, {'target_sequence': 2}, {'test': True})
        common = dict(registry_path=self.root/supply.REGISTRY, transaction_dir=self.root/'04_reports/tx',
            pins={'test': True}, frozen=supply.frozen, replace_checked=supply.replace_checked)
        tx.apply_or_recover(**common, plan_raw=plan, before_cas=lambda _: None)
        task = supply.observer_candidate(self.root)['planned_task']
        request = (self.prior_dir.parent/'002/request.json').read_bytes()
        tx.rollback(**common, target_request_exists=lambda: True)
        reopen.reconstruct(self.root, self.policy, self.new_request())
        supply.validate_request(task, self.root, for_admission=False)
        with self.assertRaisesRegex(ValueError, 'current_material_admission_revoked'):
            supply.validate_request(task, self.root)
        self.assertEqual((self.prior_dir.parent/'002/request.json').read_bytes(), request)
        self.assertEqual((self.prior_dir/'decision.json').read_bytes(), self.old_decision_bytes)


if __name__ == '__main__':
    unittest.main()
