"""Actual new capability guard blocks, RAM fixtures; not authority acceptance."""
import ast
import copy
from pathlib import Path
import unittest

SOURCE = Path(__file__).with_name('research_supply_migration.py')
TREE = ast.parse(SOURCE.read_text())
CONSTANT = next(n for n in TREE.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == 'REVIEWED_TERMINAL' for t in n.targets))
RESOLVE = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == 'resolve')
BLOCKS = [n for n in RESOLVE.body if isinstance(n, ast.If)
          and isinstance(n.test, ast.Name) and n.test.id == 'reviewed_terminal']
if len(BLOCKS) != 2:
    raise ValueError('expected_actual_guard_blocks')

class GuardTests(unittest.TestCase):
    def setUp(self):
        self.ns = {}
        exec(compile(ast.Module(body=[CONSTANT], type_ignores=[]), str(SOURCE), 'exec'), self.ns)
        self.cap = copy.deepcopy(self.ns['REVIEWED_TERMINAL'])
    def execute(self, cap=None, absent=False, layout=True, expression=True, original=None):
        def require(ok, reason):
            if not ok:
                raise ValueError(reason)
        ns = dict(self.ns, scope={} if absent else {'reviewed_terminal_transition': cap or self.cap},
            reviewed_terminal=not absent, layout=layout, expression=expression, fields=set(),
            original={'research_program_controller.py': original or
                '5e9b36b249921a035a105cd59f5691b041876cb1e26fd4eb65a98c490d5d663b'},
            allowed=set(), require=require)
        exec(compile(ast.Module(body=BLOCKS, type_ignores=[]), str(SOURCE), 'exec'), ns)
        return ns
    def test_exact_capability_only_adds_controller(self):
        self.assertEqual(self.execute()['allowed'], {'research_program_controller.py'})
    def test_absent_keeps_old_allow_set(self):
        ns = self.execute(absent=True)
        self.assertEqual(ns['allowed'], set())
        self.assertEqual(ns['fields'], set())
    def test_typed_integer_fields(self):
        for key in ('max_trials', 'max_executions', 'required_result_count'):
            for value in (True, 1.0, '1', 2):
                with self.subTest(key=key, value=value):
                    cap = dict(self.cap, **{key: value})
                    with self.assertRaisesRegex(ValueError, 'reviewed_terminal_capability'):
                        self.execute(cap)
    def test_wrong_version_extra_missing_and_effect(self):
        caps = [dict(self.cap, schema_version='wrong'), dict(self.cap, extra=True),
                {k:v for k,v in self.cap.items() if k != 'gate'},
                dict(self.cap, effect='economic_promotion')]
        for cap in caps:
            with self.subTest(cap=cap):
                with self.assertRaisesRegex(ValueError, 'reviewed_terminal_capability'):
                    self.execute(cap)
    def test_non_layout_or_non_expression(self):
        for values in ({'layout':False}, {'expression':False}):
            with self.subTest(values=values):
                with self.assertRaisesRegex(ValueError, 'reviewed_terminal_requires_existing_layout'):
                    self.execute(**values)
    def test_wrong_original_controller(self):
        with self.assertRaisesRegex(ValueError, 'reviewed_terminal_capability'):
            self.execute(original='wrong')

if __name__ == '__main__':
    unittest.main(verbosity=2)
