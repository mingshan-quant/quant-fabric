import ast,copy,hashlib,json,sys,types,datetime
from pathlib import Path
R=Path('/opt/quant-fabric');D=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import policy_from_registry,rounds_at,checked,load,compact_context
from research_program_controller import program_runtime
from research_development_governance import bind_context,verify_child
from research_development_supply_contract import typed_dsl_guidance_v2
from research_proposal_guidance import typed_dsl_guidance_v4
DSL_GRAMMAR=typed_dsl_guidance_v4(typed_dsl_guidance_v2())
sha=lambda b:hashlib.sha256(b).hexdigest()
def module(raw):
 m=types.ModuleType('isolated_projection');m.__file__=str(D/'candidate/research_material_projection.py');exec(compile(raw,m.__file__,'exec'),m.__dict__);return m
def main():
 old=(D/'preimage/research_material_projection.py').read_bytes();new=(D/'candidate/research_material_projection.py').read_bytes()
 if sha(old)!='df2f60a7cf6653df0d2d028e6e87ab8766250fcd2764ee4dc3abc2bebf252b97':raise ValueError('preimage_identity')
 a,b=module(old),module(new);now=datetime.datetime.now(datetime.timezone.utc)
 policy,reg=policy_from_registry(R,now);verify_child(R,policy)
 program=load(checked(R,next(p for p in reg['programs'] if p.get('enabled'))));s,e=program_runtime(program,R)
 context=bind_context(R,policy,compact_context(program,s,e,rounds_at(R,policy),R));obs=load(checked(R,policy['template']))['model_observations']
 def call(m,p):return m.build_governed_material_request(p,1,context,obs,DSL_GRAMMAR)
 try:call(a,policy)
 except ValueError as error:original_error=str(error)
 else:raise ValueError('old_defect_not_reproduced')
 task=call(b,policy);cases=[]
 for version,migration in [('1.1.23.133',True),('1.1.23.132',False),('1.1.23.131',False)]:
  p=copy.deepcopy(policy);p['worker_version']=p['worker_identity']['version']=version
  if not migration:p['delegated_allocation'].pop('worker_binding_migration',None)
  try:call(b,p)
  except (ValueError,TypeError) as exc:cases.append({'version':version,'migration':migration,'rejected':str(exc)})
  else:raise ValueError('unreviewed_transport_accepted')
 p=copy.deepcopy(policy);p['worker_identity']['version']='1.1.23.131'
 try:call(b,p)
 except ValueError as exc:cases.append({'identity_mismatch_rejected':str(exc)})
 else:raise ValueError('identity_mismatch_accepted')
 p=copy.deepcopy(policy);p['delegated_allocation']['worker_binding_migration']['sha256']='0'*64
 try:verify_child(R,p)
 except ValueError as exc:cases.append({'actual_governance_bad_migration_hash_rejected':str(exc)})
 else:raise ValueError('migration_hash_accepted')
 trees=[{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(v).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))} for v in (old,new)]
 changed=[k for k in trees[0] if trees[0][k]!=trees[1][k]]
 if changed!=['build_governed_material_request']:raise ValueError('unrelated_behavior_changed')
 return {'status':'PASS','at':now.isoformat(),'before_sha256':sha(old),'after_sha256':sha(new),'original_error':original_error,'actual_policy_id':policy['policy_id'],'task_id':task['task_id'],'task_sha256':sha(json.dumps(task,sort_keys=True,separators=(',',':')).encode()),'negative_cases':cases,'changed_functions':changed,'replay_identical':task==call(b,policy),'isolated_restore_original_error':True,'tasks_dispatched':0,'model_calls':0,'independent_acceptance':False}
if __name__=='__main__':print(json.dumps(main()))
