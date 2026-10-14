import ast,contextlib,copy,hashlib,importlib.util,io,json,os,re,runpy,sys,tempfile
from pathlib import Path
sys.dont_write_bytecode=True
B=Path(__file__).absolute().parent.parent;C=B/'issuer-resource-v3-run-forward-r1';O=Path(__file__).absolute().parent
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='46453b6478b3ea3d19943003a0f430c079e6eefc7dc5486b95ca79bd059b7a6c';man=json.loads(raw);rows=[]
for row in man['files']:
 b=(C/row['path']).read_bytes();assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==row['git_blob_sha1'];rows.append(dict(row,match=True))
with contextlib.redirect_stdout(io.StringIO()) as capture:e=runpy.run_path(str(C/'verification/run.py'))
author=json.loads(capture.getvalue());assert author['tests']==21;(O/'AUTHOR_REPLAY.json').write_text(capture.getvalue());m=e['m'];oldraw=e['raw'];forward=e['new'];old=json.loads(oldraw);plan=m.plan(oldraw,forward);new=plan['new_profile'];cases=[]
def passed(name,ok):assert ok,name;cases.append({'name':name,'status':'PASS'})
def reject(name,call):
 try:call()
 except (ValueError,OSError,TypeError,KeyError):passed(name,True)
 else:raise AssertionError(name)
passed('whole_fixed_plan_exact_value_matches_frozen_CLI_JSON',plan==json.loads((C/'RUN_CANDIDATE_PLAN.json').read_bytes()))
passed('whole_fixed_profile_bytes_match',m.encoded(new)==(C/'profile.forward.json').read_bytes())
passed('whole_fixed_owner_scope_bytes_match',m.encoded(plan['native_issuer_owner_scope'])==(C/'native-issuer-owner-scope.forward.json').read_bytes())
passed('86_pins_exact_reuse_dependencies_same',sum(a['old_sha256']==a['new_sha256'] for a in plan['members'])==86 and old['dependencies']==new['dependencies'] and all(a['old_sha256']!=a['new_sha256'] for a in plan['members'] if a['replacement']))
# Execute actual original/forward pure profile ABI only; no issuer module import.
tree=ast.parse(forward);fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run_profile_contract');env={'require':m.need,'SHA':re.compile('[0-9a-f]{64}'),'hashlib':hashlib,'json':json};exec(compile(ast.Module(body=[fn],type_ignores=[]),'<actual-RUN-profile-contract>','exec'),env)
contract=env['run_profile_contract'];passed('actual_run_profile_ABI_accepts_new_exact_primary',contract(new,new['profiles']['control'])==m.profile_check(new))
reject('current_signed_old_primary_rejects_new_profile',lambda:contract(new,old['profiles']['control']))
reject('new_primary_rejects_old_profile',lambda:contract(old,new['profiles']['control']))
for name,mut in [('overlapping_role',lambda p:p['profiles']['material'].update({'research_deterministic_grant.py':p['profiles']['control']['research_deterministic_grant.py']})),('undeclared_dependency',lambda p:p['dependencies']['research_deterministic_grant.py'].append('absent.py')),('wrong_content_address',lambda p:p.update(source_directory=m.OLD_DIRECTORY))]:
 bad=copy.deepcopy(new);mut(bad);reject('profile_'+name,lambda bad=bad:contract(bad,bad['profiles']['control']))
with tempfile.TemporaryDirectory(dir=O) as tmp:
 root=Path(tmp).resolve();output=root/m.TARGET
 output.parent.mkdir(parents=True);output.mkdir();reject('occupied_candidate_no_overwrite',lambda:m.stage(root,output,plan,forward));passed('occupied_candidate_remains',output.is_dir() and list(output.iterdir())==[]);output.rmdir()
 for name,target in [('09',root/'09_configs/new.json'),('live11',root/new['source_directory']),('other04',root/'04_reports/arbitrary')]:reject('stage_target_'+name,lambda target=target:m.stage(root,target,plan,forward))
 reject('missing_actual87_no_candidate',lambda:m.stage(root,output,plan,forward));passed('missing87_output_not_created',not output.exists())
 p=root/'single';p.write_bytes(b'reviewer_scratch');os.link(p,root/'hardlink');reject('physical_multilink_refused',lambda:m.read(p));(root/'hardlink').unlink()
 folder=root/'aliasdir';folder.symlink_to(root,target_is_directory=True);reject('physical_ancestor_alias_refused',lambda:m.read(folder/'single'))
 oldfstat=m.os.fstat
 class Changed:
  def __init__(self,s):
   for k in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_nlink'):setattr(self,k,getattr(s,k))
   self.st_mtime_ns+=1
 try:
  m.os.fstat=lambda fd:Changed(oldfstat(fd));reject('open_identity_drift_refused',lambda:m.read(p))
 finally:m.os.fstat=oldfstat
passed('stage_prechecks_all_members_before_output_mkdir',m.stage.__code__.co_names.index('read')<m.stage.__code__.co_names.index('mkdir'))
# Precise AST sequencing, not proof that Main actually supplied87 source files.
stage=next(n for n in ast.parse((C/'runtime/build_run_candidate.py').read_bytes()).body if isinstance(n,ast.FunctionDef) and n.name=='stage');loop=next(i for i,n in enumerate(stage.body) if isinstance(n,ast.For));mkdir=next(i for i,n in enumerate(stage.body) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='mkdir');passed('all87_loop_syntax_precedes_first_stage_create',loop<mkdir)
for name,raw2 in [('readonly_native_owner',m.encoded(plan['native_issuer_owner_scope'])),('candidate_profile',m.encoded(new))]:passed(name+'_not_authority',plan['native'] is False and plan['deployed'] is False and plan['new_grant'] is False and plan['scope_changed'] is False)
(O/'SOURCE_READBACK.json').write_text(json.dumps({'manifest_sha256':hashlib.sha256(raw).hexdigest(),'files':len(rows),'bytes':sum(r['bytes'] for r in rows),'rows':rows},indent=2)+'\n')
(O/'INDEPENDENT_RESULTS.json').write_text(json.dumps({'schema':'RUN_v3_candidate_independent_source_v1','tests':len(cases),'cases':cases,'author_replay':21,'actual_pure_profile_ABI_called':True,'actual87_stage_performed':False,'native':False,'issuer_or_application_imported':False,'API':False,'production':False,'candidate_source_edits':False},indent=2)+'\n')
print(json.dumps({'status':'PASS','independent_tests':len(cases),'author_replay':21,'actual87_stage':False}))
