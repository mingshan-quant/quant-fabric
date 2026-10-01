"""Test only extracted read-only predicates, never import/execute consumer main."""
import ast
import io
import json
from pathlib import Path
import tempfile
import types
import unittest

import review_tests as base

OUT = Path(__file__).resolve().parent
SOURCE = OUT.parent / 'consume_verdict.py'


def proof_predicate():
    tree = ast.parse(SOURCE.read_bytes(), filename=str(SOURCE))
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
    start = next(i for i, n in enumerate(main.body) if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == 'execution' for t in n.targets))
    end = next(i for i, n in enumerate(main.body) if isinstance(n, ast.Assign)
               and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute)
               and n.value.func.attr == '_accepted')
    nodes = main.body[start:end]
    calls = [n for node in nodes for n in ast.walk(node) if isinstance(n, ast.Call)]
    allowed = {'require', 'checked_ref', 'get', 'values'}
    assert all((n.func.id if isinstance(n.func, ast.Name) else n.func.attr) in allowed for n in calls)
    fn = ast.FunctionDef(name='predicate_only',
        args=ast.arguments(posonlyargs=[], args=[ast.arg(arg=k) for k in ('proof', 'h', 'ROOT', 'PIN')],
                           kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=nodes, decorator_list=[])
    unit = ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[]))
    env = {'require': base.module('guard').require}
    exec(compile(unit, str(SOURCE) + ':read_only_predicates', 'exec'), env)
    return env['predicate_only']


class PredicateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=OUT, prefix='consumer-predicate-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.g = base.module('guard')
        self.h = types.SimpleNamespace(checked_ref=self.g.checked)
        self.pin = '8393ccf3eb537e4ded14371088e164dcf89bf6d1726278ca7fdadc0438898eaf'
        self.guard = proof_predicate()
        actual = {'execution': {'reason': 'timeout', 'native_exit_code': 124, 'raw_complete': False},
                  'binding': {'run_id': 'OLD55', 'authorization_ref': 'old-target'},
                  'provider': 'different-provider'}
        receipt = self.root / 'old-timeout-receipt.json'
        self.g.freeze(receipt, actual)
        self.proof = {'execution': {'reason': 'exited', 'raw_complete': True, 'native_exit_code': 0,
                                   'error': None, 'wrapper_signal': None},
                      'binding': {'task_id': 'CODEX-QUANT-ROOT-ASCENT-20260909',
                                  'run_id': 'successor11-remaining-facts-r3-qual',
                                  'authorization_ref': 'manifest-sha256:' + self.pin},
                      'files': {'receipt': self.g.reference(self.root, receipt)}}

    def check(self):
        self.guard(self.proof, self.h, self.root, self.pin)

    def test_hash_valid_old_timeout_receipt_passes_claimed_new_sdk0(self):
        self.check()
        actual = self.g.decode(self.g.checked(self.root, self.proof['files']['receipt']))
        self.assertEqual(actual['execution']['reason'], 'timeout')
        self.assertEqual(actual['binding']['run_id'], 'OLD55')

    def test_hash_valid_old_timeout_receipt_passes_claimed_new_sdk1(self):
        self.proof['execution']['native_exit_code'] = 1
        self.check()

    def test_missing_capture_manifest_execution_streams_not_required(self):
        self.assertEqual(set(self.proof['files']), {'receipt'})
        self.check()

    def test_provider_argv_and_session_are_not_bound(self):
        self.proof['binding'].update(source_id='wrong-source', attempt_id='wrong-attempt', run_key='wrong-key')
        self.proof.update(session_id='fabricated-session', argv_sha256='0' * 64, query_sha256='0' * 64)
        self.check()

    def test_timeout_claim_itself_refuses(self):
        self.proof['execution']['reason'] = 'timeout'
        with self.assertRaisesRegex(ValueError, 'actual_terminal_only_never_timeout'):
            self.check()

    def test_sdk2_claim_refuses(self):
        self.proof['execution']['native_exit_code'] = 2
        with self.assertRaisesRegex(ValueError, 'actual_terminal_only_never_timeout'):
            self.check()

    def test_bad_file_hash_refuses(self):
        self.proof['files']['receipt']['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'reference_hash'):
            self.check()


if __name__ == '__main__':
    inputs = {'consumer': SOURCE, 'adapter': OUT.parent.parent / 'qualification_adapter34.py',
              'v2': OUT.parent / 'scoped_review_v2.py'}
    before = {k: base.sha(p.read_bytes()) for k, p in inputs.items()}
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(PredicateTests))
    after = {k: base.sha(p.read_bytes()) for k, p in inputs.items()}
    evidence = {'scope': 'EXTRACTED_READ_ONLY_PREDICATES_NOT_CONSUMER_EXECUTION',
                'consumer_main_executed': False, 'adapter_executed': False, 'register_calls': 0,
                'sign_calls': 0, 'paid_calls': 0, 'hub_mutations': 0,
                'inputs_before': before, 'inputs_after': after, 'inputs_unchanged': before == after,
                'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
                'unittest_output': stream.getvalue()}
    with (OUT / 'consumer-predicate-evidence.json').open('x') as output:
        output.write(json.dumps(evidence, indent=2) + '\n')
    print(stream.getvalue(), end='')
    print(json.dumps({k: v for k, v in evidence.items() if k != 'unittest_output'}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
