"""Isolated mocks only: no Hub/API/model/register/signature creation."""
from contextlib import ExitStack, redirect_stdout
from datetime import datetime, timezone
import ast
import copy
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch
import activate as A


class R:
    def __init__(self):
        self.calls = []
        retained = Path(__file__).resolve().parents[3] / 'rollout-r18/retained/deploy_accepted.py'
        body = retained.read_bytes()
        assert A.sha(body) == '2565b1c8f6f1b108313e9724cc7db698f2278bbb7e304526dc22589973ef25fa'
        nodes = [n for n in ast.parse(body).body if isinstance(n, ast.FunctionDef)
            and n.name in {'restore_files', 'recover_after_failure'}]
        ns = dict(raw=A.raw, atomic=lambda *a: self.atomic(*a),
            stop_owners=lambda: self.stop_owners(), restore_files=lambda *a: self.restore_files(*a),
            command=lambda *a: self.command(*a),
            start_owners_serialized=lambda *a: self.start_owners_serialized(*a),
            owner_readiness_budget=self.owner_readiness_budget,
            OUT=A.HERE/'activation', time=time, encoded=A.encoded, json=json, sys=sys)
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(retained), 'exec'), ns)
        self.restore_files = ns['restore_files']; self.recover_after_failure = ns['recover_after_failure']
    def atomic(self, path, body, mode=0o644):
        self.calls.append(('atomic', path))
        path.write_bytes(body)
    def stop_owners(self): self.calls.append(('stop',))
    def command(self, *args): self.calls.append(('command', *args)); return ''
    def owner_readiness_budget(self): return 90
    def start_owners_serialized(self, seconds):
        self.calls.append(('restart', seconds)); return {'status': 'ok'}


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='activation-r5-', dir='/tmp')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.here = self.root / '04_reports/r5'; self.here.mkdir(parents=True)
        self.stack = ExitStack(); self.addCleanup(self.stack.close)
        for name, value in (('ROOT', self.root), ('HERE', self.here)):
            self.stack.enter_context(patch.object(A, name, value))
        self.policy = {'policy_id': 'economic-loop-c01-finite-governed-successor-11',
            'not_before': '2026-10-01T00:00:00Z', 'expires_at': '2026-10-02T00:00:00Z',
            'budget': {'max_proposals': 2, 'max_economic_executions': 1}, 'review_consumer': 'existing observer'}
        self.policy_ref = {'path': A.POLICY_PATH, 'sha256': A.POLICY_PIN}
        self.migration = {'path': '04_reports/migration.json', 'sha256': 'a'*64}
        self.material = {'path': '04_reports/reopen.json', 'sha256': 'b'*64}
        self.before = A.encoded({'programs': [{'old': True}], 'development_supply': {
            **self.policy_ref, 'enabled': True, 'consumer_migration': self.migration,
            'initial_material': {'unchanged': True}, 'material_reopen_admission_enabled': False}})
        self.descriptor = {'source_sequence': 1, 'target_sequence': 2, 'max_new_requests': 1,
            'expires_at': self.policy['expires_at']}
        self.rows = [{'sequence': 1, 'request': {'sequence': 1}, 'decision': {'status': 'EXECUTION_FAILURE'},
            'directory': self.root / 'requests/001'}]
        self.now = datetime(2026, 10, 1, 12, tzinfo=timezone.utc)

    def test_exact_two_field_same_policy_CAS_no_future_gate(self):
        after = json.loads(A.transform(self.before, self.policy_ref, self.migration, self.material))
        expected = json.loads(self.before)
        expected['development_supply'].update(material_reopen=self.material, material_reopen_admission_enabled=True)
        self.assertEqual(after, expected)
        self.assertFalse(json.loads(self.before)['development_supply']['material_reopen_admission_enabled'])
        self.assertNotIn('receiver', after)
        self.assertEqual(after['programs'], json.loads(self.before)['programs'])

    def test_transform_rejects_wrong_policy_migration_existing_pointer(self):
        for pointer_change in ({'sha256': '0'*64}, {'consumer_migration': self.material},
            {'enabled': False}, {'material_reopen_admission_enabled': True}, {'material_reopen': self.material}):
            value = json.loads(self.before); value['development_supply'].update(pointer_change)
            with self.subTest(change=pointer_change), self.assertRaises(ValueError):
                A.transform(A.encoded(value), self.policy_ref, self.migration, self.material)

    def test_remaining_caps_deadline_no_retry_no_new_allocation(self):
        A.gate(self.policy, self.rows, self.descriptor, self.now)
        with self.assertRaises(ValueError):
            A.gate(self.policy, self.rows, self.descriptor, datetime(2026, 10, 2, tzinfo=timezone.utc))
        for field, bad in (('max_proposals', 3), ('max_economic_executions', 0), ('max_economic_executions', True)):
            value = copy.deepcopy(self.policy); value['budget'][field] = bad
            with self.assertRaises(ValueError): A.gate(value, self.rows, self.descriptor, self.now)
        for rows in ([], self.rows + copy.deepcopy(self.rows), [{'sequence': 1, 'request': {'sequence': 1},
            'decision': {'status': 'PROGRAM_PUBLISHED'}}]):
            with self.assertRaises(ValueError): A.gate(self.policy, rows, self.descriptor, self.now)
        for field, bad in (('target_sequence', 3), ('max_new_requests', 2), ('source_sequence', True)):
            value = self.descriptor | {field: bad}
            with self.assertRaises(ValueError): A.gate(self.policy, self.rows, value, self.now)

    def plan(self):
        target = self.root / '09_configs/research_programs_v1.json'; target.parent.mkdir()
        target.write_bytes(self.before)
        config = self.root / '09_configs/research_settlement_receiver.json'; config.write_bytes(b'CURRENT_UNCHANGED')
        database = self.root / 'database.db'; database.write_bytes(b'NEVER_RESTORE')
        return {'before': self.before, 'after': A.transform(self.before, self.policy_ref, self.migration, self.material),
            'runtime': {'path': '04_reports/runtime.json', 'sha256': 'c'*64},
            'actor': {'path': '04_reports/actor.json', 'sha256': 'd'*64},
            'review': {'path': '04_reports/software-review.json', 'sha256': 'e'*64},
            'consumption': {'path': '04_reports/consumption.json', 'sha256': 'f'*64},
            'policy': self.policy_ref, 'descriptor': self.material, 'receiver_config': A.reference(config),
            '_recheck': lambda expected: self.assertEqual(target.read_bytes(), expected)}, target

    def test_receipt_last_original_atomic_no_future_resource(self):
        plan, target = self.plan(); retained = R(); stages = []
        original = A.exclusive
        def save(path, value):
            stages.append(path.name)
            if path.name == 'receipt.json': self.assertEqual(target.read_bytes(), plan['after'])
            return original(path, value)
        with patch.object(A, 'exclusive', side_effect=save):
            receipt = A.commit(plan, retained)
        self.assertEqual(stages[-1], 'receipt.json')
        self.assertFalse(receipt['new_allocation'])
        self.assertEqual(receipt['future_receiver_status'], 'PENDING_SEPARATE_NOT_ADMISSION_GATE')
        self.assertEqual([x[0] for x in retained.calls if x[0] != 'command'], ['stop', 'atomic', 'restart'])
        self.assertEqual((self.root/'database.db').read_bytes(), b'NEVER_RESTORE')

    def test_exclusive_marker_no_auto_retry(self):
        plan, target = self.plan(); retained = R()
        A.commit(plan, retained)
        count = len(retained.calls)
        with self.assertRaises(ValueError): A.commit(plan, retained)
        self.assertEqual(len(retained.calls), count)

    def test_preCAS_foreign_writer_no_effects(self):
        plan, target = self.plan(); target.write_bytes(b'FOREIGN')
        retained = R()
        with self.assertRaises(ValueError): A.commit(plan, retained)
        self.assertEqual(retained.calls, [])
        self.assertFalse((self.here/'activation/attempt.json').exists())

    def test_atomic_failure_registry_only_recovery(self):
        plan, target = self.plan(); retained = R()
        original_atomic = retained.atomic; first = [True]
        def failure(path, body, mode=0o644):
            original_atomic(path, body, mode)
            if first[0]:
                first[0] = False; raise OSError('synthetic after replace')
        retained.atomic = failure
        with self.assertRaises(OSError): A.commit(plan, retained)
        self.assertEqual(target.read_bytes(), plan['before'])
        self.assertEqual((self.root/'database.db').read_bytes(), b'NEVER_RESTORE')
        self.assertTrue((self.here/'activation/attempt.json').exists())
        self.assertFalse((self.here/'activation/receipt.json').exists())
        self.assertEqual(json.loads((self.here/'activation/failure.json').read_bytes())['recovery']['status'],
            'AFFECTED_CODE_AND_OWNERS_RESTORED')

    def test_receipt_failure_preserves_attempt_and_rollback_custody(self):
        plan, target = self.plan(); retained = R(); original = A.exclusive
        def fail(path, value):
            if path.name == 'receipt.json': raise OSError('synthetic receipt failure')
            return original(path, value)
        with patch.object(A, 'exclusive', side_effect=fail), self.assertRaises(OSError): A.commit(plan, retained)
        self.assertEqual(target.read_bytes(), plan['before'])
        self.assertTrue((self.here/'activation/failure.json').exists())
        with self.assertRaises(ValueError): A.commit(plan, retained)

    def test_receipt_postwrite_error_not_current_proof(self):
        plan, target = self.plan(); retained = R(); original = A.exclusive
        def fail(path, value):
            original(path, value)
            if path.name == 'receipt.json': raise OSError('synthetic after fsync')
        with patch.object(A, 'exclusive', side_effect=fail), self.assertRaises(OSError): A.commit(plan, retained)
        self.assertEqual(target.read_bytes(), plan['before'])
        self.assertTrue(json.loads((self.here/'activation/receipt.json').read_bytes())['requires_current_readback'])
        self.assertTrue(json.loads((self.here/'activation/failure.json').read_bytes())['receipt_not_current_proof'])

    def test_postCAS_foreign_writer_not_overwritten(self):
        plan, target = self.plan(); retained = R()
        original_atomic = retained.atomic
        def fail(path, body, mode=0o644):
            if path == target: path.write_bytes(b'FOREIGN'); raise OSError('synthetic foreign writer')
            original_atomic(path, body, mode)
        retained.atomic = fail
        with self.assertRaises(OSError): A.commit(plan, retained)
        self.assertEqual(target.read_bytes(), b'FOREIGN')
        self.assertFalse(any(x[0] == 'restart' for x in retained.calls))
        self.assertIn('restore', json.loads((self.here/'activation/failure.json').read_bytes())['recovery']['recovery_errors'])

    def test_receiver_config_is_unchanged_CAS_not_authority(self):
        plan, target = self.plan()
        (self.root/'09_configs/research_settlement_receiver.json').write_bytes(b'CHANGED')
        retained = R()
        with self.assertRaises(ValueError): A.commit(plan, retained)
        self.assertEqual(retained.calls, [])

    def test_pre_stop_recheck_failure_has_zero_lifecycle_or_registry_effect(self):
        plan, target = self.plan(); retained = R()
        def reject(expected): raise ValueError('changed current source/history/expiry')
        plan['_recheck'] = reject
        with self.assertRaises(ValueError): A.commit(plan, retained)
        self.assertFalse(any(c[0] in {'stop', 'restart', 'atomic'} for c in retained.calls))
        self.assertEqual(target.read_bytes(), plan['before'])
        self.assertEqual(json.loads((self.here/'activation/failure.json').read_bytes())['recovery']['status'],
            'NO_OWNER_OR_REGISTRY_ACTION_BEFORE_STOP')

    def test_partial_stop_failure_uses_exact_original_recovery(self):
        plan, target = self.plan(); retained = R(); calls = [0]
        def stop():
            calls[0] += 1; retained.calls.append(('stop',))
            if calls[0] == 1: raise OSError('partial stop')
        retained.stop_owners = stop
        with self.assertRaises(OSError): A.commit(plan, retained)
        self.assertEqual(calls[0], 2); self.assertEqual(target.read_bytes(), plan['before'])
        failure = json.loads((self.here/'activation/failure.json').read_bytes())
        self.assertFalse(failure['recovery']['writes_started']); self.assertFalse(failure['recovery']['database_restored'])

    def test_post_drain_changed_guard_recovers_without_registry_write(self):
        plan, target = self.plan(); retained = R(); calls = [0]
        def reject(expected):
            calls[0] += 1
            if calls[0] == 2: raise ValueError('expired or changed after drain')
        plan['_recheck'] = reject
        with self.assertRaises(ValueError): A.commit(plan, retained)
        self.assertEqual(target.read_bytes(), plan['before'])
        self.assertFalse(any(c[0] == 'atomic' and c[1] == target for c in retained.calls))
        self.assertTrue(any(c[0] == 'restart' for c in retained.calls))

    def test_health_failure_original_registry_restore_no_DB(self):
        plan, target = self.plan(); retained = R(); original = retained.start_owners_serialized; calls = [0]
        def health(seconds):
            calls[0] += 1
            if calls[0] == 1: raise OSError('health failure')
            return original(seconds)
        retained.start_owners_serialized = health
        with self.assertRaises(OSError): A.commit(plan, retained)
        self.assertEqual(target.read_bytes(), plan['before']); self.assertEqual(calls[0], 2)
        self.assertEqual((self.root/'database.db').read_bytes(), b'NEVER_RESTORE')

    def test_economic_intent_is_not_unused_budget(self):
        self.rows[0]['directory'].mkdir(parents=True)
        for name in ('publication.json', 'publication-intent.json', 'allocation.json'):
            path = self.rows[0]['directory']/name; path.write_bytes(b'spent or unknown effect')
            with self.assertRaises(ValueError): A.gate(self.policy, self.rows, self.descriptor, self.now)
            path.unlink()

    def test_admission_terminal_current_program_and_original_edge(self):
        state = {'terminal': None, 'choose': 'WAIT_SAME_CONTRACT_REPAIR', 'selected': True}
        calls = []
        planning = copy.deepcopy(self.rows)
        planning[-1]['decision'].update(status='ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION',
            planning_disposition={'version': 'verified_format_rejected_semantic_abstention_v2'}, reopen_if=['binary ratio'])
        S = types.SimpleNamespace(rounds_at=lambda *a:self.rows, planning_rounds=lambda *a:planning,
            load=lambda *a:{}, checked=lambda *a:'original-program',
            decision=lambda *a:{'status':state['choose']}, verify_material_predecessor=lambda *a:calls.append('canonical'))
        F = types.SimpleNamespace(verify_policy=lambda *a,**k:calls.append('original_finite_admission'))
        selected = {'descriptor': self.descriptor, 'request_grammar_projection': {'execution_schema':'deterministic_hypothesis_dsl_v3'}}
        Reopen = types.SimpleNamespace(eligible=lambda *a:selected if state['selected'] else None)
        modules = {'research_supply_versions': types.SimpleNamespace(terminal_if_current=lambda *a:state['terminal']),
            'research_program_controller': types.SimpleNamespace(program_runtime=lambda *a:({'status':'REAL_CURRENT'},{}))}
        prospective = {'programs':[{'enabled':True}]}
        with patch.object(A.importlib,'import_module',side_effect=lambda name:modules[name]):
            self.assertEqual(A.admission(S,F,Reopen,self.policy,prospective,self.descriptor,self.now), selected)
            for status in ('WAIT_CURRENT_PROGRAM','WAIT_BOUNDED_ALLOCATION_REVIEW','RECONCILE_REQUEST','PREPARE_REQUEST'):
                state['choose'] = status
                with self.assertRaises(ValueError): A.admission(S,F,Reopen,self.policy,prospective,self.descriptor,self.now)
            state['choose'] = 'WAIT_SAME_CONTRACT_REPAIR'; state['terminal'] = {'terminal': True}
            count = len(calls)
            with self.assertRaises(ValueError): A.admission(S,F,Reopen,self.policy,prospective,self.descriptor,self.now)
            self.assertEqual(len(calls), count)
            state['terminal'] = None; state['selected'] = False
            with self.assertRaises(ValueError): A.admission(S,F,Reopen,self.policy,prospective,self.descriptor,self.now)

    def test_partial_002_reservation_cannot_be_activated(self):
        directory = self.root/Path(A.POLICY_PATH).parent/'requests/002'; directory.mkdir(parents=True)
        S = types.SimpleNamespace(rounds_at=lambda *a:self.rows)
        with patch.object(A.importlib,'import_module',return_value=types.SimpleNamespace(terminal_if_current=lambda *a:None)):
            with self.assertRaisesRegex(ValueError,'no_partial_reservation002'):
                A.admission(S,None,None,self.policy,{},self.descriptor,self.now)

    def test_actual_frozen_scope_and_runtime_replay_proof_readonly(self):
        original = Path(__file__).resolve().parent.parent/'deployment'
        manifest_raw = (original/'review/manifest.json').read_bytes()
        runtime_raw = (original/'runtime-review/manifest.json').read_bytes()
        receipt_raw = (original.parent/'deployment-recovery-r6/run/deployment.json').read_bytes()
        self.assertEqual(A.sha(manifest_raw), A.SOURCE_PIN); self.assertEqual(A.sha(runtime_raw), A.RUNTIME_PIN)
        self.assertEqual(A.sha(receipt_raw), A.DEPLOYMENT_PIN)
        source, runtime = json.loads(manifest_raw), json.loads(runtime_raw)
        for key in A.UNCHANGED: self.assertEqual(runtime[key], source[key])
        self.assertEqual(source['consumer_migration_scope']['policy'], self.policy_ref)
        self.assertEqual(len(source['consumer_migration_scope']['replacement_source_pins']),24)
        stdout = json.loads((original.parent/'deployment-recovery-r6/run/runtime.stdout').read_bytes())
        self.assertTrue(stdout['complete_old_task_replay']); self.assertTrue(stdout['raw_evidence_unchanged'])
        self.assertFalse(stdout['verify_only']); self.assertEqual(stdout['legacy_request_sha256'],
            source['consumer_migration_scope']['reopen_basis']['prior_request']['sha256'])
        self.assertEqual(json.loads(receipt_raw)['receiver_source_factory_dependency']['status'],
            'PENDING_NEW_SOURCE_AND_RECEIVER_QUALIFICATION')
        # This is owner proof readback, NOT an H58 acceptance assertion.

    def test_exact_actor_signature_event_and_target(self):
        signature = {'path': '15_hub_acceptance/actual.json', 'sha256': 's'}
        event = {'event_id': 'CURRENT_ACTUAL'}
        actor = {'schema_version': 'research_supply_migration_acceptance_v1',
            'signature': signature, 'registry_readback': {'path': '04_reports/event.json', 'sha256': 'e'}}
        target = self.root/'04_reports/runtime.json'; target.write_bytes(b'RUNTIME_BYTES')
        signed = {'reviewed_by': 'cloud-hub-01 / Hermes', 'decision': 'ACCEPTED_WITH_NOTES',
            'manifest_path': str(target), 'manifest_sha256': A.sha(b'RUNTIME_BYTES'), 'active_root_sha256': 'ROOT'}
        factory = types.SimpleNamespace(ORIGINAL_IDENTITY='identity.py', ORIGINAL_IDENTITY_SHA='i', ORIGINAL_AUTHORITY={})
        reader = types.SimpleNamespace(_accepted=lambda *a: (signature, A.encoded(event)))
        h = types.SimpleNamespace(decode=json.loads, checked_ref=lambda *a: A.encoded(signed))
        identity = types.SimpleNamespace(original=lambda r:(h,reader), authority_registry=lambda *a:
            types.SimpleNamespace(root_sha256=lambda:'ROOT'))
        actor_ref = {'path': '04_reports/actor.json', 'sha256': 'a'}
        def checked(ref):
            return A.encoded(actor if ref == actor_ref else event)
        with patch.object(A, 'checked', side_effect=checked), patch.object(A, 'module', return_value=identity):
            self.assertEqual(A.original_acceptance(factory, actor_ref, target), actor)
            for field, bad in (('decision', 'REJECTED'), ('manifest_path', '/wrong'),
                ('manifest_sha256', 'wrong'), ('active_root_sha256', 'wrong')):
                old = signed[field]; signed[field] = bad
                with self.assertRaises(ValueError): A.original_acceptance(factory, actor_ref, target)
                signed[field] = old
            actor['signature'] = {'path': '15_hub_acceptance/wrong.json', 'sha256':'w'}
            with self.assertRaises(ValueError): A.original_acceptance(factory, actor_ref, target)

    def test_independent_review_exact_bundle_no_H_or_new_resource_claim(self):
        names = ['activate.py', 'test_activation.py', 'README.md', 'tests.raw.txt']
        for name in names: (self.here/name).write_bytes(b'SYNTHETIC_REVIEW_BYTES')
        bundle = {'schema_version': 'same_policy_activation_builder_bundle_v1', 'scope': A.SCOPE,
            'files': [dict(A.reference(self.here/name), bytes=len((self.here/name).read_bytes())) for name in names]}
        (self.here/'bundle.json').write_bytes(A.encoded(bundle))
        review = {'schema_version': 'same_policy_activation_software_review_v1', 'reviewer': 'Copernicus',
            'approved': True, 'bundle': A.reference(self.here/'bundle.json'), 'scope': A.SCOPE,
            'Hermes_acceptance': False, 'new_native_purpose': False, 'new_resource_authority': False}
        path = self.root/'04_reports/independent-review.json'
        path.write_bytes(A.encoded(review))
        self.assertEqual(A.software_review(A.reference(path)), review)
        for key, value in [('approved', False), ('reviewer', 'Builder'), ('Hermes_acceptance', True),
            ('new_native_purpose', True), ('scope', 'FUTURE12')]:
            path.write_bytes(A.encoded(review | {key: value}))
            with self.assertRaises(ValueError): A.software_review(A.reference(path))
        path.write_bytes(A.encoded(review)); (self.here/'activate.py').write_bytes(b'DRIFT')
        with self.assertRaises(ValueError): A.software_review(A.reference(path))

    def test_assessment_uses_original_guards_on_prospective_copy_future_pending(self):
        delivery = self.root/'04_reports/r4/deployment'
        runtime_path = delivery/'runtime-review/manifest.json'
        source_path = delivery/'review/manifest.json'
        for folder in ('review', 'runtime-review', 'runtime', 'accepted'): (delivery/folder).mkdir(parents=True)
        policy_path = self.root/A.POLICY_PATH; policy_path.parent.mkdir(parents=True)
        policy_path.write_bytes(A.encoded(self.policy)); policy_ref = A.reference(policy_path)
        config = self.root/'09_configs/research_settlement_receiver.json'; config.parent.mkdir()
        config.write_bytes(b'CURRENT_MANAGEMENT_NOT_FUTURE_AUTHORITY')
        pins = {'synthetic_source.py': 'a'*64}
        basis = {'prior_request': {'path': 'prior-request', 'sha256': 'r'},
            'prior_decision': {'path': 'prior-decision', 'sha256': 'd'},
            'negative_interpretation_reference': {'path': 'negative', 'sha256': 'n'}}
        scope = {'policy': policy_ref, 'policy_id': self.policy['policy_id'], 'replacement_source_pins': pins, 'reopen_basis': basis}
        actor = {'path': str((delivery/'accepted/actor-receipt.json').relative_to(self.root)), 'sha256': 's'}
        recovery = self.root/'04_reports/r4/deployment-recovery-r6'
        (recovery/'run').mkdir(parents=True)
        source = {key: {} for key in A.UNCHANGED}
        source.update(consumer_migration_scope=scope,
            launcher_plan={'launchers': [], 'receiver_config_unchanged': A.reference(config)})
        source_path.write_bytes(A.encoded(source)); source_ref = A.reference(source_path)
        migration = {'scope': scope, 'acceptance': actor}
        (delivery/'accepted/consumer_migration.json').write_bytes(A.encoded(migration))
        migration_ref = A.reference(delivery/'accepted/consumer_migration.json')
        descriptor = self.descriptor | {'schema_version': 'research_supply_material_reopen_v5_expression_capability',
            'policy_reference': policy_ref, 'expression_migration_reference': migration_ref,
            'prior_request': basis['prior_request'], 'prior_decision': basis['prior_decision'],
            'prior_governance_negative_interpretation': basis['negative_interpretation_reference']}
        (delivery/'runtime/reopen-descriptor.json').write_bytes(A.encoded(descriptor))
        descriptor_ref = A.reference(delivery/'runtime/reopen-descriptor.json')
        proof = {'status': 'POLICY11_HELD_AUTHENTICATED_GRAMMAR_PASS', 'verify_only': False,
            'raw_evidence_unchanged': True, 'prospective_reopen': descriptor_ref, 'dispatch': False,
            'complete_old_task_replay': True, 'source_manifest': source_ref, 'model_calls': 0,
            'economic_executions': 0, 'material_reopen_enabled': False}
        (recovery/'run/runtime.stdout').write_bytes(A.encoded(proof))
        (recovery/'run/runtime.stderr').write_bytes(b'')
        exit_record = {'returncode': 0, 'timeout': False, 'no_retry': True,
            'stdout': A.reference(recovery/'run/runtime.stdout'), 'stderr': A.reference(recovery/'run/runtime.stderr')}
        (recovery/'run/runtime-exit.json').write_bytes(A.encoded(exit_record))
        probe_ref = A.reference(recovery/'run/runtime-exit.json')
        deployment = {'manifest': source_ref, 'qualification': actor, 'probe': probe_ref,
            'material_reopen_enabled': False, 'dispatch': False, 'status': 'DEPLOYED_HELD_PENDING_INDEPENDENT_RUNTIME_ACCEPTANCE'}
        (recovery/'run/deployment.json').write_bytes(A.encoded(deployment))
        runtime = dict(source, registry_role='CURRENT_FROZEN_DELIVERY', qualification_manifest=source_ref,
            qualification=actor, reopen_candidate=descriptor_ref, actual_probe=probe_ref,
            deployment=A.reference(recovery/'run/deployment.json'), receiver_source_factory_dependency={'status':'PENDING'},
            files=[dict(A.reference(p), bytes=len(p.read_bytes())) for p in
                (delivery/'runtime/reopen-descriptor.json', recovery/'run/runtime-exit.json',
                 recovery/'run/runtime.stdout', recovery/'run/runtime.stderr', recovery/'run/deployment.json')])
        runtime_path.write_bytes(A.encoded(runtime)); runtime_ref = A.reference(runtime_path)
        runtime_actor_path = delivery/'runtime-accepted/actor-receipt.json'; runtime_actor_path.parent.mkdir()
        event_path = runtime_actor_path.with_name('registry-event.json'); event_path.write_bytes(A.encoded({'event_id':'actual-runtime'}))
        runtime_actor_path.write_bytes(A.encoded({'registry_readback':A.reference(event_path)}))
        runtime_actor_ref = A.reference(runtime_actor_path)
        consumption_path = delivery.parent/'qualification/native/runtime/consumption.json'
        consumption_path.parent.mkdir(parents=True)
        capture = consumption_path.parent/'capture.json'; capture.write_bytes(b'synthetic-existing-native-receipt')
        consumer_path = delivery.parent/'qualification/consume_review_r4.py'; consumer_path.write_bytes(b'synthetic-immutable-consumer')
        consumer_ref = A.reference(consumer_path)
        consumption_path.write_bytes(A.encoded({'actor_receipt':runtime_actor_ref, 'manifest':runtime_ref,
            'resource':runtime['scoped_review_resource_reference'], 'consumer':consumer_ref,
            'native_capture':A.reference(capture), 'registry_event_id':'actual-runtime', 'builder_signing':False,
            'economic_dispatch':False, 'economic_acceptance':False, 'original_failures_and_charges_preserved':True}))
        before = A.encoded({'programs': [{'enabled': True}], 'development_supply': {**policy_ref, 'enabled': True,
            'initial_material': {'kept': True}, 'consumer_migration': migration_ref,
            'material_reopen_admission_enabled': False}})
        registry = self.root/'09_configs/research_programs_v1.json'; registry.write_bytes(before)
        checked_calls = []
        def live(root, policy, prospective, for_admission):
            self.assertTrue(for_admission)
            self.assertTrue(prospective['development_supply']['material_reopen_admission_enabled'])
            self.assertFalse(json.loads(registry.read_bytes())['development_supply']['material_reopen_admission_enabled'])
            checked_calls.append('live')
        F = types.SimpleNamespace(verify_policy=live)
        factory = types.SimpleNamespace(installed=lambda *a:(F, {'source_pins':pins}),
            recheck=lambda *a: checked_calls.append('source_recheck'))
        selected = {'descriptor': descriptor, 'request_grammar_projection': {'execution_schema': 'deterministic_hypothesis_dsl_v3'}}
        planning = copy.deepcopy(self.rows)
        planning[-1]['decision'].update(status='ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION',
            planning_disposition={'version': 'verified_format_rejected_semantic_abstention_v2'}, reopen_if=['binary ratio'])
        S = types.SimpleNamespace(rounds_at=lambda *a:self.rows, planning_rounds=lambda *a:planning,
            load=lambda *a: {}, checked=lambda *a: 'original-program',
            decision=lambda *a: {'status': 'WAIT_SAME_CONTRACT_REPAIR'},
            verify_material_predecessor=lambda *a:checked_calls.append('canonical_material'))
        M = types.SimpleNamespace(resolve=lambda *a:scope)
        Reopen = types.SimpleNamespace(eligible=lambda *a:selected)
        class Clock:
            now = staticmethod(lambda tz:self.now)
            fromisoformat = staticmethod(datetime.fromisoformat)
        with (patch.object(A,'DELIVERY',delivery), patch.object(A,'SOURCE',source_path), patch.object(A,'RUNTIME',runtime_path),
            patch.object(A,'RECOVERY',recovery), patch.object(A,'SOURCE_PIN',source_ref['sha256']),
            patch.object(A,'SOURCE_ACTOR_PIN',actor['sha256']),
            patch.object(A,'RUNTIME_PIN',runtime_ref['sha256']), patch.object(A,'DEPLOYMENT_PIN',runtime['deployment']['sha256']),
            patch.object(A,'RUNTIME_ACTOR_PIN',runtime_actor_ref['sha256']), patch.object(A,'CONSUMPTION',consumption_path),
            patch.object(A,'R4',delivery.parent), patch.object(A,'CONSUMER_PIN',consumer_ref['sha256']),
            patch.object(A,'POLICY_PIN',policy_ref['sha256']), patch.object(A,'module',return_value=factory),
            patch.object(A,'software_review',return_value={}), patch.object(A,'original_acceptance',return_value={}),
            patch.object(A,'datetime',Clock), patch.object(A.importlib,'import_module',side_effect=lambda n:{
                'research_development_supply':S,'research_supply_migration':M,'research_development_material_reopen':Reopen,
                'research_supply_versions':types.SimpleNamespace(terminal_if_current=lambda *a:None),
                'research_program_controller':types.SimpleNamespace(program_runtime=lambda *a:({'status':'QUIESCENT'},{}))}[n])):
            plan = A.assess(runtime_actor_ref, runtime_ref,
                {'path':'04_reports/software-review.json','sha256':'r'})
        self.assertEqual(registry.read_bytes(), before)
        self.assertEqual(checked_calls, ['source_recheck', 'live', 'canonical_material'])
        self.assertEqual(json.loads(plan['after'])['development_supply']['material_reopen'], descriptor_ref)
        self.assertFalse((self.here/'activation').exists())

    def test_static_original_guards_fourlocks_no_sign_register_or_taskwriter(self):
        source = (Path(__file__).parent/'activate.py').read_text()
        compile(source, 'activate.py', 'exec')
        self.assertIn('F.verify_policy(ROOT, policy, prospective, for_admission=True)', source)
        self.assertIn('Reopen.eligible', source)
        self.assertIn('S.verify_material_predecessor', source)
        self.assertIn('reader._accepted', source)
        self.assertIn('FACTORY_PIN', source)
        self.assertEqual(len(A.locks()), 4)
        tree = ast.parse(source)
        attrs = {node.func.attr for node in ast.walk(tree) if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute)}
        self.assertFalse({'register', 'sign', 'observer_candidate', 'publish_program'} & attrs)
        self.assertNotIn('sys.modules', source)
        self.assertNotIn('scoped_review_r4.py', source)
        self.assertNotIn('atomic(SOURCE', source)


if __name__ == '__main__':
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    print(json.dumps({'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'synthetic_only': True, 'Hub_operations': 0, 'API_calls': 0, 'model_calls': 0, 'signatures_created': 0}))
    sys.exit(not result.wasSuccessful())
