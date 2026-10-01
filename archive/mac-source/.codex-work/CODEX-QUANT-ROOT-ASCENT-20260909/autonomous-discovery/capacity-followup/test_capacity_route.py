"""Current Main ingestion plus native capacity evaluator; no live services."""
import ast
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent / 'tests'))
import test_current_main_handoff as prior
fixture = prior.fixture


def load(name):
    spec = importlib.util.spec_from_file_location(name, BASE / 'candidate' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


capacity = load('autonomous_development_capacity')
a = load('autonomous_development')
fixture.a = a
fixture.artifacts = load('research_artifact_revision_producer')


class CapacityRoute(prior.CurrentMainRoute):
    def setUp(self):
        super().setUp()
        for path in (BASE / 'candidate').glob('*.py'):
            shutil.copy2(path, self.root / '10_scripts' / path.name)
        shutil.copy2(prior.HANDOFF / 'main-baseline/capacity_guard.py', self.root / '10_scripts/capacity_guard.py')
        p = fixture.g.read_json(self.root / a.POLICY)
        p['capacity_envelope'] = copy.deepcopy(capacity.ENVELOPE)
        p['code_sha256'] = {path.name: fixture.g.sha(path) for path in (self.root / '10_scripts').glob('*.py')}
        authority = fixture.g.read_json(self.root / p['authority_receipt']['path'])
        authority['capacity_envelope_sha256'] = fixture.g.digest(capacity.ENVELOPE)
        p['authority_receipt'] = self.ref(p['authority_receipt']['path'], authority)
        self.scope['capacity_envelope_sha256'] = fixture.g.digest(capacity.ENVELOPE)
        p['data_scopes'] = [{**self.ref(p['data_scopes'][0]['path'], self.scope), 'scope_id': self.scope['scope_id']}]
        fixture.dump(self.root / a.POLICY, p)

    def budget(self, tasks):
        # Execute the actual staged observer helper, without its unrelated imports.
        source = ast.parse((BASE / 'candidate/observer_candidate_bridge.py').read_text())
        function = next(n for n in source.body if isinstance(n, ast.FunctionDef)
                        and n.name == 'trusted_program_capacity_budget')
        scope = {'ROOT': self.root, 'json': json}
        exec(compile(ast.Module(body=[function], type_ignores=[]), 'observer_capacity_hook', 'exec'), scope)
        return scope['trusted_program_capacity_budget'](tasks)

    def test_pressure_wait_before_native_proposer_or_publisher_then_resume(self):
        self.assertEqual(self.tick()['status'], 'REVIEWED')
        self.capacity_sample.update(used_bytes=96*1024**3, available_bytes=4*1024**3)
        with patch.object(fixture.frontend.hypothesis_governor, 'propose', fixture.forbidden), \
                patch.object(fixture.frontend, 'materialize', fixture.forbidden):
            result = fixture.frontend.refresh()
            self.assertEqual(result['status'], 'WAIT_CAPACITY')
            self.assertEqual(fixture.frontend.refresh()['status'], 'WAIT_CAPACITY')
        saved = fixture.g.read_json(self.root / capacity.STATE)
        self.assertEqual(saved['capacity_wait']['consumer'], 'observer_candidate_bridge_existing_native_cron')
        self.assertFalse(saved['capacity_wait']['requires_model_call'])
        self.assertFalse(a.admissions(self.root))
        self.capacity_sample.update(used_bytes=20*1024**3, available_bytes=80*1024**3)
        result = fixture.frontend.refresh()
        self.assertEqual(result['materialization']['status'], 'MATERIALIZED')
        self.assertEqual(self.calls, 1)
        task = a.observer_candidate(self.root)['planned_task']
        fixture.gate.annotate_task(task)
        receipt = prior.current.ingest_tasks([task], capacity_budget=self.budget([task]), write_evidence=False)
        self.assertEqual(len(receipt['manifest']['ingested']), 1)
        self.assertNotIn('capacity_wait', fixture.g.read_json(self.root / capacity.STATE))

    def test_reviewed_132_mib_warn_uses_native_gate_not_unbounded_override(self):
        task = self.publish()
        fixture.gate.annotate_task(task)
        self.capacity_sample.update(used_bytes=86*1024**3, available_bytes=14*1024**3)
        budget = self.budget([task])
        self.assertEqual(budget, {'requested_bytes': 132*1024**2, 'requested_inodes': 256})
        rejected = prior.current.ingest_tasks([task], write_evidence=False)
        self.assertFalse(rejected['manifest']['ingested'])
        admitted = prior.current.ingest_tasks([task], capacity_budget=budget, write_evidence=False)
        self.assertEqual(len(admitted['manifest']['ingested']), 1)
        self.assertEqual(admitted['manifest']['capacity_admission']['work_class'], 'BOUNDED_LARGE')

    def test_trusted_budget_cannot_bypass_critical_reserve_or_inode_gate(self):
        task = self.publish()
        fixture.gate.annotate_task(task)
        budget = self.budget([task])
        self.capacity_sample.update(used_bytes=91*1024**3, available_bytes=9*1024**3)
        result = prior.current.ingest_tasks([task], capacity_budget=budget, write_evidence=False)
        self.assertFalse(result['manifest']['ingested'])
        self.assertIn('new_large_work_at_critical', result['manifest']['capacity_admission']['blockers'])
        self.capacity_sample.update(used_bytes=20*1024**3, available_bytes=80*1024**3, free_inodes=999999)
        result = prior.current.ingest_tasks([task], capacity_budget=budget, write_evidence=False)
        self.assertFalse(result['manifest']['ingested'])
        self.assertIn('inode_reserve', result['manifest']['capacity_admission']['blockers'])

    def test_prepublication_includes_downstream_task_peak(self):
        result = capacity.publication_policy(self.root, a.policy(self.root), self.scope)
        self.assertEqual(result['requested_bytes'], 132*1024**2)
        self.assertEqual(result['pending_bytes'], 132*1024**2)
        self.assertEqual(result['after_budget_bytes'], self.capacity_sample['available_bytes'] - 264*1024**2)
        self.assertFalse(result['atomic_capacity_reservation'])

    def test_growth_headroom_still_blocks_publication(self):
        self.capacity_sample.update(used_bytes=70*1024**3, available_bytes=30*1024**3)
        rows = [{**self.capacity_sample, 'at': self.capacity_sample['at'] - h*3600,
                 'used_bytes': (70-h)*1024**3, 'available_bytes': (30+h)*1024**3} for h in range(7, 0, -1)]
        with patch.object(prior.capacity, 'read_history', lambda root: (rows, 'AVAILABLE')):
            result = capacity.publication_policy(self.root, a.policy(self.root))
        self.assertFalse(result['admission_allowed'])
        self.assertIn('sustained_growth_headroom', result['blockers'])

    def test_capacity_drop_during_validation_no_artifact_then_same_receipt_resume(self):
        self.assertEqual(self.tick()['status'], 'REVIEWED')
        native = fixture.frontend.load_check
        def load_then_pressure(*args, **kwargs):
            result = native(*args, **kwargs)
            self.capacity_sample.update(used_bytes=96*1024**3, available_bytes=4*1024**3)
            return result
        with patch.object(fixture.frontend, 'load_check', load_then_pressure):
            result = fixture.frontend.refresh()
        self.assertEqual(result['status'], 'WAIT_CAPACITY')
        admission = a.admissions(self.root)[0]
        self.assertFalse((self.root / a.CONTRACTS / (admission['candidate_id'] + '.contract.json')).exists())
        self.assertFalse((self.root / a.REPORTS / ('admission-' + admission['admission_id']) / 'materialization_failure.json').exists())
        self.capacity_sample.update(used_bytes=20*1024**3, available_bytes=80*1024**3)
        self.assertEqual(fixture.frontend.refresh()['materialization']['status'], 'MATERIALIZED')
        self.assertEqual(len(a.admissions(self.root)), 1)
        self.assertEqual(self.calls, 1)

    def test_direct_native_publisher_rechecks_capacity_and_partial_resume(self):
        self.assertEqual(self.tick()['status'], 'REVIEWED')
        native = fixture.artifacts.publish_development_rebinding
        def after_claim(*args):
            self.capacity_sample.update(used_bytes=96*1024**3, available_bytes=4*1024**3)
            return native(*args)
        with patch.object(fixture.artifacts, 'publish_development_rebinding', after_claim):
            result = fixture.frontend.refresh()
        self.assertEqual(result['status'], 'WAIT_CAPACITY')
        self.assertFalse(list((self.root / '11_packages/research_artifacts').glob('*auto-dev*.zip')))
        self.assertEqual(len(a.admissions(self.root)), 1)
        self.capacity_sample.update(used_bytes=20*1024**3, available_bytes=80*1024**3)
        self.assertEqual(fixture.frontend.refresh()['materialization']['status'], 'MATERIALIZED')
        self.assertEqual(fixture.frontend.refresh()['materialization']['status'], 'MATERIALIZED')
        self.assertEqual(len(list((self.root / '11_packages/research_artifacts').glob('*auto-dev*.zip'))), 1)
        self.assertEqual(self.calls, 1)

    def test_unreviewed_envelope_forged_task_and_batch_rejected(self):
        task = self.publish()
        forged = copy.deepcopy(task)
        forged['params']['timeout_seconds'] += 1
        with self.assertRaisesRegex(ValueError, 'task_custody'):
            self.budget([forged])
        with self.assertRaisesRegex(ValueError, 'single_task_only'):
            self.budget([task, task])
        p = fixture.g.read_json(self.root / a.POLICY)
        p['capacity_envelope']['requested_bytes'] = 1
        fixture.dump(self.root / a.POLICY, p)
        with self.assertRaisesRegex(ValueError, 'envelope_missing_or_changed'):
            self.budget([task])

    def test_changed_capacity_source_fails_before_any_new_publication(self):
        self.assertEqual(self.tick()['status'], 'REVIEWED')
        with (self.root / '10_scripts/capacity_guard.py').open('a') as handle:
            handle.write('\n# changed fixture\n')
        with patch.object(fixture.frontend, 'materialize', fixture.forbidden):
            with self.assertRaisesRegex(ValueError, 'autonomous_source_changed'):
                fixture.frontend.refresh()

    def test_authority_and_scope_must_each_review_exact_envelope(self):
        p = a.policy(self.root)
        data = copy.deepcopy(self.scope)
        data.pop('capacity_envelope_sha256')
        with self.assertRaisesRegex(ValueError, 'scope_capacity_unreviewed'):
            capacity.reviewed(self.root, p, data)
        authority = fixture.g.read_json(self.root / p['authority_receipt']['path'])
        authority.pop('capacity_envelope_sha256')
        p['authority_receipt'] = self.ref(p['authority_receipt']['path'], authority)
        with self.assertRaisesRegex(ValueError, 'authority_unreviewed'):
            capacity.reviewed(self.root, p)

    def test_publication_checks_combined_headroom_at_90_percent_boundary(self):
        self.capacity_sample.update(used_bytes=898*1024**3//10, available_bytes=102*1024**3//10)
        task_only = prior.capacity.current_policy(self.root, requested_bytes=132*1024**2, requested_inodes=256)
        publication = capacity.publication_policy(self.root, a.policy(self.root))
        self.assertTrue(task_only['admission_allowed'])
        self.assertFalse(publication['admission_allowed'])
        self.assertIn('new_large_work_at_critical', publication['blockers'])

    def binding_fixture(self):
        path = self.root / '10_scripts'
        (path / 'research_program_controller.py').write_text(
            'from research_runtime_compatibility import binding\n'
            'def read_only():\n    from original_export_consumer import custody\n')
        (path / 'research_runtime_compatibility.py').write_text('from strategy_compatibility import compatible\nbinding = 1\n')
        (path / 'strategy_compatibility.py').write_text('compatible = True\n')
        (path / 'original_export_consumer.py').write_text('from original_export_custody import custody\n')
        (path / 'original_export_custody.py').write_text('custody = True\n')
        ref = self.ref('09_configs/fixture-current-program.json', {
            'program_id': 'fixture-current-v6', 'sample_class': fixture.g.SAMPLE})
        self.ref('09_configs/research_programs_v1.json', {
            'schema_version': 'governed_research_program_registry_v1', 'programs': [{**ref, 'enabled': True}]})
        spec = importlib.util.spec_from_file_location('capacity_bindings', BASE / 'prepare_disabled_bindings.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module, ref['sha256']

    def test_disabled_final_binding_dynamic_graph_and_seed_gap(self):
        module, expected = self.binding_fixture()
        template = fixture.g.read_json(self.root / a.POLICY)
        template['seed_tasks'] = []
        policy, governance, observed = module.prepare(self.root, template, expected)
        self.assertFalse(policy['enabled'])
        self.assertFalse(governance['enabled'])
        self.assertEqual(policy['seed_tasks'], [])
        self.assertIn('seed_tasks_unbound', policy['integration_observation']['unbound_inputs'])
        self.assertFalse(policy['integration_observation']['seed_result_verified'])
        deps = policy['main_controller_pins']['controller_dependencies']
        for name in ('research_runtime_compatibility.py', 'strategy_compatibility.py',
                     'original_export_consumer.py', 'original_export_custody.py'):
            self.assertEqual(deps[name], fixture.g.sha(self.root / '10_scripts' / name))
        self.assertEqual(governance['controller_dependencies'], deps)
        self.assertEqual(policy['code_sha256']['capacity_guard.py'], fixture.g.sha(self.root / '10_scripts/capacity_guard.py'))
        self.assertTrue(fixture.g.read_json(self.root / a.POLICY)['enabled'])

    def test_binding_rejects_maintenance_seed_and_changed_combined_source(self):
        module, expected = self.binding_fixture()
        template = fixture.g.read_json(self.root / a.POLICY)
        recovery = copy.deepcopy(self.seed)
        recovery['task_type'] = 'freqtrade_original_export_recovery'
        template['seed_tasks'] = [self.ref('09_configs/fixture-maintenance-task.json', recovery)]
        with self.assertRaisesRegex(ValueError, 'ordinary_development_seed_only'):
            module.prepare(self.root, template, expected)
        template['seed_tasks'] = []
        original = module.snapshot
        calls = []
        def changed(*args):
            calls.append(True)
            if len(calls) == 2:
                (self.root / '10_scripts/strategy_compatibility.py').write_text('compatible = False\n')
            return original(*args)
        with patch.object(module, 'snapshot', changed):
            with self.assertRaisesRegex(ValueError, 'combined_tree_changed_during_binding'):
                module.prepare(self.root, template, expected)


if __name__ == '__main__':
    unittest.main(verbosity=2)
