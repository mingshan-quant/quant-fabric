import json, resource, time, unittest
from datetime import timedelta
import test_live_rule_exit_evaluation as f
from executor.daily_probe_ctl import Blocked

class Reuse(f.LiveRuleExitEvaluation):
 def test_reuse_page_variants(self):
  candidate=self.member('d'*64,'LongRule',False,f.BOUNDARY+timedelta(seconds=30),strategy=f.STRATEGY.replace('startup_candle_count = 1','startup_candle_count = 4'))
  self.revision['rules']=[self.active,candidate]
  rows=[(f.BOUNDARY+timedelta(hours=i),100+i,102+i,98+i,101+i,5) for i in range(-6,0)]
  history=tuple((int(at.timestamp()*1000),*values) for at,*values in rows)
  self.bot._qf_closed_history_snapshot=lambda _,pin:{f.PAIR:history}
  self.publish(None)
  first=self.evaluate([self.active,candidate]); original=self.receipt.read_bytes()
  receipt=json.loads(original);self.assertTrue(receipt['rules'][1]['used_extended_history'])
  result={'first_rule_count':first['rule_count'],'short_signal':receipt['rules'][0]['signals'][f.PAIR]}
  for name,page in [('complete',{f.PAIR:history}),('missing',{}),('damaged',{f.PAIR:history[:-1]+((history[-1][0],*history[-1][1:4],history[-1][4]+1,history[-1][5]),)})]:
   self.bot._qf_closed_history_snapshot=lambda _,pin,page=page:page
   try:
    state=self.evaluate([self.active,candidate]); result[name]={'state':state['state'],'same_decision':state['decision_sha256']==first['decision_sha256']}
   except Blocked as e: result[name]={'blocked':str(e)}
   result[name]['receipt_unchanged']=self.receipt.read_bytes()==original
  self.assertEqual(result['complete']['state'],'SIGNALS_EVALUATED')
  self.assertIn('blocked',result['missing']);self.assertIn('blocked',result['damaged'])
  self.assertTrue(all(result[k]['receipt_unchanged'] for k in ('complete','missing','damaged')))
  print('R317_RESULT '+json.dumps(result,sort_keys=True))
if __name__=='__main__':
 start=time.monotonic(); cpu=time.process_time()
 suite=unittest.TestSuite([Reuse('test_reuse_page_variants')]); result=unittest.TextTestRunner(verbosity=2).run(suite)
 print('R317_RESOURCES '+json.dumps({'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))
 raise SystemExit(not result.wasSuccessful())
