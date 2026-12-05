"""Original resident input lock, content-addressed tail and publisher."""
import json, os, sys, unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'core/producer'),str(ROOT)]
import continuing_plan as C
import input_versions as I
import supply_core as S
import test_r55_native_fresh_catalogue as fixtures

class AutomaticTail(unittest.TestCase):
 def setUp(self):
  self.base=fixtures.FreshCatalogue('test_complete16_frozen_once_with_one_preheat_wait');self.base.setUp();self.addCleanup(self.base.doCleanups);self.root=self.base.root
  self.profile=S.load(ROOT/'producer/node_research_v1.json')
  self.profile.update(schema_version=2,training_clock='FIXED_CLOSED_UTC_WINDOW',training_interval='20260111-20260117',preheat_hours=240,minimum_training_days=6,pairs=['AAVE/USDT:USDT'])
  self.profile=C.research_configuration(self.profile)
  self.entry={'value':self.profile,'sha256':S.digest(S.canonical(self.profile)+b'\n')}
 def seed(self,start,end):
  left=int(I.day(start).timestamp()*1000);right=int(I.day(end).timestamp()*1000);hours=range(left,right,3600000)
  candles=[[t,100.,102.,98.,101.,1.] for t in hours]
  events=[dict(symbol='AAVEUSDT',fundingTime=t,fundingRate='0.0001',markPrice='101',rateType='Regular') for t in hours[::8]]
  files={f'AAVE_USDT_USDT-1h-{kind}.json':S.canonical(value)+b'\n' for kind,value in (('futures',candles),('mark',candles),('funding_rate',events))}
  raw=S.canonical(dict(schema_version=1,download_timerange=start+'-'+end,archive_manifest_sha256='f'*64,files={name:dict(bytes=len(body),sha256=S.digest(body)) for name,body in files.items()}))+b'\n'
  pin=S.digest(raw);path=self.root/I.archive_seed_manifest(pin);S.exclusive(path,raw)
  for name,body in files.items():S.exclusive(path.with_name(name),body)
  return pin
 def test_original_advance_generates_publishes_then_waits(self):
  first=self.seed('20260101','20260117');second=self.seed('20260102','20260118')
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1)
  S.atomic(self.root/C.NODE_RESEARCH_PATH,dict(schema='fixed_development_queue_v1',profiles=[self.entry],archive_seeds={self.entry['sha256']:first},automatic_tail=rule))
  p=I.make_native_plan(self.root)
  with patch.object(I.subprocess,'run',return_value=CompletedProcess([],0,'2026.10\n','')),patch.object(I.subprocess,'Popen',side_effect=AssertionError('no network')):
   self.assertEqual(I.child(self.root,p,sys.executable),0)
   receipt=S.load(self.root/f"state/input_download/{p['execution_id']}.receipt.json");I.publish(self.root,p,receipt)
   before=I.current(self.root)['input_version']
   with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(I,'_download_admission',return_value={'ok':True}):
    observed=[]
    def run(root,plan,python):
     observed.append(plan)
     with self.assertRaises(BlockingIOError):
      with S.lock(root/'state/.core-input.lock',wait=False):pass
     self.assertEqual(plan['identity']['archive_seed_sha256'],second)
     self.assertEqual(I.child(root,plan,python),0)
    result=I.advance(self.root,sys.executable,at=I.day('20260119'),run=run)
   self.assertNotEqual(I.current(self.root)['input_version'],before)
   self.assertEqual(len(observed),1)
   self.assertIn('research_reservation_snapshot',observed[0]['identity'])
   self.assertEqual(observed[0]['identity']['research_configuration']['value']['training_interval'],'20260112-20260118')
   self.assertIn('PUBLISH',result['state'])
   # Without a seed, the original closed-data downloader is selected. The
   # synthetic child yields no receipt to test unknown recovery, not a retry.
   acquired=[]
   with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(I,'_download_admission',return_value={'ok':True}):
    unknown=I.advance(self.root,sys.executable,at=I.day('20260119'),run=lambda root,plan,python:acquired.append(plan))
   self.assertEqual(unknown['state'],'DOWNLOAD_RECONCILE_REQUIRED')
   self.assertEqual(len(acquired),1)
   self.assertNotIn('archive_seed_sha256',acquired[0]['identity'])
   stage=self.root/'state/native_input_staging'/acquired[0]['execution_id']
   stage.mkdir(parents=True)
   self.assertEqual(I.seed_stage(self.root,acquired[0])['state'],'NATIVE_FIXED_CLOSED_WINDOW')
   import automatic_research_tail as tail
   with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(tail,'generate',side_effect=AssertionError('must not regenerate')):
    unknown=I.advance(self.root,sys.executable,at=I.day('20260119'),run=lambda *args:self.fail('must not replay'))
   self.assertEqual(unknown['state'],'DOWNLOAD_RECONCILE_REQUIRED')
   self.assertEqual(unknown['execution_id'],acquired[0]['execution_id'])
 def test_generated_plan_rejects_changed_seed_without_publishing(self):
  first=self.seed('20260101','20260117');second=self.seed('20260102','20260118')
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1)
  S.atomic(self.root/C.NODE_RESEARCH_PATH,dict(schema='fixed_development_queue_v1',profiles=[self.entry],archive_seeds={self.entry['sha256']:first},automatic_tail=rule))
  p=I.make_native_plan(self.root)
  with patch.object(I.subprocess,'run',return_value=CompletedProcess([],0,'2026.10\n','')),patch.object(I.subprocess,'Popen',side_effect=AssertionError('no network')):
   self.assertEqual(I.child(self.root,p,sys.executable),0)
   I.publish(self.root,p,S.load(self.root/f"state/input_download/{p['execution_id']}.receipt.json"))
   before=I.current(self.root)['input_version']
   tampered=(self.root/I.archive_seed_manifest(second)).with_name('AAVE_USDT_USDT-1h-funding_rate.json')
   tampered.write_bytes(b'[]\n')
   calls=[]
   def run(root,plan,python):
    calls.append(plan)
    self.assertEqual(I.child(root,plan,python),1)
   with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(I,'_download_admission',return_value={'ok':True}):
    result=I.advance(self.root,sys.executable,at=I.day('20260119'),run=run)
   self.assertEqual(result['state'],'DOWNLOAD_FAILED')
   self.assertEqual(I.current(self.root)['input_version'],before)
   receipt=S.load(self.root/f"state/input_download/{calls[0]['execution_id']}.receipt.json")
   self.assertEqual(receipt['failure_reason'],'input_archive_seed_file')
 def test_missing_seed_uses_original_downloader_and_publishes(self):
  from urllib.parse import parse_qs,urlsplit
  first=self.seed('20260101','20260117')
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1)
  S.atomic(self.root/C.NODE_RESEARCH_PATH,dict(schema='fixed_development_queue_v1',profiles=[self.entry],archive_seeds={self.entry['sha256']:first},automatic_tail=rule))
  p=I.make_native_plan(self.root)
  with patch.object(I.subprocess,'run',return_value=CompletedProcess([],0,'2026.10\n','')),patch.object(I.subprocess,'Popen',side_effect=AssertionError('seed must not download')):
   self.assertEqual(I.child(self.root,p,sys.executable),0)
   I.publish(self.root,p,S.load(self.root/f"state/input_download/{p['execution_id']}.receipt.json"))
  before=I.current(self.root)['input_version'];calls=[];funding=I.complete_public_funding
  def run(root,plan,python):
   calls.append(plan);self.assertNotIn('archive_seed_sha256',plan['identity'])
   left,right=[int(I.day(x).timestamp()*1000) for x in plan['download_timerange'].split('-')]
   def public(url):
    q=parse_qs(urlsplit(url).query);cursor=int(q['startTime'][0]);symbol=q['symbol'][0]
    events=[dict(symbol=symbol,fundingTime=t,fundingRate='0.0001',markPrice='101',rateType='Regular') for t in range(left,right,8*3600000) if t>=cursor]
    return S.canonical(events[:int(q['limit'][0])])
   def original_funding(root,plan,**kwargs):return funding(root,plan,read=public,**kwargs)
   class FakeDownloader:
    pid=os.getpid()
    def __init__(self,argv,**kwargs):
     self.argv=argv;self.asserted='download-data' in argv
     self.asserted=self.asserted and '--timerange' in argv
     dest=I.stage_path(root,plan)/'futures';dest.mkdir(parents=True,exist_ok=True)
     candles=[[t,100.,102.,98.,101.,1.] for t in range(left,right,3600000)]
     for kind in ('futures','mark'):(dest/f'AAVE_USDT_USDT-1h-{kind}.json').write_bytes(S.canonical(candles)+b'\n')
    def poll(self):return 0
    def wait(self,*args,**kwargs):return 0
   with patch.object(I.subprocess,'run',return_value=CompletedProcess([],0,'2026.10\n','')),patch.object(I.subprocess,'Popen',side_effect=FakeDownloader) as download,patch.object(I,'complete_public_funding',side_effect=original_funding):
    self.assertEqual(I.child(root,plan,python),0)
    self.assertEqual(download.call_count,1)
    self.assertIn('download-data',download.call_args.args[0])
  with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(I,'_download_admission',return_value={'ok':True}):
   result=I.advance(self.root,sys.executable,at=I.day('20260119'),run=run)
  self.assertIn('PUBLISH',result['state']);self.assertEqual(len(calls),1)
  self.assertNotEqual(I.current(self.root)['input_version'],before)
  receipt=S.load(self.root/f"state/input_download/{calls[0]['execution_id']}.receipt.json")
  self.assertEqual(receipt['seed']['state'],'NATIVE_FIXED_CLOSED_WINDOW')
 def test_private_holdout_can_be_development_data_without_changing_its_marker(self):
  # The existing fixed-development rule permits reusing released OOS data;
  # the generated-history queue-level exclusion remains unchanged.
  self.profile=C.research_configuration(dict(self.profile,reserved_intervals=['20260112-20260114']))
  self.entry={'value':self.profile,'sha256':S.digest(S.canonical(self.profile)+b'\n')}
  first=self.seed('20260101','20260117');second=self.seed('20260102','20260118')
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1)
  S.atomic(self.root/C.NODE_RESEARCH_PATH,dict(schema='fixed_development_queue_v1',profiles=[self.entry],archive_seeds={self.entry['sha256']:first},automatic_tail=rule))
  reserved=C.research_reserved_windows(self.root)
  self.assertEqual(C.research_reserved_overlap(reserved,[(I.day('20260112'),I.day('20260118'))]),'20260112-20260114')
  p=I.make_native_plan(self.root)
  with patch.object(I.subprocess,'run',return_value=CompletedProcess([],0,'2026.10\n','')),patch.object(I.subprocess,'Popen',side_effect=AssertionError('seed must not download')):
   self.assertEqual(I.child(self.root,p,sys.executable),0)
   I.publish(self.root,p,S.load(self.root/f"state/input_download/{p['execution_id']}.receipt.json"))
   acquired=[]
   def run(root,plan,python):acquired.append(plan);self.assertEqual(I.child(root,plan,python),0)
   with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(I,'_download_admission',return_value={'ok':True}):
    result=I.advance(self.root,sys.executable,at=I.day('20260119'),run=run)
  self.assertIn('PUBLISH',result['state']);self.assertEqual(len(acquired),1)
  generated=acquired[0]['identity']['research_configuration']['value']
  self.assertEqual(generated['reserved_intervals'],['20260112-20260114'])
  self.assertEqual(generated['purpose'],'DEVELOPMENT_ONLY')
  rules=I.current(self.root)['rules'];self.assertEqual(rules['ranges']['out_of_sample_reserved'],'20260112-20260114')
  self.assertEqual(rules['new_input_scope']['historical_data_use'],'CURRENT_DEVELOPMENT_ONLY_NOT_OLD_OOS_VALIDATION')
