"""Complete-module global regression and Source/fixture boundaries; no Root IO."""
import builtins
import dis
import hashlib
import importlib.util
import json
from pathlib import Path
import runpy
import shutil
import tempfile
import types
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('R12_Source_contract', ROOT/'tools/validate_daemon_r12_source.py')
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)
LOADER = ROOT/'tests/source_fixtures/owned_v2/R12/hook/full_module_test_loader.Source.py'


def complete(path):
    return runpy.run_path(str(LOADER), run_name='explicit_import_fixtures')['load_complete'](path)


def unbound_globals(namespace):
    missing = set()
    def walk(code):
        for ins in dis.get_instructions(code):
            if ins.opname in {'LOAD_GLOBAL', 'LOAD_NAME'} and ins.argval not in namespace and not hasattr(builtins, ins.argval):
                missing.add(ins.argval)
        for value in code.co_consts:
            if isinstance(value, types.CodeType):
                walk(value)
    for value in namespace.values():
        if isinstance(value, types.FunctionType) and value.__globals__ is namespace:
            walk(value.__code__)
    return missing


class CompleteNamespace(unittest.TestCase):
    def test_actual_complete_module_imports_stdlib_re_and_all_function_globals_bound(self):
        ns = complete(ROOT/'runtime/hub/self_operating_daemon.py')
        import re
        self.assertIs(ns['re'], re)
        self.assertEqual(unbound_globals(ns), set())
        snapshot = dict(registered_epoch=0, publication=False, program_publication=False,
                        issued_epochs=[], consumer_hint='a'*64)
        action = ns['_r9_choose_action'](snapshot, {}, datetime(2026, 10, 21, 17, 55, tzinfo=timezone.utc))
        self.assertEqual((action['status'], action['phase']), ('DUE_ORIGINAL_ADVANCE', 'PREPARE'))

    def test_historical_full_module_missing_re_failure_is_reproduced_without_injection(self):
        ns = complete(ROOT/'tools/root_ops/original_daemon/historical/R11_hook_NameError.Source.py')
        self.assertNotIn('re', ns)
        self.assertIn('re', unbound_globals(ns))
        snapshot = dict(registered_epoch=0, publication=False, program_publication=False,
                        issued_epochs=[], consumer_hint='a'*64)
        with self.assertRaises(NameError) as err:
            ns['_r9_choose_action'](snapshot, {}, datetime(2026, 10, 21, 17, 10, tzinfo=timezone.utc))
        self.assertEqual(err.exception.name, 're')


class SourceBoundary(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='R12-source-only-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        value = json.loads((ROOT/V.FORWARD).read_bytes())
        for name in {V.FORWARD, *value['refs']}:
            target = self.root/name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/name, target)

    def repin(self, mutate):
        path = self.root/V.FORWARD
        value = json.loads(path.read_bytes())
        mutate(value)
        raw = json.dumps(value).encode()
        path.write_bytes(raw)
        return patch.object(V, 'FORWARD_SHA', hashlib.sha256(raw).hexdigest())

    def test_candidate_and_historical_failure_are_explicit(self):
        value = V.validate(self.root)
        self.assertFalse(value['runtime_GO'])
        self.assertIn('NAMEERROR', value['R11_disposition'])
        self.assertEqual(value['fixture_methods'], 37)

    def test_current_hook_byte_drift_refused(self):
        path = self.root/'runtime/hub/self_operating_daemon.py'
        path.write_bytes(path.read_bytes()+b'\n')
        with self.assertRaises(ValueError):
            V.validate(self.root)

    def test_history_cannot_be_relabeled_as_accepted_after_repin(self):
        with self.repin(lambda v: v['prior_R11_hook'].update(disposition='CURRENT_ACCEPTED')):
            with self.assertRaisesRegex(ValueError, 'HISTORICAL_FAILURE_NOT_HIDDEN'):
                V.validate(self.root)

    def test_source_push_cannot_become_runtime_adoption_after_repin(self):
        with self.repin(lambda v: v.update(runtime_adoption_proven=True)):
            with self.assertRaisesRegex(ValueError, 'SOURCE_NOT_RUNTIME'):
                V.validate(self.root)

    def test_undeclared_CI_test_change_is_rejected_after_member_repin(self):
        name = 'tests/test_daemon_R12_transport.py'
        target = self.root/name
        raw = target.read_bytes()+b'\n# undeclared change\n'
        target.write_bytes(raw)
        with self.repin(lambda v: v['refs'][name].update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())):
            with self.assertRaisesRegex(ValueError, 'NO_UNDECLARED_TEST_CHANGES'):
                V.validate(self.root)


if __name__ == '__main__':
    unittest.main()
