"""Resolve both Hermes module layouts without sending or hiding import failures."""
import ast
import contextlib
import copy
import importlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('sender_compat_build', ROOT/'tools/r55_current_report_assemble.py')
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)
SENDER = B.SENDER.read_bytes()
MODULES = ('cron', 'gateway', 'hermes_cli', 'tools')
SYMBOLS = """def _platform_max_length(platform):
    raise AssertionError('No platform calls in import checks')
async def _send_to_platform(platform, config, chat, message, **kwargs):
    raise AssertionError('No delivery calls in import checks')
async def _send_chunks(chunks, send_one):
    raise AssertionError('No delivery calls in import checks')
"""


@contextlib.contextmanager
def sdk_layout(*, old=None, new=None):
    """Real Python package imports at the SDK boundary; transports never run."""
    saved = {name: module for name, module in sys.modules.items()
             if name.split('.')[0] in MODULES}
    for name in saved:
        del sys.modules[name]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        files = {
            'cron/scheduler_delivery.py': 'def _resolve_delivery_targets(job): raise AssertionError("No routing")\n',
            'gateway/platforms/base.py': 'class BasePlatformAdapter:\n    def extract_media(body): raise AssertionError("No media")\n',
            'gateway/config.py': 'class Platform: pass\n',
            'hermes_cli/send_cmd.py': 'def cmd_send(args): raise AssertionError("No sends")\n',
            'tools/__init__.py': '',
        }
        if old is not None:
            files['tools/send_message_tool.py'] = old
        if new is not None:
            files['gateway/outbound/send.py'] = new
        for name, body in files.items():
            path = root/name
            path.parent.mkdir(parents=True, exist_ok=True)
            for parent in path.parents:
                if parent == root:
                    break
                (parent/'__init__.py').touch()
            path.write_text(body)
        sys.path.insert(0, str(root))
        importlib.invalidate_caches()
        try:
            yield
        finally:
            sys.path.remove(str(root))
            for name in list(sys.modules):
                if name.split('.')[0] in MODULES:
                    del sys.modules[name]
            sys.modules.update(saved)
            importlib.invalidate_caches()


def namespace(source=SENDER):
    result = {'_native_phase': lambda *args: contextlib.nullcontext()}
    exec(compile(source, '<report-sender>', 'exec'), result)
    return result


def test_capture_separates_original_runtime_predicates_and_never_reaches_sdk_on_mismatch():
    from types import SimpleNamespace

    old = b"""
_REPORT_NATIVE_PREDICATES = {
    'INTERPRETER': frozenset({'INTERPRETER_BOUND','REPORT_RUNTIME_BINDING','INTERPRETER_PIN_DRIFT',
        'LEGACY_OTHER'}),
}
def dependencies(root):
    binding = {'python': '/pinned/python', 'hermes_home': '/pinned/home'}
    _native_need(Path(root).resolve() == Path('/opt/quant-fabric')
        and Path(sys.executable).resolve() == Path(binding['python']).resolve()
        and os.environ.get('HERMES_HOME') == binding['hermes_home'],
        'INTERPRETER', 'REPORT_RUNTIME_BINDING')
    return 'SDK_BOUNDARY'
"""
    current = B.compose_service_sender_binding_diagnostics(old)

    def evaluate(body, root='/opt/quant-fabric', python='/pinned/python', home='/pinned/home'):
        ns = dict(Path=Path, sys=SimpleNamespace(executable=python),
                  os=SimpleNamespace(environ={'HERMES_HOME': home}))

        def need(condition, stage, predicate):
            assert predicate in ns['_REPORT_NATIVE_PREDICATES'][stage]
            if not condition:
                raise ValueError(predicate)

        ns['_native_need'] = need
        exec(compile(body, '<isolated-runtime-predicates>', 'exec'), ns)
        try:
            return ns['dependencies'](root)
        except ValueError as exc:
            return str(exc)

    assert evaluate(old) == evaluate(current) == 'SDK_BOUNDARY'
    for kwargs, reason in (
        ({'root': '/wrong/root'}, 'REPORT_ROOT_BINDING'),
        ({'python': '/wrong/python'}, 'REPORT_EXECUTABLE_BINDING'),
        ({'home': None}, 'REPORT_HERMES_HOME_BINDING'),
    ):
        assert evaluate(old, **kwargs) == 'REPORT_RUNTIME_BINDING'
        assert evaluate(current, **kwargs) == reason

    with unittest.TestCase().assertRaisesRegex(ValueError, 'EXACT_SERVICE_SENDER_RUNTIME_GUARD'):
        B.compose_service_sender_binding_diagnostics(old + old)


def closure_fixture():
    prefix = b'_REPORT_NATIVE_BINDING = {"sdk_root":"/pinned/sdk", "python":"/pinned/python", "job_id":"same"}\n'
    before = b'def _native_sender_symbols(binding, bodies=None):\n    raise AssertionError("old SDK selector")\n'
    suffix = b'\ndef keep_job_and_receipt(): return "UNCHANGED"\n'
    child_tail = (b"\ndef _native_report_child_impl():\n"
                  b"    symbols = _native_sender_symbols({})\n"
                  b"    import tools.send_message_tool as tool\n"
                  b"    return tool._send_chunks\n")
    suffix += child_tail
    captured = {name: ('# untouched '+name+'\n').encode() for name in (
        'operating_report.py', 'reporting_dimensions.py', 'reporting_evidence.py',
        'reporting_front.py', 'reporting_snapshot.py')}
    captured['operating_report.py'] = prefix+before+suffix
    node = next(n for n in ast.parse(SENDER).body
                if isinstance(n, ast.FunctionDef) and n.name == '_native_sender_symbols')
    expected = prefix + b''.join(SENDER.splitlines(keepends=True)[node.lineno-1:node.end_lineno]) + suffix.replace(
        b'import tools.send_message_tool as tool', b"tool = symbols['sender_module']")
    pins = {name: {'size_bytes':len(raw), 'sha256':B.pin(raw)['sha256']} for name, raw in captured.items()}
    original = {'old':copy.deepcopy(pins), 'new':copy.deepcopy(pins)}
    original_id = B.pin(B.encoded(original))['sha256']
    tail = '\ndef unchanged_entry(): return "same"\n'
    shim = ('_SPEC_ID = '+repr(original_id)+'\n_SPEC = '+repr(original)+'\n'+tail).encode()
    updated = copy.deepcopy(original)
    updated['new']['operating_report.py'] = {'size_bytes':len(expected), 'sha256':B.pin(expected)['sha256']}
    spec_raw = B.encoded(updated)
    new_id = B.pin(spec_raw)['sha256']
    entry = ('_SPEC_ID = '+repr(new_id)+'\n_SPEC = '+repr(updated)+'\n'+tail).encode()
    active = B.encoded({'generation':'new', 'schema':'quant-fabric/report-closure-pointer/1', 'spec_id':new_id})
    manifest = {
        'external_dependency_state':'SYNTHETIC_IMPORT_REGRESSION_NOT_FIELD',
        'external_five':{name:B.pin(raw) for name, raw in captured.items()},
        'external_entry_shim':B.pin(shim), 'external_spec_id':original_id,
        'git_inputs':{'addon':{'pin':B.pin(B.ADDON.read_bytes())},
                      'sender':{'path':B.SENDER.relative_to(ROOT).as_posix(), 'pin':B.pin(SENDER)}},
        'source_update':'service_sender_import_v1',
        'outputs':{key:B.pin(raw) for key, raw in (
            ('operating_report',expected), ('snapshot',captured['reporting_snapshot.py']),
            ('spec',spec_raw), ('entry',entry), ('active',active))},
    }
    return captured, shim, manifest, expected


class ChildExecutableEvidence(unittest.TestCase):
    def setUp(self):
        class NativeFailure(ValueError):
            def __init__(self, stage, predicate):
                self.stage = stage
                self.predicate = predicate

        def project(exc, stage):
            return {'stage': getattr(exc, 'stage', stage), 'predicate': getattr(exc, 'predicate', 'UNMAPPED')}

        self.ns = {'Path': Path, 'ReportNativeFailure': NativeFailure, '_native_failure': project}
        exec(compile(B.CHILD_IDENTITY.read_bytes(), str(B.CHILD_IDENTITY), 'exec'), self.ns)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.target = self.directory/'pinned'
        self.target.touch()

    def test_rejected_names_distinguish_file_identities_without_changing_admission(self):
        hardlink, symlink = self.directory/'alias', self.directory/'link'
        os.link(self.target, hardlink)
        symlink.symlink_to(self.target)
        different, missing = self.directory/'foreign', self.directory/'missing'
        different.touch()
        original_stat = os.stat

        def stat(path, *args, **kwargs):
            return original_stat(self.target if str(path) == '/proc/self/exe' else path, *args, **kwargs)

        guard = self.ns['_report_require_executable']
        project = self.ns['_report_child_first_failure']
        with patch('os.stat', side_effect=stat):
            for reported, expected in ((hardlink, 'SAME_FILE'), (different, 'DIFFERENT_FILE'),
                                       (missing, 'MISSING'), ('', 'UNSET')):
                with self.subTest(expected=expected):
                    with self.assertRaises(self.ns['ReportNativeFailure']) as caught:
                        guard(str(self.target), str(reported))
                    self.assertEqual(caught.exception.predicate, 'REPORT_EXECUTABLE_BINDING')
                    failure = project(caught.exception)
                    self.assertEqual(failure['executable_identity'],
                                     {'configured': 'PRESENT', 'reported': expected, 'kernel': 'SAME_FILE'})
                    self.assertTrue(self.ns['_report_valid_executable_identity'](failure))
                    self.assertNotIn(str(self.directory), json.dumps(failure))
            with patch.dict(self.ns, _report_executable_identity=lambda *_: self.fail('unexpected diagnostic read')):
                for admitted in (self.target, symlink):
                    self.assertIsNone(guard(str(self.target), str(admitted)))
                self.assertNotIn('executable_identity', project(ValueError('other error')))

    def test_unavailable_operands_are_distinct_and_untrusted_diagnostics_are_bounded(self):
        original_stat = os.stat

        def stat(path, *args, **kwargs):
            if str(path) == '/proc/self/exe':
                raise PermissionError
            return original_stat(path, *args, **kwargs)
        with patch('os.stat', side_effect=stat):
            with self.assertRaises(self.ns['ReportNativeFailure']) as caught:
                self.ns['_report_require_executable'](str(self.directory/'vanished'), str(self.target))
            failure = self.ns['_report_child_first_failure'](caught.exception)
        valid = self.ns['_report_valid_executable_identity']
        evidence = failure['executable_identity']
        self.assertEqual(evidence, {'configured': 'MISSING', 'reported': 'PRESENT', 'kernel': 'UNAVAILABLE'})
        self.assertTrue(valid(failure))
        self.assertTrue(valid({'stage': 'INTERPRETER', 'predicate': 'REPORT_EXECUTABLE_BINDING'}))
        for invalid in (None, dict(evidence, kernel='SAME_FILE'), dict(evidence, unexpected='sensitive'),
                        dict(evidence, reported='/unexpected/raw/path'), dict(evidence, configured=False)):
            self.assertFalse(valid(dict(failure, executable_identity=invalid)))
        for field, value in [('stage', 'SDK_IMPORT'), ('predicate', 'REPORT_ROOT_BINDING'),
                             ('native_send_attempted', True)]:
            self.assertFalse(valid(dict(failure, **{field: value})))


class SenderImportCompatibility(unittest.TestCase):
    def test_existing_sender_retains_same_function_objects(self):
        with sdk_layout(old=SYMBOLS, new='raise AssertionError("Must not switch an existing module")\n'):
            resolved = namespace()['_native_sender_symbols']({})
            module = importlib.import_module('tools.send_message_tool')
            for name in ('_platform_max_length', '_send_to_platform', '_send_chunks'):
                self.assertIs(resolved[name], getattr(module, name))

    def test_moved_sender_module_is_resolved_by_real_import(self):
        with sdk_layout(new=SYMBOLS):
            with self.assertRaises(ModuleNotFoundError) as failure:
                importlib.import_module('tools.send_message_tool')
            self.assertEqual(failure.exception.name, 'tools.send_message_tool')
            resolved = namespace()['_native_sender_symbols']({})
            module = importlib.import_module('gateway.outbound.send')
            for name in ('_platform_max_length', '_send_to_platform', '_send_chunks'):
                self.assertIs(resolved[name], getattr(module, name))

    def test_existing_sender_missing_dependency_does_not_fall_back(self):
        with sdk_layout(old='import qf_missing_sender_dependency\n',
                        new='raise AssertionError("Hidden dependency failure")\n'):
            with self.assertRaises(ModuleNotFoundError) as failure:
                namespace()['_native_sender_symbols']({})
            self.assertEqual(failure.exception.name, 'qf_missing_sender_dependency')

    def test_existing_sender_self_named_initialization_failure_does_not_fall_back(self):
        old = 'raise ModuleNotFoundError("sender initialization failed", name="tools.send_message_tool")\n'
        with sdk_layout(old=old, new='raise AssertionError("Hidden initialization failure")\n'):
            self.assertIsNotNone(importlib.util.find_spec('tools.send_message_tool'))
            with self.assertRaisesRegex(ModuleNotFoundError, 'sender initialization failed') as failure:
                namespace()['_native_sender_symbols']({})
            self.assertEqual(failure.exception.name, 'tools.send_message_tool')

    def test_other_import_error_and_missing_symbol_do_not_fall_back(self):
        for old, error in (('raise ImportError("bad extension")\n', ImportError), ('# missing exports\n', AttributeError)):
            with self.subTest(error=error), sdk_layout(old=old, new='raise AssertionError("Hidden SDK defect")\n'):
                with self.assertRaises(error):
                    namespace()['_native_sender_symbols']({})

    def test_new_sender_missing_dependency_remains_an_import_failure(self):
        with sdk_layout(new='import qf_missing_new_dependency\n'):
            with self.assertRaises(ModuleNotFoundError) as failure:
                namespace()['_native_sender_symbols']({})
            self.assertEqual(failure.exception.name, 'qf_missing_new_dependency')

    def test_generator_rebuilds_complete_closure_and_imports_the_built_consumer(self):
        captured, shim, manifest, expected = closure_fixture()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            inputs = root/'captured'
            inputs.mkdir()
            for name, raw in captured.items():
                (inputs/name).write_bytes(raw)
            entry = root/'entry.py'
            entry.write_bytes(shim)
            recipe = root/'recipe.json'
            recipe.write_bytes(B.encoded(manifest))
            out = root/'built'
            with patch.object(B, 'MANIFEST', recipe):
                receipt = B.main(['--captured', str(inputs), '--entry-shim', str(entry), '--out', str(out)])
            built = (out/'generations/new/operating_report.py').read_bytes()
            self.assertEqual(built, expected)
            for name, raw in captured.items():
                self.assertEqual((out/'generations/old'/name).read_bytes(), raw)
                if name != 'operating_report.py':
                    self.assertEqual((out/'generations/new'/name).read_bytes(), raw)
            self.assertEqual(receipt['Root_service_or_sender_calls'], 0)
            self.assertTrue(receipt['sender_import_changed'])
            self.assertEqual(receipt['field_adoption_or_natural_daily'], 'NOT_CLAIMED')
            for options, module_name in (
                ({'old': SYMBOLS}, 'tools.send_message_tool'),
                ({'new': SYMBOLS}, 'gateway.outbound.send'),
            ):
                with self.subTest(module=module_name), sdk_layout(**options):
                    ns = namespace(built)
                    self.assertEqual(ns['keep_job_and_receipt'](), 'UNCHANGED')
                    self.assertEqual(ns['_REPORT_NATIVE_BINDING']['sdk_root'], '/pinned/sdk')
                    resolved = ns['_native_sender_symbols']({})
                    module = importlib.import_module(module_name)
                    self.assertIs(resolved['sender_module'], module)
                    self.assertIs(resolved['_send_chunks'], module._send_chunks)
                    self.assertIs(ns['_native_report_child_impl'](), module._send_chunks)

    def test_generator_refuses_ambiguous_function_signature_and_stale_source(self):
        captured, shim, manifest, _ = closure_fixture()
        current = captured['operating_report.py']
        for bad, reason in ((current+current, 'EXACT_SERVICE_SENDER_SYMBOLS'),
                            (current.replace(b'binding, bodies=None', b'changed'), 'SERVICE_SENDER_SYMBOL_SIGNATURE'),
                            (current.replace(b'tools.send_message_tool as tool', b'sys as tool'),
                             'EXACT_SERVICE_SENDER_CHILD_IMPORT')):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                B.compose_service_sender_import(bad, SENDER)
        with self.assertRaisesRegex(ValueError, 'SENDER_SOURCE_PIN'):
            B.build(captured, B.ADDON.read_bytes(), shim, manifest, sender=SENDER+b'\n')
        manifest['outputs']['operating_report']['sha256'] = '0'*64
        with self.assertRaisesRegex(ValueError, 'FIXED_OPERATING_OUTPUT_PIN'):
            B.build(captured, B.ADDON.read_bytes(), shim, manifest, sender=SENDER)

    def test_sdk_only_rebind_preserves_job_and_actual_interpreter(self):
        old = SENDER.replace(b'hermes-v0.23.5-managed', b'hermes-v0.23.1-managed')
        self.assertEqual(B.compose_service_sender(old, SENDER, sdk_only=True), SENDER)
        changed_python = SENDER.replace(b'/bin/python3.14', b'/bin/python3.13')
        changed_job = SENDER.replace(b'fa3182fe5911', b'another-job')
        for changed in (changed_python, changed_job):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, 'SERVICE_SENDER_RUNTIME_ONLY'):
                B.compose_service_sender(old, changed, sdk_only=True)


if __name__ == '__main__':
    unittest.main()
