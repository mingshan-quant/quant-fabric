"""B1 successor tests: synthetic authority only, genuine bounded loader objects."""
from pathlib import Path
import argparse
import ast
import copy
import importlib
import importlib.util
import json
import sys
import types
import unittest
from contextlib import ExitStack
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--r1-fixtures',default='/workspace/source-namespace-compat-r1-20261008/delivery')
parser.add_argument('--dependency-fixtures',default=str(HERE/'inputs'))
parser.add_argument('--math-fixtures',default='/workspace/freqtrade-cashflow-v2-r1-20261007/delivery/runtime/worker')
ARGS,UNUSED=parser.parse_known_args()
R1=Path(ARGS.r1_fixtures).resolve()
OLD=R1/'tests/source_namespace_compat_r1'
DEPENDENCIES=Path(ARGS.dependency_fixtures).resolve()
DEPENDENCY_PINS={
 'research_program_recovery.py':'7f0ecb195c52d8ac3759fa4659102016450a589a2f804e7f348777a9625e42b4',
 'artifact_rebind_template.py':'e70a30c81969c6a48cccd04d2a79573b76ad498a68c5aea2f8cfb6f705d9d6d6',
 'development_economic_interpretation.py':'1f75b7a1287edcde5a776474f0de790aeef3eb404802d52893d65bf16c5547f6',
 'strategy_compatibility.py':'beeb8d74a18b4ef53ff0439e70ab3516fdf36c5caa08ae23919f5714915f4326'}
SOURCE=HERE/'delivery/runtime/hub' if (HERE/'delivery').is_dir() else HERE.parents[1]/'runtime/hub'
spec=importlib.util.spec_from_file_location('original_r1_fixture',OLD/'test_source_namespace.py')
t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)
t.SOURCE=SOURCE
t.MATH_FIXTURES=Path(ARGS.math_fixtures).resolve()

class SuccessorTests(unittest.TestCase):
    def setUp(self):
        self.c=t.NamespaceTests('test_real_namespace_loader_descriptor_and_verify_current')
        self.c.setUp();self.addCleanup(self.c.doCleanups)
        c=self.c
        self.dependencies={}
        for name in c.M.NAMESPACE_EXECUTION_DEPENDENCIES:
            raw=(DEPENDENCIES/name).read_bytes()
            self.assertEqual(t.sha(raw),DEPENDENCY_PINS[name],name)
            (c.sources/name).write_bytes(raw);self.dependencies[name]=t.sha(raw)
        c.overlay['execution_source_pins']=self.dependencies
        c.overlay['loader']={'path':str((c.sources/'research_supply_migration.py').relative_to(c.root)),
                             'sha256':c.pins['research_supply_migration.py']}
        # Eager graph now actually consumes the four named support modules.
        self.replace('research_program_controller.py',b'import research_program_recovery\nimport artifact_rebind_template\nimport development_economic_interpretation\nimport strategy_compatibility\n')
        c.save_overlay()

    def replace(self,name,raw):
        c=self.c;(c.sources/name).write_bytes(raw)
        c.pins[name]=t.sha(raw)
        if name=='research_supply_migration.py':c.overlay['loader']['sha256']=c.pins[name]
        c.save_overlay()

    def seed(self):
        c=self.c
        for name in {**c.pins,**self.dependencies}:sys.modules.pop(name[:-3],None)
        return t.load('isolated_qf_namespace_seed',c.sources/'research_supply_migration.py')

    def prepare(self):
        c=self.c;seed=self.seed()
        self.boot=seed
        finder=seed.prepare_namespace_loader(c.root,c.policy,c.base,c.base_ref,c.overlay)
        c.M=importlib.import_module('research_supply_migration')
        c.V=importlib.import_module('research_supply_versions')
        return finder

    def authority(self):
        c=self.c;stack=ExitStack()
        stack.enter_context(c.parser_authority())
        def signed(root,accepted,scope):
            expected=c.base if accepted==c.base_accept else c.overlay if accepted==c.new_accept else None
            if scope!=expected:raise ValueError('SYNTHETIC_SCOPE_MISMATCH')
            return {'SYNTHETIC_PARSER_NOT_ACCEPTANCE':True}
        stack.enter_context(patch.object(self.boot,'signed_receipt',side_effect=signed))
        return stack

    def resolved(self):
        self.prepare()
        with self.authority():self.c.M.resolve(self.c.root,self.c.policy)

    def test_whole40_and_current20_with_real_execution_records(self):
        c=self.c;self.resolved()
        self.assertEqual(len(c.overlay['replacement_source_pins']),36)
        self.assertEqual(len(c.base['replacement_source_pins']),24)
        self.assertEqual(len(c.V.CURRENT_SOURCES),20)
        self.assertTrue(c.M.namespace_loaded(c.root,c.overlay))
        with self.authority():self.assertEqual(c.V.verify_current(c.root,c.policy),c.desc('consumer_version',c.pins))

    def test_cloned_module_even_whole_dict_cannot_attest(self):
        c=self.c;self.resolved()
        original=sys.modules['native_cost_result_custody']
        fake=types.ModuleType(original.__name__);fake.__dict__.update(original.__dict__)
        sys.modules[original.__name__]=fake
        with self.assertRaisesRegex(ValueError,'namespace_unwitnessed_module'):
            c.M.namespace_loaded(c.root,c.overlay)
        self.assertIs(sys.modules[original.__name__],fake)

    def test_late_preload_before_prepare_stops_all_execution(self):
        c=self.c;seed=self.seed()
        sys.modules['strategy_compatibility']=types.ModuleType('strategy_compatibility')
        with self.assertRaisesRegex(ValueError,'namespace_unwitnessed_module'):
            seed.prepare_namespace_loader(c.root,c.policy,c.base,c.base_ref,c.overlay)
        self.assertNotIn('native_cost_result_custody',sys.modules)
        self.assertNotIn('research_supply_migration',sys.modules)

    def test_late_preload_before_resolve_stops_earlier_actor(self):
        c=self.c;self.prepare()
        sys.modules['strategy_compatibility']=types.ModuleType('strategy_compatibility')
        with self.authority(),self.assertRaisesRegex(ValueError,'namespace_unwitnessed_module'):
            c.M.resolve(c.root,c.policy)
        self.assertNotIn('native_cost_result_custody',sys.modules)
        self.assertEqual(c.events,[])

    def test_missing_and_drifted_dependency_fail_before_import(self):
        c=self.c;seed=self.seed()
        c.overlay['execution_source_pins']['artifact_rebind_template.py']='0'*64
        with self.assertRaisesRegex(ValueError,'namespace_source_before_import'):
            seed.prepare_namespace_loader(c.root,c.policy,c.base,c.base_ref,c.overlay)
        self.assertNotIn('native_cost_result_custody',sys.modules)

    def test_missing_execution_dependency_not_solved_by_count(self):
        c=self.c;seed=self.seed();c.overlay['execution_source_pins'].pop('artifact_rebind_template.py')
        with self.assertRaisesRegex(ValueError,'namespace_execution_dependencies'):
            seed.prepare_namespace_loader(c.root,c.policy,c.base,c.base_ref,c.overlay)

    def test_new_eager_dependency_fails_before_any_project_exec(self):
        c=self.c
        self.replace('native_cost_result_custody.py',b'import unbound_project_dependency\n')
        seed=self.seed()
        with self.assertRaisesRegex(ValueError,'namespace_unbound_eager_dependency'):
            seed.prepare_namespace_loader(c.root,c.policy,c.base,c.base_ref,c.overlay)
        self.assertNotIn('native_cost_result_custody',sys.modules)

    def test_preloaded_deferred_foreign_dependency_does_not_bypass_guard(self):
        c=self.c
        self.replace('native_cost_result_custody.py',b'def forbidden():\n import research_program_review\n return research_program_review\n')
        self.resolved();sys.modules['research_program_review']=types.ModuleType('research_program_review')
        with self.assertRaisesRegex(ValueError,'namespace_unbound_runtime_import'):
            sys.modules['native_cost_result_custody'].forbidden()

    def test_failed_exec_is_not_a_success_record_or_retried(self):
        c=self.c
        self.replace('native_cost_result_custody.py',b'raise RuntimeError("SYNTHETIC_EXECUTION_FAILURE")\n')
        self.prepare()
        with self.authority(),self.assertRaisesRegex(RuntimeError,'SYNTHETIC_EXECUTION_FAILURE'):
            c.M.resolve(c.root,c.policy)
        with self.assertRaisesRegex(ValueError,'namespace_missing_execution'):
            c.M.namespace_loaded(c.root,c.overlay)

    def test_copy_finder_attributes_cannot_copy_bound_capability(self):
        c=self.c;finder=self.prepare()
        fake=copy.copy(finder)
        sys.meta_path.insert(0,fake)
        with self.assertRaisesRegex(ValueError,'namespace_exact_execution_finder'):
            finder.attest(c.root,c.overlay)

    def test_dependency_bytes_after_load_rechecked(self):
        c=self.c;self.resolved()
        with (c.sources/'artifact_rebind_template.py').open('ab') as f:f.write(b'# drift\n')
        with self.assertRaisesRegex(ValueError,'namespace_execution_source_drift'):
            c.M.namespace_loaded(c.root,c.overlay)

    def test_old_loader_metadata_is_not_a_witness(self):
        c=self.c;c.install()
        with c.parser_authority(),self.assertRaisesRegex(ValueError,'namespace_execution_witness_required'):
            c.M.resolve(c.root,c.policy)
        self.assertNotIn('native_cost_result_custody',sys.modules)

    def test_helpers_and_original_signatures_limits_not_changed(self):
        old=ast.parse((OLD/'live-preimages/research_supply_migration.py').read_text())
        new=ast.parse((t.SOURCE/'research_supply_migration.py').read_text())
        before={n.name:n for n in old.body if isinstance(n,ast.FunctionDef)}
        after={n.name:n for n in new.body if isinstance(n,ast.FunctionDef)}
        for name in before.keys()-{'resolve','descriptor','transport_admission'}:
            self.assertEqual(ast.dump(before[name]),ast.dump(after[name]),name)
        self.assertEqual((t.SOURCE/'research_supply_versions.py').read_bytes(),
                         (R1/'runtime/hub/research_supply_versions.py').read_bytes())

    def test_actor_cannot_execute_before_both_runtime_receipts(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError,'namespace_acceptance_before_execution'):
            importlib.import_module('native_cost_result_custody')
        self.assertNotIn('native_cost_result_custody',sys.modules)

    def test_caller_boolean_cannot_authorize_loader(self):
        c=self.c;finder=self.prepare()
        with self.assertRaisesRegex(ValueError,'namespace_authorization_arguments'):
            finder.attest(c.root,c.overlay,authorize=True)
        with self.assertRaisesRegex(ValueError,'acceptance_receipt'):
            finder.attest(c.root,c.overlay,authorize=(c.policy,c.base))
        self.assertNotIn('native_cost_result_custody',sys.modules)

if __name__=='__main__':
    unittest.main(argv=[sys.argv[0],*UNUSED],verbosity=2)
