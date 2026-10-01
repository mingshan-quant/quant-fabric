"""Builder-only behavior tests on actual captured settlement; temp-root writes."""
import base64
import copy
from datetime import timedelta
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import transition as t
import transaction as tx
import main_adapter

HERE = Path(__file__).resolve().parent


def captures():
    return [t.load(p.read_bytes()) for p in sorted((HERE/'captures').glob('*.json'))]


def put(c, path, value):
    raw = value if isinstance(value, bytes) else t.encoded(value)
    c['files'][path] = {'sha256': t.sha(raw), 'bytes': len(raw), 'base64': base64.b64encode(raw).decode()}


def prepare(c):
    ref = t.load(t.blob(c, '09_configs/research_programs_v1.json'))['development_supply']
    raw = t.blob(c, c['base']+'/supply-grammar-hold/receipt.json') if ref['enabled'] is False else None
    return t.prepare(c, c['observed_at'], raw, t.sha(raw) if raw else None)


class AllocationTests(unittest.TestCase):
    def setUp(self):
        self.c = copy.deepcopy(captures()[0])

    def test_actual_rejection_not_failure_consumes_four_no_refund(self):
        result = prepare(self.c)
        self.assertEqual(result['budget_remaining'], t.REMAINING)
        self.assertEqual(result['prior_decision']['status'], 'PROPOSAL_REJECTED')
        self.assertEqual(result['execution_failure_reservations'], 3)
        self.assertEqual(result['proposal_rejection_reservations'], 1)
        self.assertEqual(result['model_usage_preserved']['completion_tokens'], 1758)
        self.assertEqual(result['model_usage_preserved']['reasoning_tokens'], 0)
        self.assertFalse(result['economic_evidence'])
        self.assertFalse(result['reservation_refunded'])

    def test_actual_hold_exact_preimage_reference_and_receipt(self):
        held = next(c for c in captures() if not t.load(t.blob(c, '09_configs/research_programs_v1.json'))['development_supply']['enabled'])
        result = prepare(held)
        self.assertEqual(result['hold_proof']['held_reference']['enabled'], False)
        self.assertEqual(result['budget_remaining'], t.REMAINING)

    def test_only_declared_policy_delta_and_history_retained(self):
        result = prepare(self.c); new = result['policy']; old = result['predecessor_policy']
        allowed = {'policy_id', 'prompt_contract', 'budget', 'resource_bound', 'same_contract_repair'}
        for key in old.keys()-allowed:
            self.assertEqual(old[key], new[key], key)
        self.assertEqual(new['research_profile'], old['research_profile'])
        self.assertEqual(new['same_contract_repair']['predecessor_repair_chain'], old['same_contract_repair'])
        self.assertEqual(new['budget'], dict(old['budget'], max_proposals=2))
        self.assertEqual(new['resource_bound'], dict(old['resource_bound'], maximum_reserved_worker_seconds=7800))

    def test_new_request_inflight_or_already_settled_both_block(self):
        for files in (['request.json'], ['request.json', 'decision.json']):
            c = copy.deepcopy(self.c); c['inventory'][t.OLD]['002'] = files
            with self.assertRaisesRegex(ValueError, 'EXTRA_OR_UNSETTLED_RESERVATION'): prepare(c)

    def test_partial_upload_or_publication_intent_block(self):
        for name in ('partial.json', 'publication.json', 'publication-intent.json', '.staging'):
            c = copy.deepcopy(self.c); c['inventory'][t.OLD]['001'].append(name)
            with self.assertRaisesRegex(ValueError, 'EXTRA_OR_UNSETTLED_RESERVATION'): prepare(c)

    def test_known_program_or_successor_or_foreign_ref_block(self):
        for key, value in (('allocation_program_paths', ['unknown-economic-program']), ('repair4_exists', True)):
            c = copy.deepcopy(self.c); c[key] = value
            with self.assertRaisesRegex(ValueError, 'ECONOMIC_PUBLICATION_OR_SUCCESSOR_EXISTS'): prepare(c)
        reg = t.load(t.blob(self.c, '09_configs/research_programs_v1.json'))
        reg['development_supply']['sha256'] = '0'*64; put(self.c, '09_configs/research_programs_v1.json', reg)
        with self.assertRaisesRegex(ValueError, 'FOREIGN_SUPPLY_REFERENCE'): prepare(self.c)

    def test_rejection_never_relabelled_failure_or_economic_reject(self):
        path = f'11_packages/research_supply/{t.OLD}/requests/001/decision.json'
        for status in ('EXECUTION_FAILURE', 'PROGRAM_PUBLISHED', 'ECONOMIC_REJECT'):
            c = copy.deepcopy(self.c); decision = t.load(t.blob(c, path)); decision['status'] = status; put(c, path, decision)
            with self.assertRaises(ValueError): prepare(c)

    def test_authentication_and_result_binding_fail_closed(self):
        for section in ('results', 'evidence_index'):
            c = copy.deepcopy(self.c)
            row = next(x for x in c['history'][section] if x.get('task_id') == t.TASK)
            row['producer_attestation']['runtime_identity_match'] = False
            with self.assertRaisesRegex(ValueError, 'hub_authentication_required'): prepare(c)

    def test_raw_mutation_and_snapshot_age_rejected(self):
        path = next(p for p, entry in self.c['files'].items() if entry['sha256'] == t.RAW_SHA)
        put(self.c, path, t.blob(self.c, path)+b' ')
        with self.assertRaisesRegex(ValueError, 'EXACT_CAPTURE'): prepare(self.c)
        c = captures()[0]; later = (t.r.instant(c['observed_at'])+timedelta(seconds=121)).isoformat()
        with self.assertRaisesRegex(ValueError, 'STALE_CAPTURE'): t.prepare(c, later)

    def test_worker_changed_or_active_task_fails(self):
        c = copy.deepcopy(self.c)
        node = t.load(t.blob(c, '14_ledgers/latest_node_state.json'))
        node['workers']['local-01']['runtime_source_hash'] = '0'*64
        put(c, '14_ledgers/latest_node_state.json', node)
        with self.assertRaisesRegex(ValueError, 'WORKER_IDENTITY_CHANGED'): prepare(c)
        c = copy.deepcopy(self.c); row = copy.deepcopy(c['history']['tasks'][-1])
        row.update(task_id=t.OLD+'-idea-02', status='claimed', _v8_commit_seq=99999)
        c['history']['tasks'].append(row)
        with self.assertRaisesRegex(ValueError, 'UNEXPECTED_ALLOCATION_TASK'): prepare(c)

    def test_hold_missing_wrong_receipt_unrelated_mutation_fails(self):
        held = copy.deepcopy(next(c for c in captures() if not t.load(t.blob(c, '09_configs/research_programs_v1.json'))['development_supply']['enabled']))
        with self.assertRaisesRegex(ValueError, 'AUDITED_HOLD_REQUIRED'): t.prepare(held, held['observed_at'])
        reg = t.load(t.blob(held, '09_configs/research_programs_v1.json'))
        reg['foreign_setting'] = True; put(held, '09_configs/research_programs_v1.json', reg)
        with self.assertRaisesRegex(ValueError, 'HOLD_CHANGED_UNRELATED_REGISTRY'): prepare(held)

    def test_replay_deterministic(self):
        self.assertEqual(t.encoded(prepare(self.c)), t.encoded(prepare(self.c)))


class AtomicIO:
    def __init__(self, fail_at=None, timing='after'):
        self.fail_at, self.timing, self.steps, self.cas_count = fail_at, timing, [], 0

    def event(self, path, fn):
        self.steps.append(path.name); crash = len(self.steps) == self.fail_at
        if crash and self.timing == 'before': raise RuntimeError('INJECTED_CRASH')
        fn()
        if crash and self.timing == 'after': raise RuntimeError('INJECTED_CRASH')

    def frozen(self, path, raw):
        def write():
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                t.require(path.read_bytes() == raw, 'IMMUTABLE_CONFLICT'); return
            with path.open('xb') as stream: stream.write(raw)
        self.event(path, write)

    def replace_checked(self, path, before, after):
        def write():
            t.require(path.read_bytes() == before, 'CAS_CONFLICT')
            tmp = path.with_name('.test-cas'); tmp.write_bytes(after)
            os.replace(tmp, path); self.cas_count += 1
        self.event(path, write)


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.c = captures()[-1]; self.prepared = prepare(self.c)
        self.before = t.blob(self.c, '09_configs/research_programs_v1.json')
        self.reg = self.root/'09_configs/research_programs_v1.json'
        self.path = self.root/'11_packages/research_supply'/t.NEW/'policy.json'
        self.out = self.root/'04_reports/repair4'
        self.reg.parent.mkdir(parents=True); self.reg.write_bytes(self.before)
        self.ref = {'enabled': True, 'path': str(self.path.relative_to(self.root)),
                    'sha256': self.prepared['policy_file_sha256']}
        value = t.load(self.before); old_ref = value['development_supply']; value['development_supply'] = self.ref
        self.after = t.encoded(value)
        self.receipt = {'status': 'SAME_ALLOCATION_REPAIR4_ACTIVE', 'old_policy': old_ref, 'new_policy': self.ref,
            'registry_before_sha256': t.sha(self.before), 'registry_after_sha256': t.sha(self.after),
            'policy_identity': self.prepared['policy_identity_sha256'], 'reservation_refunded': False,
            'total_reserved_proposals_retained': 4, 'direct_dispatch': False, 'economic_acceptance': False,
            'expiry_unchanged': self.prepared['expires_at']}
        self.common = dict(registry_path=self.reg, policy_path=self.path, transaction_dir=self.out,
                           pins={'active_root_sha256': t.r.ROOT_SHA, 'receiver_sha256': 'b'*64})
        self.plan = tx.build_plan(**self.common, before=self.before, after=self.after,
            prepared=t.encoded(self.prepared), receipt=t.encoded(self.receipt), policy=t.encoded(self.prepared['policy']))

    def run_tx(self, io=None, recover=False):
        io = io or AtomicIO()
        return tx.apply_or_recover(**self.common, frozen=io.frozen, replace_checked=io.replace_checked,
            plan_raw=None if recover else self.plan, expected_plan_sha256=t.sha(self.plan))

    def test_publication_and_replay_no_new_cas(self):
        io = AtomicIO(); self.run_tx(io)
        self.assertEqual(io.steps[0], 'transaction-plan.json')
        self.assertEqual(io.cas_count, 1)
        again = AtomicIO(); result = self.run_tx(again, True)
        self.assertEqual(again.cas_count, 0); self.assertFalse(result['allocation_recomputed'])
        self.assertFalse(result['reservation_refunded'])

    def test_crash_before_after_each_step_recovers_same_plan(self):
        for timing in ('before', 'after'):
            for step in range(1, 8):
                with self.subTest(timing=timing, step=step):
                    case = TransactionTests('test_publication_and_replay_no_new_cas'); case.setUp()
                    try:
                        failing = AtomicIO(step, timing)
                        with self.assertRaises(RuntimeError): case.run_tx(failing)
                        exists = (case.out/'transaction-plan.json').exists()
                        io = AtomicIO(); case.run_tx(io, exists)
                        self.assertEqual(failing.cas_count+io.cas_count, 1)
                        self.assertEqual(case.reg.read_bytes(), case.after)
                    finally: case.doCleanups()

    def test_postcas_no_receipt_keeps_newer_program_owner(self):
        with self.assertRaises(RuntimeError): self.run_tx(AtomicIO(6))
        registry = t.load(self.reg.read_bytes())
        registry['programs'] = [{'path': 'new-accepted-program', 'enabled': True}]
        later = t.encoded(registry); self.reg.write_bytes(later)
        io = AtomicIO(); result = self.run_tx(io, True)
        self.assertEqual(io.cas_count, 0); self.assertEqual(self.reg.read_bytes(), later)
        self.assertTrue(result['later_registry_changes_preserved'])

    def test_foreign_ref_and_conflicting_policy_fail_without_writes(self):
        self.run_tx(); registry = t.load(self.reg.read_bytes())
        registry['development_supply']['sha256'] = 'f'*64; self.reg.write_bytes(t.encoded(registry))
        io = AtomicIO()
        with self.assertRaisesRegex(ValueError, 'FOREIGN_REGISTRY_REFERENCE'): self.run_tx(io, True)
        self.assertEqual(io.steps, [])
        self.reg.write_bytes(self.after); self.path.write_bytes(b'corrupt')
        with self.assertRaises(ValueError): self.run_tx(AtomicIO(), True)

    def test_scoped_functional_rollback_retains_history_and_no_recovery_refund(self):
        self.run_tx(); history = {p.name: p.read_bytes() for p in self.out.iterdir()}
        registry = t.load(self.reg.read_bytes()); registry['later_setting'] = True
        current = t.encoded(registry); self.reg.write_bytes(current)
        reverted = tx.rollback_reference(current, self.prepared, True)
        AtomicIO().replace_checked(self.reg, current, reverted)
        restored = t.load(self.reg.read_bytes())
        self.assertEqual(restored['development_supply'], t.load(self.before)['development_supply'])
        self.assertTrue(restored['later_setting'])
        self.assertEqual({p.name: p.read_bytes() for p in self.out.iterdir()}, history)
        self.assertTrue(self.path.exists())
        with self.assertRaises(ValueError): self.run_tx(recover=True)
        with self.assertRaisesRegex(ValueError, 'ROLLBACK_CONSUMED_OR_UNKNOWN'):
            tx.rollback_reference(current, self.prepared, False)

    def test_policy_changes_beyond_prompt_and_budget_fail(self):
        changed = copy.deepcopy(self.prepared['policy']); changed['budget']['max_economic_executions'] = 5
        after = t.load(self.after); after['development_supply']['sha256'] = t.sha(t.encoded(changed))
        with self.assertRaisesRegex(ValueError, 'EXACT_SUCCESSOR_POLICY'):
            tx.build_plan(**self.common, before=self.before, after=t.encoded(after),
                prepared=t.encoded(self.prepared), receipt=t.encoded(self.receipt), policy=t.encoded(changed))


class AdapterTests(unittest.TestCase):
    def test_recovery_before_fresh_collection_and_all_existing_locks(self):
        source = (HERE/'main_adapter.py').read_text()
        self.assertLess(source.index('return tx.apply_or_recover'), source.index('facts = capture.capture'))
        for name in ('quant-fabric-research-observer.lock', '.research_program_admission.lock', '.research_development_supply.lock'):
            self.assertIn(name, source)
        self.assertIn("'ALLOCATION_CHANGED_BEFORE_CAS'", source)
        self.assertIn("'REGISTRY_CHANGED_BEFORE_CAS'", source)

    def test_no_runtime_pin_guesses_or_implicit_activation(self):
        with self.assertRaisesRegex(ValueError, 'EXPLICIT_RUNTIME_PIN_REQUIRED'):
            main_adapter.runtime_guard(Path('/no-root'), Path('/no-pin'), None)
        with patch('sys.argv', ['adapter', '--action', 'apply', '--runtime-pins', '/missing',
                                '--expected-runtime-pins-sha256', '0'*64]):
            with self.assertRaisesRegex(ValueError, 'APPLY_REQUIRES_EXPLICIT_EXECUTE'):
                main_adapter.main()


if __name__ == '__main__':
    unittest.main()
