import hashlib,json,subprocess,sys
from pathlib import Path
X=Path(__file__).resolve().parent;C=X.parents[1];sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE
tests=[]
for flags in (['-B'],['-B','-O']):
 p=subprocess.run([sys.executable,*flags,str(X/'test_parser_fix.py')],capture_output=True,text=True)
 tests.append({'flags':flags,'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
 if p.returncode:raise ValueError(p.stderr)
src=X/'candidate/qf_research_cashflow.py';pin=hashlib.sha256(src.read_bytes()).hexdigest()
save('resume-governance-r9/native-export-recovery/parser-tests.json',{'tests':tests,'candidate_sha256':pin,'exact_original_stats_sha256':'15a12675c1ffb735d7e3c071bfaa3d35a5877bdf84fc29ec6094fdb321bc4f34'})
save('resume-governance-r9/native-export-recovery/parser-stage.json',stage_files([src]))
v=run('BASE='+repr(REMOTE+'/resume-governance-r9/native-export-recovery')+'\nPIN='+repr(pin)+'\n'+r'''
import datetime,fcntl,hashlib,importlib.util,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');D=Path(BASE)/'parser-deployment';sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,replace_checked,encoded
sha=lambda x:hashlib.sha256(x).hexdigest()
with Path('/run/lock/quant-fabric-research-observer.lock').open('r+') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('reconcile_existing_parser_deploy')
 target=R/'10_scripts/qf_research_cashflow.py';old=target.read_bytes();new=(Path(BASE)/'candidate/qf_research_cashflow.py').read_bytes()
 if sha(old)!='9b33a43e351e6c1674eb9da58e8cf50de32d496cd8d0ad47d1a3d2e17251bd6e' or sha(new)!=PIN:raise ValueError('parser_CAS')
 compile(new,str(target),'exec');D.mkdir();frozen(D/'preimage.py',old)
 from normal_run_recovery_custody import recovered_sources,request_for
 from qf_native_execution_artifact import read_capsule
 raw,body,index=recovered_sources(R,'economic-loop-c01-governed-r9-child-01-run-01-trial-001','85248ced79b860ab9341da34c397b4354caab011ba81a2af3de513be221e9ba1')
 source,parts=read_capsule(raw);request=request_for(R,body['original_task_id'],body['hub_evidence']['sha256']);params=request['original_task']['params']
 def load(name,code):
  import types
  m=types.ModuleType(name);exec(compile(code,name,'exec'),m.__dict__);return m
 before=load('old',old);after=load('new',new)
 def reject(m):
  try:m.load_export_bytes(parts['stats.json'])
  except m.CashflowError as e:return {'code':e.code,'field':e.field}
  raise ValueError('expected_original_defect_not_reproduced')
 old_repro=reject(before)
 report=after.build_cashflow_evidence(after.load_export_bytes(parts['stats.json']),params['strategy_class'],params)
 if report['status']!='VALID':raise ValueError('actual_accounting_not_valid')
 # Functional isolated restore: original implementation restores original fail-closed behavior.
 if reject(load('restored', (D/'preimage.py').read_bytes()))!=old_repro:raise ValueError('restore_behavior')
 frozen(D/'intent.json',encoded({'old':sha(old),'new':PIN,'original_rejection':old_repro}))
 replace_checked(target,old,new)
 frozen(D/'recovered-cashflows.json',encoded(report))
 receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'before_sha256':sha(old),'after_sha256':sha(target.read_bytes()),'capsule_sha256':sha(raw),'stats_sha256':sha(parts['stats.json']),'original_rejection':old_repro,'isolated_functional_restore':True,'count':report['count'],'totals':report['totals'],'cashflow_sha256':report['canonical_sha256'],'receipt_evidence':index['evidence_id'],'economic_class':'DEVELOPMENT_RECOMPUTATION_PENDING_NATIVE_CONFORMANCE_AND_INDEPENDENT_REVIEW','engine_reruns':0,'old_results_preserved':True,'promotion':False}
 frozen(D/'receipt.json',encoded(receipt));print(json.dumps(receipt))
''',60)
save('resume-governance-r9/native-export-recovery/parser-deployment.json',v)
print(json.dumps(v,indent=2))
