"""Original receipt route tests; no live job or financial action."""
import hashlib,json,unittest
from unittest.mock import patch
from producer import expression_renderer_research_v1 as M
from producer import fine_analysis_bridge as B
import run_research_block as R

class OriginalRendererRoute(unittest.TestCase):
 def setUp(self):
  self.receipt=b'original receipt bytes';self.receipt_hash=hashlib.sha256(self.receipt).hexdigest()
  self.packet=json.dumps({'question_id':'q','coarse_original_receipt':self.receipt_hash,'coarse_original_block':'b'},sort_keys=True).encode()
  self.row={'block_id':'b','spec':{'min_n':4}};self.selected={'id':'q','expr':'original','rebalance':24,'quantile':0.2}
  self.request={'packet_sha256':hashlib.sha256(self.packet).hexdigest()}
  self.args={'root':'/original','coarse_state':'/coarse','experiment_id':'original-exp','packet_bytes':self.packet,'template_bytes':b'template'}
 def test_values_are_reconstructed_and_forwarded(self):
  with patch.object(B,'request_for_terminal',return_value=self.request),patch.object(R,'fine_book_source',return_value=(self.row,self.receipt,{},self.selected)),patch.object(M,'render',return_value={'state':'ISOLATED_UNREGISTERED'}) as render:
   self.assertEqual(M.render_from_original(**self.args)['state'],'ISOLATED_UNREGISTERED')
   self.assertEqual(render.call_args.kwargs['selected'],self.selected);self.assertEqual(render.call_args.kwargs['min_n'],4)
   with self.assertRaises(TypeError):M.render_from_original(**self.args,selected={'quantile':0.1})
 def test_changed_packet_receipt_and_block_are_rejected(self):
  with patch.object(B,'request_for_terminal',return_value=self.request),patch.object(R,'fine_book_source',return_value=(self.row,self.receipt,{},self.selected)):
   with self.assertRaisesRegex(ValueError,'expression_renderer_terminal_packet_changed'):M.render_from_original(**(self.args|{'packet_bytes':self.packet+b' '}))
  with patch.object(B,'request_for_terminal',return_value=self.request),patch.object(R,'fine_book_source',return_value=(self.row,b'changed',{},self.selected)):
   with self.assertRaisesRegex(ValueError,'expression_renderer_receipt_changed'):M.render_from_original(**self.args)
  with patch.object(B,'request_for_terminal',return_value=self.request),patch.object(R,'fine_book_source',return_value=({'block_id':'other','spec':{'min_n':4}},self.receipt,{},self.selected)):
   with self.assertRaisesRegex(ValueError,'expression_renderer_receipt_changed'):M.render_from_original(**self.args)
