"""Offline consumer predicates and negative CLI only; not actor acceptance."""
import ast
import copy
from datetime import datetime
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_retire_epoch_r14 import R, C, PRIOR, function
from unittest.mock import patch

class ConsumerBoundary(unittest.TestCase):
    def test_C1_full_readback_rejects_short_or_tampered_consumption(self):
        tree = function(Path(C.__file__), 'main')
        branch = next(node for node in tree.body if isinstance(node, ast.If)
            and isinstance(node.test, ast.Name) and node.test.id == 'verify_only')
        code = compile(ast.fix_missing_locations(ast.Module(
            body=[copy.deepcopy(branch.body[0])], type_ignores=[])),
            C.__file__ + ':post-authority-readback-only', 'exec')
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            event_raw = b'{"event_id":"unit_not_acceptance"}\n'
            actor = {'unit_actor': 'fixture_only'}
            receipt = dict(manifest={}, resource={}, registry_event_id='unit',
                actor_receipt={}, native_capture={}, consumer={})
            paths = [root / name for name in ('event.json', 'actor.json', 'consumption.json')]
            for path, body in zip(paths, (event_raw, R.encode(actor), R.encode(receipt))):
                path.write_bytes(body)
            from types import SimpleNamespace
            guard = SimpleNamespace(checked=lambda root, reference:
                R.checked_ref(root, reference), encoded=R.encode, raw=R.read)
            env = dict(require=C.require, guard=guard, ROOT=root,
                event_ref=R.ref(root, 'event.json'), actor_ref=R.ref(root, 'actor.json'),
                event_raw=event_raw, actor=actor, receipt=receipt, consumption=paths[2])
            exec(code, env)
            short = {key: receipt[key] for key in ('manifest', 'resource', 'registry_event_id')}
            for wrong in (short, dict(receipt, native_capture={'fake': True})):
                paths[2].write_bytes(R.encode(wrong))
                before = [path.read_bytes() for path in paths]
                with self.assertRaisesRegex(ValueError, 'complete_consumption_chain_readback'):
                    exec(code, env)
                self.assertEqual([path.read_bytes() for path in paths], before)

    def test_C4_bounded_stream_hash_rejects_atomic_path_swap(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            path = root / R.REVIEW / 'native/qualification/capture/unit/stdout.raw'
            path.parent.mkdir(parents=True)
            path.write_bytes(b'a' * 2200000)
            self.assertEqual(R.chain_reference(root, path.relative_to(root))['sha256'],
                R.digest(path.read_bytes()))
            replacement = path.with_name('replacement.raw')
            replacement.write_bytes(b'b' * 2200000)
            original_open = Path.open
            swapped = False
            class SwapDuringRead:
                def __init__(self, stream): self.stream = stream
                def __enter__(self): return self
                def __exit__(self, *args): return self.stream.__exit__(*args)
                def fileno(self): return self.stream.fileno()
                def read(self, size):
                    nonlocal swapped
                    data = self.stream.read(size)
                    if not swapped:
                        replacement.replace(path)
                        swapped = True
                    return data
            def intercept(current, *args, **kwargs):
                stream = original_open(current, *args, **kwargs)
                return SwapDuringRead(stream) if current == path else stream
            with patch.object(Path, 'open', intercept):
                with self.assertRaisesRegex(ValueError, 'native_stream_changed'):
                    R.chain_reference(root, path.relative_to(root))
            path.write_bytes(b'x' * 8388609)
            with self.assertRaisesRegex(ValueError, 'native_stream_bound'):
                R.chain_reference(root, path.relative_to(root))

    def test_native_must_exit_before_actor_read_and_any_consumption_write(self):
        tree = function(Path(C.__file__), 'main')
        calls = sorted((node.lineno, ast.unparse(node.func))
            for node in ast.walk(tree) if isinstance(node, ast.Call))
        capture = max(line for line, name in calls if name == 'runner.inline_capture')
        record = next(line for line, name in calls if name == 'recorded_native')
        authority = next(line for line, name in calls if name == 'accepted_reader._accepted')
        actor = next(line for line, name in calls if name == 'check_current_actor')
        write = min(line for line, name in calls if name == 'guard.freeze')
        self.assertLess(capture, record)
        self.assertLess(record, authority)
        self.assertLess(authority, actor)
        self.assertLess(actor, write)
        self.assertEqual(next(node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and ast.unparse(node.func) ==
                'accepted_reader._accepted').args[-1].id, 'target_path')
        branch = next(node for node in tree.body if isinstance(node, ast.If)
            and isinstance(node.test, ast.Name) and node.test.id == 'verify_only')
        self.assertFalse(any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in {'freeze', 'mkdir', 'write_bytes'}
            for statement in branch.body for node in ast.walk(statement)))
        source = ast.unparse(branch)
        for required in ("intent_path.parent / 'invocation.json'", '*historical_refs',
                         '*file_refs', '*proof[\'files\'].values()', '*snapshots',
                         "folder / 'request.txt'", "folder / 'outcome.json'"):
            self.assertIn(required, source)

    def test_incomplete_native_and_old_or_builder_signature_reject(self):
        proof = dict(native_success=True, execution=dict(reason='exited', raw_complete=True,
            native_exit_code=0, error=None, wrapper_signal=None))
        C.recorded_native(proof, {'text': 'old H65 unsigned; new decision separate'})
        for key, value in (('raw_complete', False), ('native_exit_code', True),
                           ('native_exit_code', 2), ('reason', 'timeout'),
                           ('error', 'failed'), ('wrapper_signal', 'SIGTERM')):
            wrong = copy.deepcopy(proof)
            wrong['execution'][key] = value
            with self.assertRaises(ValueError):
                C.recorded_native(wrong, {'text': 'accepted'})
        debit = {'at': '2026-01-01T00:00:00+00:00'}
        signature = dict(reviewed_by='cloud-hub-01 / Hermes', manifest_sha256='new',
            decision='ACCEPTED_WITH_NOTES', reviewed_at='2026-01-01T01:00:00+00:00')
        C.check_current_actor(signature, {'sha256': 'new'}, debit)
        for key, value in (('manifest_sha256', 'old65'), ('reviewed_by', 'Builder'),
                           ('decision', 'REJECTED'), ('reviewed_at', '2025-12-31T00:00:00+00:00')):
            with self.assertRaises(ValueError):
                C.check_current_actor(dict(signature, **{key: value}), {'sha256': 'new'}, debit)

    def test_real_verify_cli_refuses_non_hub_without_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            isolated = root / 'consumer.py'
            original = Path(C.__file__).read_bytes()
            isolated.write_bytes(original)
            result = subprocess.run([sys.executable, '-B', str(isolated), '--phase',
                'qualification', '--verify-only'], capture_output=True, cwd=root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'actual_Hub_namespace', result.stderr)
            self.assertEqual(list(root.iterdir()), [isolated])
            self.assertEqual(isolated.read_bytes(), original)

    def test_scope_limits_pins_and_original_mutation_fences_unchanged(self):
        self.assertEqual(R.REVIEW_LIMITS, dict(historical_debits=65, additional_calls=1,
            global_total=66, parallel=1, paid_retries=0, max_turns=32, run_seconds=240, timeout=270))
        self.assertEqual(R.SCHEMA, 'receiver_terminal_r14_v1')
        self.assertEqual(R.review_purpose(), dict(run_id='closure-r14-phase-legal-review',
            target_path=str(R.REVIEW / 'qualification/manifest.json'), request_path=str(R.REVIEW / 'request.txt')))
        self.assertEqual(R.REVIEW_RESOURCE, R.STATE / 'scoped-reviews-closure-r14/resource-v2.json')
        for key in ('EVENT', 'CONTROL', 'ACTIVE', 'LIVE', 'AFTER_REGISTRY', 'UNKNOWN',
                    'HELPER', 'HELPER_SHA', 'BASELINE', 'BASELINE_SHA', 'LOCKS'):
            self.assertEqual(getattr(R, key), getattr(PRIOR, key))
        for name in ('fences', 'atomic_exact', 'append_exact', 'phase_write',
                     'restore_config_only', 'fenced_baseline', 'wrapper_quiet'):
            self.assertEqual(ast.dump(function(Path(R.__file__), name)),
                ast.dump(function(Path(PRIOR.__file__), name)), name)
        scope = ast.unparse(function(Path(R.__file__), 'exact_scope'))
        self.assertIn("scope['native_intents'] == 63", scope)
        self.assertIn("scope['max_events'] == 4", scope)
        self.assertIn("'receiver_terminal_r14'", scope)
        self.assertIn("'historical_qualification'", scope)
        self.assertIn("scope['database_restore'] is False", scope)



if __name__ == '__main__':
    unittest.main(verbosity=2)
