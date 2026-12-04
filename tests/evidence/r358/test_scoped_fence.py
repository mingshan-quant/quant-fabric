import os,signal,subprocess,sys,tempfile,threading,unittest
from pathlib import Path
from scoped_fence import Fence,Busy,Invalid
S=('live-'+'a'*32,'BTC/USDT:USDT',216*3600000,'b'*64)
class TestFence(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.path=Path(self.tmp.name)/'fence.db';self.f=Fence(self.path)
 def test_scopes_stale_and_terminal(self):
  self.assertEqual(self.f.status(S),'UNKNOWN');a=self.f.begin(S)
  self.assertEqual(self.f.status(S),'PENDING')
  with self.assertRaises(Busy):self.f.begin(S)
  with self.assertRaises(Invalid):self.f.finish(S,'f'*32,conflict=False)
  other=(S[0],'ETH/USDT:USDT',S[2],S[3]);b=self.f.begin(other)
  self.f.finish(other,b,conflict=False);self.assertEqual(self.f.status(other),'VERIFIED')
  self.f.finish(S,a,conflict=True);self.assertEqual(self.f.status(S),'QUARANTINE')
  with self.assertRaises(Busy):self.f.begin(S)
  with self.assertRaises(Invalid):self.f.finish(S,a,conflict=False)
  newer=(*S[:3],'c'*64);self.assertEqual(self.f.status(newer),'UNKNOWN')
 def test_process_kill_preserves_pending(self):
  code="import sys,time;from scoped_fence import Fence;f=Fence(sys.argv[1]);f.begin(('live-'+'a'*32,'BTC/USDT:USDT',216*3600000,'b'*64));print('READY',flush=True);time.sleep(60)"
  p=subprocess.Popen([sys.executable,'-c',code,str(self.path)],stdout=subprocess.PIPE,text=True,cwd=Path(__file__).parent)
  try:
   self.assertEqual(p.stdout.readline().strip(),'READY');os.kill(p.pid,signal.SIGKILL);self.assertEqual(p.wait(),-signal.SIGKILL)
  finally:
   if p.poll() is None:p.kill();p.wait()
   p.stdout.close()
  self.assertEqual(self.f.status(S),'PENDING')
  with self.assertRaises(Busy):self.f.begin(S)
 def test_competing_begins_one_wins(self):
  # Prepare schema before simultaneous contenders; test one scope, two tokens.
  init=self.f.begin(S);self.f.finish(S,init,conflict=False)
  barrier=threading.Barrier(2);out=[]
  def run():
   barrier.wait()
   try:out.append(('won',Fence(self.path).begin(S)))
   except Busy:out.append(('busy',None))
  ts=[threading.Thread(target=run) for _ in range(2)]
  for t in ts:t.start()
  for t in ts:t.join()
  self.assertEqual(sorted(v[0] for v in out),['busy','won'])
  self.assertEqual(self.f.status(S),'PENDING')
 def test_invalid_or_broken_is_not_verified(self):
  self.path.write_bytes(b'bad');self.assertEqual(self.f.status(S),'UNKNOWN')
  with self.assertRaises(Invalid):self.f.status(('bad',*S[1:]))
if __name__=='__main__':unittest.main()
