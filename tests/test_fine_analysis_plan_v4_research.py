import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from producer import fine_analysis_plan_v4_research as V, runtime_context_v1 as R

class VersionedPlan(unittest.TestCase):
 def test_order_and_distinct_identity_with_explicit_synthetic_fixture(self):
  with tempfile.TemporaryDirectory() as name:
   root=Path(name).resolve();raw=json.dumps({'expression':'ret_1h'}).encode();h=hashlib.sha256(raw).hexdigest();packet=root/'freeze/coarse-books'/h/'PACKET.json';packet.parent.mkdir(parents=True);packet.write_bytes(raw)
   required=('producer/fine_analysis_plan_v4_research.py','producer/fine_analysis_plan_v1.py','producer/fine_analysis_bridge.py','producer/freqai_research.py','producer/expression_preheat_research_v1.py','producer/expression_startup_identity_research_v1.py','producer/expression_closed_comparison_research_v1.py','tools/alpha_factory.py','tools/vec_panel_screen.py')
   loaded={'manifest_sha256':'m'*64,'loaded_files':{p:{'sha256':'s'*64} for p in required}};calls=[];source='class Strategy: pass\n'
   old={'plan_id':'a'*64,'identity':{'schema':'qf.fine-analysis-plan.v3','packet_sha256':h,'strategy_sha256':hashlib.sha256(source.encode()).hexdigest(),'request_id':'r','terminal_record_id':'t','profile':'ORIGINAL_GENERIC_EXPRESSION','timerange':'100-200'},'strategy_source':source};before=copy.deepcopy(old)
   def preflight(*a,**k):calls.append('preflight');self.assertTrue(k['v4_research_preflight']);return loaded
   def legacy(*a,**k):calls.append('legacy');return old
   with patch.object(R,'loaded_execution',side_effect=preflight),patch.object(V.Legacy,'prepare',side_effect=legacy):
    result=V.prepare(root,'exp','input',runner=object());again=V.prepare(root,'exp','input',runner=object());self.assertEqual(calls,['preflight','legacy','preflight','legacy']);self.assertEqual(result['plan_id'],again['plan_id']);self.assertNotEqual(result['plan_id'],old['plan_id']);self.assertEqual(old,before);self.assertEqual(result['identity']['actual_loaded_startup'],'REQUIRED_AT_RUNTIME')
    del loaded['loaded_files'][required[0]]
    with self.assertRaisesRegex(ValueError,'v4_loaded_closure_missing'): V.prepare(root,'exp','input',runner=object())

if __name__=='__main__':unittest.main()
