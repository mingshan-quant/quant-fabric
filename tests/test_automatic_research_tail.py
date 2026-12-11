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
 def test_candidate_and_current_queue_holdout_are_protected(self):
  self.profile=C.research_configuration(dict(self.profile,reserved_intervals=['20260112-20260114']))
  self.entry={'value':self.profile,'sha256':S.digest(S.canonical(self.profile)+b'\n')}
  first=self.seed('20260101','20260117');self.seed('20260102','20260118')
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1)
  S.atomic(self.root/C.NODE_RESEARCH_PATH,dict(schema='fixed_development_queue_v1',profiles=[self.entry],archive_seeds={self.entry['sha256']:first},automatic_tail=rule))
  reserved=C.research_reserved_windows(self.root)
  self.assertEqual(C.research_reserved_overlap(reserved,[(I.day('20260112'),I.day('20260118'))]),'20260112-20260114')
  # The first item is a pre-existing explicitly registered original; the
  # automatic successor may not use its current queue's protected holdout.
  p=I.make_native_plan(self.root)
  with patch.object(I.subprocess,'run',return_value=CompletedProcess([],0,'2026.10\n','')),patch.object(I.subprocess,'Popen',side_effect=AssertionError('seed must not download')):
   self.assertEqual(I.child(self.root,p,sys.executable),0)
   I.publish(self.root,p,S.load(self.root/f"state/input_download/{p['execution_id']}.receipt.json"))
   before=I.current(self.root)['input_version']
   with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(I,'_download_admission',return_value={'ok':True}):
    result=I.advance(self.root,sys.executable,at=I.day('20260119'),run=lambda *args:self.fail('holdout must not be used'))
  self.assertEqual(result['reason'],'WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED')
  self.assertEqual(I.current(self.root)['input_version'],before)
  self.assertEqual(I.current(self.root)['rules']['ranges']['out_of_sample_reserved'],'20260112-20260114')

 def test_reserved_dates_use_one_verified_scan(self):
  import automatic_research_tail as tail
  import research_reservation_snapshot as reservations
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1)
  slot=dict(schema='fixed_development_queue_v1',profiles=[self.entry],automatic_tail=rule,
            sealed_interval_utc=['2026-01-10T00:00:00Z','2026-01-15T00:00:00Z'])
  S.atomic(self.root/C.NODE_RESEARCH_PATH,slot)
  with patch.object(reservations,'_entries',wraps=reservations._entries) as scan:
   self.assertIsNone(tail.generate(self.root,slot,slot,I.day('20260123')))
  scan.assert_called_once_with(self.root)

 def test_new_seal_prevents_writing_an_already_selected_window(self):
  import automatic_research_tail as tail
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1)
  slot=dict(schema='fixed_development_queue_v1',profiles=[self.entry],automatic_tail=rule)
  S.atomic(self.root/C.NODE_RESEARCH_PATH,slot)
  original_configuration=C.research_configuration
  installed=False

  def add_seal_when_selecting(value):
   nonlocal installed
   if value.get('training_interval')=='20260112-20260118' and not installed:
    sealed=dict(slot,sealed_interval_utc=['2026-01-10T00:00:00Z','2026-01-15T00:00:00Z'])
    S.atomic(self.root/C.NODE_RESEARCH_PATH,sealed)
    installed=True
   return original_configuration(value)

  with patch.object(C,'research_configuration',side_effect=add_seal_when_selecting):
   self.assertIsNone(tail.generate(self.root,slot,slot,I.day('20260118')))
  self.assertTrue(installed)
  self.assertFalse((self.root/'state/research_queue_snapshots').exists())

 def test_linked_reader_original_publisher_and_unknown_restart(self):
  first=self.seed('20260101','20260117');second=self.seed('20260102','20260118')
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1,storage='linked_v1')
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
   self.assertIn('research_reservation_chain',observed[0]['identity'])
   self.assertIn('reviewed_profile_order_shard',observed[0]['identity'])
   self.assertNotIn('reviewed_profile_order',observed[0]['identity'])
   shard_sources=[k for k in observed[0]['identity']['sources'] if k.startswith('state/research_tail_shards/')]
   self.assertEqual(len(shard_sources),1)
   self.assertFalse(any(k.startswith('state/research_queue_snapshots/') for k in observed[0]['identity']['sources']))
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
 def test_linked_publisher_rejects_tampered_ancestor_after_child(self):
  first=self.seed('20260101','20260117');self.seed('20260102','20260118')
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1,storage='linked_v1')
  S.atomic(self.root/C.NODE_RESEARCH_PATH,dict(schema='fixed_development_queue_v1',profiles=[self.entry],archive_seeds={self.entry['sha256']:first},automatic_tail=rule))
  p=I.make_native_plan(self.root)
  with patch.object(I.subprocess,'run',return_value=CompletedProcess([],0,'2026.10\n','')),patch.object(I.subprocess,'Popen',side_effect=AssertionError('no network')):
   self.assertEqual(I.child(self.root,p,sys.executable),0)
   I.publish(self.root,p,S.load(self.root/f"state/input_download/{p['execution_id']}.receipt.json"))
   before=I.current(self.root)['input_version'];observed=[]
   def run(root,plan,python):
    observed.append(plan);self.assertEqual(I.child(root,plan,python),0)
    head=next(k for k in plan['identity']['sources'] if k.startswith('state/research_tail_shards/'))
    node=S.load(root/head);parent=root/'state/research_tail_shards'/(node['parent']+'.json')
    parent.write_bytes(parent.read_bytes()+b' ')
   with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(I,'_download_admission',return_value={'ok':True}):
    result=I.advance(self.root,sys.executable,at=I.day('20260119'),run=run)
   self.assertEqual(result['state'],'DOWNLOAD_FAILED')
   self.assertEqual(result['validation_reason'],'input_validation_failed')
   self.assertEqual(I.current(self.root)['input_version'],before)
   self.assertEqual(len(observed),1)
   receipt=S.load(self.root/f"state/input_download/{observed[0]['execution_id']}.receipt.json")
   self.assertEqual(receipt['exit_code'],0)
 def test_linked_publisher_rejects_changed_seed_binding_after_child(self):
  first=self.seed('20260101','20260117');self.seed('20260102','20260118')
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1,storage='linked_v1')
  S.atomic(self.root/C.NODE_RESEARCH_PATH,dict(schema='fixed_development_queue_v1',profiles=[self.entry],archive_seeds={self.entry['sha256']:first},automatic_tail=rule))
  p=I.make_native_plan(self.root)
  with patch.object(I.subprocess,'run',return_value=CompletedProcess([],0,'2026.10\n','')),patch.object(I.subprocess,'Popen',side_effect=AssertionError('no network')):
   self.assertEqual(I.child(self.root,p,sys.executable),0)
   I.publish(self.root,p,S.load(self.root/f"state/input_download/{p['execution_id']}.receipt.json"))
   before=I.current(self.root)['input_version'];observed=[]
   def run(root,plan,python):
    observed.append(plan);self.assertEqual(I.child(root,plan,python),0)
    plan['identity']['archive_seed_sha256']='b'*64
   with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(I,'_download_admission',return_value={'ok':True}):
    result=I.advance(self.root,sys.executable,at=I.day('20260119'),run=run)
   self.assertEqual(result['state'],'DOWNLOAD_FAILED')
   self.assertEqual(result['validation_reason'],'input_validation_failed')
   self.assertEqual(I.current(self.root)['input_version'],before)
   self.assertEqual(len(observed),1)
   receipt=S.load(self.root/f"state/input_download/{observed[0]['execution_id']}.receipt.json")
   self.assertEqual(receipt['exit_code'],0)
 def test_linked_two_generations_keep_order_and_source_identity_bounded(self):
  first=self.seed('20260101','20260117');second=self.seed('20260102','20260118');third=self.seed('20260103','20260119')
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1,storage='linked_v1')
  S.atomic(self.root/C.NODE_RESEARCH_PATH,dict(schema='fixed_development_queue_v1',profiles=[self.entry],archive_seeds={self.entry['sha256']:first},automatic_tail=rule))
  p=I.make_native_plan(self.root);recorded=[]
  with patch.object(I.subprocess,'run',return_value=CompletedProcess([],0,'2026.10\n','')),patch.object(I.subprocess,'Popen',side_effect=AssertionError('no network')):
   self.assertEqual(I.child(self.root,p,sys.executable),0)
   I.publish(self.root,p,S.load(self.root/f"state/input_download/{p['execution_id']}.receipt.json"))
   def run(root,plan,python):recorded.append(plan);self.assertEqual(I.child(root,plan,python),0)
   with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(I,'_download_admission',return_value={'ok':True}):
    one=I.advance(self.root,sys.executable,at=I.day('20260120'),run=run)
    two=I.advance(self.root,sys.executable,at=I.day('20260120'),run=run)
   self.assertIn('PUBLISH',one['state']);self.assertIn('PUBLISH',two['state']);self.assertEqual(len(recorded),2)
   self.assertEqual([x['identity']['archive_seed_sha256'] for x in recorded],[second,third])
   for x in recorded:
    self.assertIn('reviewed_profile_order_shard',x['identity']);self.assertNotIn('reviewed_profile_order',x['identity'])
    self.assertIn('research_reservation_chain',x['identity']);self.assertNotIn('research_reservation_snapshot',x['identity'])
   self.assertLessEqual(len(recorded[1]['identity']['sources']),len(recorded[0]['identity']['sources'])+1)
   state=S.state_locked(self.root);state.pop('native_input_publication_base',None)
   _,originals=I._native_publication_chain(self.root,state)
   self.assertGreaterEqual(len(originals),2)
 def test_linked_real_public_seed_through_original_publisher(self):
  import hashlib,io,tarfile
  bundle=os.environ.get('QF_TEST_REAL_SEED_TAR')
  if not bundle:self.skipTest('external public seed fixture not supplied')
  payload=Path(bundle).read_bytes()
  self.assertEqual(hashlib.sha256(payload).hexdigest(),'76f4de0e252bfa008f27187014031ef8d876ada2a4fc948f0534936caf3a9e34')
  first=self.seed('20260101','20260117');pin='d3674b0c43a9e344021721371bf1d75b5ae1f1e2df04c4d5e7bdbf91b916f025'
  target=self.root/'state/native_input_seeds'/pin;target.mkdir(parents=True)
  with tarfile.open(fileobj=io.BytesIO(payload),mode='r:') as archive:
   for member in archive:
    self.assertTrue(member.isfile() and '/' not in member.name and member.name not in ('.','..'))
    (target/member.name).write_bytes(archive.extractfile(member).read())
  self.assertEqual(S.file_hash(target/'MANIFEST.json'),pin)
  profile=json.loads((ROOT/'tests/fixtures/auto-tail/research-config.json').read_bytes())
  rule=dict(schema='closed_seeded_tail_v1',template=profile,first_end='20261106',step_days=1,storage='linked_v1')
  S.atomic(self.root/C.NODE_RESEARCH_PATH,dict(schema='fixed_development_queue_v1',profiles=[self.entry],archive_seeds={self.entry['sha256']:first},automatic_tail=rule))
  initial=I.make_native_plan(self.root);calls=[]
  with patch.object(I.subprocess,'run',return_value=CompletedProcess([],0,'2026.10\n','')),patch.object(I.subprocess,'Popen',side_effect=AssertionError('no network')):
   self.assertEqual(I.child(self.root,initial,sys.executable),0)
   I.publish(self.root,initial,S.load(self.root/f"state/input_download/{initial['execution_id']}.receipt.json"))
   def run(root,plan,python):calls.append(plan);self.assertEqual(I.child(root,plan,python),0)
   with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(I,'_download_admission',return_value={'ok':True}):
    result=I.advance(self.root,sys.executable,at=I.day('20261201'),run=run)
  self.assertIn('PUBLISH',result['state']);self.assertEqual(len(calls),1)
  plan=calls[0];self.assertEqual(plan['identity']['archive_seed_sha256'],pin)
  self.assertEqual(plan['identity']['research_configuration']['sha256'],'16751b8ee77b015a67240fc03c9c69dd51116a731bc06a04922a19beae57ad2c')
  self.assertEqual(plan['download_timerange'],'20260731-20261106')
  self.assertIn('reviewed_profile_order_shard',plan['identity']);self.assertIn('research_reservation_chain',plan['identity'])
  self.assertEqual(len(I.current(self.root)['manifest']['identity']['files']),6)
 def test_linked_missing_prior_profile_does_not_recreate_or_launch(self):
  first=self.seed('20260101','20260117');self.seed('20260102','20260118')
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1,storage='linked_v1')
  S.atomic(self.root/C.NODE_RESEARCH_PATH,dict(schema='fixed_development_queue_v1',profiles=[self.entry],archive_seeds={self.entry['sha256']:first},automatic_tail=rule))
  p=I.make_native_plan(self.root)
  with patch.object(I.subprocess,'run',return_value=CompletedProcess([],0,'2026.10\n','')),patch.object(I.subprocess,'Popen',side_effect=AssertionError('no network')):
   self.assertEqual(I.child(self.root,p,sys.executable),0)
   I.publish(self.root,p,S.load(self.root/f"state/input_download/{p['execution_id']}.receipt.json"))
  prior=self.root/'freeze/research_configs'/(self.entry['sha256']+'.json');prior.unlink()
  with patch.dict(os.environ,{'QF_NATIVE_TEST_RESIDENT':'1'}),patch.object(I,'_download_admission',return_value={'ok':True}):
   # Original current-input resolution may reject the missing original
   # before the incremental freezer is reached; either refusal is valid.
   with self.assertRaises((ValueError,FileNotFoundError)) as refusal:
    I.advance(self.root,sys.executable,at=I.day('20260119'),run=lambda *a:self.fail('must not start'))
   if isinstance(refusal.exception,ValueError):
    self.assertEqual(str(refusal.exception),'research_queue_prior_profile_changed')
  self.assertFalse(prior.exists())
 def test_linked_prior_cursor_missing_never_replays_first_profile(self):
  import copy,research_tail_shards as shards
  rule=dict(schema='closed_seeded_tail_v1',template=self.profile,first_end='20260118',step_days=1,storage='linked_v1')
  config=self.root/C.NODE_RESEARCH_PATH
  S.atomic(config,dict(schema='fixed_development_queue_v1',profiles=[self.entry],automatic_tail=rule))
  head=shards.create_root(self.root,config.read_bytes())
  old=copy.deepcopy(I.current(self.root));identity=old['manifest']['identity']
  identity['research_configuration']={'sha256':'a'*64,'value':self.profile}
  identity['sources']={shards.PREFIX+head+'.json':head}
  identity['reviewed_profile_order_shard']=head
  with patch.object(I,'current',return_value=old):
   with self.assertRaisesRegex(ValueError,'research_tail_original_cursor_missing'):
    I.make_native_plan(self.root,at=I.day('20260119'),allow_auto_tail=True)
