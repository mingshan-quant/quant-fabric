"""Exact instance-method forward delta; no native or production."""
import ast,contextlib,hashlib,io,json,runpy,sys,types
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).absolute().parent.parent
C=ROOT/'typed-engine-migration-r2/resource-producer-r3-checkpoint-forward-r2'
OLD=C.parent/'resource-producer-r3-checkpoint-forward-r1';OUT=Path(__file__).absolute().parent
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='36a7a1e77ba5609c1338643b4ba837402977c478f3ecd65619500a7d735b94c7'
manifest=json.loads(raw);rows=[]
for row in manifest['files']:
 b=(C/row['path']).read_bytes();assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==row['git_blob_sha1'];rows.append(dict(row,match=True))
with contextlib.redirect_stdout(io.StringIO()) as capture:e=runpy.run_path(str(C/'verification/run.py'))
author=json.loads(capture.getvalue());assert author['tests']==19;(OUT/'AUTHOR_REPLAY.json').write_text(capture.getvalue())
actual=e['actual'];cp=e['cp'];resources=e['resources'];resource=e['resource'];day=e['day'];meta=e['meta']
cases=[]
def ok(name):cases.append(dict(name=name,status='PASS'))
def refuses(name,fn):
 try:fn()
 except (ValueError,AttributeError,KeyError,TypeError):ok(name)
 else:raise AssertionError(name)
fn=e['nested'](compile((OLD/'runtime/qf_typed_migration_r2/resources.py').read_bytes(),str(OLD/'runtime/qf_typed_migration_r2/resources.py'),'exec',dont_inherit=True),'original_reads')
prior=types.FunctionType(fn,vars(resources))
for name in ('read','load','recovery'):
 setattr(actual.checkpoint,name,lambda *a,**k:({},'fake'))
 prior(actual,resource,day);ok('old_r1_'+name+'_CE_reproduced')
 refuses('new_'+name+'_function_shadow_refused',lambda:resources.original_reads(actual,resource,day));delattr(actual.checkpoint,name)
 setattr(actual.checkpoint,name,types.MethodType(lambda *a,**k:({},'fake'),actual.checkpoint))
 refuses('new_'+name+'_wrong_function_same_self_refused',lambda:resources.original_reads(actual,resource,day));delattr(actual.checkpoint,name)
 other=object.__new__(meta.MetadataCheckpoint)
 setattr(actual.checkpoint,name,types.MethodType(getattr(cp.Checkpoint,name),other))
 refuses('new_'+name+'_original_function_wrong_self_refused',lambda:resources.original_reads(actual,resource,day));delattr(actual.checkpoint,name)
 setattr(actual.checkpoint,name,types.MethodType(getattr(cp.Checkpoint,name),actual.checkpoint))
 resources.original_reads(actual,resource,day);ok('new_'+name+'_exact_function_self_equivalent_allowed');delattr(actual.checkpoint,name)
 resources.original_reads(actual,resource,day);ok('new_'+name+'_restored_inherited_binding_allowed')
a=ast.parse((OLD/'runtime/qf_typed_migration_r2/resources.py').read_bytes());b=ast.parse((C/'runtime/qf_typed_migration_r2/resources.py').read_bytes())
functions=lambda t:{n.name:ast.dump(n,include_attributes=False) for n in t.body if isinstance(n,ast.FunctionDef)}
aa,bb=functions(a),functions(b);assert set(aa)==set(bb) and [k for k in aa if aa[k]!=bb[k]]==['original_reads'];ok('only_original_reads_function_AST_changed_from_r1')
result=dict(schema='independent_CP_bound_method_forward_r2',cases=cases,tests=len(cases),prior_r1_CEs_closed=True,source_edits=False,production=False,native=False,Windows=False,API=False,Provider=False)
(OUT/'INDEPENDENT_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n')
(OUT/'SOURCE_READBACK.json').write_text(json.dumps(dict(manifest_sha256=hashlib.sha256(raw).hexdigest(),files=len(rows),bytes=sum(r['bytes'] for r in rows),rows=rows),indent=2)+'\n')
print(json.dumps(dict(author_tests=19,independent_tests=len(cases),all_members_match=True)))
