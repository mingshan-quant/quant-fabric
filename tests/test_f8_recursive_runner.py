"""Source-pinned child injection rejects source and invocation substitution."""
import copy,hashlib,json,os,pathlib,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import research_item as Core

class F8Runner(unittest.TestCase):
 def installed_package(self,root):
  package=root/'producer/__init__.py';package.parent.mkdir();package.write_text('SOURCE="pinned"\n')
  manifest=root/'NODE_SOURCE_MANIFEST.json'
  manifest.write_text(json.dumps({'files':{'producer/__init__.py':{'sha256':hashlib.sha256(package.read_bytes()).hexdigest()}}}))
  bound=patch.dict(os.environ,{'QF_NODE_SOURCE_MANIFEST_SHA256':hashlib.sha256(manifest.read_bytes()).hexdigest(),
                               'QF_LOCAL_RESEARCH_ONLY':'1'})
  bound.start()
  self.addCleanup(bound.stop)
  return package
 def test_generic_recursive_auxiliary_guard_is_narrow(self):
  tag='generic_recursive_1795824000000';args=['-m','freqtrade','recursive-analysis']
  binding={'fine_analysis_execution':True,'stage_tag':tag,'generic_analysis_adapter':{}}
  limits={'wall_seconds':None,'cpu_seconds':None}
  self.assertTrue(Core._fine_auxiliary_allowed(binding,args,tag,limits,True))
  for changed in (dict(binding,stage_tag='other'),dict(binding,fine_analysis_execution=False),
                  dict(binding,generic_analysis_adapter=None)):
   self.assertFalse(Core._fine_auxiliary_allowed(changed,args,tag,limits,True))
  self.assertFalse(Core._fine_auxiliary_allowed(binding,['-m','freqtrade','lookahead-analysis'],tag,limits,True))
  self.assertFalse(Core._fine_auxiliary_allowed(binding,args,tag,limits,False))
  self.assertFalse(Core._fine_auxiliary_allowed(binding,args,tag,{'wall_seconds':1,'cpu_seconds':None},True))
 def test_generic_recursive_reaches_original_guard_without_spawn(self):
  tag='generic_recursive_1795824000000';args=['-m','freqtrade','recursive-analysis']
  binding={'fine_analysis_execution':True,'stage_tag':tag,'generic_analysis_adapter':{},
   'configured_test_profile':'R55_CONFIGURED_STUDY_TEST_V1','configured_plan_id':'c'*64,
   'attempt_id':'a'*64,'candidate_hash':'b'*64}
  with tempfile.TemporaryDirectory() as item,patch.object(Core,'INPUT_BINDING',binding,create=True),\
       patch.object(Core,'HISTORICAL_JOB',None),patch.object(Core,'HAVE_PSUTIL',True),\
       patch.object(Core,'observation_command',return_value=args),\
       patch.object(Core,'_cpu_budget_bound',side_effect=RuntimeError('REACHED_AFTER_GUARD')),\
       patch.object(Core.subprocess,'Popen') as launch:
   with self.assertRaisesRegex(RuntimeError,'REACHED_AFTER_GUARD'):
    Core.run_freqtrade(args,tag,item,auxiliary_limits={'wall_seconds':None,'cpu_seconds':None})
   launch.assert_not_called()
 def test_pinned_child_and_tamper_boundaries(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();item=root/'items'/'1';strategy=item/'execution'/'strategies';strategy.mkdir(parents=True)
   name='QFThinNR0123456789abcdef';source=strategy/'qfthin_nr0123456789abcdef.py';source.write_text('pass\n')
   package=self.installed_package(root)
   stage=item/'stages'/'recursive';stage.mkdir(parents=True)
   paths=[]
   for namepart in ('expression_inputs_v1','expression_snapshot_v1','expression_b_structural_v1','expression_f8_recursive_proof_v1','expression_f8_recursive_child_v1'):
    p=package.parent/(namepart+'.py');p.write_text('def install(c): print("CHILD_OK")\n' if namepart.endswith('child_v1') else 'pass\n');data=p.read_bytes();paths.append({'path':str(p),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
   funding=root/'research_funding_clock.py';funding.write_text('def run(contract): print("FUNDING_OK")\n');data=funding.read_bytes();fund={'path':str(funding),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'contract':{'method':'RAW_MS_FUNDING_EXIT_ENTRY_V1','pairs':{}}}
   clock=1768431600000;contract={'data_root':str(root),'clock_ms':clock,'strategy_path':str(source),'strategy_sha256':'c'*64,'candidate_hash':'a'*64,'attempt_id':'b'*64}
   binding={'candidate_hash':'a'*64,'attempt_id':'b'*64,'stage_tag':'f8_recursive_'+str(clock),'research_funding_clock':fund,'f8_recursive_adapter':{'modules':paths,'contract':contract}}
   args=['-m','freqtrade','recursive-analysis','--datadir',str(root),'--strategy-path',str(strategy),'--strategy',name,'--timerange',str(clock//1000-200*3600)+'-'+str(clock//1000+3600),'--startup-candle','192','199','256','288','312']
   command=Core.observation_command(args,item,binding);self.assertEqual(command[0],'-c')
   completed=subprocess.run([sys.executable,'-I','-B',*command],cwd=stage,capture_output=True,text=True);self.assertEqual(completed.returncode,0,completed.stderr);self.assertIn('CHILD_OK',completed.stdout);self.assertIn('FUNDING_OK',completed.stdout)
   altered=copy.deepcopy(binding);altered['f8_recursive_adapter']['contract']['attempt_id']='d'*64
   with self.assertRaisesRegex(ValueError,'f8_child_runner_contract'):Core.observation_command(args,item,altered)
   badargs=list(args);badargs[badargs.index('--timerange')+1]='1-2'
   with self.assertRaisesRegex(ValueError,'f8_child_runner_arguments'):Core.observation_command(badargs,item,binding)
   Path(paths[-1]['path']).write_text('changed\n')
   with self.assertRaisesRegex(ValueError,'f8_child_runner_source'):Core.observation_command(args,item,binding)
   completed=subprocess.run([sys.executable,'-I','-B',*command],cwd=stage,capture_output=True,text=True);self.assertNotEqual(completed.returncode,0);self.assertIn('f8_child_runner_source',completed.stderr)
 def test_analysis_adapter_pinned_mode_and_clock(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();item=root/'items'/'1';strategy=item/'execution'/'strategies';strategy.mkdir(parents=True)
   strategy_name='QFThinNR0123456789abcdef';source=strategy/'qfthin_nr0123456789abcdef.py';source.write_text('pass\n')
   package=self.installed_package(root)
   stage=item/'stages'/'lookahead';stage.mkdir(parents=True)
   paths=[]
   for part in ('expression_inputs_v1','expression_snapshot_v1','expression_b_structural_v1','expression_f8_recursive_proof_v1','expression_f8_analysis_child_v1'):
    p=package.parent/(part+'.py');p.write_text('def install(c): print("ANALYSIS_CHILD_OK")\n' if part.endswith('child_v1') else 'pass\n');raw=p.read_bytes();paths.append({'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
   funding=root/'research_funding_clock.py';funding.write_text('def run(c): print("FUNDING_OK")\n');raw=funding.read_bytes();fund={'path':str(funding),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'contract':{'method':'RAW_MS_FUNDING_EXIT_ENTRY_V1','pairs':{}}}
   contract={'data_root':str(root),'strategy_path':str(source),'strategy_sha256':'c'*64,'candidate_hash':'a'*64,'attempt_id':'b'*64,'mode':'lookahead-analysis','timerange':'100-200'}
   binding={'candidate_hash':'a'*64,'attempt_id':'b'*64,'stage_tag':'lookahead','research_funding_clock':fund,'f8_analysis_adapter':{'modules':paths,'contract':contract}}
   args=['-m','freqtrade','lookahead-analysis','--datadir',str(root),'--strategy-path',str(strategy),'--strategy',strategy_name,'--timerange','100-200']
   command=Core.observation_command(args,item,binding)
   def run():
    return subprocess.run([sys.executable,'-I','-B',*command],cwd=stage,capture_output=True,text=True)
   done=run();self.assertEqual(done.returncode,0,done.stderr);self.assertIn('ANALYSIS_CHILD_OK',done.stdout)
   with patch.dict(os.environ,{'QF_NODE_SOURCE_MANIFEST_SHA256':'0'*64}):
    with self.assertRaisesRegex(ValueError,'f8_child_import_root_changed'):Core.observation_command(args,item,binding)
   original=package.read_bytes()
   package.write_text('raise AssertionError("unexpected package executed")\n')
   self.assertIn('f8_child_import_root_changed',run().stderr)
   package.unlink();outside=root/'alternate.py';outside.write_bytes(original);package.symlink_to(outside)
   with self.assertRaisesRegex(ValueError,'f8_child_import_root_changed'):Core.observation_command(args,item,binding)
   self.assertIn('f8_child_import_root_changed',run().stderr)
   package.unlink();package.write_bytes(original)
   wrong=copy.deepcopy(binding);wrong['f8_analysis_adapter']['contract']['mode']='recursive-analysis'
   with self.assertRaisesRegex(ValueError,'f8_child_runner_contract'):Core.observation_command(args,item,wrong)
   bad=list(args);bad[-1]='101-200'
   with self.assertRaisesRegex(ValueError,'f8_child_runner_arguments'):Core.observation_command(bad,item,binding)
   Path(paths[-1]['path']).write_text('tampered\n')
   with self.assertRaisesRegex(ValueError,'f8_child_runner_source'):Core.observation_command(args,item,binding)

class GenericActivityCore(unittest.TestCase):
 def test_generic_child_imports_only_the_bound_package_from_the_stage(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve()
   item=root/'items'/'1';strategy=item/'execution'/'strategies';strategy.mkdir(parents=True)
   stage=item/'stages'/'lookahead';stage.mkdir(parents=True)
   package=root/'producer'/'__init__.py';package.parent.mkdir();package.write_text('ORIGIN="PINNED"\n')
   name='QFThinNR0123456789abcdef';source=strategy/'qfthin_nr0123456789abcdef.py';source.write_text('pass\n')
   def pin(path):
    raw=path.read_bytes()
    return {'path':str(path),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
   modules=[]
   for part in ('expression_snapshot_v1','backtest_observation','expression_generic_analysis_child_v1'):
    path=package.parent/(part+'.py')
    path.write_text('def install(c):\n import producer\n print(producer.ORIGIN)\n' if part.endswith('child_v1') else 'pass\n')
    modules.append(pin(path))
   funding=package.parent/'research_funding_clock.py';funding.write_text('def run(c): print("FUNDING_OK")\n')
   contract={'candidate_hash':'a'*64,'attempt_id':'b'*64,'mode':'lookahead-analysis',
             'data_root':str(root),'timerange':'100-200','strategy_path':str(source)}
   binding={'candidate_hash':'a'*64,'attempt_id':'b'*64,'stage_tag':'lookahead',
            'research_funding_clock':dict(pin(funding),contract={'method':'RAW_MS_FUNDING_EXIT_ENTRY_V1','pairs':{}}),
            'generic_analysis_adapter':{'modules':modules,'contract':contract}}
   args=['-m','freqtrade','lookahead-analysis','--datadir',str(root),'--strategy-path',str(strategy),
         '--strategy',name,'--timerange','100-200']
   def execute(command):
    return subprocess.run([sys.executable,'-I','-B',*command],cwd=stage,capture_output=True,text=True)
   legacy=execute(Core.observation_command(args,item,binding))
   self.assertIn("No module named 'producer'",legacy.stderr)
   binding['generic_analysis_adapter']['package_sha256']=pin(package)['sha256']
   command=Core.observation_command(args,item,binding)
   result=execute(command);self.assertEqual(result.returncode,0,result.stderr)
   self.assertEqual(result.stdout.splitlines(),['PINNED','FUNDING_OK'])
   outside=root/modules[0]['path'].split('/')[-1];outside.write_bytes(Path(modules[0]['path']).read_bytes())
   changed=copy.deepcopy(binding);changed['generic_analysis_adapter']['modules'][0]=pin(outside)
   with self.assertRaisesRegex(ValueError,'generic_child_runner_source'):Core.observation_command(args,item,changed)
   package.write_text('raise AssertionError("untrusted package executed")\n')
   with self.assertRaisesRegex(ValueError,'generic_child_import_root_changed'):Core.observation_command(args,item,binding)
   self.assertIn('generic_child_import_root_changed',execute(command).stderr)
   package.unlink();package.symlink_to(outside)
   self.assertIn('generic_child_import_root_changed',execute(command).stderr)

 def test_five_module_actual_core_contract_and_negative(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();item=root/'item';strategy=item/'execution/strategies';strategy.mkdir(parents=True);name='QFThinNR0123456789abcdef';src=strategy/'qfthin_nr0123456789abcdef.py';src.write_text('pass\n')
   parts=('expression_snapshot_v1','backtest_observation','expression_inputs_v1','expression_generic_activity_v1','expression_generic_analysis_child_v1');pins=[]
   for part in parts:
    p=root/(part+'.py');p.write_text('def install(c): print("GENERIC_CHILD_OK")\n' if part.endswith('analysis_child_v1') else 'pass\n');raw=p.read_bytes();pins.append({'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
   fund=root/'research_funding_clock.py';fund.write_text('def run(c): print("FUNDING_OK")\n');raw=fund.read_bytes();fp={'path':str(fund),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'contract':{'method':'RAW_MS_FUNDING_EXIT_ENTRY_V1','pairs':{}}}
   c={'data_root':str(root),'packet_path':str(root/'packet.json'),'packet_sha256':'d'*64,'strategy_path':str(src),'strategy_sha256':'c'*64,'candidate_hash':'a'*64,'attempt_id':'b'*64,'mode':'lookahead-analysis','timerange':'100-200','activity_path':str(root/'activity.gz'),'activity_sha256':'e'*64,'original_futures_dir':str(root/'futures')}
   binding={'candidate_hash':'a'*64,'attempt_id':'b'*64,'stage_tag':'lookahead','research_funding_clock':fp,'generic_analysis_adapter':{'modules':pins,'contract':c}}
   args=['-m','freqtrade','lookahead-analysis','--datadir',str(root),'--strategy-path',str(strategy),'--strategy',name,'--timerange','100-200']
   cmd=Core.observation_command(args,item,binding);result=subprocess.run([sys.executable,*cmd],capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr);self.assertIn('GENERIC_CHILD_OK',result.stdout)
   for mode in ('missing','reordered','extra','partial_activity','wrong_attempt'):
    bad=copy.deepcopy(binding)
    if mode=='missing':bad['generic_analysis_adapter']['modules'].pop()
    if mode=='reordered':bad['generic_analysis_adapter']['modules'][2:4]=reversed(bad['generic_analysis_adapter']['modules'][2:4])
    if mode=='extra':bad['generic_analysis_adapter']['modules'].append(pins[0])
    if mode=='partial_activity':del bad['generic_analysis_adapter']['contract']['activity_sha256']
    if mode=='wrong_attempt':bad['generic_analysis_adapter']['contract']['attempt_id']='f'*64
    with self.subTest(mode=mode),self.assertRaises(ValueError):Core.observation_command(args,item,bad)
   Path(pins[3]['path']).write_text('tampered\n')
   with self.assertRaises(ValueError):Core.observation_command(args,item,binding)

class GenericV4Core(unittest.TestCase):
 def test_original_core_binds_versioned_startups_and_modules(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();item=root/'items'/'1';strategy=item/'execution/strategies';strategy.mkdir(parents=True);package=root/'producer/__init__.py';package.parent.mkdir();package.write_text('');name='QFThinNR0123456789abcdef';src=strategy/'qfthin_nr0123456789abcdef.py';src.write_text('pass\n')
   parts=('expression_snapshot_v1','backtest_observation','expression_inputs_v1','expression_generic_activity_v1','expression_startup_identity_research_v1','expression_generic_analysis_child_v1');pins=[]
   for part in parts:
    p=root/(part+'.py');p.write_text('def install(c): print("V4_CHILD_OK")\n' if part.endswith('analysis_child_v1') else 'pass\n');raw=p.read_bytes();pins.append({'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
   fund=root/'research_funding_clock.py';fund.write_text('def run(c): print("FUNDING_OK")\n');raw=fund.read_bytes();fp={'path':str(fund),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'contract':{'method':'RAW_MS_FUNDING_EXIT_ENTRY_V1','pairs':{}}}
   clock=1795824000000;timerange=str(clock//1000-24*3600)+'-'+str(clock//1000+3600)
   c={'data_root':str(root),'packet_path':str(root/'packet.json'),'packet_sha256':'d'*64,'strategy_path':str(src),'strategy_sha256':'c'*64,'candidate_hash':'a'*64,'attempt_id':'b'*64,'mode':'recursive-analysis','timerange':timerange,'clock_ms':clock,'activity_path':str(root/'activity.gz'),'activity_sha256':'e'*64,'original_futures_dir':str(root/'futures'),'v4_startup':{'requested':[168,173,183,193]},'receipt_path':str(root/'receipt.json'),'receipt_sha256':'f'*64,'source_root':str(root),'package_sha256':hashlib.sha256(package.read_bytes()).hexdigest()}
   binding={'candidate_hash':'a'*64,'attempt_id':'b'*64,'stage_tag':'generic_recursive_'+str(clock),'research_funding_clock':fp,'generic_analysis_adapter':{'modules':pins,'contract':c}}
   args=['-m','freqtrade','recursive-analysis','--datadir',str(root),'--strategy-path',str(strategy),'--strategy',name,'--timerange',timerange,'--startup-candle','168','173','183','193']
   cmd=Core.observation_command(args,item,binding);stage=item/'stages/independent';stage.mkdir(parents=True);import os;env=dict(os.environ,PYTHONPATH='/nonexistent/polluted');result=subprocess.run([sys.executable,*cmd],cwd=stage,env=env,capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr);self.assertIn('V4_CHILD_OK',result.stdout)
   full=copy.deepcopy(binding);full['stage_tag']='recursive';del full['generic_analysis_adapter']['contract']['clock_ms']
   Core.observation_command(args,item,full)
   with self.assertRaises(ValueError):Core.observation_command(args[:-5],item,full)
   with self.assertRaises(ValueError):Core.observation_command(args[:-1]+['194'],item,full)
   for kind in ('old_lengths','wrong_attempt','missing_module','missing_receipt','wrong_root','wrong_package'):
    changed=copy.deepcopy(binding);argv=list(args)
    if kind=='old_lengths':argv[-4:]=['25','30','40']
    if kind=='wrong_attempt':changed['generic_analysis_adapter']['contract']['attempt_id']='0'*64
    if kind=='missing_module':changed['generic_analysis_adapter']['modules'].pop(-2)
    if kind=='missing_receipt':del changed['generic_analysis_adapter']['contract']['receipt_path']
    if kind=='wrong_root':changed['generic_analysis_adapter']['contract']['source_root']='/tmp/forged'
    if kind=='wrong_package':changed['generic_analysis_adapter']['contract']['package_sha256']='0'*64
    with self.subTest(kind=kind),self.assertRaises(ValueError):Core.observation_command(argv,item,changed)
