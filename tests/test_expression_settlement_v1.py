import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from qf.research.expression import settlement_v1 as S

def enc(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
class Settlement(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.pool=['S'+str(i)+'USDT' for i in range(30)];self.pages={};self.files={};members={}
  for i,s in enumerate(self.pool):
   page=enc([{'symbol':s,'fundingTime':1,'fundingRate':'0.00100','markPrice':'100.25','rateType':'Regular'}]);path=self.root/(str(i)+'.json');path.write_bytes(page);self.pages[s]=[{'path':str(path),'bytes':len(page),'sha256':sha(page)}]
   name=s[:-4]+'_USDT_USDT-1h-funding_rate.json';raw=enc([[1,0.001,0.001,0.001,0.001,0.0]]);self.files[name]=raw;members[name]={'bytes':len(raw),'sha256':sha(raw)}
  self.packet={'pool':self.pool,'path_members':members,'data_start_ms':0,'data_end_ms':100};self.repin()
 def repin(self):
  self.index=enc(self.pages);self.packet['exact_funding_index_sha256']=sha(self.index);self.packet_raw=enc(self.packet)
 def call(self):return S.validate(self.packet_raw,self.index,self.files,packet_sha256=sha(self.packet_raw),index_sha256=sha(self.index))
 def alter(self,fn):
  s=self.pool[0];pin=self.pages[s][0];p=Path(pin['path']);rows=json.loads(p.read_bytes());fn(rows);raw=enc(rows);p.write_bytes(raw);pin.update(bytes=len(raw),sha256=sha(raw));self.repin()
 def test_positive_and_repeat(self):
  a=self.call();self.assertEqual(a,self.call());self.assertEqual(a['total_events'],30);self.assertEqual(a['economic_qualification'],'NOT_GRANTED')
 def test_missing_pool_and_tampered_pins(self):
  self.pages.pop(self.pool[0]);self.repin()
  with self.assertRaisesRegex(ValueError,'identity'):self.call()
  self.setUp();p=Path(self.pages[self.pool[0]][0]['path']);p.write_bytes(p.read_bytes()+b' ')
  with self.assertRaisesRegex(ValueError,'pit_pin_changed'):self.call()
 def test_wrong_event_and_mark(self):
  mutations=[('symbol',lambda r:r[0].update(symbol='OTHER')),('time',lambda r:r[0].update(fundingTime=2)),('rate',lambda r:r[0].update(fundingRate='0.2')),('duplicate',lambda r:r.append(copy.deepcopy(r[0]))),('mark_missing',lambda r:r[0].pop('markPrice')),('mark_zero',lambda r:r[0].update(markPrice='0')),('mark_nan',lambda r:r[0].update(markPrice='NaN')),('mark_overflow',lambda r:r[0].update(markPrice='1e10000'))]
  for name,fn in mutations:
   with self.subTest(name=name):
    self.setUp();self.alter(fn)
    with self.assertRaises(ValueError):self.call()
 def test_index_hash_tamper(self):
  with self.assertRaisesRegex(ValueError,'input_pin'):S.validate(self.packet_raw,self.index+b' ',self.files,packet_sha256=sha(self.packet_raw),index_sha256=sha(self.index))
if __name__=='__main__':unittest.main()
