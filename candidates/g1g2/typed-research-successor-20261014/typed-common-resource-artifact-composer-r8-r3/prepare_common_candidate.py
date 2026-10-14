"""Compose fixed new source files into a NEW R7-r4 report candidate only."""
from pathlib import Path
import argparse,ast,hashlib,importlib.util,json,os,stat
ROOT=Path(__file__).resolve().parent.parent
R7=ROOT/'typed-ft9-kernel-parent-r7-r4'
RESOURCE=ROOT/'typed-common-resource-custody-r8-r2'
ARTIFACT=ROOT/'typed-ft9-artifact-init-r8-r3'

def read(p):
 s=p.lstat();shape=lambda v:(v.st_dev,v.st_ino,v.st_mode,v.st_nlink,v.st_size,v.st_mtime_ns,v.st_ctime_ns)
 if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_size>1048576:raise ValueError('FIXED_SOURCE_SHAPE')
 b=p.read_bytes()
 if shape(s)!=shape(p.lstat()):raise ValueError('FIXED_SOURCE_CHANGED')
 return b

def sha(b):return hashlib.sha256(b).hexdigest()

def stage(base,target):
 script=R7/'assemble_source_candidate.py'
 if sha(read(script))!='ae048d4c0b19f66ef0c5faf592a5dc58f7237023fba7f35d39dfc8937b9cd8e4':raise ValueError('R7_ASSEMBLER_PIN')
 spec=importlib.util.spec_from_file_location('_fixed_source_only_R7_assembler',script);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 module.stage(base,target)
 index_path=target/'TYPED_IMPLEMENTATION_PINS.json';index=json.loads(read(index_path));old=sha(read(index_path));changed=[]
 for package,pin in ((RESOURCE,'32acfdb26688378971a64626c6c88e48029dbcddba5ba0429b640f597561645c'),(ARTIFACT,'bb7ce0c0af1041cf66fceed48ee082bd8c188d81729df449cd2fbbf9916d0dcf')):
  manifest_raw=read(package/'MANIFEST.json')
  if sha(manifest_raw)!=pin:raise ValueError('DELTA_MANIFEST_PIN')
  manifest=json.loads(manifest_raw)
  for row in manifest['files']:
   raw=read(package/row['path'])
   if len(raw)!=row['bytes'] or sha(raw)!=row['sha256']:raise ValueError('DELTA_SOURCE_MEMBER')
  for p in sorted((package/'runtime').rglob('*.py')):
   b=read(p);dest=target/p.relative_to(package);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b)
   rel=dest.relative_to(target/'runtime');name='.'.join(rel.with_suffix('').parts)
   if dest.name=='__init__.py':name=name[:-9]
   index['members'][name]=dict(path=str(dest.relative_to(target)),bytes=len(b),sha256=sha(b));changed.append(str(dest.relative_to(target)))
 b=(json.dumps(index,indent=2)+'\n').encode();index_path.write_bytes(b)
 checker=target/'runtime/qf_typed_migration_r2/loaded.py';text=read(checker).decode();literal="INDEX_SHA='"+old+"'"
 if text.count(literal)!=1:raise ValueError('CURRENT_INDEX_CHECKER')
 checker.write_text(text.replace(literal,"INDEX_SHA='"+sha(b)+"'"))
 rows=[]
 for p in sorted(target.rglob('*')):
  if p.is_file() and '__pycache__' not in p.parts and p.name not in ('R7_SOURCE_ASSEMBLY.json','COMMON_SOURCE_ASSEMBLY.json'):
   b=read(p);rows.append(dict(path=str(p.relative_to(target)),bytes=len(b),sha256=sha(b)))
 report=dict(schema='FT9_common_v5_custody_artifact_source_composition_r8',status='SOURCE_STAGED_NOT_INSTALLED',files=rows,
  changed_members=changed,index_sha256=sha(read(index_path)),resource_wire='original v5 same current dispatch cut; no fabricated fields',
  artifact_mode='finite original v1 artifact/marker with original final readonly validator',production=False,grant=False,resources=False)
 (target/'COMMON_SOURCE_ASSEMBLY.json').write_text(json.dumps(report,indent=2)+'\n');return report


def worker_no_cache_source(original):
 """Deterministic source prelude, after docstring/futures and before imports.

 Main applies this to its actual composition, never a stale full Worker copy.
 It disables new parent pycache effects; no existing cache is deleted/rewritten.
 """
 tree=ast.parse(original);position=0
 for i,node in enumerate(tree.body):
  if (i==0 and isinstance(node,ast.Expr) and isinstance(node.value,ast.Constant) and isinstance(node.value.value,str)) or isinstance(node,ast.ImportFrom) and node.module=='__future__':position=node.end_lineno
  else:break
 lines=original.splitlines(keepends=True);prelude='import sys as _qf_source_cache_sys\n_qf_source_cache_sys.dont_write_bytecode = True\n'
 result=''.join(lines[:position])+prelude+''.join(lines[position:]);ast.parse(result)
 if result.replace(prelude,'',1)!=original:raise ValueError('WORKER_ORIGINAL_INVERSE')
 return result

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--base',type=Path,required=True);p.add_argument('--target',type=Path,required=True);a=p.parse_args()
 r=stage(a.base.absolute(),a.target.absolute());print(json.dumps({k:v for k,v in r.items() if k!='files'}))
