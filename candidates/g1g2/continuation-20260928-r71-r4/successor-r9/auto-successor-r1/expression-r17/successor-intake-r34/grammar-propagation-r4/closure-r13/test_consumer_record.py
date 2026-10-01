"""Local transport/identity predicates, not HMAC or canonical acceptance."""
import ast
import copy
from pathlib import Path
import unittest
import consume_review_r13 as C


class NativeRecord(unittest.TestCase):
    def test_control_invocation_is_in_the_fence_recheck_chain(self):
        tree = ast.parse(Path(C.__file__).read_bytes())
        chain = next(n.value for n in ast.walk(tree) if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == 'chain' for t in n.targets))
        expressions = [ast.unparse(n) for n in chain.elts]
        self.assertIn("guard.reference(Q.ROOT, Q.intent(phase).parent / 'invocation.json')", expressions)

    def proof(self, code=1):
        return dict(native_success=code == 0, execution=dict(reason='exited',
            raw_complete=True, native_exit_code=code, error=None, wrapper_signal=None))

    def test_historical_refusal_text_does_not_decide_new_target(self):
        value = C.recorded_native(self.proof(),
            {'text': 'Historical H64 NOT_ACCEPTED_FOR_SIGNATURE; new target has separate decision.'})
        self.assertEqual(value, dict(native_exit_code=1, native_success=False))
        self.assertNotIn('acceptance', value)

    def test_incomplete_error_signal_and_unknown_exit_fail(self):
        for field, value in (('raw_complete', False), ('error', 'failed'),
                ('wrapper_signal', 'SIGTERM'), ('native_exit_code', 2)):
            proof = self.proof()
            proof['execution'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                C.recorded_native(proof, {'text': 'accepted'})
        with self.assertRaises(ValueError):
            C.recorded_native(self.proof(), None)

    def test_old_or_rejected_or_missing_actor_payload_is_not_current(self):
        target, debit = {'sha256': 'new'}, {'at': '2026-10-01T17:00:00+00:00'}
        signed = dict(reviewed_by='cloud-hub-01 / Hermes', manifest_sha256='new',
            decision='ACCEPTED_WITH_NOTES', reviewed_at='2026-10-01T17:01:00+00:00')
        C.check_current_actor(signed, target, debit)
        for field, value in (('manifest_sha256', 'old'), ('decision', 'REJECTED'),
                ('reviewed_by', 'Builder'), ('reviewed_at', '2026-10-01T16:59:00+00:00')):
            wrong = copy.deepcopy(signed)
            wrong[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                C.check_current_actor(wrong, target, debit)
        with self.assertRaises(ValueError):
            C.check_current_actor(None, target, debit)

    def test_original_authority_reader_is_before_predicate_and_consumption(self):
        tree = ast.parse(Path(C.__file__).read_bytes())
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        calls = sorted((n.lineno, ast.unparse(n.func)) for n in ast.walk(main) if isinstance(n, ast.Call))
        authority = next(line for line, name in calls if name == 'accepted_reader._accepted')
        predicate = next(line for line, name in calls if name == 'check_current_actor')
        freeze = min(line for line, name in calls if name == 'guard.freeze')
        self.assertLess(authority, predicate)
        self.assertLess(predicate, freeze)


if __name__ == '__main__':
    unittest.main()
