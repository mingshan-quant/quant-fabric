"""Finite recovery negatives; no Root, mounts, firewall, systemd or real orders."""
import copy,json,os,sqlite3,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from executor import native_recovery_v1 as R,freqtrade_native_supervisor as N,account_native_root as A
from producer.contract_v1 import canonical,sha256,ContractError
from dataclasses import asdict
sys.path.insert(0,str(ROOT/'tests'))
from test_native_supervisor import limits
BOOT='aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'

class RecoveryTests(unittest.TestCase):
 def test_child_quiet_requires_observed_zero_control_pid(self):
  record={'run_id':'test-run'}
  for output,quiet in ((b'ControlPID=0\n',True),(b'ControlPID=452\n',False),(b'',False)):
   commands=[]
   def inspect(argv, **_):
    commands.append(argv)
    return types.SimpleNamespace(returncode=0,stdout=b'LoadState=loaded\nActiveState=failed\nMainPID=0\n'+output,stderr=b'')
   supervisor=N.NativeSupervisor(types.SimpleNamespace(directory=self.root),limits(),runner=inspect)
   with patch.object(A,'_isolated_source',return_value=types.SimpleNamespace(_cgroup_members=lambda _:[])),patch.object(R,'_command',return_value=types.SimpleNamespace(returncode=0,stdout=b'')):
    if quiet:self.assertTrue(R._quiet(supervisor,record)['uid_empty'])
    else:
     with self.assertRaisesRegex(ContractError,'child_not_quiet'):R._quiet(supervisor,record)
   names=next(a for a in commands[0] if a.startswith('--property=')).split('=',1)[1].split(',')
   self.assertIn('ControlPID',names)

 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
  self.cfg={'selected_package_sha256':'1'*64,'limits':asdict(limits()),'preflight':{'observed_at':'OLD'}}
 def db(self,path,sql,rows):
  with sqlite3.connect(path)as c:
   c.execute(sql)
   for statement,params in rows:c.execute(statement,params)
  path.chmod(0o600)
 def test_only_proof_can_change_immutable_configuration(self):
  fresh=copy.deepcopy(self.cfg);fresh['preflight']={'observed_at':'ACTUAL_NEW_EXECUTION'};fresh['limits']['local_preflight_sha256']='e'*64
  self.assertEqual(R.immutable_configuration(fresh),R.immutable_configuration(self.cfg))
  for key in('memory_bytes','release_root','allowed_binance_ips'):
   bad=copy.deepcopy(fresh);bad['limits'][key]='CHANGE'
   self.assertNotEqual(R.immutable_configuration(bad),R.immutable_configuration(self.cfg))
 def test_existing_nonempty_orders_and_held_rows_are_hashed_not_zeroed(self):
  path=self.root/'ledger.sqlite3'
  self.db(path,'CREATE TABLE held(id TEXT PRIMARY KEY, state TEXT, notional TEXT)',[("INSERT INTO held VALUES(?,?,?)",('intent1','UNKNOWN','42'))])
  before=R._logical_database(path,os.getuid());self.assertEqual(before['tables']['held'],1)
  self.assertEqual(R._logical_database(path,os.getuid()),before)
  with sqlite3.connect(path)as c:c.execute("UPDATE held SET state='ORDER_KNOWN'")
  self.assertNotEqual(R._logical_database(path,os.getuid()),before)
  with sqlite3.connect(path)as c:self.assertEqual(c.execute('SELECT * FROM held').fetchall(),[('intent1','ORDER_KNOWN','42')])
 def test_database_symlink_missing_required_and_orphan_wal_refused(self):
  path=self.root/'absent.sqlite';self.assertEqual(R._logical_database(path,os.getuid(),optional=True),{'absent':True})
  with self.assertRaises(ContractError):R._logical_database(path,os.getuid())
  Path(str(path)+'-wal').write_bytes(b'orphan')
  with self.assertRaises(ContractError):R._logical_database(path,os.getuid(),optional=True)
  target=self.root/'target';target.write_bytes(b'not a database');link=self.root/'link';link.symlink_to(target)
  with self.assertRaises(ContractError):R._logical_database(link,os.getuid())
 def test_history_over_old_row_and_total_byte_limits_is_streamed_without_loss(self):
  import tracemalloc
  path=self.root/'history.sqlite'
  self.db(path,'CREATE TABLE events(id INTEGER PRIMARY KEY,payload TEXT)',
          (("INSERT INTO events VALUES(?,?)",(i,'x'*2048))for i in range(9000)))
  tracemalloc.start()
  try:before=R._logical_database(path,os.getuid());peak=tracemalloc.get_traced_memory()[1]
  finally:tracemalloc.stop()
  self.assertEqual(before['tables']['events'],9000);self.assertGreater(before['logical_bytes'],16000000)
  self.assertLess(peak,1000000)
  with sqlite3.connect(path)as c:c.execute("UPDATE events SET payload='late change' WHERE id=8999")
  self.assertNotEqual(R._logical_database(path,os.getuid())['logical_sha256'],before['logical_sha256'])
  with sqlite3.connect(path)as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM events').fetchone(),(9000,))
 def test_explicit_prestart_retry_retains_original_and_refuses_any_start_or_changed_execution(self):
  work=self.root/'original';work.mkdir();cfg=dict(self.cfg,recovery_policy={'control_release_root':'old','execution_release_root':'same'})
  raw=R.encoded(cfg);loaded=b'loaded';original=b'original';record={'run_id':'same'}
  intent={'kind':R.SCHEMA,'LIVE':False,'boot_id':BOOT,'recovery_id':work.name,'run_id':'same',
          'previous_loaded':R.pin(loaded),'original_start_attempt':R.pin(original),
          'configuration_before':R.pin(raw),'policy':R.pin(R.encoded(cfg['recovery_policy']))}
  R.save(work/'INTENT.json',intent);R.save(work/'FAILED_INSPECT_ONLY.json',{'reason':'native_recovery_database_rows_bound','no_automatic_resend':True})
  newer=copy.deepcopy(cfg);newer['recovery_policy']['control_release_root']='new'
  with patch.object(N,'_read',side_effect=lambda p,*a,**k:Path(p).read_bytes()):
   retry,pin=R._prestart_retry(work,raw,newer,BOOT,loaded,original,record)
   self.assertEqual(retry.name,'original-prestart-retry');self.assertEqual(pin,R.pin((work/'INTENT.json').read_bytes()))
   newer['limits']['memory_bytes']*=2
   with self.assertRaisesRegex(ContractError,'execution_changed'):R._prestart_retry(work,raw,newer,BOOT,loaded,original,record)
   newer=copy.deepcopy(cfg);newer['preflight']={'schema':'changed'}
   with self.assertRaisesRegex(ContractError,'execution_changed'):R._prestart_retry(work,raw,newer,BOOT,loaded,original,record)
   newer=copy.deepcopy(cfg);(work/'CHILD_START_INTENT.json').write_bytes(b'unknown')
   with self.assertRaisesRegex(ContractError,'before_start'):R._prestart_retry(work,raw,newer,BOOT,loaded,original,record)
  self.assertEqual(json.loads((work/'INTENT.json').read_bytes()),intent)
 def test_recovery_entrypoint_retries_proven_prestart_once_and_never_automatically(self):
  from contextlib import ExitStack
  from dataclasses import replace
  base=self.root/('1'*64);control=base/'control';(base/'input').mkdir(parents=True);control.mkdir();(base/'state').mkdir()
  record={'package_sha256':'1'*64,'run_id':'dry-'+'2'*32,'mode':'DRYRUN',
          'freqtrade_version_required':'2026.10','account_gate_scope':{'environment':'TEST'}}
  release=self.root/'release';(release/'executor').mkdir(parents=True)
  for path in(base/'input/qf_runtime_bootstrap.py',release/'executor/freqtrade_bootstrap.py'):path.write_bytes(b'bootstrap');path.chmod(0o644)
  (base/'input/binding.json').write_bytes(N._json(record));(self.root/'single_bot.lock').touch(mode=0o600)
  original=N._json(dict(reason='CURRENT_TEST_PACKAGE',run_id=record['run_id'],package_sha256=record['package_sha256']))
  (control/'native_current_start_attempt.json').write_bytes(original)
  boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
  (base/'state/loaded_runtime.json').write_bytes(R.encoded(dict(record,freqtrade_version='2026.10',dry_run=True,exchange_credentials_present=False,pid=1,process_start_ticks=1)))
  p=dict(selected_package_sha256=record['package_sha256'],run_id=record['run_id'],record_sha256=sha256(R.encoded(record)),original_boot_id=boot,original_start_attempt=R.pin(original))
  lim=replace(limits(),release_root=str(release));cfg=dict(selected_package_sha256=record['package_sha256'],limits=asdict(lim),preflight={},recovery_policy=p)
  cfgpath=self.root/'runtime.json';cfgraw=N._json(cfg);cfgpath.write_bytes(cfgraw)
  s=types.SimpleNamespace(consumer=types.SimpleNamespace(directory=self.root,_authoritative=lambda r:r),limits=lim)
  with ExitStack()as stack:
   stack.enter_context(patch.object(N,'CONFIG',cfgpath));stack.enter_context(patch.object(N,'_read',side_effect=lambda p,*a,**k:Path(p).read_bytes()))
   stack.enter_context(patch.object(N,'_physical'));stack.enter_context(patch.object(R,'configuration_policy',return_value=p))
   for name in('_quiet','_retire_dead_definition','verify_restored_mounts','restore_firewall','_retry_reads','_gate_closed','_cas_configuration'):stack.enter_context(patch.object(R,name,return_value=None))
   snapshot=stack.enter_context(patch.object(R,'state_snapshot',side_effect=ContractError('native_recovery_database_rows_bound')))
   stack.enter_context(patch.object(R,'_fresh_proof',return_value=(lim,{},{})))
   start=stack.enter_context(patch.object(R,'_start_reserved',return_value={'verified':True}))
   with self.assertRaisesRegex(ContractError,'database_rows_bound'):R.recover_same_run(s,record)
   prior=(next((control/'native_boot_recovery').iterdir())/'FAILED_INSPECT_ONLY.json');failed=prior.read_bytes();snapshot.side_effect=None;snapshot.return_value={}
   with self.assertRaisesRegex(ContractError,'unknown_inspect_only'):R.recover_same_run(s,record)
   self.assertEqual(R.recover_same_run(s,record,prestart_configuration=cfgraw),{'verified':True})
   with self.assertRaisesRegex(ContractError,'unknown_inspect_only'):R.recover_same_run(s,record,prestart_configuration=cfgraw)
   start.assert_called_once();self.assertEqual(prior.read_bytes(),failed)
 def test_configuration_cas_preserves_every_economic_byte_projection(self):
  path=self.root/'native_runtime.json';old=R.encoded(self.cfg);path.write_bytes(old)
  new=copy.deepcopy(self.cfg);new['preflight']={'observed_at':'AFTER_REAL_PROBE'};new['limits']['local_preflight_sha256']='e'*64
  with patch.object(N,'CONFIG',path),patch.object(N,'_read',side_effect=lambda p,*a,**k:Path(p).read_bytes()):R._cas_configuration(old,new)
  self.assertEqual(R.encoded(R.immutable_configuration(json.loads(path.read_bytes()))),R.encoded(R.immutable_configuration(self.cfg)))
  bad=copy.deepcopy(new);bad['limits']['state_bytes']*=2
  with patch.object(N,'CONFIG',path),patch.object(N,'_read',side_effect=lambda p,*a,**k:Path(p).read_bytes()),self.assertRaises(ContractError):R._cas_configuration(path.read_bytes(),bad)
  self.assertEqual(R.encoded(json.loads(path.read_bytes())),R.encoded(new))
 def test_configuration_cas_unknown_does_not_overwrite_newer_file(self):
  path=self.root/'native_runtime.json';path.write_bytes(b'newer')
  with patch.object(N,'CONFIG',path),patch.object(N,'_read',side_effect=lambda p,*a,**k:Path(p).read_bytes()),self.assertRaisesRegex(ContractError,'cas_changed'):R._cas_configuration(R.encoded(self.cfg),self.cfg)
  self.assertEqual(path.read_bytes(),b'newer')
 def test_same_boot_requires_previous_executed_TEST_child_and_new_generation(self):
  record={'package_sha256':'1'*64,'run_id':'dry-'+'2'*32,'freqtrade_version_required':'2026.10'}
  loaded={'package_sha256':record['package_sha256'],'run_id':record['run_id'],'freqtrade_version':'2026.10','dry_run':True,'exchange_credentials_present':False,'pid':20,'process_start_ticks':123}
  raw=R.encoded(loaded);key=R._recovery_id(BOOT,BOOT,raw,record)
  self.assertEqual(R._recovery_id(BOOT,BOOT,raw,record),key)
  # Successful next child replaces its own loaded receipt; unchanged failed
  # attempts retain the same key and cannot create another exclusive work dir.
  path=self.root/key;path.mkdir()
  with self.assertRaises(FileExistsError):(self.root/R._recovery_id(BOOT,BOOT,raw,record)).mkdir()
  next_raw=R.encoded(dict(loaded,process_start_ticks=124))
  self.assertNotEqual(R._recovery_id(BOOT,BOOT,next_raw,record),key)
  with self.assertRaisesRegex(ContractError,'same_boot_loaded'):R._recovery_id(BOOT,BOOT,None,record)
  for change in ({'run_id':'other'},{'freqtrade_version':'2026.9'},{'freqtrade_version':'2026.11'},{'dry_run':False},{'exchange_credentials_present':True},{'pid':0}):
   with self.assertRaises(ContractError):R._recovery_id(BOOT,BOOT,R.encoded(dict(loaded,**change)),record)
  other='11111111-2222-3333-4444-555555555555'
  self.assertEqual(R._recovery_id(other,BOOT,None,record),other)
 def test_same_boot_probe_names_and_state_tokens_differ_per_fault_generation(self):
  s=types.SimpleNamespace(limits=limits());record={'package_sha256':'1'*64,'run_id':'dry-'+'2'*32};names=[];tokens=[]
  with patch.object(A,'_isolated_source',return_value=types.SimpleNamespace(_cgroup_members=lambda name:[])):
   for generation in ('a'*16,'b'*16):
    execute=R._probe_tools(s,record,BOOT,0,generation)
    values=dict(zip(execute.__code__.co_freevars,[c.cell_contents for c in execute.__closure__]))
    names.append(values['PROBE_UNIT']);tokens.append(values['LOW_PROBE'])
  self.assertNotEqual(names[0],names[1]);self.assertNotEqual(tokens[0],tokens[1])
 def test_wrong_test_run_and_record_cannot_arm_recovery(self):
  record={'package_sha256':'2'*64,'run_id':'dry-'+'2'*32,'mode':'LIVE','freqtrade_version_required':'2026.10','account_gate_scope':{'environment':'TEST'}}
  p={'selected_package_sha256':'1'*64,'run_id':record['run_id'],'record_sha256':sha256(R.encoded(record)),'original_boot_id':BOOT}
  s=types.SimpleNamespace(consumer=types.SimpleNamespace(_authoritative=lambda r:record))
  with patch.object(N,'_read',return_value=R.encoded(self.cfg)),patch.object(R,'configuration_policy',return_value=p),patch.object(R,'_command')as command:
   with self.assertRaisesRegex(ContractError,'same_prepared_TEST'):R.recover_same_run(s,record)
  command.assert_not_called()
 def test_probe_is_same_boot_unique_and_has_no_worker_or_strategy(self):
  s=types.SimpleNamespace(limits=limits());record={'package_sha256':'1'*64,'run_id':'dry-'+'2'*32}
  with patch.object(A,'_isolated_source',return_value=types.SimpleNamespace(_cgroup_members=lambda name:[])):
   for i in(0,1):
    execute=R._probe_tools(s,record,BOOT,i)
    values=dict(zip(execute.__code__.co_freevars,[c.cell_contents for c in execute.__closure__]))
    # The executable probe helper is fixed to one own unit and caller-derived
    # boot token; this is still a harmless probe, not a strategy execution.
    self.assertIn('probe_argv',values)
  self.assertIn('native_control_owner',R._LOW_PROBE);
  self.assertNotIn('class Worker',R._LOW_PROBE);self.assertIn('NO_STRATEGY_NO_ORDERS_NO_PROMOTION',R._LOW_PROBE)
 def test_dead_definition_reset_only_after_quiet_and_once(self):
  record={'run_id':'dry-'+'2'*32};s=types.SimpleNamespace(_inspect=Mock(return_value=None))
  quiet={'unit':{'ActiveState':'failed','MainPID':'0'},'cgroup_empty':True,'uid_empty':True}
  with patch.object(R,'_quiet',return_value=quiet),patch.object(R,'_record_command')as command:
   R._retire_dead_definition(s,record,self.root)
  command.assert_called_once_with(self.root,'retire-dead-definition',['/usr/bin/systemctl','reset-failed','qf-native-'+record['run_id']+'.service'])
  self.assertTrue((self.root/'DEAD_DEFINITION_RETIRED.json').is_file())
 def test_live_writer_or_unknown_reset_cannot_be_retried(self):
  record={'run_id':'dry-'+'2'*32};s=types.SimpleNamespace(_inspect=Mock())
  with patch.object(R,'_quiet',side_effect=ContractError('live')),patch.object(R,'_record_command')as command:
   with self.assertRaises(ContractError):R._retire_dead_definition(s,record,self.root)
  command.assert_not_called()
  with patch.object(R,'_quiet',return_value={'unit':{'ActiveState':'failed'}}),patch.object(R,'_record_command',side_effect=OSError('unknown'))as command:
   with self.assertRaises(OSError):R._retire_dead_definition(s,record,self.root)
  self.assertEqual(command.call_count,1);s._inspect.assert_not_called()
 def test_absent_unit_does_not_receive_reset(self):
  with patch.object(R,'_quiet',return_value={'unit':None}),patch.object(R,'_record_command')as command:
   R._retire_dead_definition(object(),{'run_id':'dry-'+'2'*32},self.root)
  command.assert_not_called()
 def test_readiness_retries_are_bounded_and_never_send(self):
  work=self.root/'retry';work.mkdir();s=types.SimpleNamespace(_firewall=Mock(side_effect=ContractError('missing')),limits=limits())
  with patch.object(R.time,'sleep')as sleep,patch.object(R,'_command')as command:
   with self.assertRaises(ContractError):R._retry_reads(s,work)
  self.assertEqual(s._firewall.call_count,3);self.assertEqual(sleep.call_count,2);command.assert_not_called();self.assertEqual(len(list(work.iterdir())),3)
 def test_missing_quiescence_never_retries_probe_or_publishes_proof(self):
  work=self.root/'probe';work.mkdir();s=types.SimpleNamespace(plan=lambda r:{'plan_sha256':'a'*64},limits=limits())
  execute=Mock(side_effect=RuntimeError('unknown probe'))
  with patch.object(R,'_probe_tools',return_value=execute),patch.object(R.time,'sleep')as sleep:
   with self.assertRaisesRegex(ContractError,'probe_unknown_inspect_only'):R._fresh_proof(s,{},work,BOOT,{}, {})
  self.assertEqual(execute.call_count,1);sleep.assert_not_called();self.assertFalse((work/'RESULT.json').exists())
 def test_unchanged_existing_firewall_is_read_only(self):
  s=types.SimpleNamespace(_firewall=Mock(),limits=limits())
  with patch.object(R.os,'readlink',return_value='host-net'),patch.object(R,'_command')as command:result=R.restore_firewall(s,self.root)
  self.assertEqual(result['state'],'EXISTING_ORIGINAL_POLICY_VERIFIED');command.assert_not_called()
 def test_changed_existing_firewall_is_never_flushed_or_replaced(self):
  s=types.SimpleNamespace(_firewall=Mock(side_effect=ContractError('bad')),limits=limits())
  def run(argv,**kw):return types.SimpleNamespace(returncode=0,stdout=b'-N EXISTING\n',stderr=b'')
  with patch.object(R.os,'readlink',return_value='host-net'),patch.object(R,'_command',side_effect=run),patch.object(R,'_record_command')as writes:
   with self.assertRaises(ContractError):R.restore_firewall(s,self.root)
  writes.assert_not_called()

 def test_parent_private_mount_cannot_substitute_for_host_pid1_mount(self):
  s=types.SimpleNamespace(consumer=types.SimpleNamespace(directory=self.root),limits=limits())
  target=self.root/'official';target.mkdir()
  policy={'readonly_mounts':[{'kind':'bind','target':str(target),'root':'/sub'}], 'state_image_bytes':128*1024**2}
  actual={'type':'overlay','source':'overlay','flags':['ro'],'super':['lowerdir=original']}
  from test_r55_ft10_execution import binding
  with patch.object(N,'_official_readonly',side_effect=lambda p,root,**k:p),patch.object(R.os.path,'ismount',return_value=True),patch.object(R,'_unique_mount',side_effect=[actual,dict(actual,source='other')]),patch.object(R,'_command')as command:
   with self.assertRaisesRegex(ContractError,'only_in_parent_namespace'):R.verify_restored_mounts(s,binding(),policy,self.root)
  command.assert_not_called()
 def test_firewall_cannot_restore_in_private_network_namespace(self):
  s=types.SimpleNamespace(limits=limits(),_firewall=Mock())
  with patch.object(R.os,'readlink',side_effect=['private-net','pid1-net']),patch.object(R,'_command')as command:
   with self.assertRaisesRegex(ContractError,'host_network_namespace'):R.restore_firewall(s,self.root)
  s._firewall.assert_not_called();command.assert_not_called()
 def test_native_evidence_encoding_exact_no_lf_and_strict_duplicates_nonfinite(self):
  obj={'null':None,'native_real':1.25,'unicode':'日本'}
  self.assertEqual(R.encoded(obj),json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode())
  self.assertEqual(R._parse(R.encoded(obj)),obj)
  for raw in (b'{"x":1,"x":2}',b'{"x":NaN}',b'{"x":Infinity}'):
   with self.assertRaises(ContractError):R._parse(raw)
  self.assertFalse(R.encoded(obj).endswith(b'\n'))

 def test_pid1_mount_dependencies_precede_parent_and_keep_original_isolation(self):
  policy={'selected_package_sha256':'1'*64,'readonly_mounts':[
   {'kind':'overlay','target':'/opt/quant-fabric/06_services/freqtrade/official-fixed/rootfs','lowerdirs':[{'path':'/var/lib/containers/storage/overlay/'+('a'*64)+'/diff'}]},
   {'kind':'bind','target':'/opt/quant-fabric/06_services/freqtrade/official-fixed/official-site','source':'/opt/quant-fabric/06_services/freqtrade/official-fixed/rootfs/home/ftuser/.local/lib/python3.14/site-packages','root':'/home/ftuser/.local/lib/python3.14/site-packages'}]}
  units=R.deployment_units(policy,wrapper='/opt/quant-fabric/10_scripts/fixed.py',python='/opt/quant-fabric/06_services/python/bin/python3.11')
  self.assertEqual(len(units),4);parent=units['qf-native-supervisor.service']
  for key in('ProtectHome=tmpfs','TemporaryFileSystem=/root:ro','MemorySwapMax=0','NoNewPrivileges=yes','StartLimitBurst=2','Restart=on-failure','WantedBy=multi-user.target'):self.assertIn(key,parent)
  self.assertEqual(parent.count('BindReadOnlyPaths='),2)
  for name,unit in units.items():
   if name.endswith('.mount'):self.assertIn(name,parent);self.assertIn('Before=qf-native-supervisor.service',unit)
  self.assertFalse(any('mkfs'in x or 'ExecStartPre='in x for x in units.values()))
 def test_systemd_mount_escape_does_not_confuse_literal_hyphen_and_path_separator(self):
  self.assertEqual(R.mount_unit_name('/opt/quant-fabric/state'),'opt-quant\\x2dfabric-state.mount')
  self.assertNotEqual(R.mount_unit_name('/opt/quant-fabric/state'),R.mount_unit_name('/opt/quant/fabric/state'))

 def test_active_same_child_ignores_expired_cold_without_recovery_or_new_start(self):
  from executor import keyless_test_incident_v1 as K
  record={'package_sha256':'1'*64,'run_id':'dry-'+'2'*32,'mode':'DRYRUN'}
  class C:
   directory=self.root
   def _authoritative(self,r):return record
   def connect(self):
    class Closing(sqlite3.Connection):
     def __exit__(self,*args):
      try:return super().__exit__(*args)
      finally:self.close()
    return sqlite3.connect(self.directory/'consumer.sqlite3',factory=Closing)
  with C().connect()as c:c.execute('CREATE TABLE runs(digest TEXT,status TEXT)');c.execute('INSERT INTO runs VALUES(?,?)',(record['package_sha256'],'RUNNING'))
  class Stop:
   done=False
   def is_set(self):return self.done
   def wait(self,n):self.done=True
  supervisor=N.NativeSupervisor(C(),limits());supervisor._inspect=Mock(return_value={'ActiveState':'active'});supervisor._verify_unit=Mock();supervisor.plan=Mock(return_value={});supervisor.observe_once=Mock(return_value={'native_snapshot':{},'control':{'reconciliation':'PASS'}})
  with patch.object(K,'load_optional',return_value=None),patch.object(R,'recover_same_run')as recover,patch.object(supervisor,'start_or_resume')as start:
   supervisor.serve(record,Stop(),local_preflight={'observed_at':'2000-01-01T00:00:00Z','valid_until':'2000-01-01T00:30:00Z'})
  recover.assert_not_called();start.assert_not_called();supervisor._verify_unit.assert_called_once();supervisor.observe_once.assert_called_once()

 def test_exact_official_overlay_and_same_device_site_bind_contract(self):
  root='/opt/quant-fabric/06_services/freqtrade/official-fixed/rootfs'
  layers=[{'path':'/var/lib/containers/storage/overlay/'+format(i,'064x')+'/diff','resolved':'/var/lib/containers/storage/overlay/'+format(i,'064x')+'/diff','uid':0,'mode':'0o555','dev':123,'inode':i+1}for i in range(9)]
  cfg={'limits':{'execution_profile':{'engine':{'rootfs':root}}}}
  policy={'selected_package_sha256':'1'*64,'historical_state_mounts':[{'package_sha256':'2'*64,'bytes':128*1024**2,'dev':123,'inode':21}],'state_image_identity':{'dev':123,'inode':20},'readonly_mounts':[{'kind':'overlay','target':root,'lowerdirs':layers},{'kind':'bind','target':str(Path(root).parent/'official-site'),'source':root+'/home/ftuser/.local/lib/python3.14/site-packages','root':'/home/ftuser/.local/lib/python3.14/site-packages'}]}
  R._mount_policy(policy,cfg)
  for bad in('arbitrary_lower','second_overlay','writable_layer','changed_subtree'):
   q=copy.deepcopy(policy)
   if bad=='arbitrary_lower':q['readonly_mounts'][0]['lowerdirs'][0]['path']='/root/private'
   elif bad=='second_overlay':q['readonly_mounts'][1]['kind']='overlay'
   elif bad=='writable_layer':q['readonly_mounts'][0]['lowerdirs'][0]['mode']='0o755'
   else:q['readonly_mounts'][1]['source']=root+'/other-site'
   with self.assertRaises(ContractError):R._mount_policy(q,cfg)

 def test_real_preflight_contract_accepts_only_fresh_utc_z_assembled_evidence(self):
  state=self.root/('1'*64)/'state';state.mkdir(parents=True);ca=self.root/'ca';ca.write_bytes(b'public test CA')
  lim=limits(ca_path=str(ca));record={'package_sha256':'1'*64,'run_id':'dry-'+'2'*32}
  plan={'plan_sha256':'a'*64,'bwrap_argv':['fixed'],'network_mode':'IPTABLES_OWNER_UID_FROZEN_HOSTS'}
  supervisor=types.SimpleNamespace(consumer=types.SimpleNamespace(directory=self.root),limits=lim,runner=Mock(),plan=lambda r:plan)
  host={'host_uid':[65532]*4,'kernel':{'memory.limit_in_bytes':'805306368'}}
  low={'positive':[],'uid':65532,'input_sha256':'b'*64,'input_control_mount_ro':True,'state_write':True}
  negatives={k:'DENIED'for k in N.NEGATIVES};work=self.root/'proof-work';work.mkdir()
  original=N.NativeSupervisor
  class Fresh:
   def __init__(self,c,l,runner):self.limits=l;self.maintenance=None
   def plan(self,r):return plan
   _preflight=original._preflight
  def execute(p,l,path):
   R.save(path/'PROBE_QUIESCENCE.json',{'fixture_only':True})
   return host,low,{'returncode':0},{},{},negatives
  with patch.object(R,'_probe_tools',return_value=execute),patch.object(R,'state_snapshot',return_value={'same':'ledger'}),patch.object(N,'NativeSupervisor',Fresh),patch.object(N,'_read',side_effect=lambda p,*a,**k:Path(p).read_bytes()):
   fresh,proof,actual=R._fresh_proof(supervisor,record,work,BOOT,{}, {'same':'ledger'})
  self.assertTrue(proof['observed_at'].endswith('Z'));self.assertTrue(proof['valid_until'].endswith('Z'))
  self.assertEqual(set(proof['proofs']),N.PROOFS);self.assertEqual(actual,plan)
  bad=copy.deepcopy(proof);bad['observed_at']=bad['observed_at'].replace('Z','+00:00')
  s=types.SimpleNamespace(limits=limits(local_preflight_sha256=sha256(N._json(bad))),maintenance=None)
  with self.assertRaises(ContractError):original._preflight(s,record,plan,bad)

 def test_no_policy_keeps_original_path_and_unprotected_policy_is_rejected(self):
  cfgfile=self.root/'runtime.json';policy=cfgfile.with_name(R.POLICY_NAME)
  with patch.object(N,'CONFIG',cfgfile):self.assertIsNone(R.configuration_policy(self.cfg))
  policy.write_bytes(b'{}');policy.chmod(0o644)
  with patch.object(N,'CONFIG',cfgfile),patch.object(N,'_read')as read:
   with self.assertRaisesRegex(ContractError,'private_policy'):R.configuration_policy(self.cfg)
  read.assert_not_called()
 def test_policy_live_flag_or_missing_finite_schema_never_arms(self):
  cfgfile=self.root/'runtime.json';policy=cfgfile.with_name(R.POLICY_NAME);policy.write_bytes(b'{}');policy.chmod(0o600)
  with patch.object(N,'CONFIG',cfgfile),patch.object(N,'_read',return_value=b'{"schema_version":1,"LIVE":true}'),patch.object(R,'_command')as command:
   with self.assertRaisesRegex(ContractError,'policy_fields'):R.configuration_policy(self.cfg)
  command.assert_not_called()

class OneSendTests(unittest.TestCase):
 setUp=RecoveryTests.setUp
 def fixture(self,unknown=False):
  record={'run_id':'dry-'+'2'*32,'package_sha256':'1'*64};raw=R.encoded(record)
  path=self.root/'consumer.sqlite3'
  with sqlite3.connect(path)as c:
   c.execute('CREATE TABLE runs(digest TEXT PRIMARY KEY,run_id TEXT,status TEXT,record BLOB)');c.execute('INSERT INTO runs VALUES(?,?,?,?)',(record['package_sha256'],record['run_id'],'UNVERIFIED',raw))
   c.execute('CREATE TABLE held(id TEXT,state TEXT)');c.execute("INSERT INTO held VALUES('keep','UNKNOWN')")
  class C:
   db=path
   def connect(self):
    class Closing(sqlite3.Connection):
     def __exit__(self,*args):
      try:return super().__exit__(*args)
      finally:self.close()
    return sqlite3.connect(path,factory=Closing)
  s=types.SimpleNamespace(consumer=C(),limits=limits(),_preflight=Mock(),_firewall=Mock(),_inspect=Mock(return_value={}),_verify_unit=Mock(return_value={'unit':'same'}),_command=Mock(return_value=types.SimpleNamespace(returncode=1 if unknown else 0,stdout=b'',stderr=b'')))
  work=self.root/'work';work.mkdir();return s,record,work
 def test_one_reserved_send_retains_held_and_creates_no_new_run(self):
  s,record,work=self.fixture()
  with patch.object(A,'_isolated_reference',return_value={'schema_version':3}),patch.object(A,'_isolated_history_guard'),patch.object(A,'_isolated_stream_root'),patch.object(R,'state_snapshot',return_value={'held':'same'}),patch.object(R,'_quiet'):
   R._start_reserved(s,record,{'plan_sha256':'a'*64,'unit':'same','argv':['fixed']},{},work,{'held':'same'})
  self.assertEqual(s._command.call_count,1)
  with s.consumer.connect()as c:
   self.assertEqual(c.execute('SELECT status FROM runs').fetchall(),[('STARTING',)]);self.assertEqual(c.execute('SELECT * FROM held').fetchall(),[('keep','UNKNOWN')]);self.assertEqual(c.execute('SELECT count(*)FROM runs').fetchone()[0],1)
  self.assertEqual(json.loads((work/'RESULT.json').read_bytes())['state'],'SAME_RUN_BOOT_CHILD_VERIFIED_OBSERVATION_PENDING')
 def test_unknown_send_and_original_attempt_remain_inspect_only_no_second_send(self):
  s,record,work=self.fixture(unknown=True)
  with patch.object(A,'_isolated_reference',return_value={'schema_version':3}),patch.object(A,'_isolated_history_guard'),patch.object(A,'_isolated_stream_root'),patch.object(R,'state_snapshot',return_value={}),patch.object(R,'_quiet'):
   with self.assertRaises(ContractError):R._start_reserved(s,record,{'plan_sha256':'a'*64,'unit':'same','argv':['fixed']},{},work,{})
   with self.assertRaises(FileExistsError):R._start_reserved(s,record,{'plan_sha256':'a'*64,'unit':'same','argv':['fixed']},{},work,{})
  self.assertEqual(s._command.call_count,1);self.assertTrue((work/'START_UNKNOWN.json').is_file())

class RetainedLoopAllocationTests(unittest.TestCase):
 def fixture(self):
  import test_af5_retained as F5
  case=F5.FreshFacts('runTest');case.setUp()
  self.addCleanup(case.doCleanups);self.addCleanup(case.tearDown)
  original=case.proc.side_effect
  def proc(path,cap=50000):
   if path.name=='dev':return b'7:27'
   raw=original(path,cap)
   if str(path)=='/proc/self/mountinfo':return raw.replace(b'7:9',b'7:27').replace(b'/dev/loop9',b'/dev/loop27')
   return raw
  case.proc.side_effect=proc;return case,proc
 def test_new_boot_loop_number_changes_only_after_same_backing_is_proved(self):
  case,_=self.fixture();before=copy.deepcopy(case.fact)
  self.assertEqual(case.fresh(),case.fact);self.assertEqual(case.fact,before)
  self.assertTrue(any(c.args[0]==Path('/sys/block/loop27/loop/backing_file')for c in case.proc.call_args_list))
 def test_new_loop_number_wrong_kernel_backing_is_rejected(self):
  case,reader=self.fixture()
  case.proc.side_effect=lambda p,cap=50000:b'/wrong/state.ext4'if p.name=='backing_file'else reader(p,cap)
  with self.assertRaisesRegex(ContractError,'loop_backing'):case.fresh()
 def changed_mount_denied(self,change):
  case,reader=self.fixture()
  def proc(p,cap=50000):
   raw=reader(p,cap)
   if str(p)=='/proc/self/mountinfo':
    if change=='root':return raw.replace(b'7:27 / ',b'7:27 /foreign ')
    if change=='flags':return raw.replace(b'rw,nosuid,nodev,noexec,relatime',b'rw,nosuid,nodev,relatime')
    return raw.replace(b' - ext4 ',b' - tmpfs ')
   return raw
  case.proc.side_effect=proc
  with self.assertRaises(ContractError):case.fresh()
 def test_same_backing_still_rejects_a_different_filesystem_root(self):self.changed_mount_denied('root')
 def test_same_backing_still_rejects_missing_noexec(self):self.changed_mount_denied('flags')
 def test_same_backing_still_rejects_non_ext4(self):self.changed_mount_denied('fstype')

if __name__=='__main__':unittest.main(verbosity=2)
