"""Root-only offline release recipe; NOT publication/adoption/slot reservation.

Reuses the original fixed193 package() function and original WR inventory / ZIP
validator unchanged, selected from exact pinned Source. Source version197 is a
candidate; Root must check actual Hub named slots and use the original publisher
CAS transaction. No SSH, network, Task, signer, installer, or research is called.
"""
import argparse,ast,builtins,dis,hashlib,io,json,os,stat,sys,types,zipfile,zlib,unicodedata,re
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path,PurePosixPath
import compose_source_197_once as c

ALG=c.U/'worker195-auth-pair-composition-r2-received/original-algorithms'
ORIGINAL_PACKAGE_PIN='ed15a3ea39b3ac3075a8f9114ce8210b597777702e27c03168ff5732e77f864f'
WR_PIN='ee269de88b82a87bb2e92b0a43e9a859d9aaf75874892704bb1752d0a0c3cfab'
TOOLCHAIN={'implementation':'cpython','python':[3,13,3],'zlib_compile':'1.2.12','zlib_runtime':'1.2.12','zipfile_source_sha256':'6c4dc603a4e63d262a3ddb8671dd68eeacfe26ab868bd8898ca52e85885fca44'}

# AST selection loads only reviewed stdlib definitions. It does not invoke any
# received prepare/compose/CLI and never imports the application or a strategy.
def original_functions():
 wr_raw=c.read(ALG/'wr/build_definition.py',65536,WR_PIN)
 names={'need','sha','canonical','encoded','unique','parsed','read','safe','inventory','validate_zip','literal','toolchain'}
 tree=ast.parse(wr_raw);nodes=[n for n in tree.body if type(n) is ast.FunctionDef and n.name in names];c.need({n.name for n in nodes}==names,'ORIGINAL_WR_PURE_ABI')
 env=dict(globals(),TOOLCHAIN=TOOLCHAIN)
 exec(compile(ast.Module(body=nodes,type_ignores=[]),str(ALG/'wr/build_definition.py'),'exec',dont_inherit=True),env)
 raw=c.read(ALG/'wr/inputs/build_fixed193.py',65536,ORIGINAL_PACKAGE_PIN);node=next(n for n in ast.parse(raw).body if type(n) is ast.FunctionDef and n.name=='package')
 exec(compile(ast.Module(body=[node],type_ignores=[]),str(ALG/'wr/inputs/build_fixed193.py'),'exec',dont_inherit=True),env)
 inherit=next(n.value for n in tree.body if type(n) is ast.Assign and type(n.targets[0]) is ast.Name and n.targets[0].id=='INHERIT')
 # Inspect every selected function and every nested code object. Resolve
 # global accesses against this complete original pure dependency namespace;
 # recurse transitively into selected globals, not an assumed one-symbol fix.
 original_dependency_closure(env,names|{'package'})
 return env,ast.literal_eval(inherit)

def original_dependency_closure(env,roots):
 pending=[env[n].__code__ for n in sorted(roots)];seen=set();global_names=set()
 while pending:
  code=pending.pop()
  if code in seen:continue
  seen.add(code)
  for ins in dis.get_instructions(code):
   if ins.opname not in ('LOAD_GLOBAL','LOAD_NAME'):continue
   name=ins.argval;global_names.add(name)
   c.need(name in env or hasattr(builtins,name),'ORIGINAL_PURE_GLOBAL_CLOSURE:'+name)
   value=env.get(name)
   if type(value) is types.FunctionType and value.__globals__ is env:pending.append(value.__code__)
  pending.extend(x for x in code.co_consts if type(x) is types.CodeType)
 return dict(roots=sorted(roots),global_names=sorted(global_names),code_objects=len(seen),unresolved=[])

def read_inventory_member(path,row):
 # Package inventories may contain exact empty __init__.py files. Metadata
 # documents still use c.read's strictly-positive bound unchanged.
 if row['size_bytes'] != 0:return c.read(path,c.MAX_MEMBER,row['sha256'])
 c.need(row['sha256']=='e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855','EMPTY_MEMBER_EXACT_SHA')
 path=Path(path);before=path.lstat()
 shape=lambda v:(v.st_dev,v.st_ino,v.st_mode,v.st_nlink,v.st_size,v.st_mtime_ns,v.st_ctime_ns)
 c.need(path.resolve(strict=True)==path and not any(p.is_symlink() for p in (path,*path.parents)),'EMPTY_MEMBER_ALIAS')
 c.need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size==0,'EMPTY_MEMBER_KIND_SIZE')
 with os.fdopen(os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)),'rb') as f:
  c.need(shape(os.fstat(f.fileno()))==shape(before),'EMPTY_MEMBER_OPEN_CHANGED');raw=f.read(1)
  c.need(shape(os.fstat(f.fileno()))==shape(before),'EMPTY_MEMBER_READ_CHANGED')
 c.need(raw==b'' and shape(path.lstat())==shape(before),'EMPTY_MEMBER_FINAL_CHANGED')
 return raw

def build(composition,output,seed):
 c.need(output.is_absolute() and not output.exists() and output.parent.resolve()==output.parent,'CREATE_ONLY_RELEASE')
 result=c.parsed(c.read(composition/'COMPOSITION_RESULT.json',256*1024));source=c.parsed(c.read(composition/'SOURCE_INVENTORY.json',256*1024))
 c.need(result['worker_version']==c.VERSION and result['source_only'] is True and result['publication'] is False,'SOURCE_VERSION')
 c.need(source.get('profile_integrated') is True and result.get('typed_transition_source_integrated') is True and result.get('member_count_final')==result['members_current'],'COMPLETE_FIRST_NATIVE_TYPED_SOURCE_PENDING')
 rows=source['files'];files={}
 for row in rows:
  n=c.safe(row['path']);raw=read_inventory_member(composition/'package-source'/n,row);c.need(len(raw)==row['size_bytes'],'COMPOSED_SOURCE_SIZE');files[n]=raw
 c.need(len(files)==result['member_count_final'] and c.inventory(files)==rows,'FINAL_SOURCE_INVENTORY')
 env,inherit=original_functions();c.need(env['toolchain']()==TOOLCHAIN,'ORIGINAL_EXACT_TOOLCHAIN')
 blob=env['package'](files,{'generated_utc':seed})
 c.need(len(blob)<=4*1024*1024,'ORIGINAL_AUTHENTICATED_GET_4M_BOUND')
 c.need(env['validate_zip'](blob,env['inventory'](files))==files,'ORIGINAL_ZIP_ROUNDTRIP')
 old=c.parsed(c.read(c.BASE/'local-worker-client_windows_v1.1.23.196_manifest.json',256*1024,c.BASE_META))
 # Same reviewed INHERIT whitelist as original manifest_candidate(), actual196
 # is the real parent. Stale parent release annotations do not become new facts.
 meta={k:deepcopy(old[k]) for k in inherit}
 name='local-worker-client_windows_v'+c.VERSION+'.zip';meta.update(worker_version='V'+c.VERSION,current_worker_version='V'+c.VERSION,
  manifest_id='local-worker-client_windows_v1_V'+c.VERSION,generated_at=seed,updated_at=seed,
  source_hash=c.sha(files['local_worker_client.py']),package_hash=c.sha(blob),zip_sha256=c.sha(blob),package_size_bytes=len(blob),files=env['inventory'](files),
  download_url=old['download_url'].rsplit('/',1)[0]+'/'+name,manifest_url=old['manifest_url'],
  independent_package_acceptance=False,offline_source_build_only=True,publication=False,native_acceptance=False,signature=None,
  source_revision={'schema':'worker197_actual196_PS5_actor_forward_v1','parent_release_identity':result['base_identity'],
   'composition_sha256':c.sha(c.read(composition/'COMPOSITION_RESULT.json',256*1024)),
   'source_inventory_sha256':c.sha(c.read(composition/'SOURCE_INVENTORY.json',256*1024)),
   'original_R4_task_sha256':'ab12118623f3678742431b0539f21864003368976e86993f9352b0afcf265b9a',
   'research_identity_or_economic_values_changed':False,'candidate_version_reserved':False,'Windows_Git_HEAD_observed':False})
 raw=env['encoded'](meta);semantic=env['canonical'](meta);c.need(len(raw)<=256*1024,'ORIGINAL_WHOLE_MANIFEST_256K')
 identity=dict(schema='worker197_offline_release_identity_v1',worker_version=c.VERSION,source_hash=meta['source_hash'],package_name=name,
  package_bytes=len(blob),package_sha256=c.sha(blob),manifest_name=name.removesuffix('.zip')+'_manifest.json',manifest_bytes=len(raw),
  manifest_sha256=c.sha(raw),manifest_identity_hash=c.sha(semantic),members=len(files),source_only=True,publication=False,native_acceptance=False,version_reserved=False,signature=None)
 output.mkdir(mode=0o700)
 for n,b in [(name,blob),(identity['manifest_name'],raw),('SEMANTIC_MANIFEST.json',semantic),('RELEASE_IDENTITY.json',env['encoded'](identity))]:c.create(output,n,b)
 c.create(output,'BUILD_RESULT.json',env['encoded']({'schema':'worker197_single_original_package_build_v1','actual_utc':datetime.now(timezone.utc).isoformat(),
  'identity':identity,'original_package_source_sha256':ORIGINAL_PACKAGE_PIN,'original_WR_source_sha256':WR_PIN,'toolchain':env['toolchain'](),
  'publication':False,'version_reserved':False,'native_or_research_executed':False,'source_only':True,'Root_fresh_Hub_slot_and_original_publication_CAS_still_required':True}))
 print(json.dumps(identity,sort_keys=True));return identity

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--composition',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--build-seed-utc',required=True);a=p.parse_args();build(a.composition,a.output,a.build_seed_utc)
