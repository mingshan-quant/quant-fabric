"""Real frozen guard/route fragments with explicit synthetic module fixtures."""
import ast
import builtins
import copy
import hashlib
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

import build_candidate as B

HERE = Path(__file__).resolve().parent
PAYLOAD = HERE.parent.parent / 'transport-qualified-r1'
BRIDGE = Path('/workspace/quant-fabric/runtime/hub/observer_candidate_bridge.py')


def route_fragment(raw):
    tree = ast.parse(raw)
    outer = [n for n in ast.walk(tree) if isinstance(n, ast.If)
             and ast.unparse(n.test) == 'not hot_lane'
             and any(isinstance(x, ast.Name) and x.id == '_supply_adapter_namespace' for x in ast.walk(n))]
    if len(outer) != 1: raise AssertionError('exact_real_supply_branch')
    node = copy.deepcopy(outer[0])
    inner = node.body[0]
    if not isinstance(inner, ast.If) or ast.unparse(inner.test) != 'not dry_run':
        raise AssertionError('original_dry_run_gate')
    guarded = inner.body[0]
    if not isinstance(guarded, ast.Try): raise AssertionError('original_failure_guard')
    # Preserve the exact import/load/observe/candidate operations and exception
    # handler; exclude settlement and unrelated lanes entirely.
    guarded.body = guarded.body[:6]
    if ast.unparse(guarded.body[4]) != "proposed = _supply_adapter_namespace['observe']()":
        raise AssertionError('exact_observe_call')
    inner.body = [guarded]
    node.body = [inner]
    return compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), 'isolated_real_bridge_fragment.py', 'exec')


def probe(raw, adapter, supply_bytes, old_adapter, *, hot_lane=False, dry_run=False):
    calls, events = [], []
    root = Path('/opt/quant-fabric')
    supply = types.ModuleType('research_development_supply')
    supply.ROOT = root
    supply.__file__ = str(root / '10_scripts/research_development_supply.py')
    supply._QF_VERIFIED_SOURCE_SHA = hashlib.sha256(supply_bytes).hexdigest()
    builtins.exec(compile('def observer_candidate():\n    raise AssertionError("actual observer forbidden")\n', supply.__file__, 'exec'), supply.__dict__)
    bootstrap = types.ModuleType('research_consumer_bootstrap')
    bootstrap.__file__ = str(root / '10_scripts/research_consumer_bootstrap.py')
    bootstrap._QF_VERIFIED_SOURCE_SHA = '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b'
    data = {B.OLD_PATH: old_adapter, B.NEW_PATH: adapter, supply.__file__: supply_bytes}
    def checked(path, pin, limit):
        path = str(path); calls.append(path)
        body = data[path]
        if len(body) > limit or hashlib.sha256(body).hexdigest() != pin:
            raise ValueError('synthetic_checked:pin_drift')
        return body
    bootstrap.checked = checked
    def isolated_exec(code, namespace):
        builtins.exec(code, namespace)
        actual_derive = namespace['derive_observer']
        def stop_before_observer(module):
            derived = actual_derive(module)  # Exact frozen identity + AST guards.
            if not callable(derived): raise AssertionError('derived_observer')
            return lambda: {'fixture_only': True, 'dispatch': False}
        namespace['derive_observer'] = stop_before_observer
    namespace = {'hot_lane': hot_lane, 'dry_run': dry_run, 'candidates': [],
                 'exec': isolated_exec, 'record_bridge_event': lambda *a, **k: events.append((a, k))}
    with patch.dict(sys.modules, {'research_development_supply': supply,
                                 'research_consumer_bootstrap': bootstrap}):
        builtins.exec(route_fragment(raw), namespace)
    return namespace['candidates'], events, calls


class OwnerRouteCounterexamples(unittest.TestCase):
    def setUp(self):
        self.bridge = BRIDGE.read_bytes()
        self.owner = (PAYLOAD / 'review-v2/consumer_owner_scope.json').read_bytes()
        self.adapter = (PAYLOAD / 'candidate/pending_decision_adapter.py').read_bytes()
        self.supply = (PAYLOAD / 'candidate/research_development_supply.py').read_bytes()
        scope = json.loads((PAYLOAD / 'review-v2/consumer_migration_scope.json').read_text())
        self.old_adapter = self.adapter.replace(scope['replacement_source_pins']['research_development_supply.py'].encode(), scope['original_source_pins']['research_development_supply.py'].encode(), 1)
        self.assertEqual(hashlib.sha256(self.old_adapter).hexdigest(), B.OLD_SHA)
        self.candidate, self.proposed_owner = B.build(self.bridge, self.owner, self.adapter)

    def test_actual_old_route_fails_before_observer_with_v4_supply(self):
        candidates, events, calls = probe(self.bridge, self.adapter, self.supply, self.old_adapter)
        self.assertEqual(candidates, [])
        self.assertEqual(calls, [B.OLD_PATH])
        self.assertEqual(events[0][0][0], 'research_development_supply_fail_closed')
        self.assertIn('pending_adapter:original_verified_module_identity', events[0][1]['error'])

    def test_candidate_reaches_real_new_adapter_guards_without_observer_execution(self):
        candidates, events, calls = probe(self.candidate, self.adapter, self.supply, self.old_adapter)
        self.assertEqual(candidates, [{'fixture_only': True, 'dispatch': False}])
        self.assertEqual(events, [])
        self.assertEqual(calls, [B.NEW_PATH, '/opt/quant-fabric/10_scripts/research_development_supply.py'])

    def test_candidate_keeps_hot_lane_and_dry_run_suppression(self):
        for hot, dry in [(True, False), (False, True)]:
            with self.subTest(hot=hot, dry=dry):
                self.assertEqual(probe(self.candidate, self.adapter, self.supply, self.old_adapter, hot_lane=hot, dry_run=dry), ([], [], []))

    def test_original_bridge_drift_rejected(self):
        with self.assertRaisesRegex(ValueError, 'original_bridge_drift'):
            B.build(self.bridge + b'\n', self.owner, self.adapter)

    def test_original_owner_scope_drift_rejected(self):
        with self.assertRaisesRegex(ValueError, 'original_owner_scope_drift'):
            B.build(self.bridge, self.owner + b'\n', self.adapter)

    def test_adapter_drift_is_rejected_at_construction_and_real_route(self):
        with self.assertRaisesRegex(ValueError, 'existing_new_adapter_drift'):
            B.build(self.bridge, self.owner, self.adapter + b'\n')
        candidates, events, _ = probe(self.candidate, self.adapter + b'\n', self.supply, self.old_adapter)
        self.assertEqual(candidates, [])
        self.assertIn('synthetic_checked:pin_drift', events[0][1]['error'])

    def test_only_existing_owner_bridge_pin_changes(self):
        original = json.loads(self.owner)
        self.assertEqual(self.proposed_owner['import_modules'], original['import_modules'])
        expected = copy.deepcopy(original)
        expected['entrypoints'][B.BRIDGE_PATH] = hashlib.sha256(self.candidate).hexdigest()
        self.assertEqual(self.proposed_owner, expected)


if __name__ == '__main__':
    unittest.main(verbosity=2)
