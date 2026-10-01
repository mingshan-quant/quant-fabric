"""V2 local regression: diagnostic-only delta; no collector main or process."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
V1 = HERE/'read_scanner_p0.py'
V2 = HERE/'read_scanner_p0_v2.py'
FIRST_RUNTIME_SHA = '21ce8e0eb41a3fe884334d9dbb4a5ef593ecf02513af5928c1330a6361279d93'


def load(name,path):
    spec = importlib.util.spec_from_file_location(name,path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reader = load('scanner_v2_unexecuted',V2)
old = load('scanner_v1_unexecuted',V1)
original = load('scanner_v1_test_definitions',HERE/'test_scanner_p0.py')
original.reader = reader
original.SCRIPT = V2


class CollectorV2Regression(original.CollectorTests):
    pass


class FiniteDiagnosticTests(unittest.TestCase):
    def tearDown(self):
        reader.set_stage('entry')

    def test_every_own_require_literal_is_allowlisted(self):
        codes = {n.args[1].value for n in ast.walk(ast.parse(V2.read_text()))
                 if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='require'}
        self.assertEqual(codes,set(reader.REQUIRE_CODES))
        for code in codes:
            with self.subTest(code=code):
                with self.assertRaises(reader.ProbeFailure) as caught:
                    reader.require(False,code)
                result = reader.failure_record(caught.exception)
                self.assertEqual(result['diagnostic_code'],code)
                self.assertFalse(result['subject_failure_established'])

    def test_guard_conditions_and_read_scopes_unchanged(self):
        def calls(path):
            return sorted(ast.dump(n) for n in ast.walk(ast.parse(path.read_text()))
                          if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='require')
        self.assertEqual(calls(V1),calls(V2))
        for name in ('ROOT','HOME','INSTALL_LINK','SESSION','CALL_IDS','START','END','NOT_BEFORE',
                     'MAX_TAIL','MAX_ROWS','MAX_LINE','MAX_OUTPUT','AUDIT_ROOTS','BINARY_ROOTS',
                     'ACTION_VALUES','STATUS_VALUES'):
            self.assertEqual(getattr(old,name),getattr(reader,name),name)

    def test_only_existing_require_and_main_functions_change(self):
        def functions(path):
            return {n.name:ast.dump(n) for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef)}
        before,after = functions(V1),functions(V2)
        for name in before.keys()-{'require','main'}:
            self.assertEqual(before[name],after[name],name)
        self.assertEqual(after.keys()-before.keys(),{'set_stage','diagnostic_code','failure_record'})

    def test_external_valueerror_even_matching_literal_does_not_gain_code(self):
        for value in ('SECRET_SENTINEL','PATH_OUTSIDE_ALLOWLIST','UNTRUSTED_BINARY_METADATA secret=PRIVATE'):
            output = reader.failure_record(ValueError(value))
            self.assertIsNone(output['diagnostic_code'])
            self.assertNotIn('SECRET_SENTINEL',json.dumps(output))
            self.assertNotIn('PRIVATE',json.dumps(output))

    def test_unknown_own_reason_is_not_exported(self):
        with self.assertRaises(reader.ProbeFailure) as caught:
            reader.require(False,'SECRET_SENTINEL')
        self.assertIsNone(reader.failure_record(caught.exception)['diagnostic_code'])
        self.assertNotIn('SECRET_SENTINEL',str(caught.exception))

    def test_fixed_stage_and_exception_name_whitelist(self):
        reader.set_stage('wrapper_tirith_hash')
        self.assertEqual(reader.failure_record(ValueError('secret'))['stage'],'wrapper_tirith_hash')
        reader.set_stage('SECRET_SENTINEL')
        private_type = type('SECRET_SENTINEL',(Exception,),{})
        output = reader.failure_record(private_type('PRIVATE'))
        self.assertEqual(output['stage'],'entry')
        self.assertEqual(output['error_type'],'Exception')
        self.assertNotIn('SECRET_SENTINEL',json.dumps(output))

    def test_first_runtime_and_v1_preserved(self):
        self.assertEqual(hashlib.sha256((HERE/'runtime.json').read_bytes()).hexdigest(),FIRST_RUNTIME_SHA)
        self.assertEqual(hashlib.sha256(V1.read_bytes()).hexdigest(),
                         '0a1fefde50d4e1d15abb25f2f17e03af864cfd3c0a7ad3b325798b76c7e517dd')
        first = json.loads((HERE/'runtime.json').read_text())
        self.assertEqual(first['status'],'SCANNER_P0_READ_ABORTED')
        self.assertEqual(first['error_type'],'ValueError')
        self.assertNotIn('diagnostic_code',first)


if __name__=='__main__':
    sys.addaudithook(original.safety)
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(CollectorV2Regression),
                               unittest.defaultTestLoader.loadTestsFromTestCase(FiniteDiagnosticTests)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {'success':result.wasSuccessful(),'tests_run':result.testsRun,
              'failures':len(result.failures),'errors':len(result.errors),
              'v2_collector_sha256':hashlib.sha256(V2.read_bytes()).hexdigest(),
              'v2_test_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'v1_runtime_preserved_sha256':FIRST_RUNTIME_SHA,
              'guard_conditions_and_scopes_unchanged':True,'require_codes':len(reader.REQUIRE_CODES),
              'collector_main_executed':False,'real_subprocesses':0,'ssh_calls':0,
              'real_audit_logs_read':0,'denied_command_replays':0,'context_files_changed':False}
    (HERE/'v2_test_results.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
