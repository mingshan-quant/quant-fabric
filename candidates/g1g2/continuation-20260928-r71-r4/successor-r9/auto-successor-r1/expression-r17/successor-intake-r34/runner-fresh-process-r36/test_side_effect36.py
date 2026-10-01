"""Bounded evidence for the missing exact-query link; no recovery authority."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
R4 = HERE.parents[4]
CAPTURE = R4 / 'native-run/native_run.py'
REGISTRY = R4 / 'successor-r9/hub-versioned-source/snapshot/10_scripts/canonical_delivery_registry.py'


class SideEffectBoundaryTests(unittest.TestCase):
    def test_real_capture_query_change_restore_is_not_in_stdin_hash(self):
        with tempfile.TemporaryDirectory(prefix='query-binding-', dir=HERE) as scratch:
            root = Path(scratch).resolve()
            query = root / 'request.txt'
            query.write_bytes(b'exact-query-A')
            before = query.read_bytes()
            code = """import json, sys
from pathlib import Path
p = Path(sys.argv[sys.argv.index('--query-file') + 1])
p.write_bytes(b'different-query-B')
actually_read = p.read_bytes()
p.write_bytes(b'exact-query-A')
print(json.dumps(dict(type='result', session_id='synthetic-query-read',
                     exit_code=1, text=actually_read.decode())), flush=True)
sys.exit(1)
"""
            command = [sys.executable, '-B', '-c', code, '--query-file', str(query)]
            args = [sys.executable, '-B', str(CAPTURE), 'run',
                    '--state-dir', str(root / 'capture'), '--task-id', 'synthetic-mission',
                    '--source-id', 'synthetic-acceptor', '--run-id', 'synthetic-exact-query',
                    '--attempt-id', 'synthetic-charged-once', '--authorization-ref', 'synthetic-manifest',
                    '--timeout', '5', '--grace', '0.1', '--', *command]
            result = subprocess.run(args, input=b'', capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 1, result.stderr.decode())
            receipts = list((root / 'capture').glob('*/*/receipt.json'))
            self.assertEqual(len(receipts), 1)
            receipt = json.loads(receipts[0].read_bytes())
            manifest = json.loads((receipts[0].parent / 'manifest.json').read_bytes())
            self.assertEqual(manifest['input']['bytes'], 0)
            self.assertEqual(manifest['input']['sha256'], hashlib.sha256(b'').hexdigest())
            encoded = (json.dumps(command, sort_keys=True, separators=(',', ':'),
                                  ensure_ascii=True, allow_nan=False) + '\n').encode()
            self.assertEqual(manifest['input']['argv_sha256'], hashlib.sha256(encoded).hexdigest())
            self.assertEqual(query.read_bytes(), before)
            self.assertEqual(receipt['execution']['native_exit_code'], 1)
            self.assertEqual(receipt['execution']['origin'], 'observed_process')
            self.assertTrue(receipt['execution']['raw_complete'])
            raw = (receipts[0].parent / 'stdout.raw').read_bytes()
            self.assertIn(b'different-query-B', raw)
            # Honest actual-process capture is complete, but the before/after
            # query equality and argv hash cannot prove which query was read.
            self.assertNotEqual(manifest['input']['sha256'], hashlib.sha256(before).hexdigest())
            self.assertNotIn('query', manifest)
            self.assertNotIn('query_sha256', manifest['input'])
            print(json.dumps(dict(schema='query_read_binding_counterexample_v1',
                scope='SYNTHETIC_COMMAND_ACTUAL_CAPTURE_NOT_LIVE_ACCEPTANCE',
                capture_source_sha256=hashlib.sha256(CAPTURE.read_bytes()).hexdigest(),
                request_before_sha256=hashlib.sha256(before).hexdigest(),
                request_after_sha256=hashlib.sha256(query.read_bytes()).hexdigest(),
                actually_read_sha256=hashlib.sha256(b'different-query-B').hexdigest(),
                input=manifest['input'], execution=receipt['execution'],
                receipt_sha256=hashlib.sha256(receipts[0].read_bytes()).hexdigest(),
                raw_stdout_sha256=hashlib.sha256(raw).hexdigest(),
                recovery_enabled=False), sort_keys=True), flush=True)

    def test_original_capture_input_is_bounded_stdin_not_query_read(self):
        tree = ast.parse(CAPTURE.read_bytes())
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        names = [n.func.id for n in ast.walk(main)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        self.assertIn('bounded_stdin', names)
        self.assertNotIn('bounded_query', names)
        self.assertNotIn('--query-file', CAPTURE.read_text())

    def test_original_signature_schema_does_not_authenticate_query_or_run(self):
        tree = ast.parse(REGISTRY.read_bytes())
        assignments = {target.id: node.value for node in tree.body if isinstance(node, ast.Assign)
                       for target in node.targets if isinstance(target, ast.Name)}
        def literal_fields(node):
            if isinstance(node, ast.Call):
                self.assertIsInstance(node.func, ast.Name)
                self.assertEqual(node.func.id, 'frozenset')
                node = node.args[0]
            return set(ast.literal_eval(node))
        fields = literal_fields(assignments['ACCEPTANCE_REQUIRED_FIELDS'])
        optional = literal_fields(assignments['ACCEPTANCE_OPTIONAL_FIELDS'])
        self.assertIn('manifest_sha256', fields)
        self.assertIn('active_root_sha256', fields)
        self.assertIn('signature', fields)
        self.assertTrue({'query_sha256', 'request_sha256', 'authorization_ref', 'run_id',
                         'attempt_id', 'charged_intent', 'session_id'}.isdisjoint(fields | optional))
        # Adding such fields to a Builder receipt cannot extend the real HMAC
        # signing payload/contract or turn an unsigned assertion into authority.

    def test_r36_gate_and_original_native_failure_semantics_are_not_weakened(self):
        original = ast.parse((HERE / 'research_settlement_runner_r1.readonly.py').read_bytes())
        candidate = ast.parse((HERE / 'research_settlement_runner_r36.py').read_bytes())
        def function(tree, name):
            return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
        self.assertEqual(ast.dump(function(original, 'native'), include_attributes=False),
                         ast.dump(function(candidate, 'native'), include_attributes=False))
        self.assertIn('330', ast.unparse(function(candidate, 'native')))
        source = ast.unparse(function(candidate, 'finish_registration'))
        self.assertIn('receiving_acceptor_request_exact', source)
        self.assertIn('recover_selected_native', source)
        selected = ast.unparse(function(candidate, 'recover_selected_native'))
        self.assertIn('recover_native', selected)
        self.assertIn('validate_side_effect_recovery', source)
        # Legacy native remains unchanged; typed recovery never relabels SDK1.
        recovery = ast.unparse(function(candidate, 'validate_side_effect_recovery'))
        self.assertIn('SIDE_EFFECT_RECOVERY_NOT_NATIVE_SUCCESS', recovery)
        self.assertIn('actual_sdk_exit_code', recovery)


if __name__ == '__main__':
    unittest.main(verbosity=2)
