"""Actual R12 hook definitions with pure/tempFS/status/clock fixtures; never run tick."""
import ast,copy,hashlib,json,os,re,sys,tempfile,types
from pathlib import Path
from datetime import datetime,timedelta,timezone
R=Path(__file__).resolve().parents[1];D=R/'tests/source_fixtures/owned_v2/R12/hook'
raw=(D/'fixed_r12_tick.fragment.Source.py').read_bytes()
import runpy
ns=runpy.run_path(str(D/'full_module_test_loader.Source.py'),run_name='explicit_project_import_fixture_only')['load_complete'](R/'runtime/hub/self_operating_daemon.py')
checks=[]
def ok(value,label):
 assert value,label
 checks.append(label)
def refuse(fn,label):
 try:fn()
 except ValueError:checks.append(label)
 else:raise AssertionError(label)
def at(h):return datetime.fromisoformat('2026-10-21T'+h+'+00:00')
def snapshot(epoch=1,pub=True,program=False,issued=()):
 return dict(registered_epoch=epoch,publication=pub,program_publication=program,issued_epochs=list(issued),consumer_hint='a'*64)
def action(label,time,expected,**kwargs):
 snap=kwargs.pop('snap',snapshot());prior=kwargs.pop('prior',{})
 out=ns['_r9_choose_action'](snap,prior,at(time));ok(out['status']==expected,(label,out));return out
action('before_first_window','17:54:59','WAIT_FIRST_WINDOW',snap=snapshot(0,False))
action('first_prepare_exact300','17:55:00','DUE_ORIGINAL_ADVANCE',snap=snapshot(0,False))
action('first_wait_issued','17:56:00','ISSUED_WAITING_START',snap=snapshot(0,False,issued=(1,)))
action('no_late_first_sign','18:00:00','HOLD_NO_PRESIGNED_GRANT',snap=snapshot(0,False))
action('first_samegrant_register','18:00:00','DUE_ORIGINAL_ADVANCE',snap=snapshot(0,False,issued=(1,)))
action('registration_receipt_recover_before_observe','18:01:00','DUE_ORIGINAL_ADVANCE',snap=snapshot(1,False,issued=(1,)))
out=action('observe_before_next_presign','18:25:00','DUE_ORIGINAL_OBSERVE');ok(out['operation']=='observe','literal_original_observe')
action('expired_unmaterialized_hold','18:30:00','HOLD_EXPIRED_UNMATERIALIZED_CURRENT_EPOCH')
action('first_observe_even_already_published','18:25:00','DUE_ORIGINAL_OBSERVE',snap=snapshot(program=True))
action('publication_and_real_observe_allow_original_predecessor_check','18:25:00','DUE_ORIGINAL_ADVANCE',snap=snapshot(program=True),prior={'last_successful_observe_epoch':1})
action('known_predecessor_wait_yields_observe','18:26:00','DUE_ORIGINAL_OBSERVE',snap=snapshot(program=True),prior={'operation':'advance','outcome':'WAIT_PREDECESSOR','target_epoch':2})
action('unknown_advance_cannot_observe_other_epoch','18:26:00','HOLD_UNRESOLVED_PRIOR_ACTION',prior={'operation':'advance','outcome':'UNKNOWN','target_epoch':2})
action('unknown_observe_no_retry','18:26:00','HOLD_UNRECONCILED_OBSERVE',prior={'operation':'observe','outcome':'UNKNOWN','target_epoch':1})
action('canonical_registered_receipt_reconciles','18:26:00','DUE_ORIGINAL_OBSERVE',prior={'operation':'advance','outcome':'UNKNOWN','target_epoch':1})
action('success_not_consumption_issuer_still_checks','18:27:00','DUE_ORIGINAL_ADVANCE',snap=snapshot(program=True),prior={'operation':'observe','outcome':'ORIGINAL_RETURNED','target_epoch':1,'last_successful_observe_epoch':1})
action('presigned_e2_at_start','18:30:00','DUE_ORIGINAL_ADVANCE',snap=snapshot(program=True,issued=(2,)),prior={'last_successful_observe_epoch':1})
action('last_epoch_observe','19:10:00','DUE_ORIGINAL_OBSERVE',snap=snapshot(3,True,False,(1,2,3)))
action('scope_expired','19:30:00','FINITE_SCOPE_EXPIRED',snap=snapshot(3,True,True,(1,2,3)))
action('rate_limit60','18:26:00','WAIT_MINIMUM_TICK_INTERVAL',prior={'last_attempt_unix':at('18:25:01').timestamp()})
action('finite_observe_cap','18:26:00','HOLD_FINITE_OBSERVE_CAP',prior={'observe_attempts':45})
for key,value in [('registered_epoch',True),('publication',1.0),('program_publication',1),('issued_epochs',[True]),('issued_epochs',[1,1]),('consumer_hint','bad')]:
 s=snapshot();s[key]=value;refuse(lambda s=s:ns['_r9_choose_action'](s,{},at('18:26:00')),'strict_snapshot_'+key+str(value))
for key in ('attempts','advance_attempts','observe_attempts'):
 for value in (True,1.0):refuse(lambda key=key,value=value:ns['_r9_choose_action'](snapshot(),{key:value},at('18:26:00')),'strict_counter_'+key+str(value))
action('old_epoch_marker_does_not_authorize_new_epoch_advance','18:40:00','DUE_ORIGINAL_OBSERVE',snap=snapshot(2,True,True,(1,2)),prior={'last_successful_observe_epoch':1})
action('no_observe_after_expiry_no_catchup','18:30:00','HOLD_CURRENT_EPOCH_OBSERVE_NOT_RECORDED',snap=snapshot(program=True,issued=(2,)))
refuse(lambda:ns['_r9_choose_action'](snapshot(program=True),{'last_successful_observe_epoch':True},at('18:25:00')),'bool_observed_epoch_refuses')
# Native sample acquisition reads protected material in production; this fixture
# supplies explicit actor/status data and a monotonic clock, never real Node/IMDS.
actor={'node_id':'local-01','worker_generation':'GEN777','canonical_runtime_pid':15648}
def node(age):return {'workers':{'local-01':{'runtime_instance_id':'GEN777','runtime_pid':15648,'owned_leaf_native_sample':{'schema':'owned_leaf_native_resources_v1','observed_at':(at('18:10:00')-timedelta(seconds=age)).isoformat()}}}}
for age in (-1,0,4,5,12,20,21,60):ok((ns['_r9_sample_phase'](node(age),actor,at('18:10:00')) is not None)==(5<=age<=20),'phase_age_'+str(age))
for field,val in [('runtime_pid',True),('runtime_pid',15649),('runtime_instance_id','OTHER')]:
 n=node(8);n['workers']['local-01'][field]=val;ok(ns['_r9_sample_phase'](n,actor,at('18:10:00')) is None,'phase_identity_'+field+str(val))
n=node(8);n['workers']['local-01']['owned_leaf_native_sample']['observed_at']='2026-10-21T16:09:52';ok(ns['_r9_sample_phase'](n,actor,at('18:10:00')) is None,'naive_sample_refuses')
ok(ns['_r9_sample_phase']({'workers':[]},actor,at('18:10:00')) is None,'malformed_workers_no_phase')
class Clock:
 def __init__(self):self.t=0;self.sleeps=[]
 def monotonic(self):return self.t
 def sleep(self,v):self.t+=v;self.sleeps.append(v)
class FixedDate(datetime):
 @classmethod
 def now(cls,tz):return cls.fromtimestamp(at('18:10:00').timestamp(),tz)
build={'Main_record_refs':{'qualification':{'path':'qualification.json','sha256':'a'*64}}}
clock=Clock();reads=[]
ns['time']=clock;ns['datetime']=FixedDate
def phase_read(rel,*args):
 reads.append(rel);return ({'canonical_runtime_actor':actor} if rel=='qualification.json' else node(25),'fixture')
realread=ns['_r9_read_json'];ns['_r9_read_json']=phase_read
ok(ns['_r9_acquire_native_phase'](build,at('18:30:00')) is None and clock.t==75 and len(reads)<=40,'phase_wait_bound75_no_business_call')
clock=Clock();ns['time']=clock
ns['_r9_read_json']=lambda rel,*args:({'canonical_runtime_actor':actor} if rel=='qualification.json' else node(8),'fixture')
ok(ns['_r9_acquire_native_phase'](build,at('18:30:00'))['phase_wait_seconds']==0,'fresh_phase_returns_without_sleep')
ns['datetime']=datetime
# CI minimal build/status/registry inputs are explicit synthetic fixtures.
# Production protected configuration, budget and Native reader are not qualified here.
buildpath=D/'SYNTHETIC-minimal-build.fixture.json'
realbuild=json.loads(buildpath.read_bytes());ok(hashlib.sha256(buildpath.read_bytes()).hexdigest()=='8e7d7d5ccc0d279974bd4559ac9b6c1d45efddd70942af4803179de732f50576','synthetic_minimal_build_fixture_whole_not_Root_proof')
ok(len(realbuild['exact_original_RUN_advance_argv'])==24,'synthetic24argv_shape_only')
ok(ns['_R9_BUDGET_SHA']=='ed4f1f6b83662953ac9fd51f151101853e5c01241d4aac887fd2deb03590cd4c','frozen_Source_budget_hash_only_not_actual_private_budget_read')
with tempfile.TemporaryDirectory() as name:
 ns['ROOT']=Path(name);base='11_packages/research_supply/'+ns['_R9_POLICY_PREFIX']+'1';p=ns['ROOT']/base;p.mkdir(parents=True)
 objects={'09_configs/deterministic_research_issuer.json':ns['_R9_RECEIPT_REF'],ns['_R9_BUILD']:realbuild,'09_configs/research_programs_v1.json':{'development_supply':dict(ns['_R9_PREDECESSOR_REF'],enabled=False)}}
 def status_read(rel,*args):
  return objects[rel], ns['_R9_PREDECESSOR_REGISTRY_SHA'] if rel.endswith('research_programs_v1.json') else 'fixture'
 ns['_r9_read_json']=status_read
 snap,args=ns['_r9_status_snapshot']();ok(snap['registered_epoch']==0 and args==realbuild['exact_original_RUN_advance_argv'],'exact_revoked_predecessor_initial0')
 objects['09_configs/research_programs_v1.json']['development_supply']['enabled']=True
 refuse(ns['_r9_status_snapshot'],'enabled_predecessor_not_epoch0');objects['09_configs/research_programs_v1.json']['development_supply']['enabled']=False
 ns['_r9_read_json']=lambda rel,*args:(objects[rel],'wrong')
 refuse(ns['_r9_status_snapshot'],'unknown_registry_not_epoch0')
 ns['_r9_read_json']=status_read;objects['09_configs/deterministic_research_issuer.json']=ns['_R9_SCOPE_REF'];refuse(ns['_r9_status_snapshot'],'bare_scope_not_Native_receipt')
ns['_r9_read_json']=realread
# AST and literal-bound safety: original loop preserved, one original cycle hook.
original=(D/'original-b025-reconstructed-whole.Source.py').read_bytes();full=(R/'runtime/hub/self_operating_daemon.py').read_bytes()
ok(hashlib.sha256(original).hexdigest()=='b0253199c1f6b63d905e8954403512bfe9242e4abf07924bdba06ecf582b5c39','original_daemon_whole')
named=lambda b:{n.name:ast.dump(n,include_attributes=False)for n in ast.parse(b).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
a,b=named(original),named(full);ok([k for k in a if a[k]!=b[k]]==['run_cycle'],'only_original_run_cycle_AST_changed')
cycle=next(n for n in ast.parse(full).body if isinstance(n,ast.FunctionDef)and n.name=='run_cycle');ok(sum(isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='run_fixed_r9_advance_tick'for n in ast.walk(cycle))==1,'one_existing_loop_hook')
text=raw.decode();ok(text.count('subprocess.Popen(')==1 and "action['operation'] in {'advance', 'observe'}"in text,'one_child_two_original_operations')
ok('resource.RLIMIT_CPU, (60, 60)'in text and 'deadline=time.monotonic()+90'in text and '672 * 1024 * 1024'in text,'finite_child_limits60_90_672')
ok("memory['MemAvailable'] - 928 * 1024 * 1024"in text and 'memory[\'MemTotal\'] // 4'in text,'fresh_fulltree25percent_capacity_source')
ok('run_fixed_r8_advance_tick'not in full.decode(),'old_R8_hook_not_revived')
run=next(n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)and n.name=='run_fixed_r9_advance_tick')
updates=[n for n in ast.walk(run)if isinstance(n,ast.Call)and isinstance(n.func,ast.Attribute)and n.func.attr=='update'and any(k.arg=='last_successful_observe_epoch'for k in n.keywords)]
ok(len(updates)==1,'durable_observe_marker_single_success_site')
ok("_r9_need(value is None, 'ORIGINAL_OBSERVE_OUTPUT')"in text and "if result.returncode == 0:"in text,'observe_marker_after_original_rc0_and_null_gate')
print(json.dumps({'schema':'author_fixed_r10_hook_actual_source_fixture_checks_v1','python':sys.version,'checks':checks,'check_count':len(checks),'Root_network_IMDS_business_tick_or_service_executed':False,'fixtures':['status/registry/actor/native sample','monotonic wait clock','Root protected file qualification not executed'],'actual_local':['Explicit synthetic ScopeBuild input, not Root config','Frozen Source budget hash only, not private budget read','original/candidate daemon AST','actual pure decision and phase functions'],'limits':['Source only; new R10 requires actual Native and controlled daemon adoption','Future Scope/profile/receipt/window/budget compatibility need a new mechanical binding freeze','No task/result/claim/financial acceptance or automatic consumption proof']},sort_keys=True,indent=2))
