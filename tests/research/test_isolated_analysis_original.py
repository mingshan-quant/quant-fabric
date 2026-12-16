import copy,hashlib,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from qf.research.fine import fine_analysis_bridge as B
from core.producer import supply_core as S

def sha(b):return hashlib.sha256(b).hexdigest()

class IsolatedOriginal(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
  (self.root/'state').mkdir();(self.root/'freeze').mkdir()
  body={'registration_record_id':'a'*64,'result_record_id':'b'*64,'terminal_record_id':'c'*64,'packet_sha256':'d'*64,'strategy_sha256':'e'*64,'economic_qualification':'NOT_GRANTED'}
  self.request=dict(body,request_id=B.F.digest(body));self.kw=dict(minimum_trades=30,expected_request_id=self.request['request_id'],variant_source=b'candidate',pit_manifest=b'pit',expected_variant_sha256=sha(b'candidate'),expected_pit_sha256=sha(b'pit'),analysis_kind='lookahead',invocation_sha256='f'*64,output_bytes=b'raw True')
  for p in (patch.object(B.F,'_core_supply',return_value=S),patch.object(B,'request_for_terminal',side_effect=lambda *a,**k:copy.deepcopy(self.request))):p.start();self.addCleanup(p.stop)
 def invoke(self):return B.persist_isolated_analysis_original(self.root,'trial',**self.kw)
 def test_original_restart_idempotent_and_unqualified(self):
  a=self.invoke();b=self.invoke();self.assertEqual(a['state'],'CREATED_OR_RECOVERED');self.assertEqual(b['state'],'EXISTING');self.assertEqual(a['record']['economic_qualification'],'NOT_GRANTED');self.assertEqual(a['record']['execution_receipt'],'UNVERIFIED')
 def test_changed_bytes_conflict_does_not_overwrite(self):
  original=self.invoke();self.kw['output_bytes']=b'raw False'
  with self.assertRaisesRegex(ValueError,'isolated_analysis_original_changed'):self.invoke()
  self.kw['output_bytes']=b'raw True';self.assertEqual(self.invoke()['record'],original['record'])
 def test_changed_identity_rejected(self):
  for key,value in [('expected_request_id','0'*64),('expected_variant_sha256','0'*64),('expected_pit_sha256','0'*64),('analysis_kind','unknown')]:
   with self.subTest(key=key):
    old=self.kw[key];self.kw[key]=value
    with self.assertRaises(ValueError):self.invoke()
    self.kw[key]=old
  self.assertFalse((self.root/'freeze'/'isolated-analysis-originals').exists())
 def test_missing_original_writer_chain_rejected(self):
  self.request['registration_record_id']=None;self.request['request_id']=B.F.digest({k:v for k,v in self.request.items() if k!='request_id'});self.kw['expected_request_id']=self.request['request_id']
  with self.assertRaisesRegex(ValueError,'isolated_analysis_request_changed'):self.invoke()
  self.assertFalse((self.root/'freeze'/'isolated-analysis-originals').exists())
 def test_distinct_variant_retains_distinct_report(self):
  a=self.invoke();self.kw.update(variant_source=b'new candidate',expected_variant_sha256=sha(b'new candidate'),output_bytes=b'raw False')
  b=self.invoke();self.assertNotEqual(a['record']['variant_strategy_sha256'],b['record']['variant_strategy_sha256']);self.assertEqual(len(list((self.root/'freeze'/'isolated-analysis-originals').glob('*.json'))),2)
if __name__=='__main__':unittest.main()
