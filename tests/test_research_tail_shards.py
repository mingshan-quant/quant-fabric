"""Content-addressed research queue replay; no resident or live resources."""
from pathlib import Path
import json,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'core/producer'))
import continuing_plan as C
import research_tail_shards as T
import supply_core as S

class Shards(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve()
  self.p=json.loads((ROOT/'producer/node_research_v1.json').read_bytes())
  self.p.update(schema_version=2,training_clock='FIXED_CLOSED_UTC_WINDOW')
  self.p=C.research_configuration(self.p)
  self.entry=lambda p:{'value':p,'sha256':S.digest(S.canonical(p)+b'\n')}
  self.static=S.canonical({'schema':'fixed_development_queue_v1','profiles':[self.entry(self.p)]})+b'\n'
  self.rootpin=T.create_root(self.root,self.static)
 def next(self):
  p=C.research_configuration(dict(self.p,training_interval='20240102-20260301'))
  return self.entry(p)
 def test_restore_and_same_parent_same_entry_is_idempotent(self):
  entry=self.next();head=T.append(self.root,self.rootpin,entry,'a'*64)
  self.assertEqual(T.append(self.root,self.rootpin,entry,'a'*64),head)
  slot=T.restore(self.root,self.static,head)
  self.assertEqual([x['sha256'] for x in slot['profiles']],[self.entry(self.p)['sha256'],entry['sha256']])
  self.assertEqual(slot['archive_seeds'][entry['sha256']],'a'*64)
 def test_old_content_change_or_missing_is_rejected(self):
  head=T.append(self.root,self.rootpin,self.next());path=T._path(self.root,self.rootpin);raw=path.read_bytes();path.write_bytes(raw+b' ')
  with self.assertRaisesRegex(ValueError,'tail_shard_changed'):T.restore(self.root,self.static,head)
  path.unlink()
  with self.assertRaisesRegex(ValueError,'tail_shard_missing_or_bound'):T.restore(self.root,self.static,head)
 def test_changed_original_static_root_is_rejected(self):
  head=T.append(self.root,self.rootpin,self.next())
  changed=json.loads(self.static);changed['profiles'][0]['value']['fee_per_side']=0.0006
  # A valid changed static profile still cannot inherit the old chain.
  changed['profiles'][0]=self.entry(changed['profiles'][0]['value'])
  with self.assertRaisesRegex(ValueError,'tail_shard_root_changed'):T.restore(self.root,S.canonical(changed)+b'\n',head)
  self.assertEqual(len(T.restore(self.root,None,head)['profiles']),2)
 def test_duplicate_profile_is_rejected(self):
  entry=self.next();one=T.append(self.root,self.rootpin,entry);two=T.append(self.root,one,entry)
  with self.assertRaisesRegex(ValueError,'research_queue_profile_changed_or_repeated'):T.restore(self.root,self.static,two)
if __name__=='__main__':unittest.main()
