"""Host failure transitions on synthetic files; no Docker, VM or key access."""
import hashlib
import importlib.util
import io
import errno
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[1]/'producer/macos_resident_host.py'
spec=importlib.util.spec_from_file_location('fixed_macos_host',SOURCE)
H=importlib.util.module_from_spec(spec);spec.loader.exec_module(H)


class RepeatedKeys(unittest.TestCase):
 def test_pinned_config_with_repeated_key_is_refused(self):
  with tempfile.TemporaryDirectory()as d:
   raw=b'{"mode":"TEST","mode":"LIVE"}';path=Path(d)/'RESIDENT_FIXED.json';path.write_bytes(raw)
   with patch.object(H,'CONFIG',path),self.assertRaisesRegex(ValueError,'fixed_json_duplicate_key'):
    H.cfg(hashlib.sha256(raw).hexdigest())
 def test_pinned_history_descriptor_with_repeated_quota_is_refused(self):
  module=(SOURCE.parent/'native_history_host.py').read_bytes()
  descriptor=b'{"HostConfig":{"Memory":4294967296,"Memory":68719476736}}'
  pin=lambda name,raw:dict(filename=name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
  with tempfile.TemporaryDirectory()as d:
   root=Path(d);(root/'native_history_host.py').write_bytes(module)
   (root/'NATIVE_HISTORY_CHILD_DESCRIPTOR.json').write_bytes(descriptor)
   c=dict(guest_env={'QF_NATIVE_HISTORY_HOST':'1'},native_history=dict(
    module=pin('native_history_host.py',module),descriptor=pin('NATIVE_HISTORY_CHILD_DESCRIPTOR.json',descriptor)))
   with patch.object(H,'HERE',root),self.assertRaisesRegex(ValueError,'fixed_json_duplicate_key'):
    H.history_monitor(c,None,None,None,{},lambda state:None)

 def test_ft11_history_descriptor_cannot_inherit_old_image_or_source(self):
  with tempfile.TemporaryDirectory()as d,patch.object(H,'IMAGE',H.FT11_IMAGE):
   root=Path(d);module=root/'native_history_host.py';module.write_bytes((SOURCE.parent/module.name).read_bytes())
   path=root/'NATIVE_HISTORY_CHILD_DESCRIPTOR.json'
   parent={'Config':{'Env':['QF_NODE_SOURCE_MANIFEST_SHA256='+'1'*64]}}
   required=parent['Config']['Env']+['QF_NATIVE_TEST_RESIDENT=1','QF_NATIVE_TEST_OFFLINE_ONCE=1',
    'QF_LOCAL_RESEARCH_ONLY=1','QF_RESEARCH_CONCURRENCY=1','QF_NATIVE_HISTORY_HOST=0']
   for image,env,error in ((H.FT11_IMAGE,required,None),('sha256:'+'c'*64,required,ValueError),
                           (H.FT11_IMAGE,required[:-1]+['QF_NATIVE_HISTORY_HOST=1'],ValueError)):
    path.write_bytes(H.wire({'Config':{'Image':image,'Env':env}}))
    pin=lambda p:dict(filename=p.name,bytes=p.stat().st_size,sha256=H.sha(p.read_bytes()))
    c=dict(research_only=False,guest_env={'QF_NATIVE_HISTORY_HOST':'1'},
           native_history=dict(module=pin(module),descriptor=pin(path)))
    with self.subTest(image=image,env=env),patch.object(H,'HERE',root):
     if error:
      with self.assertRaisesRegex(error,'fixed_ft11_history_descriptor'):
       H.history_monitor(c,parent,None,None,{},lambda state:None)
     else:
      monitor=H.history_monitor(c,parent,None,None,{},lambda state:None)
      self.assertEqual(monitor.image,H.FT11_IMAGE)



class ClosedDayReceipt(unittest.TestCase):
 def test_receipt_keeps_one_hash_leaf_on_a_deep_archive_root(self):
  with tempfile.TemporaryDirectory()as place:
   base=Path(place).resolve()
   root=base.joinpath(*('nested-'+x*194 for x in 'abcd'))
   root.mkdir(parents=True)
   panel=H.ClosedDayPanel.__new__(H.ClosedDayPanel)
   panel.identity='f'*64;panel.root=root;panel.bundle=base;panel.policy=base/'policy.json'
   panel.permitted=lambda:True;panel.verify=lambda:None;panel.active_config=lambda:b'{}'
   reply=SimpleNamespace(returncode=0,stdout=H.wire(dict(status='WAIT_WARMUP',load={
    'source':'PUBLISHED_CLOSED_UTC_DAYS','qualification':'NOT_GRANTED','reserved_checked':True})))
   day={'day':'2026-11-28'};feed={'start_utc':'2026-11-28','symbols':['ETHUSDT']}
   with patch.object(H.subprocess,'run',return_value=reply)as child:
    first=panel.observe(day,feed)
    self.assertEqual(first,panel.observe(day,feed))
    child.assert_called_once()
    self.assertEqual(child.call_args.kwargs['input'],b'{}')
   leaf=Path(first['receipt'])
   expected=H.sha(H.wire(dict(day=day['day'],scope_sha256=panel.identity,feed_sha256=H.sha(H.wire(feed)))))
   self.assertEqual(leaf.relative_to(root).parts,('closed-day-screens',expected+'.json'))
   self.assertEqual(H.sha(leaf.read_bytes()),first['receipt_sha256'])
   self.assertEqual(json.loads(leaf.read_bytes())['active_research_config_sha256'],H.sha(b'{}'))

 def test_active_config_follows_the_one_persistent_research_writer(self):
  panel=H.ClosedDayPanel.__new__(H.ClosedDayPanel)
  panel.volume='qf-r-original-ledger'
  running=('a'*64+'\n').encode()
  mounts=[{'Destination':'/qf/runtime/'+target,'Type':'volume','Name':panel.volume,'RW':True}
          for target in ('state','records')]
  mounts.append({'Destination':'/qf/runtime/config','Type':'volume','Name':'qf-r-next-profile','RW':False})

  def run(ids, paths):
   reply=lambda raw:SimpleNamespace(returncode=0,stdout=raw)
   wire=b''.join(H.wire(links) for links in paths)
   with patch.object(panel,'call',create=True,side_effect=[reply(ids),reply(wire),reply(b'{}')]) as call:
    result=panel.active_config()
    if result is not None:self.assertEqual(call.call_args.args[0][1],'a'*64)
    return result,call.call_count

  self.assertEqual(run(running,[mounts]),(b'{}',3))
  both=running+('b'*64+'\n').encode()
  readonly=[dict(Destination='/fee-shared',Type='volume',Name=panel.volume,RW=False)]
  self.assertEqual(run(both,[mounts,readonly]),(b'{}',3))
  self.assertEqual(run(both,[mounts,mounts]),(None,2))
  self.assertEqual(run(both,[mounts,[dict(readonly[0],RW=True)]]),(None,2))
  self.assertEqual(run(running,[mounts[1:]]),(None,2))


class CoarseBlocks(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  self.home=Path(tmp.name).resolve()
  self.archive=self.home/'PIT';self.archive.mkdir()
  self.manifest=self.archive/'manifest.json';self.manifest.write_bytes(b'{"input":1}')
  self.bundle=self.home/'pit-coarse'
  self.config=b'{"training_interval":"20260101-20260201"}'
  spec=dict(start='2026-01-01',end='2026-04-01',pools=[['ETHUSDT','SOLUSDT']],
            generators=['xs_grid'],capital=600,fee_bps=35,min_n=2,draws=19,confirm_draws=99,
            warmup_hours=168,budget_seconds=5,workers=1)
  worker="""
import fcntl,json,os,sys,time
from pathlib import Path
assert 'QF_PRIVATE_TEST_VALUE' not in os.environ
assert sys.argv[sys.argv.index('--max-blocks')+1] == '1'
assert sys.argv[sys.argv.index('--pool')+1:sys.argv.index('--pool')+3] == ['ETHUSDT','SOLUSDT']
field=lambda name:Path(sys.argv[sys.argv.index(name)+1])
root,state,runtime=(field(name) for name in ('--root','--state','--runtime'))
state.mkdir(exist_ok=True)
with (state/'.lock').open('a') as lock:
    try: fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        print(json.dumps(dict(schema='QF_RESEARCH_BLOCK_RUN_V1',scope='COARSE_RESEARCH_ONLY',
                              qualification='NOT_GRANTED',status='BUSY')))
        sys.exit(75)
    bundle=Path(__file__).resolve().parents[1]
    (bundle/'ready').touch()
    until=time.monotonic()+5
    while not (bundle/'finish').exists():
        if time.monotonic()>until:sys.exit(2)
        time.sleep(.02)
    original=json.loads((root/'manifest.json').read_bytes())
    if runtime!=bundle:
        original['research_config']=(runtime/'config/node_research.json').read_text()
    with (state/'blocks.jsonl').open('a') as journal:
        journal.write(json.dumps(original)+'\\n')
    print(json.dumps(dict(schema='QF_RESEARCH_BLOCK_RUN_V1',scope='COARSE_RESEARCH_ONLY',
              qualification='NOT_GRANTED',status='RAN',run_this_call=1,
              net_new_effective_this_call=0,remaining=original.get('remaining',0),
              exhausted=not original.get('remaining') and not original.get('supply'),
              grammar_supply=original.get('supply',{}),wait={},stop='MAX_BLOCKS')))
"""
  files={'COARSE.json':H.wire(spec),'config/node_research.json':self.config,
         'tools/run_research_block.py':worker.encode()}
  for name in H.CoarseBlocks.files:
   path=self.bundle/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(files.get(name,b''))
  self.policy=dict(research_volume='qf-r-native-original',
       files={name:H.sha((self.bundle/name).read_bytes()) for name in H.CoarseBlocks.files})
  self.permitted=True
  active=patch.object(H,'active_research_config',return_value=self.config)
  self.active=active.start();self.addCleanup(active.stop)
  self.addCleanup(lambda:(self.bundle/'finish').touch())

 def monitor(self,record_started=None):
  if record_started is None:
   record_started=lambda started:H.atomic(self.home/'HOST.json',started)
  with patch.object(H,'HERE',self.home):
   return H.CoarseBlocks(self.policy,self.archive,None,lambda:self.permitted,120,record_started)

 def test_coarse_host_passes_only_frozen_valid_alpha_rebalances(self):
  path=self.bundle/'COARSE.json'
  monitor=self.monitor()
  self.assertNotIn('--alpha-rebalances',monitor.arguments()[0])
  spec=H.strict_json(path.read_bytes())
  spec['alpha_rebalances']=[1,4]
  path.write_bytes(H.wire(spec))
  self.policy['files']['COARSE.json']=H.sha(path.read_bytes())
  args,_=self.monitor().arguments()
  offset=args.index('--alpha-rebalances')
  self.assertEqual(args[offset+1:offset+3],['1','4'])
  for periods in ([1,1], [True,4], []):
   spec['alpha_rebalances']=periods
   path.write_bytes(H.wire(spec))
   self.policy['files']['COARSE.json']=H.sha(path.read_bytes())
   with self.subTest(periods=periods),self.assertRaisesRegex(ValueError,'coarse_alpha_rebalances'):
    self.monitor().arguments()

 def test_closed_day_bundle_requires_pin_and_preserves_hour_cutoff(self):
  spec=H.strict_json((self.bundle/'COARSE.json').read_bytes())
  spec.update(start_hour=1,end_hour=23)
  (self.bundle/'COARSE.json').write_bytes(H.wire(spec))
  self.policy['files']['COARSE.json']=H.sha((self.bundle/'COARSE.json').read_bytes())
  with self.assertRaisesRegex(ValueError,'coarse_hour_source'):
   self.monitor().arguments()
  for name in ('CLOSED_DAY.json','tools/closed_day_source.py','FUNDING.json'):
   path=self.bundle/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'{}')
   self.policy['files'][name]=H.sha(path.read_bytes())
  args,_=self.monitor().arguments()
  self.assertEqual(args[args.index('--start')+1],'2026-01-01T01:00:00Z')
  self.assertEqual(args[args.index('--end')+1],'2026-04-01T23:00:00Z')
  self.assertEqual(args[args.index('--closed-day-source-sha256')+1],self.policy['files']['CLOSED_DAY.json'])
  (self.bundle/'CLOSED_DAY.json').write_bytes(b'changed')
  with self.assertRaisesRegex(ValueError,'coarse_bundle_changed'):
   self.monitor().arguments()
  del self.policy['files']['tools/closed_day_source.py']
  with self.assertRaisesRegex(ValueError,'coarse_closed_day_files'):
   self.monitor()

 def test_rolling_closed_day_policy_is_pinned_and_passes_clock(self):
  spec=H.strict_json((self.bundle/'COARSE.json').read_bytes())
  spec.update(start_hour=1,end_hour=23)
  (self.bundle/'COARSE.json').write_bytes(H.wire(spec))
  self.policy['files']['COARSE.json']=H.sha((self.bundle/'COARSE.json').read_bytes())
  for name in ('CLOSED_DAY_AUTO.json','tools/closed_day_source.py'):
   path=self.bundle/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'{}')
   self.policy['files'][name]=H.sha(path.read_bytes())
  monitor=self.monitor();args,_=monitor.arguments(1796515200)
  self.assertTrue(monitor.closed_auto)
  self.assertEqual(args[args.index('--closed-day-auto-policy-sha256')+1],self.policy['files']['CLOSED_DAY_AUTO.json'])
  self.assertEqual(args[args.index('--closed-day-as-of')+1],'2026-12-06')
  (self.bundle/'CLOSED_DAY_AUTO.json').write_bytes(b'tampered')
  with self.assertRaisesRegex(ValueError,'coarse_bundle_changed'):
   monitor.arguments(1796515200)

 def fine_fixture(self):
  self.policy['fine_panel']=True
  funding=self.bundle/'FUNDING.json';funding.write_bytes(b'{}')
  self.policy['files']['FUNDING.json']=H.sha(funding.read_bytes())
  work=self.archive/'coarse-blocks';work.mkdir()
  worker=self.bundle/'tools/run_research_block.py'
  worker.write_text("""
import json,sys
from pathlib import Path
question=sys.argv[sys.argv.index('--fine-export')+1]
if question.startswith('1'):raise ValueError('fine_closed_bar_proof_failed')
destination=Path(sys.argv[sys.argv.index('--fine-destination')+1])
destination.mkdir()
print(json.dumps(dict(state='FINE_BOOK_EXPORTED',question=question,block_id='3'*64,
                     packet_sha256='4'*64,receipt_sha256={'2':'b','3':'c'}[question[0]]*64)))
""")
  self.policy['files']['tools/run_research_block.py']=H.sha(worker.read_bytes())
  H.atomic(work/'handoff.json',{'current':[
    {'question_id':'1'*64,'receipt_sha256':'a'*64,'expr':'x','p':.01},
    {'question_id':'2'*64,'receipt_sha256':'b'*64,'expr':'y','p':.02},
  ]})
  return work

 def fine_finished(self,coarse,prior,now):
  coarse.fine_child.wait(timeout=5)
  return coarse.tick_fine(prior,now)

 def test_shared_fine_records_pid_before_releasing_child(self):
  self.fine_fixture()
  coarse=self.monitor();coarse.fine_publish=lambda *_:None;seen=[]
  def record(started):
   seen.append(dict(started))
   self.assertEqual(started['pid'],coarse.fine_child.pid)
   self.assertEqual(started['child_identity'],'qf-fine-'+'1'*64)
   raise RuntimeError('simulated_persist_failure')
  coarse.record_fine_started=record
  with self.assertRaisesRegex(RuntimeError,'simulated_persist_failure'):
   coarse.tick_fine({},1000)
  self.assertEqual(len(seen),1)
  self.assertEqual(coarse.fine_child.wait(timeout=5),76)
  coarse.fine_output.close();coarse.fine_errors.close()
  self.assertFalse((self.archive/'coarse-blocks'/'fine-books'/('1'*64)).exists())

 def test_fine_failed_first_candidate_does_not_starve_second_after_restart(self):
  work=self.fine_fixture()
  delivered=[]
  def publish(folder,exported):
   delivered.append(exported['question'])
   return dict(state='FINE_COARSE_BOOK_DELIVERED',packet_sha256='4'*64,receipt_sha256='b'*64)
  first=self.monitor();first.fine_publish=publish
  running=first.tick_fine({},1000)
  self.assertEqual(running['question'],'1'*64)
  failed=self.fine_finished(first,running,1001)
  restarted=self.monitor();restarted.fine_publish=publish
  second=restarted.tick_fine(failed,1122)
  ready=self.fine_finished(restarted,second,1123)
  self.assertEqual(second['question'],'2'*64)
  self.assertEqual(restarted.tick_fine(ready,1124)['state'],'FINE_COARSE_BOOK_DELIVERED')
  self.assertEqual(delivered,['2'*64])
  marker=json.loads((work/'fine-books'/(('1'*64)+'.retry.json')).read_bytes())
  self.assertTrue(marker['reason'].endswith('fine_closed_bar_proof_failed'))

 def test_fine_unknown_delivery_preserves_bytes_and_real_campaign_wait(self):
  work=self.fine_fixture()
  H.atomic(work/'handoff.json',{'current':[
    {'question_id':'2'*64,'receipt_sha256':'b'*64,'expr':'y','p':.02},
    {'question_id':'3'*64,'receipt_sha256':'c'*64,'expr':'z','p':.03},
  ]})
  coarse=self.monitor()
  def publish(folder,exported):
   if exported['question']=='2'*64:
    raise subprocess.TimeoutExpired('original delivery',1)
   return dict(state='WAIT_EXISTING_FINE_CAMPAIGN')
  coarse.fine_publish=publish
  ready=self.fine_finished(coarse,coarse.tick_fine({},1000),1001)
  deferred=coarse.tick_fine(ready,1002)
  self.assertEqual(deferred['state'],'FINE_CANDIDATE_DEFERRED')
  self.assertTrue((work/'fine-books'/H.sha(('2'*64+'b'*64).encode())).is_dir())
  second=self.fine_finished(coarse,coarse.tick_fine(deferred,1003),1004)
  waiting=coarse.tick_fine(second,1005)
  self.assertEqual(waiting['question'],'3'*64)
  self.assertEqual(waiting['last_wait'],'WAIT_EXISTING_FINE_CAMPAIGN')
  self.assertIsNone(coarse.tick_fine(waiting,1006))
  self.assertFalse((work/'fine-books'/(('3'*64)+'.retry.json')).exists())

 def test_development_fine_plan_dispatch_survives_host_restart_without_by_membership(self):
  work=self.fine_fixture()
  H.atomic(work/'handoff.json',{'current':[]})
  module=self.bundle/'core/producer/development_funnel.py'
  module.write_bytes(b'')
  self.policy['files']['core/producer/development_funnel.py']=H.sha(module.read_bytes())
  worker=self.bundle/'tools/run_research_block.py'
  worker.write_text("""
import hashlib,json,sys
from pathlib import Path
if '--fine-development-list' in sys.argv:
    print(json.dumps(dict(state='FINE_DEVELOPMENT_PLANNED',blocks_sha256='1'*64,unavailable_receipts=0,current=[dict(
        question_id='3'*64,receipt_sha256='c'*64,fine_priority=1)])))
else:
    assert sys.argv[sys.argv.index('--fine-development-receipt')+1]=='c'*64
    folder=Path(sys.argv[sys.argv.index('--fine-destination')+1])
    folder.mkdir()
    packet=json.dumps(dict(question_id='3'*64,coarse_original_receipt='c'*64,selection_scope='DEVELOPMENT_FINE_ONLY')).encode()
    (folder/'PACKET.json').write_bytes(packet)
    print(json.dumps(dict(state='FINE_BOOK_EXPORTED',question='3'*64,block_id='b'*64,
        packet_sha256=hashlib.sha256(packet).hexdigest(),receipt_sha256='c'*64,selection_scope='DEVELOPMENT_FINE_ONLY')))
""")
  self.policy['files']['tools/run_research_block.py']=H.sha(worker.read_bytes())
  sends=[]
  def publish(folder,exported):
   sends.append((folder,exported['receipt_sha256']))
   return dict(state='FINE_COARSE_BOOK_DELIVERED',packet_sha256=exported['packet_sha256'],receipt_sha256='c'*64)
  coarse=self.monitor();coarse.fine_publish=publish
  planning=coarse.tick_fine({},1000)
  self.assertEqual(planning['state'],'FINE_DEVELOPMENT_PLANNING')
  planned=self.fine_finished(coarse,planning,1001)
  restarted=self.monitor();restarted.fine_publish=publish
  compiling=restarted.tick_fine(planned,1002)
  ready=self.fine_finished(restarted,compiling,1003)
  dispatcher=self.monitor();dispatcher.fine_publish=publish
  delivered=dispatcher.tick_fine(ready,1004)
  self.assertEqual(dispatcher.tick_fine(ready,1005),delivered)
  self.assertEqual(delivered['state'],'FINE_COARSE_BOOK_DELIVERED')
  self.assertEqual(delivered['question'],'3'*64)
  self.assertEqual(len(sends),1)

 def test_ready_development_book_publishes_before_starting_another_coarse_child(self):
  work=self.fine_fixture()/'fine-books'
  H.atomic(work.parent/'handoff.json',{'current':[]})
  coarse=self.monitor();coarse.development_fine=True
  question,receipt='3'*64,'c'*64
  directory=coarse.fine_directory(work,question,receipt,development=True)
  directory.mkdir(parents=True)
  packet=H.wire(dict(question_id=question,coarse_original_receipt=receipt,
                     selection_scope='DEVELOPMENT_FINE_ONLY'))
  (directory/'PACKET.json').write_bytes(packet)
  exported=dict(question=question,receipt_sha256=receipt,block_id='4'*64,
                packet_sha256=H.sha(packet),selection_scope='DEVELOPMENT_FINE_ONLY')
  ready=dict(state='FINE_BOOK_READY',question=question,exported=exported)
  pit=H.PublicPIT.__new__(H.PublicPIT)
  pit.state={'pit_archive':dict(fine_delivery=ready,coarse_blocks={'status':'RAN'},next_at=2000)}
  pit.policy={'interval_seconds':120}
  pit.persist=lambda state:None
  pit.coarse=coarse;pit.child=None;pit.weekly={}
  pit.venue_quote_targets=pit.venue_targets=()
  pit.screen_completed_day=lambda prior,now:None
  events=[]
  def publish(folder,receipt):
   self.assertIsNone(coarse.child)
   self.assertEqual((folder,receipt),(directory,exported))
   events.append('publish')
   return dict(state='FINE_COARSE_BOOK_DELIVERED',packet_sha256=exported['packet_sha256'])
  def start(prior,now):
   if coarse.child is not None:
    events.append('poll')
    return None
   events.append('coarse')
   coarse.child=object()
   return dict(status='RUNNING')
  coarse.fine_publish=publish
  with patch.object(H.time,'time',return_value=1000),patch.object(coarse,'tick',side_effect=start):
   original=coarse.child=object()
   pit.save(coarse_blocks={'status':'RUNNING'})
   pit.tick()
   self.assertIs(coarse.child,original)
   self.assertEqual(events,['poll'])
   self.assertEqual(pit.state['pit_archive']['fine_delivery'],ready)
   coarse.child=None
   pit.save(coarse_blocks={'status':'RAN'})
   events.clear()
   pit.tick()
  self.assertEqual(events,['publish','coarse'])
  self.assertEqual(pit.state['pit_archive']['coarse_blocks']['status'],'RUNNING')
  self.assertEqual(pit.state['pit_archive']['fine_delivery']['state'],'FINE_COARSE_BOOK_DELIVERED')

 def test_delivery_marker_survives_host_save_failure_and_turn_advances_once(self):
  work=self.fine_fixture()/'fine-books'
  H.atomic(work.parent/'handoff.json',{'current':[]})
  coarse=self.monitor();coarse.development_fine=True
  question,receipt='3'*64,'c'*64
  directory=coarse.fine_directory(work,question,receipt,development=True);directory.mkdir(parents=True)
  packet=H.wire(dict(question_id=question,coarse_original_receipt=receipt,selection_scope='DEVELOPMENT_FINE_ONLY'))
  (directory/'PACKET.json').write_bytes(packet)
  exported=dict(question=question,receipt_sha256=receipt,block_id='4'*64,packet_sha256=H.sha(packet),selection_scope='DEVELOPMENT_FINE_ONLY')
  ready=dict(state='FINE_BOOK_READY',question=question,exported=exported);sent=[]
  def publish(folder,book):
   sent.append(book['packet_sha256'])
   return dict(state='FINE_COARSE_BOOK_DELIVERED',packet_sha256=book['packet_sha256'],receipt_sha256=receipt)
  coarse.fine_publish=publish
  pit=H.PublicPIT.__new__(H.PublicPIT);pit.coarse=coarse;pit.policy={'interval_seconds':60}
  pit.state={'pit_archive':{'fine_delivery':ready,'shared_fine_delivery_turn':0}}
  pit.settled_exit_hints=lambda now:()
  def fail(**kwargs):raise OSError('isolated_host_save_failure')
  pit.save=fail
  with self.assertRaisesRegex(OSError,'isolated_host_save_failure'):
   pit.tick_fine_delivery(1000,coarse=coarse,state_key='fine_delivery',delivery_next=1)
  saved=[];pit.save=lambda **kwargs:saved.append(kwargs)
  pit.tick_fine_delivery(1001,coarse=coarse,state_key='fine_delivery',delivery_next=1)
  self.assertEqual(len(sent),1)
  self.assertEqual(len(saved),1)
  self.assertEqual(saved[0]['fine_delivery']['state'],'FINE_COARSE_BOOK_DELIVERED')
  self.assertEqual(saved[0]['shared_fine_delivery_turn'],1)

 def test_development_ready_rechecks_by_and_keeps_its_legacy_export_available(self):
  work=self.fine_fixture()
  coarse=self.monitor()
  coarse.development_fine=True
  sent=[]
  coarse.fine_publish=lambda folder,exported:sent.append(folder)
  question,receipt='2'*64,'b'*64
  H.atomic(work/'handoff.json',{'current':[dict(question_id=question,receipt_sha256=receipt,expr='y',p=.02)]})
  future=coarse.fine_directory(work/'fine-books',question,receipt,development=True)
  future.mkdir(parents=True)
  body=dict(question_id=question,coarse_original_receipt=receipt,selection_scope='DEVELOPMENT_FINE_ONLY')
  raw=H.wire(body)
  (future/'PACKET.json').write_bytes(raw)
  exported=dict(question=question,receipt_sha256=receipt,block_id='4'*64,
                packet_sha256=H.sha(raw),selection_scope='DEVELOPMENT_FINE_ONLY')
  ready=dict(state='FINE_BOOK_READY',question=question,exported=exported)
  promoted=coarse.tick_fine(ready,1000)
  self.assertEqual(promoted['state'],'FINE_DEVELOPMENT_PROMOTED_TO_BY')
  self.assertEqual(sent,[])
  (work/'fine-books'/(question+'.development.json')).write_bytes(H.wire(
      dict(question=question,state='FINE_COARSE_BOOK_DELIVERED')))
  compiling=coarse.tick_fine(promoted,1001)
  self.assertEqual(compiling,dict(state='FINE_EXPORT_RUNNING',question=question))
  by_ready=self.fine_finished(coarse,compiling,1002)
  self.assertNotIn('selection_scope',by_ready['exported'])

 def test_fine_directory_fits_long_mac_archive_and_reuses_legacy_bytes(self):
  work=self.fine_fixture()/'fine-books'
  work.mkdir()
  question,receipt='2'*64,'b'*64
  legacy=work/(question+'-'+receipt)
  legacy.mkdir()
  self.assertEqual(H.CoarseBlocks.fine_directory(work,question,receipt),legacy)
  with patch.object(Path,'lstat',side_effect=OSError(errno.ENAMETOOLONG,'long path')):
   compact=H.CoarseBlocks.fine_directory(work,question,receipt)
   self.assertEqual(compact,work/H.sha((question+receipt).encode()))
   self.assertNotEqual(compact,H.CoarseBlocks.fine_directory(work,question,'c'*64))
   self.assertLess(896+len(compact.name+'/futures/1000PEPE_USDT_USDT-8h-funding_rate.json'),1024)

 def test_native_completion_once_advances_fine_retry_but_receiver_still_decides(self):
  work=self.fine_fixture()
  H.atomic(work/'handoff.json',{'current':[
    {'question_id':'2'*64,'receipt_sha256':'b'*64,'expr':'y','p':.02},
  ]})
  coarse=self.monitor()
  sent=[]
  def publish(folder,exported):
   sent.append(exported['packet_sha256'])
   if len(sent)<3:return dict(state='WAIT_EXISTING_FINE_CAMPAIGN')
   return dict(state='FINE_COARSE_BOOK_DELIVERED',packet_sha256='4'*64,receipt_sha256='b'*64)
  coarse.fine_publish=publish
  ready=self.fine_finished(coarse,coarse.tick_fine({},1000),1001)
  waiting=coarse.tick_fine(ready,1002,('1'*64,))
  self.assertIsNone(coarse.tick_fine(waiting,1003,('1'*64,)))
  errored=dict(waiting,last_error='unexpected filesystem error')
  self.assertIsNone(coarse.tick_fine(errored,1003,('2'*64,)))
  self.assertEqual(len(sent),1)
  again=coarse.tick_fine(waiting,1004,('2'*64,))
  self.assertEqual(again['last_wait'],'WAIT_EXISTING_FINE_CAMPAIGN')
  self.assertIsNone(coarse.tick_fine(again,1005,('2'*64,)))
  done=coarse.tick_fine(again,1006,('3'*64,))
  self.assertEqual(done['state'],'FINE_COARSE_BOOK_DELIVERED')
  self.assertEqual(sent,['4'*64]*3)

 def test_fine_retry_hints_require_bound_published_exit_and_settlement_time(self):
  def slot(identity,stamp,phase='EXITED_PUBLISHED'):
   return dict(phase=phase,request_sha256=identity,completion=dict(request_sha256=identity,finished_at=stamp))
  state={'native_history':slot('1'*64,'1970-01-01T00:01:00Z'),
         'native_history_2':slot('2'*64,'1970-01-01T00:01:16.000000000Z'),
         'native_history_3':slot('3'*64,'1970-01-01T00:00:01Z','EXIT_PUBLISH_INTENT'),
         'native_history_4':dict(slot('4'*64,'1970-01-01T00:00:01Z'),request_sha256='5'*64),
         'native_paper':slot('6'*64,'1970-01-01T00:00:01Z')}
  pit=SimpleNamespace(state=state)
  self.assertEqual(H.PublicPIT.settled_exit_hints(pit,120),('1'*64,))
  self.assertEqual(H.PublicPIT.settled_exit_hints(pit,121),('1'*64,'2'*64))

 def test_terminal_of_both_fee_groups_can_wake_the_same_pending_book(self):
  work=self.fine_fixture()
  H.atomic(work/'handoff.json',{'current':[
    {'question_id':'2'*64,'receipt_sha256':'b'*64,'expr':'y','p':.02},
  ]})
  coarse=self.monitor()
  sent=[]
  def publish(folder,exported):
   sent.append(exported['packet_sha256'])
   if len(sent)<3:return dict(state='WAIT_EXISTING_FINE_CAMPAIGN')
   return dict(state='FINE_COARSE_BOOK_DELIVERED',packet_sha256='4'*64,receipt_sha256='b'*64)
  coarse.fine_publish=publish
  def slot(pin):
   return dict(phase='EXITED_PUBLISHED',request_sha256=pin,
               completion=dict(request_sha256=pin,finished_at='1970-01-01T00:15:00Z'),terminal_record_id=None)
  pit=SimpleNamespace(state={'native_history':slot('1'*64),'native_history_2':slot('2'*64)})
  hints=lambda now:H.PublicPIT.settled_exit_hints(pit,now)
  ready=self.fine_finished(coarse,coarse.tick_fine({},1000),1001)
  waiting=coarse.tick_fine(ready,1002,hints(1002))
  self.assertIsNone(coarse.tick_fine(waiting,1010,hints(1010)))
  pit.state['native_history']['terminal_record_id']='3'*64
  waiting=coarse.tick_fine(waiting,1011,hints(1011))
  self.assertEqual(waiting['last_wait'],'WAIT_EXISTING_FINE_CAMPAIGN')
  self.assertIsNone(coarse.tick_fine(waiting,1012,hints(1012)))
  pit.state['native_history_2']['terminal_record_id']='5'*64
  done=coarse.tick_fine(waiting,1013,hints(1013))
  self.assertEqual(done['state'],'FINE_COARSE_BOOK_DELIVERED')
  self.assertEqual(sent,['4'*64]*3)

 def test_fine_only_retries_proven_lock_contention_before_the_normal_interval(self):
  work=self.fine_fixture()
  H.atomic(work/'handoff.json',{'current':[
    {'question_id':'2'*64,'receipt_sha256':'b'*64,'expr':'y','p':.02},
  ]})
  coarse=self.monitor()
  replies=iter((dict(state='WAIT_FINE_PUBLICATION_CONTROL',retry_cause='LOCK_BUSY'),
                dict(state='WAIT_FINE_PUBLICATION_CONTROL'),
                dict(state='FINE_COARSE_BOOK_DELIVERED')))
  sent=[]
  def publish(folder,exported):
   sent.append(exported['packet_sha256'])
   return dict(next(replies),packet_sha256=exported['packet_sha256'],receipt_sha256='b'*64)
  coarse.fine_publish=publish
  ready=self.fine_finished(coarse,coarse.tick_fine({},1000),1001)
  busy=coarse.tick_fine(ready,1002)
  self.assertEqual(busy['next_at'],1062)
  self.assertIsNone(coarse.tick_fine(busy,1061,('1'*64,)))
  paused=coarse.tick_fine(busy,1062)
  self.assertEqual(paused['next_at'],1062+coarse.interval)
  self.assertIsNone(coarse.tick_fine(paused,1063,('2'*64,)))
  done=coarse.tick_fine(paused,paused['next_at'])
  self.assertEqual(done['state'],'FINE_COARSE_BOOK_DELIVERED')
  self.assertEqual(sent,['4'*64]*3)

 def test_grammar_requires_the_pinned_module_and_forwards_one_explicit_page(self):
  config=self.bundle/'COARSE.json'
  spec=json.loads(config.read_bytes())
  spec['generators']=['grammar:volume_price:0','grammar:volume_price:1..2999']
  config.write_bytes(H.wire(spec))
  self.policy['files']['COARSE.json']=H.sha(config.read_bytes())
  with self.assertRaisesRegex(ValueError,'coarse_grammar_source_unpinned'):
   self.monitor().arguments()
  source=self.bundle/'tools/alpha_grammar.py'
  source.write_bytes(b'# fixed grammar source')
  self.policy['files']['tools/alpha_grammar.py']=H.sha(source.read_bytes())
  args,_=self.monitor().arguments()
  self.assertEqual(args[args.index('--generators')+1:args.index('--pool')],spec['generators'])
  self.assertEqual(args[args.index('--max-blocks')+1],'1')
  source.write_bytes(b'# replaced')
  with self.assertRaisesRegex(ValueError,'coarse_bundle_changed'):
   self.monitor().arguments()

 def start(self,monitor,prior,now):
  self.assertIsNone(monitor.tick(prior,now))
  started=json.loads((self.home/'HOST.json').read_bytes())
  self.assertEqual(started,monitor.started)
  self.assertEqual(started['status'],'RUNNING')
  return started

 def finish(self,monitor,now):
  monitor.child.wait(timeout=5)
  return monitor.tick(monitor.started,now)

 def test_child_uses_opened_manifest_and_restart_observes_original_identity(self):
  coarse=self.monitor()
  with patch.dict(os.environ,QF_PRIVATE_TEST_VALUE='test-sentinel'):
   started=self.start(coarse,{},1000)
  def ensure_finished():
   (self.bundle/'finish').touch()
   if coarse.child is not None:self.finish(coarse,1401)
  self.addCleanup(ensure_finished)
  until=H.time.monotonic()+5
  while not (self.bundle/'ready').exists():
   if coarse.child.poll() is not None:self.fail(coarse.tick(started,1001))
   self.assertLess(H.time.monotonic(),until);H.time.sleep(.02)
  self.assertIsNone(coarse.tick(started,1005))
  # Publish a new acquisition manifest after the child is running.
  changed=self.archive/'fresh';changed.write_bytes(b'{"input":2}');os.replace(changed,self.manifest)
  reattached=self.monitor()
  observed=reattached.tick(started,1121)
  self.assertEqual((observed['status'],observed['observation'],observed['pid']),('RUNNING','PRESENT',started['pid']))
  self.assertTrue(observed['over_budget'])
  self.assertIsNone(reattached.child)
  (self.bundle/'finish').touch()
  result=self.finish(coarse,1123)
  restarted=self.monitor()
  reconciled=restarted.tick(observed,1124)
  self.assertEqual((reconciled['status'],reconciled['pid']),('RECONCILE_ORIGINAL',started['pid']))
  self.assertTrue(result['exhausted'])
  journal=Path(result['journal'])
  self.assertEqual(journal.read_text(),'{"input": 1}\n')
  next_runner=self.monitor()
  self.start(next_runner,result,1244)
  result=self.finish(next_runner,1245)
  self.assertEqual(journal.read_text(),'{"input": 1}\n{"input": 2}\n')
  self.assertIsNone(self.monitor().tick(result,1400))

 def test_pause_between_ready_blocks_leaves_the_next_unclaimed(self):
  self.manifest.write_bytes(b'{"input":1,"remaining":1}')
  coarse=self.monitor()
  self.start(coarse,{},1000)
  self.permitted=False
  (self.bundle/'finish').touch()
  first=self.finish(coarse,1001)
  self.assertEqual((first['status'],first['remaining'],first['next_at']),('RAN',1,1001))
  paused=coarse.tick(first,1002)
  self.assertEqual(paused['status'],'WAIT_CONTROL')
  self.assertIsNone(coarse.child)
  journal=Path(first['journal'])
  self.assertEqual(len(journal.read_text().splitlines()),1)
  self.permitted=True
  self.manifest.write_bytes(b'{"input":2}')
  self.start(coarse,paused,1123)
  self.assertTrue(self.finish(coarse,1124)['exhausted'])
  self.assertEqual(len(journal.read_text().splitlines()),2)

 def test_bounded_frontier_continues_when_no_next_page_is_materialized(self):
  self.manifest.write_bytes(b'{"supply":{"unopened_pages_remain":true,"frontier_advanced":true}}')
  coarse=self.monitor()
  self.start(coarse,{},1000)
  (self.bundle/'finish').touch()
  result=self.finish(coarse,1001)
  self.assertEqual((result['remaining'],result['exhausted'],result['next_at']),(0,False,1001))
  self.assertTrue(result['grammar_supply']['unopened_pages_remain'])
  self.permitted=False
  self.assertEqual(coarse.tick(result,1002)['status'],'WAIT_CONTROL')

 def test_failed_state_write_releases_no_research_work(self):
  def fail_record(started):
   # Linux shows an empty /proc/<pid>/cmdline for a moment after exec, which
   # reads as EXITED; wait for the child's own argv rather than race it.
   until=time.monotonic()+5
   while H.CoarseBlocks.observe_child(started)!='PRESENT' and time.monotonic()<until:time.sleep(.01)
   self.assertEqual(H.CoarseBlocks.observe_child(started),'PRESENT')
   raise OSError('state write failed')
  coarse=self.monitor(fail_record)
  with self.assertRaisesRegex(OSError,'state write failed'):
   coarse.tick({},1000)
  self.assertEqual(self.finish(coarse,1001)['status'],'START_NOT_RELEASED')
  self.assertFalse((self.bundle/'ready').exists())
  self.assertFalse(coarse.state_root.exists())
  self.assertFalse((self.home/'HOST.json').exists())

 def test_pause_during_docker_reads_is_checked_again_before_spawn(self):
  coarse=self.monitor()
  def read_config(*_):
   self.permitted=False
   return self.config
  self.active.side_effect=read_config
  self.assertEqual(coarse.tick({},1000)['status'],'WAIT_CONTROL')
  self.assertIsNone(coarse.child)

 def test_partial_quarters_requires_a_pinned_single_window(self):
  path=self.bundle/'COARSE.json'
  spec=json.loads(path.read_bytes())

  def args(**changes):
   raw=H.wire(dict(spec,**changes))
   path.write_bytes(raw)
   self.policy['files'][path.name]=H.sha(raw)
   return self.monitor().arguments()[0]

  self.assertNotIn('--partial-quarters',args())
  self.assertNotIn('--partial-quarters',args(partial_quarters=False))
  short=args(end='2026-03-01',partial_quarters=True)
  self.assertIn('--partial-quarters',short)
  self.assertEqual(short[short.index('--start')+1],'2026-01-01T00:00:00Z')
  self.assertEqual(short[short.index('--end')+1],'2026-03-01T00:00:00Z')
  self.assertIn('--partial-quarters',args(partial_quarters=True))
  with self.assertRaisesRegex(ValueError,'coarse_partial_quarter_window'):
   args(end='2026-04-02',partial_quarters=True)
  with self.assertRaisesRegex(ValueError,'coarse_run_policy'):
   args(partial_quarters=1)
  args()
  path.write_bytes(H.wire(dict(spec,partial_quarters=True)))
  with self.assertRaisesRegex(ValueError,'coarse_bundle_changed:COARSE.json'):
   self.monitor().arguments()

 def test_pinned_coarse_source_keeps_verified_config_and_existing_journal(self):
  self.policy.pop('research_volume')
  self.policy['research_config_source']='PINNED_BUNDLE'
  coarse=self.monitor()
  coarse.state_root.mkdir()
  journal=coarse.state_root/'blocks.jsonl'
  journal.write_text('{"prior": true}\n')
  self.permitted=False
  self.assertEqual(coarse.tick({},1000)['status'],'WAIT_CONTROL')
  self.permitted=True
  started=self.start(coarse,{},1001)
  self.assertEqual(started['active_research_config_sha256'],H.sha(self.config))
  self.assertEqual(started['research_config_source'],'PINNED_BUNDLE')
  until=H.time.monotonic()+5
  while not (self.bundle/'ready').exists():
   if coarse.child.poll() is not None:self.fail(coarse.tick(started,1002))
   self.assertLess(H.time.monotonic(),until);H.time.sleep(.02)
  (self.bundle/'config/node_research.json').write_bytes(b'{}')
  (self.bundle/'finish').touch()
  self.assertEqual(self.finish(coarse,1003)['status'],'RAN')
  self.assertEqual([json.loads(line) for line in journal.read_text().splitlines()],
                   [{'prior':True},{'input':1,'research_config':self.config.decode()}])
  with self.assertRaisesRegex(ValueError,'coarse_bundle_changed:config/node_research.json'):
   coarse.tick({},1004)
  self.active.assert_not_called()

 def test_pinned_coarse_source_rechecks_pin_before_evaluation(self):
  self.policy['research_config_source']='PINNED_BUNDLE'
  with self.assertRaisesRegex(ValueError,'coarse_host_policy'):self.monitor()
  self.policy.pop('research_volume')
  self.policy['research_config_source']='OTHER'
  with self.assertRaisesRegex(ValueError,'coarse_research_config_source'):self.monitor()
  self.policy['research_config_source']='PINNED_BUNDLE'
  def replace_config(started):
   H.atomic(self.home/'HOST.json',started)
   (self.bundle/'config/node_research.json').write_bytes(b'{}')
  coarse=self.monitor(record_started=replace_config)
  self.start(coarse,{},1000)
  result=self.finish(coarse,1001)
  self.assertEqual(result['status'],'FAILED')
  self.assertIn('coarse_research_configuration_changed',result['reason'])
  self.assertFalse(coarse.state_root.exists())
  self.active.assert_not_called()

 def test_pause_and_config_mismatch_do_not_start_child(self):
  coarse=self.monitor()
  self.permitted=False
  self.assertEqual(coarse.tick({},1000)['status'],'WAIT_CONTROL')
  self.active.assert_not_called()
  self.permitted=True
  self.active.return_value=None
  self.assertEqual(coarse.tick({},1001)['status'],'WAIT_RESEARCH_CONFIGURATION')
  self.active.return_value=b'{"training_interval":"20260101-20260601"}'
  self.assertEqual(coarse.tick({},1001)['status'],'WAIT_RESEARCH_CONFIGURATION')
  self.assertIsNone(coarse.child)
  self.active.return_value=self.config
  (self.bundle/'COARSE.json').write_bytes(b'{}')
  with self.assertRaisesRegex(ValueError,'coarse_bundle_changed'):
   coarse.tick({},1002)
  self.assertIsNone(coarse.child)


class PublicArchive(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.home=Path(tmp.name).resolve()
  self.root=self.home/'.local/state/quant-fabric/PIT';self.root.mkdir(parents=True)
  self.source=self.home/'pit_history.py'
  self.source.write_text("""import json, os, sys
from hashlib import sha256
from pathlib import Path
assert 'QF_PRIVATE_TEST_VALUE' not in os.environ
assert sys.argv[3:5] == ['collect', '--files'] and sys.argv[5] in ('1','2','5')
assert sys.argv[6:10] == ['--workers', '1', '--batches', '2']
receipt=Path(sys.argv[sys.argv.index('--host-receipt')+1])
attempt=sys.argv[sys.argv.index('--host-attempt')+1]
def publish(code,result=None):
    body={'attempt':attempt,'exit_code':code}
    if result is not None: body['result']=result
    receipt.parent.mkdir(parents=True,exist_ok=True)
    draft=receipt.with_suffix('.new')
    draft.write_text(json.dumps(body))
    os.replace(draft,receipt)
manifest=Path(sys.argv[2])/'manifest.json'
if (manifest.parent/'busy').exists():
    publish(75)
    sys.exit(75)
before=manifest.read_bytes()
value=json.loads(before)
limit=value.get('limit',4)
increment=min(2,limit-value['acquired'])
value['acquired']+=increment
path=manifest.with_suffix('.new')
path.write_text(json.dumps(value))
os.replace(path, manifest)
status = 'RETRYABLE_ERROR' if value.get('error') else 'ACQUIRED'
result={'batches':[{status:1}, {status:1}],
           'manifest_before_sha256':sha256(before).hexdigest(),
           'manifest_after_sha256':sha256(manifest.read_bytes()).hexdigest(),
           'tasks':{'ACQUIRED':value['acquired'],'PENDING':limit-value['acquired'],
                    'RETRYABLE_ERROR':int(bool(value.get('error')))}}
if '--closed-day' in sys.argv:
    day=sys.argv[sys.argv.index('--closed-day')+1]
    symbols=sys.argv[sys.argv.index('--closed-day-symbols')+1:sys.argv.index('--host-receipt')]
    gap=manifest.parent/'day-gaps.json'
    missing=json.loads(gap.read_bytes()).get(day,[]) if gap.exists() else []
    states={sym:{'state':'DEFERRED' if sym in missing or (manifest.parent/'day-delay').exists()
                 else 'ACQUIRED'} for sym in symbols}
    throttle=manifest.parent/'day-throttle'
    if throttle.exists():
        states={symbols[0]:{'state':'DEFERRED','http_status':429,
                           'retry_after_seconds':int(throttle.read_text())}}
    marker=manifest.parent/'extra-fails'
    if marker.exists():
        states['BNBUSDT']={'state':'DEFERRED','error':'TimedOut'}
        if marker.read_text()=='429':
            states['BNBUSDT'].update(http_status=429,retry_after_seconds=600)
    result['closed_day']={'day':day,'complete':all(v['state']=='ACQUIRED' for v in states.values()),
                          'symbols':states}
publish(0,result)
""")
  self.manifest=self.root/'manifest.json'
  self.manifest.write_text('{"acquired":0}')
  self.policy=dict(root=str(self.root),source_sha256=H.sha(self.source.read_bytes()),
                   files=1,workers=1,batches=2,interval_seconds=120)
  self.state={};self.saved=[];self.allowed=True;self.gate_reads=0
  self.now=1000

 def monitor(self):
  with patch.object(H.Path,'home',return_value=self.home),patch.object(H,'HERE',self.home):
   return H.PublicPIT(self.policy,self.state,lambda s:self.saved.append(json.loads(json.dumps(s))),
                      self.permitted)

 def permitted(self):
  self.gate_reads+=1
  return self.allowed

 def tick(self,job):
  with patch.object(H.time,'time',return_value=self.now),patch.dict(os.environ,{'QF_PRIVATE_TEST_VALUE':'fixture'}):
   job.tick()

 def finish(self,job,code=0):
  self.assertIsNotNone(job.child)
  self.assertEqual(job.child.wait(timeout=6),code)
  self.tick(job)

 def test_two_natural_jobs_preserve_original_handoff_and_ignore_terminal_repeat(self):
  first=self.monitor()
  self.tick(first);self.finish(first)
  initial=self.state['pit_archive']['last']
  self.now+=30
  resumed=self.monitor()
  self.tick(resumed)
  self.assertIsNone(resumed.child)
  self.now+=90
  self.tick(resumed);self.finish(resumed)
  active=self.state['pit_archive']
  self.assertEqual(active['phase'],'DRAINED')
  self.assertEqual(active['previous'],initial)
  self.assertEqual(active['last']['before'],initial['after'])
  self.assertTrue(active['last']['contiguous_with_previous'])
  self.assertEqual(active['last']['tasks'],{'ACQUIRED':4,'PENDING':0,'RETRYABLE_ERROR':0})
  updates=len(self.saved)
  self.now+=240
  self.tick(resumed)
  self.assertIsNone(resumed.child)
  self.assertEqual(len(self.saved),updates)

 def test_closed_day_advances_after_drained_restart_without_changing_archive(self):
  from datetime import datetime,timezone
  self.manifest.write_text('{"acquired":4}')
  self.policy['closed_day_feed']=dict(start_utc='2026-11-28',symbols=['ETHUSDT'])
  self.now=datetime(2026,11,29,13,tzinfo=timezone.utc).timestamp()
  delay=self.root/'day-delay';delay.touch()
  job=self.monitor();self.tick(job);self.finish(job)
  self.assertEqual(self.state['pit_archive']['closed_day']['day'],'2026-11-28')
  self.assertFalse(self.state['pit_archive']['closed_day']['complete'])
  self.assertEqual(self.state['pit_archive']['phase'],'WAIT_NEXT_AFTER_ERROR')
  delay.unlink();self.now+=120
  job=self.monitor();self.tick(job);self.finish(job)
  prior=self.state['pit_archive']['last']
  self.assertTrue(self.state['pit_archive']['closed_day']['complete'])
  self.assertEqual(self.state['pit_archive']['phase'],'DRAINED')
  self.now+=120;self.tick(job);self.assertIsNone(job.child)
  self.now=datetime(2026,11,30,0,0,3,tzinfo=timezone.utc).timestamp()
  job=self.monitor();self.tick(job);self.finish(job)
  self.assertEqual(self.state['pit_archive']['closed_day']['day'],'2026-11-29')
  self.assertEqual(self.state['pit_archive']['last']['after'],prior['after'])

 def test_panel_waits_for_complete_day_and_does_not_repeat_published_receipt(self):
  self.manifest.write_text('{"acquired":4}')
  self.policy['closed_day_feed']=dict(start_utc='2026-11-28',symbols=['ETHUSDT'])
  self.policy['closed_day_screen']={'config_volume':'fixture'}
  self.now=H.datetime(2026,11,29,13,tzinfo=H.timezone.utc).timestamp()
  delay=self.root/'day-delay';delay.touch()
  seen=[]
  def screen(daily, feed):
   seen.append(daily['day'])
   return dict(day=daily['day'],scope_sha256='scope',feed_sha256=H.sha(H.wire(feed)),
               status='WAIT_WARMUP',receipt='receipt')
  reader=SimpleNamespace(observe=screen,identity='scope')
  def monitor():
   with patch.object(H.Path,'home',return_value=self.home),patch.object(H,'HERE',self.home),patch.object(
           H,'ClosedDayPanel',return_value=reader):
    return H.PublicPIT(self.policy,self.state,lambda state:None,self.permitted,call=lambda _:None)
  job=monitor()
  self.tick(job);self.finish(job)
  self.tick(job);self.assertEqual(seen,[])
  delay.unlink();self.now+=120
  self.tick(job);self.finish(job)
  self.tick(job);self.assertEqual(seen,['2026-11-28'])
  self.tick(monitor());self.assertEqual(seen,['2026-11-28'])
  self.now=H.datetime(2026,11,30,0,0,3,tzinfo=H.timezone.utc).timestamp()
  self.tick(job);self.finish(job);self.tick(job)
  self.assertEqual(seen,['2026-11-28','2026-11-29'])

 def test_expanded_collection_preserves_screen_and_backfills_from_new_start(self):
  self.manifest.write_text('{"acquired":4}')
  self.policy['files']=5
  core=['BTCUSDT','DOGEUSDT','ETHUSDT','SOLUSDT']
  original=dict(start_utc='2026-11-28',symbols=core)
  self.policy['closed_day_feed']=original
  self.policy['closed_day_screen']={'config_volume':'fixture'}
  self.now=H.datetime(2026,11,30,12,tzinfo=H.timezone.utc).timestamp()
  seen=[]
  def observe(daily,feed):
   self.assertEqual(feed,original)
   self.assertEqual(set(daily['symbols']),set(core))
   self.assertTrue(daily['complete'])
   seen.append(daily['day'])
   return dict(day=daily['day'],scope_sha256='scope',feed_sha256=H.sha(H.wire(feed)),receipt='orig-'+daily['day'])
  def monitor():
   with patch.object(H.Path,'home',return_value=self.home),patch.object(H,'HERE',self.home),patch.object(
           H,'ClosedDayPanel',return_value=SimpleNamespace(identity='scope',observe=observe)):
    return H.PublicPIT(self.policy,self.state,lambda state:None,self.permitted,call=lambda _:None)
  job=monitor()
  for day in ['2026-11-28','2026-11-29']:
   self.tick(job);self.finish(job)
   self.now+=120
  self.tick(job)
  self.assertEqual(seen,['2026-11-28','2026-11-29'])
  prior=dict(self.state['pit_archive']['closed_day_screen'])
  self.policy['closed_day_feed']=dict(start_utc='2026-11-27',symbols=[*core,'BNBUSDT'])
  self.policy['closed_day_screen_feed']=original
  self.now=H.datetime(2026,12,1,1,tzinfo=H.timezone.utc).timestamp()
  gap=self.root/'day-gaps.json'
  gap.write_text(json.dumps({'2026-11-30':['ETHUSDT','BNBUSDT']}))
  job=monitor()
  for day in ['2026-11-27','2026-11-28','2026-11-29','2026-11-30']:
   self.tick(job);self.finish(job)
   self.assertEqual(self.state['pit_archive']['closed_day']['day'],day)
   self.assertEqual(set(self.state['pit_archive']['closed_day']['symbols']),set(core+['BNBUSDT']))
   self.assertEqual(prior,self.state['pit_archive']['closed_day_screen'])
   self.now+=120
  job=monitor()
  gap.write_text(json.dumps({'2026-11-30':['BNBUSDT']}))
  self.tick(job)
  self.assertEqual(seen,['2026-11-28','2026-11-29'])
  self.finish(job);self.now+=120;self.tick(job)
  self.assertEqual(seen,['2026-11-28','2026-11-29','2026-11-30'])
  self.assertEqual(self.state['pit_archive']['closed_day_cursor']['gaps'],['2026-11-30'])
  self.finish(job);gap.unlink();self.now+=120
  self.tick(job);self.finish(job)
  self.assertEqual(self.state['pit_archive']['closed_day_cursor']['gaps'],[])
  self.assertEqual(self.state['pit_archive']['closed_day_complete']['day'],'2026-11-30')
  self.tick(monitor());self.assertEqual(len(seen),3)

 def test_extra_only_throttle_or_unknown_allows_next_core_day_and_retries_exact_gap(self):
  self.manifest.write_text('{"acquired":4}')
  core=['BTCUSDT','DOGEUSDT','ETHUSDT','SOLUSDT']
  original=dict(start_utc='2026-11-28',symbols=core)
  self.policy.update(files=5,closed_day_feed=dict(start_utc='2026-11-28',symbols=[*core,'BNBUSDT']),
                     closed_day_screen_feed=original,closed_day_screen={'config_volume':'fixture'})
  seen=[]
  def observe(daily,feed):
   self.assertEqual(feed,original)
   self.assertEqual(set(daily['symbols']),set(core))
   seen.append(daily['day'])
   return dict(day=daily['day'],scope_sha256='scope',feed_sha256=H.sha(H.wire(feed)),receipt='r'+daily['day'])
  def monitor():
   with patch.object(H.Path,'home',return_value=self.home),patch.object(H,'HERE',self.home),patch.object(
           H,'ClosedDayPanel',return_value=SimpleNamespace(identity='scope',observe=observe)):
    return H.PublicPIT(self.policy,self.state,lambda state:None,self.permitted,call=lambda _:None)
  self.now=H.datetime(2026,11,29,23,59,59,tzinfo=H.timezone.utc).timestamp()
  marker=self.root/'extra-fails';marker.write_text('429')
  job=monitor();self.tick(job);self.finish(job);self.tick(job)
  self.assertEqual(seen,['2026-11-28'])
  self.assertEqual(self.state['pit_archive']['closed_day_cursor']['gaps'],['2026-11-28'])
  self.now+=599;job=monitor();self.tick(job);self.assertIsNone(job.child)
  self.now+=1;self.tick(job);self.finish(job);self.tick(job)
  self.assertEqual(seen,['2026-11-28','2026-11-29'])
  self.assertEqual(self.state['pit_archive']['closed_day_cursor']['gaps'],seen)
  marker.write_text('unknown transport')
  self.now=H.datetime(2026,12,1,0,0,1,tzinfo=H.timezone.utc).timestamp()
  self.tick(job);self.finish(job);self.tick(job)
  self.assertEqual(seen,['2026-11-28','2026-11-29','2026-11-30'])
  self.assertEqual(self.state['pit_archive']['closed_day_cursor']['gaps'],seen)
  marker.unlink()
  for expected in list(seen):
   self.now+=120;job=monitor();self.tick(job);self.finish(job)
   day=self.state['pit_archive']['closed_day']
   self.assertEqual(day['day'],expected)
   self.assertTrue(day['complete'])
  self.tick(job)
  self.assertEqual(self.state['pit_archive']['closed_day_cursor']['gaps'],[])
  self.assertEqual(seen,['2026-11-28','2026-11-29','2026-11-30'])

 def test_screen_configuration_wait_survives_midnight_gap_retries_and_restart(self):
  core=['BTCUSDT','DOGEUSDT','ETHUSDT','SOLUSDT']
  original=dict(start_utc='2026-11-28',symbols=core)
  def run(extra):
   self.state={};self.manifest.write_text('{"acquired":4}')
   self.policy.update(files=5,interval_seconds=900,closed_day_feed=original,closed_day_screen={})
   marker=self.root/'extra-fails'
   if extra:
    self.policy.update(closed_day_feed=dict(original,symbols=[*core,'BNBUSDT']),closed_day_screen_feed=original)
    marker.write_text('unknown')
   published=[];waiting=[]
   def observe(daily,feed):
    self.assertEqual(feed,original)
    day=daily['day']
    at=H.datetime.fromtimestamp(self.now,H.timezone.utc)
    row=dict(day=day,scope_sha256='scope',feed_sha256=H.sha(H.wire(feed)))
    if day=='2026-11-29' and at.day==30:
     waiting.append(day);return dict(row,status='WAIT_RESEARCH_CONFIGURATION')
    published.append(day);return dict(row,status='COMPLETE',receipt='verified-'+day)
   def monitor():
    with patch.object(H.Path,'home',return_value=self.home),patch.object(H,'HERE',self.home),patch.object(
            H,'ClosedDayPanel',return_value=SimpleNamespace(identity='scope',observe=observe)):
     return H.PublicPIT(self.policy,self.state,lambda state:None,self.permitted,call=lambda _:None)
   def cycle(at):
    self.now=H.datetime.fromisoformat(at+'+00:00').timestamp()
    job=monitor();self.tick(job)
    if job.child is not None:self.finish(job);self.tick(job)
   for time in ('2026-11-29T23:30','2026-11-30T23:30','2026-11-30T23:45','2026-12-01T00:00'):
    cycle(time)
   if extra:marker.unlink()
   for time in ('00:15','00:30','00:45','01:00'):cycle('2026-12-01T'+time)
   self.assertEqual(waiting,['2026-11-29']*2)
   self.assertEqual(self.state['pit_archive']['closed_day_cursor']['gaps'],[])
   return published
  reference=run(False)
  self.assertEqual(reference,['2026-11-28','2026-11-29','2026-11-30'])
  self.assertEqual(run(True),reference)

 def test_latest_collected_day_does_not_prove_intermediate_core_gap(self):
  core=['BTCUSDT','DOGEUSDT','ETHUSDT','SOLUSDT']
  self.policy.update(files=5,closed_day_feed=dict(start_utc='2026-11-28',symbols=[*core,'BNBUSDT']),
                     closed_day_screen_feed=dict(start_utc='2026-11-28',symbols=core),closed_day_screen={})
  published=[]
  def capture(daily,feed):
   day=daily['day'];published.append(day)
   return dict(day=day,scope_sha256='scope',feed_sha256=H.sha(H.wire(feed)),receipt='verified-'+day)
  with patch.object(H.Path,'home',return_value=self.home),patch.object(H,'HERE',self.home),patch.object(
          H,'ClosedDayPanel',return_value=SimpleNamespace(identity='scope',observe=capture)):
   job=H.PublicPIT(self.policy,self.state,lambda state:None,self.permitted,call=lambda _:None)
  self.manifest.write_text('{"acquired":4}')
  gaps=self.root/'day-gaps.json';gaps.write_text('{"2026-11-29":["ETHUSDT","BNBUSDT"]}')
  self.now=H.datetime(2026,12,1,1,tzinfo=H.timezone.utc).timestamp()
  for _ in range(5):
   self.tick(job);self.finish(job);job.screen_completed_day(self.state['pit_archive'],self.now)
   self.now+=120
  self.assertEqual(published,['2026-11-28','2026-11-30'])
  self.assertEqual(self.state['pit_archive']['closed_day_cursor']['gaps'],['2026-11-29'])
  gaps.unlink();self.tick(job);self.finish(job);self.tick(job)
  self.assertEqual(published,['2026-11-28','2026-11-30','2026-11-29'])
  latest=self.state['pit_archive']['closed_day_screen']
  self.assertEqual(latest['day'],'2026-11-30')
  self.assertEqual(latest['progress'],dict(through='2026-11-30',published_ahead=[],retry_at={}))
  self.assertEqual(self.state['pit_archive']['closed_day_cursor']['gaps'],[])

 def test_closed_day_local_gaps_allow_later_cohorts_and_recover_across_restart(self):
  self.manifest.write_text('{"acquired":4}')
  self.policy['files']=2
  self.policy['closed_day_feed']=dict(start_utc='2026-11-28',symbols=['ETHUSDT','SOLUSDT'])
  self.now=H.datetime(2026,11,29,23,tzinfo=H.timezone.utc).timestamp()
  gaps=self.root/'day-gaps.json'
  gaps.write_text('{"2026-11-28":["SOLUSDT"],"2026-11-29":["SOLUSDT"]}')
  job=self.monitor();self.tick(job);self.finish(job)
  self.assertEqual(self.state['pit_archive']['closed_day']['symbols']['ETHUSDT']['state'],'ACQUIRED')
  self.assertFalse(self.state['pit_archive']['closed_day']['complete'])

  self.now=H.datetime(2026,12,1,0,0,1,tzinfo=H.timezone.utc).timestamp()
  job=self.monitor()
  attempted=[]
  for _ in range(4):
   self.tick(job);self.finish(job)
   attempted.append(self.state['pit_archive']['closed_day']['day'])
   self.now+=120
  self.assertEqual(attempted,['2026-11-28','2026-11-29','2026-11-28','2026-11-30'])
  self.assertEqual(self.state['pit_archive']['closed_day_complete']['day'],'2026-11-30')

  gaps.unlink()
  job=self.monitor()
  for day in ('2026-11-29','2026-11-28'):
   self.tick(job);self.finish(job)
   self.assertEqual(self.state['pit_archive']['closed_day']['day'],day)
   self.assertTrue(self.state['pit_archive']['closed_day']['complete'])
   self.assertEqual(self.state['pit_archive']['closed_day_complete']['day'],'2026-11-30')
   self.now+=120
  self.tick(job);self.assertIsNone(job.child)

 def test_closed_day_venue_throttle_respects_retry_after_before_advancing(self):
  self.manifest.write_text('{"acquired":4}')
  self.policy['files']=2
  self.policy['closed_day_feed']=dict(start_utc='2026-11-28',symbols=['ETHUSDT','SOLUSDT'])
  self.now=H.datetime(2026,12,1,0,0,1,tzinfo=H.timezone.utc).timestamp()
  throttle=self.root/'day-throttle';throttle.write_text('600')
  job=self.monitor()
  self.tick(job);self.finish(job)
  self.assertEqual(self.state['pit_archive']['next_at'],self.now+600)
  throttle.unlink();self.now+=599
  job=self.monitor();self.tick(job);self.assertIsNone(job.child)
  self.now+=1;self.tick(job);self.finish(job)
  self.assertEqual(self.state['pit_archive']['closed_day']['day'],'2026-11-28')
  self.assertTrue(self.state['pit_archive']['closed_day']['complete'])

 def test_unavailable_panel_does_not_hold_collector_and_is_rate_limited(self):
  self.manifest.write_text('{"acquired":4}')
  self.policy['closed_day_feed']=dict(start_utc='2026-11-28',symbols=['ETHUSDT'])
  self.now=H.datetime(2026,11,29,13,tzinfo=H.timezone.utc).timestamp()
  job=self.monitor()
  calls=[]
  def reject(*_):
   calls.append(self.now)
   raise ValueError('pit_panel_bundle_changed')
  job.screen=SimpleNamespace(identity='scope',observe=reject)
  self.tick(job);self.finish(job);self.tick(job)
  self.assertEqual(self.state['pit_archive']['closed_day_screen']['status'],'SCREEN_UNAVAILABLE')
  for _ in range(20):self.tick(job)
  self.assertEqual(len(calls),1)
  self.now=H.datetime(2026,11,30,0,0,3,tzinfo=H.timezone.utc).timestamp()
  self.tick(job);self.finish(job)
  self.assertEqual(self.state['pit_archive']['closed_day']['day'],'2026-11-29')

 def test_pause_and_busy_lock_back_off_without_repeated_reads_of_control(self):
  self.manifest.write_text('{"acquired":0,"error":true}')
  job=self.monitor()
  self.allowed=False
  self.tick(job)
  self.assertEqual(self.state['pit_archive']['phase'],'WAIT_CONTROL')
  self.allowed=True;self.now+=120
  gate_reads=self.gate_reads
  with (self.root/'.acquire.lock').open('a') as held:
   H.fcntl.flock(held.fileno(),H.fcntl.LOCK_EX)
   for _ in range(10):self.tick(job)
   self.assertIsNone(job.child)
  self.assertEqual(self.gate_reads,gate_reads)
  self.assertEqual(self.state['pit_archive']['phase'],'WAIT_LOCK')
  self.now+=120
  self.tick(job);self.finish(job)
  self.assertEqual(self.state['pit_archive']['phase'],'WAIT_NEXT_AFTER_ERROR')
  self.now+=120
  self.tick(job);self.finish(job)
  self.assertEqual(self.state['pit_archive']['phase'],'DRAINED_WITH_RETRYABLE')

 def test_child_busy_is_retryable_without_manifest_change(self):
  job=self.monitor()
  busy=self.root/'busy';busy.touch()
  before=self.manifest.read_bytes()
  self.tick(job);self.finish(job,75)
  self.assertEqual(self.state['pit_archive']['phase'],'WAIT_LOCK')
  self.assertEqual(self.manifest.read_bytes(),before)
  busy.unlink();self.now+=120
  self.tick(job);self.finish(job)
  self.assertEqual(self.state['pit_archive']['phase'],'WAIT_NEXT')

 def test_foreign_manifest_after_exit_neither_counts_nor_blocks_future_work(self):
  job=self.monitor()
  self.tick(job);self.finish(job)
  self.now+=120
  self.tick(job)
  self.assertEqual(job.child.wait(timeout=6),0)
  exact=H.sha(self.manifest.read_bytes())
  self.manifest.write_text('{"acquired":4,"limit":6}')
  self.tick(job)
  active=self.state['pit_archive']
  self.assertEqual(active['last']['after']['sha256'],exact)
  self.assertTrue(active['last']['after_observed_differs'])
  self.assertIsNone(active['blocked_on'])
  self.now+=120
  self.tick(job);self.finish(job)
  self.assertFalse(self.state['pit_archive']['last']['contiguous_with_previous'])
  self.assertEqual(json.loads(self.manifest.read_bytes())['acquired'],6)

 def test_restart_without_the_original_receipt_cannot_launch_a_new_attempt(self):
  job=self.monitor()
  self.tick(job);self.finish(job)
  self.state['pit_archive'].update(phase='STARTING',attempt='e'*64,next_at=self.now+120)
  resumed=self.monitor()
  self.tick(resumed)
  self.assertIsNone(resumed.child)
  self.assertEqual(self.state['pit_archive']['phase'],'UNKNOWN_ORPHANED')
  self.now+=240
  self.tick(resumed)
  self.assertIsNone(resumed.child)

 def test_definite_spawn_rejection_can_recover_after_the_original_backoff(self):
  before=self.manifest.read_bytes()
  job=self.monitor()
  with patch.object(H.sys,'executable',str(self.home/'unavailable-python')):
   self.tick(job)
  failed=self.state['pit_archive']
  self.assertEqual(failed['phase'],'WAIT_SPAWN')
  self.assertEqual(failed['spawn_failure']['errno'],errno.ENOENT)
  self.assertEqual(failed['spawn_failure']['attempt'],failed['attempt'])
  self.assertEqual(failed['next_at'],self.now+120)
  self.assertIsNone(job.child)
  self.assertFalse(job.receipt.exists())
  self.assertEqual(self.manifest.read_bytes(),before)
  resumed=self.monitor()
  self.now+=119
  self.tick(resumed)
  self.assertIsNone(resumed.child)
  self.now+=1
  self.tick(resumed);self.finish(resumed)
  self.assertEqual(self.state['pit_archive']['phase'],'WAIT_NEXT')
  self.assertNotEqual(self.state['pit_archive']['last']['attempt'],failed['attempt'])
  self.assertEqual(self.state['pit_archive']['last']['tasks']['ACQUIRED'],2)

 def test_unclassified_spawn_error_preserves_unresolved_intent(self):
  job=self.monitor()
  with patch.object(H.subprocess,'Popen',side_effect=OSError(errno.EIO,'unknown',sys.executable)):
   with self.assertRaises(OSError):self.tick(job)
  original=self.state['pit_archive']['attempt']
  self.now+=240
  resumed=self.monitor()
  self.tick(resumed)
  self.assertIsNone(resumed.child)
  self.assertEqual(self.state['pit_archive']['phase'],'UNKNOWN_ORPHANED')
  self.assertEqual(self.state['pit_archive']['attempt'],original)

 def test_restart_recovers_failure_before_launching_again_and_observes_new_backoff(self):
  self.manifest.write_text('{"acquired":0,"error":true}')
  first=self.monitor()
  self.tick(first)
  start=self.state['pit_archive']['attempt']
  self.assertEqual(first.child.wait(timeout=6),0)
  first.child.communicate()
  self.assertEqual(self.state['pit_archive']['phase'],'STARTING')
  self.now+=120
  resumed=self.monitor()
  self.tick(resumed)
  active=self.state['pit_archive']
  self.assertEqual(active['phase'],'WAIT_NEXT_AFTER_ERROR')
  self.assertEqual(active['last']['attempt'],start)
  self.assertIsNone(resumed.child)
  self.assertEqual(active['next_at'],self.now+120)
  self.tick(resumed)
  self.assertIsNone(resumed.child)

 def test_signer_control_archive_is_exact_and_invalid_input_fails_closed(self):
  raw=b'{"schema_version":1,"pause_new":false,"pause_upload":false}'
  def snap(body,name='research_control.json',kind=tarfile.REGTYPE,extra=False):
   out=io.BytesIO()
   with tarfile.open(fileobj=out,mode='w')as archive:
    member=tarfile.TarInfo(name);member.type=kind
    if kind==tarfile.REGTYPE:member.size=len(body)
    archive.addfile(member,io.BytesIO(body))
    if extra:archive.addfile(tarfile.TarInfo('unrelated'))
   return subprocess.CompletedProcess([],0,out.getvalue(),b'')
  self.assertTrue(H.pit_control_allows_read(snap(raw)))
  for result in (snap(raw,kind=tarfile.SYMTYPE),snap(raw,name='../research_control.json'),
                 snap(raw,extra=True),snap(raw.replace(b'false',b'true',1)),snap(b'{}'),snap(b'['*2000),
                 subprocess.CompletedProcess([],1,b'',b'not found')):
   self.assertFalse(H.pit_control_allows_read(result))

 def test_source_mutation_is_refused_before_spawn(self):
  job=self.monitor()
  self.source.write_text('raise AssertionError("changed bytes")')
  with self.assertRaisesRegex(ValueError,'pit_host_source_changed'):
   self.tick(job)
  self.assertIsNone(job.child)
  self.assertEqual(self.saved,[])

class Recovery(unittest.TestCase):
 def test_ft11_host_validates_its_actual_manifest_and_independent_read_only_paper_volume(self):
  _,c,value=self.fixture()
  image=H.FT11_IMAGE;ref='freqtradeorg/freqtrade@'+image
  c.update(research_only=False,guest_env={'QF_NATIVE_ENGINE_IMAGE':ref})
  value['Image']=image;value['Config']['Image']=ref
  published=dict(Id=image,Descriptor={'digest':image},Architecture='arm64',Os='linux',RepoDigests=[ref])
  reply=lambda rows:subprocess.CompletedProcess([],0,H.wire(rows),b'')
  mount=dict(Destination='/paper-trials',Name='isolated-trials',Type='volume',RW=False)
  descriptor=dict(Target='/paper-trials',Type='volume',Source='isolated-trials',ReadOnly=True)
  value['Mounts'].append(mount);value['HostConfig']['Mounts'].append(descriptor)
  with patch.object(H,'IMAGE',image):
   H.fixed_engine(c)
   with patch.object(H,'strict_json',wraps=H.strict_json) as parse:
    H.check_container_engine(c,value,lambda *a,**k:reply([published]))
    parse.assert_called_once()
   for wrong in (dict(published,Architecture='amd64'),dict(published,RepoDigests=[]),
                 dict(published,Descriptor={'digest':'sha256:'+'f'*64})):
    with self.subTest(image=wrong),self.assertRaisesRegex(ValueError,'fixed_ft11_official_arm64_manifest'):
     H.check_container_engine(c,value,lambda *a,**k:reply([wrong]))
   self.assertEqual(H.ft11_paper_volume(c,value),'isolated-trials')
   for key,wrong in (('RW',True),('Name','inert-source'),('Type','bind')):
    with self.subTest(field=key),patch.dict(mount,{key:wrong}),self.assertRaisesRegex(ValueError,'fixed_ft11_paper_mount'):
     H.ft11_paper_volume(c,value)
   with patch.dict(descriptor,VolumeOptions={'Subpath':'old'}),self.assertRaisesRegex(ValueError,'fixed_ft11_paper_mount'):
    H.ft11_paper_volume(c,value)
   self.assertIsNone(H.ft11_paper_volume(dict(c,research_only=True),{}))
  with self.assertRaisesRegex(ValueError,'fixed_guest_engine_profile'):H.fixed_engine(c)
  H.fixed_engine(dict(c,guest_env={}))

 def test_ft11_host_does_not_start_without_matching_paper_custody(self):
  root,c,value=self.fixture()
  image=H.FT11_IMAGE;ref='freqtradeorg/freqtrade@'+image
  c.update(research_only=False,host_key_path=str(root/'unread-test-key'),
   native_paper={'policy_sha256':'a'*64,'policy_volume':'inert-policy'},
   forward_prepare={'filename':'forward_prepare.json','bytes':121,'sha256':'b'*64})
  c['guest_env'].update(QF_NATIVE_ENGINE_IMAGE=ref,QF_NATIVE_SOURCE_TAG='r55-mini-inert',
   QF_NATIVE_SOURCE_COMMIT='c'*40,QF_NODE_SOURCE_MANIFEST_SHA256='d'*64,QF_NATIVE_TEST_RESIDENT='1')
  c['mount_contract']['/paper-trials']=['inert-trials',False];c['mount_subpaths']['/paper-trials']=''
  value['Image']=image;value['Config'].update(Image=ref,Env=[k+'='+v for k,v in c['guest_env'].items()])
  value['Mounts'].append(dict(Destination='/paper-trials',Name='inert-trials',Type='volume',RW=False))
  value['HostConfig']['Mounts'].append(dict(Target='/paper-trials',Type='volume',Source='inert-trials',ReadOnly=True))
  value['State'].update(Running=False,Status='created')
  published=dict(Id=image,Descriptor={'digest':image},Architecture='arm64',Os='linux',RepoDigests=[ref])
  def call(argv,**kwargs):
   if argv[3]=='info':stdout=b'29.0\n'
   elif argv[3]=='inspect':stdout=H.wire([value])
   elif argv[3]=='image':stdout=H.wire([published])
   elif argv[3]=='volume':stdout=b'inert-policy\n'
   elif argv[3]=='run':
    self.assertEqual(argv[argv.index('--network')+1],'none')
    self.assertIn('type=volume,src=inert-source,dst=/qf/runtime,readonly,volume-subpath=runtime',argv)
    self.assertIn('type=volume,src=inert-policy,dst=/qf/paper-policy,readonly',argv)
    self.assertIn('node_runtime_v1.native_signer_profile(runtime,forward=forward)',argv[-1])
    compile(argv[-1],'<keyless-public-probe>','exec')
    stdout=b'FIXED_PUBLIC_CONFIG_VERIFIED\n'
   else:self.fail(repr(argv))
   return subprocess.CompletedProcess(argv,0,stdout,b'')
  real_open=os.open
  def no_key(path,*args,**kwargs):
   if Path(path)==Path(c['host_key_path']):self.fail('read key before paper preflight')
   return real_open(path,*args,**kwargs)
  with (patch.object(H,'IMAGE',image),patch.object(H,'HERE',root),patch.object(H,'cfg',return_value=c),
        patch.object(H.subprocess,'run',side_effect=call),patch.object(H.subprocess,'Popen') as start,
        patch.object(H,'paper_monitor',return_value=SimpleNamespace(paper_trials='legacy-papers')),
        patch.object(H.os,'open',side_effect=no_key)):
   self.assertEqual(H.run('inert-config-pin'),0)
  start.assert_not_called()
  self.assertEqual(json.loads((root/'runtime-state/HOST_STATE.json').read_bytes())['reason'],
                   'fixed_ft11_paper_monitor_unavailable')

 def test_research_only_host_never_opens_or_feeds_a_key(self):
  root,c,v=self.fixture();c['research_only']=True
  c['host_key_path']=str(root/'must-not-read-private-key')
  v['Config']['Cmd']=list(H.NODE_ARGV)
  v['Config']['Cmd'][v['Config']['Cmd'].index('--inside-native-resident')]='--inside-native-research'
  v['State'].update(Running=False,Status='created',ExitCode=0)
  inspections=[]
  def call(argv,**kwargs):
   if argv[3]=='info':return subprocess.CompletedProcess(argv,0,b'29.0\n',b'')
   if argv[3]=='run':return subprocess.CompletedProcess(argv,0,b'FIXED_PUBLIC_CONFIG_VERIFIED\n',b'')
   if argv[3]=='inspect':
    inspections.append(True)
    if len(inspections)>1:v['State']['Status']='exited'
    return subprocess.CompletedProcess(argv,0,json.dumps([v]).encode(),b'')
   self.fail(repr(argv))
  child=SimpleNamespace(poll=lambda:0)
  with patch.object(H,'HERE',root),patch.object(H,'cfg',return_value=c),\
       patch.object(H.subprocess,'run',side_effect=call),patch.object(H.subprocess,'Popen',return_value=child)as start:
   self.assertEqual(H.run('inert-config-pin'),0)
  self.assertEqual(start.call_args.args[0],['/inert/docker','--context','colima-quant-fabric','start','--attach',v['Id']])
  self.assertEqual(start.call_args.kwargs['stdin'],subprocess.DEVNULL)

 def test_frozen_research_config_is_in_the_existing_public_probe(self):
  root,c,v=self.fixture()
  c['config_dependency']['volume']='qf-r55-node-research-9b6fd9ce-r1'
  c['research_configuration']={'filename':'node_research.json','bytes':2092,'sha256':'9b6fd9cef1185d5687ddfceae6a66d8a62a02a3ab8067af52ed6153eb22aefdb'}
  dependency,probe=H.configuration_probe(c)
  self.assertEqual(dependency,c['config_dependency'])
  self.assertIn('node_research.json',probe)
  self.assertIn(c['research_configuration']['sha256'],probe)
  self.assertNotIn('host_key_path',probe)
  for key,value in [('filename','../other.json'),('bytes',0),('sha256','invalid')]:
   changed=dict(c,research_configuration=dict(c['research_configuration'],**{key:value}))
   with self.subTest(key=key),self.assertRaisesRegex(ValueError,'fixed_research_configuration'):H.configuration_probe(changed)

 def test_optional_forward_prepare_declaration_uses_original_protocol(self):
  root,c,_=self.fixture();raw=b'{"enabled":true}\n'
  c['forward_prepare']={'filename':'forward_prepare.json','bytes':len(raw),'sha256':H.sha(raw)}
  dependency,probe=H.configuration_probe(c)
  self.assertEqual(dependency,c['config_dependency']);self.assertIn(H.sha(raw),probe)
  self.assertNotIn('host_key_path',probe)
  for key,value in [('filename','../forward_prepare.json'),('bytes',0),('bytes',True),('sha256','invalid'),('sha256',None)]:
   with self.subTest(key=key,value=value),self.assertRaisesRegex(ValueError,'fixed_forward_prepare'):
    H.configuration_probe(dict(c,forward_prepare=dict(c['forward_prepare'],**{key:value})))

 def test_real_probe_exact_set_forward_bytes_hash_and_symlink_refusal(self):
  root,c,_=self.fixture();folder=root/'config';folder.mkdir()
  basis=json.dumps({'stake_amount':200,'dry_run':True}).encode();forward=b'{"enabled":true}\n';research=b'{}\n'
  (folder/'qfthin_bt.json').write_bytes(basis);(folder/'node_research.json').write_bytes(research)
  source=folder/'forward_prepare.json';source.write_bytes(forward)
  c['research_configuration']={'filename':'node_research.json','bytes':len(research),'sha256':H.sha(research)}
  c['forward_prepare']={'filename':source.name,'bytes':len(forward),'sha256':H.sha(forward)}
  _,probe=H.configuration_probe(c)
  # Render only the unavailable legacy basis pin to a synthetic keyless fixture.
  # The new forward pin and complete filesystem probe execute without substitution.
  pin={k:c['config_dependency'][k]for k in('bytes','sha256')}
  probe=probe.replace(repr(pin),repr({'bytes':len(basis),'sha256':H.sha(basis)}),1).replace("Path('/qf/config')","Path("+repr(str(folder))+")",1)
  def execute():return subprocess.run([sys.executable,'-I','-B','-c',probe],capture_output=True,text=True,check=False)
  self.assertEqual(execute().returncode,0)
  for defect in('hash','missing','extra','symlink'):
   if source.exists()or source.is_symlink():source.unlink()
   source.write_bytes(forward);extra=folder/'unexpected.json'
   if extra.exists():extra.unlink()
   if defect=='hash':source.write_bytes(b'x'*len(forward))
   elif defect=='missing':source.unlink()
   elif defect=='extra':extra.write_bytes(b'{}')
   else:
    target=root/'other-forward.json';target.write_bytes(forward);source.unlink();source.symlink_to(target)
   with self.subTest(defect=defect):self.assertEqual(execute().returncode,1)

 def test_retirement_request_requires_exact_pin_on_signed_ft11_host(self):
  _,c,_=self.fixture()
  c.update(research_only=False,native_paper={'policy_sha256':'a'*64},
           forward_prepare={'filename':'forward_prepare.json','bytes':10,'sha256':'b'*64})
  request={'filename':'live_retirement_request.json','bytes':700,'sha256':'c'*64}
  mount='/qf/runtime/config'
  c['mount_contract'][mount]=[c['config_dependency']['volume'],False]
  c['mount_subpaths'][mount]=''
  with self.assertRaisesRegex(ValueError,'fixed_live_retirement_request'):
   H.configuration_probe(dict(c,live_retirement_request=request))
  with patch.object(H,'IMAGE',H.FT11_IMAGE):
   _,without=H.configuration_probe(c)
   self.assertNotIn(request['filename'],without)
   _,with_request=H.configuration_probe(dict(c,live_retirement_request=request))
   compile(with_request,'fixed_config_probe','exec')
   self.assertIn(request['filename'],with_request)
   self.assertIn(request['sha256'],with_request)
   self.assertIn('os.ST_RDONLY',with_request)
   self.assertIn('retirement._check_payload',with_request)
   for invalid in (None,dict(request,filename='../request.json'),dict(request,bytes=8193),
                   dict(request,bytes=True),dict(request,sha256='invalid')):
    with self.subTest(invalid=invalid),self.assertRaisesRegex(ValueError,'fixed_live_retirement_request'):
     H.configuration_probe(dict(c,live_retirement_request=invalid))
   for volume,writable,subpath in (('qf-r55-other',False,''),
                                    (c['config_dependency']['volume'],True,''),
                                    (c['config_dependency']['volume'],False,'other')):
    changed=dict(c,live_retirement_request=request,
                 mount_contract={mount:[volume,writable]},mount_subpaths={mount:subpath})
    with self.subTest(volume=volume,writable=writable,subpath=subpath),\
         self.assertRaisesRegex(ValueError,'fixed_live_retirement_config_mount'):
     H.configuration_probe(changed)

 def fixture(self,failures=0):
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);root=Path(temp.name)
  (root/'profile').write_bytes(b'inert-profile');(root/'disk').write_bytes(b'inert-existing-disk')
  (root/'runtime-state').mkdir()
  (root/'runtime-state/HOST_STATE.json').write_text(json.dumps({'state':'ATTACH_EXISTING','failures':failures}))
  cid='a'*64
  (root/'ADOPTED_CONTAINER.json').write_text(json.dumps({'container_id':cid,'creation_commands_sha256':'b'*64}))
  dependency={'volume':'qf-r55-h9-config-basis-4ea51873-r1','filename':'qfthin_bt.json','bytes':1097,
   'sha256':'4ea51873fb0939932db83742b01611d197317d85d8448506aa0547debe1b36c7'}
  c={'docker':'/inert/docker','colima':'/inert/colima','container_name':'inert-fixed-container',
   'colima_profile_path':str(root/'profile'),'colima_profile_sha256':H.sha(b'inert-profile'),
   'existing_lima_disk':str(root/'disk'),'creation_commands_sha256':'b'*64,
   'mount_contract':{'/qf/runtime':['inert-source',False]},'mount_subpaths':{'/qf/runtime':'runtime'},
   'guest_env':{'QF_INERT':'fixed'},'config_dependency':dependency,'restart_backoff_seconds':[60,120,300]}
  v={'Id':cid,'Name':'/inert-fixed-container','Image':H.IMAGE,
   'State':{'Running':True,'Status':'running','Paused':False,'Restarting':False,'Dead':False},
   'Config':{'User':'1000:1000','Entrypoint':['/usr/local/bin/python3.14'],'Cmd':H.NODE_ARGV,'Env':['QF_INERT=fixed']},
   'Mounts':[{'Destination':'/qf/runtime','Name':'inert-source','RW':False}],
   'HostConfig':{'NetworkMode':'bridge','ReadonlyRootfs':True,'Privileged':False,'CapDrop':['ALL'],
    'CapAdd':[],'RestartPolicy':{'Name':'no','MaximumRetryCount':0},'Memory':4*1024**3,
    'NanoCpus':H.RESEARCH_CONTAINER_NANO_CPUS,'PidsLimit':128,
    'Mounts':[{'Target':'/qf/runtime','VolumeOptions':{'Subpath':'runtime'}}]}}
  return root,c,v

 def transition(self,status,failures=0):
  root,c,v=self.fixture(failures);inspections=[];calls=[]
  def call(argv,**kwargs):
   calls.append(argv)
   if argv[0]=='/inert/colima':return status
   if argv[3]=='info':return subprocess.CompletedProcess(argv,0,b'29.0\n',b'')
   if argv[3]=='inspect':
    inspections.append(True)
    return subprocess.CompletedProcess(argv,0,json.dumps([v]).encode(),b'') if len(inspections)==1 else subprocess.CompletedProcess(argv,1,b'',b'daemon unavailable')
   if argv[3]=='run':return subprocess.CompletedProcess(argv,0,b'FIXED_PUBLIC_CONFIG_VERIFIED\n',b'')
   self.fail('Unexpected operation: '+repr(argv))
  child=SimpleNamespace(poll=lambda:255,returncode=255)
  with patch.object(H,'HERE',root),patch.object(H,'cfg',return_value=c),patch.object(H.subprocess,'run',side_effect=call),patch.object(H.subprocess,'Popen',return_value=child) as popen:
   result=H.run('inert-config-pin')
   self.assertEqual(popen.call_count,1)
   self.assertEqual(popen.call_args.args[0],['/inert/docker','--context','colima-quant-fabric','wait',v['Id']])
  self.assertEqual((root/'disk').read_bytes(),b'inert-existing-disk')
  self.assertFalse(any(a[0]=='/inert/colima' and a[1]=='start' for a in calls))
  return result,json.loads((root/'runtime-state/HOST_STATE.json').read_bytes())

 def test_configured_budget_passes_real_host_adoption_and_mismatch_stops(self):
  for mismatch in (None,'quota','duplicate','type'):
   root,c,v=self.fixture();budget=dict(memory_bytes=8*1024**3,nano_cpus=4_500_000_000)
   c['guest_env']['QF_RESEARCH_RESOURCES']=json.dumps(budget)
   if mismatch=='duplicate':c['guest_env']['QF_RESEARCH_RESOURCES']='{"memory_bytes":4294967296,"memory_bytes":8589934592,"nano_cpus":4500000000}'
   if mismatch=='type':c['guest_env']['QF_RESEARCH_RESOURCES']=budget
   v['Config']['Env'].append('QF_RESEARCH_RESOURCES='+str(c['guest_env']['QF_RESEARCH_RESOURCES']))
   v['HostConfig'].update(Memory=budget['memory_bytes'],NanoCpus=budget['nano_cpus']-int(mismatch=='quota'))
   def call(argv,**kwargs):
    if argv[3]=='info':return subprocess.CompletedProcess(argv,0,b'29.0\n',b'')
    if argv[3]=='run':return subprocess.CompletedProcess(argv,0,b'FIXED_PUBLIC_CONFIG_VERIFIED\n',b'')
    if argv[3]=='inspect':return subprocess.CompletedProcess(argv,0,json.dumps([v]).encode(),b'')
    self.fail('unexpected operation: '+repr(argv))
   with patch.object(H,'HERE',root),patch.object(H,'cfg',return_value=c),patch.object(H.subprocess,'run',side_effect=call),patch.object(H.subprocess,'Popen',return_value=SimpleNamespace(poll=lambda:0))as popen:
    H.run('inert-config-pin')
   self.assertEqual(popen.call_count,0 if mismatch else 1)
   state=json.loads((root/'runtime-state/HOST_STATE.json').read_bytes())
   self.assertEqual(state['state'],'HOLD_INSPECT_NO_RESTART'if mismatch else'BOUNDED_RESTART_PENDING')

 def test_known_stopped_vm_leaves_one_finite_launchd_retry_without_second_child(self):
  result,state=self.transition(subprocess.CompletedProcess([],1,b'',b'colima [profile=quant-fabric] is not running'))
  self.assertEqual(result,1);self.assertEqual(state['failures'],1)
  self.assertEqual(state['state'],'BOUNDED_RESTART_PENDING')
  self.assertEqual(state['reason'],'known_Colima_stopped_existing_disk_recovery')
  self.assertGreater(state['next_start_epoch'],state['at_epoch'])

 def test_docker_failure_while_vm_running_stays_inspect_hold(self):
  result,state=self.transition(subprocess.CompletedProcess([],0,b'running',b''))
  self.assertEqual(result,0);self.assertEqual(state['state'],'HOLD_INSPECT_NO_RESTART')
  self.assertEqual(state['reason'],'post_client_exit_container_unknown')

 def test_other_profile_or_unknown_status_never_unlocks_restart(self):
  for stderr in (b'colima [profile=other] is not running',b'permission denied',b''):
   result,state=self.transition(subprocess.CompletedProcess([],1,b'',stderr))
   self.assertEqual(result,0);self.assertEqual(state['state'],'HOLD_INSPECT_NO_RESTART')

 def test_three_used_retries_end_in_hold(self):
  result,state=self.transition(subprocess.CompletedProcess([],1,b'',b'colima [profile=quant-fabric] is not running'),3)
  self.assertEqual(result,0);self.assertEqual(state['failures'],4)
  self.assertEqual(state['state'],'HOLD_INSPECT_NO_RESTART')
  self.assertTrue(state['reason'].endswith(':restart_budget_exhausted'))

 def test_directory_failure_is_exposed_after_replace_without_false_success(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'HOST_STATE.json';p.write_text('{"old":true}\n')
   with patch.object(H,'sync_directory',side_effect=OSError('inert-directory-fsync-failure')):
    with self.assertRaisesRegex(OSError,'directory-fsync'):H.atomic(p,{'state':'BOUNDED_RESTART_PENDING'})
   self.assertEqual(json.loads(p.read_bytes())['state'],'BOUNDED_RESTART_PENDING')
   self.assertFalse(p.with_suffix('.tmp').exists())

 def test_existing_temporary_original_is_preserved_and_not_adopted(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'HOST_STATE.json';p.write_bytes(b'original\n');tmp=p.with_suffix('.tmp');tmp.write_bytes(b'unconfirmed\n')
   with self.assertRaises(FileExistsError):H.atomic(p,{'new':True})
   self.assertEqual(p.read_bytes(),b'original\n');self.assertEqual(tmp.read_bytes(),b'unconfirmed\n')

 def test_real_file_and_directory_barriers_on_local_filesystem(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'HOST_STATE.json'
   with patch.object(H.os,'fsync',wraps=os.fsync) as sync:H.atomic(p,{'state':'ATTACH_EXISTING'})
   self.assertEqual(sync.call_count,2);self.assertEqual(json.loads(p.read_bytes())['state'],'ATTACH_EXISTING')
   self.assertEqual(p.stat().st_mode&0o777,0o600)


if __name__=='__main__':unittest.main()
