"""Bounded R3 behavior tests; all state synthetic, no real execution."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

import qualify
import research_development_supply as supply
import research_development_supply_contract as contract
import research_development_publication as publication
from deterministic_hypothesis_dsl import validate_execution_contract
import test_request_binding as requests
import test_contract as basics

OBSERVATIONS = {}
CANDIDATE = qualify.VARIANT == 'candidate'
new_only = unittest.skipUnless(CANDIDATE, 'New R3 safety invariants; preimage defect tested separately')


def proposal():
    model = basics.proposal()
    dsl = model['freqtrade_followup']['execution_contract']
    dsl['schema_version'] = 'deterministic_hypothesis_dsl_v2'
    dsl['runtime_inputs'] = {'informative_pairs': [], 'informative_columns': [], 'sidecar_fields': [],
        'data_quality': {'schema_version': 'feature_sidecar_data_quality_v2',
                        'missing_value_policy': 'propagate_missing_no_fill',
                        'sidecar_payload_schema': 'quant_fabric_feature_sidecar_v2'}}
    return model


class FeedbackTests(requests.RequestFixture):
    install_program = requests.ObservedBaselineTests.install_program

    def feedback(self, rounds=1, text=None):
        model = proposal()
        model['hypothesis'] = text or ('Lagged observations distinguish persistence from reversal. ' * 40)[:1700]
        normalized = contract.normalize_proposal(model, prior_keys=set(), validate_dsl=validate_execution_contract)
        ref, evidence = self.install_program('published', normalized['execution_contract'], enabled=True)
        program = supply.load(self.root / ref['path'])
        trial = program['trials'][0]
        source = supply.load(self.root / trial['strategy_contract_path'])
        source.update(economic_mechanism=(text or normalized['mechanism']),
                      fresh_reason=(text or normalized['fresh_reason']))
        trial['strategy_contract_sha256'] = self.put(trial['strategy_contract_path'], source)['sha256']
        evidence['parent']['development_interpretation'].update(cashflow={
            'count': 23, 'totals': {'price_pnl': 12.5, 'funding_pnl': -0.2, 'fees': 7.5,
                'slippage_cost': 6.0, 'net_after_slippage': -1.2, 'stress_net': -7.2}})
        rows = [{'sequence': i, 'decision': {'status': 'PROGRAM_PUBLISHED',
                 'hypothesis': normalized['hypothesis'], 'execution_key': str(i) * 64}}
                for i in range(1, rounds + 1)]
        context = supply.compact_context(program, {'status': 'PROGRAM_COMPLETE'}, evidence, rows, self.root)
        observations = json.loads((qualify.B / 'fixtures/observation-template.json').read_bytes())['model_observations']
        policy = json.loads((qualify.B / 'fixtures/retained-policy.json').read_bytes())
        return context, observations, policy

    def test_original_overflow_preimage_vs_candidate(self):
        context, observations, policy = self.feedback()
        before = copy.deepcopy(context)
        if not CANDIDATE:
            with self.assertRaisesRegex(ValueError, 'worker_prompt_transport_budget'):
                contract.model_request(policy, 2, context, observations)
            OBSERVATIONS['feedback_behavior'] = 'PREIMAGE_OVERFLOW_REPRODUCED'
            return
        task = contract.model_request(policy, 2, context, observations)
        self.assertEqual(context, before)
        size = len(task['params']['research_request']) + len(json.dumps(task['params']['input_artifact'], separators=(',', ':')))
        self.assertLessEqual(size, 6200)
        self.assertIn('omitted_text_ref', task['params']['research_request'])
        self.assertIn(contract.digest(context), task['params']['research_request'])
        OBSERVATIONS['feedback_behavior'] = {'status': 'BOUNDED_WITH_FULL_CONTEXT_CUSTODY', 'characters': size}

    @new_only
    def test_four_rounds_escaped_text_preserves_all_cashflow_facts(self):
        for n in range(1, 5):
            context, observations, policy = self.feedback(n, ('\u7814\u7a76"\\\n' * 900)[:4000])
            context.update(predecessor_program='economic-loop-supply-c01-20260919-repair1-run-04',
                           parent_lineage='f' * 64, parent_trial='trial')
            before = copy.deepcopy(context)
            task = contract.model_request(policy, n + 1, context, observations)
            text = task['params']['research_request']
            encoded = text.split('abstain with a specific limitation. ', 1)[1]
            projected = json.loads(encoded)
            self.assertEqual(projected['development_results'][0]['cashflow'], context['development_results'][0]['cashflow'])
            self.assertEqual(projected['development_results'][0]['cashflow_count'], 23)
            self.assertEqual(projected['development_results'][0]['classification'], 'DEVELOPMENT_REJECT')
            self.assertEqual(len(projected['previous_proposals']), n)
            self.assertEqual(context, before)
            self.assertLessEqual(len(text) + len(json.dumps(task['params']['input_artifact'], separators=(',', ':'))), 6200)
            self.assertEqual(task, contract.model_request(policy, n + 1, json.loads(contract.encoded(context)), observations))
            for i, row in enumerate(projected['previous_proposals']):
                original = context['previous_proposals'][i]['hypothesis']
                if isinstance(row['hypothesis'], dict):
                    self.assertEqual(row['hypothesis']['omitted_text_ref'], '/previous_proposals/'+str(i)+'/hypothesis')
                    self.assertEqual(projected['feedback_projection']['full_context_sha256'], contract.digest(context))
                else:
                    self.assertEqual(row['hypothesis'], original)

    @new_only
    def test_omitted_text_changes_still_change_nonce_and_context_hash(self):
        context, observations, policy = self.feedback(4, 'x' * 4000)
        before = contract.model_request(policy, 5, context, observations)
        context['previous_proposals'][0]['hypothesis'] = 'y' * 4000
        after = contract.model_request(policy, 5, context, observations)
        self.assertNotEqual(before['params']['challenge_nonce'], after['params']['challenge_nonce'])
        self.assertNotEqual(before['params']['research_request'], after['params']['research_request'])

    @new_only
    def test_nonprose_overflow_unknown_projection_fail_closed(self):
        context, observations, policy = self.feedback()
        with self.assertRaisesRegex(ValueError, 'transport_budget_nonprose'):
            contract.model_request(policy, 2, context, observations + [{'observed': 'x' * 7000}])
        context['feedback_projection_version'] = 'unknown-v999'
        with self.assertRaisesRegex(ValueError, 'feedback_projection_version'):
            contract.model_request(policy, 2, context, observations)

    @new_only
    def test_omission_is_not_summary_or_novelty_and_abstain_remains_legal(self):
        context, observations, policy = self.feedback(4, 'x' * 4000)
        task = contract.model_request(policy, 5, context, observations)
        text = task['params']['research_request']
        self.assertIn('not mechanism summaries or novelty evidence', text)
        self.assertIn('abstain with a specific limitation', text)
        projected = json.loads(text.split('abstain with a specific limitation. ', 1)[1])
        self.assertFalse(projected['independent_positive_claim'])
        result = contract.normalize_proposal({'abstain': True,
            'data_limitations': ['Essential earlier hypothesis text is omitted; need that exact context.']},
            prior_keys=set(), validate_dsl=validate_execution_contract)
        self.assertTrue(result['abstain'])
        self.assertIn('omitted', result['reopen_if'][0])

    @new_only
    def test_legacy_request_bytes_and_frozen_request_reconstruction(self):
        from qualify import load
        old = load('r3_legacy_contract_control', qualify.B / 'preimage/research_development_supply_contract.py')
        context, observations, policy = self.feedback()
        context.pop('feedback_projection_version')
        context['previous_proposals'][0]['hypothesis'] = 'Short unchanged legacy feedback.'
        self.assertEqual(old.model_request(policy, 2, context, observations),
                         contract.model_request(policy, 2, context, observations))
        self.context['feedback_projection_version'] = contract.FEEDBACK_PROJECTION
        self.task = contract.model_request(self.policy, 1, self.context, [])
        self.request.update(task=self.task, context=self.context, context_sha256=contract.digest(self.context))
        self.save_request()
        supply.validate_request(self.task, self.root)
        self.request['context']['parent_lineage'] = 'mutated'
        self.save_request()
        with self.assertRaisesRegex(ValueError, 'context_identity'):
            supply.validate_request(self.task, self.root)


class Crash(BaseException):
    pass


class FailureSettlementTests(requests.RequestFixture):
    def test_failure_consumed_once_no_new_request_after_replay(self):
        history = self.evidence(lambda ev: ev.update(status_ok=False, model_response=None,
                                                      failure_reason='QF_TURN_NOT_COMPLETED'))
        controller = types.ModuleType('research_program_controller')
        controller.program_runtime = lambda program, root: ({'status': 'PROGRAM_COMPLETE'}, {})
        with patch.dict(sys.modules, {'research_program_controller': controller}), \
             patch.object(supply, 'canonical_request', return_value=history) as reader, \
             patch.object(publication, 'publish_program') as publisher:
            supply.observer_candidate(self.root)
            before = (self.directory / 'decision.json').read_bytes()
            for _ in range(10):supply.observer_candidate(self.root)
        self.assertEqual(reader.call_count, 1)
        self.assertFalse(publisher.called)
        self.assertEqual((self.directory / 'decision.json').read_bytes(), before)
        self.assertEqual(len(supply.rounds_at(self.root, self.policy)), 1)
        self.assertEqual(supply.load(self.root / supply.STATE)['status'], 'WAIT_SAME_CONTRACT_REPAIR')


class PostdeployCheckTests(requests.RequestFixture):
    def check(self):
        return subprocess.run([sys.executable, '-B', str(qualify.B / 'postdeploy_readonly.py'),
            '--root', str(self.root), '--expected', qualify.VARIANT],
            capture_output=True, text=True, timeout=10)

    def stage_code(self):
        directory = self.root / '10_scripts'
        directory.mkdir()
        for path in (qualify.B / qualify.VARIANT).glob('*.py'):
            shutil.copyfile(path, directory / path.name)

    def test_cold_postdeploy_check_has_no_state_write(self):
        self.stage_code()
        before = {str(p): contract.sha(p.read_bytes()) for p in self.root.rglob('*') if p.is_file()}
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        parsed = json.loads(result.stdout)
        self.assertFalse(parsed['observer_called'])
        self.assertEqual(parsed['production_writes'], 0)
        after = {str(p): contract.sha(p.read_bytes()) for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before, after)

    def test_cold_postdeploy_check_rejects_foreign_code(self):
        self.stage_code()
        target = self.root / '10_scripts/research_development_supply.py'
        target.write_bytes(target.read_bytes() + b'\n# foreign code\n')
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('deployed_identity', result.stderr)


class RecoveryTests(requests.RequestFixture):
    def setUp(self):
        super().setUp()
        self.model = proposal()
        self.normalized = contract.normalize_proposal(self.model, prior_keys=set(), validate_dsl=validate_execution_contract)
        self.materialized = self.directory / 'materialized'
        self.package_files = []
        def stage(path, obj):
            ref = self.put(str(self.materialized.relative_to(self.root) / path), obj)
            ref['path'] = path
            self.package_files.append(ref)
            return ref
        strategy = stage('11_packages/new/contract.json', {'execution_contract': self.normalized['execution_contract']})
        task = stage('11_packages/new/task.json', {'params': {'parent_lineage': 'fixture-parent'}})
        draft = stage('11_packages/new/program.json', {'program_id': 'published', 'enabled': False, 'trials': [{
            'trial_id': 'trial', 'strategy_contract_path': strategy['path'], 'strategy_contract_sha256': strategy['sha256'],
            'task_payload_path': task['path'], 'task_payload_sha256': task['sha256']}]})
        raw = stage('11_packages/new/raw.json', {'metadata': 'fixture'})
        bundle = stage('11_packages/fixture-bundle.json', {'bundle': 'fixture'})
        entry = {'candidate_id': 'fixture', 'raw_artifact_path': raw['path'], 'raw_artifact_sha256': raw['sha256'],
                 'execution_contract': {'bundle_filename': 'fixture-bundle.json', 'bundle_sha256': bundle['sha256']}}
        metadata = {'schema_version': 'fixture-v1', 'contract_hash_algorithm': 'fixture-sha', 'entries': [entry]}
        metaref = stage('11_packages/new/metadata.json', metadata)
        self.package = {'program': draft, 'metadata_registry': metaref, 'manifest_sha256': '2' * 64,
                        'files': copy.deepcopy(self.package_files)}
        self.metadata_path = self.root / '09_configs/metadata.json'
        self.put('09_configs/metadata.json', {**metadata, 'entries': []})
        self.producer = types.ModuleType('deterministic_validator_metadata_artifact_producer')
        self.producer.CONTRACT_REGISTRY_SCHEMA = 'fixture-v1'
        self.producer.CONTRACT_HASH_ALGORITHM = 'fixture-sha'
        self.producer.CONTRACT_REGISTRY = self.metadata_path
        self.producer.LOCK_PATH = self.root / 'metadata.lock'
        self.producer.contract_matches = lambda row, execution: row['execution_contract'] == execution
        self.states = {'old': ({'status': 'PROGRAM_COMPLETE'}, {}), 'published': ({'status': 'READY'}, {})}
        self.controller = types.ModuleType('research_program_controller')
        self.controller.load = lambda p: json.loads(Path(p).read_bytes())
        self.controller.validate_program = lambda program, now: program
        self.controller.program_runtime = lambda program, root: self.states[program['program_id']]
        self.validation_calls = 0
        def validate(root, active, controller):
            self.validation_calls += 1
            return {'first_task_id': 'synthetic-not-dispatched', 'semantic_admission': 'PASS', 'canonical_write': False}
        self.validate = validate
        def publish(*args):
            return publication.publish_transaction(self.root, self.directory, self.request, self.package,
                                                   self.controller, self.producer, validate=self.validate)
        self.publish = publish
        def model(ev):
            ev['model_response'] = {**self.model, 'challenge_nonce': self.task['params']['challenge_nonce']}
        self.history = self.evidence(model)
        for patcher in (patch.dict(sys.modules, {'research_program_controller': self.controller,
                            'deterministic_validator_metadata_artifact_producer': self.producer}),
                        patch.object(supply, 'canonical_request', return_value=self.history),
                        patch.object(publication, 'publish_program', side_effect=publish)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def interrupt_decision(self):
        original = supply.frozen
        def interrupted(path, raw):
            if path == self.directory / 'decision.json':
                raise Crash('decision_after_publication')
            return original(path, raw)
        with patch.object(supply, 'frozen', side_effect=interrupted):
            with self.assertRaises(Crash):
                supply.observer_candidate(self.root)
        self.assertTrue((self.directory / 'publication.json').exists())
        self.assertFalse((self.directory / 'decision.json').exists())

    def complete(self):
        evidence = self.put('03_evidence/development-synthetic.json', {'not_economic_evidence': True})
        self.states['published'] = ({'status': 'PROGRAM_COMPLETE'}, {'trial': evidence})

    def test_restart_recovers_publication_before_dedup_and_counts_once(self):
        self.interrupt_decision()
        registry_bytes = (self.root / supply.REGISTRY).read_bytes()
        receipt_bytes = (self.directory / 'publication.json').read_bytes()
        supply.observer_candidate(self.root)
        if not CANDIDATE:
            self.assertFalse((self.directory / 'decision.json').exists())
            self.complete()
            supply.observer_candidate(self.root)
            decision = supply.load(self.directory / 'decision.json')
            self.assertEqual(decision['status'], 'PROPOSAL_REJECTED')
            OBSERVATIONS['restart_behavior'] = 'PREIMAGE_LOST_PUBLICATION_REPRODUCED'
            return
        decision = supply.load(self.directory / 'decision.json')
        self.assertEqual(decision['status'], 'PROGRAM_PUBLISHED')
        self.assertEqual(self.validation_calls, 1, 'Recovery must not perform a second admission')
        self.assertEqual((self.root / supply.REGISTRY).read_bytes(), registry_bytes)
        self.assertEqual((self.directory / 'publication.json').read_bytes(), receipt_bytes)
        frozen = (self.directory / 'decision.json').read_bytes()
        for _ in range(3):
            supply.observer_candidate(self.root)
        self.assertEqual((self.directory / 'decision.json').read_bytes(), frozen)
        p = basics.policy()
        p['budget'].update(max_proposals=5, max_economic_executions=4)
        rounds = [{'sequence': 1, 'decision': decision}] + [
            {'sequence': i, 'decision': {'status': 'PROGRAM_PUBLISHED'}} for i in range(2, 5)]
        self.assertEqual(contract.decision(p, rounds, 'PROGRAM_COMPLETE', datetime.now(timezone.utc))['status'],
                         'WAIT_BOUNDED_ALLOCATION_REVIEW')
        OBSERVATIONS['restart_behavior'] = {'status': 'COUNTED_ONCE_WHILE_PROGRAM_READY', 'admission_previews': 1,
                                           'registry_unchanged': True, 'receipt_unchanged': True}

    @new_only
    def test_already_completed_publication_is_not_rejected_as_duplicate(self):
        self.interrupt_decision()
        self.complete()
        # Stop after decision repair, before an unrelated new model reservation.
        original = supply.model_request
        def next_round_only(policy, sequence, context, observations):
            if sequence>1:raise ValueError('next_round_boundary')
            return original(policy, sequence, context, observations)
        with patch.object(supply, 'model_request', side_effect=next_round_only):
            with self.assertRaisesRegex(ValueError, 'next_round_boundary'):
                supply.observer_candidate(self.root)
        self.assertEqual(supply.load(self.directory / 'decision.json')['status'], 'PROGRAM_PUBLISHED')

    @new_only
    def test_pointer_visible_missing_receipt_recovers_with_prior_proof(self):
        replace = publication.replace_checked
        def interrupted(path, before, after):
            replace(path, before, after)
            if path == self.root / supply.REGISTRY:
                raise Crash('pointer_visible_before_receipt')
        with patch.object(publication, 'replace_checked', side_effect=interrupted):
            with self.assertRaises(Crash):
                supply.observer_candidate(self.root)
        self.assertFalse((self.directory / 'publication.json').exists())
        supply.observer_candidate(self.root)
        self.assertEqual(supply.load(self.directory / 'decision.json')['status'], 'PROGRAM_PUBLISHED')
        self.assertEqual(self.validation_calls, 1)

    @new_only
    def test_unpublished_partial_validation_failure_recovers_without_extra_slot(self):
        original = self.validate
        self.validate = lambda *args: (_ for _ in ()).throw(ValueError('fixture_validation_failed'))
        before = (self.root / supply.REGISTRY).read_bytes()
        with self.assertRaisesRegex(ValueError, 'fixture_validation_failed'):
            supply.observer_candidate(self.root)
        self.assertEqual((self.root / supply.REGISTRY).read_bytes(), before)
        self.assertFalse((self.directory / 'decision.json').exists())
        self.validate = original
        supply.observer_candidate(self.root)
        self.assertEqual(supply.load(self.directory / 'decision.json')['status'], 'PROGRAM_PUBLISHED')
        self.assertEqual(len(supply.rounds_at(self.root, self.policy)), 1)

    @new_only
    def test_receipt_policy_request_proof_and_registry_conflicts_block(self):
        self.interrupt_decision()
        changes = [('publication.json', 'request_task_id', 'foreign'),
                   ('publication-intent.json', 'policy_sha256', '0' * 64),
                   ('prepublication-validation.json', 'validated_before_cas', False)]
        for name, key, value in changes:
            path = self.directory / name
            old = path.read_bytes()
            changed = json.loads(old); changed[key] = value
            path.write_bytes(contract.encoded(changed))
            with self.subTest(name=name), self.assertRaises(ValueError):
                supply.observer_candidate(self.root)
            self.assertFalse((self.directory / 'decision.json').exists())
            path.write_bytes(old)
        registry = self.root / supply.REGISTRY
        old = registry.read_bytes()
        value = json.loads(old); value['programs'][-1]['sha256'] = '0' * 64
        registry.write_bytes(contract.encoded(value))
        with self.assertRaisesRegex(ValueError, 'current_registry_binding'):
            supply.observer_candidate(self.root)
        self.assertEqual(registry.read_bytes(), contract.encoded(value))
        self.assertFalse((self.directory / 'decision.json').exists())

    @new_only
    def test_missing_proof_mutated_deployed_bytes_and_auth_fail_closed(self):
        self.interrupt_decision()
        proof = self.directory / 'prepublication-validation.json'
        raw = proof.read_bytes(); proof.unlink()
        with self.assertRaises(FileNotFoundError):
            supply.observer_candidate(self.root)
        proof.write_bytes(raw)
        path = self.root / '11_packages/new/contract.json'
        raw = path.read_bytes(); path.write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'reference_identity'):
            supply.observer_candidate(self.root)
        path.write_bytes(raw)
        self.history['evidence_index'][0]['producer_attestation']['authenticated_scope'] = 'anonymous'
        with self.assertRaisesRegex(ValueError, 'authenticated_claim_binding'):
            supply.observer_candidate(self.root)
        self.assertFalse((self.directory / 'decision.json').exists())

    @new_only
    def test_past_rejection_with_publication_never_silently_refunds(self):
        self.interrupt_decision()
        raw = contract.encoded({'status': 'PROPOSAL_REJECTED', 'reason': 'historical misclassification'})
        (self.directory / 'decision.json').write_bytes(raw)
        with self.assertRaisesRegex(ValueError, 'requires_correction'):
            supply.observer_candidate(self.root)
        self.assertEqual((self.directory / 'decision.json').read_bytes(), raw)

    @new_only
    def test_recovery_preserves_legitimate_newer_owner_and_disabled_old_program(self):
        self.interrupt_decision()
        path = self.root / supply.REGISTRY
        before = path.read_bytes()
        previous = next(r for r in json.loads(before)['programs'] if r.get('enabled'))
        next_ref = self.put('11_packages/later/program.json', {'program_id': 'later', 'trials': []})
        successor = publication.successor_registry(before, previous, next_ref)
        path.write_bytes(successor)
        self.states['later'] = ({'status': 'READY'}, {})
        supply.observer_candidate(self.root)
        self.assertEqual(path.read_bytes(), successor)
        self.assertEqual(supply.load(self.directory / 'decision.json')['status'], 'PROGRAM_PUBLISHED')
        current = json.loads(path.read_bytes())
        self.assertEqual(len([r for r in current['programs'] if r.get('enabled')]), 1)
        self.assertEqual(next(r for r in current['programs'] if r['path'] == previous['path'])['enabled'], False)

    @new_only
    def test_duplicate_active_owners_fail_closed_on_receipt_replay(self):
        self.interrupt_decision()
        path = self.root / supply.REGISTRY
        current = json.loads(path.read_bytes())
        current['programs'][0]['enabled'] = True
        before = contract.encoded(current)
        path.write_bytes(before)
        with self.assertRaisesRegex(ValueError, 'current_registry_binding'):
            supply.observer_candidate(self.root)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((self.directory / 'decision.json').exists())

    @new_only
    def test_unpublished_intent_does_not_bypass_new_inflight_parent(self):
        self.validate = lambda *args: (_ for _ in ()).throw(ValueError('fixture_validation_failed'))
        with self.assertRaises(ValueError):
            supply.observer_candidate(self.root)
        self.states['old'] = ({'status': 'RUNNING'}, {})
        before = (self.root / supply.REGISTRY).read_bytes()
        with self.assertRaisesRegex(ValueError, 'predecessor_in_flight'):
            supply.observer_candidate(self.root)
        self.assertEqual((self.root / supply.REGISTRY).read_bytes(), before)
        self.assertFalse((self.directory / 'decision.json').exists())
