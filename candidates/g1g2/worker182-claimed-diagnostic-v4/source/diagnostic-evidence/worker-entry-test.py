"""Actual insertion body; runtime seams here test only Worker projection safety."""
import ast
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ARTIFACT = Path(__file__).parents[1] / 'worker' / 'qf_d_ft2026_8_preflight_diagnostic_insert_v4.py'
NAME = 'qf_d_ft2026_8_unadopted_preflight_v4'
MODE = 'original_ft2026_8_claimed_source_preflight_v4_shared180'


def entry():
    nodes = ast.parse(ARTIFACT.read_bytes()).body
    branch = nodes[1]
    assert isinstance(branch, ast.If)
    function = ast.FunctionDef(name='execute', args=ast.arguments(posonlyargs=[],
        args=[ast.arg(arg=n) for n in ('self', 'task')], kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=ast.parse("params=task.get('params',{})\nnormalized_type=str(task.get('task_type','')).lower().replace('-','_')").body
            + [branch] + ast.parse("return 'LEGACY_ROUTE'").body, decorator_list=[])
    space = {}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])),
        str(ARTIFACT), 'exec'), space)
    return space['execute']


class OpaqueFailure(ValueError):
    def __str__(self):
        raise AssertionError('raw exception text was requested')


class DiagnosticEntry(unittest.TestCase):
    def setUp(self):
        self.fn = entry()
        self.worker = SimpleNamespace()
        self.task = {'task_id': 'fixture', 'task_type': 'system_observability',
            'params': {'D_source_preflight': MODE}}
        self.error = OpaqueFailure()
        self.calls = []
        self.module = ModuleType(NAME)
        self.module.PROJECTED_PREDICATES = frozenset({'original_manifest_CHANGED', 'installed_manifest_identity_mismatch'})
        self.module.SAFE_EXCEPTION_CLASSES = frozenset({'ValueError', 'OSError', 'AttributeError'})
        def run(worker, task):
            self.calls.append(('run', worker, task))
            raise self.error
        self.module.run = run
        self.module.failure_projection = self.projection

    def projection(self, worker, task, error):
        self.assertIs(error, self.error)
        self.assertIs(worker, self.worker)
        self.assertIs(task, self.task)
        self.calls.append(('projection', worker, task))
        return dict(schema='bounded_claimed_preflight_first_failure_v4', stage='PACKAGE',
            predicate='original_manifest_CHANGED', exception_class='OTHER',
            first_failure_preserved=True, raw_error_exported=False,
            admission_issued=False, engine_started=False, native_child=None)

    def invoke(self):
        with patch.dict(sys.modules, {NAME: self.module}):
            return self.fn(self.worker, self.task)

    def test_actual_branch_projects_same_first_exception_without_stringification(self):
        result = self.invoke()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['details']['D_preflight_failure']['stage'], 'PACKAGE')
        self.assertFalse(result['details']['automatic_retry'])
        self.assertEqual([v[0] for v in self.calls], ['run', 'projection'])

    def test_projection_failure_preserves_primary_class_and_fallback(self):
        def fail(*args):
            raise OSError('projection must not become primary')
        self.module.failure_projection = fail
        result = self.invoke()
        self.assertEqual(result['details']['exception_class'], 'OTHER')
        self.assertEqual(result['details']['D_preflight_failure']['predicate'], 'UNAVAILABLE')
        self.assertEqual(len(self.calls), 1)

    def test_raw_or_extra_projection_refused(self):
        original = self.module.failure_projection
        for change in ({'raw_error_exported': True}, {'path': 'secret'}, {'predicate': 'path/secret'},
                       {'stage': 'unsupported'}, {'exception_class': 'OSError'},
                       {'predicate': 'secret_identifier'}, {'first_failure_preserved': 1}):
            with self.subTest(change=change):
                self.module.failure_projection = lambda *args: dict(original(*args), **change)
                result = self.invoke()
                self.assertEqual(result['details']['D_preflight_failure']['predicate'], 'UNAVAILABLE')

    def test_missing_runtime_has_bounded_entry_failure(self):
        with patch.dict(sys.modules, {NAME: None}):
            result = self.fn(self.worker, self.task)
        self.assertEqual(result['details']['D_preflight_failure']['stage'], 'ENTRY')
        self.assertEqual(result['details']['exception_class'], 'ModuleNotFoundError')
        self.assertFalse(self.calls)

    def test_absent_v3_and_other_task_routes_never_import_new_runtime(self):
        for selected, kind in ((None, 'system_observability'),
            ('original_ft2026_8_claimed_source_preflight_v3_shared180', 'system_observability'),
            (MODE, 'freqtrade_structured_backtest'), ([MODE], 'system_observability')):
            with self.subTest(selected=selected, kind=kind):
                task = {'task_type': kind, 'params': {} if selected is None else {'D_source_preflight': selected}}
                with patch.dict(sys.modules, {NAME: None}):
                    self.assertEqual(self.fn(self.worker, task), 'LEGACY_ROUTE')

    def test_success_result_identity_and_one_call_preserved(self):
        result = {'status': 'success', 'details': {'execution_eligible': False}}
        self.module.run = lambda worker, task: result
        self.assertIs(self.invoke(), result)
        self.assertFalse(self.calls)

    def test_native_failure_exact_bounded_shape_preserves_nonzero_and_tree_unknown(self):
        child_name = 'qf_d_project_native_pages_diagnostic_v4'
        child_module = ModuleType(child_name)
        child_module.NATIVE_FAILURE_CODES = frozenset({'native_journal_open_failed_no_elevation'})
        native = dict(schema='bounded_native_page_process_failure_v4', operation='head', root_ordinal=None,
            source_sha256='a'*64, returncode=1, timeout=False, tree_exit_confirmed=None,
            process_outcome='TERMINAL_UNPROVEN', source_recheck='MATCH', raw_error_exported=False,
            child=dict(schema='bounded_native_page_child_failure_v4', stage='CHILD_NATIVE', operation='head',
                source_sha256='a'*64, predicate='native_journal_open_failed_no_elevation',
                exception_class='PermissionError', raw_error_exported=False))
        original = self.module.failure_projection
        self.module.failure_projection = lambda *args: dict(original(*args), native_child=native)
        with patch.dict(sys.modules, {child_name: child_module}):
            result = self.invoke()
        self.assertEqual(result['details']['D_preflight_failure']['native_child'], native)
        self.assertEqual(result['status'], 'failed')

    def test_native_raw_extra_bool_returncode_or_unknown_predicate_refuses(self):
        child_name = 'qf_d_project_native_pages_diagnostic_v4'
        child_module = ModuleType(child_name)
        child_module.NATIVE_FAILURE_CODES = frozenset({'native_page_deadline'})
        original = self.module.failure_projection
        native = dict(schema='bounded_native_page_process_failure_v4', operation='directory', root_ordinal=0,
            source_sha256='a'*64, returncode=None, timeout=True, tree_exit_confirmed=False,
            process_outcome='TERMINAL_UNPROVEN', source_recheck='UNOBSERVED', raw_error_exported=False, child=None)
        for change in ({'returncode': True}, {'path': 'secret'}, {'root_ordinal': 11},
            {'source_sha256': 'secret'}, {'process_outcome': 'raw native error'}, {'raw_error_exported': True},
            {'child': dict(schema='bounded_native_page_child_failure_v4', stage='CHILD_NATIVE', operation='directory',
                source_sha256='a'*64, predicate='secret_identifier', exception_class='OSError', raw_error_exported=False)}):
            with self.subTest(change=change), patch.dict(sys.modules, {child_name: child_module}):
                self.module.failure_projection = lambda *args: dict(original(*args), native_child=dict(native, **change))
                result = self.invoke()
                self.assertEqual(result['details']['D_preflight_failure']['predicate'], 'UNAVAILABLE')
                self.assertIsNone(result['details']['D_preflight_failure']['native_child'])


if __name__ == '__main__':
    unittest.main()
