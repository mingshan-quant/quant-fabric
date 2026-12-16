import copy,gzip,json,unittest
from pathlib import Path
from qf.research.expression import profile_v1 as P
from tests import test_expression_pit_lineage_v1 as PL
from tests import test_expression_settlement_v1 as ST
from tests.test_expression_inputs_v1 import encode,sha

class Profile(unittest.TestCase):
 def setUp(self):
  self.p=PL.PitLineage('test_positive_repeated_original');self.p.setUp();self.addCleanup(self.p.doCleanups)
  self.s=ST.Settlement('test_positive_and_repeat');self.s.setUp();self.addCleanup(self.s.doCleanups)
  packet=json.loads(self.p.base.packet);packet['path_members'].update(self.s.packet['path_members']);packet['exact_funding_index_sha256']=sha(self.s.index)
  self.packet=encode(packet);pit=copy.deepcopy(self.p.base.pit);pit['packet_sha256']=sha(self.packet);self.pit=gzip.compress(encode(pit),mtime=0)
  self.original=self.p.base.source;self.variant=self.original+b'\nvariant';self.config=encode({'timeframe':'1h','dry_run':True})
  self.pins={'manifest':self.p.manifest_sha,'packet':sha(self.packet),'pit':sha(self.pit),'original_source':sha(self.original),'variant_source':sha(self.variant),'variant_suffix':sha(b'\nvariant'),'settlement_index':sha(self.s.index),'execution_config':sha(self.config)}
 def call(self):return P.build(self.p.manifest,self.packet,self.p.base.futures,self.pit,self.original,self.variant,self.s.index,self.s.files,self.config,pins=self.pins,engine='2026.11')
 def test_real_validator_path_and_restart(self):
  a=self.call();self.assertEqual(a,self.call());self.assertEqual(a['state'],'PREPARED_UNREGISTERED');self.assertEqual(a['original_writer'],'NOT_CONNECTED');self.assertEqual(a['economic_qualification'],'NOT_GRANTED')
 def test_changed_config_and_variant_rejected(self):
  self.config+=b' '
  with self.assertRaisesRegex(ValueError,'config_changed'):self.call()
  self.setUp();self.variant+=b'x'
  with self.assertRaisesRegex(ValueError,'variant_source_changed'):self.call()
 def test_archive_and_settlement_tamper_rejected(self):
  path=next(self.p.root.glob('*.zip'));path.write_bytes(path.read_bytes()+b'x')
  with self.assertRaisesRegex(ValueError,'pit_pin_changed'):self.call()
  self.setUp();path=Path(self.s.pages[self.s.pool[0]][0]['path']);path.write_bytes(path.read_bytes()+b'x')
  with self.assertRaisesRegex(ValueError,'pit_pin_changed'):self.call()
 def test_ambiguous_config_rejected(self):
  self.config=b'{"dry_run":true,"dry_run":false}';self.pins['execution_config']=sha(self.config)
  with self.assertRaisesRegex(ValueError,'duplicate_json_key'):self.call()
 def test_missing_pin_and_engine_rejected(self):
  self.pins.pop('pit')
  with self.assertRaisesRegex(ValueError,'identity_inputs'):self.call()
if __name__=='__main__':unittest.main()
