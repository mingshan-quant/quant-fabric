"""Original receipt route tests; no live job or financial action."""
import ast,hashlib,json,unittest
from unittest.mock import patch
import numpy as np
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


class FixedWindowTemplate(unittest.TestCase):
 def test_template_versions_bind_distinct_strategies(self):
  original = ("exec('def ts_corr(x, y, d): return 0\\n')\n"
              "QFExpressionPanel.panel_specification = {}\n"
              "def stake():\n"
              "        return min(proposed_stake, max_stake) if proposed_stake >= (min_stake or 0) else 0.0\n").encode()
  original_sha = hashlib.sha256(original).hexdigest()
  updated = original.splitlines(keepends=True)
  updated[0] = ('exec(' + repr(M._FIXED_CORRELATION + '\n') + ')\n').encode()
  fixed = b''.join(updated)
  fixed_sha = hashlib.sha256(fixed).hexdigest()
  hour = 3600000
  packet = json.dumps({'question_id':'q', 'expression':'ts_corr(ret,ret,4)', 'period_hours':1,
                       'pool':['AAAUSDT','BBBUSDT'], 'rebalance_points':[
                        {'decision_candle_open_ms':0, 'executable_open_ms':hour, 'long':['AAAUSDT'],'short':['BBBUSDT']},
                        {'decision_candle_open_ms':hour, 'executable_open_ms':2*hour, 'long':[], 'short':[]}]}).encode()
  request = {'packet_sha256':hashlib.sha256(packet).hexdigest(), 'economic_qualification':'NOT_GRANTED'}
  request['request_id'] = B.F.digest(request)
  options = dict(packet_bytes=packet, request=request, min_n=2,
                 selected={'id':'q', 'expr':'ts_corr(ret,ret,4)', 'rebalance':1, 'quantile':0.5})
  with patch.multiple(M, TEMPLATE_SHA256=original_sha, FIXED_WINDOW_TEMPLATE_SHA256=fixed_sha):
   self.assertEqual(M.fixed_window_template(original), fixed)
   legacy = M.render(template_bytes=original, **options)
   candidate = M.render(template_bytes=fixed, **options)
   with self.assertRaisesRegex(ValueError, 'expression_renderer_template_changed'):
    M.render(template_bytes=fixed + b'\n', **options)
   with self.assertRaisesRegex(ValueError, 'expression_renderer_template_changed'):
    M.fixed_window_template(fixed)
  self.assertEqual(legacy['identity']['template_sha256'], original_sha)
  self.assertEqual(candidate['identity']['template_sha256'], fixed_sha)
  self.assertEqual(legacy['identity']['request_id'], candidate['identity']['request_id'])
  for key in ('scientific_id', 'strategy_class', 'source_sha256'):
   self.assertNotEqual(legacy[key], candidate[key])
  self.assertEqual(candidate['qualification'], 'NOT_GRANTED')

 def test_correlation_does_not_depend_on_rows_before_the_window(self):
  scope = {'np':np, 'TOL':1e-10}
  exec(compile(ast.parse(M._FIXED_CORRELATION), '<fixed-window-template>', 'exec'), scope)
  correlation = scope['ts_corr']
  rng = np.random.default_rng(1218)
  left, right = rng.normal(size=(2, 128, 3))
  width = 72
  full = correlation(left, right, width)
  partial = correlation(left[-width:], right[-width:], width)
  self.assertEqual(full[-1].tobytes(), partial[-1].tobytes())
  for pair, result in enumerate(full[-1]):
   self.assertAlmostEqual(result, np.corrcoef(left[-width:, pair], right[-width:, pair])[0,1], places=14)
  self.assertTrue(np.isnan(correlation(left[-width+1:], right[-width+1:], width)).all())
  self.assertTrue(np.isnan(correlation(np.ones_like(left), right, width)).all())
  left[-2,0] = np.nan
  right[-3,1] = np.inf
  self.assertTrue(np.isnan(correlation(left, right, width)[-1,:2]).all())
  self.assertTrue(np.isfinite(correlation(left, right, width)[-1,2]))
