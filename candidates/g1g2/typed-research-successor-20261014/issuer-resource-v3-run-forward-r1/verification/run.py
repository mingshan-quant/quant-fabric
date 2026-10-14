"""Actual immutable source/profile plan and finite IO negative cases only."""
import ast,copy,hashlib,importlib.util,json,tempfile,types
from pathlib import Path
from datetime import datetime,timezone
H=Path(__file__).resolve().parents[1];p=H/'runtime/build_run_candidate.py';sp=importlib.util.spec_from_file_location('run_candidate',p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)
raw=(H/'inputs/current-e9-profile.json').read_bytes();new=(H/'inputs/research_deterministic_grant_forward_v3.py').read_bytes();v=m.plan(raw,new);cases=[]
def check(n,ok):assert ok,n;cases.append(n)
def reject(n,call):
 try:call()
 except (ValueError,OSError):cases.append(n)
 else:raise AssertionError(n)
check('actual_original_profile_and_reviewed_forward_bytes',v['old_profile_sha256']==m.OLD_PROFILE_SHA and len(v['members'])==87)
check('only_original_issuer_changed',v['changed_members']==['research_deterministic_grant.py'] and v['unrelated_members_exact_reuse']==86)
check('all_dependencies_byte_semantic_equal',v['new_profile']['dependencies']==json.loads(raw)['dependencies'])
check('content_addressed_new_directory_valid',m.profile_check(v['new_profile'])['research_deterministic_grant.py']==m.FORWARD_SHA)
check('current_e9_frozen_profile_unchanged',hashlib.sha256(raw).hexdigest()==m.OLD_PROFILE_SHA)
check('standalone_native_issuer_owner_one_entry',list(v['native_issuer_owner_scope']['entrypoints'].values())==[m.FORWARD_SHA] and v['native_issuer_owner_scope']['import_modules']=={})
reject('modified_original_profile_refused',lambda:m.plan(raw+b' ',new));reject('modified_forward_source_refused',lambda:m.plan(raw,new+b' '))
bad=copy.deepcopy(v['new_profile']);bad['source_directory']=m.OLD_DIRECTORY;reject('stale_content_directory_refused',lambda:m.profile_check(bad))
bad=copy.deepcopy(v['new_profile']);bad['dependencies']['research_deterministic_grant.py'].append('not_in_profile.py');reject('uncovered_dependency_refused',lambda:m.profile_check(bad))
bad=copy.deepcopy(v['new_profile']);bad['profiles']['control']['research_deterministic_grant.py']=True;reject('bool_source_hash_refused',lambda:m.profile_check(bad))
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp).resolve();wrong=root/'other-target';reject('arbitrary_stage_output_refused',lambda:m.stage(root,wrong,v,new));check('wrong_target_no_write',not wrong.exists())
 out=root/m.TARGET
 reject('actual_stage_missing_exact_old_sources_before_write',lambda:m.stage(root,out,v,new));check('missing_original_no_candidate_created',not out.exists())
 bad=copy.deepcopy(v);bad['members'][0]['old_sha256']='0'*64;reject('modified_plan_refused_before_write',lambda:m.stage(root,out,bad,new));check('bad_plan_no_candidate_created',not out.exists())
 good=root/'regular.py';good.write_bytes(b'fixture source\n');content,identity=m.read(good);check('actual_regular_bounded_read',content==b'fixture source\n');link=root/'alias.py';link.symlink_to(good);reject('symbolic_source_alias_refused',lambda:m.read(link));reject('read_capacity_refused',lambda:m.read(good,1))
 # Readonly seam for missing files only; no synthetic87 runtime installation,
 # no Root/source adoption or issuer invocation is claimed.
check('no_native_authority_or_scope_write',v['native'] is False and v['deployed'] is False and v['scope_changed'] is False and v['new_grant'] is False)
print(json.dumps({'schema':'RUN_resource_v3_source_assembly_author_results_v1','status':'PASS','actual_utc':datetime.now(timezone.utc).isoformat(),'tests':len(cases),'cases':cases,'source_plan_uses_actual_profile_and_issuer':True,'live_old87_source_copy_not_performed':True,'native':False,'API_or_Worker_changed':False,'new_grant':False},sort_keys=True))
