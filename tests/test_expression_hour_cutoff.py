import sys,unittest
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'tools'))
from producer import expression_preheat_research_v1 as P

class HourCutoffTest(unittest.TestCase):
 def test_original_21bd_half_open_clock_and_mutations(self):
  start=1795737600000;end=1796511600000;hour=P.HOUR_MS;clocks=list(range(start,end,hour))
  spec={'expression':'ts_rank(ret_1h,6)','rebalance_hours':24,'first_execution_ms':1795914000000,'last_execution_ms':1796432400000}
  kw=dict(download_start_ms=start,download_end_ms=end,preheat_hours=48,packet_end_ms=end)
  result=P.verify_clock(spec,clocks,**kw);self.assertEqual(result['download_end_ms'],end);self.assertEqual(result['decisions'],6)
  for bad in (clocks[1:],clocks[:-1],clocks[:80]+clocks[81:],clocks+[end]):
   with self.assertRaises(ValueError):P.verify_clock(spec,bad,**kw)
  for bad in (end-hour,end+hour,end+1):
   with self.assertRaises(ValueError):P.verify_clock(spec,clocks,**dict(kw,download_end_ms=bad))
 def test_legacy_day_bound_remains_default(self):
  start=1795737600000;end=start+9*P.DAY_MS;spec={'expression':'ts_rank(ret_1h,6)','rebalance_hours':24,'first_execution_ms':1795914000000,'last_execution_ms':1796432400000}
  self.assertEqual(P.verify_clock(spec,list(range(start,end,P.HOUR_MS)),download_start_ms=start,download_end_ms=end,preheat_hours=48)['download_end_ms'],end)
  with self.assertRaises(ValueError):P.verify_clock(spec,list(range(start,end-P.HOUR_MS,P.HOUR_MS)),download_start_ms=start,download_end_ms=end-P.HOUR_MS,preheat_hours=48)
if __name__=='__main__':unittest.main()
