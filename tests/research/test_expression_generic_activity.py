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
 def test_v3_descriptor_requires_bound_relative_activity_source(self):
  from tests.research.test_node_research_config import configuration
  import continuing_plan as C
  value=configuration();value.update(schema_version=2,training_clock='FIXED_CLOSED_UTC_WINDOW',minimum_training_days=6,
   training_interval='20260115-20260228',reserved_intervals=['20270101-20270120'],preheat_hours=312,
   fee_per_side=.0035,coordinates=[],funding_time_contract='EXACT_MS_V1',funding_archive_index_sha256='b'*64)
  desc={'schema':'qf.expression-research-source.v3','experiment_id':'coarse-panel-'+'c'*64,
   'packet_sha256':'d'*64,'coarse_state':'freeze/coarse','template_path':'freeze/template.py',
   'funding_index_path':'freeze/index.json','expression':'ts_rank(trades,168)',
   'activity_path':'freeze/activity.gz','activity_sha256':'e'*64,
   'activity_manifest_path':'freeze/pit/manifest.json','activity_manifest_sha256':'f'*64,
   'activity_config_path':'freeze/original-config.json','activity_config_sha256':'1'*64}
  value['research_expression_generic']=desc;self.assertEqual(C.research_configuration(value),value)
  for key,bad in [('activity_path','../activity.gz'),('activity_path','/tmp/activity.gz'),('activity_sha256','f'*63),('activity_manifest_path','../manifest.json'),('activity_config_sha256','z'*64)]:
   altered=copy.deepcopy(value);altered['research_expression_generic'][key]=bad
   with self.subTest(key=key,bad=bad),self.assertRaises(ValueError):C.research_configuration(altered)
  altered=copy.deepcopy(value);del altered['research_expression_generic']['activity_sha256']
  with self.assertRaises(ValueError):C.research_configuration(altered)
 def test_child_attaches_activity_to_target_and_peer(self):
  import tempfile,types,sys
  from contextlib import nullcontext
  from pathlib import Path
  from unittest.mock import patch
  from producer import expression_generic_analysis_child_v1 as Child,backtest_observation as O
  f=self.frame().iloc[:3].copy();pair='C00/USDT:USDT';end=(self.start+3*self.step)//1000
  class Provider:
   _config={'timerange':'1-'+str(end)}
   def get_pair_dataframe(self,*args,**kwargs):return f.copy()
  class Backtest:
   config={'timerange':'1-'+str(end)}
   def load_bt_data(self):return {pair:f.copy()},object()
  class Timerange:
   @staticmethod
   def parse_timerange(value):return types.SimpleNamespace(stopts=int(value.split('-')[1]))
  modules={}
  for name in ('freqtrade','freqtrade.data','freqtrade.configuration','freqtrade.optimize'):
   modules[name]=types.ModuleType(name)
  for name,key,obj in [('freqtrade.data.dataprovider','DataProvider',Provider),('freqtrade.configuration.timerange','TimeRange',Timerange),('freqtrade.optimize.backtesting','Backtesting',Backtest)]:
   m=types.ModuleType(name);setattr(m,key,obj);modules[name]=m
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();folder=root/'futures';folder.mkdir()
   for name,raw in self.files.items():(folder/name).write_bytes(raw)
   packet=root/'packet.json';packet.write_bytes(self.raw);pit=root/'activity.gz';pit.write_bytes(self.gz);source=root/'strategy.py';source.write_bytes(self.source)
   contract={'data_root':str(root),'packet_path':str(packet),'packet_sha256':self.sha(self.raw),'strategy_path':str(source),'strategy_sha256':self.sha(self.source),
    'candidate_hash':'b'*64,'attempt_id':'c'*64,'mode':'recursive-analysis','timerange':'1-'+str(end),
    'activity_path':str(pit),'activity_sha256':self.sha(self.gz),'original_futures_dir':str(folder)}
   with patch.dict(sys.modules,modules),patch.object(O,'precise_sdk_json_candles',return_value=nullcontext()):
    Child.install(contract)
    self.assertEqual(list(Provider().get_pair_dataframe(pair,'1h')['count']),[3.]*3)
    self.assertEqual(list(Backtest().load_bt_data()[0][pair]['quote_volume']),[12.]*3)
if __name__=='__main__':unittest.main()
