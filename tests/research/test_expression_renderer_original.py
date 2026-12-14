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
   third = fixed.replace(b'def ts_corr', b'def ts_mean(x, d): return x\\ndef ts_corr')
   with patch.object(M, 'NESTED_WINDOW_TEMPLATE_SHA256', hashlib.sha256(third).hexdigest()):
    nested = M.render(template_bytes=third, **options)
    self.assertEqual(nested['qualification'], 'NOT_GRANTED')
    self.assertEqual(nested['identity']['request_id'], request['request_id'])
    for key in ('scientific_id', 'strategy_class', 'source_sha256'):
     self.assertEqual(len({v[key] for v in (legacy, candidate, nested)}), 3)
    with self.assertRaisesRegex(ValueError, 'expression_renderer_template_changed'):
     M.render(template_bytes=third + b' ', **options)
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

 def test_nested_correlation_is_stable_with_shorter_history(self):
  scope = {'np':np, 'TOL':1e-10}
  exec(M._FIXED_CORRELATION, scope)
  exec(M._FIXED_MEAN, scope)
  mean, corr = scope['ts_mean'], scope['ts_corr']
  x, y = np.random.default_rng(39713).normal(size=(2, 401, 30))
  def score(a, b):
   return -corr(mean(a, 72), mean(b, 6), 168)[-1]
  expected = score(x, y)
  self.assertTrue(np.isfinite(expected).all())
  for n in (239, 244, 254, 264):
   self.assertEqual(score(x[-n:], y[-n:]).tobytes(), expected.tobytes())
  self.assertTrue(np.isnan(score(x[-238:], y[-238:])).all())
  for col, value in enumerate(expected):
   a = np.convolve(x[:,col], np.ones(72)/72, mode='valid')[-168:]
   b = np.convolve(y[:,col], np.ones(6)/6, mode='valid')[-168:]
   self.assertAlmostEqual(value, -np.corrcoef(a, b)[0,1], places=12)

 def test_rolling_mean_rejects_bad_windows_and_recovers(self):
  scope = {'np':np, 'TOL':1e-10}
  exec(M._FIXED_MEAN, scope)
  mean = scope['ts_mean']
  x = np.array([[1., 8., 5.], [np.nan, np.inf, 5.], [2., -1., 5.], [4., 1., 5.]])
  expected = np.array([[np.nan]*3, [np.nan, np.nan, 5.], [np.nan, np.nan, 5.], [3., 0., 5.]])
  np.testing.assert_array_equal(mean(x, 2), expected)
  self.assertTrue(np.isnan(mean(x, 5)).all())
  np.testing.assert_array_equal(mean(x[2:], 1), x[2:])

 def test_nested_template_pins_each_stage_and_rejects_substitution(self):
  def template(correlation, mean):
   return ('exec(' + repr(correlation + '\n' + mean + '\n') + ')\n').encode()
  def sha(raw):return hashlib.sha256(raw).hexdigest()
  original_mean = 'def ts_mean(x, d): return 0'
  original = template('def ts_corr(x, y, d): return 0', original_mean)
  corr_only = template(M._FIXED_CORRELATION, original_mean)
  nested = template(M._FIXED_CORRELATION, M._FIXED_MEAN)
  with patch.multiple(M, TEMPLATE_SHA256=sha(original), FIXED_WINDOW_TEMPLATE_SHA256=sha(corr_only),
                      NESTED_WINDOW_TEMPLATE_SHA256=sha(nested)):
   self.assertEqual(M.nested_window_template(original), nested)
   self.assertEqual(M.fixed_window_template(original), corr_only)
   with self.assertRaisesRegex(ValueError, 'expression_renderer_template_changed'):
    M.nested_window_template(corr_only)
   with patch.object(M, '_FIXED_MEAN', original_mean):
    with self.assertRaisesRegex(ValueError, 'expression_renderer_nested_template_changed'):
     M.nested_window_template(original)
   with patch.object(M, '_FIXED_CORRELATION', original_mean):
    with self.assertRaisesRegex(ValueError, 'expression_renderer_fixed_template_changed'):
     M.nested_window_template(original)


class FixedWindowStd(unittest.TestCase):
 """#1218: ts_std must equal Main's one-window diagnostic, whatever row the panel starts on."""
 def setUp(self):
  try:
   from qf.research import alpha_factory as A
  except ImportError:  # compatibility view keeps the old tools/ name
   import sys
   from pathlib import Path
   sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
   import alpha_factory as A
  self.A = A
  scope = {'np':np, 'TOL':A.TOL}
  exec(compile(ast.parse(M._FIXED_STD), '<std-window-template>', 'exec'), scope)
  self.std = scope['ts_std']
 def one_window(self, x, d):
  out = np.full(x.shape, np.nan)
  for end in range(d, len(x) + 1):
   out[end-1] = self.A.ts_std(x[end-d:end], d)[-1]
  return out
 def test_matches_one_window_reference_bit_for_bit(self):
  rng = np.random.default_rng(1218)
  x = rng.normal(0.0004, 0.01, size=(300, 7)) + rng.normal(0, 5, size=7)
  x[40, 1] = np.nan; x[120, 2] = np.inf; x[200, 3] = -np.inf; x[:, 4] = 0.25
  x[10:60, 5] = np.nan
  for d in (1, 2, 24, 72, 168):
   self.assertEqual(self.std(x, d).tobytes(), self.one_window(x, d).tobytes())
 def test_start_does_not_move_the_last_value_but_the_old_operator_does(self):
  width = 72
  x = np.tile([0.00015, 0.00015001], 36)[:, None] * np.ones((1, 2))
  prefixed = np.vstack([np.full((5, 2), 0.007), x])
  self.assertEqual(self.std(prefixed, width)[-1].tobytes(), self.std(x, width)[-1].tobytes())
  self.assertNotEqual(self.A.ts_std(prefixed, width)[-1].tobytes(), self.A.ts_std(x, width)[-1].tobytes())
  rng = np.random.default_rng(39713)
  y = rng.normal(size=(400, 5)) * 1e-4 + 3.0
  expected = self.std(y, 168)[-1]
  for n in (168, 169, 200, 399):
   self.assertEqual(self.std(y[-n:], 168)[-1].tobytes(), expected.tobytes())
 def test_bad_short_and_flat_windows(self):
  x = np.array([[1., 2., 5.], [np.nan, np.inf, 5.], [3., 2., 5.], [5., 4., 5.]])
  got = self.std(x, 2)
  self.assertTrue(np.isnan(got[:3, :2]).all())
  np.testing.assert_array_equal(got[1:, 2], [0., 0., 0.])
  self.assertEqual(got[3, 0], 1.0)
  self.assertTrue(np.isnan(self.std(x, 5)).all())
  self.assertTrue(np.isnan(self.std(x[:0], 2)).all())
 def test_std_template_is_refused_until_pinned_then_bound(self):
  def template(*parts):
   return ('exec(' + repr('\n'.join(parts) + '\n') + ')\n').encode()
  def sha(raw):return hashlib.sha256(raw).hexdigest()
  old_std = 'def ts_std(x, d): return 0'
  original = template('def ts_corr(x, y, d): return 0', 'def ts_mean(x, d): return 0', old_std)
  corr_only = template(M._FIXED_CORRELATION, 'def ts_mean(x, d): return 0', old_std)
  nested = template(M._FIXED_CORRELATION, M._FIXED_MEAN, old_std)
  fourth = template(M._FIXED_CORRELATION, M._FIXED_MEAN, M._FIXED_STD)
  pins = dict(TEMPLATE_SHA256=sha(original), FIXED_WINDOW_TEMPLATE_SHA256=sha(corr_only),
              NESTED_WINDOW_TEMPLATE_SHA256=sha(nested))
  with patch.multiple(M, **pins):
   self.assertEqual(M.STD_WINDOW_TEMPLATE_SHA256, '')
   with self.assertRaisesRegex(ValueError, 'expression_renderer_std_template_changed'):
    M.std_window_template(original)
   with patch.object(M, 'STD_WINDOW_TEMPLATE_SHA256', sha(fourth)):
    self.assertEqual(M.std_window_template(original), fourth)
    with self.assertRaisesRegex(ValueError, 'expression_renderer_template_changed'):
     M.std_window_template(nested)
    with patch.object(M, '_FIXED_STD', old_std + ' '):
     with self.assertRaisesRegex(ValueError, 'expression_renderer_std_template_changed'):
      M.std_window_template(original)
   no_std = template(M._FIXED_CORRELATION, M._FIXED_MEAN)
   with self.assertRaisesRegex(ValueError, 'expression_renderer_std_shape'):
    M._replace_window_operator(no_std, 'ts_std', M._FIXED_STD)
