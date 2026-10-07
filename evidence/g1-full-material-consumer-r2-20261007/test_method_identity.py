"""Cross-version diagnostic AST fixtures only; no archive or dataframe run."""
import ast
import copy
from pathlib import Path
import unittest
from unittest.mock import patch

import consume_full_material as c

SOURCE=(c.HERE/'fixtures/rendered-strategy.py').read_text()
PY312_SHA='294b00fb1772d5cf869fff5b3fb3553f543f6af21b098d9b389e6f9b49a7ad93'


def methods(tree):
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef))
    return [n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in c.METHOD_NAMES]


def simulated311(tree):
    # Synthetic AST schema probe, not an actual Python3.11 execution claim.
    for n in ast.walk(tree):
        if isinstance(n,ast.FunctionDef):
            n._fields=tuple(f for f in n._fields if f!='type_params')
            if hasattr(n,'type_params'):del n.type_params
    return tree


class MethodIdentity(unittest.TestCase):
    def test_fixed_source_and_current_ast_pass(self):
        identity=c.method_identity(SOURCE)
        self.assertEqual(identity['semantic_ast_sha256'],c.METHOD_SEMANTIC_SHA)
        self.assertEqual(identity['rendered_source_sha256'],c.RENDERED_SHA)
        self.assertEqual(identity['ordered_methods'],list(c.METHOD_NAMES))
        expected=PY312_SHA if 'type_params' in ast.FunctionDef._fields else c.METHOD_SEMANTIC_SHA
        self.assertEqual(identity['interpreter_ast_sha256'],expected)

    def test_simulated311_and_empty312_are_same_semantic_identity(self):
        base=simulated311(ast.parse(SOURCE))
        with patch.object(c.ast,'parse',return_value=base):a=c.method_identity(SOURCE)
        enriched=copy.deepcopy(base)
        for n in ast.walk(enriched):
            if isinstance(n,ast.FunctionDef):
                n._fields=(*n._fields,'type_params');n.type_params=[]
        with patch.object(c.ast,'parse',return_value=enriched):b=c.method_identity(SOURCE)
        self.assertEqual(a['interpreter_ast_sha256'],c.METHOD_SEMANTIC_SHA)
        self.assertEqual(b['interpreter_ast_sha256'],PY312_SHA)
        self.assertEqual(a['semantic_ast_sha256'],b['semantic_ast_sha256'])

    def test_nonempty_and_malformed_type_parameters_rejected(self):
        for value in ([ast.Name(id='T',ctx=ast.Load())],None,()):
            tree=ast.parse(SOURCE);n=methods(tree)[0]
            if 'type_params' not in n._fields:n._fields=(*n._fields,'type_params')
            n.type_params=value
            with self.subTest(value=value),patch.object(c.ast,'parse',return_value=tree):
                with self.assertRaisesRegex(ValueError,'METHOD_TYPE_PARAMS_NOT_EMPTY'):c.method_identity(SOURCE)

    def test_formula_change_in_ast_fails_without_raw_source_shortcut(self):
        tree=ast.parse(SOURCE)
        n=next(n for n in ast.walk(methods(tree)[1]) if isinstance(n,ast.Constant) and type(n.value) is int)
        n.value+=1
        with patch.object(c.ast,'parse',return_value=tree):
            with self.assertRaisesRegex(ValueError,'ORIGINAL_SIX_METHODS_CHANGED'):c.method_identity(SOURCE)

    def test_new_ast_field_is_not_silently_normalized(self):
        tree=ast.parse(SOURCE);n=methods(tree)[0]
        n._fields=(*n._fields,'future_semantics');n.future_semantics='unrecognized'
        with patch.object(c.ast,'parse',return_value=tree):
            with self.assertRaisesRegex(ValueError,'ORIGINAL_SIX_METHODS_CHANGED'):c.method_identity(SOURCE)

    def test_source_formula_and_whitespace_drift_rejected(self):
        for altered in (SOURCE+'\n',SOURCE.replace('return dataframe','return dataframe.copy()',1)):
            self.assertNotEqual(altered,SOURCE)
            with self.assertRaisesRegex(ValueError,'ORIGINAL_RENDERED_SOURCE_CHANGED'):c.method_identity(altered)

    def test_missing_duplicate_or_reordered_methods_rejected(self):
        for mode in ('missing','duplicate','reordered'):
            tree=ast.parse(SOURCE);cls=next(n for n in tree.body if isinstance(n,ast.ClassDef));chosen=methods(tree)
            if mode=='missing':cls.body.remove(chosen[0])
            elif mode=='duplicate':cls.body.append(copy.deepcopy(chosen[0]))
            else:
                a,b=cls.body.index(chosen[0]),cls.body.index(chosen[1]);cls.body[a],cls.body[b]=cls.body[b],cls.body[a]
            with self.subTest(mode=mode),patch.object(c.ast,'parse',return_value=tree):
                with self.assertRaisesRegex(ValueError,'SIX_METHOD_ORDER_OR_CARDINALITY'):c.method_identity(SOURCE)

    def test_normalization_does_not_modify_parsed_or_executable_nodes(self):
        tree=ast.parse(SOURCE);before=ast.dump(tree,include_attributes=True)
        with patch.object(c.ast,'parse',return_value=tree):c.method_identity(SOURCE)
        self.assertEqual(ast.dump(tree,include_attributes=True),before)

    def test_exact_original_loading_interface_retains_runtime_ast_proof(self):
        hp=c.HERE/'reuse/preflight_material.py';helper=c.module(hp,c.pinned(hp,c.REUSE_PINS[hp.name]),'_identity_test_helper')
        cp=c.HERE/'reuse/consume_candidate.py';raw=c.pinned(cp,c.REUSE_PINS[cp.name])
        loaded,_=helper.selected_module('_identity_test_original_methods',cp,raw,{'generated_methods','evaluate'},
                                        {'ast':ast,'copy':copy,'sha':c.sha})
        contract=c.parse(c.pinned(c.HERE/'execution-contract.json',c.CONTRACT_SHA))
        obj,raw_pin=loaded.generated_methods(SOURCE,contract)
        self.assertEqual(raw_pin,c.method_identity(SOURCE)['interpreter_ast_sha256'])
        self.assertEqual(obj.DSL_CONTRACT,contract)
        self.assertTrue(all(callable(getattr(obj,n)) for n in c.METHOD_NAMES))
        # No dataframe evaluation, archive, model or financial execution here.


if __name__=='__main__':unittest.main(verbosity=2)
