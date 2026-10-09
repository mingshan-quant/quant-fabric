import hashlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
B=Path(__file__).resolve().parent;sys.path.insert(0,str(B))
import hermes_generation_dispatch as d
import hermes_qq_guard_v2 as q
class Consumers(unittest.TestCase):
 def test_atomic_guard_report(self):
  with tempfile.TemporaryDirectory(dir=B) as n:
   p=Path(n)/'report.json';p.write_text('{}');q.publish(p,{'status':'FAIL'})
   self.assertEqual(json.loads(p.read_text()),{'status':'FAIL'});self.assertEqual(len(list(Path(n).iterdir())),1)
 def test_generation_dispatch_and_drift(self):
  with tempfile.TemporaryDirectory(dir=B) as name:
   r=Path(name);root=r/'source';root.mkdir();stamp=root/'install-stamp.json';stamp.write_text('{"commit":"fixture"}')
   launcher=root/'launcher';launcher.write_text('fixture');adapter=root/'gateway/platforms/qqbot/adapter.py';adapter.parent.mkdir(parents=True);adapter.write_text('adapter')
   pointer=r/'pointer';pointer.symlink_to(root);pins={'generations':{'test':{'source':str(root),'identity':{'kind':'install-stamp','path':str(stamp),'sha256':d.sha(stamp),'commit':'fixture'},'launcher':str(launcher),'launcher_sha256':d.sha(launcher),'qq_adapter_sha256':d.sha(adapter)}}}
   self.assertEqual(d.select(pointer,pins)[0],'test');launcher.write_text('changed')
   with self.assertRaisesRegex(RuntimeError,'LAUNCHER_DRIFT'):d.select(pointer,pins)
   launcher.write_text('fixture');adapter.write_text('changed')
   with self.assertRaisesRegex(RuntimeError,'QQ_ADAPTER_DRIFT'):d.select(pointer,pins)
 def test_unknown_pointer_refused(self):
  with tempfile.TemporaryDirectory(dir=B) as n:
   r=Path(n);p=r/'pointer';p.symlink_to(r)
   with self.assertRaisesRegex(RuntimeError,'UNREVIEWED'):d.select(p,{'generations':{}})
 def test_old_and_new_qq_health(self):
  g={'gateway_state':'running','platforms':{'qqbot':{'state':'connected'}}}
  for version in ('0.21.5','0.21.6'):
   self.assertTrue(all(q.evaluate(version,0,'Hermes Agent v'+version,'active',g).values()))
   self.assertFalse(all(q.evaluate(version,0,'Hermes Agent v0.20.1','active',g).values()))
   self.assertFalse(all(q.evaluate(version,0,'Hermes Agent v'+version,'inactive',g).values()))
  g['platforms']['qqbot']['state']='disconnected'
  self.assertFalse(all(q.evaluate('0.21.6',0,'Hermes Agent v0.21.6','active',g).values()))
if __name__=='__main__':unittest.main(verbosity=2)
