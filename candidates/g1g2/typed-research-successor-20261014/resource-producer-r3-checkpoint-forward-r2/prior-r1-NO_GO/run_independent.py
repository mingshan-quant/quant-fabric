"""Checkpoint subclass delta only: original code/scratch fixtures, no native."""
import ast,contextlib,copy,hashlib,io,json,runpy,sys,types
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).absolute().parent.parent
C=ROOT/'typed-engine-migration-r2/resource-producer-r3-checkpoint-forward-r1'
R3=C.parent/'resource-producer-r3';OUT=Path(__file__).absolute().parent
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='2f39915c05d00dd092cfd186466f98ad2a9a268728a2543ed3d020253c982acf'
m=json.loads(raw);rows=[]
for r in m['files']:
 b=(C/r['path']).read_bytes();assert len(b)==r['bytes'] and hashlib.sha256(b).hexdigest()==r['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==r['git_blob_sha1'];rows.append(dict(r,match=True))
(OUT/'SOURCE_READBACK.json').write_text(json.dumps(dict(manifest_sha256=hashlib.sha256(raw).hexdigest(),files=len(rows),bytes=sum(r['bytes'] for r in rows),rows=rows),indent=2)+'\n')
with contextlib.redirect_stdout(io.StringIO()) as capture:e=runpy.run_path(str(C/'verification/run.py'))
author=json.loads(capture.getvalue());assert author['tests']==11;(OUT/'AUTHOR_REPLAY.json').write_text(capture.getvalue())
cases=[];ce=[]
def ok(name):cases.append(dict(name=name,status='PASS'))
def refuses(name,fn):
 try:fn()
 except (ValueError,KeyError,TypeError,AttributeError):ok(name)
 else:raise AssertionError(name)
r=e['resources'];actual=e['actual'];cp=e['cp'];meta=e['meta'];live=e['live'];resource=e['resource'];day=e['day']
original_code=compile((R3/'runtime/qf_typed_migration_r2/resources.py').read_bytes(),str(R3/'runtime/qf_typed_migration_r2/resources.py'),'exec',dont_inherit=True)
fn=e['nested'](original_code,'original_reads');old=types.FunctionType(fn,vars(r))
refuses('execute_old_R3_original_reads_on_actual_Live_ctor_rejects',lambda:old(actual,resource,day))
r.original_reads(actual,resource,day);ok('new_original_reads_accepts_exact_current_MetadataCheckpoint_constructor')
oldtree=ast.parse((R3/'runtime/qf_typed_migration_r2/resources.py').read_bytes());newtree=ast.parse((C/'runtime/qf_typed_migration_r2/resources.py').read_bytes())
funcs=lambda t:{n.name:ast.dump(n,include_attributes=False) for n in t.body if isinstance(n,ast.FunctionDef)}
a,b=funcs(oldtree),funcs(newtree);assert set(a)==set(b) and [name for name in a if a[name]!=b[name]]==['original_reads','acquire'];ok('only_original_reads_and_acquire_AST_changed')
for key,holder,value in [('decode',meta,lambda x:{}),('plain',meta,lambda x:None),('c',meta,types.SimpleNamespace())]:
 prior=getattr(holder,key);setattr(holder,key,value);refuses('metadata_'+key+'_binding_drift',lambda:r.original_reads(actual,resource,day));setattr(holder,key,prior)
prior=meta.MetadataCheckpoint.metadata_owned
def false_wrapper(*a,**kw):return prior(*a,**kw)
false_wrapper.__wrapped__=prior.__wrapped__;meta.MetadataCheckpoint.metadata_owned=false_wrapper
refuses('metadata_context_wrapper_drift',lambda:r.original_reads(actual,resource,day));meta.MetadataCheckpoint.metadata_owned=prior
for name in ('read','recovery'):
 prior=getattr(cp.Checkpoint,name);setattr(cp.Checkpoint,name,lambda *a:None);refuses('inherited_'+name+'_class_body_drift',lambda:r.original_reads(actual,resource,day));setattr(cp.Checkpoint,name,prior)
for name in ('read','load','recovery'):
 setattr(actual.checkpoint,name,lambda *a,**k:({},'synthetic_fake'))
 r.original_reads(actual,resource,day)
 ce.append(dict(name='INSTANCE_'+name.upper()+'_SHADOW_ACCEPTED',type_is_exact_MetadataCheckpoint=True,class_body_and_sources_unchanged=True,actual_call_target_is_replaced=True,qualification_refuses=False,native=False))
 delattr(actual.checkpoint,name)
r.original_reads(actual,resource,day);ok('restored_instance_has_original_bound_methods')
result=dict(schema='independent_checkpoint_forward_source_cases_r1',cases=cases,counterexamples=ce,author_cases=11,native=False,Windows=False,Provider=False,API=False,source_edits=False,scratch_constructor_fixture=True)
(OUT/'INDEPENDENT_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(dict(tests=len(cases),counterexamples=len(ce))))
