import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from producer import fine_analysis_plan_v4_research as V

class VersionedPlan(unittest.TestCase):
 def test_new_identity_and_legacy_remains_unchanged(self):
  with tempfile.TemporaryDirectory() as name:
   root=Path(name).resolve();raw=json.dumps({'expression':'expr'}).encode();h=hashlib.sha256(raw).hexdigest();packet=root/'freeze/coarse-books'/h/'PACKET.json';packet.parent.mkdir(parents=True);packet.write_bytes(raw)
   for path in ('producer/expression_preheat_research_v1.py','producer/expression_startup_identity_research_v1.py','producer/expression_closed_comparison_research_v1.py','producer/fine_analysis_plan_v4_research.py','tools/alpha_factory.py','tools/vec_panel_screen.py'):
    p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(path)
   source='class Strategy: pass\n';old={'plan_id':'a'*64,'identity':{'schema':'qf.fine-analysis-plan.v3','packet_sha256':h,'strategy_sha256':hashlib.sha256(source.encode()).hexdigest(),'request_id':'r','terminal_record_id':'t'},'strategy_source':source};before=copy.deepcopy(old)
   with patch.object(V.Legacy,'prepare',return_value=old),patch.object(V.Preheat,'required',return_value={'lookback_hours':168}):
    result=V.prepare(root,'exp','input');again=V.prepare(root,'exp','input');self.assertEqual(result['plan_id'],again['plan_id']);self.assertNotEqual(result['plan_id'],old['plan_id']);self.assertEqual(old,before);self.assertEqual(result['identity']['startup_proposal']['requested'],(168,173,183,193));self.assertEqual(result['identity']['actual_loaded_startup'],'REQUIRED_AT_RUNTIME')
    (root/'producer/expression_startup_identity_research_v1.py').write_text('changed');self.assertNotEqual(result['plan_id'],V.prepare(root,'exp','input')['plan_id'])
    packet.write_bytes(b'{}')
    with self.assertRaisesRegex(ValueError,'v4_packet_changed'):V.prepare(root,'exp','input')

if __name__=='__main__':unittest.main()
