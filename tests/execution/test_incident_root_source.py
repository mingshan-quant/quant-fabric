"""Synthetic provider tests; no Root records, keys, service or network access.
The public fixed filename is not activation without protected Root artifacts.
"""
import copy, json, os, sqlite3, tempfile, unittest
from contextlib import ExitStack, closing
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from executor import keyless_test_incident_root_source_v1 as P
class ProviderTests(unittest.TestCase):
 def test_00_entry_loader_requires_actual_provider_bytes(self):
  from executor import keyless_test_incident_v1 as K
  self.assertEqual(P.sha(Path(P.__file__).read_bytes()),K.ROOT_PROVIDER_SHA256)
 def test_00_real_SQLite_BLOB_record_is_decoded(self):
  from executor import keyless_test_incident_v1 as K
  value={'package_sha256':'098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1','mode':'DRYRUN'}
  with sqlite3.connect(':memory:')as c:
   c.execute('CREATE TABLE source(record BLOB)')
   c.execute('INSERT INTO source VALUES(?)',(json.dumps(value,separators=(',',':')).encode(),))
   raw=c.execute('SELECT record FROM source').fetchone()[0]
  self.assertIsInstance(raw,bytes);self.assertEqual(K.parsed(raw),value)
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(dir=os.environ.get("R41_PROVIDER_TEST_TMPDIR"));self.addCleanup(self.temp.cleanup);self.base=Path(self.temp.name).resolve()
  self.stack=ExitStack();self.addCleanup(self.stack.close);self.stack.enter_context(patch.object(P,'BASE',self.base))
  self.stack.enter_context(patch.object(P,'stopped098_reference',return_value=None))
  self.uid=os.getuid();self.c=None
 def db(self,name='sample.db',wal=False):
  path=self.base/name;c=sqlite3.connect(path)
  if wal:c.execute('PRAGMA journal_mode=WAL')
  c.execute('CREATE TABLE things(id INTEGER PRIMARY KEY,value BLOB)')
  c.execute('INSERT INTO things VALUES(1,?)',(b'\x00\xff',));c.commit()
  return path,c
 def test_01_fixed_name_does_not_bypass_Root_or_missing_protected_pin(self):
  self.assertEqual(P.DESCRIPTOR_PIN_NAME,P.PIN_NAME)
  with patch.object(P.os,'geteuid',return_value=1000):
   with self.assertRaisesRegex(P.SourceError,'NOT_FROZEN'):P.build_root_provider(object(),{})
  control=self.base/'synthetic-control';control.mkdir();control.chmod(0o555)
  consumer=SimpleNamespace(directory=self.base,db=self.base/'consumer.sqlite3')
  original_lstat=Path.lstat
  def simulated_root_directory(path,*args,**kwargs):
   value=original_lstat(path,*args,**kwargs)
   return SimpleNamespace(st_mode=value.st_mode,st_uid=0) if path==control else value
  # Only a private directory's metadata is simulated as Root-owned. The real
  # missing pin read is still attempted, and cannot return a provider.
  with patch.object(P,'CONTROL',control),patch.object(P.os,'geteuid',return_value=0),patch.object(Path,'lstat',simulated_root_directory):
   with self.assertRaises(FileNotFoundError):P.build_root_provider(consumer,{})
  self.assertFalse((control/P.PIN_NAME).exists())
  self.assertFalse(consumer.db.exists())
 def test_02_protected_file_checks_pin_symlink_and_mode(self):
  p=self.base/'f';p.write_bytes(b'original');p.chmod(0o600)
  good={'bytes':8,'sha256':P.sha(b'original')}
  self.assertEqual(P.protected(p,owner=self.uid,pin=good,private=True),b'original')
  p.write_bytes(b'changed!')
  with self.assertRaisesRegex(P.SourceError,'source_pin'):P.protected(p,owner=self.uid,pin=good)
  q=self.base/'link';q.symlink_to(p)
  with self.assertRaisesRegex(P.SourceError,'physical'):P.protected(q,owner=self.uid)
  p.chmod(0o666)
  with self.assertRaisesRegex(P.SourceError,'protection'):P.protected(p,owner=self.uid)
 def test_03_DELETE_reads_no_sidecar_and_typed_blob_is_not_string(self):
  p,c=self.db();c.close();before=set(self.base.iterdir())
  with P.readonly_db(p,self.uid)as ro:dump=P.dump_connection(ro)
  self.assertEqual(set(self.base.iterdir()),before)
  self.assertEqual(dump['tables']['things'][0]['value'],{'sqlite_blob_hex':'00ff'})
  self.assertNotEqual(P.sha(P.post_bytes(dump)),P.sha(P.post_bytes({'schema':dump['schema'],'tables':{'things':[{'id':1,'value':'00ff'}]}})))
 def test_04_quiet_WAL_header_no_WAL_uses_immutable_without_creation(self):
  p,c=self.db(wal=True);c.close()
  self.assertFalse(Path(str(p)+'-wal').exists());before=p.read_bytes();names=set(self.base.iterdir())
  with P.readonly_db(p,self.uid,historical_quiet=True)as ro:self.assertEqual(ro.execute('SELECT count(*)FROM things').fetchone()[0],1)
  self.assertEqual(p.read_bytes(),before);self.assertEqual(set(self.base.iterdir()),names)
 def test_05_live_WAL_header_without_WAL_is_not_immutable(self):
  p,c=self.db(wal=True);c.close();before=set(self.base.iterdir())
  with self.assertRaisesRegex(P.SourceError,'live_WAL_missing'):
   with P.readonly_db(p,self.uid):pass
  self.assertEqual(set(self.base.iterdir()),before)
 def test_06_existing_WAL_is_read_and_missing_SHM_rejected(self):
  p,c=self.db(wal=True)
  try:
   with P.readonly_db(p,self.uid,historical_quiet=True)as ro:self.assertEqual(ro.execute('SELECT count(*)FROM things').fetchone()[0],1)
   q=self.base/'copied.db';q.write_bytes(p.read_bytes());Path(str(q)+'-wal').write_bytes(Path(str(p)+'-wal').read_bytes())
   with self.assertRaisesRegex(P.SourceError,'existing_SHM'):
    with P.readonly_db(q,self.uid,historical_quiet=True):pass
   self.assertFalse(Path(str(q)+'-shm').exists())
  finally:c.close()
 def test_07_quiet_source_change_during_read_is_rejected(self):
  p,c=self.db(wal=True);c.close()
  with self.assertRaisesRegex(P.SourceError,'immutable_changed'):
   with P.readonly_db(p,self.uid,historical_quiet=True):
    Path(str(p)+'-wal').write_bytes(b'fixture-not-a-real-WAL')
 def root_fixture(self):
  c=sqlite3.connect(self.base/'consumer.sqlite3')
  c.executescript('CREATE TABLE runs(digest TEXT,run_id TEXT,status TEXT,prepared_at TEXT,record TEXT);CREATE TABLE account_gate_scope(scope TEXT,body TEXT);CREATE TABLE account_gate_intents(body TEXT);CREATE TABLE order_events(body TEXT);')
  oldids={'dry-'+str(i)*32 for i in range(6)}
  for i,r in enumerate(sorted(oldids)):c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(str(i)*64,r,'STOPPED','2026-10-26T01:00:00Z','{}'))
  c.execute('INSERT INTO account_gate_scope VALUES(?,?)',('TEST','{"held":50,"day_halt":true}'));c.commit()
  before=P.dump_connection(c);provider=P.RootProvider.__new__(P.RootProvider);provider.warm=False;provider.inactive=None;provider.stopped098=None
  provider.hids=oldids;provider.record={'run_id':'dry-'+'a'*32,'package_sha256':'a'*64}
  provider.ref={'root_consumer_database':{'schema':before['schema'],'POST_logical_sha256':P.sha(P.post_bytes(before))}}
  c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',('a'*64,provider.record['run_id'],'RUNNING','2026-10-26T02:00:00Z','{}'));c.commit()
  self.addCleanup(c.close);return provider,c
 def test_08_exact_complete_root_set_not_assigned_subset(self):
  p,c=self.root_fixture();p.root_projection(c)
  c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',('b'*64,'dry-'+'b'*32,'STOPPED','2026-10-26T00:00:00Z','{}'));c.commit()
  with self.assertRaisesRegex(P.SourceError,'H_union_T'):p.root_projection(c)
 def test_09_old_scope_change_no_rebase(self):
  p,c=self.root_fixture();c.execute('UPDATE account_gate_scope SET body=?',('{"held":0}',));c.commit()
  with self.assertRaisesRegex(P.SourceError,'preimage_changed'):p.root_projection(c)
 def test_10_target_delta_allowed_only_same_target_package(self):
  p,c=self.root_fixture();body={'run_id':p.record['run_id'],'package_sha256':p.record['package_sha256']}
  c.execute('INSERT INTO order_events VALUES(?)',(json.dumps(body),));c.commit();p.root_projection(c)
  c.execute('UPDATE order_events SET body=?',(json.dumps({**body,'package_sha256':'b'*64}),));c.commit()
  with self.assertRaisesRegex(P.SourceError,'target_root_event_binding'):p.root_projection(c)
 def test_11_wrong_caller_root_connection_rejects(self):
  p,c=self.root_fixture()
  with closing(sqlite3.connect(':memory:'))as other,other:
   with self.assertRaisesRegex(P.SourceError,'caller_root_connection'):p.root_projection(other)
 def capture_fixture(self):
  p=P.RootProvider.__new__(P.RootProvider);p.warm=False;p.inactive=None;p.stopped098=None;p.record={'run_id':'synthetic'};p.doc={'effective_source_commit':'a'*40,'effective_code_hashes':{}}
  at=datetime(2026,10,26,4,tzinfo=timezone.utc);p.stop_at=at-timedelta(hours=1);p.clock=lambda:at
  p.verify_sources=lambda:{};p.old_quiet=lambda:None;p.root_projection=lambda c:None;p.historical=lambda:{'fixture':'UNCHANGED'}
  p.target_runtime=lambda c,stage:{'identity':None,'loaded':False,'prepared':True,'config':{'dry_run':True,'order_types':{'stoploss_on_exchange':False}}}
  return p,SimpleNamespace(in_transaction=True),at
 def test_12_capture_cannot_label_stale_or_backwards_sampling_fresh(self):
  for delta in (21,-1):
   with self.subTest(delta=delta):
    p,c,at=self.capture_fixture();times=iter((at,at+timedelta(seconds=delta)));p.clock=lambda:next(times)
    with self.assertRaisesRegex(P.SourceError,'capture_age'):p.capture(c,p.record,'native_slot')
 def test_13_empty_arrays_only_after_all_sources_succeed(self):
  p,c,_=self.capture_fixture();facts=p.capture(c,p.record,'native_slot')
  self.assertEqual(facts['old_kernel_reappeared'],[])
  def fail():raise P.SourceError('old process reappeared')
  p.old_quiet=fail
  with self.assertRaisesRegex(P.SourceError,'reappeared'):p.capture(c,p.record,'native_slot')
 def test_14_capture_transaction_and_runtime_change_reject(self):
  p,c,_=self.capture_fixture();c.in_transaction=False
  with self.assertRaisesRegex(P.SourceError,'existing_Root_transaction'):p.capture(c,p.record,'reserve')
  c.in_transaction=True;calls=[None,{'pid':99}]
  def runtime(c,stage):return {'identity':calls.pop(0),'loaded':False,'prepared':True,'config':{'dry_run':True,'order_types':{'stoploss_on_exchange':False}}}
  p.target_runtime=runtime
  with self.assertRaisesRegex(P.SourceError,'runtime_changed'):p.capture(c,p.record,'native_slot')
 def journal_fixture(self):
  p=P.RootProvider.__new__(P.RootProvider);p.warm=False;p.inactive=None;p.stopped098=None
  p.record={'run_id':'dry-'+'a'*32,'package_sha256':'a'*64}
  p.target={'client_order_id':'qf-synthetic','signal_at':'2026-10-26T04:00:00Z','pair':'ETH/USDT:USDT'}
  state=self.base/('a'*64)/'state';state.mkdir(parents=True)
  with closing(sqlite3.connect(state/'trades.dryrun.sqlite'))as c,c:
   c.executescript('CREATE TABLE trades(id);CREATE TABLE orders(id);')
  with closing(sqlite3.connect(state/'entry_attempts.sqlite3'))as c,c:
   c.executescript('CREATE TABLE signals(key,at);CREATE TABLE order_bindings(pair,order_id,signal_at,kind);CREATE TABLE account_native_requests(client_id,body,phase,order_id,reason);CREATE TABLE account_native_cancel_terminal(order_id,client_id,body);')
   schema=P.dump_connection(c)['schema']
  p.d={'target':{'journal_schema_sha256':P.sha(P.post_bytes(schema))}}
  original=P.readonly_db;read=P.protected
  self.stack.enter_context(patch.object(P,'readonly_db',side_effect=lambda path,owner,**kw:original(path,self.uid,**kw)))
  self.stack.enter_context(patch.object(P,'protected',side_effect=lambda path,*a,**kw:read(path,*a,**{**kw,'owner':self.uid})))
  return p,state
 def test_16_absent_vs_file_before_commit_are_distinct_no_invented_REQUESTED(self):
  p,state=self.journal_fixture();facts=p.target_journal();self.assertIsNone(facts['local_phase'])
  (state/'account_request.json').write_bytes(P.canonical({'schema_version':1,'intent':p.target}))
  facts=p.target_journal();self.assertEqual(facts['local_phase'],'WAIT_LOCAL_COMMIT');self.assertFalse(facts['signal_consumed'])
  with closing(sqlite3.connect(state/'entry_attempts.sqlite3'))as c,c:
   self.assertEqual(c.execute('SELECT count(*)FROM account_native_requests').fetchone()[0],0)
 def test_17_REQUESTED_and_UNKNOWN_remain_actual_readonly_phases(self):
  p,state=self.journal_fixture();(state/'account_request.json').write_bytes(P.canonical({'schema_version':1,'intent':p.target}))
  with closing(sqlite3.connect(state/'entry_attempts.sqlite3'))as c,c:
   c.execute('INSERT INTO account_native_requests VALUES(?,?,?,NULL,?)',(p.target['client_order_id'],json.dumps(p.target),'REQUESTED','fixture'))
  self.assertEqual(p.target_journal()['local_phase'],'REQUESTED')
  with closing(sqlite3.connect(state/'entry_attempts.sqlite3'))as c,c:c.execute("UPDATE account_native_requests SET phase='UNKNOWN'")
  self.assertEqual(p.target_journal()['local_phase'],'UNKNOWN')
  with closing(sqlite3.connect(state/'entry_attempts.sqlite3'))as c,c:self.assertEqual(c.execute('SELECT phase FROM account_native_requests').fetchone()[0],'UNKNOWN')
 def test_18_extra_signal_and_missing_journal_table_reject(self):
  p,state=self.journal_fixture()
  with closing(sqlite3.connect(state/'entry_attempts.sqlite3'))as c,c:c.execute('INSERT INTO signals VALUES(?,?)',('other','fixture'))
  with self.assertRaisesRegex(P.SourceError,'other_signal'):p.target_journal()
  with closing(sqlite3.connect(state/'entry_attempts.sqlite3'))as c,c:c.execute('DROP TABLE signals')
  with self.assertRaisesRegex(P.SourceError,'journal_schema'):p.target_journal()
 def test_19_mutating_native_commands_cannot_be_called(self):
  with patch.object(P.subprocess,'run')as run:
   for argv in (['/usr/bin/systemctl','start','qf-native-supervisor.service'],['/usr/sbin/iptables','-w','3','-F','OUTPUT'],['/bin/sh','-c','true']):
    with self.assertRaisesRegex(P.SourceError,'read_command_only'):P._native_read_command(argv)
   run.assert_not_called()
 def test_20_safe_commit_race_only_exact_same_target(self):
  p,c,at=self.capture_fixture()
  p.target_runtime=lambda c,stage:{'heartbeat_at':P.stamp(at),'identity':{'pid':1},'loaded':True,'prepared':True,'config':{'dry_run':True,'order_types':{'stoploss_on_exchange':False}}}
  first={'target_snapshot_sha256':'a'*64,'local_request_body':{'fixed':'target'},'local_phase':'WAIT_LOCAL_COMMIT','local_order_id':None,'signal_consumed':False,'native_dispatches':[]}
  values=iter((first,{**first,'local_phase':'REQUESTED'}));p.target_journal=lambda:next(values)
  self.assertEqual(p.capture(c,p.record,'view')['local_phase'],'REQUESTED')
  values=iter((first,{**first,'local_phase':'REQUESTED','signal_consumed':True}));p.target_journal=lambda:next(values)
  with self.assertRaisesRegex(P.SourceError,'target_changed'):p.capture(c,p.record,'view')
 def test_21_final_journal_latency_cannot_age_HB_past30_or_future(self):
  for hb_delta,tail,accept in ((-29,2,False),(-28,2,True),(1,0,False)):
   with self.subTest(hb_delta=hb_delta,tail=tail):
    p,c,at=self.capture_fixture();times=iter((at,at+timedelta(seconds=tail)));p.clock=lambda:next(times)
    p.target_runtime=lambda c,stage:{'heartbeat_at':P.stamp(at+timedelta(seconds=hb_delta)),'identity':{'pid':1},'loaded':True,'prepared':True,'config':{'dry_run':True,'order_types':{'stoploss_on_exchange':False}}}
    p.target_journal=lambda:{'target_snapshot_sha256':'a'*64,'local_request_body':None,'local_phase':None,'local_order_id':None,'signal_consumed':False,'native_dispatches':[]}
    if accept:self.assertIsNone(p.capture(c,p.record,'view')['local_phase'])
    else:
     with self.assertRaisesRegex(P.SourceError,'final_heartbeat_age'):p.capture(c,p.record,'view')
 def test_23_cgroup_GC_is_not_missing_or_masked_hierarchy(self):
  root=self.base/'cgroup';root.mkdir();unit='qf-native-dry-'+'a'*32+'.service'
  with self.assertRaisesRegex(P.SourceError,'hierarchy_unknown'):P._cgroup_members(unit,root)
  v1=root/'pids';v1.mkdir()
  with self.assertRaisesRegex(P.SourceError,'hierarchy_unknown'):P._cgroup_members(unit,root)
  (v1/'cgroup.procs').write_text('1\n');self.assertEqual(P._cgroup_members(unit,root),set())
  child=v1/'system.slice'/unit;child.mkdir(parents=True);(child/'cgroup.procs').write_text('123\n')
  nested=child/'nested';nested.mkdir();(nested/'cgroup.procs').write_text('456\n')
  self.assertEqual(P._cgroup_members(unit,root),{123,456})
  (v1/'cgroup.procs').write_text('UNKNOWN\n')
  with self.assertRaisesRegex(P.SourceError,'hierarchy_unknown'):P._cgroup_members(unit,root)
if __name__=='__main__':unittest.main(verbosity=2)

