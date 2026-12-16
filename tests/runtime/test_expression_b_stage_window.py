"""B's extra signal candle is outside, not part of, the economic window."""
import unittest
from qf.runtime.mini import node_runtime_v1 as N

class EconomicWindow(unittest.TestCase):
 def test_previous_hour_and_open_boundaries(self):
  w=N._expression_b_window('20260115-20260228')
  self.assertEqual(w['execution_interval'],'1768431600-1772236800')
  N._expression_b_check_trades([{'open_timestamp':w['start_ms'],'close_timestamp':w['end_ms']-1}],w)
  for a,b in ((w['start_ms']-1,w['start_ms']),(w['start_ms'],w['end_ms']),
              (w['start_ms']+1,w['start_ms']), (True,w['start_ms'])):
   with self.subTest(a=a,b=b),self.assertRaisesRegex(ValueError,'expression_b_trade_outside_economic_window'):
    N._expression_b_check_trades([{'open_timestamp':a,'close_timestamp':b}],w)
 def test_bad_interval_refused(self):
  for interval in ('20260115-20260115','1768431600-1772236800','20260231-20260301'):
   with self.subTest(interval=interval),self.assertRaises(ValueError):N._expression_b_window(interval)
