"""Real local child sessions/pipes; no Root/issuer/Native/network/service calls."""
from pathlib import Path
import ast,hashlib,json,os,stat,subprocess,sys,tempfile,time,types,unittest
from datetime import datetime,timedelta,timezone
D=Path(__file__).resolve().parent
ns=dict(Path=Path,os=os,subprocess=subprocess,time=time,hashlib=hashlib,json=json,
        datetime=datetime,timedelta=timedelta,timezone=timezone,re=__import__('re'))
exec(compile((D/'fixed_r10_tick.fragment.Source.py').read_bytes(),'<actual r5 definitions>','exec'),ns)

class RealBoundedChild(unittest.TestCase):
 def child(self,source,seconds=2,session=True):
  proc=subprocess.Popen([sys.executable,'-I','-B','-S','-c',source],stdin=subprocess.DEVNULL,
    stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=session)
  try:
   result=ns['_r9_bounded_child'](proc,time.monotonic()+seconds)
   self.assertLessEqual(len(result['stdout']),32768);self.assertLessEqual(len(result['stderr']),16384)
   return result
  finally:
   if proc.poll() is None:proc.kill();proc.wait(timeout=2)
   for stream in (proc.stdout,proc.stderr):
    if not stream.closed:stream.close()
 def test_two_streams_normal_real(self):
  r=self.child("import os;os.write(1,b'out');os.write(2,b'err')")
  self.assertEqual((r['status'],r['returncode'],r['stdout'],r['stderr']),('CHILD_RETURNED',0,b'out',b'err'))
  self.assertFalse(r['terminated_own_session'])
 def test_stdout_overflow_kills_only_new_session_retains_cap(self):
  r=self.child("import os,time;os.write(1,b'x'*32769);time.sleep(10)")
  self.assertEqual(r['status'],'CHILD_STDOUT_LIMIT');self.assertEqual(r['stdout'],b'x'*32768)
  self.assertTrue(r['terminated_own_session']);self.assertIsNotNone(r['returncode'])
 def test_stderr_overflow_kills_only_new_session_retains_cap(self):
  r=self.child("import os,time;os.write(2,b'e'*16385);time.sleep(10)")
  self.assertEqual(r['status'],'CHILD_STDERR_LIMIT');self.assertEqual(r['stderr'],b'e'*16384)
  self.assertTrue(r['terminated_own_session'])
 def test_exact_both_caps_are_valid_with_EOF(self):
  r=self.child("import os,threading;t=threading.Thread(target=lambda:os.write(2,b'e'*16384));t.start();os.write(1,b'o'*32768);t.join()")
  self.assertEqual(r['status'],'CHILD_RETURNED');self.assertEqual(r['returncode'],0)
  self.assertEqual((len(r['stdout']),len(r['stderr'])),(32768,16384))
 def test_concurrent_both_streams_drain_without_deadlock(self):
  r=self.child("import os,threading;t=threading.Thread(target=lambda:[os.write(2,b'e'*512)for _ in range(24)]);t.start();[os.write(1,b'o'*512)for _ in range(48)];t.join()")
  self.assertEqual(r['status'],'CHILD_RETURNED');self.assertEqual((len(r['stdout']),len(r['stderr'])),(24576,12288))
 def test_timeout_preserves_both_partial_streams(self):
  r=self.child("import os,time;os.write(1,b'partialout');os.write(2,b'partialerr');time.sleep(10)",.2)
  self.assertEqual(r['status'],'CHILD_WALL_LIMIT');self.assertEqual((r['stdout'],r['stderr']),(b'partialout',b'partialerr'))
  self.assertTrue(r['terminated_own_session'])
 def test_timeout_after_closed_pipes_still_kills_new_child(self):
  r=self.child("import os,time;os.close(1);os.close(2);time.sleep(10)",.2)
  self.assertEqual(r['status'],'CHILD_WALL_LIMIT');self.assertTrue(r['terminated_own_session'])
 def test_leader_exit_with_descendant_open_pipes_is_bounded(self):
  r=self.child("import os,time;p=os.fork();time.sleep(10)if p==0 else os._exit(0)",.2)
  self.assertEqual(r['status'],'CHILD_WALL_LIMIT');self.assertTrue(r['terminated_own_session'])
 def test_foreign_existing_process_group_refused_without_group_kill(self):
  # This newly created test child deliberately lacks start_new_session. The
  # collector must refuse the foreign group; cleanup kills this test Popen only.
  with self.assertRaisesRegex(ValueError,'NEW_CHILD_SESSION_REQUIRED'):
   self.child("import time;time.sleep(10)",.2,session=False)
 def test_zero_exit_not_required_for_capture_success(self):
  r=self.child("import os;os.write(2,b'refused');raise SystemExit(7)")
  self.assertEqual((r['status'],r['returncode'],r['stderr']),('CHILD_RETURNED',7,b'refused'))
 def test_pipe_error_retains_partial_and_unknown_kills_owned_child(self):
  realos=ns['os']
  class FaultOS:
   def __getattr__(self,k):return getattr(os,k)
   def read(self,fd,cap):
    if getattr(self,'seen',False):raise OSError('explicit pipe failure fixture')
    self.seen=True;return os.read(fd,cap)
  ns['os']=FaultOS()
  try:
   r=self.child("import os,time;os.write(1,b'first');time.sleep(.05);os.write(1,b'second');time.sleep(10)")
   self.assertEqual(r['status'],'CHILD_CAPTURE_EXCEPTION_UNKNOWN')
   self.assertEqual(r['stdout'],b'first');self.assertTrue(r['terminated_own_session'])
  finally:ns['os']=realos

class PrivateFragments(unittest.TestCase):
 def test_actual_tempFS_private_create_only_bounded_bytes(self):
  # Only Root UID/parent-protection metadata is synthetic on this Mac. Actual
  # O_EXCL/no-follow opens, byte writes, fsync and0600 mode run on local tempFS.
  from pathlib import PosixPath
  class RootStat:
   def __init__(self,s):
    for name in dir(s):
     if name.startswith('st_'):setattr(self,name,getattr(s,name))
    self.st_uid=0
    if stat.S_ISDIR(self.st_mode):self.st_mode&=~0o022
  class ProtectedPath(PosixPath):
   def lstat(self):return RootStat(super().lstat())
  class RootOS:
   def __getattr__(self,k):return getattr(os,k)
   def fstat(self,fd):return RootStat(os.fstat(fd))
  realos=ns['os'];oldroot=ns.get('ROOT');olddir=ns.get('DAEMON_DIR')
  try:
   with tempfile.TemporaryDirectory()as name:
    ns['ROOT']=ProtectedPath(name).resolve();ns['DAEMON_DIR']=ns['ROOT']/'daemon';ns['DAEMON_DIR'].mkdir();ns['os']=RootOS()
    raw={'stdout':b'partial\x00stdout','stderr':b'partialstderr'}
    refs=ns['_r9_private_outputs'](1,raw)
    for stream,ref in refs.items():
     p=Path(ns['ROOT']/ref['path']);self.assertEqual(p.read_bytes(),raw[stream])
     self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
     self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),ref['sha256'])
    with self.assertRaises(FileExistsError):ns['_r9_private_outputs'](1,raw)
    with self.assertRaisesRegex(ValueError,'OUTPUT_FRAGMENT_BOUND'):
     ns['_r9_private_outputs'](2,dict(raw,stdout=b'x'*32769))
    self.assertEqual(len(list(ns['DAEMON_DIR'].iterdir())),2)
  finally:ns['os']=realos;ns['ROOT']=oldroot;ns['DAEMON_DIR']=olddir

class ControlDelta(unittest.TestCase):
 def test_published_observed_leaf_waits_before_next_prepare(self):
  snap=dict(registered_epoch=1,publication=True,program_publication=True,issued_epochs=[],consumer_hint='a'*64)
  p={'last_successful_observe_epoch':1,'operation':'observe','outcome':'ORIGINAL_RETURNED'}
  at=datetime.fromisoformat('2026-10-21T16:40:00+00:00')
  self.assertEqual(ns['_r9_choose_action'](snap,p,at)['status'],'WAIT_PUBLISHED_LEAF_UNTIL_NEXT_PREPARE')
  self.assertEqual(ns['_r9_choose_action'](snap,{},at)['status'],'DUE_ORIGINAL_OBSERVE')
  self.assertEqual(ns['_r9_choose_action'](snap,p,at+timedelta(minutes=15))['status'],'DUE_ORIGINAL_ADVANCE')
 def test_published_final_leaf_has_no_redundant_observe(self):
  snap=dict(registered_epoch=3,publication=True,program_publication=True,issued_epochs=[1,2,3],consumer_hint='a'*64)
  p={'last_successful_observe_epoch':3,'operation':'observe','outcome':'ORIGINAL_RETURNED'}
  at=datetime.fromisoformat('2026-10-21T17:40:00+00:00')
  self.assertEqual(ns['_r9_choose_action'](snap,p,at)['status'],'WAIT_PUBLISHED_LEAF_UNTIL_NEXT_PREPARE')
 def test_capture_and_private_receipt_source_are_only_private_new_files(self):
  source=(D/'fixed_r10_tick.fragment.Source.py').read_text()
  self.assertNotIn('.communicate(',source);self.assertIn('os.O_EXCL|os.O_NOFOLLOW,0o600',source)
  self.assertIn("captured['status']=='CHILD_RETURNED'",source)
  self.assertIn("item.update(outcome='UNKNOWN'",source)
  self.assertIn("private_output_fragments=_r9_private_outputs",source)
  self.assertEqual(source.count('subprocess.Popen('),1)

class SpawnCustody(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=ns.get('ROOT');ns['ROOT']=Path(self.tmp.name).resolve()
  self.addCleanup(lambda:ns.__setitem__('ROOT',self.root))
 def args(self,code):return [sys.executable,'-I','-B','-S','-c',code]
 def test_actual_wrapper_normal_child(self):
  r=ns['_r9_spawn_bounded'](self.args("import os;os.write(1,b'ok')"),lambda:None)
  self.assertEqual((r['status'],r['stdout'],r['returncode']),('CHILD_RETURNED',b'ok',0))
 def test_initial_collector_failure_cannot_orphan_new_child(self):
  original=ns['_r9_bounded_child'];seen=[]
  def fail(proc,deadline):seen.append(proc);raise OSError('initial collector validation fixture')
  ns['_r9_bounded_child']=fail
  try:
   r=ns['_r9_spawn_bounded'](self.args("import time;time.sleep(10)"),lambda:None)
   self.assertEqual(r['status'],'CHILD_CUSTODY_EXCEPTION_UNKNOWN')
   self.assertTrue(r['terminated_own_session']);self.assertIsNotNone(seen[0].returncode)
   self.assertTrue(seen[0].stdout.closed and seen[0].stderr.closed)
  finally:ns['_r9_bounded_child']=original
 def test_state_write_failure_before_spawn_never_starts_child(self):
  # Execute the actual pre-intent/custody statements from the tick, supplying
  # only state/status fixtures. The real wrapper is a sentinel: pre-intent I/O
  # failure must occur before that function and before any Popen can be called.
  tree=ast.parse((D/'fixed_r10_tick.fragment.Source.py').read_bytes())
  fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='run_fixed_r9_advance_tick')
  outer=next(n for n in fn.body if isinstance(n,ast.Try));body=outer.body
  index=next(i for i,n in enumerate(body)if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='before_cut'for t in n.targets))
  end=next(i for i in range(index,len(body))if isinstance(body[i],ast.Try))
  nodes=body[index:end+1];self.assertTrue(any(isinstance(n,ast.Try)for n in nodes))
  def fail(*args):raise OSError('explicit state fsync failure fixture')
  scope=dict(ns,state={},item={'attempts':1},action={'epoch':1},save_state=fail,
      _r9_target_cut=lambda epoch:{},_r9_spawn_bounded=lambda *a:(_ for _ in()).throw(AssertionError('must not spawn')))
  with self.assertRaisesRegex(OSError,'state fsync'):
   exec(compile(ast.Module(body=nodes,type_ignores=[]),'<actual pre-intent plus custody>','exec'),scope)
 def test_no_post_Popen_persistence_callback_inside_custody(self):
  tree=ast.parse((D/'fixed_r10_tick.fragment.Source.py').read_bytes())
  fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='_r9_spawn_bounded')
  self.assertFalse(any(isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='save_state'for n in ast.walk(fn)))
  self.assertTrue(any(isinstance(n,ast.Try)and n.finalbody for n in ast.walk(fn)))

if __name__=='__main__':unittest.main(verbosity=2)
