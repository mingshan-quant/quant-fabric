"""Coverage is evidence only; missing or forged observations fail closed."""
import copy,hashlib,json,unittest
from unittest.mock import patch
from producer import expression_f8_recursive_proof_v1 as P

class Coverage(unittest.TestCase):
 def setUp(self):
  pool=['S%02dUSDT'%n for n in range(30)];self.clocks=[3600000*n for n in range(1,8)]
  self.packet=json.dumps({'pool':pool,'rebalance_points':[{'decision_candle_open_ms':n} for n in self.clocks]}).encode()
  self.pin=patch.object(P,'PACKET_SHA256',hashlib.sha256(self.packet).hexdigest());self.pin.start();self.addCleanup(self.pin.stop)
  self.traces=[]
  for clock in self.clocks:
   v={'clock_ms':clock,'score':-2.5,'eligible':30,'rebalance':True,'long':False,'short':True}
   rows=[{'pair':symbol[:-4]+'/USDT:USDT','startup':n,'base_rows':312,'part_rows':n,'base':dict(v),'part':dict(v),'official_diff':{}} for symbol in pool for n in P.STARTUPS]
   self.traces.append({'schema':P.SCHEMA,'source_sha256':P.F8_SHA256,'clock_ms':clock,'samples':rows})
 def test_complete_is_only_coverage_not_grant(self):
  out=P.validate_coverage(self.packet,self.traces);self.assertEqual(out['samples'],1050);self.assertEqual(out['qualification'],'NOT_GRANTED');self.assertEqual(out['state'],'COVERAGE_ONLY_NOT_A_RECEIPT')
 def test_missing_reordered_wrong_source_and_duplicate_rejected(self):
  variants=[];x=copy.deepcopy(self.traces);x.pop();variants.append(x)
  x=copy.deepcopy(self.traces);x[0],x[1]=x[1],x[0];variants.append(x)
  x=copy.deepcopy(self.traces);x[0]['source_sha256']='f'*64;variants.append(x)
  x=copy.deepcopy(self.traces);x[0]['samples'][0]=copy.deepcopy(x[0]['samples'][1]);variants.append(x)
  for value in variants:
   with self.subTest(),self.assertRaises(ValueError):P.validate_coverage(self.packet,value)
 def test_nan_future_short_history_and_variance_rejected(self):
  for field,value in [('score',float('nan')),('clock_ms',999),('eligible',0),('rebalance',False)]:
   x=copy.deepcopy(self.traces);x[0]['samples'][0]['part'][field]=value
   with self.subTest(field=field),self.assertRaises(ValueError):P.validate_coverage(self.packet,x)
  x=copy.deepcopy(self.traces);x[0]['samples'][0]['part_rows']=191
  with self.assertRaises(ValueError):P.validate_coverage(self.packet,x)
  x=copy.deepcopy(self.traces);x[0]['samples'][0]['official_diff']={'score':1}
  with self.assertRaises(ValueError):P.validate_coverage(self.packet,x)
