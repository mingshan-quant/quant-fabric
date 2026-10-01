"""Offline delta/shape/consumer tests; NOT full evidence authentication.

Execute the unchanged response-shape AST and return AST from each source.
No production imports, filesystem writes, network, or live evidence mutations.
"""
import ast
import copy
import hashlib
import io
import json
from pathlib import Path
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import verify_candidate as V

HERE = Path(__file__).resolve().parent
SNAPSHOT = V.SOURCE.parent
ORIGINAL = V.SOURCE.read_text()
CANDIDATE = (HERE / 'research_proposal_abstention.py').read_text()


def require(ok):
    if not ok:
        raise ValueError('shape_rejected')


def function(source):
    return next(n for n in ast.parse(source).body
                if isinstance(n, ast.FunctionDef) and n.name == '_classify')


def shape(source, model):
    body = function(source).body
    start = next(i for i, n in enumerate(body) if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == 'strings' for t in n.targets))
    end = next(i for i, n in enumerate(body) if isinstance(n, ast.Expr)
               and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name)
               and n.value.func.id == '_same' and ast.unparse(n.value.args[0]) == "a['parsed_response']")
    tree = ast.Module(body=body[start:end], type_ignores=[])
    try:
        exec(compile(tree, '<unaltered-response-shape>', 'exec'),
             {'model': model, '_require': require})
        return True
    except (ValueError, KeyError, TypeError):
        return False


def model(follow=None, abstain=True):
    result = {k: 'TEST_ONLY' for k in ('mechanism_class', 'hypothesis',
              'directional_bias', 'uncertainty', 'challenge_nonce', 'input_request_sha256')}
    result.update(evidence_used=[], falsifiers=[], data_limitations=['UNVERIFIED TEST CLAIM'],
                  abstain=abstain, non_fixture_guard=True,
                  freqtrade_followup=follow if follow is not None else {
                      'execution_contract': None, 'experiment_kind': 'MECHANISM', 'parent_lineage': None})
    return result


class IndependentReviewTests(unittest.TestCase):
    def test_main_21_checks_without_writes(self):
        writes = {}
        def capture(path, text, *args, **kwargs):
            writes[path.name] = text
            return len(text)
        with patch.object(Path, 'write_text', capture), redirect_stdout(io.StringIO()):
            V.main()
        self.assertEqual(set(writes), {'candidate.patch', 'research_proposal_abstention.py', 'verification.json'})
        for name, text in writes.items():
            self.assertEqual(text, (HERE / name).read_text())
        self.assertEqual(json.loads(writes['verification.json'])['tests'], 21)

    def test_exact_source_and_only_one_reversible_change(self):
        self.assertEqual(hashlib.sha256(V.SOURCE.read_bytes()).hexdigest(), V.PIN)
        self.assertEqual(V.build(V.SOURCE.read_bytes()), CANDIDATE)
        self.assertEqual(CANDIDATE.replace(V.NEW, V.OLD), ORIGINAL)

    def test_null_and_json_type_matrix(self):
        kinds = ['MECHANISM', 'REPLICATION', 'MECHANISM_IMPROVEMENT', 'IMPROVEMENT',
                 'mechanism', 'MECHANISM ', '', None, False, 0, [], {}]
        parents = [None, False, True, 0, 1, 1.0, [], {}, '', 'null', 'p1']
        for kind in kinds:
            for parent in parents:
                with self.subTest(kind=kind, parent=parent):
                    value = model({'execution_contract': None, 'experiment_kind': kind,
                                   'parent_lineage': parent})
                    old = isinstance(kind, str) and isinstance(parent, str)
                    new = old or (kind == 'MECHANISM' and parent is None)
                    self.assertEqual(shape(ORIGINAL, value), old)
                    self.assertEqual(shape(CANDIDATE, value), new)

    def test_other_fields_and_unknown_keys_cannot_use_null_exception(self):
        for key in ('fresh_reason', 'information_source', 'mechanism_relation', 'unknown'):
            for value in (None, False, True, 0, 1.0, [], {}):
                with self.subTest(key=key, value=value):
                    item = model()
                    item['freqtrade_followup'][key] = value
                    self.assertFalse(shape(CANDIDATE, item))
        item = model()
        item['freqtrade_followup']['unknown'] = 'otherwise-valid-string'
        self.assertFalse(shape(CANDIDATE, item))

    def test_positive_and_non_boolean_abstain_never_benefit(self):
        for flag in (False, None, 0, 1, 'true', 'false', [], {}):
            with self.subTest(flag=flag):
                self.assertFalse(shape(ORIGINAL, model(abstain=flag)))
                self.assertFalse(shape(CANDIDATE, model(abstain=flag)))

    def test_non_null_execution_contract_rejected(self):
        for value in ({}, [], '', 'null', False, 0, {'executable': True}):
            item = model()
            item['freqtrade_followup']['execution_contract'] = value
            self.assertFalse(shape(CANDIDATE, item))

    def test_preexisting_omitted_empty_named_parent_is_unchanged(self):
        for kind in ('MECHANISM', 'REPLICATION', 'MECHANISM_IMPROVEMENT', 'UNKNOWN'):
            for parent in ('OMIT', '', 'prior-id'):
                follow = {'execution_contract': None, 'experiment_kind': kind}
                if parent != 'OMIT':
                    follow['parent_lineage'] = parent
                self.assertTrue(shape(ORIGINAL, model(follow)))
                self.assertTrue(shape(CANDIDATE, model(follow)))

    def test_actual_return_preserves_v1_negative_authority_and_copies_reasons(self):
        returned = function(CANDIDATE).body[-1]
        self.assertIsInstance(returned, ast.Return)
        expression = compile(ast.Expression(returned.value), '<actual-return>', 'eval')
        reasons = ['UNVERIFIED TEST CLAIM']
        scope = dict(copy=copy, normalized={'reopen_if': reasons},
                     ev={'task_id': 'TEST', 'model_output_sha256': 'a' * 64},
                     completion={}, request_sha='b' * 64, prompt_sha='c' * 64, worker={})
        result = eval(expression, scope)
        self.assertEqual(result['contract'], 'verified_null_execution_abstention_v1')
        self.assertEqual(result['status'], 'HONEST_ABSTAIN')
        for key in ('economic_evidence', 'positive_admission', 'retry_authorized', 'refund_authorized'):
            self.assertIs(result[key], False)
        self.assertEqual(result['reason_authority'], 'UNVERIFIED_MODEL_PRIOR_NOT_SOURCE_AVAILABILITY_FACT')
        self.assertEqual(result['scope'], 'GOVERNANCE_ONLY;ORIGINAL_WORKER_FAILURE_RETAINED')
        self.assertIsNot(result['reopen_if'], reasons)
        tree = ast.parse((SNAPSHOT / 'research_development_material_reopen.py').read_text())
        check = next(n for n in ast.walk(tree) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Name) and n.func.id == 'require'
                     and len(n.args) == 2 and isinstance(n.args[1], ast.Constant)
                     and n.args[1].value == 'successor_authenticated_abstention')
        predicate = compile(ast.Expression(check.args[0]), '<original-exact-v1-consumer>', 'eval')
        effective = {'status': result['status'], 'planning_disposition': {'version': result['contract']}}
        self.assertTrue(eval(predicate, {'effective': effective}))
        effective['planning_disposition']['version'] = 'verified_null_execution_abstention_v2'
        self.assertFalse(eval(predicate, {'effective': effective}))


if __name__ == '__main__':
    unittest.main(verbosity=2)
