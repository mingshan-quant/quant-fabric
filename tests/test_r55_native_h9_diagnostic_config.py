"""Synthetic original-format contracts only; no FT/order/production execution."""
from pathlib import Path
import copy,json,os,shutil,subprocess,sys,unittest,zipfile
from unittest.mock import patch
REPO=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(REPO/'tests'),str(REPO/'core/producer'),str(REPO/'producer'),str(REPO/'core/runner'),str(REPO)]
import test_r55_native_h9_node_analysis as F
import analysis_gate_v1 as G
import node_runtime_v1 as N
import research_item as Core
import supply_core as S
from producer import runtime_context_v1 as R
POLICY=G.NATIVE_H9_DIAGNOSTIC_POLICY
MARKERS={'native_h9_arm':'breakout_none','analysis_config_policy':POLICY,'param_id':'BO1','strategy_class':'QFThinBO1'}


class DiagnosticConfig(unittest.TestCase):
    def base(self):
        return {'dry_run':True,'stake_amount':200.0,'available_capital':1000.0,'dry_run_wallet':1000.0,
                'fee':0.0005,'timeframe':'1h','datadir':'/synthetic/frozen/data',
                'exchange':{'pair_whitelist':['ETH/USDT:USDT']}}

    def test_only_available_capital_is_removed_and_original_bytes_unchanged(self):
        cfg=self.base();before=S.canonical(cfg);derived,proof=G.native_h9_diagnostic_config(
            cfg,analysis_config_policy=POLICY,strategy='QFThinBO1')
        self.assertEqual(S.canonical(cfg),before)
        self.assertEqual(derived,{k:v for k,v in cfg.items()if k!='available_capital'})
        self.assertEqual(proof['base_execution_config_sha256'],S.digest(before+b'\n'))
        self.assertEqual(proof['analysis_config_sha256'],S.digest(S.canonical(derived)+b'\n'))
        self.assertEqual(proof['removed_fields'],{'available_capital':1000.0})
        self.assertEqual(proof['official_source_sha256'],G.NATIVE_H9_DIAGNOSTIC_SOURCE_PINS)
        self.assertFalse(proof['economic_backtest_config_changed']);self.assertTrue(proof['diagnostic_only'])
        derived['exchange']['pair_whitelist']=[]
        self.assertEqual(cfg,self.base())

    def test_policy_class_missing_capital_and_non_TEST_refuse(self):
        for marker,strategy in ((None,'QFThinBO1'),(POLICY,'QFThinP1'),('arbitrary','QFThinBO1'),(POLICY,'AnyStrategy')):
            with self.assertRaises(ValueError):G.native_h9_diagnostic_config(self.base(),analysis_config_policy=marker,strategy=strategy)
        for change in ('missing','nonfinite','LIVE'):
            cfg=self.base()
            if change=='missing':cfg.pop('available_capital')
            elif change=='nonfinite':cfg['available_capital']=float('nan')
            else:cfg['dry_run']=False
            with self.assertRaises(ValueError):G.native_h9_diagnostic_config(cfg,analysis_config_policy=POLICY,strategy='QFThinBO1')

    def test_legacy_argv_is_unchanged_and_new_two_stages_use_one_fixed_path(self):
        cfg=self.base();root=Path('/synthetic');interval='20250601-20260228'
        args=G.native_h9_argv(root,'1','lookahead',cfg,interval)
        self.assertEqual(args,['-m','freqtrade','lookahead-analysis','--config','/synthetic/items/1/execution/config.json',
            '--datadir',cfg['datadir'],'--data-format-ohlcv','json','--userdir','/synthetic/items/1/stages/lookahead/user_data',
            '--strategy-path','/synthetic/items/1/execution/strategies','--strategy','QFThinP1','--timeframe','1h',
            '--timerange',interval,'--lookahead-analysis-exportfilename','/synthetic/items/1/lookahead.csv'])
        for tag in ('lookahead','recursive'):
            argv=G.native_h9_argv(root,'1',tag,cfg,interval,analysis_config_policy=POLICY,strategy='QFThinBO1')
            self.assertEqual(argv[argv.index('--config')+1],'/synthetic/items/1/execution/config_analysis.json')
            self.assertEqual(argv[argv.index('--strategy')+1],'QFThinBO1')
            self.assertNotIn('--minimum-trade-amount',argv);self.assertNotIn('--stake-amount',argv)
        for marker,strategy in ((POLICY,'QFThinP1'),(None,'QFThinBO1'),('other','QFThinBO1'),(POLICY,'../../strategy')):
            with self.assertRaises(ValueError):G.native_h9_argv(root,'1','lookahead',cfg,interval,analysis_config_policy=marker,strategy=strategy)
        with self.assertRaises(ValueError):G.native_h9_argv(root,'../1','recursive',cfg,interval,analysis_config_policy=POLICY,strategy='QFThinBO1')

    def test_partial_or_cross_arm_frozen_markers_refuse(self):
        plan={'identity':dict(MARKERS),'param_id':'BO1'}
        self.assertEqual(N._native_h9_parameters(plan,{'param_id':'BO1'}),('BO1','QFThinBO1',POLICY))
        for field in MARKERS:
            wrong=copy.deepcopy(plan);wrong['identity'].pop(field)
            with self.assertRaises(ValueError):N._native_h9_parameters(wrong)
        with self.assertRaises(ValueError):N._native_h9_parameters(plan,{'param_id':'P1'})
        wrong=copy.deepcopy(plan);wrong['identity']['strategy_class']='QFThinP1'
        with self.assertRaises(ValueError):N._native_h9_parameters(wrong)
        self.assertEqual(N._native_h9_parameters({'identity':{},'param_id':'P1'}),('P1','QFThinP1',None))


class BO1Originals(unittest.TestCase):
    scope=F.NativeH9Originals.scope
    config_for=F.NativeH9Originals.config_for
    run_worker=F.NativeH9Originals.run_worker
    sync_result=F.NativeH9Originals.sync_result

    def setUp(self):
        F.NativeH9Originals.setUp(self)
        self.config.update(stake_amount=200.0,available_capital=1000.0,dry_run_wallet=1000.0)
        S.atomic(self.cfg,self.config);self.job['config_sha256']=S.file_hash(self.cfg)
        self.strategy=self.strategy.replace('QFThinP1','QFThinBO1')
        self.plan.update(strategy_source=self.strategy,param_id='BO1')
        self.plan['identity'].update(MARKERS)
        self.job.update(param_id='BO1',strategy_sha256=S.digest(self.strategy.encode()))
        self.csv_body=self.csv_body.replace('QFThinP1','QFThinBO1')
        frozen=self.root/self.context['frozen_h9_manifest_ref']['path'];S.atomic(frozen,self.plan)
        self.context['frozen_h9_manifest_ref']['sha256']=S.file_hash(frozen)
        S.atomic(self.root/'state/continuation.json',{'supply':{'version':S.VERSION,'jobs':[self.job],'last_batch':None}})

    def fake_core(self,argv,tag,item_dir,*,on_running,auxiliary_limits):
        # Reuse original-format synthetic receipts, selecting the frozen BO1
        # class in report/member names rather than disguising BO1 as P1.
        result=F.NativeH9Originals.fake_core(self,argv,tag,item_dir,on_running=on_running,auxiliary_limits=auxiliary_limits)
        if tag not in ('lookahead','recursive'):
            path=Path(result['artifacts'][0]['path'])
            with zipfile.ZipFile(path)as z:rows=[(n,z.read(n))for n in z.namelist()]
            with zipfile.ZipFile(path,'w')as z:
                for name,raw in rows:
                    if name=='report.json':
                        report=json.loads(raw);v=report['strategy'].pop('QFThinP1');v['strategy_name']='QFThinBO1'
                        report['strategy']['QFThinBO1']=v;raw=S.canonical(report)
                    z.writestr(name.replace('QFThinP1','QFThinBO1'),raw)
            result['artifacts'][0].update(bytes=path.stat().st_size,sha256=S.file_hash(path))
            cp=Path(item_dir)/(tag+'.execution.json');receipt=S.load(cp);receipt['result']=result;S.atomic(cp,receipt)
        return result

    def validate(self,result):
        with self.scope():return N.validate_native_h9_result(self.root,self.job,result,self.context,Core)

    def test_actual_worker_contract_7_economic_plus2_diagnostic_same_binding(self):
        before=self.cfg.read_bytes();rc,result=self.run_worker();self.assertEqual(rc,0)
        self.assertEqual(self.cfg.read_bytes(),before)
        base=S.load(self.item/'execution/config.json');diag=S.load(self.item/'execution/config_analysis.json')
        self.assertEqual(base['stake_amount'],200.0);self.assertEqual(base['available_capital'],1000.0);self.assertEqual(base['fee'],0.0005)
        self.assertEqual(diag,{k:v for k,v in base.items()if k!='available_capital'})
        self.assertEqual(result['param_id'],'BO1');self.assertEqual(result['strategy_class'],'QFThinBO1')
        self.assertTrue((self.item/'execution/strategies/qfthin_bo1.py').exists());self.assertFalse((self.item/'execution/strategies/qfthin_p1.py').exists())
        self.assertEqual(result['actual_execution_config_sha256'],S.file_hash(self.item/'execution/config.json'))
        self.assertEqual(result['actual_analysis_config_sha256'],S.file_hash(self.item/'execution/config_analysis.json'))
        invocations=[S.load(self.item/(t+'.execution.json'))['invocation']for t in ('lookahead','recursive')]
        self.assertEqual(invocations[0]['input_binding'],invocations[1]['input_binding'])
        for inv in invocations:
            self.assertEqual(inv['argv'][inv['argv'].index('--config')+1],str(self.item/'execution/config_analysis.json'))
            self.assertEqual(inv['input_binding']['actual_execution_config_sha256'],result['actual_analysis_config_sha256'])
            self.assertEqual(inv['input_binding']['analysis_config_normalization'],result['analysis_config_normalization'])
            self.assertEqual(inv['input_binding']['analysis_config_normalization']['base_execution_config_sha256'],result['actual_execution_config_sha256'])
        for t in ('main','cost2x','wf1','wf2','wf3','wf4','wf5'):
            inv=S.load(self.item/(t+'.execution.json'))['invocation'];p=Path(inv['argv'][inv['argv'].index('--config')+1])
            self.assertEqual(p.name,'config_cost2x.json'if t=='cost2x'else'config.json')
            self.assertNotIn('analysis_config_normalization',inv['input_binding'])
            self.assertEqual(S.load(p)['available_capital'],1000.0);self.assertEqual(S.load(p)['stake_amount'],200.0)
        self.assertEqual(self.validate(result),result)
        with self.scope():self.assertEqual(G.require_pass(self.root,result)['lookahead'],'PASS')

    def test_changed_derived_config_or_readded_capital_refuses(self):
        _,result=self.run_worker();p=self.item/'execution/config_analysis.json';original=p.read_bytes()
        for key,value in [('available_capital',1000.0),('fee',0.0),('stake_amount',10000.0)]:
            cfg=json.loads(original);cfg[key]=value;S.atomic(p,cfg)
            with self.assertRaisesRegex(ValueError,'diagnostic_config_changed'):self.validate(result)
            p.write_bytes(original)

    def test_rebound_analysis_argv_cannot_mix_economic_config_or_arbitrary_path(self):
        _,result=self.run_worker();p=self.item/'lookahead.local_intent.json';old=p.read_bytes()
        for path in (self.item/'execution/config.json',self.root/'arbitrary.json'):
            intent=json.loads(old);argv=intent['core_invocation']['argv'];argv[argv.index('--config')+1]=str(path)
            S.atomic(p,intent);changed=copy.deepcopy(result);changed['lookahead']['intent_sha256']=S.file_hash(p)
            with self.assertRaisesRegex(ValueError,'stage_original_pins'):self.validate(changed)
        p.write_bytes(old)

    def test_no_lower_minimum_no_bias_or_table_override(self):
        _,result=self.run_worker();row=copy.deepcopy(result['lookahead']);csv=self.item/'lookahead.csv'
        csv.write_text(self.csv_body.replace(',21,',',10,'));pin={'path':str(csv),'bytes':csv.stat().st_size,'sha256':S.file_hash(csv)}
        row['analysis_artifacts']=[pin];row['core_result']['artifacts']=[pin]
        self.assertEqual(G.native_h9_analysis_conclusion(self.root,'1','lookahead',row,analysis_config_policy=POLICY,strategy='QFThinBO1'),'UNKNOWN')
        csv.write_text(self.csv_body.replace('QFThinBO1','QFThinP1'));pin.update(bytes=csv.stat().st_size,sha256=S.file_hash(csv))
        self.assertEqual(G.native_h9_analysis_conclusion(self.root,'1','lookahead',row,analysis_config_policy=POLICY,strategy='QFThinBO1'),'UNKNOWN')
        row=copy.deepcopy(result['recursive']);stdout=self.item/'recursive.stdout.txt'
        stdout.write_text(self.rec_body+'Recursive Analysis\nema_slow 0.000%\n');row['stdout_sha256']=row['core_result']['stdout_sha256']=S.file_hash(stdout)
        self.assertEqual(G.native_h9_analysis_conclusion(self.root,'1','recursive',row,analysis_config_policy=POLICY,strategy='QFThinBO1'),'UNKNOWN')

    def test_missing_policy_or_wrong_class_cannot_reclassify_completed_result(self):
        _,result=self.run_worker()
        for field in ('analysis_config_policy','strategy_class'):
            plan=copy.deepcopy(self.plan);plan['identity'].pop(field)
            with self.assertRaises(ValueError):N._native_h9_parameters(plan,self.job)
        changed=copy.deepcopy(result);changed['strategy_class']='QFThinP1'
        with self.assertRaisesRegex(ValueError,'result_scope'):self.validate(changed)


class LegacyMapping(unittest.TestCase):
    def test_existing_P1_worker_never_writes_diagnostic_config_or_metadata(self):
        f=F.NativeH9Originals('test_seven_plus_two_original_stages_once_and_one_final_result');f.setUp();self.addCleanup(f.doCleanups)
        _,result=f.run_worker()
        self.assertFalse((f.item/'execution/config_analysis.json').exists())
        self.assertNotIn('analysis_config_normalization',result);self.assertNotIn('actual_analysis_config_sha256',result)
        for tag in ('lookahead','recursive'):
            inv=S.load(f.item/(tag+'.execution.json'))['invocation']
            self.assertEqual(Path(inv['argv'][inv['argv'].index('--config')+1]).name,'config.json')
            self.assertEqual(inv['argv'][inv['argv'].index('--strategy')+1],'QFThinP1')
            self.assertNotIn('analysis_config_normalization',inv['input_binding'])

    def test_loaded_actual_new_helpers_defaults_literals_and_main_replacement_refuse(self):
        f=F.NativeH9Plan('test_freeze_is_inactive_and_byte_preserving');f.setUp();self.addCleanup(f.doCleanups)
        version=f.freeze();R.preregister_native_h9(f.root,version);files={}
        for name in N.SOURCE_FILES+N.LOCAL_EXTRAS:
            target=name.removeprefix('core/')if name.startswith('core/')else'dashboard/PIPELINE.md'if name=='PIPELINE.md'else name
            path=f.root/target;path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(REPO/name,path)
            files[target]={'bytes':path.stat().st_size,'sha256':S.file_hash(path),'mode':'100644'}
        manifest={'source_commit':'1'*40,'source_tag':'r55-mini-inert-diagnostic','files':files}
        S.atomic(f.root/'NODE_SOURCE_MANIFEST.json',manifest)
        env=dict(os.environ,QF_NATIVE_SOURCE_COMMIT='1'*40,QF_NATIVE_SOURCE_TAG=manifest['source_tag'],
            QF_NODE_SOURCE_MANIFEST_SHA256=S.file_hash(f.root/'NODE_SOURCE_MANIFEST.json'),QF_NATIVE_ENGINE_IMAGE=R.ENGINE_IMAGE,
            QF_THIN_ROOT=str(f.root),QF_THIN_PYTHON=str(Path(sys.executable).resolve()))
        code="""import pathlib,sys,types,copy
r=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(r/'producer'),str(r/'runner'),str(r)]
from producer import runtime_context_v1 as R
import research_item as Core,node_runtime_v1 as Node,analysis_gate_v1 as Gate
R.loaded_execution(r,Core,native_h9=True)
for module,name in ((Node,'_native_h9_parameters'),(Node,'_native_h9_analysis_config'),
                    (Gate,'_native_h9_analysis_scope'),(Gate,'native_h9_diagnostic_config')):
 old=getattr(module,name);ns={}
 exec(compile('def replacement(*a,**k): return None',module.__file__,'exec'),ns)
 setattr(module,name,ns['replacement'])
 try:R.loaded_execution(r,Core,native_h9=True)
 except ValueError as e:assert str(e)=='local_loaded_function_changed',str(e)
 else:raise AssertionError('new helper memory replacement accepted')
 setattr(module,name,old)
defaults=Gate.native_h9_argv.__kwdefaults__.copy()
Gate.native_h9_argv.__kwdefaults__['strategy']='QFThinBO1'
try:R.loaded_execution(r,Core,native_h9=True)
except ValueError as e:assert str(e)=='local_loaded_function_changed',str(e)
else:raise AssertionError('new default mutation accepted')
Gate.native_h9_argv.__kwdefaults__=defaults
pins=copy.deepcopy(Gate.NATIVE_H9_DIAGNOSTIC_SOURCE_PINS)
Gate.NATIVE_H9_DIAGNOSTIC_SOURCE_PINS['freqtrade/wallets.py']='0'*64
try:R.loaded_execution(r,Core,native_h9=True)
except ValueError as e:assert str(e)=='local_loaded_literal_changed',str(e)
else:raise AssertionError('normalization source pin mutation accepted')
Gate.NATIVE_H9_DIAGNOSTIC_SOURCE_PINS=pins
original=sys.modules['__main__'];main=types.ModuleType('__main__');main.__file__=str(r/'producer/node_runtime_v1.py')
source=pathlib.Path(main.__file__).read_text().replace("if __name__=='__main__':raise SystemExit(main())",'')
sys.modules['__main__']=main;exec(compile(source,main.__file__,'exec'),main.__dict__)
R.loaded_execution(r,Core,native_h9=True)
ns={};exec(compile('def replacement(*a,**k): return None',main.__file__,'exec'),ns);main._native_h9_parameters=ns['replacement']
try:R.loaded_execution(r,Core,native_h9=True)
except ValueError as e:assert str(e)=='local_loaded_function_changed',str(e)
else:raise AssertionError('actual main helper replacement accepted')
sys.modules['__main__']=original
print('NEW_DIAGNOSTIC_LOADED_OBJECTS_REFUSAL_PASS')
"""
        run=subprocess.run([sys.executable,'-I','-B',*(['-O']if sys.flags.optimize else[]),'-c',code,str(f.root)],
            env=env,capture_output=True,timeout=25)
        self.assertEqual(run.returncode,0,run.stderr.decode());self.assertIn(b'NEW_DIAGNOSTIC_LOADED_OBJECTS_REFUSAL_PASS',run.stdout)


if __name__=='__main__':unittest.main(verbosity=2)
