"""Stage an immutable source candidate only, never install/adopt/execute it."""
import argparse,hashlib,json,shutil,os,stat
from pathlib import Path

def digest(raw):return hashlib.sha256(raw).hexdigest()
def shape(s):return (s.st_dev,s.st_ino,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)

def read(path):
 s=path.lstat()
 if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or stat.S_ISLNK(s.st_mode) or s.st_size>1048576:raise ValueError('SOURCE_SHAPE')
 raw=path.read_bytes()
 if shape(path.lstat())!=shape(s):raise ValueError('SOURCE_CHANGED')
 return raw

def stage(base,target):
 here=Path(__file__).resolve().parent
 if target.exists():raise ValueError('NEW_EMPTY_CANDIDATE_REQUIRED')
 manifest=json.loads(read(base/'MANIFEST.json'))
 # Verify fixed R8-r3 source-only base without replaying its application checks.
 if digest(read(base/'MANIFEST.json'))!=BASE_MANIFEST_SHA:raise ValueError('ORIGINAL_BASE_MANIFEST')
 for row in manifest['files']:
  raw=read(base/row['path'])
  if len(raw)!=row['bytes'] or digest(raw)!=row['sha256']:raise ValueError('ORIGINAL_BASE_MEMBER')
 shutil.copytree(base,target)
 for old in ('MANIFEST.json','AUTHOR_RESULTS.json'):
  if (target/old).exists():(target/old).unlink()
 for f in sorted((here/'runtime').rglob('*')):
  if f.is_file():
   raw=read(f);dest=target/f.relative_to(here);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
 index_path=target/'TYPED_IMPLEMENTATION_PINS.json';index=json.loads(read(index_path))
 for f in sorted((target/'runtime/qf_ft9_kernel_parent_r7').rglob('*.py')):
  rel=f.relative_to(target/'runtime');name='.'.join(rel.with_suffix('').parts)
  if f.name=='__init__.py':name=name[:-9]
  raw=read(f);index['members'][name]=dict(path=str(f.relative_to(target)),bytes=len(raw),sha256=digest(raw))
 for name in ('io','finite_execution','parent_effects'):
  f=target/f'runtime/qf_typed_migration_r2/{name}.py';raw=read(f)
  index['members']['qf_typed_migration_r2.'+name]=dict(path=str(f.relative_to(target)),bytes=len(raw),sha256=digest(raw))
 raw=(json.dumps(index,indent=2)+'\n').encode();index_path.write_bytes(raw)
 checker=target/'runtime/qf_typed_migration_r2/loaded.py';text=read(checker).decode();old="INDEX_SHA='021950be32d5b1e369d93703f2cd3e33f387f628d890b478d6685d2cbfe94b20'"
 if text.count(old)!=1:raise ValueError('ORIGINAL_INDEX_CHECKER')
 checker.write_text(text.replace(old,"INDEX_SHA='"+digest(raw)+"'"))
 rows=[]
 for f in sorted(target.rglob('*')):
  if not f.is_file() or '__pycache__' in f.parts:continue
  raw=read(f);rows.append(dict(path=str(f.relative_to(target)),bytes=len(raw),sha256=digest(raw)))
 report=dict(schema='FT9_kernel_parent_source_candidate_r7',status='SOURCE_STAGED_NOT_INSTALLED',files=rows,
  implementation_index_sha256=digest(index_path.read_bytes()),source_only=True,grant=False,resources=False)
 (target/'R7_SOURCE_ASSEMBLY.json').write_text(json.dumps(report,indent=2)+'\n')
 return report

BASE_MANIFEST_SHA='89a8a892d41ac4ba82287ac6a549acbd88e30d2c975e8c17ca8a936c8a3a3a3c'
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--base',type=Path,required=True);p.add_argument('--target',type=Path,required=True);a=p.parse_args()
 r=stage(a.base.absolute(),a.target.absolute());print(json.dumps({k:v for k,v in r.items() if k!='files'}))
