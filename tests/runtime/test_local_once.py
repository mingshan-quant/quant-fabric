"""Inert original-queue/runner checks. No real FT, HTTP, research or adoption."""
import importlib.util,json,os
from pathlib import Path
import subprocess,sys,unittest
from unittest.mock import patch

SOURCE=Path(os.environ.get('QF_B2_INERT_SOURCE',Path(__file__).resolve().parents[1]))
sys.path[:0]=[str(SOURCE/'tests'),str(SOURCE),str(SOURCE/'core/producer'),str(SOURCE/'producer')]
import test_r53_local_readiness as B
from qf.research import runtime_context_v1 as R
import supply_core as S

class LocalOnce(unittest.TestCase):
 setUp=B.LocalReadiness.setUp
 snapshot=B.LocalReadiness.snapshot
 def fixture(self):
  B.LocalReadiness.runtime(self)
  for name in('result_delivery.py','contract_v1.py'):
   (self.root/'producer'/name).write_bytes((SOURCE/'core/producer'/name).read_bytes())
  (self.root/'producer/node_runtime_v1.py').write_bytes((SOURCE/'producer/node_runtime_v1.py').read_bytes())
  R.preregister_local(self.root,self.version)
  self.original95=S.digest(R.historical_identity(S.state_locked(self.root)['supply']['jobs']))
 def child(self,body):
  self.fixture()
  program="""import importlib.util,json,os,pathlib,sys
from unittest.mock import patch
r=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(r),str(r/'producer')]
from producer import runtime_context_v1 as R
import supply_core as S,loop as L,node_runtime_v1 as node
print('INERT_ONLY OPTIMIZE='+str(sys.flags.optimize))
"""+body
  argv=[sys.executable,'-E','-B',*['-O']*sys.flags.optimize,'-c',program,str(self.root)]
  result=subprocess.run(argv,capture_output=True,timeout=30)
  for stream in('stdout','stderr'):(self.root/('b2.'+stream)).write_bytes(getattr(result,stream))
  (self.root/'b2.argv.json').write_text(json.dumps(argv)+'\n')
  self.assertEqual(result.returncode,0,result.stderr.decode())
  self.assertIn(('OPTIMIZE='+str(sys.flags.optimize)).encode(),result.stdout)
  self.assertEqual(S.digest(R.historical_identity(S.state_locked(self.root)['supply']['jobs'][:95])),self.original95)
 def test_full_highwater_and_same_plan_reentry_append_once(self):
  self.child("""state=S.state_locked(r);state['supply']['last_batch']='B1000'
state['supply']['jobs'].append({'item':'800','batch_id':'B900','param_id':'INERT_OTHER','candidate_hash':'d'*64,'status':'FAILED'})
S.save_state(r,state);S.atomic(r/'freeze/batch1500.json',{'batch_id':'B1500','candidates':[]})
(r/'items/2000').mkdir(parents=True)
S.append_once(r/'records/qfthin_research.jsonl',{'classification':'RESEARCH_ITEM','item':'1001','attempt_id':'e'*64},'attempt_id','e'*64)
one=L._local_reserve(r,R);two=L._local_reserve(r,R)
if one!=two or one['item']!='2001' or one['batch_id']!='B1501' or len(S.state_locked(r)['supply']['jobs'])!=97:raise AssertionError('highwater/duplicate')
print('STABLE',one['item'],one['batch_id'],one['attempt_id'])
""")
 def crash(self,point):
  self.child("""save=S.save_state;exclusive=S.exclusive;count={'save':0}
def failing_save(root,state):
 count['save']+=1
 if POINT=='commit'and count['save']==2:raise OSError('INERT_BEFORE_COMMIT')
 return save(root,state)
def failing_exclusive(path,raw):
 if POINT=='source'and str(path).endswith('.py'):raise OSError('INERT_BEFORE_SOURCE')
 if POINT=='freeze'and pathlib.Path(path).name.startswith('batch'):raise OSError('INERT_AFTER_SOURCE')
 return exclusive(path,raw)
with patch.object(S,'save_state',failing_save),patch.object(S,'exclusive',failing_exclusive):
 try:L._local_reserve(r,R)
 except OSError:pass
 else:raise AssertionError('fault not reached')
intent=S.state_locked(r)['local_development']['reservation_intent'];expected=intent['job']
actual=L._local_reserve(r,R)
if actual!=expected or len(S.state_locked(r)['supply']['jobs'])!=96:raise AssertionError('reservation changed after crash')
if L._local_reserve(r,R)!=actual:raise AssertionError('reentry changed')
print('RECOVERED_SAME_ATTEMPT',POINT,actual['attempt_id'])
""".replace('POINT',repr(point)))
 def test_intent_recovers_before_source(self):self.crash('source')
 def test_intent_recovers_after_source(self):self.crash('freeze')
 def test_intent_recovers_before_state_commit(self):self.crash('commit')
 def test_legacy_pending_and_unknown_child_block_new_allocation(self):
  self.child("""state=S.state_locked(r);state['supply']['pending_batch']={'INERT':True};S.save_state(r,state)
try:L._local_reserve(r,R)
except ValueError as e:
 if str(e)!='local_legacy_pending_intent_requires_reconciliation':raise
else:raise AssertionError('pending batch ignored')
state=S.state_locked(r);state['supply'].pop('pending_batch');state['supply']['jobs'].append({'item':'200','param_id':'INERT_OTHER','candidate_hash':'d'*64,'status':'RECONCILE_REQUIRED'});S.save_state(r,state)
try:L._local_reserve(r,R)
except BlockingIOError:pass
else:raise AssertionError('unknown child ignored')
if 'reservation_intent'in S.state_locked(r)['local_development']:raise AssertionError('new allocation on unknown')
print('UNKNOWN_BLOCKED_NO_ALLOCATION')
""")
 def test_orphan_source_is_not_a_new_reservation(self):
  self.child("""plan,fields=R.local_job_fields(r);p=r/('strategies/qfthin_'+fields['param_id'].lower()+'.py');S.exclusive(p,plan['strategy_source'].encode())
try:L._local_reserve(r,R)
except ValueError as e:
 if str(e)!='local_orphan_source_no_new_reservation':raise
else:raise AssertionError('orphan source ignored')
print('ORPHAN_BLOCKED')
""")
 def test_missing_result_is_unknown_and_does_not_restart_or_need_resources(self):
  self.child("""job=L._local_reserve(r,R);actual,runner=L._local_runtime(r);original=L.subprocess.Popen;seen={}
def preflight(root,row,module,*,reservation_only=False):
 if not reservation_only or row['status']!='RESERVED':raise AssertionError('wrong preflight')
 try:
  with S.lock(r/'state/.core-write.lock',wait=False):raise AssertionError('writer not held')
 except BlockingIOError:pass
 seen['preflight']=True;return {'guard':{'ok':True,'requested_level':'中','effective_level':'中','cpu_capacity':1}}
def spawn(argv,**kwargs):
 seen['requested_argv']=argv;seen['attempt']=kwargs['env'].get('QF_JOB_ATTEMPT')
 actual=[sys.executable,'-I','-B','-c','import time; print("INERT_LOOP_CHILD_NO_FT"); time.sleep(.05)']
 seen['actual_argv']=actual;return original(actual,**kwargs)
with patch.object(L,'_local_runtime',return_value=(actual,runner)),patch.object(R,'runner_context',preflight),patch.object(L.subprocess,'Popen',spawn):
 code=L.run_research(r,job,sys.executable)
current=next(j for j in S.state_locked(r)['supply']['jobs']if j['candidate_hash']==job['candidate_hash'])
if code!=0 or not seen.get('preflight')or seen['attempt']!=job['attempt_id']or not current.get('pid')or not current.get('born'):raise AssertionError('independent child binding')
with patch.object(L,'run_research',side_effect=AssertionError('must not restart')),patch.object(R,'execution_guard',side_effect=AssertionError('must not resource gate recovery')):
 updated=L.recover(r,current)
if updated['status']!='RECONCILE_REQUIRED':raise AssertionError('unknown exit became ready')
before=(r/'state/continuation.json').read_bytes()
with patch.object(L.SideWork,'start',side_effect=AssertionError('no SideWork')),patch.object(sys,'argv',['loop.py','--root',str(r)]):
 for call,reason in ((lambda:L.iteration(r),'local_profile_requires_explicit_local_once'),(L.main,'local_legacy_route_forbidden')):
  try:call()
  except ValueError as e:
   if str(e)!=reason:raise
  else:raise AssertionError('default entered local')
if (r/'state/continuation.json').read_bytes()!=before:raise AssertionError('default wrote state')
with patch.object(L,'run_research',side_effect=AssertionError('unknown must not restart')):
 if L.local_once(r,sys.executable)!='WAIT_RECOVERY':raise AssertionError('unknown not preserved')
print('INERT_INDEPENDENT_CHILD',json.dumps(seen,sort_keys=True),'UNKNOWN_NO_RECOMPUTE; DEFAULT_CLOSED')
""")
 def test_full_job_keys_reject_shared_extra_route_and_stale_lifecycle(self):
  self.child("""job=L._local_reserve(r,R);_,runner=L._local_runtime(r)
S.update_job(r,job['candidate_hash'],signing_key_path='INERT_FORBIDDEN_NOT_READ')
current=next(j for j in S.state_locked(r)['supply']['jobs']if j['candidate_hash']==job['candidate_hash'])
for value in(current,job):
 try:L._local_job_binding(r,value)
 except ValueError as e:
  if str(e)!='local_full_persistent_job_binding':raise
 else:raise AssertionError('extra route or stale keys accepted')
print('FULL_KEYS_REJECTED')
""")
 def test_new_zip_zero_trades_and_changed_input_are_distinguished(self):
  self.child("""import zipfile
job=L._local_reserve(r,R);_,runner=L._local_runtime(r);plan=R.local_plan(r,S.state_locked(r));context=R.local_context(r,job['input_version'])
tiny=dict(context,config=dict(context['config'],fee=1e-8))
if node.local_backtest_config(tiny,cost2x=True)['fee']!=2e-8:raise AssertionError('tiny fee rounded')
before=(runner.ROOT,runner.PY,runner.DATA_DIR,R.loaded_execution(r,runner));base=r/'items'/job['item'];directory=base/'execution'
cfg=node.local_backtest_config(context);S.exclusive(directory/'config.json',S.canonical(cfg)+bytes([10]))
S.exclusive(directory/'strategies'/('qfthin_'+job['param_id'].lower()+'.py'),plan['strategy_source'].encode())
strategy='QFThin'+job['param_id']
values={'strategy_name':strategy,'timerange':job['timerange'],'timeframe':'1h','pairlist':['BTC/USDT:USDT'],'total_trades':0,'trades':[],
 'profit_total_abs':0,'profit_factor':0,'max_drawdown_abs':0,'profit_total':0,'starting_balance':1000,'final_balance':1000}
payload=[['result.json',S.canonical({'strategy':{strategy:values}}).decode()],['result_config.json',S.canonical(cfg).decode()],['result_'+strategy+'.py',plan['strategy_source']]]
payload.append(['result_'+strategy+'.json',S.canonical({'strategy_name':strategy,'params':{},'ft_stratparam_v':1,'export_time':'INERT'}).decode()])
original=L.subprocess.Popen;seen={}
def spawn(argv,**kwargs):
 art=pathlib.Path(argv[argv.index('--backtest-directory')+1])
 child="import json,os,pathlib,sys,zipfile;p=pathlib.Path(sys.argv[1])/'inert-new.zip';z=zipfile.ZipFile(p,'w');[z.writestr(n,b)for n,b in json.loads(sys.argv[2])];z.close();os.utime(p,(1,1));print('INERT_CORE_API_NO_FT')"
 actual=[sys.executable,'-I','-B',*['-O']*sys.flags.optimize,'-c',child,str(art),json.dumps(payload)]
 seen.update(requested_argv=argv,actual_argv=actual);return original(actual,**kwargs)
execution={'context':context,'plan':plan,'loaded':R.loaded_execution(r,runner),'public_cache':{'sha256':plan['identity']['public_market_metadata_sha256'],'INERT_ONLY':True}}
with patch.object(runner.subprocess,'Popen',spawn):row=node._original_api_stage(r,job,execution,runner,'main',job['timerange'])
invocation=node._stage_spec(r,job,execution,'main',job['timerange'])['validation_invocation']
artifacts=row['core_result']['artifacts'];metrics,evidence=row['metrics'],row['metrics_evidence']
receipt=S.load(base/'main.execution.json')
if receipt['status']!='EXITED'or not receipt.get('pid')or not receipt.get('born')or not(base/'main.local_running.json').is_file():raise AssertionError('original process receipt')
if metrics['trades']!=0 or evidence['strategy_sha256']!=job['strategy_sha256']:raise AssertionError('wrong new zip binding')
if len(evidence['parameter_files'])!=1:raise AssertionError('2026.10 params JSON mistaken for report')
zpath=pathlib.Path(artifacts[0]['path']);zraw=zpath.read_bytes()
badpayload=[(n,S.canonical({'strategy_name':strategy,'params':{'buy':{'x':3}},'ft_stratparam_v':1}).decode()if n.endswith('_'+strategy+'.json')else b)for n,b in payload]
with zipfile.ZipFile(zpath,'w')as z:
 for n,b in badpayload:z.writestr(n,b)
changed=[dict(a,bytes=zpath.stat().st_size,sha256=S.file_hash(zpath))if a['path']==str(zpath)else a for a in artifacts]
try:node.exact_backtest_metrics(changed,invocation)
except ValueError as e:
 if str(e)!='metrics_unfrozen_parameters':raise
else:raise AssertionError('unfrozen parameter override accepted')
zpath.write_bytes(zraw)
if (runner.ROOT,runner.PY,runner.DATA_DIR,R.loaded_execution(r,runner))!=before or hasattr(runner,'INPUT_BINDING'):raise AssertionError('data scope not restored')
S.atomic(base/'inert-api-argv.json',seen)
print('INERT_CORE_API_NEW_ZIP_EXITED',receipt['pid'],receipt['born'],'child_flags',seen['actual_argv'][:4],'argv_sha',S.digest(seen))
with patch.object(L,'S',None),patch.object(runner,'S',None):
 try:L._local_runtime(r)
 except ValueError as e:
  if str(e)!='local_original_runner_binding':raise
 else:raise AssertionError('shared false S accepted')
S.atomic(base/'result.json',{'research_purpose':'SIGNED'})
try:node.validate_local_result(r,job)
except ValueError as e:
 if str(e)!='local_result_scope':raise
else:raise AssertionError('formal result accepted')
data=pathlib.Path(cfg['datadir'])/'futures'/next(iter(job['data_sha256']));data.write_bytes(data.read_bytes()+b' ')
try:node.exact_backtest_metrics(artifacts,invocation)
except ValueError as e:
 if str(e)!='metrics_data_changed':raise
else:raise AssertionError('changed input accepted')
print('INERT_ZIP_ZERO_TRADES_NOT_QUALIFIED; CHANGED_INPUT_REJECTED; MTIME_NOT_FRESHNESS')
""")

 def test_known_worker_refusal_is_control_terminal_not_research(self):
  self.child("""job=L._local_reserve(r,R);job=S.update_job(r,job['candidate_hash'],status='RESEARCHING')
receipt={'created_at':'2026-10-31T09:00:00Z','receipt_sha256':'a'*64}
with patch.object(node,'local_worker_refusal',return_value=receipt):
 done=L.finish_research(r,job,75)
 if done['status']!='FAILED'or done['reason']!='local_worker_refused_before_execution':raise AssertionError('refusal not known terminal')
 if L._local_job_binding(r,done)!=done or L.local_once(r,sys.executable)!='WAIT_PLAN_EXHAUSTED':raise AssertionError('terminal recomputed')
rows=[json.loads(x)for x in(r/'records/local_worker_refusals.jsonl').read_text().splitlines()]
if len(rows)!=1 or rows[0]['counts_as_executed_research']is not False or (r/'records/qfthin_research.jsonl').exists():raise AssertionError('research denominator polluted')
print('INERT_REFUSAL_CONTROL_ONLY_ONE')
""")
 def test_refusal_append_before_save_crash_recovers_once(self):
  self.child("""job=L._local_reserve(r,R);job=S.update_job(r,job['candidate_hash'],status='RESEARCHING')
S.exclusive(r/'items'/job['item']/'worker_refusal.json',b'{"INERT_API_FIXTURE":true}')
receipt={'created_at':'2026-10-31T09:00:00Z','receipt_sha256':'a'*64};ledger=r/'records/local_worker_refusals.jsonl';hit=[]
def fault(frame,event,arg):
 if event=='call'and frame.f_code is S.save_state.__code__ and ledger.exists()and not hit:
  hit.append(True);raise OSError('INERT_AFTER_REFUSAL_APPEND')
 return fault
with patch.object(node,'local_worker_refusal',return_value=receipt):
 sys.settrace(fault)
 try:L.finish_research(r,job,75)
 except OSError:pass
 finally:sys.settrace(None)
 if not hit:raise AssertionError('save fault not reached')
 done=L.recover(r,next(x for x in S.jobs(r)if x['candidate_hash']==job['candidate_hash']))
 if done['status']!='FAILED'or L._local_job_binding(r,done)!=done or L.local_once(r,sys.executable)!='WAIT_PLAN_EXHAUSTED':raise AssertionError('recovery not known terminal')
if len(ledger.read_text().splitlines())!=1 or (r/'records/qfthin_research.jsonl').exists():raise AssertionError('refusal duplicated or research advanced')
print('INERT_REFUSAL_APPEND_CRASH_CONTROL_ONE_NO_RECOMPUTE')
""")
 def test_invalid_worker_refusal_is_unknown_no_accounting(self):
  self.child("""job=L._local_reserve(r,R);job=S.update_job(r,job['candidate_hash'],status='RESEARCHING')
with patch.object(node,'local_worker_refusal',side_effect=ValueError('local_worker_refusal_invalid')):done=L.finish_research(r,job,75)
if done['status']!='RECONCILE_REQUIRED'or done['reason']!='local_worker_refusal_invalid_no_recompute':raise AssertionError('invalid refusal accepted')
if any((r/'records'/name).exists()for name in('local_worker_refusals.jsonl','qfthin_research.jsonl')):raise AssertionError('invalid refusal advanced accounting')
print('INERT_INVALID_REFUSAL_UNKNOWN_NO_ACCOUNTING')
""")

 def test_parent_pid_commit_precedes_child_snapshot(self):
  if sys.platform!='linux'or __import__('platform').machine()!='aarch64'or sys.version_info[:2]!=(3,14):self.skipTest('official ARM Python3.14 required; covered by ARM harness')
  self.child(r"""import psutil,time
real=L.subprocess.Popen;process=psutil.Process;seen=[]
child="import pathlib,sys,os;sys.path.append('/home/ftuser/.local/lib/python3.14/site-packages');r=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(r),str(r/'producer')];import supply_core as S,loop as L,psutil\nj=next(x for x in S.jobs(r)if x.get('local_plan_id'));L._local_job_binding(r,j)\nif j['status']!='RESEARCHING'or j['pid']!=os.getpid()or j['born']!=psutil.Process().create_time():raise AssertionError('early STARTING or wrong birth')\n(r/'items'/j['item']/'result.json').write_text('{}');print('CHILD_RESEARCHING_OWN_PID_BIRTH')"
def slow(*a,**k):time.sleep(1);return process(*a,**k)
def spawn(argv,**kw):seen.append(True);return real([sys.executable,'-I','-B',*['-O']*sys.flags.optimize,'-c',child,str(r)],**kw)
with patch.object(psutil,'Process',slow),patch.object(L.subprocess,'Popen',spawn),patch.object(node,'validate_local_result',return_value={'research_status':'LOCAL_UNSIGNED_COMPLETE','completed_at':'2026-10-31T09:00:00Z','economic_evidence':'INERT_ONLY'}):outcome=L.local_once(r,sys.executable)
job=next(x for x in S.jobs(r)if x.get('local_plan_id'))
if outcome!='LOCAL_UNSIGNED_COMPLETE'or seen!=[True]or L._local_job_binding(r,job)!=job:raise AssertionError('race completion failed')
print('INERT_PARENT_DELAY_RACE_COMPLETE_ONE_CHILD')
""")

if __name__=='__main__':unittest.main()
