from pathlib import Path
import ast,ctypes,hashlib,importlib.util,io,json,os,sqlite3,subprocess,sys,tempfile,time,unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlparse,unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent;B=Path('/workspace/deterministic-grant-intake-r1-20261011');S=HERE/'original-fixed'
TMP=Path('/tmp/hubcut-r2-readonly-'+str(os.getpid()));TMP.mkdir();tempfile.tempdir=str(TMP)
BLOCKED=[];CHILDREN=[];SCRATCH_DB=[]
def allowed(p):
 if isinstance(p,int):p=os.readlink('/proc/self/fd/'+str(p))
 return any(Path(p).resolve().is_relative_to(v) for v in (HERE,TMP))
def audit(e,a):
 if e.startswith('socket.') or e in ('os.system','os.exec','os.fork','os.posix_spawn','ctypes.dlopen'):
  BLOCKED.append(e);raise RuntimeError('review_forbidden_effect')
 if e=='subprocess.Popen':
  if list(a[1])!=[sys.executable,'-I','-B','-'] or a[3]!={}:BLOCKED.append(e);raise RuntimeError('review_child_not_fixed_reader')
  CHILDREN.append('scratch_original_readonly_query')
 if e=='sqlite3.connect':
  p=str(a[0]);p=unquote(urlparse(p).path) if p.startswith('file:') else p
  if not Path(p).resolve().is_relative_to(TMP):BLOCKED.append(e);raise RuntimeError('outside_scratch_DB')
  SCRATCH_DB.append(p)
 if e=='open':
  p,m,f=a
  if ((isinstance(m,str) and any(v in m for v in 'wax+')) or f&(1|2|64|512|1024)) and not allowed(p):BLOCKED.append(e);raise RuntimeError('outside_review_write')
 if e in ('os.remove','os.rmdir','os.mkdir','os.chmod') and not allowed(a[0]):BLOCKED.append(e);raise RuntimeError('outside_review_mutation')
sys.addaudithook(audit)
def load(n,p):
 spec=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
reader=load('review_fixed_diagnostic_reader',S/'deterministic_preengine_snapshot_diagnostic_v2.py')
sys.path.insert(0,str(S));collector=load('review_fixed_collector',S/'collect_D_Hub_commitment_cut_r2.py')
class Independent(unittest.TestCase):
 def test_CE_HUB_R2_SCAN_EOF_LATE_MUST_REFUSE(self):
  path=TMP/'eof-late.jsonl';path.write_bytes(b'{"task_id":"a","status":"pending"}\n')
  original=Path.open;clock=[0.0]
  class SlowEOF:
   def __init__(self,f):self.f=f
   def __enter__(self):return self
   def __exit__(self,*a):self.f.close()
   def fileno(self):return self.f.fileno()
   def readline(self,n):
    value=self.f.readline(n)
    if not value:clock[0]=3.0
    return value
  def opened(p,*a,**k):
   f=original(p,*a,**k)
   return SlowEOF(f) if p==path else f
  with patch.object(Path,'open',opened),patch.object(reader.time,'monotonic',side_effect=lambda:clock[0]):
   with self.assertRaisesRegex(ValueError,'STREAM_SCAN_TIME_BOUND'):reader.fold_current_stream(path,{}, {})
out=io.StringIO();r=unittest.TextTestRunner(stream=out,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Independent))
v=dict(tests_run=r.testsRun,passed=r.testsRun-len(r.failures)-len(r.errors),failures=len(r.failures),errors=len(r.errors),blocked=BLOCKED,readonly_query_children=len(CHILDREN),scratch_DB_connects=len(SCRATCH_DB),network=0,Provider=0,production=0,fixture='Actual fixed reader fold; real file/fd EOF and stat; explicit read wrapper advances monotonic at EOF. No actual sleep/Hub/production. Other selected cases, if present, use actual scratch SQLite and original bounded query subprocess only.')
with (HERE/'RESULTS.json').open('x') as f:json.dump(v,f,indent=2);f.write('\n')
(HERE/'unittest.txt').open('x').write(out.getvalue());print(json.dumps(v));raise SystemExit(not r.wasSuccessful())
