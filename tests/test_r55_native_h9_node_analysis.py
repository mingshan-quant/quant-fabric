"""Synthetic Core receipts/ZIP/analysis counterexamples; no research execution."""
from contextlib import ExitStack
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO/'core/producer'), str(REPO/'producer'), str(REPO/'core/runner'), str(REPO), str(REPO/'tests')]
import analysis_gate_v1 as Gate
import historical_research_v1 as History
import loop as Loop
import node_runtime_v1 as Node
import research_item as Core
import supply_core as S
import public_market_proxy_v1 as Public
from producer import runtime_context_v1 as R


class NativeH9Originals(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.item = self.root/'items/1'; self.item.mkdir(parents=True)
        self.data = self.root/'frozen/data/futures'; self.data.mkdir(parents=True)
        names = ['ETH_USDT_USDT-1h-'+x+'.json' for x in ('futures','mark','funding_rate')]
        for name in names:
            (self.data/name).write_bytes(b'[[1,0.001]]\n')
        self.config = {'datadir':str(self.data.parent), 'fee':0.0005, 'timeframe':'1h',
            'dry_run':True, 'stake_amount':50, 'dry_run_wallet':1000,
            'max_open_trades':1, 'trading_mode':'futures', 'margin_mode':'isolated',
            'exchange':{'pair_whitelist':['ETH/USDT:USDT']},
            'dataformat_ohlcv':'json', 'dataformat_trades':'json'}
        self.cfg = self.root/'frozen/config.json'
        S.atomic(self.cfg, dict(self.config, inert_frozen_basis='not an execution override'))
        self.rules = {'keep_rules':{'min_trades':30}}
        self.strategy = 'class QFThinP1:\n    startup_candle_count = 240\n'
        self.loaded = {'source_commit':'0'*40, 'manifest_sha256':'f'*64,
            'loaded_files':{'runner/research_item.py':{'sha256':S.file_hash(Path(Core.__file__))}}}
        self.cache = SimpleNamespace(sha256='b'*64, raw=b'public', freeze_sha256='c'*64, ledger_sha256='d'*64)
        self.public = {'sha256':self.cache.sha256, 'bytes':len(self.cache.raw),
            'freeze_sha256':self.cache.freeze_sha256, 'ledger_sha256':self.cache.ledger_sha256}
        data = {n:S.file_hash(self.data/n) for n in names}
        self.plan = {'native_profile':Node.NATIVE_H9_PROFILE, 'strategy_source':self.strategy,
            'identity':{'pair':'ETH/USDT:USDT','timeframe':'1h','timerange':History.IS_RANGE,
                'preheat_hours':240,'data_sha256':data,'folds':History.folds(),'engine':'2026.10'},
            'budget':{'per_stage':{'wall_seconds':300,'cpu_seconds':400},'max_stages':9,
                'aggregate_wall_seconds':2700,'aggregate_cpu_budget_charge':3600,
                'source_ref':{'git_path':'core/runner/research_item.py',
                    'sha256':S.file_hash(Path(Core.__file__)),'folds_count':5}}}
        manifest = self.root/'freeze/native_h9_inputs/inert.json'; S.atomic(manifest, self.plan)
        self.context = {'config_path':self.cfg, 'config':self.config, 'rules':self.rules,
            'data_sha256':data,'native_h9_plan':self.plan,
            'frozen_h9_manifest_ref':{'path':str(manifest.relative_to(self.root)), 'sha256':S.file_hash(manifest)}}
        self.job = {'item':'1','param_id':'P1','stage':'LOCAL_DEV_H9','timerange':History.IS_RANGE,
            'native_h9_version':'a'*64, 'candidate_hash':'e'*64, 'attempt_id':'1'*64,
            'local_plan_id':'2'*64,'continuing_plan_id':'2'*64,'status':'RESEARCHING',
            'input_version':'3'*64,'strategy_sha256':S.digest(self.strategy.encode()),
            'data_sha256':data,'config_sha256':S.file_hash(self.cfg),'evaluation_sha256':S.digest(self.rules)}
        self.execution = {'context':self.context,'plan':self.plan,'loaded':self.loaded,
            'engine':{'freqtrade':'2026.10'},'public_cache':self.public}
        S.atomic(self.root/'state/continuation.json', {'supply':{'version':S.VERSION,'jobs':[self.job],'last_batch':None}})
        self.calls = []; self.result_writes = []
        self.csv_body = 'strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\nQFThinP1,False,21,0,0,\n'
        self.rec_body = 'No variance on indicator(s) found due to recursive formula.\nNo lookahead bias on indicators found.\n'
        self.no_csv = False; self.fail_tag = None; self.over_budget_tag = None; self.trade_count = 12

    def config_for(self, context, *, cost2x=False):
        cfg = copy.deepcopy(self.config)
        if cost2x: cfg['fee'] *= 2
        return cfg

    def scope(self):
        stack = ExitStack()
        stack.enter_context(patch.object(Node, '_inside_local_check'))
        stack.enter_context(patch.object(Node, 'local_backtest_config', side_effect=self.config_for))
        stack.enter_context(patch.object(Loop, '_local_job_binding'))
        stack.enter_context(patch.object(Loop, '_local_runtime', return_value=(R,Core)))
        stack.enter_context(patch.object(R, 'runner_context', return_value=self.execution))
        stack.enter_context(patch.object(R, 'loaded_execution', return_value=self.loaded))
        stack.enter_context(patch.object(R, 'engine_metadata', return_value=self.execution['engine']))
        stack.enter_context(patch.object(R, 'native_h9_context', return_value=self.context, create=True))
        stack.enter_context(patch.object(Public, 'FrozenPublicCache', return_value=self.cache))
        stack.enter_context(patch.object(Core, 'HISTORICAL_JOB', None))
        stack.enter_context(patch.object(Core, 'run_freqtrade', side_effect=self.fake_core))
        stack.enter_context(patch.dict(os.environ, {'QF_JOB_ATTEMPT':self.job['attempt_id'],
            'QF_PUBLIC_CACHE_DIR':'/inert/public','QF_PUBLIC_CACHE_LEDGER_SHA256':'d'*64,
            'QF_PUBLIC_FREEZE_SHA256':'c'*64}))
        import resource
        stack.enter_context(patch.object(resource, 'setrlimit'))
        return stack

    def fake_core(self, argv, tag, item_dir, *, on_running, auxiliary_limits):
        """Generate inert original-format receipts, never spawn Freqtrade."""
        self.calls.append((tag, copy.deepcopy(argv), copy.deepcopy(auxiliary_limits)))
        self.assertEqual(auxiliary_limits, {'wall_seconds':300,'cpu_seconds':400})
        item = Path(item_dir); path = item/(tag+'.execution.json')
        invocation = {'argv':argv,'python':Core.PY,'input_binding':copy.deepcopy(Core.INPUT_BINDING),
            'auxiliary_limits':auxiliary_limits,'attempt_id':self.job['attempt_id']}
        receipt = {'status':'RUNNING','binding':S.digest(invocation),'invocation':invocation,'pid':123,'born':1.0}
        if tag=='lookahead':receipt['artifact_preimage']={'path':str(item/'lookahead.csv'),'exists':False}
        S.atomic(path, receipt); on_running(path, receipt)
        artifacts = []
        if tag not in ('lookahead','recursive'):
            cfg = S.load(Path(argv[argv.index('--config')+1])); interval = argv[argv.index('--timerange')+1]
            report = {'strategy':{'QFThinP1':{'strategy_name':'QFThinP1','timerange':interval,
                'timeframe':'1h','pairlist':['ETH/USDT:USDT'],'total_trades':self.trade_count,'trades':[{}]*self.trade_count,
                'profit_total_abs':-3,'profit_factor':0,'max_drawdown_abs':3,'profit_total':-0.003,
                'starting_balance':1000,'final_balance':997}}}
            destination = Path(argv[argv.index('--backtest-directory')+1])/'inert.zip'
            with zipfile.ZipFile(destination, 'w') as z:
                z.writestr('report.json', S.canonical(report))
                z.writestr('report_config.json', S.canonical(cfg))
                z.writestr('report_QFThinP1.py', self.strategy)
            artifacts = [{'path':str(destination),'bytes':destination.stat().st_size,'sha256':S.file_hash(destination)}]
        if tag == 'lookahead' and not self.no_csv:
            (item/'lookahead.csv').write_text(self.csv_body)
            artifacts.append({'path':str(item/'lookahead.csv'),'bytes':(item/'lookahead.csv').stat().st_size,'sha256':S.file_hash(item/'lookahead.csv')})
        for stream in ('stdout','stderr'):
            (item/(tag+'.'+stream+'.txt')).write_text(self.rec_body if tag=='recursive' and stream=='stdout' else '')
        result = {'tag':tag,'exit_code':1 if tag==self.fail_tag else 0,'timed_out':False,'resource_stop':None,
            'wall_seconds':1.0,'cpu_seconds':0.5,'cpu_seconds_budget_charge':401.0 if tag==self.over_budget_tag else 2.0,
            'stdout_path':str(item/(tag+'.stdout.txt')),'stderr_path':str(item/(tag+'.stderr.txt')),
            'artifacts':artifacts,'metrics':{},'attempt_id':self.job['attempt_id'],'invocation_binding':S.digest(invocation),
            'stdout_sha256':S.file_hash(item/(tag+'.stdout.txt')),'stderr_sha256':S.file_hash(item/(tag+'.stderr.txt'))}
        receipt.update(status='EXITED', result=result); S.atomic(path, receipt)
        return result

    def run_worker(self):
        atomic = S.atomic
        def record(path, value):
            if Path(path) == self.item/'result.json': self.result_writes.append(copy.deepcopy(value))
            return atomic(path,value)
        with self.scope(), patch.object(S, 'atomic', side_effect=record):
            rc = Node._inside_worker(self.root, '1')
        result = S.load(self.item/'result.json')
        self.sync_result(result)
        return rc, result

    def sync_result(self, result):
        S.atomic(self.item/'result.json',result)
        self.job.update(status='LOCAL_RESULT_READY',result_sha256=S.file_hash(self.item/'result.json'))
        S.atomic(self.root/'state/continuation.json',{'supply':{'version':S.VERSION,'jobs':[self.job],'last_batch':None}})

    def test_seven_plus_two_original_stages_once_and_one_final_result(self):
        rc,result = self.run_worker()
        self.assertEqual(rc,0); self.assertEqual(len(self.result_writes),1)
        self.assertEqual([x[0] for x in self.calls],['main','cost2x','wf1','wf2','wf3','wf4','wf5','lookahead','recursive'])
        self.assertEqual([r['interval'] for r in result['runs'][2:]], [x['validation_interval'] for x in History.folds()])
        self.assertEqual([r['train_interval'] for r in result['runs'][2:]], [x['train_interval'] for x in History.folds()])
        self.assertEqual({r['parameter_fit'] for r in result['runs'][2:]},{'NONE_FROZEN_MECHANISM'})
        self.assertEqual(result['economic_evidence'],'INSUFFICIENT')
        self.assertFalse(result['first_discovery_countable'])
        self.assertEqual(result['native_h9_budget_observation']['stages_observed'],9)
        self.assertTrue(result['native_h9_budget_observation']['budget_charge_is_not_measured_CPU'])
        self.assertEqual(result['native_h9_budget_observation']['old_H9_spend_or_remaining'],'UNKNOWN_NOT_RESET')
        self.assertNotIn('native_h9_result_sha256', result)
        with self.scope(): self.assertEqual(Gate.require_pass(self.root,result)['lookahead'],'PASS')

    def test_package_view_references_original_without_rewriting_it(self):
        _,result = self.run_worker(); before=(self.item/'result.json').read_bytes()
        view=copy.deepcopy(result);view.update(research_status='COMPLETE',native_h9_result_sha256=S.digest(before),main={})
        with self.scope(): self.assertEqual(Gate.require_pass(self.root,view)['native_h9_result_sha256'],S.digest(before))
        self.assertEqual((self.item/'result.json').read_bytes(),before)
        view['input_binding']['data_sha256']={}
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'view_original_changed'):
            Gate.require_pass(self.root,view)

    def test_rc_zero_without_csv_is_unknown_not_pass(self):
        self.no_csv=True;rc,result=self.run_worker();self.assertEqual(rc,0)
        self.assertEqual(result['lookahead']['analysis_status'],'UNKNOWN')
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'analysis_not_passed'):
            Gate.require_pass(self.root,result)

    def test_actual_bias_or_recursive_table_is_not_pass(self):
        self.csv_body=self.csv_body.replace(',False,',',True,')
        self.rec_body += 'Recursive Analysis: variance table\n'
        _,result=self.run_worker()
        self.assertEqual([result[t]['analysis_status'] for t in ('lookahead','recursive')],['UNKNOWN','UNKNOWN'])
        with self.scope(),self.assertRaises(Gate.AnalysisEvidenceRequired): Gate.require_pass(self.root,result)

    def test_changed_actual_config_rejected_while_basis_config_is_unchanged(self):
        _,result=self.run_worker();basis=self.cfg.read_bytes()
        p=self.item/'execution/config.json';v=S.load(p);v['fee']=0;S.atomic(p,v)
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'execution_config_changed'):
            Gate.require_pass(self.root,result)
        self.assertEqual(self.cfg.read_bytes(),basis)

    def test_changed_frozen_data_is_not_a_new_analysis_input(self):
        _,result=self.run_worker();next(self.data.glob('*futures.json')).write_bytes(b'[]')
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'metrics_data_changed'):
            Gate.require_pass(self.root,result)

    def test_changed_attempt_or_receipt_cannot_borrow_an_analysis(self):
        _,result=self.run_worker();p=self.item/'lookahead.execution.json';r=S.load(p);r['binding']='0'*64;S.atomic(p,r)
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'stage_original_pins|stage_exit_binding'):
            Gate.require_pass(self.root,result)

    def test_argv_alias_rebound_in_hashes_is_still_rejected(self):
        _,result=self.run_worker();p=self.item/'lookahead.local_intent.json';spec=S.load(p)
        spec['core_invocation']['argv']+=['--timerange','20200101-20200102'];S.atomic(p,spec)
        result['lookahead']['intent_sha256']=S.file_hash(p);self.sync_result(result)
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'stage_original_pins'):
            Gate.require_pass(self.root,result)

    def test_cached_or_changed_zip_does_not_become_a_fresh_stage(self):
        _,result=self.run_worker();Path(result['runs'][0]['core_result']['artifacts'][0]['path']).write_bytes(b'cached')
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'local_artifact_scope'):
            Gate.require_pass(self.root,result)

    def test_manifest_changed_after_execution_is_rejected(self):
        _,result=self.run_worker();(self.root/self.context['frozen_h9_manifest_ref']['path']).write_bytes(b'{}')
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'manifest_changed'):
            Gate.require_pass(self.root,result)

    def test_version_string_does_not_override_observed_engine(self):
        _,result=self.run_worker()
        with self.scope(),patch.object(R,'engine_metadata',return_value={'freqtrade':'2026.9'}), \
                self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'result_engine_binding'):
            Gate.require_pass(self.root,result)

    def test_failed_stage_retained_and_later_stages_not_run(self):
        self.fail_tag='wf3';rc,result=self.run_worker();self.assertEqual(rc,1)
        self.assertEqual([x[0]for x in self.calls],['main','cost2x','wf1','wf2','wf3'])
        self.assertEqual(result['research_status'],'LOCAL_UNSIGNED_FAILED')
        self.assertEqual(result['lookahead'],{'status':'UNKNOWN','reason':'BACKTESTS_NOT_COMPLETE'})
        self.assertEqual(len(self.result_writes),1)

    def test_stage_over_budget_retains_error_and_never_spends_a_tenth_stage(self):
        self.over_budget_tag='lookahead';rc,result=self.run_worker();self.assertEqual(rc,1)
        self.assertEqual(len(self.calls),8);self.assertFalse(result['native_h9_budget_observation']['within_single_candidate_bound'])
        self.assertEqual(result['recursive'],{'status':'UNKNOWN','reason':'ANALYSIS_NOT_EXECUTED'})
        with self.scope(),self.assertRaises(Gate.AnalysisEvidenceRequired): Gate.require_pass(self.root,result)

    def test_existing_result_is_not_rewritten_or_reexecuted(self):
        self.run_worker();original=(self.item/'result.json').read_bytes();calls=len(self.calls)
        self.job['status']='RESEARCHING';S.atomic(self.root/'state/continuation.json',{'supply':{'version':S.VERSION,'jobs':[self.job],'last_batch':None}})
        with self.scope(),self.assertRaisesRegex(ValueError,'local_existing_work_requires_reconciliation'):
            Node._inside_worker(self.root,'1')
        self.assertEqual(len(self.calls),calls);self.assertEqual((self.item/'result.json').read_bytes(),original)

    def test_preexisting_lookahead_csv_is_not_reused_or_sent_to_core(self):
        (self.item/'lookahead.csv').write_text(self.csv_body)
        with self.scope(),self.assertRaisesRegex(ValueError,'prior_analysis_artifact_requires_inspection'):
            Node._original_api_stage(self.root,self.job,self.execution,Core,'lookahead',self.job['timerange'])
        self.assertEqual(self.calls,[])

    def test_running_receipt_is_unknown_even_with_success_logs_and_csv(self):
        _,result=self.run_worker();p=self.item/'recursive.execution.json';receipt=S.load(p)
        receipt['status']='RUNNING';S.atomic(p,receipt)
        result['recursive']['core_receipt_sha256']=S.file_hash(p);self.sync_result(result)
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'stage_exit_binding'):
            Gate.require_pass(self.root,result)

    def test_duplicate_csv_column_cannot_mask_a_true_bias(self):
        self.csv_body='strategy,has_bias,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\nQFThinP1,True,False,21,0,0,\n'
        _,result=self.run_worker();self.assertEqual(result['lookahead']['analysis_status'],'UNKNOWN')
        with self.scope(),self.assertRaises(Gate.AnalysisEvidenceRequired):Gate.require_pass(self.root,result)

    def test_fewer_than_fixed_official_minimum_signals_is_unknown(self):
        self.csv_body=self.csv_body.replace(',21,',',9,')
        _,result=self.run_worker();self.assertEqual(result['lookahead']['analysis_status'],'UNKNOWN')
        with self.scope(),self.assertRaises(Gate.AnalysisEvidenceRequired):Gate.require_pass(self.root,result)

    def test_exact_minimum_without_official_export_eligibility_is_unknown(self):
        self.csv_body=self.csv_body.replace(',21,',',10,')
        _,result=self.run_worker();self.assertEqual(result['lookahead']['analysis_status'],'UNKNOWN')
        with self.scope(),self.assertRaises(Gate.AnalysisEvidenceRequired):Gate.require_pass(self.root,result)

    def test_a_wrong_profile_cannot_fall_back_to_the_legacy_gate(self):
        _,result=self.run_worker();result['native_h9_profile']='other'
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'analysis_identity'):
            Gate.require_pass(self.root,result)

    def test_package_view_cannot_change_nested_boolean_to_numeric_alias(self):
        _,result=self.run_worker();view=copy.deepcopy(result)
        view.update(research_status='COMPLETE',native_h9_result_sha256=S.file_hash(self.item/'result.json'))
        view['runs'][0]['core_result']['timed_out']=0
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'view_original_changed'):
            Gate.require_pass(self.root,view)
        supplied=copy.deepcopy(result);supplied['runs'][0]['core_result']['timed_out']=0
        with self.scope(),self.assertRaisesRegex(Gate.AnalysisEvidenceRequired,'view_original_changed'):
            Gate.require_pass(self.root,supplied)

    def test_old_l1_still_has_four_stages_without_analysis_or_auxiliary_override(self):
        job=copy.deepcopy(self.job);del job['native_h9_version'];job.update(stage='LOCAL_DEV_L1',timerange='20261029-20261031',param_id='N1')
        self.assertEqual([t for t,_ in Node._local_stages(job,Core)],['main','cost2x','wf1','wf2'])
        with self.scope(): spec=Node._stage_spec(self.root,job,self.execution,'main',job['timerange'])
        self.assertNotIn('auxiliary_limits',spec['core_invocation'])
        self.assertNotIn('native_h9_version',Node._local_binding(job))

    def configured_stage(self):
        del self.job['native_h9_version']
        self.job.update(stage='LOCAL_DEV_L1',param_id='NR'+'a'*16,
            timerange='20220101-20240101',research_pair='ETH/USDT:USDT',
            research_folds=R.C.research_folds({'training_interval':'20220101-20240101',
                'criteria':{'walk_forward_folds':5}}))
        self.csv_body=self.csv_body.replace('QFThinP1','QFThin'+self.job['param_id'])
        self.config['available_capital']=500
        config=copy.deepcopy(self.config)
        analysis,normalization=Gate.configured_analysis_config(config,
            strategy='QFThin'+self.job['param_id'])
        S.exclusive(self.item/'execution/config_analysis.json',S.canonical(analysis)+b'\n')
        return config,normalization

    def test_configured_analysis_keeps_frozen_range_class_and_bound_receipt(self):
        config,normalization=self.configured_stage()
        original=copy.deepcopy(config)
        with self.scope():
            row=Node._original_api_stage(self.root,self.job,self.execution,Core,
                'lookahead',self.job['timerange'])
        self.assertEqual(row['analysis_status'],'PASS')
        self.assertEqual(config,original)
        receipt=S.load(self.item/'lookahead.execution.json')
        argv=receipt['invocation']['argv']
        self.assertEqual(argv[argv.index('--timerange')+1],'20220101-20240101')
        self.assertEqual(argv[argv.index('--strategy')+1],'QFThinNR'+'a'*16)
        self.assertEqual(receipt['invocation']['input_binding']['stage_tag'],'lookahead')
        self.assertNotIn('native_h9_version',receipt['invocation']['input_binding'])
        self.assertEqual(receipt['binding'],S.digest(receipt['invocation']))
        self.assertEqual(receipt['invocation']['input_binding']['analysis_config_normalization'],normalization)

    def test_configured_analysis_rc_zero_without_original_csv_does_not_pass(self):
        self.configured_stage();self.no_csv=True
        with self.scope():
            row=Node._original_api_stage(self.root,self.job,self.execution,Core,
                'lookahead',self.job['timerange'])
        self.assertEqual(row['core_result']['exit_code'],0)
        self.assertEqual(row['analysis_status'],'UNKNOWN')

    def test_only_fixed_h9_pair_window_profile_and_budget_are_admitted(self):
        for field,value in [('pair','BTC/USDT:USDT'),('timerange','20261029-20261031'),('preheat_hours',True),('engine','2026.9'),('data_sha256',{})]:
            bad=copy.deepcopy(self.execution);bad['plan']['identity'][field]=value
            with self.assertRaisesRegex(ValueError,'frozen_scope'):Node._native_h9_budget(bad,Core)
        bad=copy.deepcopy(self.execution);bad['plan']['budget']['per_stage']['cpu_seconds']=401
        with self.assertRaisesRegex(ValueError,'computation_budget'):Node._native_h9_budget(bad,Core)


class NativeH9CoreReceipt(unittest.TestCase):
    """Real Core checkpoint writer with an inert Python child, never Freqtrade."""
    setUp=NativeH9Originals.setUp
    config_for=NativeH9Originals.config_for
    scope=NativeH9Originals.scope
    fake_core=NativeH9Originals.fake_core
    def core_analyses(self,configured=False):
        import subprocess
        if configured:NativeH9Originals.configured_stage(self)
        original=Core.run_freqtrade;popen=subprocess.Popen
        directory=self.item/'execution'
        for double,name in ((False,'config.json'),(True,'config_cost2x.json')):
            S.exclusive(directory/name,S.canonical(self.config_for(self.context,cost2x=double))+b'\n')
        S.exclusive(directory/'strategies/qfthin_p1.py',self.strategy.encode())
        calls=[]
        def inert(argv,**kwargs):
            self.assertEqual(argv[1:4],['-m','freqtrade',argv[3]])
            calls.append(argv[3])
            script=('from pathlib import Path; import time; Path('+repr(str(self.item/'lookahead.csv'))+').write_text('+repr(self.csv_body)+'); time.sleep(.3)'
                if argv[3]=='lookahead-analysis' else 'import time; print('+repr(self.rec_body)+'); time.sleep(.3)')
            return popen([sys.executable,'-B','-c',script],**kwargs)
        rows={}
        with self.scope(),patch.object(Core,'run_freqtrade',original),patch.object(Core.subprocess,'Popen',side_effect=inert):
            for tag in ('lookahead','recursive'):
                rows[tag]=Node._original_api_stage(self.root,self.job,self.execution,Core,tag,self.job['timerange'])
                Node._validate_native_h9_stage(self.root,self.job,self.execution,Core,rows[tag],tag,self.job['timerange'])
        self.assertEqual(calls,['lookahead-analysis','recursive-analysis'])
        return rows

    def test_configured_profile_uses_real_core_receipts_and_fresh_csv(self):
        rows=self.core_analyses(configured=True)
        for tag,row in rows.items():
            receipt=S.load(self.item/(tag+'.execution.json'))
            self.assertEqual(receipt['result']['attempt_id'],self.job['attempt_id'])
            self.assertEqual(receipt['result']['invocation_binding'],receipt['binding'])
            self.assertEqual(receipt['invocation']['input_binding']['configured_plan_id'],self.job['local_plan_id'])
            self.assertEqual(row['analysis_status'],'PASS')

    def test_real_core_writes_original_csv_logs_attempt_and_shared_frozen_binding(self):
        rows=self.core_analyses();receipts={t:S.load(self.item/(t+'.execution.json'))for t in rows}
        common=[S.digest(r['invocation']['input_binding'])for r in receipts.values()]
        self.assertEqual(len(set(common)),1)
        for tag,receipt in receipts.items():
            self.assertEqual(receipt['invocation']['attempt_id'],receipt['result']['attempt_id'])
            self.assertEqual(receipt['binding'],receipt['result']['invocation_binding'])
            self.assertNotIn('stage_tag',receipt['invocation']['input_binding'])
            self.assertEqual(rows[tag]['analysis_status'],'PASS')
        self.assertIn(rows['lookahead']['analysis_artifacts'][0],receipts['lookahead']['result']['artifacts'])

    def test_core_reentry_is_exact_and_rejects_changed_csv_or_log_without_spawn(self):
        self.core_analyses();receipt=S.load(self.item/'lookahead.execution.json');invocation=receipt['invocation']
        with patch.object(Core,'INPUT_BINDING',invocation['input_binding'],create=True),patch.object(Core,'PY',invocation['python']), \
             patch.object(Core,'ROOT',str(self.item/'stages/lookahead')),patch.object(Core.subprocess,'Popen',side_effect=AssertionError('no rerun')):
            args=(invocation['argv'],'lookahead',str(self.item))
            self.assertEqual(Core.run_freqtrade(*args,auxiliary_limits=invocation['auxiliary_limits']),receipt['result'])
            csv=self.item/'lookahead.csv';raw=csv.read_bytes();csv.write_bytes(raw+b' ')
            with self.assertRaisesRegex(ValueError,'stage_artifact_changed'):Core.run_freqtrade(*args,auxiliary_limits=invocation['auxiliary_limits'])
            csv.write_bytes(raw);(self.item/'lookahead.stdout.txt').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'native_h9_prior_log_changed'):Core.run_freqtrade(*args,auxiliary_limits=invocation['auxiliary_limits'])

    def test_core_rejects_cached_csv_and_export_alias_before_start_intent(self):
        with self.scope():spec=Node._stage_spec(self.root,self.job,self.execution,'lookahead',self.job['timerange'])
        inv=spec['core_invocation'];args=copy.deepcopy(inv['argv'])
        with patch.object(Core,'INPUT_BINDING',inv['input_binding'],create=True),patch.object(Core,'PY',inv['python']), \
             patch.object(Core.subprocess,'Popen',side_effect=AssertionError('no spawn')):
            args[-1]=str(self.item/'different.csv')
            with self.assertRaisesRegex(ValueError,'fixed_fresh_csv_path'):Core.run_freqtrade(args,'lookahead',str(self.item),auxiliary_limits=inv['auxiliary_limits'])
            (self.item/'lookahead.csv').write_text(self.csv_body)
            with self.assertRaisesRegex(ValueError,'prior_csv_requires_inspection'):Core.run_freqtrade(inv['argv'],'lookahead',str(self.item),auxiliary_limits=inv['auxiliary_limits'])
        self.assertFalse((self.item/'lookahead.execution.json').exists())

    def test_native_core_originals_satisfy_actual_hub_readiness_and_reject_cross_stage_or_cached_csv(self):
        import io
        import test_r55_f70_engine_upgrade as F
        rows=self.core_analyses();fixture=F.Forward('test_readiness_binds_original_analysis_receipts_and_allows_empty_original_stream')
        fixture.setUp();self.addCleanup(fixture.doCleanups)
        spec,ready=fixture.readiness_inputs()
        files=copy.deepcopy(fixture.files);files['strategy.py']=self.strategy.encode()
        evidence=json.loads(files['evidence.json']);evidence['data_sha256']=self.job['data_sha256']
        files['evidence.json']=json.dumps(evidence).encode()
        manifest=copy.deepcopy(fixture.manifest);manifest['strategy_class']='QFThinP1'
        manifest['files']={name:F.pin(raw)for name,raw in files.items()}
        package=F.identity_hash(manifest);archive=io.BytesIO()
        with zipfile.ZipFile(archive,'w')as z:
            for name,raw in files.items():z.writestr(name,raw)
            z.writestr('manifest.json',F.canonical(manifest))
        with fixture.store.connect()as c:
            c.execute('DELETE FROM packages');c.execute('INSERT INTO packages VALUES(?,?,?,?)',(package,'VERIFIED',F.canonical(manifest),archive.getvalue()))
        ready.update(package_sha256=package,signed_evidence_sha256=F.sha256(files['evidence.json']))
        spec['package_sha256']=package;originals={}
        for tag,row in rows.items():
            raw=(self.item/(tag+'.execution.json')).read_bytes();originals[tag]=raw;execution=json.loads(raw)
            shared=F.sha256(F.canonical(execution['invocation']['input_binding']))
            ready['frozen_input_sha256']=shared
            item={'input_binding_sha256':shared,'returncode':0,'argv':execution['invocation']['argv'],
                'artifact':None,'execution':F.pin(raw)}
            target=fixture.control/('f70_'+tag+'.execution.json');target.write_bytes(raw);target.chmod(0o600)
            for stream in ('stdout','stderr'):
                rawlog=(self.item/(tag+'.'+stream+'.txt')).read_bytes();target=fixture.control/('f70_'+tag+'.'+stream)
                target.write_bytes(rawlog);target.chmod(0o600);item[stream]=F.pin(rawlog)
            if tag=='lookahead':
                rawcsv=(self.item/'lookahead.csv').read_bytes();target=fixture.control/'f70_lookahead.csv'
                target.write_bytes(rawcsv);target.chmod(0o600);item['artifact']=F.pin(rawcsv)
            ready['analyses'][tag]=item
        fixture.save_readiness(spec,ready)
        with fixture.synthetic_source_boundary():
            self.assertEqual(fixture.up.readiness(spec),fixture.control/'f70_next_native_profile_v1.json')
        for counterexample in ('stage_tag','csv_missing'):
            execution=json.loads(originals['lookahead'])
            if counterexample=='stage_tag':execution['invocation']['input_binding']['stage_tag']='lookahead'
            else:execution['result']['artifacts']=[]
            execution['binding']=F.sha256(F.canonical(execution['invocation']))
            execution['result']['invocation_binding']=execution['binding'];raw=F.P.post_bytes(execution)
            (fixture.control/'f70_lookahead.execution.json').write_bytes(raw)
            ready['analyses']['lookahead']['execution']=F.pin(raw);fixture.save_readiness(spec,ready)
            with fixture.synthetic_source_boundary(),self.assertRaises(F.ContractError):fixture.up.readiness(spec)
        fixture.up.runner.assert_not_called()


class NativeH9Plan(unittest.TestCase):
    """Inert full-interval input/queue fixtures; no engine or network execution."""
    def setUp(self):
        import test_r55_native_resident as Native
        self.fixture=Native.NativeFixture();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.root=self.fixture.root;R.bootstrap_native(self.root)
        self.original=copy.deepcopy(S.jobs(self.root));self.trial=(self.root/'records/qfthin_research.jsonl').read_bytes()
        self.pointer=copy.deepcopy(S.state_locked(self.root)['local_development'])
        cfg=S.load(self.fixture.fixture.base/'config.json')
        S.atomic(self.root/'config/qfthin_bt.json',cfg)
        rules=S.load(self.root/'freeze/rules.json');rules['ranges']['in_sample']=History.IS_RANGE
        S.atomic(self.root/'freeze/rules.json',rules)
        import input_versions as I
        start=int(I.day('20250522').timestamp()*1000);end=int(I.day('20260228').timestamp()*1000)
        self.stage=self.root/'state/native_h9_staging/r1';pins={}
        for name in R.NATIVE_H9_DATA:
            step=8*3600000 if 'funding_rate'in name else 3600000
            rows=[[t,.0001]if'funding_rate'in name else[t,100.,101.,99.,100.,1.]for t in range(start,end,step)]
            raw=S.canonical(rows);S.exclusive(self.stage/'futures'/name,raw)
            pins[name]={'bytes':len(raw),'sha256':S.digest(raw)}
        for name in ('DECLARATION.json','INPUT_RECEIPT.json'):S.exclusive(self.stage/name,b'{"fixture":"INERT_NOT_AUTHORITY"}')
        for name,value in [('NATIVE_H9_DATA',pins),('NATIVE_H9_DECLARATION_SHA256',S.file_hash(self.stage/'DECLARATION.json')),
                           ('NATIVE_H9_INPUT_RECEIPT_SHA256',S.file_hash(self.stage/'INPUT_RECEIPT.json'))]:
            p=patch.object(R,name,value);p.start();self.addCleanup(p.stop)
        p=patch.object(R,'public_input_pin',return_value='b'*64);p.start();self.addCleanup(p.stop)

    def freeze(self):
        receipt=R.freeze_native_h9(self.root);return receipt['native_h9_version']

    def preserved(self):
        self.assertEqual(S.jobs(self.root)[:96],self.original)
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),self.trial)
        self.assertEqual(S.state_locked(self.root)['local_development'],self.pointer)

    def test_freeze_is_inactive_and_byte_preserving(self):
        before=S.state_locked(self.root);version=self.freeze();context=R.native_h9_context(self.root,version)
        self.assertEqual(S.state_locked(self.root),before)
        self.assertEqual([context['history_data_binding'][k]['rows']for k in ('futures','mark','funding_rate')],[6768,6768,846])
        for name,pin in R.NATIVE_H9_DATA.items():
            self.assertEqual((Path(context['config']['datadir'])/'futures'/name).read_bytes(),(self.stage/'futures'/name).read_bytes())
        self.assertEqual(R.freeze_native_h9(self.root)['native_h9_version'],version);self.preserved()

    def test_h9_uses_original_reservation_without_overwriting_global_p1(self):
        version=self.freeze();source=self.root/'strategies/qfthin_p1.py';source.write_bytes(b'ORIGINAL_P1_NOT_REPLACED')
        R.preregister_native_h9(self.root,version);plan,fields=R._local_fields(self.root,S.state_locked(self.root))
        self.assertEqual((fields['stage'],fields['param_id']),('LOCAL_DEV_H9','P1'))
        job=Loop._local_reserve(self.root,R);again=Loop._local_reserve(self.root,R)
        self.assertEqual(again,job);self.assertEqual(job['native_h9_version'],version)
        self.assertEqual(source.read_bytes(),b'ORIGINAL_P1_NOT_REPLACED')
        self.assertEqual(len(S.jobs(self.root)),97)
        self.assertEqual(R.preregister_native_h9(self.root,version)['state'],'EXISTING_NATIVE_H9_JOB');self.preserved()

    def test_unknown_active_original_attempt_blocks_activation(self):
        version=self.freeze();state=S.state_locked(self.root)
        state['supply']['jobs'].append(dict(self.original[-1],item='10034',candidate_hash='a'*64,status='RECONCILE_REQUIRED'))
        S.save_state(self.root,state)
        with self.assertRaisesRegex(BlockingIOError,'not_at_boundary'):R.preregister_native_h9(self.root,version)
        self.assertIsNone(S.state_locked(self.root)['native_test']['active_plan']);self.preserved()

    def test_actual_loaded_closure_checks_native_node_gate_and_history_objects(self):
        import shutil,subprocess
        version=self.freeze();R.preregister_native_h9(self.root,version)
        files={}
        for name in Node.SOURCE_FILES+Node.LOCAL_EXTRAS:
            target=name.removeprefix('core/') if name.startswith('core/') else 'dashboard/PIPELINE.md' if name=='PIPELINE.md' else name
            path=self.root/target;path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(REPO/name,path)
            files[target]={'bytes':path.stat().st_size,'sha256':S.file_hash(path),'mode':'100644'}
        manifest={'source_commit':'1'*40,'source_tag':'r55-mini-inert-h9','files':files}
        S.atomic(self.root/'NODE_SOURCE_MANIFEST.json',manifest)
        env=dict(os.environ,QF_NATIVE_SOURCE_COMMIT='1'*40,QF_NATIVE_SOURCE_TAG=manifest['source_tag'],
            QF_NODE_SOURCE_MANIFEST_SHA256=S.file_hash(self.root/'NODE_SOURCE_MANIFEST.json'),
            QF_NATIVE_ENGINE_IMAGE=R.ENGINE_IMAGE,QF_THIN_ROOT=str(self.root),
            QF_THIN_PYTHON=str(Path(sys.executable).resolve()))
        code="""import pathlib,sys,types
r=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(r/'producer'),str(r/'runner'),str(r)]
from producer import runtime_context_v1 as R
import research_item as Core,node_runtime_v1 as Node,analysis_gate_v1 as Gate,history_runtime as H
proof=R.loaded_execution(r,Core)
assert {'producer/node_runtime_v1.py','producer/analysis_gate_v1.py','producer/history_runtime.py'}<=set(proof['loaded_files'])
for module,name in [(Node,'_is_native_h9'),(Gate,'native_h9_argv'),(H,'selected_data')]:
 old=getattr(module,name)
 exec(compile('def replacement(*a,**k): return False',module.__file__,'exec'),n:={})
 setattr(module,name,n['replacement'])
 try:R.loaded_execution(r,Core)
 except ValueError as error:assert str(error)=='local_loaded_function_changed',str(error)
 else:raise AssertionError('mutated actual object accepted')
 setattr(module,name,old)
state=R.S.state_locked(r);active=state['native_test']['active_plan']
state['native_test']['active_plan']=None;R.S.save_state(r,state)
assert R.loaded_execution(r,Core,native_h9=True)==proof
state=R.S.state_locked(r);state['native_test']['active_plan']=active;R.S.save_state(r,state)
import os
os.environ['QF_NATIVE_TEST_RESIDENT']='0'
try:R.loaded_execution(r,Core,native_h9=True)
except ValueError as error:assert str(error)=='native_h9_loaded_closure_scope'
else:raise AssertionError('foreign legacy mode accepted explicit H9 closure')
os.environ['QF_NATIVE_TEST_RESIDENT']='1'
original_main=sys.modules['__main__']
main=types.ModuleType('__main__');main.__file__=str(r/'producer/node_runtime_v1.py')
source=pathlib.Path(main.__file__).read_text();source=source.replace("if __name__=='__main__':raise SystemExit(main())",'')
sys.modules['__main__']=main;exec(compile(source,main.__file__,'exec'),main.__dict__)
R.loaded_execution(r,Core)
exec(compile('def replacement(*a,**k): return False',main.__file__,'exec'),n:={})
main._is_native_h9=n['replacement']
try:R.loaded_execution(r,Core)
except ValueError as error:assert str(error)=='local_loaded_function_changed',str(error)
else:raise AssertionError('mutated actual __main__ object accepted')
sys.modules['__main__']=original_main
print('INERT_H9_ACTUAL_OBJECT_CLOSURE_PASS')
"""
        run=subprocess.run([sys.executable,'-I','-B',*(['-O'] if sys.flags.optimize else []),'-c',code,str(self.root)],env=env,capture_output=True,timeout=25)
        self.assertEqual(run.returncode,0,run.stderr.decode());self.assertIn(b'INERT_H9_ACTUAL_OBJECT_CLOSURE_PASS',run.stdout)
        self.preserved()

    def test_changed_staged_or_frozen_input_never_mints_a_new_attempt(self):
        version=self.freeze();context=R.native_h9_context(self.root,version)
        path=Path(context['config']['datadir'])/'futures'/next(iter(R.NATIVE_H9_DATA))
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'history_actual_data_pin'):R.native_h9_context(self.root,version)
        self.assertEqual(len(S.jobs(self.root)),96);self.preserved()

    def test_native_iteration_does_not_replace_explicit_unreserved_h9_with_fresh(self):
        version=self.freeze();R.preregister_native_h9(self.root,version)
        # Original result queue state remains in scope; only the upload budget
        # and actual engine preflight are inert stubs, no result/attempt is run.
        import result_delivery as D
        for job in S.jobs(self.root)[96:]:self.fail('fixture must have no new job')
        calls=[]
        with patch.object(D,'_capacity',return_value={}),patch.object(D,'_budget'),patch.object(Loop,'_local_runtime'), \
             patch.object(R,'preregister_fresh',side_effect=AssertionError('H9 lost to fresh')), \
             patch.object(Loop,'recover',side_effect=AssertionError('no active child')):
            self.assertEqual(Loop.native_iteration(self.root,python=sys.executable,run=lambda root,job,python:calls.append(job)), 'PROGRESS')
        self.assertEqual(len(calls),1);self.assertEqual(calls[0]['native_h9_version'],version);self.preserved()


class NativeH9PackageTransport(unittest.TestCase):
    """Real signed Intake + read-auth ASGI, no sockets or actual research."""
    def setUp(self):
        import test_r55_feedback_delivery as F
        from fastapi import FastAPI
        from executor.read_delivery_v1 import attach_routes
        from datetime import datetime,timezone,timedelta
        import io
        self.F=F;self.fixture=F.Delivery();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.fixture.now=datetime.now(timezone.utc);self.root=self.fixture.root
        self.signer=self.fixture.keys[F.NEW];self.mode='OK';self.get_mode='OK';self.sent=[];self.reads=[]
        self.item=self.root/'items/1';self.item.mkdir(parents=True)
        self.param=getattr(self,'transport_param','P1');arm='breakout_none'if self.param=='BO1'else'trend_none'
        strategy=R._native_h9_strategy(arm);markers=R._native_h9_arm_fields(arm)
        input_identity={'profile':R.NATIVE_H9_PROFILE,'pair':'ETH/USDT:USDT','inert':'NOT_RESEARCH',**markers}
        self.version=S.digest(input_identity)
        plan_identity={'native_profile':R.NATIVE_H9_PROFILE,'data_sha256':{'inert':'c'*64},**markers}
        plan_id=S.digest(plan_identity)
        binding={'input_version':self.version,'native_h9_version':self.version,
                 'config_sha256':'d'*64,'evaluation_sha256':'e'*64}
        plan={'native_profile':R.NATIVE_H9_PROFILE,'native_h9_version':self.version,
              'identity':plan_identity,'plan_id':plan_id,'continuing_plan_id':plan_id,'binding':binding,
              'param_id':self.param,'strategy_source':strategy,'strategy_sha256':S.digest(strategy.encode())}
        self.frozen_path=self.root/'freeze/native_h9_inputs'/self.version/'MANIFEST.json'
        S.atomic(self.frozen_path,{'schema':'qf.native.h9.frozen-input.v1','version':self.version,
                                 'identity':input_identity,'native_h9_plan':plan})
        original={'item':'1','param_id':self.param,'native_h9_version':self.version,'native_h9_profile':Node.NATIVE_H9_PROFILE,
                  'attempt_id':'a'*64,'research_status':'LOCAL_UNSIGNED_COMPLETE','strategy_class':'QFThin'+self.param,
                  'local_plan_id':plan_id,'continuing_plan_id':plan_id,
                  'input_binding':dict(binding,data_sha256=plan_identity['data_sha256'],strategy_sha256=plan['strategy_sha256']),
                  'frozen_h9_manifest_ref':{'path':str(self.frozen_path.relative_to(self.root)),'sha256':S.file_hash(self.frozen_path)}}
        S.atomic(self.item/'result.json',original)
        S.atomic(self.root/'handoff/HANDOFF.json',{'producer_id':F.NEW,'public_key':F.NEW and self.signer.public_key().public_bytes(F.serialization.Encoding.Raw,F.serialization.PublicFormat.Raw).hex()})
        evidence={'data_interval':History.IS_RANGE,'data_sha256':{'inert':'c'*64},'freqtrade_version':'2026.10',
            'fee_basis':{},'funding_basis':{},'trade_count':31,'profit':0,'max_drawdown':0,'walk_forward':[],
            'double_cost':{},'lookahead':'PASS','recursive':'PASS','decision':'TEST',
            'generated_at':self.fixture.now.isoformat(),'research_result_sha256':S.file_hash(self.item/'result.json'),
            'native_h9_version':self.version}
        files={'strategy.py':strategy.encode(),'params.json':b'{}',
            'config_fragment.json':F.canonical({'pairs':['ETH/USDT:USDT'],'timeframe':'1h','trading_mode':'futures','margin_mode':'isolated','leverage_max':1}),
            'evidence.json':json.dumps(evidence).encode()}
        # The archive was signed over thirty minutes ago. Reconnection never
        # refreshes these immutable manifest fields or the underlying result.
        manifest={'schema_version':1,'producer_id':F.NEW,'package_version':'inert-h9',
            'test':True,'strategy_class':'QFThin'+self.param,
            'generated_at':(self.fixture.now-timedelta(minutes=31)).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'expires_at':(self.fixture.now+timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'files':{n:{'bytes':len(v),'sha256':F.sha256(v)}for n,v in files.items()}}
        self.manifest=F.sign(manifest,self.signer);self.digest=F.sha256(F.canonical(manifest))
        self.pid=F.NEW+'-item1-'+self.param+'-r55h9v1';archive=self.root/'packages'/(self.pid+'.zip');archive.parent.mkdir()
        with zipfile.ZipFile(archive,'w')as z:
            for n,raw in files.items():z.writestr(n,raw)
            z.writestr('manifest.json',F.canonical(self.manifest))
        self.archive=archive.read_bytes();self.path=self.root/'outbox'/(self.pid+'.queued')
        S.atomic(self.path,{'schema_version':1,'package_id':self.pid,'zip':str(archive),
            'archive_sha256':S.digest(self.archive),'manifest_sha256':self.digest,'status':'QUEUED',
            'attempts':0,'next_attempt_epoch':0,'kind':'NATIVE_H9_FULL_TEST_PACKAGE','producer_id':F.NEW,
            'item':'1','param_id':self.param,'native_h9_version':self.version,
            'native_h9_result_sha256':S.file_hash(self.item/'result.json'),'attempt_id':'a'*64})
        self.app=FastAPI();attach_routes(self.app,self.fixture.service);self.client=F.TestClient(self.app)
        import refresh_hub_status as Refresh
        self.Refresh=Refresh

    def opener(self):return self
    def open(self,request,timeout):
        import io,urllib.error
        from urllib.parse import urlsplit
        path=urlsplit(request.full_url).path
        if request.method=='GET':
            # Production read auth rejects a timestamp ahead of Hub time. The
            # ASGI fixture clock must advance with its real client; freezing it
            # at setUp makes a second-boundary GET randomly look future-dated.
            # Explicit expiry tests move it farther ahead and remain unchanged.
            from datetime import datetime,timezone
            self.fixture.now=max(self.fixture.now,datetime.now(timezone.utc))
            self.reads.append(path)
            if self.get_mode=='UNKNOWN':raise urllib.error.HTTPError(request.full_url,404,'inert',{},io.BytesIO(b'{"detail":"unknown_other_reason"}'))
            reply=self.client.get(path,headers={k.lower():v for k,v in request.header_items()})
            raw=self.F.canonical(reply.json())
            if reply.status_code!=200:raise urllib.error.HTTPError(request.full_url,reply.status_code,'inert',{},io.BytesIO(raw))
        else:
            self.sent.append(request.data)
            if self.mode=='NEVER_RECEIVED':raise urllib.error.URLError('INERT_PRE_SEND_FAILURE')
            reply=self.fixture.store.package(request.data)
            if self.mode=='RECEIVED_LOST_REPLY':raise urllib.error.URLError('INERT_LOST_REPLY_AFTER_COMMIT')
            if self.mode=='WRONG_REPLY':reply['manifest_sha256']='0'*64
            raw=self.F.canonical(reply)
        from email.message import Message
        class Reply:
            status=200;headers=Message()
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,n):return raw[:n]
        return Reply()

    def due(self):
        row=S.load(self.path);row['next_attempt_epoch']=0;S.atomic(self.path,row)
    def count(self):
        with self.fixture.store.connect()as c:return c.execute('SELECT COUNT(*) FROM packages').fetchone()[0]
    def upload(self):return self.Refresh.native_upload_h9_package(self.root,opener_factory=self.opener)
    def reconcile(self):return self.Refresh.native_reconcile_packages(self.root,signer=self.signer,opener_factory=self.opener)

    def test_real_signature_unique_receive_and_confirmed_row_never_posts_again(self):
        self.assertEqual(self.upload()['state'],'VERIFIED');self.assertEqual(self.count(),1)
        self.assertEqual(self.upload()['state'],'NO_DUE_H9_PACKAGE');self.assertEqual(self.sent,[self.archive])

    def test_thirty_minute_old_never_received_archive_replays_only_after_exact_signed_404(self):
        self.mode='NEVER_RECEIVED';self.assertEqual(self.upload()['state'],'PACKAGE_UNKNOWN_HOLD');self.assertEqual(self.count(),0)
        self.upload();self.assertEqual(len(self.sent),1)
        self.due();self.assertTrue(self.reconcile()['complete']);self.assertEqual(len(self.sent),1)
        self.mode='OK';self.assertEqual(self.upload()['state'],'VERIFIED');self.assertEqual(self.count(),1)
        self.assertEqual(self.sent,[self.archive,self.archive]);self.assertEqual((self.root/'packages'/(self.pid+'.zip')).read_bytes(),self.archive)

    def test_received_lost_reply_uses_exact_receipt_get_without_second_post(self):
        self.mode='RECEIVED_LOST_REPLY';self.upload();self.assertEqual(self.count(),1)
        self.upload();self.assertEqual(len(self.sent),1)
        self.due();self.assertTrue(self.reconcile()['complete'])
        row=S.load(self.path);self.assertEqual(row['receipt']['receipt_id'],'package-'+self.digest)
        self.assertEqual(row['native_confirmation'],'SIGNED_RECEIPT_GET');self.upload()
        self.assertEqual(len(self.sent),1);self.assertEqual(self.count(),1)

    def test_ambiguous_404_and_wrong_post_receipt_hold_before_any_replay(self):
        self.mode='WRONG_REPLY';self.upload();self.assertEqual(self.count(),1)
        self.due();self.get_mode='UNKNOWN';self.assertFalse(self.reconcile()['complete']);self.upload()
        self.assertEqual(len(self.sent),1)
        self.due();self.get_mode='OK';self.assertTrue(self.reconcile()['complete']);self.assertEqual(S.load(self.path)['status'],'VERIFIED')

    def test_known_receipt_survives_admission_expiry_without_resigning(self):
        from datetime import datetime,timedelta
        self.mode='RECEIVED_LOST_REPLY';self.upload();self.due()
        later=self.fixture.now+timedelta(days=2);self.fixture.now=later
        class Later(datetime):
            @classmethod
            def now(cls,tz=None):return later
        with patch.object(self.Refresh,'datetime',Later):self.assertTrue(self.reconcile()['complete'])
        self.assertEqual(len(self.sent),1);self.assertEqual(self.count(),1)
        self.assertEqual((self.root/'packages'/(self.pid+'.zip')).read_bytes(),self.archive)

    def test_absent_expired_package_is_held_and_never_resigned_or_reposted(self):
        from datetime import datetime,timedelta
        self.mode='NEVER_RECEIVED';self.upload();self.due()
        later=self.fixture.now+timedelta(days=2);self.fixture.now=later
        class Later(datetime):
            @classmethod
            def now(cls,tz=None):return later
        with patch.object(self.Refresh,'datetime',Later):
            self.assertTrue(self.reconcile()['complete']);self.assertEqual(self.upload()['state'],'PACKAGE_EXPIRED_NO_RESIGN')
            self.reconcile();self.upload()
        self.assertEqual(len(self.sent),1);self.assertEqual(self.count(),0)

    def test_changed_original_or_archive_never_uses_the_network(self):
        (self.item/'result.json').write_bytes(b'changed')
        self.assertEqual(self.upload()['state'],'PACKAGE_UPLOAD_REPAIR_REQUIRED')
        self.assertFalse(self.reconcile()['complete']);self.assertEqual(self.sent,[]);self.assertEqual(self.reads,[])

    def test_sample_or_analysis_wait_queues_only_original_light_test_and_never_blocks_l1(self):
        import pack_new as P,result_delivery as D
        original=S.load(self.item/'result.json')
        job={'item':'1','param_id':'P1','stage':'LOCAL_DEV_H9','status':'LOCAL_RESULT_READY',
             'native_h9_version':original['native_h9_version'],'result_sha256':S.file_hash(self.item/'result.json')}
        self.path.unlink()  # no full outbox was created for these wait cases
        for error,state in ((Gate.AnalysisEvidenceRequired('native_h9_analysis_not_passed'),'WAIT_H9_ANALYSIS_ORIGINALS'),
                            (ValueError('native_h9_sample_insufficient_no_execution_package'),'WAIT_H9_ECONOMIC_SAMPLE')):
            with patch.object(S,'jobs',return_value=[job]),patch.object(P,'package',side_effect=error),patch.object(D,'queue',return_value={'inert':True})as queue:
                report=self.Refresh.native_prepare_h9_package(self.root,signer=self.signer)
                self.assertEqual(report['state'],state);self.assertFalse(report['blocks_L1'])
                self.assertEqual(queue.call_args.args,(self.root,'1','P1',original,'TEST'))
        with patch.object(S,'jobs',return_value=[job]),patch.object(P,'package',side_effect=Gate.AnalysisEvidenceRequired('UNKNOWN')), \
             patch.object(D,'queue',side_effect=ValueError('result_outbox_budget')):
            report=self.Refresh.native_prepare_h9_package(self.root,signer=self.signer)
            self.assertEqual(report['light_result']['state'],'WAIT_LIGHT_RESULT_REPAIR');self.assertFalse(report['blocks_L1'])
        self.assertEqual(self.sent,[])

    def test_native_cycle_receipt_reads_precede_durable_feedback_and_bounded_outbox(self):
        import consume_feedback as F,result_delivery as D
        order=[]
        with patch.object(self.Refresh,'native_reconcile_results',side_effect=lambda *a,**k:(order.append('RESULT_GET')or{'complete':True})), \
             patch.object(self.Refresh,'native_reconcile_packages',side_effect=lambda *a,**k:(order.append('PACKAGE_GET')or{'complete':True})), \
             patch.object(self.Refresh,'_native_ack_pending',side_effect=lambda *a:order.append('ACK')), \
             patch.object(self.Refresh,'native_signed_get',side_effect=lambda *a,**k:(order.append('FEEDBACK_GET')or b'{}')), \
             patch.object(F,'transport_cursor',return_value={'fetch_cursor':0,'remote_ack_cursor':0}), \
             patch.object(F,'validate_transport_page',return_value={'ack_cursor':0}), \
             patch.object(F,'receive_transport_page',side_effect=lambda *a,**k:(order.append('DURABLE')or{'events':0,'has_more':False})), \
             patch.object(self.Refresh,'native_replay_saved_result',return_value=None), \
             patch.object(D,'upload_once',side_effect=lambda *a,**k:order.append('LIGHT_POST')), \
             patch.object(self.Refresh,'native_prepare_h9_package',return_value={}), \
             patch.object(self.Refresh,'native_upload_h9_package',side_effect=lambda *a,**k:order.append('PACKAGE_POST')):
            self.Refresh.native_cycle(self.root,signer=self.signer,opener_factory=self.opener)
        self.assertEqual(order,['RESULT_GET','PACKAGE_GET','ACK','FEEDBACK_GET','DURABLE','ACK','LIGHT_POST','PACKAGE_POST'])


class NativeBO1SharedUpload(unittest.TestCase):
    """Finite BO1 shared reconcile/upload, not just package preparation.

    Only synthetic fixture keys sign these inert ASGI inputs. No production
    archive, real key, frozen research or remote service is modified.
    """
    transport_param='BO1'
    setUp=NativeH9PackageTransport.setUp
    opener=NativeH9PackageTransport.opener
    open=NativeH9PackageTransport.open
    due=NativeH9PackageTransport.due
    count=NativeH9PackageTransport.count
    upload=NativeH9PackageTransport.upload
    reconcile=NativeH9PackageTransport.reconcile

    test_bo1_real_signature_unique_receive=NativeH9PackageTransport.test_real_signature_unique_receive_and_confirmed_row_never_posts_again
    test_bo1_unknown_receipt_get_precedes_same_archive_replay=NativeH9PackageTransport.test_thirty_minute_old_never_received_archive_replays_only_after_exact_signed_404
    test_bo1_received_lost_reply_get_without_second_post=NativeH9PackageTransport.test_received_lost_reply_uses_exact_receipt_get_without_second_post
    test_bo1_expired_absent_not_resigned=NativeH9PackageTransport.test_absent_expired_package_is_held_and_never_resigned_or_reposted
    test_bo1_known_receipt_after_expiry=NativeH9PackageTransport.test_known_receipt_survives_admission_expiry_without_resigning
    test_bo1_ambiguous_404_is_not_absence=NativeH9PackageTransport.test_ambiguous_404_and_wrong_post_receipt_hold_before_any_replay

    def test_valid_original_upload_identity_does_not_use_current_runtime_or_strategy_renderer(self):
        with patch.object(R,'native_h9_context',side_effect=AssertionError('NO_CURRENT_CONTEXT')), \
             patch.object(R,'loaded_execution',side_effect=AssertionError('NO_CURRENT_EXECUTION')), \
             patch.object(R,'_native_h9_strategy',side_effect=AssertionError('NO_CURRENT_STRATEGY')), \
             patch.object(Gate,'require_pass',side_effect=AssertionError('NO_REANALYSIS')):
            self.assertEqual(len(self.Refresh._native_package_rows(self.root)),1)

    def test_rebound_frozen_source_hash_still_must_equal_original_signed_archive(self):
        frozen=S.load(self.frozen_path);plan=frozen['native_h9_plan'];plan['strategy_source']+='\n# FOREIGN FROZEN COPY\n'
        plan['strategy_sha256']=S.digest(plan['strategy_source'].encode());S.atomic(self.frozen_path,frozen)
        result=S.load(self.item/'result.json');result['frozen_h9_manifest_ref']['sha256']=S.file_hash(self.frozen_path)
        result['input_binding']['strategy_sha256']=plan['strategy_sha256'];S.atomic(self.item/'result.json',result)
        row=S.load(self.path);row['native_h9_result_sha256']=S.file_hash(self.item/'result.json');S.atomic(self.path,row)
        with self.assertRaisesRegex(ValueError,'native_h9_package_strategy_changed'):
            self.Refresh._native_package_rows(self.root)
        self.assertEqual(self.upload()['state'],'PACKAGE_UPLOAD_REPAIR_REQUIRED');self.assertEqual(self.sent,[])

    def test_wrong_archive_strategy_class_rejects_before_signature_or_send(self):
        archive=self.root/'packages'/(self.pid+'.zip')
        with zipfile.ZipFile(archive)as z:parts={n:z.read(n)for n in z.namelist()}
        manifest=json.loads(parts['manifest.json']);manifest['strategy_class']='QFThinP1'
        unsigned={k:v for k,v in manifest.items()if k!='signature'}
        parts['manifest.json']=self.F.canonical(manifest)
        with zipfile.ZipFile(archive,'w')as z:
            for n,raw in parts.items():z.writestr(n,raw)
        row=S.load(self.path);row.update(archive_sha256=S.file_hash(archive),manifest_sha256=S.digest(self.F.canonical(unsigned)))
        S.atomic(self.path,row)
        with self.assertRaisesRegex(ValueError,'native_h9_package_manifest_identity'):
            self.Refresh._native_package_rows(self.root)
        self.assertEqual(self.upload()['state'],'PACKAGE_UPLOAD_REPAIR_REQUIRED')
        self.assertFalse(self.reconcile()['complete']);self.assertEqual(self.sent,[]);self.assertEqual(self.reads,[])

    def test_cross_row_param_result_class_and_frozen_markers_reject_before_http(self):
        row=S.load(self.path);original=(self.item/'result.json').read_bytes();frozen=self.frozen_path.read_bytes()
        for param in ('P1','MR1','BO2'):
            S.atomic(self.path,dict(row,param_id=param))
            self.assertEqual(self.upload()['state'],'PACKAGE_UPLOAD_REPAIR_REQUIRED')
            self.assertFalse(self.reconcile()['complete'])
        S.atomic(self.path,row)
        for field,value in [('param_id','P1'),('strategy_class','QFThinP1')]:
            changed=json.loads(original);changed[field]=value;S.atomic(self.item/'result.json',changed)
            S.atomic(self.path,dict(row,native_h9_result_sha256=S.file_hash(self.item/'result.json')))
            self.assertEqual(self.upload()['state'],'PACKAGE_UPLOAD_REPAIR_REQUIRED')
        (self.item/'result.json').write_bytes(original);S.atomic(self.path,row)
        for layer in ('identity','plan'):
            for field,value in R._native_h9_arm_fields('breakout_none').items():
                changed=json.loads(frozen)
                identity=changed['identity']if layer=='identity'else changed['native_h9_plan']['identity']
                identity[field]='FOREIGN'
                self.frozen_path.write_bytes(S.canonical(changed)+b'\n')
                self.assertEqual(self.upload()['state'],'PACKAGE_UPLOAD_REPAIR_REQUIRED')
                self.assertFalse(self.reconcile()['complete'])
        self.frozen_path.write_bytes(frozen)
        self.assertEqual(len(self.Refresh._native_package_rows(self.root)),1)
        self.assertEqual(self.sent,[]);self.assertEqual(self.reads,[])

    def test_self_consistent_frozen_marker_change_cannot_become_an_allowed_arm(self):
        # Rebind the nonauthority synthetic hashes too: rejection must include
        # the actual four frozen marker values, not merely a stale-file hash.
        old=json.loads(self.frozen_path.read_bytes());result=S.load(self.item/'result.json');row=S.load(self.path)
        for key in R._native_h9_arm_fields('breakout_none'):
            frozen=copy.deepcopy(old);frozen['identity'][key]='FOREIGN';frozen['native_h9_plan']['identity'][key]='FOREIGN'
            version=S.digest(frozen['identity']);plan=frozen['native_h9_plan'];plan_id=S.digest(plan['identity'])
            frozen['version']=version;plan.update(native_h9_version=version,plan_id=plan_id,continuing_plan_id=plan_id)
            plan['binding'].update(input_version=version,native_h9_version=version)
            path=self.root/'freeze/native_h9_inputs'/version/'MANIFEST.json';S.atomic(path,frozen)
            r=copy.deepcopy(result);r.update(native_h9_version=version,local_plan_id=plan_id,continuing_plan_id=plan_id)
            r['input_binding'].update(input_version=version,native_h9_version=version)
            r['frozen_h9_manifest_ref']={'path':str(path.relative_to(self.root)),'sha256':S.file_hash(path)}
            with self.assertRaisesRegex(ValueError,'frozen_parameter_identity'):
                self.Refresh._native_package_frozen_plan(self.root,dict(row,native_h9_version=version),r,'BO1')


if __name__ == '__main__': unittest.main()
