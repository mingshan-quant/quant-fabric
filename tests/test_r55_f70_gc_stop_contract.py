"""Focused synthetic GC-stop contracts. No live Root, services or field originals.

Only filesystem-owner/host-kernel entrances are adapted to the synthetic fixture.
Payload fields, SQLite state, risk/account derivation and schema checks run real.
"""
import contextlib,copy,json,os,sqlite3,sys,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from executor import account_native_root as A,freqtrade_native_supervisor as N
from executor import keyless_test_incident_root_source_v1 as P
from producer.contract_v1 import ContractError,canonical,sha256
from test_r55_f70_engine_upgrade import Fixture,NOW
BOOT='71259fa8-1ce1-4f3d-9610-c5b7ce23bee5'
CHILD='qf-native-'+A._F70_RUN+'.service'
PARENT='qf-native-supervisor.service'

def quiet(load='not-found'):
 row={k:''for k in('SourcePath','DropInPaths','Triggers','TriggeredBy','OnFailure','PartOf','BindsTo','BoundBy','RequiredBy','WantedBy')}
 row.update(LoadState=load,ActiveState='inactive',MainPID='0',ControlPID='0',Restart='no',Transient='yes')
 return row

def missing(_):raise FileNotFoundError('SYNTHETIC RETIRED PID')

class GCFixture(Fixture):
 def setUp(self):
  super().setUp();self.docs=self.synthetic_docs();self.gc_pins=copy.deepcopy(A._F70_GC_EVIDENCE)
  patcher=patch.object(A,'_F70_GC_EVIDENCE',self.gc_pins);patcher.start();self.addCleanup(patcher.stop)
  patcher=patch.object(P,'_birth',side_effect=missing);patcher.start();self.addCleanup(patcher.stop)
  self.write_docs()
 def synthetic_docs(self):
  with self.c.connect()as c:row=P._rows(c,'SELECT * FROM runs WHERE digest=?',(A._F70_PACKAGE,))[0]
  spec={'package_sha256':'c7f54ef3b6fef41c7e86018327bb9033908062e721f2695837834c98a0414c19',
   'parent_pid':471149,'parent_birth':214623242,'original_runtime_sha256':'3aa60d5982dedd92d0d1747ddca711f3bb8eefdb4fa5b833abc3eac1264fdc32',
   'next_runtime_sha256':'0'*64,'native_profile_sha256':'a'*64}
  intent={'LIVE':False,'profile_sha256':'a'*64,'spec':spec,'original_row':{k:P.typed(v)for k,v in row.items()}}
  events={'INTENT.json':intent,'PARENT_STOP_SENT.json':{'unit':PARENT,'at':'2026-10-31T23:19:10+00:00','one_send_only':True},
   'FENCE_CONFIRMED.json':{'prior_risk':self.prior,'at':'2026-10-31T23:19:17+00:00'},
   'CHILD_STOP_SENT.json':{'unit':CHILD,'at':'2026-10-31T23:19:20+00:00','one_send_only':True}}
  facts={'boot_id':BOOT,'unit':{},'journal':{},'work':{},'old_births':{k:{'exists':False,'expected':v,'same_birth':False}for k,v in {**A._F70_BIRTHS,'471149':214623242}.items()}}
  for name,body in events.items():
   raw=P.post_bytes(body);facts['work'][name]={'body':body,'bytes':len(raw),'sha256':sha256(raw)}
  for unit,second in((PARENT,10),(CHILD,20)):
   facts['unit'][unit]={'rc':0,'stderr':'','stdout':'LoadState=not-found\nActiveState=inactive\nMainPID=0\nControlPID=0\nResult=success\nNRestarts=0\nExecMainCode=0\nExecMainStatus=0\nInactiveEnterTimestampMonotonic=0\n'}
   ts=int(datetime(2026,10,31,23,19,second,tzinfo=timezone.utc).timestamp()*1000000)
   common={'_BOOT_ID':BOOT.replace('-',''),'_PID':'1','_UID':'0','_SYSTEMD_UNIT':'init.scope','UNIT':unit}
   facts['journal'][unit]={'rc':0,'stderr':'','rows':[
    dict(common,MESSAGE='Stopping SYNTHETIC unit',__REALTIME_TIMESTAMP=str(ts)),
    dict(common,MESSAGE=unit+': Succeeded.',__REALTIME_TIMESTAMP=str(ts+100)),
    dict(common,MESSAGE='Stopped SYNTHETIC unit',JOB_TYPE='stop',JOB_RESULT='done',__REALTIME_TIMESTAMP=str(ts+200)),
    dict(common,MESSAGE='SYNTHETIC consumed CPU',__REALTIME_TIMESTAMP=str(ts+300))]}
  graceful={'databases':{n:{'integrity_check':[['ok']]}for n in P.STATE_NAMES},
   'logs':{n:{'tail_lines':['SYNTHETIC cleanup entry','SIGINT received, aborting']}for n in('freqtrade.log','native_stderr.log')}}
  return {'cleanup':facts,'graceful':graceful}
 def write_docs(self,*,work=True):
  for k,item in self.gc_pins.items():
   raw=P.post_bytes(self.docs[k]);item.update(bytes=len(raw),sha256=sha256(raw))
   path=self.control/item['file'];path.write_bytes(raw);path.chmod(0o600)
  if work:
   for name,item in self.docs['cleanup']['work'].items():
    p=self.up.work/name;p.write_bytes(P.post_bytes(item['body']));p.chmod(0o600)
 def evidence(self,**kw):return A._engine_upgrade_gc_evidence(self.c,**kw)
 def finalize_gc(self):
  self.up._gc_evidence=self.evidence();return self.finalize()

class EvidenceContracts(GCFixture):
 def test_fixed_control_custody_and_partial_log_are_explicit_not_code_zero(self):
  proof=self.evidence(current_work=True)
  self.assertEqual(set(proof),{'cleanup','graceful'})
  for k,item in proof.items():self.assertEqual(Path(item['path']).parent,self.control);self.assertEqual(item['sha256'],self.gc_pins[k]['sha256'])
  self.assertNotIn('clean_exit',proof)
 def test_history_after_reboot_uses_no_engineering_work_or_current_boot_file(self):
  for path in self.up.work.iterdir():path.unlink()
  self.up.work.rmdir()
  with patch.object(P,'_proc_read',side_effect=AssertionError('HISTORY_MUST_NOT_READ_CURRENT_BOOT')):
   self.assertEqual(set(self.evidence()),{'cleanup','graceful'})
  with self.assertRaises(FileNotFoundError):self.evidence(current_work=True)
 def test_historical_pid_tick_collision_after_reboot_is_not_a_current_birth_claim(self):
  # PID and start ticks can recur after reboot. Historical proof is custody;
  # the unchanged original kernel/history guard owns current writer admission.
  with patch.object(P,'_birth',return_value=A._F70_BIRTHS['3209920'])as birth:
   self.assertEqual(set(self.evidence()),{'cleanup','graceful'});birth.assert_not_called()
 def test_live_upgrade_still_rejects_an_original_pid_birth(self):
  with patch.object(P,'_birth',return_value=A._F70_BIRTHS['3209920']):
   with self.assertRaisesRegex(ContractError,'original_birth_reappeared'):self.evidence(current_work=True)
 def test_missing_or_tampered_protected_evidence_is_fail_closed(self):
  path=self.control/self.gc_pins['cleanup']['file'];raw=path.read_bytes();path.write_bytes(raw+b' ')
  with self.assertRaises(P.SourceError):self.evidence()
  path.unlink()
  with self.assertRaises(FileNotFoundError):self.evidence()
 def test_manager_success_alone_missing_sent_or_wrong_unit_is_rejected(self):
  original=copy.deepcopy(self.docs)
  for kind in('missing_sent','wrong_unit','same_birth','wrong_boot','integrity','no_partial_context'):
   self.docs=copy.deepcopy(original)
   if kind=='missing_sent':del self.docs['cleanup']['work']['CHILD_STOP_SENT.json']
   elif kind=='wrong_unit':self.docs['cleanup']['journal'][CHILD]['rows'][2]['UNIT']=PARENT
   elif kind=='same_birth':self.docs['cleanup']['old_births']['3209928']['exists']=True
   elif kind=='wrong_boot':self.docs['cleanup']['boot_id']='00000000-0000-0000-0000-000000000000'
   elif kind=='integrity':self.docs['graceful']['databases'][P.STATE_NAMES[0]]['integrity_check']=[['bad']]
   else:self.docs['graceful']['logs']['freqtrade.log']['tail_lines']=['SYNTHETIC unrelated old log']
   self.write_docs(work=False)
   with self.subTest(kind=kind),self.assertRaises((ContractError,KeyError)):self.evidence()
 def test_live_work_binding_cannot_be_replaced_by_captured_only_history(self):
  (self.up.work/'CHILD_STOP_SENT.json').write_bytes(b'{}')
  self.evidence()
  with self.assertRaises(P.SourceError):self.evidence(current_work=True)

class LiveBoundaryContracts(GCFixture):
 def test_loaded_nonzero_or_signal_status_does_not_fall_back_to_gc(self):
  for code,status in(('1','1'),('2','15'),('0','0')):
   self.up.runner=Mock(return_value=type('Reply',(),{'returncode':0,'stdout':f'Result=success\nExecMainCode={code}\nExecMainStatus={status}\n'.encode(),'stderr':b''})())
   with patch.object(P,'_unit',return_value=quiet('loaded')),patch.object(P,'_cgroup_members',return_value=set()),patch.object(self.up,'_gc_stop_boundary')as gc:
    with self.subTest(code=code,status=status),self.assertRaisesRegex(ContractError,'cleanup_exit_not_clean'):self.up._quiet(CHILD,clean=True)
    gc.assert_not_called()
 def test_loaded_original_numeric_exit_path_remains_unchanged(self):
  self.up.runner=Mock(return_value=type('Reply',(),{'returncode':0,'stdout':b'Result=success\nExecMainCode=1\nExecMainStatus=0\n','stderr':b''})())
  with patch.object(P,'_unit',return_value=quiet('loaded')),patch.object(P,'_cgroup_members',return_value=set()),patch.object(self.up,'_gc_stop_boundary')as gc:
   self.up._quiet(CHILD,clean=True);gc.assert_not_called()
 def test_gc_unknown_unit_live_writer_or_revive_is_never_accepted(self):
  with patch.object(P,'_unit',return_value=quiet()),patch.object(P,'_cgroup_members',return_value=set()):
   with self.assertRaisesRegex(ContractError,'only_original_F70'):self.up._quiet('qf-native-dry-'+'0'*32+'.service',clean=True)
  with patch.object(P,'_unit',return_value=quiet()),patch.object(P,'_cgroup_members',return_value={999}):
   with self.assertRaisesRegex(ContractError,'unit_not_quiet'):self.up._quiet(CHILD,clean=True)
  row=quiet('loaded');row['Restart']='always'
  with patch.object(P,'_unit',return_value=row),patch.object(P,'_cgroup_members',return_value=set()):
   with self.assertRaisesRegex(ContractError,'auto_revive'):self.up._quiet(CHILD,clean=True)
 def test_current_integrity_and_unchanged_logical_snapshots_are_required(self):
  self.up._gc_stop_boundary()
  with sqlite3.connect(self.state/'entry_attempts.sqlite3')as c:c.execute("INSERT INTO order_bindings VALUES('SYNTHETIC','changed','x','x','x')")
  with self.assertRaisesRegex(ContractError,'stopped_databases_changed'):self.up._gc_stop_boundary()
 def test_bad_integrity_is_not_inferred_from_flat_or_log(self):
  class Bad:
   def execute(self,q):return self
   def fetchall(self):return [('corrupt',)]
  @contextlib.contextmanager
  def bad(*a,**kw):yield Bad()
  with patch.object(P,'readonly_db',bad):
   with self.assertRaisesRegex(ContractError,'current_database_integrity'):self.up._gc_stop_boundary()
 def test_open_trade_held_intent_and_retired_uid_writer_refuse_boundary(self):
  with sqlite3.connect(self.state/'trades.dryrun.sqlite')as c:c.execute('UPDATE trades SET is_open=1')
  with self.assertRaisesRegex(ContractError,'wait_natural_flat'):self.up._gc_stop_boundary()
  with sqlite3.connect(self.state/'trades.dryrun.sqlite')as c:c.execute('UPDATE trades SET is_open=0')
  with self.c.connect()as c:c.execute("UPDATE account_gate_intents SET state='UNKNOWN'")
  with self.assertRaisesRegex(ContractError,'still_held'):self.up._gc_stop_boundary()
  with self.c.connect()as c:c.execute("UPDATE account_gate_intents SET state='SETTLED'")
  with patch.object(P,'_unit',return_value=quiet()),patch.object(P,'_cgroup_members',return_value=set()),patch.object(A,'_isolated_kernel',return_value={999}):
   with self.assertRaisesRegex(ContractError,'extra_UID_writer'):self.up._child_quiet()

class StopAndRecoveryContracts(GCFixture):
 def test_schema1_is_unchanged_and_not_backfilled_by_gc_fields(self):
  stop=self.finalize();self.assertEqual(stop['schema_version'],1);self.assertIs(stop['clean_exit'],True)
  for bad in(dict(stop,clean_exit=False),dict(stop,clean_exit=None),dict(stop,exec_status='UNKNOWN_UNIT_GC')):
   with self.assertRaisesRegex(ContractError,'stop_contract'):A._engine_upgrade_stop(self.c,bad)
 def test_schema2_uses_real_risk_and_scope_derivation_and_keeps_unknown_exit(self):
  stop=self.finalize_gc();self.assertEqual(stop['schema_version'],2);self.assertNotIn('clean_exit',stop)
  self.assertEqual(stop['exec_status'],'UNKNOWN_UNIT_GC');self.assertEqual(stop['clean_basis'],A._F70_GC_BASIS);self.assertIs(stop['stop_boundary_verified'],True)
  A._engine_upgrade_stop(self.c,stop);self.assertEqual(stop['initial_equity'],'499.96235039')
  for name,value in(('exec_status','0'),('clean_basis','GENERIC_SUCCESS'),('stop_boundary_verified',False),('initial_equity','500')):
   bad=dict(stop,**{name:value})
   with self.subTest(name=name),self.assertRaises(ContractError):A._engine_upgrade_stop(self.c,bad)
  self.up.runner.assert_not_called()
 def test_schema2_ref3_prepare_preserves_history_and_same_account_after_work_is_archived(self):
  stop=self.finalize_gc();path=self.profile()
  with patch.object(self.up,'readiness',return_value=path),patch.object(self.up,'_quiet'),patch.object(self.up,'_child_quiet'),patch.object(P,'_unit',return_value=quiet()),patch.object(P,'_cgroup_members',return_value=set()),patch('executor.freqtrade_consumer.verify'):
   record=self.up.prepare_next(self.spec)
  for p in self.up.work.iterdir():p.unlink()
  self.up.work.rmdir()
  with patch.object(P,'_proc_read',side_effect=AssertionError('NO_CURRENT_BOOT_FOR_HISTORICAL_STOP')):
   ref=A._engine_upgrade_reference(self.c,record)
  self.assertEqual(ref['engine_upgrade']['stop']['schema_version'],2);self.assertEqual(A._isolated_scope(record),A._F70_SCOPE)
  self.assertEqual(record['account_gate_scope']['signal_ttl_seconds'],120)
  with self.c.connect()as c:
   c.execute('BEGIN');A._isolated_stream_root(c,record,ref)
  self.assertEqual(stop['financial_reconciliation'],'UNVERIFIED_HISTORY_RETAINED')
 def test_resume_does_not_send_and_repeated_or_foreign_boot_resume_refuses(self):
  with patch.object(P,'_proc_read',return_value=(BOOT+'\n').encode()),patch.object(self.up,'readiness'),patch.object(P,'_unit',return_value=quiet()),patch.object(P,'_cgroup_members',return_value=set()),patch.object(N,'public_quotes',return_value=self.quotes):
   stop=self.up.resume_stopped_gc();self.assertEqual(stop['schema_version'],2)
   with self.assertRaisesRegex(ContractError,'existing_finalize_inspect_only'):self.up.resume_stopped_gc()
  self.up.runner.assert_not_called()
 def test_current_upgrade_resume_rejects_new_boot_even_when_history_is_verifiable(self):
  self.evidence()
  with patch.object(P,'_proc_read',return_value=b'00000000-0000-0000-0000-000000000000\n'):
   with self.assertRaisesRegex(ContractError,'resume_original_boot'):self.up.resume_stopped_gc()
  self.up.runner.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
