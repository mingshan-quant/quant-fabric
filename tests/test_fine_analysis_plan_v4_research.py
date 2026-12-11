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
   with patch.object(R,'loaded_execution',side_effect=preflight),patch.object(R,'local_context',return_value={}),patch.object(V.Legacy,'prepare',side_effect=legacy):
    result=V.prepare(root,'exp','input',runner=object());again=V.prepare(root,'exp','input',runner=object());self.assertEqual(calls,['preflight','legacy','preflight','legacy']);self.assertEqual(result['plan_id'],again['plan_id']);self.assertNotEqual(result['plan_id'],old['plan_id']);self.assertEqual(old,before);self.assertEqual(result['identity']['actual_loaded_startup'],'REQUIRED_AT_RUNTIME')
    del loaded['loaded_files'][required[0]]
    with self.assertRaisesRegex(ValueError,'v4_loaded_closure_missing'): V.prepare(root,'exp','input',runner=object())

 def test_activity_dependency_is_checked_before_plan(self):
  with tempfile.TemporaryDirectory() as name:
   root=Path(name).resolve();p=root/'freeze'/'activity.gz';p.parent.mkdir();p.write_bytes(b'original')
   d={'schema':'qf.expression-research-source.v3','activity_path':'freeze/activity.gz','activity_sha256':hashlib.sha256(b'original').hexdigest()}
   ctx={'research_configuration':{'research_expression_generic':d}}
   V._check_activity_dependency(root,ctx)
   for change in ('missing','tamper','escape'):
    bad=copy.deepcopy(ctx)
    if change=='missing':bad['research_configuration']['research_expression_generic']['activity_path']='freeze/missing'
    if change=='tamper':bad['research_configuration']['research_expression_generic']['activity_sha256']='0'*64
    if change=='escape':bad['research_configuration']['research_expression_generic']['activity_path']='../outside'
    with self.subTest(change=change),self.assertRaisesRegex(ValueError,'v4_activity_input_changed'):
     V._check_activity_dependency(root,bad)
   V._check_activity_dependency(root,{'research_configuration':{'research_expression_generic':{'schema':'legacy'}}})

 def test_missing_activity_refuses_before_legacy_plan(self):
  required=('producer/fine_analysis_plan_v4_research.py','producer/fine_analysis_plan_v1.py','producer/fine_analysis_bridge.py','producer/freqai_research.py','producer/expression_preheat_research_v1.py','producer/expression_startup_identity_research_v1.py','producer/expression_closed_comparison_research_v1.py','tools/alpha_factory.py','tools/vec_panel_screen.py')
  loaded={'manifest_sha256':'m'*64,'loaded_files':{p:{'sha256':'s'*64} for p in required}}
  ctx={'research_configuration':{'research_expression_generic':{'schema':'qf.expression-research-source.v3','activity_path':'freeze/missing','activity_sha256':'0'*64}}}
  with tempfile.TemporaryDirectory() as name,patch.object(R,'loaded_execution',return_value=loaded),patch.object(R,'local_context',return_value=ctx),patch.object(V.Legacy,'prepare') as legacy:
   with self.assertRaisesRegex(ValueError,'v4_activity_input_changed'):V.prepare(Path(name),'exp','input',runner=object())
   legacy.assert_not_called()

if __name__=='__main__':unittest.main()
