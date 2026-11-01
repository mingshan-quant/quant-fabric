"""Synthetic retained-AF5 Root projection/inactive guard tests; no Root originals."""
import contextlib,copy,json,os,sqlite3,stat,subprocess,sys,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parents[1];sys.path.insert(0,str(HERE/'tests'))
import test_builder_only as T
from executor import freqtrade_consumer as C
F,A,P,B=T.F,T.A,T.P,T.B
OLDREC=F.record(A._ISOLATED_AF5_PACKAGE,'qfthin-isolated-20261027')
FACT702={'row':dict(digest=A._ISOLATED_AF5_PACKAGE,run_id=A._ISOLATED_AF5_RUN,status='PREPARED',prepared_at=A._ISOLATED_AF5_PREPARED,record={'sqlite_blob_hex':P.canonical(OLDREC).hex()}),
 'scope':A._isolated_scope(OLDREC),'quota':{},'paths':{}}
DIRECTORIES={'control','input','input/qf_daily_support','input/qf_daily_support/executor','input/strategies','state','state/lost+found'}
FILES={'control/entry_gate.json','input/account_gate_config.json','input/binding.json','input/config.json','input/manifest.json','input/qf_daily_support/qf_daily_readonly_support.py','input/strategies/strategy.py','state.ext4'}
FILES.update('input/qf_daily_support/executor/'+name for name in ('__init__.py','account_native_client.py','account_native_ordinary.py','daily_native_bridge.py','daily_native_intents.py','daily_probe_ctl.py'))
FACT702['paths']={name:{'directory':name in DIRECTORIES}for name in DIRECTORIES|FILES}
assert len(FACT702['paths'])==21
class Projection(F.Fixture):
 def setUp(self):
  super().setUp();self.ref702=copy.deepcopy(FACT702)
  with self.c.connect()as c:
   c.execute('DELETE FROM runs WHERE run_id=?',(self.record['run_id'],))
   self.root9=P.dump_connection(c)
   r=FACT702['row'];c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(r['digest'],r['run_id'],r['status'],r['prepared_at'],bytes.fromhex(r['record']['sqlite_blob_hex'])))
   self.root10=P.dump_connection(c)
   c.execute('INSERT INTO runs VALUES(:digest,:run_id,:status,:prepared_at,:record)',F.row(self.record,'PREPARED'))
   self.current=P.dump_connection(c)
  self.extra=contextlib.ExitStack();self.addCleanup(self.extra.close)
  self.extra.enter_context(patch.object(A,'_ISOLATED_AF5_ROOT10',F.pin(P.post_bytes(self.root10))))
  self.extra.enter_context(patch.object(B,'ROOT573_PIN',F.pin(P.post_bytes(self.root9))))
 def test_lossless_exact_ten_back_to_nine_no_original_mutation(self):
  before=copy.deepcopy(self.root10);self.assertEqual(B._af5_root10_bridge(A,P,self.root10,self.ref702),self.root9);self.assertEqual(self.root10,before)
 def test_only_current_new_prepared_removed_full_root10_retained(self):
  without,stamp=B._strip_target(P,self.current,self.record,required=True)
  self.assertEqual(without,self.root10);self.assertIsNotNone(stamp)
  self.assertEqual(B._af5_root10_bridge(A,P,without,self.ref702),self.root9)
 def test_changed_af5_blob_type_rejected(self):
  r=copy.deepcopy(self.root10);r['tables']['runs'][next(i for i,v in enumerate(r['tables']['runs'])if v['run_id']==A._ISOLATED_AF5_RUN)]['record']=P.canonical(OLDREC).decode()
  with self.assertRaisesRegex(P.SourceError,'original_Root10'):B._af5_root10_bridge(A,P,r,self.ref702)
 def test_changed_af5_status_or_prepared_time_rejected(self):
  for key,value in [('status','STOPPED'),('prepared_at','2026-10-27T06:00:00Z')]:
   r=copy.deepcopy(self.root10);next(v for v in r['tables']['runs']if v['run_id']==A._ISOLATED_AF5_RUN)[key]=value
   with self.assertRaisesRegex(P.SourceError,'original_Root10'):B._af5_root10_bridge(A,P,r,self.ref702)
 def test_extra_old_prepared_cannot_be_filtered(self):
  r=copy.deepcopy(self.current);r['tables']['runs'].append({k:P.typed(v)for k,v in F.row(F.record('e'*64),'PREPARED').items()})
  without,_=B._strip_target(P,r,self.record,required=True)
  with self.assertRaisesRegex(P.SourceError,'original_Root10'):B._af5_root10_bridge(A,P,without,self.ref702)
 def test_changed_old_financial_row_rejected(self):
  r=copy.deepcopy(self.current);r['tables']['account_gate_intents'][0]['state']='SETTLED'
  without,_=B._strip_target(P,r,self.record,required=True)
  with self.assertRaisesRegex(P.SourceError,'original_Root10'):B._af5_root10_bridge(A,P,without,self.ref702)
 def test_current_target_not_prepared_rejected(self):
  r=copy.deepcopy(self.current);next(v for v in r['tables']['runs']if v['run_id']==self.record['run_id'])['status']='STARTING'
  with self.assertRaisesRegex(P.SourceError,'new_PREPARED'):B._strip_target(P,r,self.record,required=True)
 def test_current_target_same_scope_already_initialized_rejected(self):
  r=copy.deepcopy(self.current);r['tables']['account_gate_scope'].append({'scope':A._isolated_scope(self.record),'policy_hash':'a'*64,'body':'{}'})
  with self.assertRaisesRegex(P.SourceError,'already_initialized'):B._strip_target(P,r,self.record,required=True)
 def test_runtime_root10_summary_keeps_af5_and_unknown_account_state(self):
  ref=dict(self.ref,rows=sorted(self.root10['tables']['runs'],key=lambda r:r['digest']),root_summary=A._isolated_logical_summary(self.root10))
  with self.c.connect()as c:
   c.execute('BEGIN');A._isolated_stream_root(c,self.record,ref)
   c.execute("UPDATE runs SET status='UNVERIFIED' WHERE run_id=?",(A._ISOLATED_AF5_RUN,))
   with self.assertRaisesRegex(F.ContractError,'old_root_projection'):A._isolated_stream_root(c,self.record,ref)
   c.rollback()
 def test_runtime_unknown_eleventh_old_row_refused(self):
  ref=dict(self.ref,rows=sorted(self.root10['tables']['runs'],key=lambda r:r['digest']),root_summary=A._isolated_logical_summary(self.root10))
  with self.c.connect()as c:
   c.execute('BEGIN');c.execute('INSERT INTO runs VALUES(:digest,:run_id,:status,:prepared_at,:record)',F.row(F.record('e'*64),'PREPARED'))
   with self.assertRaisesRegex(F.ContractError,'old_root_projection'):A._isolated_stream_root(c,self.record,ref)
   c.rollback()

 def test_runtime_history_guard_rechecks_af5_on_both_sides_of_kernel_same_transaction(self):
  ref=dict(self.ref,schema_version=2,rows=sorted(self.root10['tables']['runs'],key=lambda r:r['digest']),root_summary=A._isolated_logical_summary(self.root10))
  seen=[]
  def fresh(record,c):self.assertTrue(c.in_transaction);seen.append(c)
  with patch.object(A,'_isolated_reference',return_value=ref),patch.object(A,'_isolated_af5_fresh_guard',side_effect=fresh):
   with self.c.connect()as c:c.execute('BEGIN');A._isolated_history_guard(self.c,self.record,c,ref,stage='native_slot',uid=os.getuid())
  self.assertEqual(len(seen),2);self.assertIs(seen[0],seen[1])

class CurrentBridge(Projection):
 # Do not inherit Projection test methods a second time in the suite below.
 def setUp(self):
  super().setUp();self.path=self.c.db
  physical=B._physical_files(P,self.path,os.getuid());st=self.path.stat()
  facts={'physical':{str(self.path):{'':dict(bytes=st.st_size,sha256=physical[self.path.name]['sha256'],dev=st.st_dev,inode=st.st_ino),
   '-wal':{'exists':False},'-shm':{'exists':False},'-journal':{'exists':False}}}}
  self.extra.enter_context(patch.object(B,'BASE',self.root));self.extra.enter_context(patch.object(B,'_POSTSTOP675_FACTS',facts))
  self.extra.enter_context(patch.object(B,'_components',return_value=(A,P,C)))
  self.extra.enter_context(patch.object(B,'_af5_originals',return_value=self.ref702))
  self.fresh=self.extra.enter_context(patch.object(A,'_isolated_af5_fresh_guard',return_value=self.ref702))
  original=B._physical_files;self.extra.enter_context(patch.object(B,'_physical_files',side_effect=lambda p,path,owner:original(p,path,os.getuid())))
  original_ro=P.readonly_db
  self.extra.enter_context(patch.object(P,'readonly_db',side_effect=lambda path,owner,**kw:original_ro(path,os.getuid(),**kw)))
 def test_current_complete_typed_bridge_accepts_legal_prepare(self):
  result=B._af5_current_root_bridge(P,self.record);self.assertEqual(result['retained_root'],F.pin(P.post_bytes(self.root10)));self.fresh.assert_called_once()
 def test_current_changed_financial_refuses_even_with_legal_target(self):
  with self.c.connect()as c:c.execute("UPDATE account_gate_intents SET state='UNKNOWN'")
  with self.assertRaisesRegex(P.SourceError,'only_new_PREPARED_delta'):B._af5_current_root_bridge(P,self.record)
 def test_current_extra_sdk_style_table_refuses(self):
  with self.c.connect()as c:c.execute('CREATE TABLE arbitrary(x TEXT)')
  with self.assertRaisesRegex(P.SourceError,'only_new_PREPARED_delta'):B._af5_current_root_bridge(P,self.record)
 def test_current_root_replaced_inode_refuses(self):
  raw=self.path.read_bytes();self.path.unlink();self.path.write_bytes(raw)
  # Some filesystems immediately reuse the inode. Explicit different expected
  # physical identity makes this deterministic without claiming a real replay.
  B._POSTSTOP675_FACTS['physical'][str(self.path)]['']['inode']=-1
  with self.assertRaisesRegex(P.SourceError,'current_Root_identity'):B._af5_current_root_bridge(P,self.record)
 def test_current_new_wal_refuses_without_open(self):
  Path(str(self.path)+'-wal').write_bytes(b'unknown')
  with self.assertRaisesRegex(P.SourceError,'current_Root_sidecar'):B._af5_current_root_bridge(P,self.record)
 def test_current_fresh_af5_guard_failure_never_returns_bridge(self):
  self.fresh.side_effect=F.ContractError('inactive changed')
  with self.assertRaisesRegex(F.ContractError,'inactive changed'):B._af5_current_root_bridge(P,self.record)
 def test_current_change_during_fresh_guard_detected(self):
  self.fresh.side_effect=lambda *_:os.utime(self.path,ns=(self.path.stat().st_atime_ns,self.path.stat().st_mtime_ns+1))
  with self.assertRaisesRegex(P.SourceError,'current_Root_race'):B._af5_current_root_bridge(P,self.record)

class FreshFacts(Projection):
 def setUp(self):
  super().setUp();self.fact=copy.deepcopy(FACT702);self.base=self.root/A._ISOLATED_AF5_PACKAGE
  self.base.mkdir();self.proc_root=self.root/'synthetic-proc';self.proc_root.mkdir();self.proc_entries=[]
  self.raw={};self.stat_before={}
  # Preserve the exact702 path names; file bytes/owner/quota are synthetic.
  for name,want in sorted(self.fact['paths'].items(),key=lambda kv:len(Path(kv[0]).parts)):
   p=self.base/name
   if want['directory']:p.mkdir(exist_ok=True)
   else:p.write_bytes(P.canonical({'run_id':A._ISOLATED_AF5_RUN,'package_sha256':A._ISOLATED_AF5_PACKAGE,'new_entries_allowed':False})if name=='control/entry_gate.json'else b'synthetic '+name.encode())
   p.chmod(0o700 if want['directory']else 0o600);s=p.stat()
   self.fact['paths'][name]=dict(bytes=s.st_size,directory=p.is_dir(),mode=s.st_mode,nlink=s.st_nlink,sha256=None if p.is_dir()or name=='state.ext4'else P.sha(p.read_bytes()),uid=os.getuid())
  # Directory entry creation changes nlink/size; freeze after all paths exist.
  for name,want in self.fact['paths'].items():
   s=(self.base/name).stat();want.update(bytes=s.st_size,nlink=s.st_nlink)
  self.fact['gate_pin']=F.pin((self.base/'control/entry_gate.json').read_bytes())
  mount=f'1 2 7:9 / {self.base}/state rw,nosuid,nodev,noexec,relatime - ext4 /dev/loop9 rw'
  self.fact['quota'].update(mount=mount,backing=str(self.base/'state.ext4'),fs_bytes=128*1024**2)
  self.extra.enter_context(patch.object(A,'_isolated_af5_reference',return_value=self.fact));self.extra.enter_context(patch.object(P,'root_tree'))
  self.checked=self.extra.enter_context(patch.object(C.Consumer,'_check_prepared'))
  protected=P.protected
  def read(path,*args,**kw):
   if path==P.NATIVE_CONFIG:return P.canonical({'selected_package_sha256':self.record['package_sha256']})
   kw.setdefault('owner',os.getuid());return protected(path,*args,**kw)
  self.extra.enter_context(patch.object(P,'protected',side_effect=read))
  self.extra.enter_context(patch.object(A.os.path,'ismount',return_value=True))
  self.extra.enter_context(patch.object(A.os,'statvfs',return_value=SimpleNamespace(f_blocks=128*1024,f_frsize=1024)))
  self.unit=self.extra.enter_context(patch.object(P,'_unit',return_value={'LoadState':'not-found','MainPID':'0','ControlPID':'0'}))
  self.members=self.extra.enter_context(patch.object(P,'_cgroup_members',return_value=set()))
  self.query=self.extra.enter_context(patch.object(subprocess,'run',return_value=subprocess.CompletedProcess([],0,b'LoadState=not-found\nMainPID=0\nControlPID=0\n',b'')))
  def proc(path,cap=50000):
   if str(path)=='/proc/self/mountinfo':return mount.encode()
   if path.name=='backing_file':return str(self.base/'state.ext4').encode()
   if path.name=='dev':return ('7:'+path.parent.name.removeprefix('loop')).encode()
   return b''
  self.proc=self.extra.enter_context(patch.object(P,'_proc_read',side_effect=proc))
  real_iter=Path.iterdir
  self.extra.enter_context(patch.object(Path,'iterdir',lambda path:iter(self.proc_entries)if str(path)=='/proc'else real_iter(path)))
 def fresh(self):
  with self.c.connect()as c:c.execute('BEGIN');return A._isolated_af5_fresh_guard(self.record,c)
 def test_fresh_complete_exact_inactive_facts_pass_and_real_consumer_interface_called(self):
  self.assertEqual(self.fresh(),self.fact);args=self.checked.call_args.args
  self.assertEqual(args[0].directory,self.root);self.assertEqual(args[0].db,self.c.db);self.assertEqual(args[1],OLDREC)
 def test_fresh_same_af5_scope_refuses(self):
  self.record['account_gate_scope']['account_id']='qfthin-isolated-20261027'
  with self.assertRaisesRegex(F.ContractError,'distinct_target_scope'):self.fresh()
 def test_fresh_record_storage_text_instead_of_blob_refuses(self):
  with self.c.connect()as c:c.execute('UPDATE runs SET record=CAST(record AS TEXT)WHERE run_id=?',(A._ISOLATED_AF5_RUN,))
  with self.assertRaisesRegex(F.ContractError,'retained_row_changed'):self.fresh()
 def test_fresh_af5_scope_initialized_refuses(self):
  with self.c.connect()as c:c.execute('INSERT INTO account_gate_scope VALUES(?,?,?)',(self.fact['scope'],'a'*64,'{}'))
  with self.assertRaisesRegex(F.ContractError,'scope_initialized'):self.fresh()
 def test_fresh_any_af5_root_body_event_refuses(self):
  with self.c.connect()as c:c.execute('INSERT INTO order_events VALUES(?,?,?)',('x','different',P.canonical({'package_sha256':A._ISOLATED_AF5_PACKAGE})))
  with self.assertRaisesRegex(F.ContractError,'execution_or_scope'):self.fresh()
 def test_fresh_new_state_file_refuses(self):
  (self.base/'state/entry_attempts.sqlite3').write_bytes(b'x')
  with self.assertRaisesRegex(F.ContractError,'paths_changed'):self.fresh()
 def test_fresh_nested_directory_not_missed_by_file_only_scan(self):
  (self.base/'state/new_directory').mkdir()
  with self.assertRaisesRegex(F.ContractError,'paths_changed'):self.fresh()
 def test_fresh_changed_input_hash_refuses(self):
  p=self.base/'input/config.json';p.write_bytes(b'x'*p.stat().st_size)
  with self.assertRaisesRegex(P.SourceError,'source_pin'):self.fresh()
 def test_fresh_symlink_refuses(self):
  p=self.base/'input/config.json';p.unlink();p.symlink_to(self.base/'input/binding.json')
  with self.assertRaisesRegex(F.ContractError,'path_identity'):self.fresh()
 def test_fresh_live_native_refuses(self):
  self.unit.return_value['MainPID']='999'
  with self.assertRaisesRegex(F.ContractError,'native_exists'):self.fresh()
 def test_fresh_probe_unknown_refuses(self):
  self.query.return_value.returncode=1
  with self.assertRaisesRegex(F.ContractError,'probe_unknown'):self.fresh()
 def test_fresh_cgroup_members_refuses(self):
  self.members.return_value={998}
  with self.assertRaisesRegex(F.ContractError,'native_exists'):self.fresh()
 def test_fresh_backing_change_refuses(self):
  original=self.proc.side_effect;self.proc.side_effect=lambda p,cap=50000:b'/different'if p.name=='backing_file'else original(p,cap)
  with self.assertRaisesRegex(F.ContractError,'loop_backing'):self.fresh()
 def test_fresh_end_file_change_refuses(self):
  self.query.side_effect=lambda *args,**kw:(os.utime(self.base/'input/config.json',ns=(1,2))or subprocess.CompletedProcess([],0,b'LoadState=not-found\nMainPID=0\nControlPID=0\n',b''))
  with self.assertRaisesRegex(F.ContractError,'files_changed_at_tail'):self.fresh()


 def test_fresh_any_old_af5_process_token_refuses(self):
  self.proc_entries=[self.proc_root/'999'];original=self.proc.side_effect
  self.proc.side_effect=lambda p,cap=50000:A._ISOLATED_AF5_PACKAGE.encode()if p.name=='cmdline'else original(p,cap)
  with self.assertRaisesRegex(F.ContractError,'live_process'):self.fresh()
 def test_fresh_config_selecting_af5_refuses(self):
  original=P.protected
  with patch.object(P,'protected',side_effect=lambda path,*args,**kw:P.canonical({'selected_package_sha256':A._ISOLATED_AF5_PACKAGE})if path==P.NATIVE_CONFIG else original(path,*args,**kw)):
   with self.assertRaisesRegex(F.ContractError,'selected_config'):self.fresh()

 def test_namespace_mount_ids_may_change_with_identical_semantics(self):
  original=self.proc.side_effect
  def proc(path,cap=50000):
   value=original(path,cap)
   if str(path)=='/proc/self/mountinfo':return value.replace(b'1 2 ',b'777 888 ',1)
   return value
  self.proc.side_effect=proc
  self.assertEqual(self.fresh(),self.fact)
 def test_namespace_propagation_label_is_not_mount_identity(self):
  original=self.proc.side_effect
  self.proc.side_effect=lambda p,cap=50000:original(p,cap).replace(b' - ext4',b' shared:123 - ext4',1)if str(p)=='/proc/self/mountinfo'else original(p,cap)
  self.assertEqual(self.fresh(),self.fact)
 def test_mount_device_root_options_and_superblock_changes_refuse(self):
  original=self.proc.side_effect
  for old,new in [(b'7:9',b'7:10'),(b' / ',b' /other '),(b'noexec,',b''),(b'/dev/loop9',b'/dev/loop8'),(b' rw',b' ro')]:
   with self.subTest(change=(old,new)):
    self.proc.side_effect=lambda p,cap=50000:original(p,cap).replace(old,new)if str(p)=='/proc/self/mountinfo'else original(p,cap)
    with self.assertRaisesRegex(F.ContractError,'mount_changed'):self.fresh()
 def test_mount_ids_changing_during_same_guard_refuse(self):
  original=self.proc.side_effect;count=0
  def proc(path,cap=50000):
   nonlocal count
   value=original(path,cap)
   if str(path)=='/proc/self/mountinfo':
    count+=1
    if count>1:return value.replace(b'1 2 ',b'777 888 ',1)
   return value
  self.proc.side_effect=proc
  with self.assertRaisesRegex(F.ContractError,'mount_changed_at_tail'):self.fresh()
 def test_loop_backing_changes_during_guard_refuse(self):
  original=self.proc.side_effect;count=0
  def proc(path,cap=50000):
   nonlocal count
   if path.name=='backing_file':
    count+=1
    if count>1:return b'/different'
   return original(path,cap)
  self.proc.side_effect=proc
  with self.assertRaisesRegex(F.ContractError,'mount_changed_at_tail'):self.fresh()
 def test_quota_changes_at_tail_refuse(self):
  with patch.object(A.os,'statvfs',side_effect=[SimpleNamespace(f_blocks=128*1024,f_frsize=1024),SimpleNamespace(f_blocks=127*1024,f_frsize=1024)]):
   with self.assertRaisesRegex(F.ContractError,'mount_changed_at_tail'):self.fresh()

class RuntimeLoader(F.Fixture):
 def loader(self):
  ref,control,save=F.LoaderTests.loader(self)
  ref['schema_version']=2;ref['retained_prepared']=A._isolated_af5_retention(FACT702)
  ref['rows']=sorted(ref['rows']+[copy.deepcopy(FACT702['row'])],key=lambda row:row['digest'])
  save();self.ap=patch.object(A,'_isolated_af5_reference',return_value=FACT702);self.ap.start();self.addCleanup(self.ap.stop)
  return ref,control,save
 def test_exact_v2_loader_10_rows_16_SDK_databases(self):
  ref,_,_=self.loader();got=F.REAL_REFERENCE(self.c,self.record)
  self.assertEqual(got,ref);self.assertEqual(len(got['rows']),10);self.assertEqual(len(got['databases']),16)
 def test_v2_missing_retention_contract_refused(self):
  ref,_,save=self.loader();del ref['retained_prepared'];save()
  with self.assertRaisesRegex(F.ContractError,'retention_schema'):F.REAL_REFERENCE(self.c,self.record)
 def test_v2_changed_retained_af5_row_refused(self):
  ref,_,save=self.loader();next(row for row in ref['rows']if row['run_id']==A._ISOLATED_AF5_RUN)['status']='STOPPED';save()
  with self.assertRaisesRegex(F.ContractError,'retained_row_changed'):F.REAL_REFERENCE(self.c,self.record)
 def test_v2_af5_fake_database_not_admitted(self):
  ref,_,save=self.loader();ref['databases'][A._ISOLATED_AF5_RUN+'/entry_attempts.sqlite3']=copy.deepcopy(next(iter(ref['databases'].values())));save()
  with self.assertRaisesRegex(F.ContractError,'complete16'):F.REAL_REFERENCE(self.c,self.record)
 def test_v2_unknown_additional_retained_run_refused(self):
  ref,_,save=self.loader();ref['rows'].append({k:P.typed(v)for k,v in F.row(F.record('e'*64),'PREPARED').items()});save()
  with self.assertRaisesRegex(F.ContractError,'exact_retained_history'):F.REAL_REFERENCE(self.c,self.record)
 def test_v2_new_target_same_af5_scope_refused(self):
  ref,_,save=self.loader();self.record['account_gate_scope']['account_id']='qfthin-isolated-20261027';ref['target_record']=self.record;save()
  with self.assertRaisesRegex(F.ContractError,'distinct_target_scope'):F.REAL_REFERENCE(self.c,self.record)
 def test_v1_cannot_silently_keep_tenth_row(self):
  ref,_,save=self.loader();ref['schema_version']=1;ref.pop('retained_prepared');save()
  with self.assertRaisesRegex(F.ContractError,'exact_retained_history'):F.REAL_REFERENCE(self.c,self.record)

if __name__=='__main__':
 suite=unittest.TestSuite()
 for cls in(Projection,CurrentBridge,FreshFacts,RuntimeLoader):
  suite.addTests(cls(name)for name in cls.__dict__ if name.startswith('test_'))
 result=unittest.TextTestRunner(verbosity=2).run(suite);raise SystemExit(not result.wasSuccessful())
