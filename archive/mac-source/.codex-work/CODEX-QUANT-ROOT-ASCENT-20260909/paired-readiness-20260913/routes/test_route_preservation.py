"""Focused tests of the real routing functions, without live ledger writes."""
import ast
from pathlib import Path
import sys
import types
import unittest

B = Path(__file__).resolve().parent
SRC = B / 'candidate/10_scripts'


def extract(path, names, namespace=None):
    tree = ast.parse(path.read_bytes())
    selected = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names:
            selected.append(node)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in node.targets):
            selected.append(node)
    ns = namespace if namespace is not None else {}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), 'exec'), ns)
    return ns


class RouteTests(unittest.TestCase):
    def test_new_route_does_not_reclassify_economic_or_reserved_tasks(self):
        names = {'TASK_TYPES_BY_RISK_CLASS', 'normalize_task_type', 'classify_task_risk'}
        before = extract(B.parent / 'route-preimage/worker_dispatch_gate.py', names)
        after = extract(SRC / 'worker_dispatch_gate.py', names)
        self.assertEqual(after['classify_task_risk']('worker_paired_readiness'), 'PACKAGE_ATTESTATION')
        for risk, tasks in before['TASK_TYPES_BY_RISK_CLASS'].items():
            for task in tasks:
                self.assertEqual(after['classify_task_risk'](task), risk, task)
        self.assertEqual(after['classify_task_risk']('research_paired_calibration', {'engineering_only': True}), 'RESEARCH_EXECUTION')
        self.assertEqual(after['classify_task_risk']('unknown_paired_proof'), 'UNKNOWN')
        self.assertEqual(after['classify_task_risk']('live_small'), 'LIVE_TRADING')

    def test_typed_semantics_is_invoked_before_registration(self):
        calls = []
        native = (SRC / 'safe_task_ingestion.py').read_bytes()
        tree = ast.parse(native)
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'validate_task_semantics')
        ns = {'ROOT': '/synthetic-root', '_task_type_slug': lambda v: v}
        for node in ast.walk(function):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id.startswith('validate_'):
                ns[node.func.id] = lambda *args: None
        proof = types.ModuleType('worker_paired_readiness_contract')
        proof.validate_task = lambda rec, root: calls.append(('proof', rec, root))
        registration = types.ModuleType('research_program_controller')
        registration.validate_registered_task = lambda rec, root: calls.append(('registration', rec, root))
        original = {k: sys.modules.get(k) for k in (proof.__name__, registration.__name__)}
        try:
            sys.modules[proof.__name__] = proof
            sys.modules[registration.__name__] = registration
            exec(compile(ast.Module(body=[function], type_ignores=[]), 'typed-semantics', 'exec'), ns)
            task = {'task_type': 'worker_paired_readiness'}
            ns['validate_task_semantics'](task)
            self.assertEqual([r[0] for r in calls], ['proof', 'registration'])
            def reject(*args):
                raise ValueError('injected_contract_failure')
            proof.validate_task = reject
            with self.assertRaisesRegex(ValueError, 'injected_contract_failure'):
                ns['validate_task_semantics'](task)
            self.assertEqual(len(calls), 2)
        finally:
            for name, value in original.items():
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value

    def test_all_changed_modules_compile(self):
        for path in SRC.glob('*.py'):
            compile(path.read_bytes(), str(path), 'exec')


if __name__ == '__main__':
    unittest.main(verbosity=2)
