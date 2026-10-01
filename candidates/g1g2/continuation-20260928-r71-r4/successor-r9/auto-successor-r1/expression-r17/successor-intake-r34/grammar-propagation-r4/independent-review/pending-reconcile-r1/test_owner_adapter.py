"""New owner adapter tests; no Hub, signing, DB, task, or model calls."""
import ast
import copy
import importlib.util
import os
import types
import unittest
from pathlib import Path
from unittest.mock import patch
import test_pending as T

ADAPTER = T.HERE / 'owner/pending_decision_adapter.py'
BRIDGE = T.E.parent / 'observer_candidate_bridge.py'
NEW_BRIDGE = T.HERE / 'owner/candidate/10_scripts/observer_candidate_bridge.py'
BOOTSTRAP = T.E / 'source/10_scripts/research_consumer_bootstrap.py'


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


A = module(ADAPTER, 'local_owned_adapter')
B = module(BOOTSTRAP, 'local_original_bootstrap')


def verified_supply():
    # Genuine original VerifiedLoader, not handwritten/faked load-time source tags.
    contract = types.ModuleType('research_development_supply_contract')
    exec(compile(T.CONTRACT.read_bytes(), str(T.CONTRACT), 'exec'), contract.__dict__)
    supply = types.ModuleType('local_verified_supply')
    with patch.dict('sys.modules', {'research_development_supply_contract': contract}), \
         patch.dict(os.environ, {'QF_ROOT': str(T.OLD.parent.parent)}):
        B.VerifiedLoader(T.OLD, A.SUPPLY_SHA256).exec_module(supply)
    return supply


class OwnerAdapter(unittest.TestCase):
    def test_01_real_loader_owned_function_no_S_mutation(self):
        supply = verified_supply()
        before = dict(vars(supply))
        with patch.dict('sys.modules', {'research_consumer_bootstrap': B}):
            owned = A.derive_observer(supply)
        self.assertEqual(dict(vars(supply)), before)
        self.assertEqual(owned.__code__.co_filename, str(ADAPTER))
        self.assertEqual(owned.__name__, 'pending_decision_candidate')
        self.assertNotIn('_QF_VERIFIED_SOURCE_SHA', owned.__globals__)
        self.assertIsNot(owned.__globals__, supply.__dict__)

    def test_02_real_owned_observer_reconciles_original002(self):
        supply = verified_supply()
        before = dict(vars(supply))
        with patch.dict('sys.modules', {'research_consumer_bootstrap': B}):
            owned = A.derive_observer(supply)
        records = T.run_observer(T.NEW, copy.deepcopy(T.ROWS), owned=owned)
        self.assertEqual(records[0], ('canonical', T.ROWS[1]['request']['task']['task_id']))
        self.assertEqual(records[-1][0:2], ('state', 'IN_FLIGHT'))
        self.assertEqual(dict(vars(supply)), before)

    def test_03_empty_history_and_terminal_paths_still_original(self):
        for rows in ([], copy.deepcopy(T.ROWS[:1])):
            supply = verified_supply()
            with patch.dict('sys.modules', {'research_consumer_bootstrap': B}):
                owned = A.derive_observer(supply)
            if not rows:
                with self.assertRaisesRegex(AssertionError, 'unexpected authority'):
                    T.run_observer(T.NEW, rows, owned=owned)  # Same original new-task path, prohibited mock.
            else:
                self.assertEqual(T.run_observer(T.NEW, rows, owned=owned)[-1][0:2],
                                 ('state', 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE'))

    def test_04_wrong_load_time_identity_fails(self):
        supply = verified_supply()
        impostor = types.SimpleNamespace(**vars(supply))
        impostor._QF_VERIFIED_SOURCE_SHA = '0' * 64
        with patch.dict('sys.modules', {'research_consumer_bootstrap': B}):
            with self.assertRaisesRegex(ValueError, 'original_verified_module_identity'):
                A.derive_observer(impostor)

    def test_05_wrong_loaded_code_filename_fails(self):
        supply = verified_supply()
        impostor = types.SimpleNamespace(**vars(supply))
        impostor.observer_candidate = lambda: None
        with patch.dict('sys.modules', {'research_consumer_bootstrap': B}):
            with self.assertRaisesRegex(ValueError, 'original_verified_module_identity'):
                A.derive_observer(impostor)

    def test_06_no_other_observer_AST_behavior_changed(self):
        tree = ast.parse(T.OLD.read_bytes())
        original = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'observer_candidate')
        captured = []
        supply = verified_supply()
        real_compile = compile
        def capture(source, *args, **kw):
            if isinstance(source, ast.Module):
                captured.append(copy.deepcopy(source))
            return real_compile(source, *args, **kw)
        with patch.dict('sys.modules', {'research_consumer_bootstrap': B}), \
             patch.dict(A.__dict__, {'compile': capture}):
            A.derive_observer(supply)
        derived = captured[-1].body[0]
        derived.name = original.name
        target = next(n for n in ast.walk(derived) if isinstance(n, ast.Assign)
                      and isinstance(n.targets[0], ast.Name) and n.targets[0].id == 'format_negative')
        target.value = next(n.value for n in ast.walk(original) if isinstance(n, ast.Assign)
                            and isinstance(n.targets[0], ast.Name) and n.targets[0].id == 'format_negative')
        self.assertEqual(ast.dump(derived), ast.dump(original))

    def test_07_bridge_exact_single_callsite_revision(self):
        old = BRIDGE.read_bytes()
        needle = b'                from research_development_supply import observer_candidate as supply_candidate\n                proposed = supply_candidate()\n'
        new = NEW_BRIDGE.read_bytes()
        self.assertEqual(old.count(needle), 1)
        start = new.index(b'                from research_consumer_bootstrap import checked as checked_supply_owner\n')
        end = new.index(b'                if proposed:\n', start)
        self.assertEqual(new[:start] + needle + new[end:], old)
        compile(new, str(NEW_BRIDGE), 'exec')
        self.assertEqual(T.hashlib.sha256(old).hexdigest(),
                         'be57248c06387ceb727fe3e0a4a71a9b6fdacd20271469310940c6aae19bfc00')

    def test_08_bridge_pin_is_exact_persisted_adapter(self):
        source = NEW_BRIDGE.read_text()
        self.assertIn(T.hashlib.sha256(ADAPTER.read_bytes()).hexdigest(), source)
        self.assertIn("1048576", source)
        self.assertNotIn("setattr(supply", ADAPTER.read_text())

    def test_09_current002_old_scope_stays_exact_valid(self):
        ns = T.functions(T.M, ['require', 'expression_context', 'prompt_capability_fingerprint'],
            dict(T.CN, EXPRESSION_SCHEMA='research_supply_consumer_migration_v2_expression',
                 PROMPT_CAPABILITY_SCHEMA='research_supply_consumer_migration_v3_prompt_capability',
                 EXPRESSION_CAPABILITY=T.SCOPE['expression_capability'],
                 EXISTING_V3_RENDERER_SHA=T.PINS[str(T.DSL)],
                 resolve=lambda *a: T.SCOPE))
        T.functions(T.M, ['renderer_reference'], ns)
        self.assertEqual(ns['renderer_reference'](T.G, T.POLICY, T.ROWS[1]['request']['context']),
                         T.ROWS[1]['request']['context']['expression_capability']['renderer'])

    def test_10_bootstrap_hash_and_owner_not_new_import_module(self):
        self.assertEqual(T.hashlib.sha256(BOOTSTRAP.read_bytes()).hexdigest(), A.BOOTSTRAP_SHA256)
        tree = ast.parse(BOOTSTRAP.read_bytes())
        install = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'install')
        self.assertTrue(any(isinstance(n, ast.Set)
                            and {x.value for x in n.elts if isinstance(x, ast.Constant)} == {'main', 'uvicorn'}
                            for n in ast.walk(install)))
        # Chosen bridge uses checked executable bytes; it does not extend this allowlist.

    def test_11_original_history_source_pins_unchanged(self):
        self.assertEqual(T.PINS, {str(p): T.hashlib.sha256(p.read_bytes()).hexdigest() for p in T.INPUTS})

    def test_12_owner_scope_exact_entrypoint_delta_only(self):
        prior = T.json.loads((T.G / 'deployment/review/consumer_owner_scope.json').read_bytes())
        new = T.json.loads((T.HERE / 'owner/consumer_owner_scope.prototype.json').read_bytes())
        self.assertEqual(new['import_modules'], prior['import_modules'])
        self.assertEqual(new['schema_version'], prior['schema_version'])
        expected = copy.deepcopy(prior)
        expected['entrypoints']['/opt/quant-fabric/10_scripts/observer_candidate_bridge.py'] = T.hashlib.sha256(NEW_BRIDGE.read_bytes()).hexdigest()
        refs = set(new['entrypoints']) - set(prior['entrypoints'])
        self.assertEqual(len(refs), 1)
        ref = refs.pop()
        self.assertTrue(ref.endswith('/pending-reconcile-r1/owner/pending_decision_adapter.py'))
        expected['entrypoints'][ref] = T.hashlib.sha256(ADAPTER.read_bytes()).hexdigest()
        self.assertEqual(new, expected)

    def test_13_original002_compiler_failure_goes_terminal_no_paid_retry(self):
        supply = verified_supply()
        with patch.dict('sys.modules', {'research_consumer_bootstrap': B}):
            owned = A.derive_observer(supply)
        dsl = module(T.DSL, 'local_exact_dsl')
        model = T.json.loads((T.G / 'worker-proposal002-evidence.json').read_bytes())['model_response']
        writes = []
        failure = T.functions(T.E / 'candidate/10_scripts/research_proposal_feasibility.py',
                              ['normalization_failure_record'],
                              {'json': T.json, 'ImpossibleEntries': type('MockImpossible', (ValueError,), {})})
        def strict(root, policy, request, value):
            self.assertEqual(request, T.ROWS[1]['request'])
            dsl.validate_execution_contract(value['freqtrade_followup']['execution_contract'])
        records = T.run_observer(T.NEW, copy.deepcopy(T.ROWS), owned=owned,
            extra_ns={
                'received_proposal': lambda root, request, history: {
                    'status': 'RECEIVED', 'reference': {'authority': 'EXPLICIT_MOCK_ONLY'}, 'model': model},
                '_proposal_interface': lambda *args: types.SimpleNamespace(validate_received=strict),
                'observed_execution_keys': lambda *args, **kw: set(),
                'frozen': lambda path, raw: writes.append((path, T.json.loads(raw))),
            },
            extra_modules={
                'deterministic_hypothesis_dsl': dsl,
                'fresh_behavior_identity': types.SimpleNamespace(behavior_dsl=lambda value: value),
                'research_proposal_feasibility': types.SimpleNamespace(
                    normalization_failure_record=failure['normalization_failure_record']),
            })
        self.assertEqual(len(writes), 1)
        path, terminal = writes[0]
        self.assertEqual(path, T.ROWS[1]['directory'] / 'decision.json')
        self.assertEqual(terminal['status'], 'PROPOSAL_REJECTED')
        self.assertEqual(terminal['reason'], 'feature_basis.transform_0.feature_not_prior:m')
        self.assertEqual(records[-1][0:2], ('state', 'PROPOSAL_REJECTED'))
        rows = copy.deepcopy(T.ROWS)
        rows[-1]['decision'] = terminal
        with patch.dict('sys.modules', {'research_consumer_bootstrap': B}):
            terminal_owned = A.derive_observer(supply)
        self.assertEqual(T.run_observer(T.NEW, rows, owned=terminal_owned)[-1][0:2],
                         ('state', 'WAIT_BOUNDED_ALLOCATION_REVIEW'))
        self.assertEqual(rows[0]['decision']['status'], 'EXECUTION_FAILURE')


if __name__ == '__main__':
    unittest.main(verbosity=2)
