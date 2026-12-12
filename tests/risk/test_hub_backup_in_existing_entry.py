"""Real SQLite/WAL snapshots and cold readbacks; no Hub, credentials or orders."""
from pathlib import Path
import ast, base64, contextlib, copy, inspect, io, json, os, sqlite3, subprocess, sys, tarfile, tempfile, unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from producer import macos_backup_v1 as B
from test_macos_backup_v1 import backup_fixture_statvfs, channel_runner


class HubBackupTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name).resolve()
  self.enterContext(patch.object(B.os,'statvfs',side_effect=backup_fixture_statvfs))
  self.root=self.base/'hub';self.root.mkdir();(self.root/'08_backups').mkdir()
  self.ledger=self.base/'ledger.json';self.ledger.write_bytes(B.wire({'revision':486,'history':['preserve']}))
  self.run='live-synthetic';self.digest='a'*64
  self.paths=[self.root/p for p in ('14_ledgers/research_intake_v1/intake.sqlite3',
   '14_ledgers/research_live_consumer_v1/consumer.sqlite3','14_ledgers/research_consumer_v1/consumer.sqlite3',
   '09_configs/hermes/state.db','14_ledgers/research_live_consumer_v1/'+self.digest+'/state/trades.live.sqlite')]
  for p in self.paths:
   p.parent.mkdir(parents=True,exist_ok=True)
   with sqlite3.connect(p)as c:c.execute('CREATE TABLE retained(value TEXT)');c.execute('INSERT INTO retained VALUES(?)',('original',))
  with sqlite3.connect(self.paths[1])as c:
   c.execute('CREATE TABLE runs(run_id TEXT PRIMARY KEY,record BLOB)')
   c.execute('INSERT INTO runs VALUES(?,?)',(self.run,B.wire(dict(run_id=self.run,mode='LIVE',package_sha256=self.digest,credentials_file='/NEVER_READ'))))
  with sqlite3.connect(self.paths[3])as c:
   c.execute('CREATE VIRTUAL TABLE messages_search USING fts5(content)');c.execute('INSERT INTO messages_search VALUES(?)',('retained memory',))
  with sqlite3.connect(self.paths[-1])as c:
   for n in ('trades','orders'):c.execute('CREATE TABLE '+n+'(id INTEGER)');c.execute('INSERT INTO '+n+' VALUES(1)')
  home=self.root/'09_configs/hermes/memories';home.mkdir()
  (home/'MEMORY.md').write_text('retained long-term memory');(home/'USER.md').write_text('retained user memory')
  self.directory=self.base/'backups';self.directory.mkdir(mode=0o700)
  self.config=self.base/'ssh_config';self.config.write_text('synthetic only')
 def observe(self):return dict(run_id=self.run,engine='2026.10',phase='ON')
 def archive(self,observe=None):
  out=io.BytesIO();B.hub_capture(out,self.root,self.ledger,observe or self.observe);return out.getvalue()
 def select_unloaded_fixture(self):
  # Real SQLite schema/evidence and tar readback; only transport/status are mocked.
  old_run,old_digest=self.run,self.digest;self.run='live-not-created';self.digest='b'*64
  self.missing=self.root/'14_ledgers/research_live_consumer_v1'/self.digest/'state/trades.live.sqlite'
  self.missing.parent.mkdir(parents=True)
  with sqlite3.connect(self.paths[1])as c:
   c.execute('ALTER TABLE runs ADD COLUMN digest TEXT');c.execute('ALTER TABLE runs ADD COLUMN status TEXT')
   c.execute('UPDATE runs SET digest=?,status=?',(old_digest,'STOPPED'))
   c.execute('CREATE TABLE order_events(event_id TEXT PRIMARY KEY,run_id TEXT,body BLOB)')
   c.execute('CREATE TABLE account_gate_intents(body TEXT)')
   policy=dict(run_id=old_run,package_sha256=old_digest,position_plan=dict(policy={'horizon_minutes':60}),policy_sha256='c'*64)
   c.execute('INSERT INTO account_gate_intents VALUES(?)',(B.wire(policy),))
   c.execute('INSERT INTO runs VALUES(?,?,?,?)',(self.run,B.wire(dict(run_id=self.run,mode='LIVE',package_sha256=self.digest,loaded_runtime='UNKNOWN')),self.digest,'UNVERIFIED'))
  self.selection=self.root/'09_configs/research_executor_v1/live_switch.json';self.selection.parent.mkdir(parents=True)
  self.selection.write_bytes(B.wire(dict(run_id=self.run,package_sha256=self.digest,phase='ON')))
  return old_run,old_digest,policy
 def unloaded_observe(self):return dict(self.observe(),actual_loaded_live=False,new_entries_allowed=False)
 def retired_fixture(self,kind='R187_IMPORT_FAILED'):
  old,old_digest,_=self.select_unloaded_fixture();run='live-'+'b'*32;digest=self.digest
  record=B.wire(dict(run_id=run,package_sha256=digest,mode='LIVE',loaded_runtime='UNKNOWN'));rh=B.sha(record)
  with sqlite3.connect(self.paths[1])as c:c.execute('UPDATE runs SET run_id=?,record=?,status=? WHERE run_id=?',(run,record,'STOPPED',self.run))
  def ref(body):
   raw=B.wire(body);return dict(bytes=len(raw),sha256=B.sha(raw),raw_b64=base64.b64encode(raw).decode())
  newrun='live-'+'c'*32;newdigest='c'*64;scope='d'*64;at='2026-11-16T00:00:00Z'
  if kind=='R187_IMPORT_FAILED':
   meta=dict(old_run_id=run,old_package_sha256=digest,old_record_sha256=rh,old_policy_hash=scope,
    uninitialized_predecessor=dict(kind='R185_EXECUTOR_IMPORT_FAILED',selection_sha256=scope,failure_sha256=scope),
    preimages={'/opt/quant-fabric/14_ledgers/research_live_consumer_v1/'+digest+'/input/binding.json':rh})
   quiet=dict(atUTC=at,old_run=run,new_run=newrun,package_sha256=newdigest,record_rewritten=False,policy_hash=scope,scope_body_sha256=scope,
    flat=dict(initialization='R185_EXECUTOR_IMPORT_FAILED',original_databases={'entry_attempts.sqlite3':{'absent':True},'trades.live.sqlite':{'absent':True}}),old_trades={'absent':True},old_worker={'absent':True},venue=dict(position_count=0,open_order_count=0))
   done=dict(atUTC=at,old_run=run,new_run=newrun,scope_body_sha256=scope,old_record_preserved=True,new_record_preserved=True,scope_body_preserved=True,old_facts_retained=True,direct_order_commands=0)
   originals=dict(meta=ref(meta),quiet=ref(quiet),sql=ref(dict(atUTC=at,scope_body_sha256=scope,authorized_changed_cells=1,only_two_authorized_cells_changed=False)),selection=ref(done))
  else:
   preflight=dict(run_id=run,package_sha256=digest,plan_sha256=scope)
   before=dict(selected_package_sha256=digest,preflight=preflight);after=dict(selected_package_sha256=newdigest,preflight=dict(run_id=newrun,package_sha256=newdigest))
   attempt=ref(dict(schema_version=1,reason='CURRENT_TEST_PACKAGE',run_id=run,package_sha256=digest,plan_sha256=scope,preflight_sha256=B.sha(B.wire(preflight)[:-1])))
   fault=ref(dict(run_id=run,preflight_sha256=B.sha(B.wire(preflight)[:-1]),reason='native_start_attempt_budget_exhausted',start_branch_paused=True,start_failures=2))
   sources=[]
   for endpoint,body in [('/fapi/v3/positionRisk',[]),('/fapi/v1/openOrders',[]),('/fapi/v1/positionSide/dual',{'dualSidePosition':False}),('/fapi/v1/multiAssetsMargin',{'multiAssetsMargin':False}),('/fapi/v3/account',{})]:
    r=ref(body);sources.append(dict(endpoint=endpoint,body_base64=r['raw_b64'],bytes=r['bytes'],sha256=r['sha256']))
   venue=ref(dict(original_sources=sources));event=dict(phase='SELECTED',reason=kind,old=digest,next=newdigest,before=base64.b64encode(B.wire(before)[:-1]).decode(),after=base64.b64encode(B.wire(after)[:-1]).decode(),retained_attempt_sha256=attempt['sha256'],retained_fault_sha256=fault['sha256'],venue_original=dict(path='/opt/quant-fabric/14_ledgers/research_live_consumer_v1/'+digest+'/control/failed_uninitialized_venue.json',bytes=venue['bytes'],sha256=venue['sha256']))
   originals=dict(rotation=ref(event),attempt=attempt,fault=fault,venue=venue)
  packet=dict(schema='qf.backup-never-loaded-retirement.v1',kind=kind,run_id=run,package_sha256=digest,record_sha256=rh,originals=originals)
  path=self.missing.parent.parent/'control/backup_never_loaded_retirement.json';path.parent.mkdir();path.write_bytes(B.wire(packet));path.chmod(0o600)
  self.run,self.digest=old,old_digest
  return path,packet,ref
 def initialized_retired_fixture(self,*,legacy=False):
  from executor.freqtrade_bootstrap import EntryGuard
  from executor.account_native_client import WorkerPermit
  from executor.position_policy import LEGACY_POLICY, dynamic_policy
  path,packet,ref=self.retired_fixture('FAILED_UNINITIALIZED_START')
  run,digest=packet['run_id'],packet['package_sha256'];state=path.parent.parent/'state'
  binding=dict(mode='LIVE',run_id=run,package_sha256=digest,account_gate_scope=dict(
   environment='LIVE',live_enabled=True,run_id=run,package_sha256=digest,entry_mode='STRATEGY',
   adapter_status='LIVE_NATIVE_SHARED_BRIDGE_V1',signal_ttl_seconds=60,exchange='binance',account_id='test',
   account_policy=dynamic_policy()))
  if legacy:
   binding['account_gate_scope'].update(account_policy=LEGACY_POLICY,leverage=LEGACY_POLICY['max_leverage'],max_order_notional=LEGACY_POLICY['max_order_notional'])
  guard=EntryGuard(binding,path.parent/'entry_gate.json',state);WorkerPermit(binding,guard,control_owner=os.getuid())
  pin=B.hub_empty_native_journal(guard.db,os.getuid());body=guard.db.read_bytes()
  event=B.decode(base64.b64decode(packet['originals']['rotation']['raw_b64']))
  before=B.decode(base64.b64decode(event['before']));before['limits']={'uid':os.getuid()}
  event['before']=base64.b64encode(B.wire(before)[:-1]).decode();event['initialized_journal']=pin
  fault=B.decode(base64.b64decode(packet['originals']['fault']['raw_b64']))
  fault.update(reason='native_live_restart_unknown_inspect',start_identity_sha256=B.sha(B.wire(dict(limits=before['limits'],preflight=before['preflight']))[:-1]))
  event.update(retained_start_identity_sha256=fault['start_identity_sha256'],retained_record_sha256=packet['record_sha256'])
  packet['originals']['fault']=ref(fault);event['retained_fault_sha256']=packet['originals']['fault']['sha256']
  packet['originals']['rotation']=ref(event)
  packet['originals']['journal']=dict(bytes=len(body),sha256=B.sha(body),raw_b64=base64.b64encode(body).decode())
  path.write_bytes(B.wire(packet));return path,packet,guard.db
 def test_empty_original_journal_is_preserved_in_full_retirement_archive_and_readback(self):
  path,packet,journal=self.initialized_retired_fixture();before=journal.read_bytes()
  raw=self.archive();proof=B.hub_restore(raw,self.directory)
  saved=proof['never_loaded_retirements'][packet['package_sha256']]['packet']
  restored=B.decode(base64.b64decode(saved['raw_b64']))
  self.assertEqual(base64.b64decode(restored['originals']['journal']['raw_b64']),before)
  self.assertEqual(journal.read_bytes(),before);self.assertFalse(self.missing.exists())
 def test_empty_journal_changed_or_missing_proof_does_not_hide_historical_fact(self):
  path,packet,journal=self.initialized_retired_fixture()
  with sqlite3.connect(journal)as c:c.execute('INSERT INTO signals VALUES("original","original")')
  with self.assertRaisesRegex(B.Refusal,'HUB_EMPTY_JOURNAL_HISTORY'):self.archive()
  journal.unlink();path.write_bytes(B.wire(packet))
  with self.assertRaises((B.Refusal,FileNotFoundError)):self.archive()
 def test_legacy_initialized_retirement_still_restores_the_original_proof(self):
  path,packet,journal=self.initialized_retired_fixture(legacy=True)
  old=B.hub_empty_native_journal(journal,os.getuid())
  self.assertNotIn('account_native_peer_inputs',old['tables'])
  retired=B.hub_restore(self.archive(),self.directory)['never_loaded_retirements'][packet['package_sha256']]
  self.assertEqual(base64.b64decode(retired['packet']['raw_b64']),path.read_bytes())
 def test_peer_journal_requires_exact_schema_and_no_peer_rows(self):
  _,_,journal=self.initialized_retired_fixture()
  self.assertEqual(B.hub_empty_native_journal(journal,os.getuid())['tables']['account_native_peer_inputs'],0)
  for sql,code in [('INSERT INTO account_native_peer_inputs VALUES("client","hash","fact")','HUB_EMPTY_JOURNAL_HISTORY'),
                   ('ALTER TABLE account_native_peer_inputs ADD COLUMN other TEXT','HUB_EMPTY_JOURNAL_SCHEMA'),
                   ('CREATE TABLE unrelated(value TEXT)','HUB_EMPTY_JOURNAL_SCHEMA')]:
   with self.subTest(sql=sql),contextlib.closing(sqlite3.connect(':memory:'))as c:
    c.deserialize(journal.read_bytes());c.execute(sql);c.commit()
    with self.assertRaisesRegex(B.Refusal,code):B.hub_empty_native_journal_bytes(c.serialize())
 def test_real_restart_intent_without_preflight_uses_original_same_start_binding(self):
  path,packet,journal=self.initialized_retired_fixture()
  fault=B.decode(base64.b64decode(packet['originals']['fault']['raw_b64']))
  fault.update(reason='live_same_run_restart_intent',existing_management_restart=False);del fault['preflight_sha256']
  body=B.wire(fault);packet['originals']['fault']=dict(bytes=len(body),sha256=B.sha(body),raw_b64=base64.b64encode(body).decode())
  event=B.decode(base64.b64decode(packet['originals']['rotation']['raw_b64']));event['retained_fault_sha256']=B.sha(body)
  body=B.wire(event);packet['originals']['rotation']=dict(bytes=len(body),sha256=B.sha(body),raw_b64=base64.b64encode(body).decode())
  path.write_bytes(B.wire(packet));proof=B.hub_restore(self.archive(),self.directory)
  self.assertIn(packet['package_sha256'],proof['never_loaded_retirements'])
  fault['start_identity_sha256']='0'*64;body=B.wire(fault)
  packet['originals']['fault']=dict(bytes=len(body),sha256=B.sha(body),raw_b64=base64.b64encode(body).decode());event['retained_fault_sha256']=B.sha(body)
  body=B.wire(event);packet['originals']['rotation']=dict(bytes=len(body),sha256=B.sha(body),raw_b64=base64.b64encode(body).decode());path.write_bytes(B.wire(packet))
  with self.assertRaisesRegex(B.Refusal,'HUB_RETIREMENT_START_PROOF'):self.archive()
 def test_only_both_original_never_loaded_retirements_capture_and_restore_without_empty_db(self):
  for kind in ('R187_IMPORT_FAILED','FAILED_UNINITIALIZED_START'):
   with self.subTest(kind=kind):
    # Separate real SQLite/filesystem fixture for each original protocol.
    f=HubBackupTests();f.setUp()
    try:
     path,packet,_=f.retired_fixture(kind);raw=f.archive();proof=B.hub_restore(raw,f.directory)
     retired=proof['never_loaded_retirements'][packet['package_sha256']]
     self.assertEqual(B.sha(base64.b64decode(retired['packet']['raw_b64'])),B.sha(path.read_bytes()))
     self.assertNotIn('live_trades.'+packet['package_sha256']+'.sqlite3',proof['files']);self.assertFalse(f.missing.exists())
     self.assertEqual(proof['files']['live_trades.'+f.digest+'.sqlite3']['tables']['trades'],1)
     self.assertEqual(proof['files']['live_consumer.sqlite3']['tables']['account_gate_intents'],1)
    finally:f.doCleanups()
 def test_stopped_without_certificate_or_with_changed_original_or_commit_still_refuses(self):
  path,packet,ref=self.retired_fixture();original=path.read_bytes();path.unlink()
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_LOADED_OR_UNKNOWN'):self.archive()
  for edit in [lambda p:p.update(kind='UNKNOWN'),lambda p:p.update(record_sha256='0'*64),lambda p:p['originals']['meta'].update(sha256='0'*64),lambda p:p['originals'].update(selection=ref(dict(old_run=packet['run_id'],new_run='live-'+'c'*32)))]:
   changed=copy.deepcopy(packet);edit(changed);path.write_bytes(B.wire(changed));path.chmod(0o600)
   with self.assertRaises(B.Refusal):self.archive()
  path.write_bytes(original);path.chmod(0o600)
  for name in ('loaded_runtime.json','guardian_heartbeat.json','trades.live.sqlite-wal','entry_attempts.sqlite3'):
   marker=self.missing.with_name(name);marker.write_bytes(b'retained load evidence')
   with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_LOAD_EVIDENCE'):self.archive()
   marker.unlink()
  with sqlite3.connect(self.paths[1])as c:c.execute('INSERT INTO order_events VALUES(?,?,?)',('original-order',packet['run_id'],b'{}'))
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_ORDER_EVIDENCE'):self.archive()
 def test_e15_retirement_requires_original_selected_hashes_and_before_after_identity(self):
  path,packet,ref=self.retired_fixture('FAILED_UNINITIALIZED_START')
  event=B.decode(base64.b64decode(packet['originals']['rotation']['raw_b64']))
  for change in [dict(phase='SELECTION_COMMIT_INTENT'),dict(old='e'*64),dict(retained_fault_sha256='0'*64),dict(next='e'*64)]:
   altered=copy.deepcopy(packet);altered['originals']['rotation']=ref(dict(event,**change));path.write_bytes(B.wire(altered));path.chmod(0o600)
   with self.assertRaises(B.Refusal):self.archive()
 def test_retirement_packet_is_restored_consumer_bound_and_change_during_capture_refuses(self):
  path,packet,ref=self.retired_fixture();raw=self.archive()
  def change(files):
   m=B.decode(files[B.HUB_MANIFEST]);r=m['never_loaded_retirements'][packet['package_sha256']];r['record_sha256']='0'*64;files[B.HUB_MANIFEST]=B.wire(m)
  with self.assertRaises(B.Refusal):B.hub_restore(self.rewrite(raw,change),self.directory)
  calls=[];out=io.BytesIO()
  def observe():
   calls.append(True)
   if len(calls)==2:path.write_bytes(path.read_bytes()+b' ')
   return self.observe()
  with self.assertRaisesRegex(B.Refusal,'HUB_RETIREMENT_CHANGED'):B.hub_capture(out,self.root,self.ledger,observe)
  self.assertEqual(out.getvalue(),b'')
 def test_retirement_never_replaces_a_real_database_in_previous_verified_copy(self):
  path,packet,_=self.retired_fixture();self.missing.write_bytes(self.paths[-1].read_bytes())
  one=B.hub_once(self.directory,self.config,self.runner(self.archive()));hub=self.directory/'hub'
  index=(hub/'LATEST_VERIFIED.json').read_bytes();self.missing.unlink()
  with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):B.hub_once(self.directory,self.config,self.runner(self.archive()))
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index);self.assertTrue((hub/one['archive']).exists())
 def test_valid_retirement_does_not_override_current_intent_or_funding_history(self):
  path,packet,_=self.retired_fixture();body=B.wire(dict(run_id=packet['run_id'],package_sha256=packet['package_sha256']))
  with sqlite3.connect(self.paths[1])as c:c.execute('INSERT INTO account_gate_intents VALUES(?)',(body,))
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_ORDER_EVIDENCE'):self.archive()
  with sqlite3.connect(self.paths[1])as c:
   c.execute('DELETE FROM account_gate_intents WHERE body=?',(body,));c.execute('CREATE TABLE live_funding_v1(run_id TEXT,trade_id INTEGER,body TEXT)')
   c.execute('INSERT INTO live_funding_v1 VALUES(?,?,?)',(packet['run_id'],1,b'{}'))
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_ORDER_EVIDENCE'):self.archive()
 def refused_source_fixture(self):
  def refuse(argv,**kw):
   req=self.request(kw);self.assertEqual(req['action'],'prepare')
   folder=B.private_dir(self.root/'08_backups'/('.qf-transfer-'+req['run']));B.exclusive(folder/'backup.lock',b'')
   raw=B.wire(dict(code='HUB_MISSING_TRADES_LOADED_OR_UNKNOWN',error_class='Refusal',frames=[dict(function=n)for n in ('hub_remote_archive','hub_capture','hub_unloaded_binding')]))
   return subprocess.CompletedProcess(argv,2,stdout=b'',stderr=raw)
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_LOADED_OR_UNKNOWN'):B.hub_once(self.directory,self.config,refuse)
  hub=self.directory/'hub';return hub,B.decode((hub/'RUN_STATE.json').read_bytes())
 def test_proven_refusal_recaptures_same_id_only_after_remote_empty_check(self):
  hub,state=self.refused_source_fixture();run=state['run_id'];diagnostic=B.sha((hub/'capture.stderr.raw').read_bytes());runner=self.remote_runner()
  answer=B.hub_once(self.directory,self.config,runner)
  self.assertEqual(runner.calls[0],dict(run=run,action='prepare',empty_capture_only=True));self.assertEqual(answer['archive'],run+'.tar.gz')
  self.assertEqual(B.decode((hub/'RUN_STATE.json').read_bytes())['source_refusal_retry_of']['diagnostic_sha256'],diagnostic)
 def test_unknown_diagnostic_or_local_partial_does_not_reenter_source_refusal(self):
  hub,state=self.refused_source_fixture();meta=B.decode((hub/'capture.stderr.json').read_bytes());state_raw=(hub/'RUN_STATE.json').read_bytes()
  for change in [dict(partial=True),dict(truncated=True),dict(returncode=None),dict(run_id='e'*32),dict(sha256='0'*64)]:
   B.cas(hub/'capture.stderr.json',B.wire(dict(meta,**change)),B.sha((hub/'capture.stderr.json').read_bytes()))
   with patch.object(B,'hub_remote_call',side_effect=AssertionError('unknown must not contact remote')):
    with self.assertRaisesRegex(B.Refusal,'HUB_PRIOR_UNKNOWN_INSPECT_ONLY'):B.hub_once(self.directory,self.config)
   self.assertEqual((hub/'RUN_STATE.json').read_bytes(),state_raw)
  B.cas(hub/'capture.stderr.json',B.wire(meta),B.sha((hub/'capture.stderr.json').read_bytes()));partial=hub/(state['run_id']+'.partial');partial.write_bytes(b'unknown local bytes')
  with self.assertRaisesRegex(B.Refusal,'HUB_PRIOR_UNKNOWN_INSPECT_ONLY'):B.hub_once(self.directory,self.config)
  self.assertEqual(partial.read_bytes(),b'unknown local bytes')
 def test_refusal_remote_archive_meta_or_partial_are_not_replaced(self):
  for name,code in [('archive.tar.gz','HUB_SOURCE_REFUSAL_REMOTE_NOT_EMPTY'),('archive.json','HUB_SOURCE_REFUSAL_REMOTE_NOT_EMPTY'),('archive.partial','HUB_REMOTE_CAPTURE_INCOMPLETE_INSPECT')]:
   f=HubBackupTests();f.setUp()
   try:
    hub,state=f.refused_source_fixture();p=f.root/'08_backups'/('.qf-transfer-'+state['run_id'])/name;p.write_bytes(b'unknown remote original')
    with self.assertRaisesRegex(B.Refusal,code):B.hub_once(f.directory,f.config,f.remote_runner())
    self.assertEqual(p.read_bytes(),b'unknown remote original')
   finally:f.doCleanups()
 def truncated_selection_fixture(self,terminal=True):
  run='b'*32;request=dict(run=run,action='prepare');text=B.hub_helper_source(request)
  sites=[('<module>',' result=hub_remote_archive(**REQUEST,out=sys.stdout.buffer)'),
   ('hub_remote_archive','     os.fchmod(stream.fileno(),0o600);hub_capture(stream,root,ledger,observe)'),
   ('hub_capture',"  after=observe();need(after.get('run_id')==run,'HUB_SELECTION_CHANGED')"),('need',' if not ok: raise Refusal(code, diagnostic=diagnostic)')]
  frames=[dict(file='<stdin>',line=text[:text.index(line)].count('\n')+1,function=name)for name,line in sites]
  last=dict(code='HUB_SELECTION_CHANGED',error_class='Refusal',sqlite_error=None,frames=frames)
  raw=B.wire(dict(stage='status_begin'))+B.wire(dict(stage='status_done'))
  raw+=B.wire(dict(stage='snapshot_done',file='live_trades.synthetic.sqlite3',bytes=94208))*1400
  raw+=B.wire(dict(stage='status_check_begin'))+B.wire(last)
  hub=B.private_dir(self.directory/'hub');prior=dict(run_id=run,state='INSPECT_REQUIRED',transfer_schema=1,reason='HUB_SELECTION_CHANGED')
  B.exclusive(hub/'RUN_STATE.json',B.wire(prior));diagnostic=B.stderr_diagnostic(raw,2)
  if not terminal:diagnostic.pop('terminal_refusal',None)
  diagnostic.update(stdout_bytes=0,helper_sha256=B.sha(text.encode()),request=request)
  B.phase_stderr(hub,run,'capture',diagnostic)
  return hub,prior,raw,last
 def test_truncated_selection_same_id_recaptures_only_through_existing_remote_guard(self):
  hub,prior,raw,last=self.truncated_selection_fixture(terminal=False)
  before=(hub/'RUN_STATE.json').read_bytes();prefix=(hub/'capture.stderr.raw').read_bytes()
  proof=B.hub_source_refusal_retry(hub,prior)
  self.assertTrue(proof['diagnostic_truncated']);self.assertFalse(proof['terminal_refusal_preserved'])
  self.assertEqual(proof['observed_sha256'],B.sha(raw));self.assertEqual(proof['diagnostic_sha256'],B.sha(prefix))
  self.assertTrue(proof['requires_remote_empty_capture']);self.assertEqual((hub/'RUN_STATE.json').read_bytes(),before)
  runner=self.remote_runner();answer=B.hub_once(self.directory,self.config,runner)
  self.assertEqual(runner.calls[0],dict(run=prior['run_id'],action='prepare',empty_capture_only=True))
  self.assertEqual(answer['archive'],prior['run_id']+'.tar.gz')
  self.assertEqual(B.decode((hub/(prior['run_id']+'.verified.json')).read_bytes())['backup_run_id'],prior['run_id'])
  retained=B.decode((hub/'RUN_STATE.json').read_bytes())['source_refusal_retry_of']
  self.assertEqual(retained['reason'],'HUB_SELECTION_CHANGED');self.assertEqual(retained['observed_sha256'],B.sha(raw))
  self.assertEqual(retained['diagnostic_sha256'],B.sha(prefix));self.assertTrue(retained['diagnostic_truncated'])
 def test_truncated_selection_requires_exact_observed_request_program_and_output(self):
  hub,prior,raw,last=self.truncated_selection_fixture(terminal=False);meta=B.decode((hub/'capture.stderr.json').read_bytes())
  changes=[dict(stdout_bytes=None),dict(stdout_bytes=True),dict(stdout_bytes=1),dict(returncode=0),dict(partial=True),
   dict(helper_sha256='0'*64),dict(run_id='c'*32),dict(request=dict(run='c'*32,action='prepare')),
   dict(request=dict(run=prior['run_id'],action='read')),dict(observed_bytes=65536),dict(observed_sha256='UNKNOWN'),dict(sha256='0'*64)]
  for change in changes:
   B.cas(hub/'capture.stderr.json',B.wire(dict(meta,**change)),B.sha((hub/'capture.stderr.json').read_bytes()))
   with self.subTest(change=change):self.assertIsNone(B.hub_source_refusal_retry(hub,prior))
  B.cas(hub/'capture.stderr.json',B.wire(meta),B.sha((hub/'capture.stderr.json').read_bytes()))
  self.assertIsNone(B.hub_source_refusal_retry(hub,dict(prior,reason='HUB_MISSING_TRADES_LOADED_OR_UNKNOWN')))
  source=B.hub_helper_source
  with patch.object(B,'hub_helper_source',side_effect=lambda request:source(request)+'# changed program\n'):
   self.assertIsNone(B.hub_source_refusal_retry(hub,prior))
  (hub/(prior['run_id']+'.partial')).write_bytes(b'unknown original')
  self.assertIsNone(B.hub_source_refusal_retry(hub,prior))
 def test_truncated_selection_terminal_is_bounded_original_and_corruption_refuses(self):
  hub,prior,raw,last=self.truncated_selection_fixture();meta=B.decode((hub/'capture.stderr.json').read_bytes())
  body=base64.b64decode(meta['terminal_refusal']['raw_b64'],validate=True)
  self.assertEqual(B.decode(body),last);self.assertEqual(meta['terminal_refusal']['sha256'],B.sha(body))
  self.assertTrue(meta['truncated']);self.assertEqual(meta['observed_sha256'],B.sha(raw))
  self.assertTrue(B.hub_source_refusal_retry(hub,prior)['terminal_refusal_preserved'])
  for body in (B.wire(dict(last,frames=[])),B.wire(dict(last,code='HUB_CAPTURE_FAILED'))):
   bad=dict(meta,terminal_refusal=dict(bytes=len(body),sha256=B.sha(body),raw_b64=base64.b64encode(body).decode()))
   B.cas(hub/'capture.stderr.json',B.wire(bad),B.sha((hub/'capture.stderr.json').read_bytes()))
   self.assertIsNone(B.hub_source_refusal_retry(hub,prior))
  for body in (b'not-json',B.wire(dict(last,padding='x'*5000))):
   self.assertNotIn('terminal_refusal',B.stderr_diagnostic(body,2))
 def test_truncated_selection_nonempty_remote_is_never_replaced(self):
  for name,code in [('archive.tar.gz','HUB_SOURCE_REFUSAL_REMOTE_NOT_EMPTY'),('archive.json','HUB_SOURCE_REFUSAL_REMOTE_NOT_EMPTY'),('archive.partial','HUB_REMOTE_CAPTURE_INCOMPLETE_INSPECT')]:
   f=HubBackupTests();f.setUp()
   try:
    hub,prior,raw,last=f.truncated_selection_fixture(terminal=False)
    folder=B.private_dir(f.root/'08_backups'/('.qf-transfer-'+prior['run_id']));original=folder/name;original.write_bytes(b'unknown remote original')
    with self.assertRaisesRegex(B.Refusal,code):B.hub_once(f.directory,f.config,f.remote_runner())
    self.assertEqual(original.read_bytes(),b'unknown remote original')
   finally:f.doCleanups()
 def test_uncreated_selected_db_retains_closed_history_policy_and_explicit_unknown(self):
  _,old,policy=self.select_unloaded_fixture();raw=self.archive(self.unloaded_observe)
  proof=B.hub_restore(raw,self.directory);missing=proof['selected_trades_missing']
  self.assertEqual(proof['state'],'RESTORE_VERIFIED');self.assertEqual(missing['trading_state'],'UNKNOWN')
  self.assertEqual((missing['run_id'],missing['package_sha256']),(self.run,self.digest))
  self.assertNotIn('live_trades.'+self.digest+'.sqlite3',proof['files']);self.assertFalse(self.missing.exists())
  self.assertEqual(proof['files']['live_trades.'+old+'.sqlite3']['tables']['trades'],1)
  with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz')as archive:
   restored=self.base/'consumer-cold.sqlite3';restored.write_bytes(archive.extractfile('live_consumer.sqlite3').read())
  with sqlite3.connect(restored)as c:self.assertEqual(B.decode(c.execute('SELECT body FROM account_gate_intents').fetchone()[0]),policy)
  # No new archive member or empty trades DB is fabricated for the selected run.
  self.assertEqual(set(proof['files']),{'intake.sqlite3','live_consumer.sqlite3','test_consumer.sqlite3','hermes.sqlite3','hermes_memory.md','hermes_user.md','OPERATING_LEDGER.json','live_trades.'+old+'.sqlite3'})
 def test_selected_missing_rejects_loaded_unknown_and_wrong_selection(self):
  self.select_unloaded_fixture()
  for status in ('RUNNING','STOPPED','UNKNOWN'):
   with self.subTest(status=status),sqlite3.connect(self.paths[1])as c:
    c.execute('UPDATE runs SET status=? WHERE run_id=?',(status,self.run));c.commit()
    with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_LOADED_OR_UNKNOWN'):self.archive(self.unloaded_observe)
  with sqlite3.connect(self.paths[1])as c:c.execute('UPDATE runs SET status=? WHERE run_id=?',('UNVERIFIED',self.run))
  for field,value in (('actual_loaded_live',True),('actual_loaded_live',None),('new_entries_allowed',True)):
   with self.subTest(field=field,value=value),self.assertRaises((B.Refusal,FileNotFoundError)):
    self.archive(lambda:dict(self.unloaded_observe(),**{field:value}))
  self.selection.write_bytes(B.wire(dict(run_id=self.run,package_sha256='d'*64,phase='ON')))
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_SELECTION'):self.archive(self.unloaded_observe)
 def test_missing_selected_sidecars_loaded_markers_and_order_evidence_refuse(self):
  self.select_unloaded_fixture()
  for name in ('trades.live.sqlite-wal','trades.live.sqlite-shm','trades.live.sqlite-journal','loaded_runtime.json','guardian_heartbeat.json'):
   p=self.missing.with_name(name);p.write_bytes(b'original evidence')
   with self.subTest(name=name),self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_LOAD_EVIDENCE'):self.archive(self.unloaded_observe)
   p.unlink()
  # A dangling sidecar symlink is evidence too, not absence.
  p=self.missing.with_name('trades.live.sqlite-wal');p.symlink_to(self.base/'absent')
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_LOAD_EVIDENCE'):self.archive(self.unloaded_observe)
  p.unlink()
  with sqlite3.connect(self.paths[1])as c:c.execute('INSERT INTO order_events VALUES(?,?,?)',('e',self.run,b'{}'))
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_ORDER_EVIDENCE'):self.archive(self.unloaded_observe)
  with sqlite3.connect(self.paths[1])as c:
   c.execute('DELETE FROM order_events');c.execute('INSERT INTO account_gate_intents VALUES(?)',(B.wire(dict(run_id=self.run,package_sha256=self.digest)),))
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_ORDER_EVIDENCE'):self.archive(self.unloaded_observe)
  with sqlite3.connect(self.paths[1])as c:
   c.execute('DELETE FROM account_gate_intents WHERE body=?',(B.wire(dict(run_id=self.run,package_sha256=self.digest)),))
   c.execute('CREATE TABLE live_funding_v1(run_id TEXT,trade_id INTEGER,body TEXT)')
   c.execute('INSERT INTO live_funding_v1 VALUES(?,?,?)',(self.run,1,b'{}'))
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_ORDER_EVIDENCE'):self.archive(self.unloaded_observe)
 def test_uncreated_selection_rechecks_before_archive_and_historical_loss_refuses(self):
  self.select_unloaded_fixture();calls=[];out=io.BytesIO()
  def observe():
   calls.append(True)
   if len(calls)==2:self.missing.write_bytes(b'created concurrently')
   return self.unloaded_observe()
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_LOAD_EVIDENCE'):B.hub_capture(out,self.root,self.ledger,observe)
  self.assertEqual(out.getvalue(),b'');self.missing.unlink();self.paths[-1].unlink()
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_LOADED_OR_UNKNOWN'):self.archive(self.unloaded_observe)
  self.paths[-1].symlink_to(self.base/'missing-historical-db')
  with self.assertRaises((B.Refusal,FileNotFoundError)):self.archive(self.unloaded_observe)
 def test_missing_selected_manifest_is_not_a_legacy_or_forged_bypass(self):
  self.select_unloaded_fixture();raw=self.archive(self.unloaded_observe)
  def edit(files,mutate):
   manifest=B.decode(files[B.HUB_MANIFEST]);mutate(manifest);files[B.HUB_MANIFEST]=B.wire(manifest)
  for field,value in (('package_sha256','d'*64),('record_sha256','d'*64),('status','PREPARED'),('trading_state','EMPTY')):
   with self.subTest(field=field),self.assertRaises(B.Refusal):
    B.hub_restore(self.rewrite(raw,lambda f:edit(f,lambda m:m['selected_trades_missing'].update({field:value}))),self.directory)
  with self.assertRaisesRegex(B.Refusal,'HUB_TRADES_BINDING'):
   B.hub_restore(self.rewrite(raw,lambda f:edit(f,lambda m:m.pop('selected_trades_missing'))),self.directory)
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_MANIFEST'):
   B.hub_restore(self.rewrite(raw,lambda f:edit(f,lambda m:m.update(selected_trades_missing=None))),self.directory)
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_BINDING'):
   B.hub_restore(self.rewrite(raw,lambda f:edit(f,lambda m:m['selected_trades_missing']['observation'].update(actual_loaded_live=0))),self.directory)
  with self.assertRaisesRegex(B.Refusal,'HUB_MISSING_TRADES_HISTORY_REQUIRED'):
   def remove(files):
    m=B.decode(files[B.HUB_MANIFEST]);name=next(n for n in m['files']if n.startswith('live_trades.'))
    del files[name];del m['files'][name];files[B.HUB_MANIFEST]=B.wire(m)
   B.hub_restore(self.rewrite(raw,remove),self.directory)
 def test_missing_selection_promotes_only_after_restore_and_keeps_previous_on_regression(self):
  one=B.hub_once(self.directory,self.config,self.runner(self.archive()));hub=self.directory/'hub'
  _,old,_=self.select_unloaded_fixture();two=B.hub_once(self.directory,self.config,self.runner(self.archive(self.unloaded_observe)))
  self.assertIn('live_trades.'+old+'.sqlite3',two['restore']['files']);self.assertFalse((hub/one['archive']).exists())
  index=(hub/'LATEST_VERIFIED.json').read_bytes();archive=(hub/two['archive']).read_bytes();receipt=(hub/two['receipt']).read_bytes()
  # A second retained DB prevents the history-required check from masking the
  # original files-superset guard when a coherent archive drops the first DB.
  other='d'*64;p=self.missing.parents[2]/other/'state/trades.live.sqlite';p.parent.mkdir(parents=True)
  p.write_bytes(self.paths[-1].read_bytes())
  with sqlite3.connect(self.paths[1])as c:
   c.execute('INSERT INTO runs VALUES(?,?,?,?)',('live-other',B.wire(dict(run_id='live-other',mode='LIVE',package_sha256=other)),other,'STOPPED'))
  raw=self.archive(self.unloaded_observe)
  def regress(files):
   m=B.decode(files[B.HUB_MANIFEST]);name='live_trades.'+old+'.sqlite3'
   del files[name];del m['files'][name];files[B.HUB_MANIFEST]=B.wire(m)
  regressed=self.rewrite(raw,regress);self.assertEqual(B.hub_restore(regressed,self.directory)['state'],'RESTORE_VERIFIED')
  with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):B.hub_once(self.directory,self.config,self.runner(regressed))
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index)
  self.assertEqual((hub/two['archive']).read_bytes(),archive);self.assertEqual((hub/two['receipt']).read_bytes(),receipt)
 def runner(self,raw,code=0):
  def call(argv,**kw):
   self.assertEqual(argv[:3],['/usr/bin/ssh','-T','-F']);self.assertIn('StrictHostKeyChecking=yes',argv)
   self.assertIn('qf-hub-root',argv);self.assertNotIn('-tt',argv);compile(kw['input'].decode(),'<frozen-remote-helper>','exec')
   request=self.request(kw);run=request['run'];pin=dict(schema=1,run_id=run,bytes=len(raw),sha256=B.sha(raw))
   if code:return subprocess.CompletedProcess(argv,code,stdout=b'',stderr=b'SYNTHETIC_CAPTURE_FAILURE')
   if request['action']=='prepare':value=pin
   elif request['action']=='cleanup':value=dict(state='CLEANED',run_id=run)
   else:
    self.assertEqual(request['expected'],pin);offset=request['offset']
    self.assertEqual(request['prefix'],B.sha(raw[:offset]))
    kw['stdout'].write(raw[offset:offset+16*1048576]);value=None
   return subprocess.CompletedProcess(argv,0,stdout=B.wire(value)if value is not None else b'',stderr=b'')
  return call
 def request(self,kw):
  nodes=ast.parse(kw['input'].decode()).body
  return ast.literal_eval(next(n.value for n in nodes if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='REQUEST'for t in n.targets)))
 def acknowledge_repaired_fixture_source(self):
  # Explicit test-only inspection after the deliberately regressed source is repaired.
  state=self.directory/'hub/RUN_STATE.json';old=B.read_file(state,524288);value=B.decode(old)
  self.assertEqual(value['state'],'INSPECT_REQUIRED');value['state']='FAILED';B.cas(state,B.wire(value),B.sha(old))
 def rewrite(self,raw,change):
  with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz')as src:files={m.name:src.extractfile(m).read()for m in src}
  change(files);out=io.BytesIO()
  with tarfile.open(fileobj=out,mode='w:gz')as dst:
   for name,b in files.items():
    m=tarfile.TarInfo(name);m.size=len(b);dst.addfile(m,io.BytesIO(b))
  return out.getvalue()
 def test_archive_progress_counts_completed_writes_wait_and_original_failure(self):
  class Sink(io.BytesIO):
   short=False;failure=None
   def write(self,data):
    if self.failure:raise self.failure
    if not self.tell():B.time.sleep(.05)
    return super().write(data[:1]if self.short else data)
  sink=Sink();samples=[];payload=b'x'*(64*1048576)
  writer=B.BoundedWriter(sink,len(payload)+2,lambda size,wait:samples.append((size,wait)))
  cpu=B.time.process_time();self.assertEqual(writer.write(payload),len(payload));cpu=B.time.process_time()-cpu
  self.assertEqual(sink.getvalue(),payload);self.assertEqual(len(samples),1)
  self.assertEqual(samples[0][0],len(payload));self.assertGreater(samples[0][1]-cpu,.02)
  sink.short=True;self.assertEqual(writer.write(b'xy'),1)
  self.assertEqual(writer.total,len(payload)+1);self.assertEqual(sink.getvalue(),payload+b'x')
  before=(writer.total,writer.write_seconds,list(samples));sink.failure=OSError('original write failure')
  with self.assertRaises(OSError)as caught:writer.write(b'!')
  self.assertIs(caught.exception,sink.failure)
  self.assertEqual((writer.total,writer.write_seconds,samples),before)
 def test_committed_wal_and_real_fts_memory_survive_cold_readback(self):
  c=sqlite3.connect(self.paths[-1]);self.addCleanup(c.close);c.execute('PRAGMA journal_mode=WAL')
  c.execute('INSERT INTO retained VALUES(?)',('committed WAL value',));c.commit()
  before=self.paths[-1].read_bytes();proof=B.hub_restore(self.archive(),self.directory)
  self.assertEqual(proof['files']['live_trades.'+self.digest+'.sqlite3']['tables']['retained'],2)
  self.assertEqual(proof['files']['hermes.sqlite3']['tables']['messages_search'],1)
  self.assertEqual(proof['ledger_revision'],486);self.assertEqual(proof['run_id'],self.run)
  self.assertFalse(proof['global_atomic_snapshot']);self.assertTrue(proof['exchange_reconciliation_still_required'])
  self.assertEqual(self.paths[-1].read_bytes(),before)
 def test_missing_required_db_is_rejected_even_with_coherent_manifest(self):
  def remove(files):
   del files['hermes.sqlite3'];m=B.decode(files[B.HUB_MANIFEST]);del m['files']['hermes.sqlite3'];files[B.HUB_MANIFEST]=B.wire(m)
  with self.assertRaisesRegex(B.Refusal,'HUB_REQUIRED_DATABASES'):B.hub_restore(self.rewrite(self.archive(),remove),self.directory)
 def test_run_binding_rejects_wrong_live_namespace(self):
  with self.assertRaisesRegex(B.Refusal,'HUB_STATUS_UNKNOWN'):self.archive(lambda:{'phase':'ON'})
  with self.assertRaisesRegex(B.Refusal,'HUB_STATUS_UNKNOWN'):self.archive(lambda:{'phase':'UNKNOWN_OR_BLOCKED'})
  with sqlite3.connect(self.paths[1])as c:c.execute('UPDATE runs SET record=?',(B.wire(dict(run_id=self.run,mode='DRYRUN',package_sha256=self.digest)),))
  with self.assertRaisesRegex(B.Refusal,'HUB_RUN_BINDING'):self.archive()
 def test_changed_run_aborts_before_emitting_archive_or_touching_sources(self):
  values=iter([self.observe(),dict(run_id='different')]);out=io.BytesIO()
  with self.assertRaisesRegex(B.Refusal,'HUB_SELECTION_CHANGED'):B.hub_capture(out,self.root,self.ledger,lambda:next(values))
  self.assertEqual(out.getvalue(),b'');self.assertEqual(list((self.root/'08_backups').iterdir()),[])
 def advance_ledger_revision(self):
  original=self.ledger.read_bytes();value=B.decode(original)
  value.update(revision=value['revision']+1,history=value['history']+['legal concurrent append'])
  B.cas(self.ledger,B.wire(value),B.sha(original));return value['revision']
 def test_same_run_tail_status_can_append_ledger_without_changing_frozen_backup(self):
  original=self.ledger.read_bytes();calls=[]
  def observe():
   calls.append(True)
   if len(calls)==2:self.advance_ledger_revision()
   return self.observe()
  proof=B.hub_restore(self.archive(observe),self.directory)
  self.assertEqual(len(calls),2);self.assertEqual(B.decode(self.ledger.read_bytes())['revision'],487)
  self.assertEqual(proof['ledger_revision'],486)
  self.assertEqual(proof['files']['OPERATING_LEDGER.json']['sha256'],B.sha(original))
  self.assertEqual(proof['run_id'],self.run);self.assertFalse(proof['global_atomic_snapshot'])
 def test_same_run_ledger_append_during_sqlite_snapshot_keeps_original_revision(self):
  original=self.ledger.read_bytes();summary=B.hub_sql_summary;advanced=[]
  def summarize(path,deadline):
   result=summary(path,deadline)  # Real snapshot/integrity, then a real atomic ledger append.
   if path.name=='hermes.sqlite3'and not advanced:advanced.append(self.advance_ledger_revision())
   return result
  with patch.object(B,'hub_sql_summary',side_effect=summarize):raw=self.archive()
  proof=B.hub_restore(raw,self.directory)
  self.assertEqual(advanced,[487]);self.assertEqual(B.decode(self.ledger.read_bytes())['revision'],487)
  self.assertEqual(proof['ledger_revision'],486)
  self.assertEqual(proof['files']['OPERATING_LEDGER.json']['sha256'],B.sha(original))
  self.assertEqual(proof['run_id'],self.run);self.assertFalse(proof['global_atomic_snapshot'])
 def test_archive_escape_and_corruption_never_verify(self):
  raw=self.archive()
  with self.assertRaises(B.Refusal):B.hub_restore(self.rewrite(raw,lambda d:d.update({'../escape':b'bad'})),self.directory)
  with self.assertRaises(B.Refusal):B.hub_restore(self.rewrite(raw,lambda d:d.update({'live_trades.'+self.digest+'.sqlite3':b'not SQLite'})),self.directory)
  self.assertFalse((self.base/'escape').exists())
 def test_low_disk_and_stale_remote_snapshot_do_not_capture(self):
  with patch.object(B.os,'statvfs',return_value=SimpleNamespace(f_bavail=B.LIMITS['data'],f_frsize=1)):
   with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_SPACE_LOW'):self.archive()
  (self.root/'08_backups/.qf-state-crashed').mkdir()
  with self.assertRaisesRegex(B.Refusal,'HUB_STALE_TEMP_INSPECT'):self.archive()
 def test_concurrent_wal_writer_commits_between_backup_steps_without_entering_snapshot(self):
  source=self.paths[3];real=sqlite3.connect;committed=[]
  with real(source)as c:
   c.execute('PRAGMA journal_mode=WAL');c.execute('CREATE TABLE padding(value BLOB)')
   c.executemany('INSERT INTO padding VALUES(?)',[(b'x'*65536,)]*100)
  class Source:
   def __init__(self,c):self.c=c
   def execute(self,*a,**kw):return self.c.execute(*a,**kw)
   def close(self):self.c.close()
   def backup(self,dst,**kw):
    progress=kw['progress']
    def step(status,remaining,total):
     if remaining>0 and not committed:
      with real(source,timeout=.1)as writer:writer.execute('INSERT INTO retained VALUES(?)',('concurrent commit',))
      committed.append(True)
     return progress(status,remaining,total)
    kw['progress']=step;return self.c.backup(dst,**kw)
  def connect(*a,**kw):
   c=real(*a,**kw);return Source(c)if str(a[0])==source.as_uri()+'?mode=ro'else c
  with patch.object(B.sqlite3,'connect',side_effect=connect):proof=B.hub_restore(self.archive(),self.directory)
  self.assertEqual(committed,[True]);self.assertEqual(proof['files']['hermes.sqlite3']['tables']['retained'],1)
  with real(source)as c:self.assertEqual(c.execute('SELECT count(*) FROM retained').fetchone()[0],2)
 def test_regression_retains_old_and_rotation_keeps_old_trade_database_in_one_archive(self):
  one=B.hub_once(self.directory,self.config,self.runner(self.archive()));hub=self.directory/'hub';index=(hub/'LATEST_VERIFIED.json').read_bytes()
  self.ledger.write_bytes(B.wire({'revision':480}))
  with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):B.hub_once(self.directory,self.config,self.runner(self.archive()))
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index)
  self.ledger.write_bytes(B.wire({'revision':487}));old=self.digest;self.digest='b'*64;self.run='live-next'
  self.acknowledge_repaired_fixture_source()
  p=self.root/'14_ledgers/research_live_consumer_v1'/self.digest/'state/trades.live.sqlite';p.parent.mkdir(parents=True)
  with sqlite3.connect(p)as c:
   c.execute('CREATE TABLE retained(value TEXT)')
   for n in ('trades','orders'):c.execute('CREATE TABLE '+n+'(id INTEGER)');c.execute('INSERT INTO '+n+' VALUES(1)')
  with sqlite3.connect(self.paths[1])as c:c.execute('INSERT INTO runs VALUES(?,?)',(self.run,B.wire(dict(run_id=self.run,mode='LIVE',package_sha256=self.digest))))
  two=B.hub_once(self.directory,self.config,self.runner(self.archive()))
  self.assertIn('live_trades.'+old+'.sqlite3',two['restore']['files']);self.assertIn('live_trades.'+self.digest+'.sqlite3',two['restore']['files'])
  self.assertFalse((hub/one['archive']).exists());index=(hub/'LATEST_VERIFIED.json').read_bytes()
  with sqlite3.connect(p)as c:c.execute('DELETE FROM trades')
  with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):B.hub_once(self.directory,self.config,self.runner(self.archive()))
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index)
  with sqlite3.connect(p)as c:c.execute('INSERT INTO trades VALUES(1)')
  self.acknowledge_repaired_fixture_source()
  with sqlite3.connect(self.paths[3])as c:c.execute('DROP TABLE retained')
  with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):B.hub_once(self.directory,self.config,self.runner(self.archive()))
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index)
 def test_normal_hermes_turn_lease_release_keeps_backup_eligible(self):
  hermes=self.paths[3]
  with sqlite3.connect(hermes)as c:
   c.execute('CREATE TABLE session_turn_leases (session_id TEXT PRIMARY KEY, holder_id TEXT)')
   c.execute('INSERT INTO session_turn_leases VALUES (?,?)',('synthetic-session','original-holder'))
  before=B.hub_once(self.directory,self.config,self.runner(self.archive()))
  with sqlite3.connect(hermes)as c:
   c.execute('DELETE FROM session_turn_leases WHERE session_id=? AND holder_id=?',
      ('synthetic-session','original-holder'))
  after=B.hub_once(self.directory,self.config,self.runner(self.archive()))
  self.assertEqual(after['state'],'VERIFIED')
  previous=before['restore']['files']['hermes.sqlite3']
  current=after['restore']['files']['hermes.sqlite3']
  self.assertGreaterEqual(current['bytes'],previous['bytes'])
  self.assertEqual(previous['tables']['session_turn_leases'],1)
  self.assertEqual(current['tables']['session_turn_leases'],0)
  self.assertEqual(current['tables']['retained'],1)
  # Empty is valid after release, while a missing table changes the schema.
  pointer=self.directory/'hub'/'LATEST_VERIFIED.json'
  verified=pointer.read_bytes()
  with sqlite3.connect(hermes)as c:c.execute('DROP TABLE session_turn_leases')
  with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):
   B.hub_once(self.directory,self.config,self.runner(self.archive()))
  self.assertEqual(pointer.read_bytes(),verified)
 def test_two_generations_replace_only_the_previous_verified_replica(self):
  raw=self.archive();one=B.hub_once(self.directory,self.config,self.runner(raw));two=B.hub_once(self.directory,self.config,self.runner(raw));hub=self.directory/'hub'
  self.assertEqual(two['state'],'VERIFIED');self.assertFalse((hub/one['archive']).exists());self.assertFalse((hub/one['receipt']).exists())
  self.assertEqual(B.decode((hub/'LATEST_VERIFIED.json').read_bytes())['archive'],two['archive'])
  self.assertEqual(len(list(hub.glob('*.tar.gz'))),1)
 def retained_lease_regression(self,*,reuse_offer=False):
  hermes=self.paths[3]
  with sqlite3.connect(hermes)as c:
   c.execute('CREATE TABLE session_turn_leases (session_id TEXT PRIMARY KEY, holder_id TEXT)')
   c.execute('INSERT INTO session_turn_leases VALUES (?,?)',('synthetic-session','original-holder'))
   if reuse_offer:
    c.execute('CREATE TABLE large_fixture(content BLOB)')
    c.execute('INSERT INTO large_fixture VALUES(zeroblob(?))',(17*1048576,))
  previous=B.hub_once(self.directory,self.config,self.remote_runner())
  with sqlite3.connect(hermes)as c:c.execute('DELETE FROM session_turn_leases')
  self.ledger.write_bytes(B.wire({'revision':487}))
  original_restore=B.hub_restore
  def old_restore(*args,**kwargs):
   proof=original_restore(*args,**kwargs)
   before=previous['restore']['files']['hermes.sqlite3']['tables']
   after=proof['files']['hermes.sqlite3']['tables']
   B.need(not any(before.get(key,0)>0 and after.get(key,0)==0 for key in before),'HUB_SOURCE_REGRESSED_INSPECT')
   return proof
  with patch.object(B,'hub_restore',side_effect=old_restore):
   with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):
    B.hub_once(self.directory,self.config,self.remote_runner())
  hub=self.directory/'hub'
  inspect=B.decode((hub/'RUN_STATE.json').read_bytes())
  self.assertEqual((inspect['state'],inspect['reason'],inspect['transfer_schema']),
                   ('INSPECT_REQUIRED','HUB_SOURCE_REGRESSED_INSPECT',2 if reuse_offer else 1))
  return previous,hub,inspect
 def test_retained_full_regression_resumes_original_cold_restore_without_recapture(self):
  self.check_retained_full_regression()
 def test_retained_full_regression_with_reuse_offer_never_reconstructs(self):
  self.check_retained_full_regression(reuse_offer=True)
 def check_retained_full_regression(self,*,reuse_offer=False):
  previous,hub,inspect=self.retained_lease_regression(reuse_offer=reuse_offer)
  run=inspect['run_id'];remote=inspect['remote'];partial=hub/(run+'.partial')
  raw=partial.read_bytes();inspection=(hub/'RUN_STATE.json').read_bytes()
  self.assertEqual(remote,dict(schema=1,run_id=run,bytes=len(raw),sha256=B.sha(raw)))
  proof=B.hub_restore(raw,hub)
  self.ledger.write_bytes(B.wire({'revision':488}))
  runner=self.remote_runner()
  def cleanup_only(argv,**kwargs):
   self.assertEqual(self.request(kwargs),dict(run=run,action='cleanup',expected=remote))
   return runner(argv,**kwargs)
  result=B.hub_once(self.directory,self.config,cleanup_only)
  self.assertEqual(result['archive'],run+'.tar.gz')
  self.assertEqual(result['restore'],proof)
  self.assertEqual(result['restore']['ledger_revision'],487)
  self.assertEqual(result['restore']['files']['hermes.sqlite3']['tables']['session_turn_leases'],0)
  self.assertEqual((hub/result['archive']).read_bytes(),raw)
  receipt=B.decode((hub/result['receipt']).read_bytes())
  self.assertEqual(receipt['source_regression_inspect_sha256'],B.sha(inspection))
  self.assertEqual(B.decode((hub/'LATEST_VERIFIED.json').read_bytes())['archive'],result['archive'])
  self.assertFalse(partial.exists());self.assertFalse((hub/previous['archive']).exists())
  self.assertEqual(runner.snapshots,[])
  self.assertEqual([call['action']for call in runner.calls],['cleanup'])
 def test_retained_compact_regression_is_not_reconstructed(self):
  previous=self.large_hermes_replica();hub=self.directory/'hub'
  real_restore=B.hub_restore
  def old_failure(*args,**kwargs):
   self.assertIsNotNone(kwargs.get('reuse_hermes'))
   real_restore(*args,**kwargs)
   raise B.Refusal('HUB_SOURCE_REGRESSED_INSPECT')
  with patch.object(B,'hub_restore',side_effect=old_failure):
   with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):
    B.hub_once(self.directory,self.config,self.remote_runner())
  state=hub/'RUN_STATE.json';index=hub/'LATEST_VERIFIED.json'
  inspection=B.decode(state.read_bytes())
  self.assertEqual(inspection['transfer_schema'],2)
  partial=hub/(inspection['run_id']+'.partial')
  original={path:path.read_bytes()for path in (state,index,partial,hub/previous['archive'],hub/previous['receipt'])}
  with patch.object(B,'hub_remote_call',side_effect=AssertionError('compact original stays in place')):
   with self.assertRaisesRegex(B.Refusal,'HUB_ARCHIVE_FILES'):
    B.hub_once(self.directory,self.config)
  self.assertEqual({path:path.read_bytes()for path in original},original)
 def test_retained_full_regression_rejects_corruption_or_conflict_and_preserves_previous(self):
  previous,hub,inspect=self.retained_lease_regression()
  run=inspect['run_id'];partial=hub/(run+'.partial')
  state=hub/'RUN_STATE.json';index=hub/'LATEST_VERIFIED.json'
  initial={path:path.read_bytes()for path in (state,index,hub/previous['archive'],hub/previous['receipt'])}
  raw=partial.read_bytes()
  with patch.object(B,'hub_remote_call',side_effect=AssertionError('same archive is inspected locally')):
   for conflict in (hub/(run+'.tar.gz'),hub/'LATEST_VERIFIED.json.tmp',hub/'RUN_STATE.json.tmp'):
    B.exclusive(conflict,b'conflicting original')
    with self.assertRaisesRegex(B.Refusal,'HUB_RETAINED_ARCHIVE_SCOPE'):
     B.hub_once(self.directory,self.config)
    self.assertEqual(conflict.read_bytes(),b'conflicting original')
    conflict.unlink()
   receipt=hub/(run+'.verified.json');B.exclusive(receipt,b'conflicting original')
   with self.assertRaisesRegex(B.Refusal,'HUB_RETAINED_RECEIPT_CHANGED'):
    B.hub_once(self.directory,self.config)
   self.assertEqual(receipt.read_bytes(),b'conflicting original')
   receipt.unlink()
   broken=bytes([raw[0]^1])+raw[1:];partial.write_bytes(broken)
   with patch.object(B,'hub_restore',side_effect=AssertionError('unverified archive was parsed')):
    with self.assertRaisesRegex(B.Refusal,'HUB_PARTIAL_CHANGED'):
     B.hub_once(self.directory,self.config)
   self.assertEqual(partial.read_bytes(),broken)
  self.assertEqual({path:path.read_bytes()for path in initial},initial)
 def test_retained_full_regression_reapplies_original_ledger_guard(self):
  raw=self.archive();previous=B.hub_once(self.directory,self.config,self.runner(raw))
  self.ledger.write_bytes(B.wire({'revision':480}))
  with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):
   B.hub_once(self.directory,self.config,self.runner(self.archive()))
  hub=self.directory/'hub';state=hub/'RUN_STATE.json';index=hub/'LATEST_VERIFIED.json'
  inspect=B.decode(state.read_bytes());partial=hub/(inspect['run_id']+'.partial')
  original={path:path.read_bytes()for path in (state,index,partial,hub/previous['archive'],hub/previous['receipt'])}
  with patch.object(B,'hub_remote_call',side_effect=AssertionError('regressed original stays in place')):
   with self.assertRaisesRegex(B.Refusal,'HUB_SOURCE_REGRESSED_INSPECT'):
    B.hub_once(self.directory,self.config)
  self.assertEqual({path:path.read_bytes()for path in original},original)
 def test_retained_regression_detects_same_length_mutation_during_promotion_cas(self):
  self.check_late_retained_archive_change(in_place=True)
 def test_retained_regression_detects_identical_bytes_on_a_replacement_inode(self):
  self.check_late_retained_archive_change(in_place=False)
 def check_late_retained_archive_change(self,*,in_place):
  previous,hub,inspect=self.retained_lease_regression()
  run=inspect['run_id'];partial=hub/(run+'.partial');final=hub/(run+'.tar.gz')
  state=hub/'RUN_STATE.json';index=hub/'LATEST_VERIFIED.json'
  originals={path:path.read_bytes()for path in (index,hub/previous['archive'],hub/previous['receipt'])}
  raw=partial.read_bytes();original_inode=partial.stat().st_ino
  broken=bytes([raw[0]^1])+raw[1:]if in_place else raw
  real_cas=B.cas
  def change_during_state_cas(path,body,expected):
   answer=real_cas(path,body,expected)
   if path==state and B.decode(body)['state']=='PROMOTING':
    if in_place:partial.write_bytes(broken)
    else:
     replacement=hub/'replacement';B.exclusive(replacement,broken);os.replace(replacement,partial)
   return answer
  with patch.object(B,'cas',side_effect=change_during_state_cas):
   with patch.object(B,'hub_remote_call',side_effect=AssertionError('late mutation stays local')):
    with self.assertRaisesRegex(B.Refusal,'HUB_RETAINED_ARCHIVE_CHANGED'):
     B.hub_once(self.directory,self.config)
    with self.assertRaisesRegex(B.Refusal,'HUB_PRIOR_UNKNOWN_INSPECT_ONLY'):
     B.hub_once(self.directory,self.config)
  self.assertEqual({path:path.read_bytes()for path in originals},originals)
  self.assertEqual(final.read_bytes(),broken)
  self.assertEqual(final.stat().st_ino==original_inode,in_place)
  if in_place:self.assertFalse(partial.exists())
  else:self.assertEqual(partial.stat().st_ino,final.stat().st_ino)
  self.assertTrue((hub/(run+'.verified.json')).exists())
  self.assertEqual(B.decode(state.read_bytes())['state'],'PROMOTING')
 def test_retained_regression_never_clobbers_a_late_final_name(self):
  previous,hub,inspect=self.retained_lease_regression()
  run=inspect['run_id'];partial=hub/(run+'.partial');final=hub/(run+'.tar.gz')
  index=hub/'LATEST_VERIFIED.json';state=hub/'RUN_STATE.json'
  paths=(index,partial,hub/previous['archive'],hub/previous['receipt'])
  originals={path:path.read_bytes()for path in paths}
  real_link,real_rename=os.link,os.rename
  conflicting=b'late original at final name'
  def arrive_at_promotion(operation):
   def call(source,target,*args,**kwargs):
    if (Path(source),Path(target))==(partial,final):
     self.assertEqual(B.decode(state.read_bytes())['state'],'PROMOTING')
     B.exclusive(final,conflicting)
    return operation(source,target,*args,**kwargs)
   return call
  with patch.object(B.os,'link',side_effect=arrive_at_promotion(real_link)), \
       patch.object(B.os,'rename',side_effect=arrive_at_promotion(real_rename)), \
       patch.object(B,'hub_remote_call',side_effect=AssertionError('conflict must stay local')):
   with self.assertRaisesRegex(B.Refusal,'HUB_RETAINED_FINAL_CONFLICT'):
    B.hub_once(self.directory,self.config)
   with self.assertRaisesRegex(B.Refusal,'HUB_PRIOR_UNKNOWN_INSPECT_ONLY'):
    B.hub_once(self.directory,self.config)
  self.assertEqual({path:path.read_bytes()for path in paths},originals)
  self.assertEqual(final.read_bytes(),conflicting)
  self.assertTrue((hub/(run+'.verified.json')).exists())
 def test_retained_regression_rechecks_exact_receipt_left_before_state_cas(self):
  previous,hub,inspect=self.retained_lease_regression(reuse_offer=True)
  run=inspect['run_id'];state=hub/'RUN_STATE.json';index=hub/'LATEST_VERIFIED.json'
  receipt=hub/(run+'.verified.json');partial=hub/(run+'.partial')
  old_raw=(hub/previous['archive']).read_bytes();pending=state.read_bytes();pointer=index.read_bytes()
  real_cas=B.cas
  def interrupted_before_state_cas(path,body,expected):
   if path==state and B.decode(body)['state']=='PROMOTING':
    raise OSError('synthetic stop after exact receipt write')
   return real_cas(path,body,expected)
  with patch.object(B,'cas',side_effect=interrupted_before_state_cas):
   with patch.object(B,'hub_remote_call',side_effect=AssertionError('known receipt retries locally')):
    with self.assertRaisesRegex(OSError,'stop after exact receipt'):
     B.hub_once(self.directory,self.config)
  self.assertEqual(state.read_bytes(),pending)
  self.assertEqual(index.read_bytes(),pointer)
  self.assertEqual((hub/previous['archive']).read_bytes(),old_raw)
  self.assertFalse((hub/(run+'.tar.gz')).exists())
  receipt_raw=receipt.read_bytes();receipt_inode=receipt.stat().st_ino
  partial_raw=partial.read_bytes();runner=self.remote_runner()
  with patch.object(B,'hub_restore',wraps=B.hub_restore)as cold_restore:
   answer=B.hub_once(self.directory,self.config,runner)
  self.assertEqual(cold_restore.call_count,1)
  self.assertEqual(answer['archive'],run+'.tar.gz')
  self.assertEqual((hub/answer['archive']).read_bytes(),partial_raw)
  self.assertEqual((receipt.read_bytes(),receipt.stat().st_ino),(receipt_raw,receipt_inode))
  self.assertEqual([call['action']for call in runner.calls],['cleanup'])
 def large_hermes_replica(self):
  with sqlite3.connect(self.paths[3])as db:
   db.execute('CREATE TABLE large_fixture(content BLOB)')
   db.execute('INSERT INTO large_fixture VALUES(zeroblob(?))',(17*1048576,))
  backup=self.remote_runner()
  first=B.hub_once(self.directory,self.config,backup)
  self.assertNotIn('reuse_hermes',backup.calls[0])
  return first

 def test_current_hermes_matches_prior_and_complete_replica_restores_independently(self):
  previous=self.large_hermes_replica();hub=self.directory/'hub';remote=self.remote_runner()
  self.ledger.write_bytes(B.wire({'revision':487}))
  result=B.hub_once(self.directory,self.config,remote)
  self.assertEqual(len(remote.snapshots),1)
  self.assertEqual(result['restore']['ledger_revision'],487)
  receipt=B.decode((hub/result['receipt']).read_bytes())
  self.assertEqual(receipt['transfer']['reused_members'],['hermes.sqlite3'])
  self.assertEqual(receipt['transfer']['sha256'],remote.calls[-1]['expected']['sha256'])
  self.assertLess(receipt['transfer']['bytes'],(hub/result['archive']).stat().st_size)
  self.assertNotEqual(receipt['transfer']['sha256'],receipt['archive_sha256'])
  self.assertFalse((hub/previous['archive']).exists())
  with (hub/result['archive']).open('rb')as source:
   self.assertEqual(B.hub_restore(source,hub),result['restore'])
  self.assertEqual(list(hub.glob('*.partial')),[])
  self.assertEqual(list(hub.glob('.hub-complete-*')),[])

 def test_changed_hermes_snapshot_falls_back_to_full_transfer(self):
  first=self.large_hermes_replica()
  with sqlite3.connect(self.paths[3])as db:
   db.execute("UPDATE retained SET value='new event'")
  remote=self.remote_runner();result=B.hub_once(self.directory,self.config,remote)
  self.assertIn('reuse_hermes',remote.calls[0])
  receipt=B.decode((self.directory/'hub'/result['receipt']).read_bytes())
  self.assertEqual(receipt['transfer']['reused_members'],[])
  self.assertEqual(receipt['transfer']['sha256'],receipt['archive_sha256'])
  self.assertNotEqual(first['restore']['files']['hermes.sqlite3']['sha256'],
                      result['restore']['files']['hermes.sqlite3']['sha256'])

 def test_interrupted_compact_transfer_keeps_old_replica_and_original_capture(self):
  first=self.large_hermes_replica()
  state,remote=self.interrupted_transfer()
  hub=self.directory/'hub';old=(hub/'LATEST_VERIFIED.json').read_bytes()
  prefix=(hub/(state['run_id']+'.partial')).read_bytes()
  self.assertIn('reuse_hermes',state)
  self.assertEqual(state['transfer_schema'],2)
  with sqlite3.connect(self.paths[3])as db:
   db.execute("UPDATE retained SET value='too late for original capture'")
  result=B.hub_once(self.directory,self.config,remote)
  receipt=B.decode((hub/result['receipt']).read_bytes())
  reads=[r for r in remote.calls if r['action']=='read']
  self.assertEqual(len(remote.snapshots),1)
  self.assertEqual((reads[-1]['offset'],reads[-1]['prefix']),(len(prefix),B.sha(prefix)))
  self.assertEqual(receipt['transfer']['reused_members'],['hermes.sqlite3'])
  self.assertEqual(first['restore']['files']['hermes.sqlite3']['sha256'],
                   result['restore']['files']['hermes.sqlite3']['sha256'])
  self.assertNotEqual((hub/'LATEST_VERIFIED.json').read_bytes(),old)

 def test_existing_full_receipt_resumes_without_reuse_even_with_large_prior(self):
  self.large_hermes_replica()
  hub=self.directory/'hub';run='e'*32
  remote=B.hub_remote_archive(run,'prepare',root=self.root,ledger=self.ledger,observe=self.observe)
  source=self.root/'08_backups'/('.qf-transfer-'+run)/'archive.tar.gz'
  prefix=source.read_bytes()[:83]
  B.exclusive(hub/(run+'.partial'),prefix)
  state=hub/'RUN_STATE.json';old=B.read_file(state,524288)
  B.cas(state,B.wire(dict(state='TRANSFERRING',run_id=run,transfer_schema=1,remote=remote)),B.sha(old))
  runner=self.remote_runner()
  result=B.hub_once(self.directory,self.config,runner)
  self.assertEqual(runner.snapshots,[])
  self.assertEqual(runner.calls[0]['offset'],len(prefix))
  self.assertEqual(result['sha256'],remote['sha256'])

 def test_invalid_reuse_keeps_last_verified_full_archive(self):
  first=self.large_hermes_replica();hub=self.directory/'hub'
  index=(hub/'LATEST_VERIFIED.json').read_bytes()
  def alter(members):
   members.pop('hermes.sqlite3')
   manifest=B.decode(members[B.HUB_MANIFEST])
   manifest['files']['hermes.sqlite3']['sha256']='a'*64
   members[B.HUB_MANIFEST]=B.wire(manifest)
  wrong=self.rewrite(self.archive(),alter)
  with self.assertRaisesRegex(B.Refusal,'HUB_REUSED_MEMBER_CHANGED'):
   B.hub_once(self.directory,self.config,self.runner(wrong))
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index)
  self.assertEqual(B.hub_archive_pin(hub/first['archive']),first['sha256'])

 def test_failed_read_keeps_previous_and_saves_the_actual_stderr(self):
  raw=self.archive();one=B.hub_once(self.directory,self.config,self.runner(raw));hub=self.directory/'hub';index=(hub/'LATEST_VERIFIED.json').read_bytes()
  with self.assertRaisesRegex(B.Refusal,'HUB_CAPTURE_FAILED'):B.hub_once(self.directory,self.config,self.runner(b'partial',2))
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index);self.assertTrue((hub/one['archive']).is_file())
  self.assertEqual((hub/'capture.stderr.raw').read_bytes(),b'SYNTHETIC_CAPTURE_FAILURE')
  def timeout(*a,**kw):raise subprocess.TimeoutExpired(a[0],kw['timeout'],stderr=b'partial SSH diagnostic')
  with self.assertRaisesRegex(B.Refusal,'HUB_CAPTURE_TIMEOUT'):B.hub_once(self.directory,self.config,timeout)
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index)
  self.assertEqual((hub/'capture.stderr.raw').read_bytes(),b'partial SSH diagnostic')
 def test_existing_cli_runs_sources_independently_and_inspect_is_local(self):
  args=['--agent-plist',str(self.base/'agent.plist'),'--backup-dir',str(self.directory),'--hub-ssh-config',str(self.config)]
  for state in ('VERIFIED','WAIT_BUSY','WAIT_DEPENDENCY','FAILED','INSPECT_REQUIRED'):
   with self.subTest(state=state),patch.object(B,'notify_failure'),patch.object(B,'once',return_value={'state':state}),patch.object(B,'hub_once',return_value={'state':'VERIFIED'})as hub,contextlib.redirect_stdout(io.StringIO())as out:
    self.assertEqual(B.main(['--once']+args),0 if state=='VERIFIED'else 2)
    hub.assert_called_once_with(self.directory,self.config)
    printed=json.loads(out.getvalue());self.assertEqual(printed['state'],state);self.assertEqual(printed['hub']['state'],'VERIFIED')
  with patch.object(B,'notify_failure'),patch.object(B,'once',side_effect=B.Refusal('MAC_SPACE_LOW')),patch.object(B,'hub_once',return_value={'state':'VERIFIED'})as hub,contextlib.redirect_stdout(io.StringIO())as out:
   self.assertEqual(B.main(['--once']+args),2);hub.assert_called_once_with(self.directory,self.config)
  self.assertEqual(json.loads(out.getvalue())['reason'],'MAC_SPACE_LOW')
  self.archive();B.hub_once(self.directory,self.config,self.runner(self.archive()))
  with patch.object(B,'inspect_backup',return_value={'state':'INSPECTED_NO_WRITE'}),patch.object(B,'hub_once')as hub,contextlib.redirect_stdout(io.StringIO())as out:
   self.assertEqual(B.main(['--inspect']+args),0);hub.assert_not_called()
  self.assertEqual(json.loads(out.getvalue())['hub']['RUN_STATE.json']['state'],'VERIFIED')
 def test_both_source_failures_keep_each_run_and_notify_before_next_capture(self):
  mini_run='a'*32;hub_run='b'*32;events=[];sent=[]
  def mini(*a,**kw):
   events.append('mini');B.phase_stderr(self.directory,mini_run,'capture',B.stderr_diagnostic(b'mini original',2))
   return dict(state='FAILED',reason='CAPTURE_FAILED',run_id=mini_run)
  def hub(*a):
   events.append('hub');folder=B.private_dir(self.directory/'hub')
   B.phase_stderr(folder,hub_run,'capture',B.stderr_diagnostic(b'hub original',2))
   error=B.Refusal('HUB_CAPTURE_FAILED');error.backup_run_id=hub_run;raise error
  def notify(*a,**kw):
   source=self.directory/'hub'if 'HUB_CAPTURE_FAILED'in json.loads(kw['input'])['body']else self.directory
   saved=B.decode((source/'LAST_FAILURE.json').read_bytes());events.append('notify '+saved['source'])
   sent.append((saved,(source/'LAST_FAILURE.stderr.raw').read_bytes()))
   number=len(sent);return subprocess.CompletedProcess([],0,B.wire(dict(id=number,html_url='https://github.com/aba415319ming/quant-fabric/issues/412#issuecomment-'+str(number))),b'')
  with patch.object(B,'once',side_effect=mini),patch.object(B,'hub_once',side_effect=hub),patch.object(B.subprocess,'run',side_effect=channel_runner(notify)),contextlib.redirect_stdout(io.StringIO())as out:
   self.assertEqual(B.main(['--once','--agent-plist',str(self.base/'agent.plist'),'--backup-dir',str(self.directory),'--hub-ssh-config',str(self.config),'--alert-gh','/existing/gh']),2)
  self.assertEqual(events,['mini','notify mini','hub','notify hub'])
  self.assertEqual([(x['source'],x['run_id'],raw)for x,raw in sent],[('mini',mini_run,b'mini original'),('hub',hub_run,b'hub original')])
  result=json.loads(out.getvalue());self.assertNotEqual(result['state'],'VERIFIED')
  for source,run,reason in [('mini',mini_run,'CAPTURE_FAILED'),('hub',hub_run,'HUB_CAPTURE_FAILED')]:
   self.assertEqual(result[source]['run_id'],run);self.assertEqual(result[source]['reason'],reason);self.assertEqual(result[source]['alarm_delivery'],'DELIVERED')
  self.assertEqual((self.directory/'capture.stderr.raw').read_bytes(),b'mini original')
  self.assertEqual((self.directory/'hub/capture.stderr.raw').read_bytes(),b'hub original')
 def test_unknown_publication_keeps_both_and_does_not_recapture(self):
  raw=self.archive();one=B.hub_once(self.directory,self.config,self.runner(raw));real=B.cas;hub=self.directory/'hub'
  def unknown(path,body,expected):
   result=real(path,body,expected)
   if Path(path)==hub/'LATEST_VERIFIED.json':raise OSError('after atomic pointer replacement')
   return result
  with patch.object(B,'cas',side_effect=unknown),self.assertRaises(OSError):B.hub_once(self.directory,self.config,self.runner(raw))
  self.assertTrue((hub/one['archive']).exists());self.assertEqual(len(list(hub.glob('*.tar.gz'))),2)
  with patch.object(B,'hub_remote_call',side_effect=AssertionError('unknown publication must inspect first')):
   with self.assertRaisesRegex(B.Refusal,'HUB_PRIOR_UNKNOWN_INSPECT_ONLY'):B.hub_once(self.directory,self.config,self.runner(raw))

 def remote_runner(self,interrupt=None):
  calls=[];snapshots=[];capture=B.hub_capture
  def call(argv,**kw):
   request=self.request(kw);calls.append(dict(request));action=request['action']
   def counted(*a,**k):snapshots.append(True);return capture(*a,**k)
   with patch.object(B,'hub_capture',side_effect=counted):
    if interrupt and interrupt(request,kw):
     raise subprocess.TimeoutExpired(argv,kw['timeout'],stderr=b'SYNTHETIC_LINK_INTERRUPTED')
    value=B.hub_remote_archive(**request,root=self.root,ledger=self.ledger,observe=self.observe,
     out=kw['stdout']if action=='read'else None)
   return subprocess.CompletedProcess(argv,0,stdout=b''if value is None else B.wire(value),stderr=b'')
  call.calls=calls;call.snapshots=snapshots;return call
 def interrupted_transfer(self):
  seen=[]
  def cut(request,kw):
   if request['action']!='read'or seen:return False
   path=self.root/'08_backups'/('.qf-transfer-'+request['run'])/'archive.tar.gz'
   raw=path.read_bytes();kw['stdout'].write(raw[:len(raw)//2]);seen.append(True);return True
  runner=self.remote_runner(cut)
  with self.assertRaisesRegex(B.Refusal,'HUB_TRANSFER_TIMEOUT'):B.hub_once(self.directory,self.config,runner)
  state=B.decode((self.directory/'hub/RUN_STATE.json').read_bytes())
  self.assertEqual(state['state'],'TRANSFERRING')
  return state,runner
 def test_interrupted_prefix_resumes_same_snapshot_without_duplicate_append(self):
  previous=B.hub_once(self.directory,self.config,self.runner(self.archive()))
  hub=self.directory/'hub';index=(hub/'LATEST_VERIFIED.json').read_bytes()
  state,runner=self.interrupted_transfer();run=state['run_id'];partial=hub/(run+'.partial');prefix=partial.read_bytes()
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),index)
  # A newer live row must not replace the immutable interrupted snapshot.
  with sqlite3.connect(self.paths[-1])as c:c.execute('INSERT INTO trades VALUES(2)')
  result=B.hub_once(self.directory,self.config,runner)
  self.assertEqual(len(runner.snapshots),1)
  self.assertEqual(result['restore']['files']['live_trades.'+self.digest+'.sqlite3']['tables']['trades'],1)
  self.assertEqual(result['archive'],run+'.tar.gz');self.assertEqual((hub/result['archive']).read_bytes()[:len(prefix)],prefix)
  reads=[r for r in runner.calls if r['action']=='read'];self.assertEqual([r['offset']for r in reads],[0,len(prefix)])
  self.assertFalse((hub/previous['archive']).exists());self.assertFalse((self.root/'08_backups'/('.qf-transfer-'+run)).exists())
 def test_remote_change_or_local_prefix_change_is_refused_before_append(self):
  for mutate_remote in (True,False):
   with self.subTest(remote=mutate_remote):
    state,runner=self.interrupted_transfer();run=state['run_id'];hub=self.directory/'hub'
    partial=hub/(run+'.partial');source=self.root/'08_backups'/('.qf-transfer-'+run)/'archive.tar.gz'
    target=source if mutate_remote else partial
    with target.open('r+b')as out:first=out.read(1);out.seek(0);out.write(bytes([first[0]^1]))
    before=partial.read_bytes()
    with self.assertRaisesRegex(B.Refusal,'HUB_REMOTE_CHANGED'if mutate_remote else'HUB_PARTIAL_CHANGED'):
     B.hub_once(self.directory,self.config,runner)
    self.assertEqual(partial.read_bytes(),before)
    self.assertEqual(B.decode((hub/'RUN_STATE.json').read_bytes())['state'],'INSPECT_REQUIRED')
    # Each subtest is an independently acknowledged corrupt fixture, not an automatic production retry.
    self.acknowledge_repaired_fixture_source()
 def test_lost_prepare_receipt_inspects_same_completed_remote_object(self):
  completed=[]
  def cut(request,kw):
   if request['action']!='prepare'or completed:return False
   B.hub_remote_archive(**request,root=self.root,ledger=self.ledger,observe=self.observe)
   completed.append(request['run']);return True
  runner=self.remote_runner(cut)
  with self.assertRaisesRegex(B.Refusal,'HUB_CAPTURE_TIMEOUT'):B.hub_once(self.directory,self.config,runner)
  result=B.hub_once(self.directory,self.config,runner);self.assertEqual(len(runner.snapshots),1)
  self.assertEqual(result['archive'],completed[0]+'.tar.gz')
 def test_bounded_attempt_keeps_received_prefix_for_original_next_schedule(self):
  state,runner=self.interrupted_transfer();run=state['run_id'];partial=self.directory/'hub'/(run+'.partial')
  before=partial.read_bytes();calls=len(runner.calls)
  with patch.object(B.time,'monotonic',side_effect=[0,4501]):
   pending=B.hub_once(self.directory,self.config,runner)
  self.assertEqual(pending['state'],'TRANSFER_PENDING');self.assertEqual(pending['run_id'],run)
  self.assertEqual(pending['received_bytes'],len(before));self.assertEqual(len(runner.calls),calls)
  self.assertEqual(partial.read_bytes(),before);self.assertEqual(len(runner.snapshots),1)
  self.assertEqual(B.hub_once(self.directory,self.config,runner)['state'],'VERIFIED')
 def test_budget_timeout_with_progress_yields_and_next_schedule_restores_same_archive(self):
  previous=B.hub_once(self.directory,self.config,self.runner(self.archive()));hub=self.directory/'hub'
  retained={name:(hub/name).read_bytes()for name in ('LATEST_VERIFIED.json',previous['archive'],previous['receipt'])}
  failure=hub/'LAST_FAILURE.json';failure.write_bytes(b'original failure retained');original=failure.read_bytes()
  state,normal=self.interrupted_transfer();run=state['run_id'];partial=hub/(run+'.partial');before=partial.read_bytes()
  def budget(argv,**kw):
   request=self.request(kw);self.assertEqual(request['action'],'read')
   self.assertEqual((request['run'],request['offset'],request['prefix']),(run,len(before),B.sha(before)))
   source=self.root/'08_backups'/('.qf-transfer-'+run)/'archive.tar.gz';raw=source.read_bytes()
   kw['stdout'].write(raw[len(before):len(before)+(len(raw)-len(before))//2])
   raise subprocess.TimeoutExpired(argv,kw['timeout'],stderr=b'SYNTHETIC_BUDGET_END')
  with patch.object(B.time,'monotonic',side_effect=[0,4438.5,4500]):
   pending=B.hub_once(self.directory,self.config,budget)
  saved=B.decode((hub/'RUN_STATE.json').read_bytes());received=partial.read_bytes()
  self.assertEqual((pending['state'],pending['run_id'],pending['received_bytes']),('TRANSFER_PENDING',run,len(received)))
  self.assertGreater(len(received),len(before));self.assertEqual(saved['state'],'TRANSFERRING')
  self.assertNotIn('reason',saved);self.assertEqual(saved['remote'],state['remote']);self.assertTrue(pending['previous_verified_retained'])
  self.assertEqual({name:(hub/name).read_bytes()for name in retained},retained);self.assertEqual(failure.read_bytes(),original)
  diagnostic=B.decode((hub/'capture.stderr.json').read_bytes())
  self.assertEqual((diagnostic['exception_type'],diagnostic['timeout_seconds']),('TimeoutExpired',61.5))
  self.assertEqual((hub/'capture.stderr.raw').read_bytes(),b'SYNTHETIC_BUDGET_END')
  result=B.hub_once(self.directory,self.config,normal)
  reads=[r for r in normal.calls if r['action']=='read'];self.assertEqual((reads[-1]['offset'],reads[-1]['prefix']),(len(received),B.sha(received)))
  self.assertEqual((result['state'],result['archive'],result['sha256']),('VERIFIED',run+'.tar.gz',state['remote']['sha256']))
  self.assertEqual(result['restore']['state'],'RESTORE_VERIFIED');self.assertEqual(len(normal.snapshots),1)
  self.assertEqual((hub/result['archive']).read_bytes()[:len(received)],received);self.assertFalse((hub/previous['archive']).exists())
  self.assertEqual(failure.read_bytes(),original)
 def test_budget_yield_does_not_hide_early_stalled_invalid_or_remote_failures(self):
  for case in ('early','per_call','wrong_timeout','stalled','over_archive','over_chunk','replaced','ssh','missing'):
   with self.subTest(case=case):
    self.directory=self.base/('backups-'+case);self.directory.mkdir(mode=0o700)
    state,_=self.interrupted_transfer();hub=self.directory/'hub';run=state['run_id'];partial=hub/(run+'.partial')
    offset=partial.stat().st_size
    if case=='over_chunk':
     state['remote']['bytes']=offset+16*1048576+2;(hub/'RUN_STATE.json').write_bytes(B.wire(state))
    def fail(argv,**kw):
     out=kw['stdout'];out.write(b'x'if case!='stalled'else b'')
     if case in ('over_archive','over_chunk'):out.truncate(state['remote']['bytes']+1 if case=='over_archive'else offset+16*1048576+1)
     if case=='replaced':partial.rename(partial.with_suffix('.original'));partial.write_bytes(b'replacement')
     if case in ('ssh','missing'):
      return subprocess.CompletedProcess(argv,2,b'',B.wire(dict(code='HUB_REMOTE_MISSING'))if case=='missing'else b'SYNTHETIC_SSH_FAILURE')
     raise subprocess.TimeoutExpired(argv,900 if case=='wrong_timeout'else kw['timeout'],stderr=b'SYNTHETIC_TIMEOUT')
    code='HUB_REMOTE_MISSING'if case=='missing'else'HUB_CAPTURE_FAILED'if case=='ssh'else'HUB_TRANSFER_TIMEOUT'
    with patch.object(B.time,'monotonic',side_effect=[0,3500 if case=='per_call'else 4438.5,4499 if case=='early'else 4500]):
     with self.assertRaisesRegex(B.Refusal,code):B.hub_once(self.directory,self.config,fail)
    self.assertEqual(B.decode((hub/'RUN_STATE.json').read_bytes())['reason'],code)
 def test_lost_cleanup_receipt_is_reconciled_before_new_capture(self):
  seen=[]
  def cut(request,kw):
   if request['action']!='cleanup'or seen:return False
   B.hub_remote_archive(**request,root=self.root,ledger=self.ledger,observe=self.observe)
   seen.append(request['run']);return True
  runner=self.remote_runner(cut);first=B.hub_once(self.directory,self.config,runner)
  self.assertEqual(first['state'],'VERIFIED');self.assertEqual(first['remote_cleanup'],'PENDING_SAME_RUN')
  saved=B.decode((self.directory/'hub/RUN_STATE.json').read_bytes())
  self.assertTrue(saved['remote_cleanup_pending']);at=len(runner.calls)
  self.assertEqual(B.hub_once(self.directory,self.config,runner)['state'],'VERIFIED')
  self.assertEqual(runner.calls[at]['action'],'cleanup');self.assertEqual(runner.calls[at]['run'],seen[0])
  self.assertEqual(runner.calls[at+1]['action'],'prepare');self.assertEqual(len(runner.snapshots),2)
 def test_partial_cleanup_resumes_same_run_before_new_capture(self):
  for filename in ('archive.tar.gz','archive.json','backup.lock'):
   with self.subTest(interrupted_before=filename):
    normal=Path.unlink;interrupted=[];runner=self.remote_runner()
    def fail_once(path,*a,**kw):
     if path.name==filename and path.parent.name.startswith('.qf-transfer-')and not interrupted:
      interrupted.append(path.parent);raise OSError('synthetic cleanup interruption')
     return normal(path,*a,**kw)
    with patch.object(Path,'unlink',fail_once):first=B.hub_once(self.directory,self.config,runner)
    self.assertEqual(first['state'],'VERIFIED');self.assertEqual(first['remote_cleanup'],'PENDING_SAME_RUN')
    saved=B.decode((self.directory/'hub/RUN_STATE.json').read_bytes());run=saved['run_id'];at=len(runner.calls)
    self.assertTrue(saved['remote_cleanup_pending']);self.assertTrue(interrupted[0].is_dir())
    self.assertEqual(B.hub_once(self.directory,self.config,runner)['state'],'VERIFIED')
    self.assertEqual((runner.calls[at]['action'],runner.calls[at]['run']),('cleanup',run))
    self.assertEqual(runner.calls[at+1]['action'],'prepare');self.assertEqual(len(runner.snapshots),2)
    self.assertFalse(interrupted[0].exists())
 def test_residual_cleanup_refuses_unbound_descriptor_and_unknown_objects(self):
  run='c'*32;pin=B.hub_remote_archive(run,'prepare',root=self.root,ledger=self.ledger,observe=self.observe)
  folder=self.root/'08_backups'/('.qf-transfer-'+run);meta=folder/'archive.json';original=meta.read_bytes()
  (folder/'archive.tar.gz').unlink()
  for changed,code in ((dict(pin,run_id='a'*32),'HUB_REMOTE_PIN_REQUIRED'),(dict(pin,sha256='0'*64),'HUB_REMOTE_CHANGED')):
   with self.assertRaisesRegex(B.Refusal,code):
    B.hub_remote_archive(run,'cleanup',expected=changed,root=self.root)
   self.assertEqual(meta.read_bytes(),original)
  for name in ('archive.partial','unknown'):
   extra=folder/name;B.exclusive(extra,b'keep')
   with self.assertRaisesRegex(B.Refusal,'HUB_REMOTE_EXTRA_INSPECT'):
    B.hub_remote_archive(run,'cleanup',expected=pin,root=self.root)
   self.assertEqual(extra.read_bytes(),b'keep');self.assertEqual(meta.read_bytes(),original);extra.unlink()
  self.assertEqual(B.hub_remote_archive(run,'cleanup',expected=pin,root=self.root)['state'],'CLEANED')
  self.assertFalse(folder.exists())
 def test_known_capture_failure_retries_same_run_and_preserves_previous_archive(self):
  previous=B.hub_remote_archive('8'*32,'prepare',root=self.root,ledger=self.ledger,observe=self.observe)
  archive=self.root/'08_backups'/('.qf-transfer-'+'8'*32)/'archive.tar.gz'
  original=archive.read_bytes();database=self.paths[-1].read_bytes();self.paths[-1].unlink()
  run='9'*32;folder=self.root/'08_backups'/('.qf-transfer-'+run)
  with self.assertRaises(FileNotFoundError):
   B.hub_remote_archive(run,'prepare',root=self.root,ledger=self.ledger,observe=self.observe)
  self.assertFalse((folder/'archive.partial').exists());self.assertFalse((folder/'archive.json').exists())
  self.assertEqual(archive.read_bytes(),original);self.assertEqual(B.hub_archive_pin(archive),previous['sha256'])
  # Repair only the fixture's missing source; no empty archive can pass restore.
  self.paths[-1].write_bytes(database)
  result=B.hub_remote_archive(run,'prepare',root=self.root,ledger=self.ledger,observe=self.observe)
  with (folder/'archive.tar.gz').open('rb')as raw:proof=B.hub_restore(raw,self.directory)
  self.assertEqual(proof['run_id'],self.run);self.assertEqual(result['sha256'],B.hub_archive_pin(folder/'archive.tar.gz'))
  self.assertEqual(archive.read_bytes(),original)
 def test_failed_capture_never_unlinks_a_replaced_partial_or_masks_original_error(self):
  run='7'*32;folder=self.root/'08_backups'/('.qf-transfer-'+run);failure=OSError('original capture error')
  def interrupted(stream,*args):
   stream.write(b'original unfinished bytes');stream.flush()
   (folder/'archive.partial').rename(folder/'unknown-original')
   (folder/'archive.partial').write_bytes(b'unknown replacement')
   raise failure
  with patch.object(B,'hub_capture',side_effect=interrupted):
   with self.assertRaises(OSError)as caught:
    B.hub_remote_archive(run,'prepare',root=self.root,ledger=self.ledger,observe=self.observe)
  self.assertIs(caught.exception,failure)
  self.assertEqual((folder/'archive.partial').read_bytes(),b'unknown replacement')
  self.assertEqual((folder/'unknown-original').read_bytes(),b'original unfinished bytes')
 def test_remote_active_or_incomplete_capture_is_never_deleted_or_restarted(self):
  run='d'*32;folder=B.private_dir(self.root/'08_backups'/('.qf-transfer-'+run));partial=folder/'archive.partial'
  B.exclusive(partial,b'original incomplete bytes')
  with B.backup_lock(folder),self.assertRaisesRegex(B.Refusal,'BACKUP_LOCK_BUSY'):
   B.hub_remote_archive(run,'prepare',root=self.root,ledger=self.ledger,observe=self.observe)
  with patch.object(B,'hub_capture',side_effect=AssertionError('no recapture')):
   with self.assertRaisesRegex(B.Refusal,'HUB_REMOTE_CAPTURE_INCOMPLETE_INSPECT'):
    B.hub_remote_archive(run,'prepare',root=self.root,ledger=self.ledger,observe=self.observe)
  self.assertEqual(partial.read_bytes(),b'original incomplete bytes')
 def test_complete_wrong_hash_keeps_previous_verified_archive(self):
  raw=self.archive();one=B.hub_once(self.directory,self.config,self.runner(raw))
  hub=self.directory/'hub';before=(hub/'LATEST_VERIFIED.json').read_bytes();normal=self.runner(raw)
  def corrupt(argv,**kw):
   if self.request(kw)['action']=='read':
    kw['stdout'].write(bytes([raw[0]^1])+raw[1:]);return subprocess.CompletedProcess(argv,0,b'',b'')
   return normal(argv,**kw)
  with self.assertRaisesRegex(B.Refusal,'HUB_PARTIAL_CHANGED'):B.hub_once(self.directory,self.config,corrupt)
  self.assertEqual((hub/'LATEST_VERIFIED.json').read_bytes(),before);self.assertTrue((hub/one['archive']).exists())
 def test_remote_helper_is_standalone_and_restores_real_archive(self):
  run='e'*32
  source=B.hub_helper_source(dict(run=run,action='prepare'))
  source=source.replace("root=Path('/opt/quant-fabric')",'root=Path('+repr(str(self.root))+')')
  source=source.replace("ledger=Path('/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json')",'ledger=Path('+repr(str(self.ledger))+')')
  source=source.replace("before=observe();run=before.get('run_id')","observe=lambda:"+repr(self.observe())+";before=observe();run=before.get('run_id')")
  # The isolated child owns its interpreter and cannot inherit the fixture.
  source=("import os\nfrom types import SimpleNamespace\n_REAL_STATVFS = os.statvfs\n"
          +inspect.getsource(backup_fixture_statvfs)+"\nos.statvfs = backup_fixture_statvfs\n"+source)
  result=subprocess.run([sys.executable,'-I','-S','-B','-'],input=source.encode(),capture_output=True,timeout=15)
  self.assertEqual(result.returncode,0,result.stderr.decode());pin=B.decode(result.stdout)
  path=self.root/'08_backups'/('.qf-transfer-'+run)/'archive.tar.gz'
  self.assertEqual(B.hub_archive_pin(path),pin['sha256'])
  with path.open('rb')as raw:proof=B.hub_restore(raw,self.directory)
  self.assertEqual(proof['run_id'],self.run);self.assertEqual(proof['ledger_revision'],486)
  self.assertNotIn('credentials_file',proof['files']);self.assertNotIn('host_key_path',source)

 def test_hub_failure_cli_reports_actual_alarm_receipt(self):
  args=['--once','--agent-plist',str(self.base/'agent.plist'),'--backup-dir',str(self.directory),
        '--hub-ssh-config',str(self.config),'--alert-gh','/existing/gh']
  receipt=B.wire(dict(id=123,html_url='https://github.com/aba415319ming/quant-fabric/issues/412#issuecomment-123'))
  for delivered in (True,False):
   with self.subTest(delivered=delivered):
    failure=self.directory/'hub/LAST_FAILURE.json'
    if failure.exists():failure.unlink()
    response=subprocess.CompletedProcess([],0 if delivered else 1,receipt if delivered else b'',b'');send=Mock(return_value=response)
    with patch.object(B,'once',return_value={'state':'VERIFIED'}),patch.object(B,'hub_once',side_effect=B.Refusal('HUB_CAPTURE_TIMEOUT')),patch.object(B.subprocess,'run',side_effect=channel_runner(send)),contextlib.redirect_stdout(io.StringIO())as out:
     self.assertEqual(B.main(args),2)
    saved=B.decode(failure.read_bytes());printed=json.loads(out.getvalue())
    self.assertEqual(printed['reason'],'HUB_CAPTURE_TIMEOUT')
    self.assertEqual(printed['alarm_delivery'],saved['alarm_delivery'])
    self.assertEqual(printed['alarm_delivery'],'DELIVERED'if delivered else'UNKNOWN')
    self.assertEqual(send.call_count,1)
  with patch.object(B,'once',side_effect=B.Refusal('MAC_SPACE_LOW')),patch.object(B,'record_failure',side_effect=OSError('cannot persist')),patch.object(B,'hub_once',return_value={'state':'VERIFIED'})as hub,contextlib.redirect_stdout(io.StringIO())as out:
   self.assertEqual(B.main(args),2)
  hub.assert_called_once_with(self.directory,self.config)
  self.assertEqual(json.loads(out.getvalue())['alarm_delivery'],'UNKNOWN')


if __name__=='__main__':unittest.main()
