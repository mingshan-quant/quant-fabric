"""Frozen physical Main driver. No CLI, no caller paths, no execution by default."""
from pathlib import Path
import hashlib,json,os,resource,stat,sys,types
MODE=None
SEAL=None
STAGE=Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_AF6_EXEC62_FIXED_NEXT_STAGES_R2')
SOURCE_PINS=None  # populated by the offline fixed generator, never on Root
SDK_PIN=None

def need(ok,why):
 if not ok:raise ValueError(why)
def read(path,want):
 need(type(want)is dict and set(want)=={'bytes','sha256'},'FIXED_SOURCE_PIN_REQUIRED')
 need(path.resolve(strict=True)==path,'PHYSICAL_FIXED_SOURCE')
 fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 try:
  s=os.fstat(fd);need(stat.S_ISREG(s.st_mode)and s.st_uid==0 and s.st_nlink==1 and not s.st_mode&0o022 and s.st_size==want['bytes']<=2000000,'FIXED_ROOT_SOURCE_FILE')
  with os.fdopen(os.dup(fd),'rb')as f:b=f.read(2000001)
  key=lambda t:(t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns,t.st_mode,t.st_uid,t.st_nlink)
  need(key(s)==key(os.fstat(fd))==key(path.lstat())and len(b)==want['bytes']and hashlib.sha256(b).hexdigest()==want['sha256'],'FIXED_SOURCE_BYTES')
  return b
 finally:os.close(fd)
def load(name,raw):
 m=types.ModuleType(name);m.__file__=str(STAGE/'source'/(name+'.py'));sys.modules[name]=m
 exec(compile(raw,m.__file__,'exec'),m.__dict__);return m

def main():
 need(MODE in('install','start','loaded','parent')and SEAL is not None,'DEFAULT_OFF_ACTUAL_MAIN_SEAL_REQUIRED')
 need(sys.flags.isolated and sys.dont_write_bytecode,'ISOLATED_NO_BYTECODE_DRIVER_REQUIRED')
 for kind,limit in((resource.RLIMIT_AS,672*1024**2),(resource.RLIMIT_CPU,60),(resource.RLIMIT_CORE,0)):
  soft,hard=resource.getrlimit(kind);bound=limit if hard==resource.RLIM_INFINITY else min(limit,hard)
  resource.setrlimit(kind,(bound,bound))
 need(os.geteuid()==0 and sys.argv[1:]==[]and Path(__file__).resolve(strict=True)==Path(__file__)
   and Path(__file__).parent==STAGE,'FIXED_PHYSICAL_DRIVER_NO_CLI')
 need(type(SOURCE_PINS)is dict and set(SOURCE_PINS)=={'ordinary_context.py','ordinary_stages.py','probe_adapter.py','original_prepare_483c.py','original_adopt.py','original_cold.py'},'EXACT_SIX_MAIN_SOURCE_FILES')
 raw={n:read(STAGE/'source'/n,w)for n,w in SOURCE_PINS.items()}
 sdk=json.loads(read(STAGE/'evidence/SDK523.json',SDK_PIN))
 P=load('ordinary_context',raw['ordinary_context.py']);P.initialize_helpers(raw['original_prepare_483c.py'],raw['original_adopt.py'])
 P.SEAL=SEAL;P.seal_guard(SEAL);P.directory(STAGE);P.directory(P.E);P.directory(P.CONFIG.parent)
 P.guard(P.identity,reserve_image=False);x=P.source(P.MANIFEST_PIN['sha256'])
 M=load('ordinary_stages',raw['ordinary_stages.py']);M.sdk(P,sdk)
 if MODE=='cold':
  M=load('probe_adapter',raw['probe_adapter.py']);result=M.run_closed_probe(P,P.MANIFEST_PIN['sha256'],P.identity,raw['original_cold.py'])
 else:
  result=M.run(MODE,P,x,sdk)
 print(json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False))
if __name__=='__main__':main()
