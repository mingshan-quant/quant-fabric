"""Source shards must not replace verification of the underlying files."""
from pathlib import Path
import json,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'core/producer'))
import research_reservation_snapshot as R
import supply_core as S

class ReservationShards(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve()
  self.folder=self.root/'freeze/research_configs';self.folder.mkdir(parents=True)
  self.profile=json.loads((ROOT/'tests/fixtures/auto-tail/research-config.json').read_bytes())
 def add(self,profile):
  raw=S.canonical(profile)+b'\n';path=self.folder/(S.digest(raw)+'.json');path.write_bytes(raw);return path
 def plan(self):return {'download_timerange':'20240101-20240201','identity':{'sources':{},'research_configuration':{'value':self.profile}}}
 def test_delta_shards_keep_sources_and_detect_old_source_change(self):
  first=self.add(self.profile);p=self.plan();R.capture(self.root,p,linked=True);head=p['identity']['research_reservation_chain']
  self.assertEqual(len(p['identity']['sources']),1);R.verify_for_publication(self.root,p)
  new=dict(self.profile,reserved_intervals=['20270101-20270110']);self.add(new)
  q=self.plan();R.capture(self.root,q,linked=True,previous_identity=p['identity']);newhead=q['identity']['research_reservation_chain'];self.assertNotEqual(newhead,head)
  self.assertEqual(len(q['identity']['sources']),1);self.assertEqual(len(R._chain_load(self.root,newhead)),2);R.verify_for_publication(self.root,q)
  first.write_bytes(first.read_bytes()+b' ')
  with self.assertRaisesRegex(ValueError,'research_reservation_file_changed'):R.verify_for_publication(self.root,q)
 def test_previous_chain_must_be_bound_in_previous_sources(self):
  self.add(self.profile);p=self.plan();R.capture(self.root,p,linked=True)
  prior=dict(p['identity'],sources={});q=self.plan()
  with self.assertRaisesRegex(ValueError,'research_reservation_chain_identity'):
   R.capture(self.root,q,linked=True,previous_identity=prior)
 def test_old_shard_or_head_tamper_refuses_publication(self):
  self.add(self.profile);p=self.plan();R.capture(self.root,p,linked=True);head=p['identity']['research_reservation_chain']
  q=self.plan();self.add(dict(self.profile,reserved_intervals=['20270101-20270110']));R.capture(self.root,q,linked=True,previous_identity=p['identity'])
  path=R._chain_path(self.root,head);path.write_bytes(path.read_bytes()+b' ')
  with self.assertRaisesRegex(ValueError,'research_reservation_chain_changed'):R.verify_for_publication(self.root,q)
if __name__=='__main__':unittest.main()
