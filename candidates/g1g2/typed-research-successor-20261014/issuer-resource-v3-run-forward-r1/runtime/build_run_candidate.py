"""Exact e9 -> resource-v3 RUN candidate assembly. No live adoption or import.

Pure plan consumes fixed profile/issuer bytes. Stage reads every original RUN
member before creating a candidate under04_reports; it never writes11_packages,
09_configs, an installed API/Worker or an authenticated scope. Main owns adoption.
"""
import argparse,ast,copy,hashlib,json,os,stat
from pathlib import Path,PurePosixPath
OLD_PROFILE_SHA='a40ac5a696da6c08df72bb11371e7f007de5318a5fd1c963ff2ac12bc556f7b9'
OLD_DIRECTORY='11_packages/research_supply/run-source-e9c577d246ad8604b8ecdfe4f5a485a941fce246d69d1ebfff3de95db5165ac6/runtime'
OLD_ISSUER_SHA='0745a2ccb696b79c656f3e3f18dbd9a9044f9b8776a7b295e3b08141ae5bcbc6'
FORWARD_SHA='bd03c1f1ba17fb704bb256efc01de0150ea54c7ef2402e47da02d3fe80934725'
MAX_FILE=524288
MAX_ALL=64*1024**2
TARGET='04_reports/issuer-resource-v3-run-candidate-20261014-r1'
def need(ok,code):
 if not ok:raise ValueError('RUN_v3_forward:'+code)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(v):return (json.dumps(v,ensure_ascii=True,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def profile_check(v):
 need(type(v) is dict and set(v)=={'schema_version','mission','profiles','dependencies','source_directory'},'profile_fields')
 need(v['schema_version']=='deterministic_RUN_role_source_profile_v1' and v['mission']=='CODEX-QUANT-ROOT-ASCENT-20260909','profile_scope')
 need(type(v['profiles']) is dict and set(v['profiles'])=={'control','material','result'},'profile_roles')
 pins={}
 for role,group in v['profiles'].items():
  need(type(group) is dict and 1<=len(group)<=32,'role_count')
  for name,pin in group.items():
   parts=name[:-3].split('/')
   need(name.endswith('.py') and 1<=len(parts)<=2 and all(p.isidentifier() for p in parts) and name not in pins and type(pin) is str and len(pin)==64 and all(c in '0123456789abcdef' for c in pin),'profile_member')
   pins[name]=pin
 need(type(v['dependencies']) is dict and set(v['dependencies'])==set(pins),'dependency_inventory')
 for name,deps in v['dependencies'].items():
  need(type(deps) is list and deps==sorted(set(deps)) and all(d in pins for d in deps),'dependency_closure')
 ident=sha(json.dumps({'profiles':v['profiles'],'dependencies':v['dependencies']},sort_keys=True,separators=(',',':')).encode())
 need(v['source_directory']=='11_packages/research_supply/run-source-'+ident+'/runtime','profile_content_identity')
 return pins

def plan(profile_raw,forward_raw):
 need(len(profile_raw)==22571 and sha(profile_raw)==OLD_PROFILE_SHA,'original_profile_identity')
 need(len(forward_raw)==75345 and sha(forward_raw)==FORWARD_SHA,'reviewed_forward_issuer_identity')
 old=json.loads(profile_raw);pins=profile_check(old)
 need(old['source_directory']==OLD_DIRECTORY and pins['research_deterministic_grant.py']==OLD_ISSUER_SHA and len(pins)==87,'actual_e9_preimage')
 ast.parse(forward_raw)
 new=copy.deepcopy(old);new['profiles']['control']['research_deterministic_grant.py']=FORWARD_SHA
 ident=sha(json.dumps({'profiles':new['profiles'],'dependencies':new['dependencies']},sort_keys=True,separators=(',',':')).encode());new['source_directory']='11_packages/research_supply/run-source-'+ident+'/runtime'
 after=profile_check(new)
 need({k:v for k,v in pins.items() if k!='research_deterministic_grant.py'}=={k:v for k,v in after.items() if k!='research_deterministic_grant.py'} and new['dependencies']==old['dependencies'],'unrelated_RUN_source_changed')
 members=[{'name':name,'old_path':OLD_DIRECTORY+'/'+name,'old_sha256':pin,'new_path':new['source_directory']+'/'+name,'new_sha256':after[name],'replacement':name=='research_deterministic_grant.py'} for name,pin in sorted(pins.items())]
 owners={'schema_version':'research_consumer_owner_scope_v1','entrypoints':{'/opt/quant-fabric/'+new['source_directory']+'/research_deterministic_grant.py':FORWARD_SHA},'import_modules':{}}
 return {'schema':'exact_original_RUN_resource_v3_candidate_plan_v1','old_profile_sha256':OLD_PROFILE_SHA,'new_profile':new,'new_profile_sha256':sha(encoded(new)),'native_issuer_owner_scope':owners,'native_issuer_owner_scope_sha256':sha(encoded(owners)),'members':members,'unrelated_members_exact_reuse':86,'changed_members':['research_deterministic_grant.py'],'native':False,'deployed':False,'scope_changed':False,'new_grant':False}

def physical(p):
 p=Path(p).absolute();need(p.resolve(strict=True)==p,'physical_path')
 for q in (p,*p.parents):need(not stat.S_ISLNK(q.lstat().st_mode),'path_alias')
 return p

def read(p,limit=MAX_FILE):
 p=physical(p);before=p.lstat();need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=limit,'regular_file_bound')
 shape=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
 with os.fdopen(fd,'rb') as f:
  need(shape(os.fstat(f.fileno()))==shape(before),'open_changed');raw=f.read(limit+1)
  need(len(raw)==before.st_size and shape(os.fstat(f.fileno()))==shape(before),'read_changed')
 need(shape(p.lstat())==shape(before),'path_changed');return raw,shape(before)

def stage(root,output,candidate,forward_raw):
 fixed_profile,_=read(Path(__file__).resolve().parents[1]/'inputs/current-e9-profile.json',131072)
 need(candidate==plan(fixed_profile,forward_raw),'fixed_candidate_plan_changed')
 root=physical(root);need(root.is_dir() and output==root/TARGET and output.resolve()==output and not output.exists(),'fixed_unused_candidate_target')
 values={};observed=[];total=0
 # All87 originals, including old issuer, are proved before any stage write.
 for row in candidate['members']:
  path=root/row['old_path'];raw,identity=read(path);need(sha(raw)==row['old_sha256'],'old_RUN_member_changed')
  total+=len(raw);need(total<=MAX_ALL,'aggregate_read_bound');observed.append((path,identity))
  values[row['name']]=forward_raw if row['replacement'] else raw
 need(len(values)==87 and sha(forward_raw)==FORWARD_SHA,'complete_fixed_payloads')
 output.parent.mkdir(parents=True,exist_ok=True);physical(output.parent);output.mkdir(mode=0o700)
 def frozen(path,raw):
  need(path.is_relative_to(output) and path.resolve()==path,'candidate_path_alias');path.parent.mkdir(parents=True,exist_ok=True)
  fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
  with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 rows=[]
 for row in candidate['members']:
  raw=values[row['name']];target=output/row['new_path'];frozen(target,raw);verified,_=read(target);need(verified==raw and sha(raw)==row['new_sha256'],'candidate_member_readback')
  rows.append(dict(path=row['new_path'],bytes=len(raw),sha256=sha(raw)))
 frozen(output/'profile.json',encoded(candidate['new_profile']));frozen(output/'native-issuer-owner-scope.json',encoded(candidate['native_issuer_owner_scope']))
 for p,before in observed:
  _,after=read(p);need(after==before,'old_RUN_changed_during_stage')
 receipt={'schema':'RUN_resource_v3_candidate_exact_stage_receipt_v1','status':'CANDIDATE_STAGED_NOT_DEPLOYED','files':rows,'old_profile_sha256':OLD_PROFILE_SHA,'new_profile_sha256':candidate['new_profile_sha256'],'original_members_read':87,'read_bytes':total,'scope_or_registry_written':False,'new_grant':False,'native':False,'automatic_retry':False}
 frozen(output/'STAGE_RECEIPT.json',encoded(receipt));return receipt

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path);p.add_argument('--stage',action='store_true');a=p.parse_args();here=Path(__file__).resolve().parents[1]
 old,_=read(here/'inputs/current-e9-profile.json',131072);forward,_=read(here/'inputs/research_deterministic_grant_forward_v3.py');candidate=plan(old,forward)
 if a.stage:
  need(a.root is not None and a.root.is_absolute(),'stage_root_required');result=stage(a.root,a.root/TARGET,candidate,forward)
 else:result=candidate
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':
 try:main()
 except Exception as error:
  if type(error) is ValueError and str(error).startswith('RUN_v3_forward:'):
   predicate=str(error).split(':',1)[1]
  elif isinstance(error,FileNotFoundError):predicate='SOURCE_ABSENT'
  elif isinstance(error,PermissionError):predicate='SOURCE_ACCESS_REFUSED'
  elif isinstance(error,OSError):predicate='SOURCE_OS_UNPROVEN'
  else:predicate='UNMAPPED_SOURCE_FAILURE'
  print(json.dumps({'schema':'RUN_resource_v3_candidate_failure_v1','status':'HELD_NO_DEPLOY_NO_RETRY','predicate':predicate,'raw_error_exported':False,'partial_candidate_is_not_adopted':True,'new_grant':False,'automatic_retry':False}));raise SystemExit(2)
