import sys,unittest
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root/'tools'),str(root/'core/producer')]
from qf.research.expression import preheat_research_v1 as P
import input_versions as I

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
 def test_publisher_uses_only_explicit_packet_bound_v2_end(self):
  calendar=1796515200000;end=1796511600000
  ident={'research_configuration':{'value':{'research_expression_generic':{'schema':'qf.expression-research-source.v2'}}},'expression_analysis_originals':{'preheat':{'download_end_ms':end}}}
  plan={'identity':ident};self.assertEqual(I._analysis_cutoff(plan,calendar),end)
  ident['research_configuration']['value']['research_expression_generic']['schema']='qf.expression-research-source.v1'
  self.assertEqual(I._analysis_cutoff(plan,calendar),calendar)
  ident['research_configuration']['value']['research_expression_generic']['schema']='qf.expression-research-source.v2'
  for bad in (None,end+1,calendar+P.HOUR_MS,calendar-P.DAY_MS):
   ident['expression_analysis_originals']['preheat']['download_end_ms']=bad
   with self.assertRaises(ValueError):I._analysis_cutoff(plan,calendar)
if __name__=='__main__':unittest.main()
