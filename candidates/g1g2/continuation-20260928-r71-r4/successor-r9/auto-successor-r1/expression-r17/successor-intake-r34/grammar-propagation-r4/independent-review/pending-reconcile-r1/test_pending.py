"""Isolated real-AST regression tests. All authority/I/O owners are explicit mocks."""
import ast
import copy
import hashlib
import json
import re
import types
import unittest
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
G = HERE.parents[1]
E = G.parents[1]
BASE = G.parent / 'remaining-review-r3/economic-loop-c01-finite-governed-successor-11'
OLD = G / 'transition/candidate/10_scripts/research_development_supply.py'
NEW = HERE / 'candidate/10_scripts/research_development_supply.py'
M = G / 'transition/candidate/10_scripts/research_supply_migration.py'
R = G / 'transition/candidate/10_scripts/research_development_material_reopen.py'
CONTRACT = E.parent / 'finite-migration-r12/10_scripts/research_development_supply_contract.py'
DSL = G / 'active-dsl-readback.py'
POLICY = json.loads((BASE / 'policy.json').read_bytes())
ROWS = [
    {'sequence': 1, 'directory': BASE / 'requests/001',
     'request': json.loads((BASE / 'requests/001/request.json').read_bytes()),
     'decision': json.loads((BASE / 'requests/001/decision.json').read_bytes())},
    {'sequence': 2, 'directory': G / 'request002',
     'request': json.loads((G / 'request002/request.json').read_bytes())},
]
INPUTS = [OLD, M, R, CONTRACT, DSL, BASE / 'policy.json',
          BASE / 'requests/001/request.json', BASE / 'requests/001/decision.json',
          G / 'request002/request.json', G / 'worker-proposal002-evidence.json',
          G / 'deployment/review/manifest.json',
          G / 'deployment/review/consumer_migration_scope.json']
PINS = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in INPUTS}
SCOPE = json.loads((G / 'deployment/review/consumer_migration_scope.json').read_bytes())
NOW = datetime(2026, 10, 1, 11, 25, 34, tzinfo=timezone.utc)


def functions(path, names, namespace=None):
    ns = {} if namespace is None else namespace
    tree = ast.parse(path.read_bytes(), filename=str(path))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), ns)
    return ns


def forbidden(*args, **kwargs):
    raise AssertionError('unexpected authority/write/new-task operation')


CN = functions(CONTRACT, ['encoded', 'sha', 'digest', 'timestamp', 'validate_policy', 'decision'],
               dict(json=json, hashlib=hashlib, re=re, datetime=datetime, timezone=timezone,
                    SCHEMA='research_development_supply_v1', SAMPLE='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
                    QUIESCENT={'PROGRAM_COMPLETE', 'BUDGET_COMPLETE', 'PROGRAM_EXPIRED'}))


def negative(*args):
    # Mock proof ONLY: never represents a signed/Registry-accepted disposition.
    return {'status': 'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION',
            'limitations': ['same original governance-only diagnosis'],
            'source_reference': {'mock': True}}


class FixedClock:
    @staticmethod
    def now(tz):
        return NOW


def run_observer(path, rows, received_status='IN_FLIGHT', owned=None, extra_ns=None, extra_modules=None):
    records = []
    registry = {'programs': [{'enabled': True, 'path': 'mock-program'}]}
    ns = dict(CN, ROOT=G, REGISTRY=Path('mock-registry'), copy=copy,
              datetime=FixedClock, timezone=timezone, json=json, lock=lambda p: nullcontext(),
              policy_from_registry=lambda *a: (copy.deepcopy(POLICY), registry),
              rounds_at=lambda *a: rows,
              checked=lambda root, ref: root / ref['path'],
              load=lambda p: registry if p.name == 'mock-registry' else {},
              canonical_request=lambda root, task_id, floor: records.append(('canonical', task_id)) or {},
              received_proposal=lambda root, request, history: records.append(('received', request['sequence'])) or
                  {'status': received_status, 'reference': {'mock': True}},
              publish_state=lambda root, policy, status, **kw: records.append(('state', status, kw)),
              frozen=forbidden, validate_request=forbidden, compact_context=forbidden,
              verify_material_predecessor=forbidden, verify_governance_format_negative=negative,
              canonical_authority='MOCK_ONLY_NO_SIGNED_ROOT_OR_REGISTRY_VALIDATION')
    functions(path, ['planning_rounds', 'observer_candidate'], ns)
    modules = {
        'research_supply_versions': types.SimpleNamespace(terminal_if_current=lambda r: None),
        'research_development_governance': types.SimpleNamespace(maybe_advance=lambda *a: None),
        'research_proposal_layout_resume': types.SimpleNamespace(
            project_rounds=lambda root, policy, rows, **kw: rows,
            model_for_round=lambda root, policy, request, received, directory: received),
        'research_program_controller': types.SimpleNamespace(
            program_runtime=lambda *a: ({'status': 'PROGRAM_COMPLETE'}, {})),
        'research_development_material_reopen': types.SimpleNamespace(eligible=lambda *a: None),
    }
    ns.update(extra_ns or {})
    modules.update(extra_modules or {})
    with patch.dict('sys.modules', modules):
        if owned is None:
            ns['observer_candidate'](G)
        else:
            owned.__globals__.update(ns)  # Explicit isolated owner-function mocks, never S globals.
            owned(G)
    return records


def planning_choose(rows, path=NEW, negative_mock=negative):
    ns = functions(path, ['planning_rounds'], dict(CN, copy=copy, json=json,
                                                  verify_governance_format_negative=negative_mock))
    planning = ns['planning_rounds'](G, POLICY, rows)
    observer = next(n for n in ast.parse(path.read_bytes()).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'observer_candidate')
    targets = {'format_negative', 'choose'}
    nodes = sorted([n for n in ast.walk(observer) if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id in targets for t in n.targets)],
                   key=lambda n: n.lineno)
    # Select actual initial choose, not later material-specific assignments.
    nodes = [nodes[0], next(n for n in nodes if isinstance(n.value, ast.Call)
                           and isinstance(n.value.func, ast.Name) and n.value.func.id == 'decision')]
    ns.update(policy=POLICY, planning=planning, rounds=rows,
              selection={'status': 'PROGRAM_COMPLETE'}, now=NOW)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), ns)
    return ns['choose'], planning


class PendingRegression(unittest.TestCase):
    def test_01_pinned_source(self):
        manifest = json.loads((G / 'deployment/review/manifest.json').read_bytes())
        self.assertEqual(PINS[str(OLD)], manifest['consumer_migration_scope']['replacement_source_pins'][OLD.name])

    def test_02_exact_one_line_delta(self):
        expected = OLD.read_bytes().replace(
            b"format_negative=(bool(planning) and planning[-1]['decision'].get('status')==",
            b"format_negative=(bool(planning) and planning[-1].get('decision',{}).get('status')==")
        self.assertNotEqual(expected, OLD.read_bytes())
        self.assertEqual(NEW.read_bytes(), expected)
        compile(NEW.read_bytes(), str(NEW), 'exec')

    def test_03_actual_original_full_observer_keyerror(self):
        try:
            run_observer(OLD, copy.deepcopy(ROWS))
        except KeyError as caught:
            self.assertEqual(caught.args, ('decision',))
            tb = caught.__traceback__
            locations = []
            while tb:
                locations.append((tb.tb_frame.f_code.co_filename, tb.tb_lineno))
                tb = tb.tb_next
        else:
            self.fail('original observer did not raise KeyError')
        self.assertIn((str(OLD), 911), locations)

    def test_04_actual_fixed_full_observer_reconciles002(self):
        records = run_observer(NEW, copy.deepcopy(ROWS))
        self.assertEqual(records[0], ('canonical', ROWS[1]['request']['task']['task_id']))
        self.assertEqual(records[1], ('received', 2))
        self.assertEqual(records[2][0:2], ('state', 'IN_FLIGHT'))

    def test_05_wait_custody_no_new_request_or_write(self):
        records = run_observer(NEW, copy.deepcopy(ROWS), 'WAIT_RESULT_CUSTODY')
        self.assertEqual(records[-1][0:2], ('state', 'WAIT_RESULT_CUSTODY'))

    def test_06_pending_even_at_two_reservation_cap(self):
        choose, planning = planning_choose(copy.deepcopy(ROWS))
        self.assertEqual(choose, {'status': 'RECONCILE_REQUEST', 'sequence': 2})
        self.assertEqual(len(planning), POLICY['budget']['max_proposals'])

    def test_07_empty_decision_same_pending_semantics(self):
        rows = copy.deepcopy(ROWS)
        rows[-1]['decision'] = {}
        self.assertEqual(planning_choose(rows)[0], {'status': 'RECONCILE_REQUEST', 'sequence': 2})

    def test_08_empty_history_unchanged(self):
        self.assertEqual(planning_choose([])[0], {'status': 'PREPARE_REQUEST', 'sequence': 1})

    def test_09_terminal002_no_third_proposal(self):
        for status in ('PROPOSAL_REJECTED', 'EXECUTION_FAILURE', 'HONEST_ABSTAIN',
                       'PROPOSAL_VALIDATED_NO_EXECUTION', 'PROGRAM_PUBLISHED'):
            rows = copy.deepcopy(ROWS)
            rows[-1]['decision'] = {'status': status, 'reopen_if': ['mock']}
            # No projection on this synthetic terminal: mock both history-owner calls.
            ns = functions(NEW, ['planning_rounds'], dict(CN, copy=copy, json=json))
            # Full actual decision on durable raw history, no authority claim.
            choose = CN['decision'](POLICY, rows, 'PROGRAM_COMPLETE', NOW)
            self.assertEqual(choose['status'], 'WAIT_BOUNDED_ALLOCATION_REVIEW')
            self.assertTrue(choose['no_refund_or_automatic_budget_refill'])

    def test_10_old001_negative_preserved_mock_proof(self):
        rows = copy.deepcopy(ROWS[:1])
        before = copy.deepcopy(rows)
        records = run_observer(NEW, rows)
        self.assertEqual(records[-1][0:2], ('state', 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE'))
        self.assertEqual(rows, before)
        choose, planning = planning_choose(rows)
        self.assertEqual(choose['status'], 'WAIT_SAME_CONTRACT_REPAIR')
        self.assertEqual(planning[-1]['decision']['planning_disposition']['reservation_refunded'], False)
        self.assertEqual(rows[0]['decision']['status'], 'EXECUTION_FAILURE')

    def test_11_original_failure_without_projection_waits_repair(self):
        self.assertEqual(CN['decision'](POLICY, ROWS[:1], 'PROGRAM_COMPLETE', NOW)['status'],
                         'WAIT_SAME_CONTRACT_REPAIR')

    def test_12_expired_policy_not_reconciled(self):
        with self.assertRaisesRegex(ValueError, 'supply_policy_outside_window'):
            CN['decision'](POLICY, ROWS, 'PROGRAM_COMPLETE',
                           datetime(2026, 10, 8, tzinfo=timezone.utc))

    def test_13_active_program_preserves_quiescence_gate(self):
        self.assertEqual(CN['decision'](POLICY, ROWS, 'PROGRAM_ACTIVE', NOW)['status'],
                         'WAIT_CURRENT_PROGRAM')

    def test_14_source_authority_functions_exact_unchanged(self):
        a, b = ast.parse(OLD.read_bytes()), ast.parse(NEW.read_bytes())
        old = {n.name: n for n in a.body if isinstance(n, ast.FunctionDef)}
        new = {n.name: n for n in b.body if isinstance(n, ast.FunctionDef)}
        self.assertEqual(old.keys(), new.keys())
        for name in old.keys() - {'observer_candidate'}:
            self.assertEqual(ast.dump(old[name]), ast.dump(new[name]), name)

    def test_15_new_scope_changes002_expression_identity(self):
        ns = functions(M, ['require', 'expression_context', 'prompt_capability_fingerprint'],
            dict(CN, EXPRESSION_SCHEMA='research_supply_consumer_migration_v2_expression',
                 PROMPT_CAPABILITY_SCHEMA='research_supply_consumer_migration_v3_prompt_capability',
                 EXPRESSION_CAPABILITY=SCOPE['expression_capability'],
                 EXISTING_V3_RENDERER_SHA=PINS[str(DSL)]))
        current = ns['expression_context'](SCOPE)
        self.assertEqual(current, ROWS[1]['request']['context']['expression_capability'])
        successor = copy.deepcopy(SCOPE)
        successor['replacement_source_pins'][OLD.name] = hashlib.sha256(NEW.read_bytes()).hexdigest()
        future = ns['expression_context'](successor)
        self.assertNotEqual(current['migration_scope_sha256'], future['migration_scope_sha256'])
        self.assertEqual(current['prompt_capability_sha256'], future['prompt_capability_sha256'])
        ns.update(resolve=lambda *a: successor)
        functions(M, ['renderer_reference'], ns)
        with self.assertRaisesRegex(ValueError, 'expression_context_identity'):
            ns['renderer_reference'](G, POLICY, ROWS[1]['request']['context'])

    def test_16_old_prompt_ref_not_supported_as_retained_expression(self):
        ns = functions(M, ['require', 'retained_expression_scope'],
                       {'resolve': lambda *a: SCOPE})
        oldref = ROWS[1]['request']['context']['material_reopen']['expression_migration_reference']
        with self.assertRaisesRegex(ValueError, 'unqualified_historical_expression'):
            ns['retained_expression_scope'](G, POLICY, oldref)

    def test_17_frozen_inputs_no_mutation(self):
        self.assertEqual(PINS, {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in INPUTS})
        self.assertEqual(ROWS[0]['request']['budget_reservation'], 'counts_even_if_never_executed')
        self.assertEqual(ROWS[1]['request']['budget_reservation'], 'counts_even_if_never_executed')
        self.assertNotIn('decision', ROWS[1])

    def test_18_exact_migration_preimport_rejects_old_source_pin(self):
        tree = ast.parse(M.read_bytes())
        resolve = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'resolve')
        loop = next(n for n in resolve.body if isinstance(n, ast.For)
                    and isinstance(n.iter, ast.Call) and isinstance(n.iter.func, ast.Attribute)
                    and isinstance(n.iter.func.value, ast.Name) and n.iter.func.value.id == 'replacement'
                    and any(isinstance(x, ast.Constant) and isinstance(x.value, str)
                            and 'source_before_import:' in x.value for x in ast.walk(n)))
        ns = functions(M, ['require'], dict(CN, Path=Path, root=G,
                       replacement={OLD.name: PINS[str(OLD)]},
                       raw_file=lambda p: NEW.read_bytes()))
        with self.assertRaisesRegex(ValueError, 'source_before_import:research_development_supply.py'):
            exec(compile(ast.Module(body=[loop], type_ignores=[]), str(M), 'exec'), ns)
        ns['replacement'][OLD.name] = hashlib.sha256(NEW.read_bytes()).hexdigest()
        exec(compile(ast.Module(body=[loop], type_ignores=[]), str(M), 'exec'), ns)


if __name__ == '__main__':
    print(json.dumps({'input_sha256': PINS, 'authority': 'EXPLICIT_LOCAL_MOCKS_ONLY',
                      'candidate_sha256': hashlib.sha256(NEW.read_bytes()).hexdigest()}, sort_keys=True))
    unittest.main(verbosity=2)
