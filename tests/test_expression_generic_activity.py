import copy,gzip,hashlib,json,unittest
import pandas as pd
from producer.expression_generic_activity_v1 import GenericActivity

class ActivityProjectionTest(unittest.TestCase):
 def setUp(self):
  self.start=1767312000000;self.step=3600000;self.source=b'inert strategy fixture';self.pool=['C%02dUSDT'%i for i in range(30)];self.files={};pairs={};members={}
  for symbol in self.pool:
   pair=symbol[:-4]+'/USDT:USDT';name=symbol[:-4]+'_USDT_USDT-1h-futures.json';rows=[[self.start+i*self.step,1.,2.,.5,1.5,10.] for i in range(4)];raw=json.dumps(rows).encode();self.files[name]=raw;members[name]={'bytes':len(raw),'sha256':self.sha(raw)};pairs[pair]=[r+[12.,3.] for r in rows]
  self.packet={'pool':self.pool,'input_source':'a'*64,'data_start_ms':self.start,'data_end_ms':self.start+4*self.step,'path_members':members};self.raw=json.dumps(self.packet).encode();self.pit={'fingerprint':'a'*64,'packet_sha256':self.sha(self.raw),'pairs':pairs};self.gz=self.compress(self.pit)
 def sha(self,b):return hashlib.sha256(b).hexdigest()
 def compress(self,x):return gzip.compress(json.dumps(x).encode(),mtime=0)
 def build(self,raw=None,files=None,pit=None,pit_hash=None):
  raw=self.raw if raw is None else raw;files=self.files if files is None else files;pit=self.gz if pit is None else pit
  return GenericActivity(raw,files,pit,self.source,packet_sha256=self.sha(raw),pit_sha256=pit_hash or self.sha(pit),strategy_sha256=self.sha(self.source))
 def frame(self):
  f=pd.DataFrame(json.loads(next(iter(self.files.values()))),columns=['timestamp','open','high','low','close','volume']);f['date']=pd.to_datetime(f.pop('timestamp'),unit='ms',utc=True);return f
 def test_correct_activity_and_no_future_or_gap(self):
  a=self.build();pair='C00/USDT:USDT';f=self.frame();out=a.augment(pair,f.iloc[:3],closed_before_ms=self.start+3*self.step);self.assertEqual(list(out['count']),[3.]*3);self.assertEqual(list(out['quote_volume']),[12.]*3)
  with self.assertRaises(ValueError):a.augment(pair,f,closed_before_ms=self.start+3*self.step)
  with self.assertRaises(ValueError):a.augment(pair,f.iloc[[0,2]],closed_before_ms=self.start+3*self.step)
  changed=f.iloc[:3].copy();changed.loc[0,'close']=9.
  with self.assertRaises(ValueError):a.augment(pair,changed,closed_before_ms=self.start+3*self.step)
 def test_missing_count_tamper_and_wrong_packet_rejected(self):
  bad=copy.deepcopy(self.pit);bad['pairs']['C00/USDT:USDT'][1].pop()
  with self.assertRaises(ValueError):self.build(pit=self.compress(bad))
  with self.assertRaises(ValueError):self.build(pit_hash='f'*64)
  packet=copy.deepcopy(self.packet);packet['input_source']='b'*64
  with self.assertRaises(ValueError):self.build(raw=json.dumps(packet).encode())
  changed=dict(self.files);name=next(iter(changed));changed[name]+=b' '
  with self.assertRaises(ValueError):self.build(files=changed)
if __name__=='__main__':unittest.main()
