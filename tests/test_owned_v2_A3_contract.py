"""Finite A3 Source mapping and actual pure900 guard; no production imports."""
import ast
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('source_contract', ROOT/'tools/validate_worker_source_candidate.py')
V = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(V)


class A3Source(unittest.TestCase):
    def rejected(self, change):
        original = V.checked
        value = json.loads(original(ROOT, V.A3_FORWARD))
        change(value)
        raw = json.dumps(value, sort_keys=True).encode()
        with patch.object(V, 'A3_FORWARD_SHA', hashlib.sha256(raw).hexdigest()), \
             patch.object(V, 'checked', side_effect=lambda root,name,bound=2097152:
                 raw if name == V.A3_FORWARD else original(root,name,bound)):
            with self.assertRaises((ValueError, TypeError, KeyError)):
                V.a3_forward_map(ROOT)

    def test_actual_finite_three_source_layer(self):
        self.assertEqual(set(V.a3_forward_map(ROOT)), set(V.A3_PROGRAMS))
        result = V.validate(ROOT)
        self.assertEqual(result['Root_Source_reused'], 98)
        self.assertEqual(result['explicit_forward_Source_targets'], 5)
        self.assertFalse(result['complete_rebuild_or_adoption_proven'])

    def test_no_authority_or_history_relabelling(self):
        for name in ('runtime_GO', 'production_actions_by_this_change', 'old_originals_modified',
                     'Native10_changed', 'finance_or_task_rows_changed'):
            with self.subTest(name=name):
                self.rejected(lambda value: value.__setitem__(name, True))

    def test_closed_targets_and_parent_whole(self):
        self.rejected(lambda value: value['programs'].append(deepcopy(value['programs'][0])))
        self.rejected(lambda value: value['programs'][0]['parent'].__setitem__('sha256', '0'*64))
        self.rejected(lambda value: value['programs'][0].__setitem__('target', 'runtime/api/main.py'))

    def test_independent_evidence_cannot_be_removed_or_replaced(self):
        self.rejected(lambda value: value['refs'].__delitem__('independent_Source_review'))
        self.rejected(lambda value: value['refs']['independent_Source_review'].__setitem__('sha256', '0'*64))
        self.rejected(lambda value: value['refs']['root_profile'].__setitem__('bytes', True))

    def test_current_three_sources_still_require_actual_bytes(self):
        original = V.checked
        for target in V.A3_PROGRAMS:
            with self.subTest(target=target), patch.object(V,'checked',side_effect=
                    lambda root,name,bound=2097152:
                    original(root,name,bound)+ (b'\n' if name == target else b'')):
                with self.assertRaises(ValueError): V.validate(ROOT)


class Fixed900Constructor(unittest.TestCase):
    def test_only_lower_literal_changes_original_whole_and_all_AST(self):
        source = ROOT/'tools/source_build/owned_v2/build_original_threeleaf_subject_R2.Source.py'
        raw = source.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), '334e3b03e8870c9579262b0bc54d88929f40f089d2db07a4beeec9c2f142128a')
        self.assertEqual(raw.count(b'900<=seconds<=28800'), 1)
        old = raw.replace(b'900<=seconds<=28800', b'1800<=seconds<=28800')
        self.assertEqual(hashlib.sha256(old).hexdigest(), '8906225a3513e3d3cb77b82ce33b1a2a0929fba82fc86a4f62073a59f20795ed')
        newtree = ast.parse(raw)
        changes = []
        for node in ast.walk(newtree):
            if isinstance(node, ast.Constant) and node.lineno == 104 and node.value == 900:
                node.value = 1800
                changes.append(node.lineno)
        self.assertEqual(changes, [104])
        self.assertEqual(ast.dump(newtree), ast.dump(ast.parse(old)))

    def test_actual_constructor_six_statements_boundaries(self):
        raw = (ROOT/'tools/source_build/owned_v2/build_original_threeleaf_subject_R2.Source.py').read_bytes()
        tree = ast.parse(raw)
        scope = next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='scope_phase')
        nodes = [deepcopy(n) for n in scope.body if 104<=n.lineno<=107]
        self.assertEqual(len(nodes),6)
        fixednow = datetime(2026,10,21,11,0,tzinfo=timezone.utc)
        def need(ok, reason):
            if not ok: raise ValueError(reason)
        fn = ast.FunctionDef(name='guard',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg='q')],
            kwonlyargs=[],kw_defaults=[],defaults=[]),body=nodes+[ast.Return(ast.Name(id='seconds',ctx=ast.Load()))],decorator_list=[])
        body=[deepcopy(n) for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='at']+[fn]
        ns={'need':need,'now':lambda:fixednow,'datetime':datetime,'timezone':timezone,'timedelta':timedelta}
        exec(compile(ast.fix_missing_locations(ast.Module(body=body,type_ignores=[])),'<actual finite Source guard>','exec'),ns)
        for seconds, accepted in ((898,False),(899,False),(900,True),(1799,True),(1800,True),
                (28800,True),(28801,False),(True,False),(900.0,False),(None,False),('900',False)):
            with self.subTest(seconds=seconds):
                request={'epoch_seconds':seconds,'epoch_start_utc':fixednow.isoformat()}
                if accepted: self.assertEqual(ns['guard'](request),seconds)
                else:
                    with self.assertRaises(ValueError): ns['guard'](request)


if __name__ == '__main__': unittest.main()
