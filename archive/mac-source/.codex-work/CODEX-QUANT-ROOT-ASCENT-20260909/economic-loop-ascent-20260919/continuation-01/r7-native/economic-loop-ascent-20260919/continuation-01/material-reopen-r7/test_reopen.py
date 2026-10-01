"""Builder behavior tests. Actual frozen inputs; isolated filesystem/owner stubs."""
import base64
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
C = HERE.parent
MATERIAL_CANDIDATE = Path(os.environ.get('QF_R7_MATERIAL_CANDIDATE', C/'material-projection-r7/candidate')).resolve()
sys.path[:0] = [str(HERE/'candidate'), str(MATERIAL_CANDIDATE)]
import research_material_projection as projection
import research_development_supply_contract as contract
import research_development_supply as supply
import research_development_material_reopen as reopen

PID = 'economic-loop-supply-c01-20260919-repair4'


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='qf-r7-offline-'); self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.capture = json.loads(sorted((HERE/'captures').glob('*.json'))[-1].read_bytes())
        for rel, entry in self.capture['files'].items():
            raw = base64.b64decode(entry['base64'], validate=True)
            self.assertEqual(supply.sha(raw), entry['sha256'])
            self.write(rel, raw)
        self.policy_ref = {'path': f'11_packages/research_supply/{PID}/policy.json',
                           'sha256': 'ab68a0c58a96e1dbe33e6073a7b76ab13ebd2aa3c313684093fe4e047f91127e'}
        self.policy = supply.load(self.root/self.policy_ref['path'])
        self.prior_dir = self.root/f'11_packages/research_supply/{PID}/requests/001'
        self.request = supply.load(self.prior_dir/'request.json')
        self.decision = supply.load(self.prior_dir/'decision.json')
        # Path rebasing is explicit fixture-only; not a new claim about production.
        raw_rel = str(Path(self.decision['source_reference']['path']).relative_to('/opt/quant-fabric'))
        self.decision['source_reference']['path'] = str(self.root/raw_rel)
        self.write(str((self.prior_dir/'decision.json').relative_to(self.root)), contract.encoded(self.decision))
        self.old_decision_bytes = (self.prior_dir/'decision.json').read_bytes()
        template = supply.load(self.root/self.policy['template']['path'])
        bundle_ref = template['market_input']
        package = C.parent/'research-input/correction-r1/package'
        bundle = (package/bundle_ref['path']).read_bytes()
        manifest_path = Path(bundle_ref['path']).with_suffix('.json')
        manifest = (package/manifest_path).read_bytes()
        task_path = Path('11_packages/research_programs/economic-loop-btc-turnover-20260919/throttle12.identity-r1.task.json')
        task = (package/task_path).read_bytes()
        self.write(bundle_ref['path'], bundle); self.manifest_ref = self.put(str(manifest_path), manifest)
        self.task_ref = self.put(str(task_path), task)
        self.spec = {'contract': projection.CONTRACT, 'authority_reference': self.policy['mission_source'],
            'expected_inputs': {'bundle_sha256': supply.sha(bundle), 'manifest_sha256': supply.sha(manifest),
                                'task_sha256': supply.sha(task)},
            'selector': {'mode': 'fixed_end_contiguous', 'end_exclusive_ms': 1783814400000, 'bars': 48},
            'parent_selectors': [{'class': 'BTCBasisDislocationRelativeValueReversionV1',
                'method': 'populate_indicators', 'branch': {'attribute': 'ALPHA_PROFILE', 'equals': 'basis_dislocation'}}]}
        self.view = projection.build_material_projection(bundle, manifest, task, self.spec)
        self.projection_ref = self.put('04_reports/test-r7/projection.json', contract.encoded(self.view))
        spec_ref = self.put('04_reports/test-r7/specification.json', contract.encoded(self.spec))
        self.descriptor = {'schema_version': reopen.SCHEMA, 'policy_reference': self.policy_ref,
            'policy_sha256': contract.digest(self.policy), 'authority_reference': self.policy['mission_source'],
            'expires_at': self.policy['expires_at'], 'max_new_requests': 1,
            'source_sequence': 1, 'target_sequence': 2,
            'prior_request': self.ref(self.prior_dir/'request.json'),
            'prior_decision': self.ref(self.prior_dir/'decision.json'),
            'prior_evidence_sha256': self.decision['source_reference']['sha256'],
            'addressed_limitation_sha256': reopen.limitation_digest(self.decision['reopen_if'][0]),
            'relevance_basis': 'NEW_MODEL_VISIBLE_PER_BAR_OHLCV', 'request_contract': reopen.REQUEST_CONTRACT,
            'projection_reference': self.projection_ref, 'specification_reference': spec_ref,
            'source_inputs': {'bundle': bundle_ref, 'manifest': self.manifest_ref, 'task': self.task_ref},
            'material_fingerprint': projection.material_fingerprint(self.view),
            'previous_material_fingerprint': contract.digest({'schema_version': 'legacy_model_visible_observations_v1',
                'observations': self.request['task']['params']['input_artifact']['observations']})}
        self.descriptor_ref = self.put('04_reports/test-r7/descriptor.json', contract.encoded(self.descriptor))
        self.registry = supply.load(self.root/supply.REGISTRY)
        self.registry['development_supply']['material_reopen'] = self.descriptor_ref
        dummy = self.put('04_reports/test-r7/program.json', contract.encoded({'program_id': 'fixture-quiescent', 'trials': []}))
        self.registry['programs'] = [dict(dummy, enabled=True)]
        self.write(str(supply.REGISTRY), contract.encoded(self.registry))
        program = types.ModuleType('research_program_controller')
        program.program_runtime = lambda *args: ({'status': 'PROGRAM_COMPLETE'}, {})
        self.start(patch.dict(sys.modules, {'research_program_controller': program}))
        self.start(patch.object(supply, 'compact_context', side_effect=lambda *args: copy.deepcopy(self.request['context'])))
        self.start(patch.object(supply, 'canonical_request', side_effect=self.history))
        self.new_history = {'tasks': [], 'evidence_index': []}

    def start(self, mock):
        value = mock.start(); self.addCleanup(mock.stop); return value

    def write(self, rel, raw):
        path = self.root/rel; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(raw)

    def put(self, rel, raw):
        self.write(rel, raw); return {'path': rel, 'sha256': supply.sha(raw)}

    def ref(self, path):
        return {'path': str(path.relative_to(self.root)), 'sha256': supply.sha(path.read_bytes())}

    def history(self, root, task_id, floor):
        return copy.deepcopy(self.capture['history'] if task_id == PID+'-idea-01' else self.new_history)

    def descriptor_change(self, **values):
        self.descriptor.update(values)
        self.descriptor_ref = self.put('04_reports/test-r7/descriptor.json', contract.encoded(self.descriptor))
        self.registry['development_supply']['material_reopen'] = self.descriptor_ref
        self.write(str(supply.REGISTRY), contract.encoded(self.registry))

    def new_request(self):
        return supply.load(self.root/f'11_packages/research_supply/{PID}/requests/002/request.json')


class ReopenTests(Fixture):
    def test_actual_abstain_authentication_and_verified_material(self):
        proof = reopen.resolve(self.root, self.policy, self.descriptor_ref)
        supply.verify_material_predecessor(self.root, self.policy, proof)
        self.assertEqual(proof['projection']['ohlcv']['rows'], self.view['ohlcv']['rows'])
        self.assertEqual(proof['prior_decision']['status'], 'HONEST_ABSTAIN')

    def test_legacy_request_exact_reconstruction_unchanged(self):
        template = supply.load(self.root/self.policy['template']['path'])
        task = contract.model_request(self.policy, 1, self.request['context'], template['model_observations'])
        self.assertEqual(task, self.request['task'])

    def test_no_governed_reference_remains_wait_without_request(self):
        self.registry['development_supply'].pop('material_reopen')
        self.write(str(supply.REGISTRY), contract.encoded(self.registry))
        self.assertIsNone(supply.observer_candidate(self.root))
        self.assertEqual(supply.load(self.root/supply.STATE)['status'], 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE')
        self.assertFalse((self.prior_dir.parent/'002').exists())

    def test_verified_reopen_reserves_only_sequence2_and_same_policy(self):
        first = supply.observer_candidate(self.root)
        self.assertEqual(first['planned_task']['task_id'], PID+'-idea-02')
        request = self.new_request(); task = request['task']
        self.assertEqual(request['policy_sha256'], self.request['policy_sha256'])
        self.assertEqual(task['params']['supply_policy_sha256'], self.request['policy_sha256'])
        self.assertEqual(request['sequence'], 2)
        self.assertEqual(supply.sha((self.root/self.policy_ref['path']).read_bytes()), self.policy_ref['sha256'])
        self.assertEqual(task['params']['require_research_profile'], self.request['task']['params']['require_research_profile'])
        self.assertEqual((self.prior_dir/'decision.json').read_bytes(), self.old_decision_bytes)
        self.assertTrue(request['context']['material_reopen'])
        self.assertEqual(task['params']['input_artifact']['observations'][-1]['kind'], 'frozen_material_projection')

    def test_restart_replay_same_reservation(self):
        first = supply.observer_candidate(self.root); raw = (self.prior_dir.parent/'002/request.json').read_bytes()
        again = supply.observer_candidate(self.root)
        self.assertEqual(first, again)
        self.assertEqual((self.prior_dir.parent/'002/request.json').read_bytes(), raw)
        self.assertEqual(sorted(p.name for p in self.prior_dir.parent.iterdir()), ['001', '002'])

    def test_crash_after_request_freeze_recovers_no_new_attempt(self):
        original = supply.frozen
        def crash(path, raw):
            original(path, raw)
            if path == self.prior_dir.parent/'002/request.json': raise RuntimeError('AFTER_FREEZE')
        with patch.object(supply, 'frozen', side_effect=crash):
            with self.assertRaisesRegex(RuntimeError, 'AFTER_FREEZE'): supply.observer_candidate(self.root)
        raw = (self.prior_dir.parent/'002/request.json').read_bytes()
        self.assertEqual(supply.observer_candidate(self.root)['planned_task']['task_id'], PID+'-idea-02')
        self.assertEqual((self.prior_dir.parent/'002/request.json').read_bytes(), raw)

    def test_inflight_reconciles_no_material_reactivation(self):
        supply.observer_candidate(self.root)
        self.new_history['tasks'] = [{'task_id': PID+'-idea-02', 'status': 'claimed'}]
        with patch.object(reopen, 'eligible', side_effect=AssertionError('no new edge')):
            self.assertIsNone(supply.observer_candidate(self.root))
        self.assertEqual(supply.load(self.root/supply.STATE)['status'], 'IN_FLIGHT')

    def test_second_abstain_and_budget_cap_prevent_new_attempt(self):
        supply.observer_candidate(self.root)
        self.write(str((self.prior_dir.parent/'002/decision.json').relative_to(self.root)),
                   contract.encoded({'status': 'HONEST_ABSTAIN', 'reopen_if': ['still insufficient']}))
        self.assertIsNone(supply.observer_candidate(self.root))
        self.assertEqual(supply.load(self.root/supply.STATE)['status'], 'WAIT_BOUNDED_ALLOCATION_REVIEW')
        self.assertFalse((self.prior_dir.parent/'003').exists())

    def test_pointer_change_does_not_change_frozen_reconstruction(self):
        task = supply.observer_candidate(self.root)['planned_task']
        self.registry['development_supply']['material_reopen'] = {'path': 'absent-new-descriptor', 'sha256': '0'*64}
        self.write(str(supply.REGISTRY), contract.encoded(self.registry))
        supply.validate_request(task, self.root)

    def test_explicit_revocation_stops_new_admission_not_reconstruction(self):
        task = supply.observer_candidate(self.root)['planned_task']; request = self.new_request()
        for fields in ({'material_reopen_revoked': [self.descriptor_ref['sha256']]},
                       {'material_reopen_admission_enabled': False}):
            registry = copy.deepcopy(self.registry); registry['development_supply'].update(fields)
            self.write(str(supply.REGISTRY), contract.encoded(registry))
            reopen.reconstruct(self.root, self.policy, request)
            with self.assertRaisesRegex(ValueError, 'current_material_admission_revoked'):
                supply.validate_request(task, self.root)
            supply.validate_request(task, self.root, for_admission=False)

    def test_revoked_before_freeze_never_reserves(self):
        self.registry['development_supply']['material_reopen_admission_enabled'] = False
        self.write(str(supply.REGISTRY), contract.encoded(self.registry))
        with self.assertRaisesRegex(ValueError, 'current_material_admission_revoked'):
            supply.observer_candidate(self.root)
        self.assertFalse((self.prior_dir.parent/'002').exists())

    def test_wrong_limitation_authority_sequence_or_fingerprint_fail(self):
        original = copy.deepcopy(self.descriptor)
        for values in ({'addressed_limitation_sha256': '0'*64}, {'target_sequence': 3},
                       {'material_fingerprint': '0'*64}, {'authority_reference': self.policy['sop_source']}):
            self.descriptor = copy.deepcopy(original); self.descriptor_change(**values)
            with self.assertRaises(ValueError): supply.observer_candidate(self.root)
            self.assertFalse((self.prior_dir.parent/'002').exists())

    def test_mutated_projection_hash_and_source_fail_closed(self):
        path = self.root/self.projection_ref['path']; path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError, 'reference_hash'): supply.observer_candidate(self.root)
        self.assertFalse((self.prior_dir.parent/'002').exists())

    def test_cosmetic_reserialization_fingerprint_same_does_not_reopen(self):
        self.request['context']['material_projection'] = copy.deepcopy(self.view)
        self.request['context_sha256'] = contract.digest(self.request['context'])
        self.write(str((self.prior_dir/'request.json').relative_to(self.root)), contract.encoded(self.request))
        cosmetic = copy.deepcopy(self.view); cosmetic['label'] = 'different filename or label is not information'
        self.assertEqual(projection.material_fingerprint(cosmetic), projection.material_fingerprint(self.view))
        self.descriptor_change(prior_request=self.ref(self.prior_dir/'request.json'),
                               previous_material_fingerprint=projection.material_fingerprint(self.view))
        with self.assertRaisesRegex(ValueError, 'material_unchanged'):
            reopen.resolve(self.root, self.policy, self.descriptor_ref)

    def test_unverified_or_nonabstaining_old_response_never_reopens(self):
        with patch.object(supply, 'received_proposal', return_value={'status': 'IN_FLIGHT'}):
            with self.assertRaisesRegex(ValueError, 'authenticated_abstain'): supply.observer_candidate(self.root)
        self.assertFalse((self.prior_dir.parent/'002').exists())

    def test_expiry_and_nonquiescent_owner_keep_original_gates(self):
        rounds = supply.rounds_at(self.root, self.policy)
        with self.assertRaises(ValueError):
            contract.decision(self.policy, rounds, 'PROGRAM_COMPLETE', contract.timestamp(self.policy['expires_at']))
        choose = contract.decision(self.policy, rounds, 'RUNNING', contract.timestamp(self.policy['not_before']))
        with patch.object(reopen, 'resolve', side_effect=AssertionError('no material bypass')):
            self.assertIsNone(reopen.eligible(self.root, self.policy, self.registry, rounds, choose,
                                             contract.timestamp(self.policy['not_before'])))

    def test_fixed241_v3_validate_request_not_rejected_by_legacy6200(self):
        self.spec['selector']['bars'] = 241
        refs = self.descriptor['source_inputs']
        self.view = projection.build_material_projection(*(reopen.read_reference(self.root, refs[k])
                    for k in ('bundle', 'manifest', 'task')), self.spec)
        projection_ref = self.put('04_reports/test-r7/projection241.json', contract.encoded(self.view))
        spec_ref = self.put('04_reports/test-r7/specification241.json', contract.encoded(self.spec))
        self.descriptor_change(projection_reference=projection_ref, specification_reference=spec_ref,
                               material_fingerprint=projection.material_fingerprint(self.view))
        task = supply.observer_candidate(self.root)['planned_task']
        params = task['params']
        self.assertGreater(len(params['research_request'])+len(json.dumps(params['input_artifact'], separators=(',', ':'))), 6200)
        measured = projection.request_transport_proof(task)
        self.assertLess(measured['conservative_argv_utf16_units'], measured['worker_actual_guard_units'])
        supply.validate_request(task, self.root)

    def test_full_feedback_over_transport_bound_fails_before_reservation(self):
        self.request['context']['essential_new_feedback'] = 'quoted "feedback" '*3000
        with self.assertRaisesRegex(ValueError, 'prompt_resource_or_utf16_bound'):
            supply.observer_candidate(self.root)
        self.assertFalse((self.prior_dir.parent/'002').exists())

    def test_cold_preimage_reproduces_wait_candidate_resumes(self):
        def load_original(filename):
            path = HERE/'preimage'/filename
            spec = importlib.util.spec_from_file_location('preimage_'+path.stem, path)
            mod = importlib.util.module_from_spec(spec)
            exec(compile(path.read_bytes(), str(path), 'exec'), mod.__dict__)
            return mod
        old_contract = load_original('research_development_supply_contract.py')
        with patch.dict(sys.modules, {'research_development_supply_contract': old_contract}):
            old = load_original('research_development_supply.py')
            self.assertIsNone(old.observer_candidate(self.root))
        self.assertFalse((self.prior_dir.parent/'002').exists())
        self.assertEqual(supply.load(self.root/supply.STATE)['status'], 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE')
        self.assertEqual(supply.observer_candidate(self.root)['planned_task']['task_id'], PID+'-idea-02')


if __name__ == '__main__':
    unittest.main()
