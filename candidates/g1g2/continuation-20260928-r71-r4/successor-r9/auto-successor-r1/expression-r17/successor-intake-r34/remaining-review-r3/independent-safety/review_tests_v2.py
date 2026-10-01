"""V2-only offline recheck; keep the original review/evidence untouched."""
import ast
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import py_compile
import subprocess
import types
import unittest
from unittest.mock import patch

import review_tests as base

OUT = Path(__file__).resolve().parent
V2 = OUT.parent / 'scoped_review_v2.py'
PREIMAGE_PIN = '19fb5f8a415e0bfa5a7516088b5032ce47396e319a75ddaae89b86f09ae603a8'


class V2Tests(base.ScopedTests):
    def setUp(self):
        super().setUp()
        old = self.s
        old.CONTROL.mkdir(mode=0o700)
        self.preimage_path = old.CONTROL / 'resource.json'
        self.preimage = base.sha(b'fixture v1 resource')
        self.g.freeze(self.preimage_path, {'fixture': 'prepared v1, zero paid intents'})
        self.preimage_bytes = self.preimage_path.read_bytes()
        self.preimage = base.sha(self.preimage_bytes)
        tree = ast.parse(V2.read_bytes(), filename=str(V2))
        tree.body = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom,
                     ast.FunctionDef, ast.ClassDef, ast.Assign))]

        class SyntheticPreimage(ast.NodeTransformer):
            def visit_Constant(inner, node):
                if node.value == PREIMAGE_PIN:
                    return ast.copy_location(ast.Constant(self.preimage), node)
                return node

        # Only the real preimage's digest literal is rebound to local fixture bytes.
        tree = ast.fix_missing_locations(SyntheticPreimage().visit(tree))
        self.s = types.ModuleType('offline_scoped_v2')
        self.s.__file__ = str(V2)
        exec(compile(tree, str(V2), 'exec', dont_inherit=True), self.s.__dict__)
        for key in ('ROOT', 'HERE', 'STATE', 'CONTROL', 'INTENT', 'PARENT_RESOURCE',
                    'PARENT_RESOURCE_PIN', 'REPORT', 'TARGET', 'TARGET_PIN'):
            setattr(self.s, key, getattr(old, key))
        self.s.PREPARED_V1 = self.preimage_path
        self.s.REVISION = self.s.CONTROL / 'resource-v2.json'
        self.s.__file__ = str(self.s.HERE / 'scoped_review_v2.py')
        self.g.freeze(Path(self.s.__file__), b'offline v2 runtime identity\n')
        self.s.runtime = lambda: (self.g, self.r, self.n, self.o)

    def assert_history_unchanged(self):
        super().assert_history_unchanged()
        self.assertEqual(self.preimage_path.read_bytes(), self.preimage_bytes)

    def test_confirm_source_pin_does_not_pin_executed_bytecode(self):
        p = self.root / 'cached_module.py'
        evil, safe = b"MARKER = 'cached'\n", b"MARKER = 'source'\n"
        self.assertEqual(len(evil), len(safe))
        p.write_bytes(evil)
        timestamp = p.stat().st_mtime
        py_compile.compile(str(p), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
        p.write_bytes(safe)
        os.utime(p, (timestamp, timestamp))
        self.assertEqual(self.s.load(p, base.sha(safe)).MARKER, 'source')
        with self.assertRaisesRegex(ValueError, 'module_identity'):
            self.s.load(p, base.sha(evil))

    def test_confirm_request_swap_restore_launches_unpinned_text(self):
        self.prepare()
        real_validate = self.s.validate
        real_args = self.n.inline_arguments
        args_calls = []

        def validate_then_swap():
            result = real_validate()
            (self.s.HERE / 'request.txt').write_bytes(b'UNPINNED SYNTHETIC REQUEST')
            return result

        def args_then_restore(*args):
            args_calls.append(args)
            result = real_args(*args)
            (self.s.HERE / 'request.txt').write_bytes(self.request)
            return result

        self.s.validate = validate_then_swap
        self.n.inline_arguments = args_then_restore
        with self.assertRaisesRegex(ValueError, 'reference_hash'):
            self.run_review()
        self.assertFalse(args_calls)
        self.assertFalse(self.calls)
        self.assertFalse(self.s.INTENT.exists())
        self.assert_history_unchanged()

    def test_confirm_old_quiet_ignores_active_qualification_wrapper(self):
        self.prepare()
        self.g.quiet = base.module('guard').quiet

        def active(args, **kwargs):
            self.assertEqual(args[0], 'systemctl')
            self.assertIn('qf-source-qualification*', args)
            return subprocess.CompletedProcess(args, 0,
                'qf-source-qualification.service loaded active running synthetic\n', '')

        with patch.object(subprocess, 'run', side_effect=active):
            with self.assertRaisesRegex(ValueError, 'parallel_execution'):
                self.run_review()
        self.assertFalse(self.s.INTENT.exists())
        self.assertFalse((self.s.HERE / 'native').exists())
        self.assert_history_unchanged()

    def test_queued_qualification_wrapper_also_blocks_before_debit(self):
        self.prepare()
        self.g.quiet = base.module('guard').quiet

        def queued(args, **kwargs):
            self.assertEqual(args[0], 'systemctl')
            if 'list-units' in args:
                self.assertIn('qf-source-qualification*', args)
                text = ''
            else:
                self.assertIn('list-jobs', args)
                text = '42 qf-source-qualification.service start waiting\n'
            return subprocess.CompletedProcess(args, 0, text, '')

        with patch.object(subprocess, 'run', side_effect=queued):
            with self.assertRaisesRegex(ValueError, 'parallel_queued_job'):
                self.run_review()
        self.assertFalse(self.s.INTENT.exists())
        self.assert_history_unchanged()

    def test_checked_request_snapshot_is_used_even_if_file_changes_after_read(self):
        self.prepare()
        actual_checked = self.g.checked
        actual_args = self.n.inline_arguments
        request_ref = self.g.decode(self.g.raw(self.s.REVISION))['request']
        reads = 0

        def checked_then_swap(root, ref):
            nonlocal reads
            data = actual_checked(root, ref)
            if ref == request_ref:
                reads += 1
                if reads == 2:  # validate reads it first; run snapshots it second.
                    (self.s.HERE / 'request.txt').write_bytes(b'UNPINNED AFTER SNAPSHOT')
            return data

        def args_then_restore(*args):
            result = actual_args(*args)
            (self.s.HERE / 'request.txt').write_bytes(self.request)
            return result

        self.g.checked = checked_then_swap
        self.n.inline_arguments = args_then_restore
        self.run_review()
        invocation = self.g.decode(self.g.raw(self.s.HERE / 'native/invocation.json'))
        self.assertEqual(invocation['request_sha256'], request_ref['sha256'])
        self.assertEqual((self.s.HERE / 'native/request.txt').read_bytes(), self.request)
        self.assertEqual(self.calls[0][self.calls[0].index('--query') + 1], self.request.decode())
        self.assert_history_unchanged()

    def test_strict_schema_rejects_extra_key_wrong_mission_and_false_flags(self):
        self.prepare()
        original = self.s.REVISION.read_bytes()
        changes = [dict(extra='forbidden'), dict(mission='WRONG'), dict(economic_allocation=True),
                   dict(old_attempt_preserved=False), dict(automatic_retry=True),
                   dict(registration=True), dict(schema_version='wrong')]
        for change in changes:
            with self.subTest(change=change):
                value = self.g.decode(original)
                value.update(change)
                self.s.REVISION.write_bytes(self.g.encoded(value))
                with self.assertRaisesRegex(ValueError, 'frozen_resource_runtime'):
                    self.s.validate()
        self.s.REVISION.write_bytes(original)
        self.assert_history_unchanged()

    def test_existing_v1_readback_conflicts_after_v2_resource_is_frozen(self):
        readback = self.s.HERE / 'resource-readback.json'
        self.g.freeze(readback, self.preimage_bytes)
        with self.assertRaisesRegex(ValueError, 'freeze_byte_conflict'):
            self.prepare()
        self.assertEqual(readback.read_bytes(), self.preimage_bytes)
        self.assertTrue(self.s.REVISION.is_file())
        self.s.validate()
        self.assertFalse(self.s.INTENT.exists())
        self.assertFalse(self.calls)
        self.assert_history_unchanged()


if __name__ == '__main__':
    inputs = dict(base.SOURCES, scoped_v2=V2, tests_v1=OUT / 'review_tests.py',
                  evidence_v1=OUT / 'evidence.json', report_v1=OUT / 'REVIEW.md',
                  tests_v2=Path(__file__).resolve())
    before = {k: base.sha(p.read_bytes()) for k, p in inputs.items()}
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(V2Tests)
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    after = {k: base.sha(p.read_bytes()) for k, p in inputs.items()}
    evidence = {'scope': 'V2_OFFLINE_SOFTWARE_RECHECK_NOT_HERMES_ACCEPTANCE',
                'inputs_before': before, 'inputs_after': after, 'inputs_unchanged': before == after,
                'tests_run': result.testsRun, 'corresponding_v1_cases': 16, 'additional_v2_cases': 4,
                'failures': len(result.failures), 'errors': len(result.errors),
                'paid_launches': 0, 'hub_mutations': 0, 'hermes_signatures': 0,
                'fixture_preimage': 'Only v1 preimage digest literal rebound to synthetic local resource bytes; no helper file edited',
                'authority_signature_and_capture_positives': 'SYNTHETIC_STUBS_NOT_LIVE_PROOF',
                'unittest_output': stream.getvalue()}
    with (OUT / 'evidence-v2.json').open('x') as output:
        output.write(json.dumps(evidence, indent=2) + '\n')
    print(stream.getvalue(), end='')
    print(json.dumps({k: v for k, v in evidence.items() if k != 'unittest_output'}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
