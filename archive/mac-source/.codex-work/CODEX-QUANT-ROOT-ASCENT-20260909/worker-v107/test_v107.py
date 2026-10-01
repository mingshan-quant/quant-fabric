"""Actual staged 107 source with official-native fixtures and 106 regressions."""
import ast
import copy
import difflib
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parent
OLD=ROOT.parent/'worker-v106'
AUDIT=ROOT.parent/'storage/initial-balance-audit'
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT))
import local_worker_client as worker
import qf_original_export_recovery as recovery
import qf_original_export_audit as audit
import qf_research_cashflow as cashflow


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


inherited=load('v106_fixtures_for107',OLD/'test_v106.py')
inherited.ROOT=ROOT
inherited.previous.ROOT=ROOT
inherited.previous.legacy.worker_module=worker
assert inherited.worker is inherited.previous.worker is worker
assert inherited.recovery is inherited.previous.recovery is recovery
assert inherited.audit is audit and inherited.cashflow is cashflow
assert Path(worker.__file__).resolve()==ROOT/'local_worker_client.py'
sys.path.insert(0,str(AUDIT))
mill=load('mill_balance_fixtures_read_only',AUDIT/'test_initial_balance.py')
sys.path.insert(0,str(ROOT))


def source_methods(path):
    return {n.name:ast.dump(n,include_attributes=False) for n in ast.walk(ast.parse(path.read_bytes()))
            if isinstance(n,ast.FunctionDef)}


class InitialBalanceTests(mill.BalanceTests):
    @classmethod
    def setUpClass(cls):
        cls.base=(OLD/'local_worker_client.py').read_text()
        cls.candidate=(ROOT/'local_worker_client.py').read_text()
        cls.old=mill.SOURCE104.read_text()
        cls.native,cls.config_class,cls.parser,cls.wallet_class=mill.native_fixture()

    def test_patch_changes_only_target_method_and_does_not_touch_economic_tail(self):
        baseline,expected=mill.candidate_source()
        self.assertEqual(baseline,self.base)
        self.assertEqual(self.candidate,expected.replace('VERSION = "1.1.23.106"','VERSION = "1.1.23.107"'))
        self.assertEqual(hashlib.sha256(expected.encode()).hexdigest(),
            '1adcda0713fdfafa0c6527328e2e7656c5a6806381d12028212f4ddf015450b8')
        before=source_methods(OLD/'local_worker_client.py')
        after=source_methods(ROOT/'local_worker_client.py')
        self.assertEqual(set(before),set(after))
        self.assertEqual({name for name in before if before[name]!=after[name]},{mill.RUN})
        old,new=mill.function(self.base,mill.RUN),mill.function(self.candidate,mill.RUN)
        def tail(node):
            pos=next(i for i,n in enumerate(node.body) if isinstance(n,ast.If)
                and isinstance(n.test,ast.Name) and n.test.id=='input_ready')
            return ast.dump(ast.Module(body=node.body[pos:],type_ignores=[]))
        self.assertEqual(tail(old),tail(new))

    def test_patch_applies_and_reverses_only_on_owned_fixture(self):
        target=self.root/'local_worker_client.py'
        target.write_text(self.base)
        patch_path=self.root/'complete-v107.patch'
        patch_path.write_text(mill.patch_text(self.base,self.candidate))
        for reverse in (False,True):
            command=['patch','--batch','-p1','-i',str(patch_path)]
            if reverse:command.append('-R')
            result=subprocess.run(command,cwd=self.root,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual(target.read_text(),self.base if reverse else self.candidate)


class InheritedDiagnostics(inherited.Diagnostics):
    def test_cashflow_and_worker_nonrecovery_methods_unchanged(self):
        # Only the old whole-runner AST equality changes its expected scope.
        self.assertEqual((ROOT/'qf_research_cashflow.py').read_bytes(),(OLD/'qf_research_cashflow.py').read_bytes())
        before=source_methods(ROOT.parent/'worker-v105/local_worker_client.py')
        after=source_methods(ROOT/'local_worker_client.py')
        self.assertEqual(set(before),set(after))
        self.assertEqual({name for name in before if before[name]!=after[name]},
            {'_execute_freqtrade_original_export_recovery','_run_structured_backtest'})


class InheritedDecimalAndRounding(inherited.previous.DecimalAndRoundingTests):
    def test_unrelated_download_writer_and_decision_ast_unchanged(self):
        before=source_methods(ROOT.parent/'worker-transport/local_worker_client.py')
        after=source_methods(ROOT/'local_worker_client.py')
        for name in ('_safe_write_json','_download_url_to_file','_prepare_research_input_artifact',
            '_decision_from_structured_backtest','_flush_evidence_outbox','upload_evidence',
            '_upload_evidence_once','_finalize_light_evidence'):
            self.assertEqual(before[name],after[name],name)


class ReleaseScopeTests(unittest.TestCase):
    def test_full_106_source_helpers_recovery_ids_and_capabilities_unchanged(self):
        manifest=json.loads((OLD/'local-worker-client_windows_v1_v106_manifest.json').read_bytes())
        for item in manifest['files']:
            if item['path']!='local_worker_client.py':
                self.assertEqual(hashlib.sha256((ROOT/item['path']).read_bytes()).hexdigest(),item['sha256'])
        old=load('v106_identity_source',OLD/'local_worker_client.py')
        self.assertEqual(worker.LocalWorker.__new__(worker.LocalWorker).capabilities(),
            old.LocalWorker.__new__(old.LocalWorker).capabilities())
        self.assertEqual(worker.LocalWorker.__new__(worker.LocalWorker).supported_task_types(),
            old.LocalWorker.__new__(old.LocalWorker).supported_task_types())
        self.assertEqual(worker.VERSION,'1.1.23.107')

    def test_actual_loaded_runner_is_candidate_and_validates_before_io(self):
        obj=worker.LocalWorker.__new__(worker.LocalWorker)
        obj._prepare_research_input_artifact=lambda *a:self.fail('I/O before balance validation')
        for value in (None,True,False,0,-0.0,-1,'1000',[],{},float('nan'),float('inf'),10**400):
            with self.subTest(type=type(value).__name__),self.assertRaisesRegex(ValueError,'finite positive number'):
                obj._run_structured_backtest('synthetic-only',{'initial_balance':value})


def suite():
    output=unittest.TestSuite()
    for cls in (InitialBalanceTests,InheritedDiagnostics,InheritedDecimalAndRounding):
        output.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
    for name in unittest.defaultTestLoader.getTestCaseNames(inherited.previous.RecoveryTests):
        # The same explicit replacement made by 106 remains in force.
        if name!='test_embedded_strategy_hash_and_native_config_match_original':
            output.addTest(inherited.previous.RecoveryTests(name))
    for cls in (inherited.previous.legacy.CashflowTests,inherited.previous.legacy.LoaderTests):
        output.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
    for name in ('test_no_promotion_even_valid_development_cashflows',
                 'test_worker_pipeline_success_and_mismatch_status_gate',
                 'test_worker_pipeline_unknown_fee_and_parser_failure'):
        output.addTest(inherited.previous.legacy.WorkerIntegrationTests(name))
    output.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ReleaseScopeTests))
    return output
