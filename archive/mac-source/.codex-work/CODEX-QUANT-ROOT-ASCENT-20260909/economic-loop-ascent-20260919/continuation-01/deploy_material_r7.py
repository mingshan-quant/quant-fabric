"""Main-owned four-file deployment; the material edge remains separately gated."""
import hashlib
import json
from pathlib import Path
from context import B, REMOTE, run, save, stage_files

qualification=json.loads((B/'r7-native-qualification.json').read_bytes())
if qualification['status']!='NATIVE_PASS':raise ValueError('native_qualification_required')
sources={
 'research_material_projection.py':B/'material-projection-r7/revision-01/candidate/research_material_projection.py',
 'research_development_supply_contract.py':B/'material-projection-r7/revision-01/candidate/research_development_supply_contract.py',
 'research_development_material_reopen.py':B/'material-reopen-r7/candidate/research_development_material_reopen.py',
 'research_development_supply.py':B/'material-reopen-r7/candidate/research_development_supply.py'}
inventory={row['path']:row for row in json.loads((B/'r7-native/input-manifest.json').read_bytes())['files']}
dest=B/'material-r7-deployment';dest.mkdir(exist_ok=True)
pins={}
for name,p in sources.items():
    raw=p.read_bytes();digest=hashlib.sha256(raw).hexdigest()
    if inventory[str(p.relative_to(B.parent))]['sha256']!=digest:raise ValueError('qualified_source_changed')
    target=dest/'candidate'/name;target.parent.mkdir(exist_ok=True)
    if target.exists():
        if target.read_bytes()!=raw:raise ValueError('frozen_candidate_changed')
    else:
        with target.open('xb') as stream:stream.write(raw)
    pins[name]=digest
selected=B/'material-r7-main/revision-01'
for name in ('specification.json','projection.json','reopen-descriptor.json','decision-basis.json'):
    if not (selected/name).is_file():raise ValueError('selected_material_missing')
save('material-r7-deployment/stage.json',stage_files(list((dest/'candidate').iterdir())+list(selected.iterdir())+[B/'deploy_material_r7.py']))
result=run('BASE='+repr(REMOTE)+'\nPINS='+repr(pins)+'\n'+r'''
import datetime,fcntl,hashlib,json,os,sys,tempfile
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'material-r7-deployment'
sha=lambda b:hashlib.sha256(b).hexdigest()
def freeze(p,raw):
 p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():
  if p.read_bytes()!=raw:raise ValueError('preimage_conflict:'+str(p))
 else:
  with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
def replace(p,raw,st=None):
 fd,name=tempfile.mkstemp(prefix='.'+p.name+'.r7.',dir=p.parent)
 try:
  with os.fdopen(fd,'wb') as f:
   f.write(raw);os.fchmod(f.fileno(),(st.st_mode&0o777) if st else 0o644)
   if st:os.fchown(f.fileno(),st.st_uid,st.st_gid)
   f.flush();os.fsync(f.fileno())
  os.replace(name,p)
  fd=os.open(p.parent,os.O_RDONLY)
  try:os.fsync(fd)
  finally:os.close(fd)
 finally:
  if os.path.exists(name):os.unlink(name)
with ExitStack() as stack:
 for p in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(p.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 q=B/'r7-native/qualification.json';value=json.loads(q.read_bytes())
 if value['status']!='NATIVE_PASS':raise ValueError('qualification')
 if sha((R/'00_root_seed/current_root_package.json').read_bytes())!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('root_changed')
 if (D/'receipt.json').exists():raise ValueError('reconcile_existing_install_no_reinstall')
 registry=R/'09_configs/research_programs_v1.json';registry_raw=registry.read_bytes();current=json.loads(registry_raw)
 if current['development_supply'].get('material_reopen'):raise ValueError('another_material_owner')
 old={'research_development_supply.py':'b9bed58bd9f0e81a0ac0d2def1ec7aa5958e0841b5a87b49745370aac78d04bb',
      'research_development_supply_contract.py':'11130514fca4971fb3c7371354320557279f9786ff7aade657e3e5f1c8d48a1f',
      'research_material_projection.py':None,'research_development_material_reopen.py':None}
 preimages={};stats={};candidates={}
 for name,expected in old.items():
  p=R/'10_scripts'/name
  if p.is_symlink():raise ValueError('symlink')
  raw=p.read_bytes() if p.exists() else None
  if (sha(raw) if raw is not None else None)!=expected:raise ValueError('preimage_drift:'+name)
  preimages[name]=raw;stats[name]=p.stat() if p.exists() else None
  if raw is not None:freeze(D/'preimage'/name,raw)
  candidate=(D/'candidate'/name).read_bytes()
  if sha(candidate)!=PINS[name]:raise ValueError('candidate_hash')
  compile(candidate,name,'exec');candidates[name]=candidate
 freeze(D/'preimage/registry.json',registry_raw)
 applied=[]
 try:
  for name in ('research_material_projection.py','research_development_material_reopen.py',
               'research_development_supply_contract.py','research_development_supply.py'):
   replace(R/'10_scripts'/name,candidates[name],stats[name]);applied.append(name)
  sys.path.insert(0,str(R/'10_scripts'))
  import research_development_supply as supply
  import research_development_material_reopen as reopen
  descriptor=B/'material-r7-main/revision-01/reopen-descriptor.json'
  policy,reg=supply.policy_from_registry(R,datetime.datetime.now(datetime.timezone.utc))
  proof=reopen.resolve(R,policy,{'path':str(descriptor.relative_to(R)),'sha256':sha(descriptor.read_bytes())})
  supply.verify_material_predecessor(R,policy,proof)
  if registry.read_bytes()!=registry_raw:raise ValueError('registry_changed_under_lock')
  receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'R7_CODE_INSTALLED_MATERIAL_NOT_ACTIVATED',
   'preimage':old,'files':{'10_scripts/'+k:v for k,v in PINS.items()},
   'qualification_receipt':{'path':str(q.relative_to(R)),'sha256':sha(q.read_bytes())},
   'descriptor_reference':{'path':str(descriptor.relative_to(R)),'sha256':sha(descriptor.read_bytes())},
   'registry_sha256_unchanged':sha(registry_raw),'model_calls':0,'direct_dispatch':False,'service_restart':False}
 except BaseException:
  for name in reversed(applied):
   if preimages[name] is None:(R/'10_scripts'/name).unlink()
   else:replace(R/'10_scripts'/name,preimages[name],stats[name])
  raise
 freeze(D/'receipt.json',(json.dumps(receipt,indent=2)+'\n').encode())
 print(json.dumps({'receipt':receipt,'receipt_sha256':sha((D/'receipt.json').read_bytes())}))
''', 90)
save('material-r7-install.json',result)
receipt=result['receipt']
pins_record={'schema_version':'material_reopen_main_pins_v1','issuer':'MAIN_REVIEWED_R7_DEPLOYMENT',
             **{k:receipt[k] for k in ('files','qualification_receipt','descriptor_reference')}}
save('material-r7-main-pins.json',pins_record)
save('material-r7-main-pins-stage.json',stage_files([B/'material-r7-main-pins.json']))
print(json.dumps(result,indent=2))
