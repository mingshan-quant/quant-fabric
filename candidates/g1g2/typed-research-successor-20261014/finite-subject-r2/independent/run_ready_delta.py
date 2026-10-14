import ast,contextlib,hashlib,importlib.util,io,json,os,runpy,sys,tempfile
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
B=Path(__file__).absolute().parent.parent;S=B/'finite-subject-r2';R=S/'root';O=Path(__file__).absolute().parent
source=S/'runtime/rebind_ready_config.py';raw=source.read_bytes();assert len(raw)==4405 and hashlib.sha256(raw).hexdigest()=='5d975eca31cef26179249886cc8bfc2ab4c9d96b8b6d4dd5d3d2867fb491e694'
spec=importlib.util.spec_from_file_location('review_ready_delta',source);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
refsraw=(S/'metadata/FINAL_INTAKE_INPUT_REFS.json').read_bytes();assert m.sha(refsraw)==m.REFS_SHA=='698a1fec1f1e4b691afff667c7330123bd37d7b932ee480686f59a366aaaa391';refs=json.loads(refsraw);manifest=json.loads((R/refs['manifest']['path']).read_bytes());scope=manifest['deterministic_issuer_delegation'];cases=[]
def check(name,condition):assert condition,name;cases.append({'name':name,'status':'PASS'})
for name in ('manifest','p0','p1','p2','criteria','judge_runtime_attestation','request','spec'):
 b=m.read(R/refs[name]['path'],1048576);check('actual_fixed_ref_'+name,m.sha(b)==refs[name]['sha256'])
req=json.loads((R/refs['request']['path']).read_bytes());check('exact_actual_six_inputs_request',req=={'schema_version':'hermes_zero_model_delegation_request_v2',**{k:refs[k] for k in ('manifest','p0','p1','p2','criteria','judge_runtime_attestation','scope_before_sha256')}})
att=json.loads((R/refs['judge_runtime_attestation']['path']).read_bytes());check('attestation_source_only_not_native',att['actual_native_parent_attested'] is False and att['judge_runtime_mutated_after_criteria_freeze'] is False)
for name,base in [('empty',b''),('wrong_1482',b'0'*1482),('not_1482',b'0'*1481)]:
 try:m.rebind(base,refs,scope,datetime.now(timezone.utc))
 except ValueError as e:check('actual_unproven_base_'+name+'_refused',str(e)=='ready_rebind:actual_prepared_config_identity')
 else:raise AssertionError(name)
tree=ast.parse(raw);fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='rebind');last=fn.body[-3:];assert isinstance(last[-1],ast.Return)
# Exact result/unchanged check/return AST: synthetic structural proof, not a valid Main base.
property_fn=ast.FunctionDef(name='property_only',args=fn.args,body=last,decorator_list=[]);mod=ast.fix_missing_locations(ast.Module(body=[property_fn],type_ignores=[]));env={'need':m.need};exec(compile(mod,'<exact-one-field-mechanism>','exec'),env)
synthetic={k:{'fixture':k} for k in m.FIELDS};synthetic['request']={'path':'synthetic-old','sha256':'a'*64};result=env['property_only'](None,refs,None,None) if False else None
# The original function arguments raw/refs/scope/now do not include cfg; provide synthetic cfg in copied globals.
env['cfg']=synthetic;result=env['property_only'](None,refs,None,None)
check('source_mechanism_only_request_changed',{k:v for k,v in synthetic.items() if k!='request'}=={k:v for k,v in result.items() if k!='request'} and result['request']==refs['request'] and synthetic['request']['path']=='synthetic-old')
main=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
refassign=next(n for n in main.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='refs_raw' for t in n.targets));check('metadata_fixed_script_package_not_subject_parent',ast.dump(refassign).find("attr='parents'")>=0 and 'root.parent' not in ast.unparse(refassign))
guard=next(n for n in main.body if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and len(n.value.args)>1 and isinstance(n.value.args[1],ast.Constant) and n.value.args[1].value=='candidate_output_scope')
for name,target,allowed in [('exact_candidate',R/m.PREFIX/'READY_CONFIG_CANDIDATE.json',True),('config09',R/'09_configs/ready.json',False),('different_report',R/m.PREFIX/'OTHER.json',False)]:
 env={'need':m.need,'target':target,'root':R,'PREFIX':m.PREFIX}
 try:exec(compile(ast.Module(body=[guard],type_ignores=[]),'<exact-output-scope>','exec'),env)
 except ValueError:check('output_'+name,not allowed)
 else:check('output_'+name,allowed)
with tempfile.TemporaryDirectory(dir=O) as temp:
 t=Path(temp);p=t/'regular';p.write_bytes(b'proof');check('physical_read_regular',m.read(p,8)==b'proof');(t/'alias').symlink_to(p)
 for name,path,limit in [('symlink',t/'alias',8),('overlimit',p,4)]:
  try:m.read(path,limit)
  except ValueError:check('physical_read_'+name+'_refused',True)
  else:raise AssertionError(name)
 os.link(p,t/'hardlink')
 try:m.read(p,8)
 except ValueError:check('physical_read_multilink_refused',True)
 else:raise AssertionError('multilink')
with contextlib.redirect_stdout(io.StringIO()) as capture:
 e=runpy.run_path(str(S/'runtime/check_forward_window.py'));e['run']()
author=json.loads(capture.getvalue());assert author['status']=='PASS' and author['tests']==10
(O/'TIMING_ORIGINAL_REPLAY.json').write_text(capture.getvalue())
result={'schema':'independent_ready_rebind_source_delta_v1','status':'PASS','tests':len(cases),'cases':cases,'helper_sha256':m.sha(raw),'refs_sha256':m.sha(refsraw),'timing_original_cases':10,'actual_utc':datetime.now(timezone.utc).isoformat(),'actual1482bytes_received':False,'actual_READY_regenerated':False,'synthetic_property_only_not_authenticated_base':True,'native_or_activation_called':False,'production':False}
(O/'READY_DELTA_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({'status':'PASS','ready_delta_tests':len(cases),'timing_replay_tests':10}))
