import copy,gzip,hashlib,json,unittest
from producer import expression_inputs_v1 as E

def encode(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
class ExpressionInputs(unittest.TestCase):
 def setUp(self):
  self.pool=['S'+str(i)+'USDT' for i in range(30)];self.futures={};self.rows={};members={}
  for s in self.pool:
   pair=s[:-4]+'/USDT:USDT';name=pair.replace('/','_').replace(':','_')+'-1h-futures.json';prices=[[0,1,2,1,2,10],[3600000,1,2,1,2,11]];raw=encode(prices)
   self.futures[name]=raw;members[name]={'bytes':len(raw),'sha256':sha(raw)};self.rows[pair]=[r+[20,2] for r in prices]
  self.packet=encode({'pool':self.pool,'path_members':members,'input_source':'f'*64,'data_start_ms':0,'data_end_ms':7200000});self.source=b'original-source';self.pit={'packet_sha256':sha(self.packet),'fingerprint':'f'*64,'pairs':self.rows}
 def run_case(self,pit=None,files=None,source=None):
  data=gzip.compress(encode(self.pit if pit is None else pit),mtime=0);source=self.source if source is None else source
  return E.validate(self.packet,self.futures if files is None else files,data,source,packet_sha256=sha(self.packet),pit_sha256=sha(data),strategy_sha256=sha(self.source))
 def test_positive_and_restart(self):
  a=self.run_case();self.assertEqual(a,self.run_case());self.assertEqual(a['economic_qualification'],'NOT_GRANTED');self.assertEqual(a['pit_provenance'],'UNVERIFIED')
 def test_packet_and_pit_pins_reject(self):
  raw=gzip.compress(encode(self.pit),mtime=0)
  for packet,pit in ((self.packet+b' ',raw),(self.packet,raw+b' ')):
   with self.assertRaisesRegex(ValueError,'pin_changed'):
    E.validate(packet,self.futures,pit,self.source,packet_sha256=sha(self.packet),pit_sha256=sha(raw),strategy_sha256=sha(self.source))
 def test_source_and_price_tamper(self):
  with self.assertRaisesRegex(ValueError,'pin_changed'):self.run_case(source=b'bad')
  files=dict(self.futures);files[next(iter(files))]+=b' '
  with self.assertRaisesRegex(ValueError,'price_pin'):self.run_case(files=files)
 def test_missing_extra_and_invalid_bars(self):
  for mutation in ('missing','extra','duplicate','changed','no_count','negative','nan'):
   with self.subTest(mutation=mutation):
    p=copy.deepcopy(self.pit);pair=next(iter(p['pairs']));rows=p['pairs'][pair]
    if mutation=='missing':del p['pairs'][pair]
    elif mutation=='extra':p['pairs']['BAD/USDT:USDT']=rows
    elif mutation=='duplicate':rows[1][0]=rows[0][0]
    elif mutation=='changed':rows[0][1]=7
    elif mutation=='no_count':rows[0].pop()
    elif mutation=='negative':rows[0][6]=-1
    else:rows[0][7]=float('nan')
    with self.assertRaises(ValueError):self.run_case(pit=p)
 def test_self_consistent_shift_and_boundaries_rejected(self):
  for mode in ('shift','missing','extra','fractional_boundary'):
   with self.subTest(mode=mode):
    packet=json.loads(self.packet);pit=copy.deepcopy(self.pit);files=dict(self.futures)
    pair=next(iter(pit['pairs']));name=pair.replace('/','_').replace(':','_')+'-1h-futures.json'
    prices=json.loads(files[name]);rows=pit['pairs'][pair]
    if mode=='shift':
     for row in prices:row[0]+=3600000
     for row in rows:row[0]+=3600000
    elif mode=='missing':prices.pop();rows.pop()
    elif mode=='extra':prices.append([7200000,1,2,1,2,11]);rows.append([7200000,1,2,1,2,11,20,2])
    else:packet['data_end_ms']-=1
    files[name]=encode(prices);packet['path_members'][name]={'bytes':len(files[name]),'sha256':sha(files[name])}
    rawpacket=encode(packet);pit['packet_sha256']=sha(rawpacket);rawpit=gzip.compress(encode(pit),mtime=0)
    with self.assertRaises(ValueError):
     E.validate(rawpacket,files,rawpit,self.source,packet_sha256=sha(rawpacket),pit_sha256=sha(rawpit),strategy_sha256=sha(self.source))
 def test_pit_fingerprint_and_packet_mismatch(self):
  for key in ('fingerprint','packet_sha256'):
   p=copy.deepcopy(self.pit);p[key]='0'*64
   with self.assertRaisesRegex(ValueError,'identity'):self.run_case(pit=p)
if __name__=='__main__':unittest.main()
