"""Contract review fixtures only. No issued grants, model calls or deployment."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest

BASE = Path(__file__).resolve().parent
AUTO = BASE.parent
sys.path.insert(0, str(AUTO/'capacity-followup'))
import test_capacity_route as fixtures
g, a = fixtures.fixture.g, fixtures.a


class ReceiptBoundaries(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.CapacityRoute('test_no_seed_no_model')
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.root = self.case.root

    def test_owner_derived_fixture_is_not_independent_acceptance(self):
        p = a.policy(self.root)
        receipt = a.frozen(self.root, p['authority_receipt'])
        self.assertTrue(receipt['allow_new_development_dsl'])
        self.assertFalse(receipt['formal_independent_acceptance'])
        # This demonstrates the current trust boundary, NOT proof of delegation:
        # the runtime does not authenticate an Owner signature or provenance path.
        self.assertNotIn('owner_signature', receipt)
        self.assertNotIn('owner_instruction_reference', receipt)

    def test_self_acceptance_flag_rejected(self):
        p = a.policy(self.root)
        receipt = a.frozen(self.root, p['authority_receipt'])
        receipt['formal_independent_acceptance'] = True
        p['authority_receipt'] = self.case.ref(p['authority_receipt']['path'], receipt)
        fixtures.fixture.dump(self.root/a.POLICY, p)
        with self.assertRaisesRegex(ValueError, 'standing_research_authority_missing'):
            a.policy(self.root)

    def test_pass_label_cannot_substitute_for_exact_input_bytes(self):
        p = a.policy(self.root)
        bundle = self.root/self.case.scope['input_bundle']['path']
        bundle.write_bytes(b'fixture changed bytes, not authorized input')
        self.assertEqual(self.case.scope['leakage_gate'], 'PASS_REVIEWED_POINT_IN_TIME')
        with self.assertRaisesRegex(ValueError, 'reviewed_bundle_changed_or_oversized'):
            a.data_scope(self.root, p, self.case.scope['scope_id'])

    def test_actual_v6_declaration_is_seed_not_ready_dsl_data_template(self):
        path = BASE/'records/11_packages/research_programs/carry-cashflow-development-20260909-v6/baseline.task.json'
        task = json.loads(path.read_text())
        self.assertEqual(g.sha(path), '722ce4a30a5791d4329dac7924728e00f06d23fb872abfb36345b8c825750ba1')
        self.assertEqual(task['task_type'], 'freqtrade_min_backtest')
        self.assertEqual(task['params']['candidate_stage'], 'discovery')
        self.assertTrue(fixtures.fixture.times.validate_research_data_time_contract(task['params']))

    def test_actual_manifest_warmup_is_outside_dsl_publish_window(self):
        path = BASE/'records/11_packages/research_artifacts/qf_research_artifact_carry-cashflow-development-20260909-v6-baseline_v1.json'
        manifest = json.loads(path.read_text())
        start = int(datetime(2026, 4, 1, tzinfo=timezone.utc).timestamp()*1000)
        self.assertLess(manifest['requested_window']['start_inclusive_ms'], start)
        self.assertTrue(all(c['quality']['first_timestamp_ms'] < start for c in manifest['components']))
        # Only structural records were read. This is NOT an independent row audit.
        self.assertTrue(manifest['requested_window']['startup_history_included'])

    def test_resolved_transport_context_does_not_trigger_review(self):
        snapshot = {'status': 'WAIT_RESULT_CUSTODY_OR_REPAIR', 'outcomes': {},
            'engineering_events': [{'review_required': False, 'economic_observation': False,
                                    'repair_state': 'RESOLVED_BY_VERIFIED_FROZEN_SUCCESSOR'}]}
        self.assertFalse(g.reviewable_snapshot(snapshot))
        snapshot['engineering_events'][0]['review_required'] = True
        self.assertTrue(g.reviewable_snapshot(snapshot))

    def test_existing_offline_metadata_is_not_promoted_to_historical_truth(self):
        task = self.case.publish()
        original = self.case.scope['task_template']['params']['deterministic_validator_metadata']
        derived = task['params']['deterministic_validator_metadata']
        self.assertFalse(original['historical_truth'])
        self.assertFalse(derived['historical_truth'])
        self.assertEqual(derived['network_mode'], 'offline_replay_fail_closed')
        for key in ('bundle_sha256', 'metadata_semantic_class', 'raw_exchange_info_sha256', 'fee_source'):
            self.assertEqual(derived[key], original[key])
        self.assertFalse(a.validate_candidate(self.root/a.CONTRACTS/(task['params']['candidate_id']+'.contract.json'))['independent_acceptance'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
