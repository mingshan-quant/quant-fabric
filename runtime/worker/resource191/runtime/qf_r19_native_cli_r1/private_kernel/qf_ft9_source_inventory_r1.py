"""Read-only bounded source identity producer; no loaded/runtime attestation."""
import ast,hashlib,json,os,stat,time
from pathlib import Path

FILES={
 '__init__.py':('version_source','95845714fc8f4a97c0379e2d2980181e3aac0d81398b89ff134254fe69d5c817',972),
 'optimize/backtesting.py':('backtesting_sha256','1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1',82552),
 'persistence/trade_model.py':('trade_model_sha256','0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6',87445),
 'exchange/exchange.py':('exchange_sha256','d37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb',185300),
 'freqtradebot.py':('freqtradebot_sha256','74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294',123483),
}
TOTAL_BYTES=479752
MAX_SECONDS=2.0

def need(ok,code):
 if not ok:raise ValueError('ft9_source_inventory:'+code)

def shape(s):return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink

def physical(path):
 for part in (path,*path.parents):
  s=part.lstat();need(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'source_reparse')
 need(path.resolve(strict=True)==path,'source_physical')


def observe_source_inventory(package_root, *, owned_leaf=False):
 """Bound exactly these original source files, not arbitrary caller paths.

 Root comes from the original runtime resolver/READY. This pure read does not
 authenticate that choice or its live imports; caller cannot use the returned
 source identity alone as installation, Job, grant or native qualification.
 """
 root=Path(package_root);need(root.is_absolute(),'absolute_package_root');physical(root)
 begin=time.monotonic();snapshots=[];identity={};total=0
 for relative,(field,pin,size) in FILES.items():
  path=root/relative;physical(path);before=path.lstat()
  need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size==size,'source_shape_'+field)
  fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0))
  with os.fdopen(fd,'rb') as stream:
   need(shape(os.fstat(stream.fileno()))==shape(before),'source_open_changed')
   raw=stream.read(size+1)
   need(shape(os.fstat(stream.fileno()))==shape(before),'source_read_changed')
  need(len(raw)==size and hashlib.sha256(raw).hexdigest()==pin,'source_hash_'+field)
  total+=len(raw);need(total<=TOTAL_BYTES,'aggregate_source_bound')
  if relative=='__init__.py' and owned_leaf:
   owned_version_fact(raw)
  elif relative=='__init__.py':
   tree=ast.parse(raw)
   versions=[n.value.value for n in tree.body if isinstance(n,ast.Assign) and
    any(isinstance(t,ast.Name) and t.id=='__version__' for t in n.targets) and
    isinstance(n.value,ast.Constant)]
   need(versions==['2026.9'],'declared_version_source')
  else:identity[field]=pin
  snapshots.append((path,shape(before)))
  need(0<=time.monotonic()-begin<=MAX_SECONDS,'source_scan_time_bound')
 for path,before in snapshots:
  physical(path);need(shape(path.lstat())==before,'source_final_changed')
 need(0<=time.monotonic()-begin<=MAX_SECONDS,'source_scan_final_time_bound')
 identity.update(freqtrade_version='2026.9',source_commit='1f394eaebc2f46a83d26971388628707802f8602')
 return dict(schema='FT9_exact_physical_source_inventory_r1',status='SOURCE_IDENTITY_ONLY',
  source_identity=identity,bytes_read=total,files=len(snapshots),elapsed_seconds=time.monotonic()-begin,
  loaded_source_proven=False,installation_proven=False,child_readonly_proven=False,
  grant=False,execution_eligible=False)

# New owned mode uses offline actual31115 facts. Legacy AST remains unchanged.
OWNED_VERSION_BUILD_FACT_REF = {'filename': 'OWNED_V2_FT_VERSION_BUILD_FACT.json', 'bytes': 457, 'sha256': 'ef43226423a2eb8ce2a392d184f9f618f8a172ba8fee7465dbbe1a5815edd64b'}

def owned_version_fact(raw):
 ref=OWNED_VERSION_BUILD_FACT_REF
 need(type(ref)is dict and set(ref)=={'filename','bytes','sha256'},'owned_version_build_fact_missing')
 name=ref['filename']
 need(type(name)is str and name=='OWNED_V2_FT_VERSION_BUILD_FACT.json','owned_version_fixed_fact_path')
 path=Path(__file__).absolute().parent/name;physical(path);before=path.lstat()
 need(stat.S_ISREG(before.st_mode)and before.st_nlink==1 and before.st_size==ref['bytes'] and 0<ref['bytes']<=4096,'owned_version_fact_shape')
 with path.open('rb')as stream:
  need(shape(os.fstat(stream.fileno()))==shape(before),'owned_version_fact_open')
  data=stream.read(ref['bytes']+1)
  need(shape(os.fstat(stream.fileno()))==shape(before)and shape(path.lstat())==shape(before),'owned_version_fact_changed')
 need(len(data)==ref['bytes']and hashlib.sha256(data).hexdigest()==ref['sha256'],'owned_version_fact_hash')
 value=json.loads(data)
 need(value['schema']=='r19_fixed_FT9_declared_version_build_fact_v1'and
  value['compiler']=={'implementation':'cpython','version':[3,11,15]}and
  value['source_bytes']==len(raw)and value['source_sha256']==hashlib.sha256(raw).hexdigest()and
  value['declared_version']=='2026.9','owned_version_build_identity')
 return True
