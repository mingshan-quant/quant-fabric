"""Source and inert-boundary tests; no Windows call, adoption, or effect."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parents[1]
BASE = HERE.parent / 'frozen/runtime277/candidate/runtime/d_finite_existing_slots_r1'
sys.path.insert(0, str(HERE / 'runtime'))
import qf_d_operational_diagnostic_v1 as diagnostic
import build_operational_diagnostic_delta as delta

OLD_RAW = (BASE / 'qf_d_finite_positive_operational_config_v5.py').read_bytes()
NEW_RAW = (HERE / 'runtime/qf_d_finite_positive_operational_config_v6.py').read_bytes()
CODES = json.loads((HERE / 'metadata/CONFIG_CODES.json').read_bytes())
POSITIVE_CODES = json.loads((HERE / 'metadata/POSITIVE_CODES.json').read_bytes())

def selected(raw, names, env):
    nodes = [n for n in ast.parse(raw).body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names]
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), '<exact-source-tests>', 'exec'), env)
    return env

class Cases(unittest.TestCase):
    def positive(self):
        return SimpleNamespace(failure_code=lambda e: ('UNAVAILABLE', 'UNMAPPED'),
            held_result=lambda e: {'details': {'D_initialization_effect_attempted': None}})

    def test_exact_config_guards_preserved(self):
        old = {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(OLD_RAW).body if isinstance(n, (ast.ClassDef, ast.FunctionDef))}
        new = {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(NEW_RAW).body if isinstance(n, (ast.ClassDef, ast.FunctionDef))}
        for name in old.keys() - {'_entry_body', 'run', 'held_result'}:
            self.assertEqual(new[name], old[name], name)

    def test_all_config_codes_exact_literal_set(self):
        codes = {n.args[1].value for n in ast.walk(ast.parse(OLD_RAW)) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name) and n.func.id == 'need' and len(n.args) > 1
            and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str)}
        self.assertEqual(codes, set(CODES))
        self.assertEqual(len(CODES), 34)

    def test_fixed_config_code_mapped(self):
        e = ValueError('D_positive_bootstrap:config_v2:actual_loaded_source_modules_required')
        r = diagnostic.Recorder(); r.capture(e, 'SOURCE_IDENTITY')
        d = diagnostic.result(e, self.positive(), CODES)['details']
        self.assertEqual((d['stage'], d['source_layer'], d['predicate']),
            ('SOURCE_IDENTITY', 'CONFIG_ADAPTER', 'actual_loaded_source_modules_required'))
        self.assertTrue(d['first_failure_preserved'])
        self.assertIsNone(d['D_initialization_effect_attempted'])

    def test_arbitrary_text_never_exported(self):
        e = ValueError('secret/path/token/lease/argv')
        r = diagnostic.Recorder(); r.capture(e, 'INTENT')
        data = diagnostic.result(e, self.positive(), CODES)
        self.assertNotIn('secret', json.dumps(data))
        self.assertEqual(data['details']['predicate'], 'UNMAPPED')

    def test_positive_omitted_source_codes_are_exact_and_mapped(self):
        raw = (BASE / 'qf_d_finite_positive_operational_bootstrap_v6.py').read_bytes()
        codes = {n.args[1].value for n in ast.walk(ast.parse(raw)) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name) and n.func.id == 'need' and len(n.args) > 1
            and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str)}
        self.assertEqual(codes, set(POSITIVE_CODES))
        e = ValueError('D_positive_bootstrap:actual_original_source_changed')
        r = diagnostic.Recorder(); r.capture(e, 'PHASE_PREPARE')
        d = diagnostic.result(e, self.positive(), CODES, POSITIVE_CODES)['details']
        self.assertEqual((d['source_layer'], d['predicate']), ('POSITIVE_SOURCE', 'actual_original_source_changed'))
        self.assertIsNone(d['D_initialization_effect_attempted'])

    def test_forged_proof_rejected(self):
        e = ValueError('unknown'); setattr(e, diagnostic.FIELD, SimpleNamespace(seal=diagnostic.SEAL, error=e))
        self.assertIsNone(diagnostic.valid(e))

    def test_same_exception_keeps_earliest_stage(self):
        e = ValueError('unknown'); r = diagnostic.Recorder()
        r.capture(e, 'PACKAGE'); r.capture(e, 'CLEANUP')
        self.assertEqual(diagnostic.valid(e).stage, 'PACKAGE')
        self.assertIs(r.first, e)

    def test_effect_boundary_is_separate_from_unknown_actual_write(self):
        e = OSError('unknown'); r = diagnostic.Recorder(); r.enter_effect_boundary(); r.capture(e, 'INITIALIZE_CONFIGURE')
        d = diagnostic.result(e, self.positive(), CODES)['details']
        self.assertTrue(d['effect_boundary_entered'])
        self.assertIsNone(d['D_initialization_effect_attempted'])
        self.assertFalse(d['reservation_refunded'])
        self.assertFalse(d['same_claim_retry'])

    def test_cleanup_cannot_replace_recorded_first_error(self):
        fn = ast.parse('def f():\n    with custody():\n        stage.package(worker, task)\n').body[0]
        recorder = diagnostic.Recorder(); primary = ValueError('primary'); cleanup = OSError('cleanup')
        class Context:
            def __enter__(self): return self
            def __exit__(self, *args): raise cleanup
        def package(*args): raise primary
        env = {'custody': Context, 'stage': SimpleNamespace(package=package), 'worker': None, 'task': {},
            '_diagnostic_recorder': recorder}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[diagnostic.instrument(fn)], type_ignores=[])), '<inert>', 'exec'), env)
        with self.assertRaises(OSError): env['f']()
        self.assertIs(recorder.first, primary)
        self.assertEqual(diagnostic.valid(primary).stage, 'PACKAGE')

    def test_original_run_instrumentation_preserves_guard_tree(self):
        raw = (BASE / 'qf_d_finite_positive_operational_bootstrap_v6.py').read_bytes()
        original = next(n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name == '_run')
        instrumented = diagnostic.instrument(original)
        def calls(node):
            return [ast.dump(n, include_attributes=False) for n in ast.walk(node) if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name) and n.func.id == 'need']
        self.assertEqual(sorted(calls(original)), sorted(calls(instrumented)))
        compile(ast.fix_missing_locations(ast.Module(body=[instrumented], type_ignores=[])), '<unexecuted-original>', 'exec')

    def test_terminal_after_custody_is_not_selector(self):
        fn = ast.parse('def f():\n    params = {}\n    with custody():\n        pass\n    phase.pins()\n').body[0]
        r = diagnostic.Recorder(); e = ValueError('terminal')
        class Context:
            def __enter__(self): return self
            def __exit__(self, *args): return False
        def pins(): raise e
        env = {'custody': Context, 'phase': SimpleNamespace(pins=pins), '_diagnostic_recorder': r}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[diagnostic.instrument(fn)], type_ignores=[])), '<inert-terminal>', 'exec'), env)
        with self.assertRaises(ValueError): env['f']()
        self.assertEqual(diagnostic.valid(e).stage, 'TERMINAL')

    def test_config_snapshot_guard_and_nested_lock_stage(self):
        node = ast.parse("need(metadata['binding_keys_equal'], 'actual_unbound_original_config_required')").body[0]
        self.assertEqual(diagnostic.stage_for(node), 'CONFIG_SNAPSHOT')
        fn = ast.parse('def f():\n    with custody():\n        with missing.lock:\n            pass\n').body[0]
        r = diagnostic.Recorder()
        class Context:
            def __enter__(self): return self
            def __exit__(self, *args): return False
        env = {'custody': Context, 'missing': SimpleNamespace(), '_diagnostic_recorder': r}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[diagnostic.instrument(fn)], type_ignores=[])), '<inert-lock>', 'exec'), env)
        with self.assertRaises(AttributeError) as caught: env['f']()
        self.assertEqual(diagnostic.valid(caught.exception).stage, 'CUSTODY')

    def test_source_probe_does_not_reach_worker_or_initialize(self):
        calls = []; env = {'diagnostic': diagnostic, 'CONFIG_CODES': CODES}
        env['source_identity'] = lambda: calls.append('SOURCE') or 'a' * 64
        env['_entry_body'] = lambda recorder: calls.append('ASSEMBLY')
        env['held_result'] = lambda error: diagnostic.result(error, self.positive(), CODES)
        selected(NEW_RAW, {'diagnose_source'}, env)
        value = env['diagnose_source']()
        self.assertEqual(calls, ['SOURCE', 'ASSEMBLY'])
        self.assertEqual(value['status'], 'SOURCE_CHECKS_ONLY')
        self.assertFalse(value['D_initialization_effect_attempted'])

    def test_source_probe_failure_preserves_stage(self):
        def refused(): raise ValueError('D_positive_bootstrap:config_v2:reviewed_positive_or_original_config_source_changed')
        env = {'diagnostic': diagnostic, 'source_identity': refused,
            '_entry_body': lambda r: self.fail('assembly called'),
            'held_result': lambda e: diagnostic.result(e, self.positive(), CODES)}
        selected(NEW_RAW, {'diagnose_source'}, env)
        self.assertEqual(env['diagnose_source']()['details']['stage'], 'SOURCE_IDENTITY')

    def test_exact_worker_import_delta_and_replay_refusal(self):
        raw = ('class LocalWorker:\n    def execute_task(self, task):\n        import ' + delta.OLD + ' as d\n        return d.run(self, task)\n    def untouched(self):\n        return 1\n').encode()
        new = delta.assemble(raw, hashlib.sha256(raw).hexdigest())
        self.assertEqual(new.replace(delta.NEW.encode(), delta.OLD.encode()), raw)
        with self.assertRaises(ValueError): delta.assemble(new, hashlib.sha256(new).hexdigest())
        with self.assertRaises(ValueError): delta.assemble(raw, '0' * 64)

if __name__ == '__main__':
    unittest.main(verbosity=2)
