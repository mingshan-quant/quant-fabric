"""Pure exact-source control flow; original reader/native qualification is simulated."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'runtime/hub/qf_current_eligible_issuer_r8.py'
OWNED = {'schema': 'original_signed_catalog_owned_leaf_binding_v2'}


def actual_nested_inventory(binding, *, seconds=2.0, evidence=None, fail=None, legacy=False):
    outer = next(n for n in ast.parse(SOURCE.read_bytes()).body
                 if isinstance(n, ast.FunctionDef) and n.name == 'read_resources')
    selected = next(n for n in outer.body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == 'owned_v2' for t in n.targets))
    function = next(n for n in outer.body if isinstance(n, ast.FunctionDef) and n.name == 'inventory')
    reader = SimpleNamespace(MAX_LEDGER_SCAN_SECONDS=seconds)
    events = []
    view = {'accepted_projection_complete_eof': True, 'original_last_record_selection': True,
            'dispatch_fields_backfilled': False}
    if evidence is not None:
        view.update(evidence)

    def require(value, reason):
        if not value:
            raise ValueError(reason)

    def qualification(obj):
        require(obj is reader and type(obj.MAX_LEDGER_SCAN_SECONDS) is float
                and obj.MAX_LEDGER_SCAN_SECONDS == 2.0, 'original_reader_qualification')
        events.append('qualification2')
        return obj

    def direct(root, *, include_legacy):
        require(root == 'PURE_NOT_ROOT' and include_legacy is legacy
                and reader.MAX_LEDGER_SCAN_SECONDS == 10.0, 'finite_owned_scan')
        events.append('owned10')
        if fail is not None:
            raise fail
        return {'same': 'source-fixture'}, view

    def original(root, *, include_legacy):
        require(root == 'PURE_NOT_ROOT' and include_legacy is legacy
                and reader.MAX_LEDGER_SCAN_SECONDS == 2.0, 'legacy_unchanged')
        events.append('legacy2')
        return {'same': 'source-fixture'}, view

    reader.inventory_current_dispatch_snapshot_evidence = direct
    binding_module = SimpleNamespace(load=lambda: qualification(reader), qualification=qualification,
                                     inventory=original)
    scope = dict(namespace_binding=binding, reader=reader, reader_binding=binding_module,
                 root='PURE_NOT_ROOT', api=SimpleNamespace(READ_LEGACY_TASKS=legacy), need=require)
    exec(compile(ast.Module(body=[selected, function], type_ignores=[]),
                 '<exact original nested inventory>', 'exec'), scope)
    return scope['inventory'], reader, events


class OwnedInventoryBudget(unittest.TestCase):
    def test_original_owned_scan_restores_before_requalification(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                function, reader, events = actual_nested_inventory(OWNED, legacy=legacy)
                self.assertEqual(function()[0], {'same': 'source-fixture'})
                self.assertEqual(events, ['qualification2', 'owned10', 'qualification2'])
                self.assertEqual(reader.MAX_LEDGER_SCAN_SECONDS, 2.0)

    def test_first_error_and_interrupt_preserved_with_original_limit(self):
        for error in (ValueError('fixed_fixture'), KeyboardInterrupt(), SystemExit(7)):
            with self.subTest(error=type(error).__name__):
                function, reader, events = actual_nested_inventory(OWNED, fail=error)
                with self.assertRaises(type(error)) as raised:
                    function()
                self.assertIs(raised.exception, error)
                self.assertEqual(reader.MAX_LEDGER_SCAN_SECONDS, 2.0)
                self.assertEqual(events, ['qualification2', 'owned10'])

    def test_closed_owned_schema_does_not_change_legacy_reader(self):
        for binding in (None, {}, {'schema': 'original_finite_D_namespace_binding_v6'},
                        {'schema': True}, {'schema': 'original_signed_catalog_owned_leaf_binding_v3'}):
            with self.subTest(binding=binding):
                function, reader, events = actual_nested_inventory(binding)
                function()
                self.assertEqual(events, ['legacy2'])
                self.assertEqual(reader.MAX_LEDGER_SCAN_SECONDS, 2.0)

    def test_unqualified_original_limit_is_not_repaired(self):
        for bad in (2, True, 10.0, 1.0):
            with self.subTest(bad=bad):
                function, reader, events = actual_nested_inventory(OWNED, seconds=bad)
                with self.assertRaises(ValueError):
                    function()
                self.assertEqual(reader.MAX_LEDGER_SCAN_SECONDS, bad)
                self.assertEqual(events, [])

    def test_incomplete_or_backfilled_view_cannot_pass(self):
        for field, bad in (('accepted_projection_complete_eof', False),
                           ('accepted_projection_complete_eof', 1),
                           ('original_last_record_selection', False),
                           ('original_last_record_selection', 1),
                           ('dispatch_fields_backfilled', True),
                           ('dispatch_fields_backfilled', 0)):
            with self.subTest(field=field, bad=bad):
                function, reader, events = actual_nested_inventory(OWNED, evidence={field: bad})
                with self.assertRaises(ValueError):
                    function()
                self.assertEqual(reader.MAX_LEDGER_SCAN_SECONDS, 2.0)
                self.assertEqual(events, ['qualification2', 'owned10', 'qualification2'])


if __name__ == '__main__':
    unittest.main()
