"""Synthetic private lifecycle tests. No Root, services, market calls or live DB.

The nonsecret original F70 record below pins identity only; generated test
SQLite/trades/logs are explicitly synthetic, never evidence of an actual stop.
"""
import contextlib,copy,json,os,sqlite3,sys,tempfile,unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from executor import account_native_root as A,freqtrade_native_supervisor as N
from executor import keyless_test_incident_root_source_v1 as P
from executor.freqtrade_consumer import Consumer,config_for,_json
from executor.account_gate_v1 import AccountGate,POLICY,encoded,digest
from executor.freqtrade_supervisor import collect_native,risk_control
from producer.contract_v1 import ContractError,canonical,identity_hash,sha256
from test_freqtrade_consumer import IntakeFixture
from test_r55_ft10_execution import profile
ACTUAL_F70_RECORD={'account_execution_role': 'ORIGINAL_STRATEGY', 'account_gate_config_sha256': 'd2a015a4800fd1b623624445d07fa2c36e707dc86c775ca9653af3a39abd0006', 'account_gate_scope': {'account_id': 'qfthin-isolated-20261027-r2', 'adapter_status': 'TEST_NATIVE_SHARED_BRIDGE_V2', 'entry_mode': 'STRATEGY', 'environment': 'TEST', 'exchange': 'binance', 'legacy_run_ids': [], 'leverage': '1', 'live_enabled': False, 'max_order_notional': '50', 'package_sha256': 'f70eefd8ac507dd6b4043e9b5a6d963b759551228c7ad3c846c24ad513825fc6', 'run_id': 'dry-fa4f2ad1abc175d95d5e1c42e05223d7', 'schema_version': 1, 'signal_ttl_seconds': 120, 'source_commit': '62c387ea2bf2de7eccac211d5a42720a1af4a4c5', 'terminal_model_delete_v2': True}, 'config_sha256': '5b60c819b583411a8dc106dcaaebfb4fdbe07b65b3f0a0e14e0c13adfe0fc311', 'daily_support_sha256': {'executor/__init__.py': 'db08d1038dbd7310d138fa87192eb9417da93179ab1806888b930b984072de67', 'executor/account_native_client.py': '25ebb49fa3dee4741bc0f80f182e85b5ddf5d841a4538c226ccb8b798725c383', 'executor/account_native_ordinary.py': 'd5981e8532b67ba4212592ac33cf14f5656b7633141ff4feb0e7f849f84b37dd', 'executor/daily_native_bridge.py': '79b9dcacd2413e6da19f76229996985de05ad03ec3bde50e350cdad6c43910e0', 'executor/daily_native_intents.py': 'a832793910a786c9f3bb8e45502e48d2a3e9be169a7c37bb440e1f79f8475b16', 'executor/daily_probe_ctl.py': 'aa3eec0a2bc3aeabaff20da5688098d5923479aba40f824383e140c8b800d3ee', 'qf_daily_readonly_support.py': 'b93c54055666d64ca2dd043424d12c052419b457a1e92192ac0e4e216adbd3eb'}, 'expires_at': '2026-11-04T05:13:32Z', 'freqtrade_version_required': '2026.9', 'isolation': 'NOT_RUN', 'leverage_max': 1, 'loaded_runtime': 'UNKNOWN', 'mode': 'DRYRUN', 'native_account_adapter_status': 'TEST_NATIVE_SHARED_BRIDGE_V2', 'native_prepared_files': {'account_gate_config.json': 'd2a015a4800fd1b623624445d07fa2c36e707dc86c775ca9653af3a39abd0006', 'qf_daily_support/executor/__init__.py': 'db08d1038dbd7310d138fa87192eb9417da93179ab1806888b930b984072de67', 'qf_daily_support/executor/account_native_client.py': '25ebb49fa3dee4741bc0f80f182e85b5ddf5d841a4538c226ccb8b798725c383', 'qf_daily_support/executor/account_native_ordinary.py': 'd5981e8532b67ba4212592ac33cf14f5656b7633141ff4feb0e7f849f84b37dd', 'qf_daily_support/executor/daily_native_bridge.py': '79b9dcacd2413e6da19f76229996985de05ad03ec3bde50e350cdad6c43910e0', 'qf_daily_support/executor/daily_native_intents.py': 'a832793910a786c9f3bb8e45502e48d2a3e9be169a7c37bb440e1f79f8475b16', 'qf_daily_support/executor/daily_probe_ctl.py': 'aa3eec0a2bc3aeabaff20da5688098d5923479aba40f824383e140c8b800d3ee', 'qf_daily_support/qf_daily_readonly_support.py': 'b93c54055666d64ca2dd043424d12c052419b457a1e92192ac0e4e216adbd3eb'}, 'native_profile_sha256': 'a1f53df7baacd524d512b74e7f235a9a08e5f4ae5dc8fa9e25823edec8fd4595', 'package_sha256': 'f70eefd8ac507dd6b4043e9b5a6d963b759551228c7ad3c846c24ad513825fc6', 'pairs': ['ETH/USDT:USDT'], 'params_mode': 'DEFAULTS', 'params_sha256': 'ca3d163bab055381827226140568f3bef7eaac187cebd76878e0b63e9e442356', 'producer_id': 'local-01-qfthin', 'receipt_id': 'package-f70eefd8ac507dd6b4043e9b5a6d963b759551228c7ad3c846c24ad513825fc6', 'risk_guardian': 'NOT_IMPLEMENTED', 'run_id': 'dry-fa4f2ad1abc175d95d5e1c42e05223d7', 'schema_version': 1, 'strategy_class': 'QFDiagShort1mV3', 'strategy_sha256': '33b00927c6255872395be813d40c29f7a5b6dfab187f198b1254013f8786101f'}
NOW=datetime(2026,10,31,23,20,tzinfo=timezone.utc)
PAIR='ETH/USDT:USDT'
def pin(raw):return {'bytes':len(raw),'sha256':sha256(raw)}

class Fixture(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
  self.store=IntakeFixture(self.root/'intake.sqlite3');self.c=Consumer(self.store,self.root/'consumer')
  self.control=self.root/'control';self.control.mkdir();self.old=copy.deepcopy(ACTUAL_F70_RECORD)
  self.owner=os.getuid();self.patches=[]
  protected=P.protected;native_read=N._read
  def fixture_protected(path,cap=50000,owner=0,**kw):return protected(path,cap,owner=self.owner,**kw)
  for obj,name,value in ((P,'BASE',self.c.directory),(P,'CONTROL',self.control),(P,'root_tree',lambda x:None),
    (P,'protected',fixture_protected),(N,'_read',lambda path,maximum=50000,owner=0:native_read(path,maximum,owner=self.owner)),(N,'CONFIG',self.control/'native_runtime.json'),(A,'_isolated_kernel',lambda *a:set()),(os,'geteuid',lambda:0),
    (P,'inactive_reference',lambda:{}),(P,'inactive_fresh_guard',lambda *a:None),(A,'_isolated_af5_fresh_guard',lambda *a:None)):
   p=patch.object(obj,name,value);p.start();self.patches.append(p)
  self.addCleanup(lambda:[p.stop()for p in reversed(self.patches)])
  self.newpackage,self.manifest,self.files=self.add_package()
  with self.c.connect()as c:
   for i in range(1,11):
    d=format(i,'064x');r={'package_sha256':d,'run_id':'dry-'+d[:31]+str(i%10),'mode':'DRYRUN'}
    c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(d,r['run_id'],'UNVERIFIED'if i%2 else'STOPPED','2026-10-20T00:00:00Z',canonical(r)))
   c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(A._F70_PACKAGE,A._F70_RUN,'RUNNING','2026-10-27T05:13:32Z',canonical(self.old)))
  scope=self.old['account_gate_scope'];gate=AccountGate(self.c.db,environment='TEST',exchange='binance',account_id=scope['account_id'],policy={**POLICY,'signal_ttl_seconds':120},clock=lambda:NOW)
  observation={'environment':'TEST','exchange':'binance','account_id':scope['account_id'],'source_kind':'SIMULATOR_ALL_RUNS',
   'source_sha256':'7'*64,'observed_at':'2026-10-31T23:19:59Z','equity':'499.96235039','position_margin':'0','pair_notionals':{},'unknown_orders':0,'reconciled':True,'execution_version':scope['source_commit']}
  gate.initialize_observed_basis(observation,{'source_sha256':'7'*64,'risk_day':'2026-10-31','day_start_equity':'499.96235039','peak_equity':'500','day_halt':False,'drawdown_halt':False});gate.observe_account(observation)
  body={'intent_id':'old-intent','client_order_id':'qf-old','signal_id':'old-signal','signal_at':'2026-10-27T06:31:00Z',
   'run_id':A._F70_RUN,'package_sha256':A._F70_PACKAGE,'execution_version':scope['source_commit'],'strategy_id':self.old['strategy_class'],
   'pair':PAIR,'notional':'50','leverage':'1','expires_at':'2026-10-27T06:33:00Z','policy_sha256':gate.policy_hash,'scope':A._F70_SCOPE}
  with self.c.connect()as c:
   c.execute('INSERT INTO account_gate_intents VALUES(?,?,?,?,?,?,?,?,?,?)',(A._F70_SCOPE,'old-intent',encoded(body),'SETTLED','SYNTHETIC',None,None,'qf-old',self.old['strategy_class'],'old-signal'))
  self.state=self.c.directory/A._F70_PACKAGE/'state';self.state.mkdir(parents=True)
  (self.state.parent/'control').mkdir()
  with sqlite3.connect(self.state/'trades.dryrun.sqlite')as c:
   c.executescript('CREATE TABLE trades(id INTEGER PRIMARY KEY,strategy TEXT,pair TEXT,is_open INTEGER,is_short INTEGER,close_date TEXT,leverage REAL,close_profit_abs REAL,amount REAL);CREATE TABLE orders(id INTEGER PRIMARY KEY,ft_trade_id INTEGER,ft_pair TEXT,order_id TEXT,ft_order_side TEXT,filled REAL,status TEXT,ft_is_open INTEGER,order_date TEXT);')
   c.execute('INSERT INTO trades VALUES(1,?,?,0,0,?,1,?,0)',(self.old['strategy_class'],PAIR,'2026-10-27 06:33:00',-.03764961))
   for i,side in enumerate(('buy','sell')):c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)',(i+1,1,PAIR,'dry_run_synthetic_'+side,side,1,'closed',0,'2026-10-27 06:32:00'))
  with sqlite3.connect(self.state/'entry_attempts.sqlite3')as c:c.execute('CREATE TABLE order_bindings(pair TEXT,order_id TEXT,signal_at TEXT,kind TEXT,at TEXT)')
  self.snapshot=collect_native(self.state,self.old);self.quotes={PAIR:{'mark':'2000','observed_at':'2026-10-31T23:20:00Z'}}
  self.prior=risk_control(self.snapshot,{PAIR:{'mark':'2000','observed_at':'2026-10-31T23:19:00Z'}},self.old,now=NOW-timedelta(minutes=1))
  self.prior.update(day_start_equity='499.96235039',peak_equity='500')
  (self.state.parent/'control/entry_gate.json').write_bytes(P.post_bytes(self.prior))
  with self.c.connect()as c:
   data=P.dump_connection(c)
   self.base={'schema_version':2,'kind':A._ISOLATED_KIND,'scope':P.SCOPE,'financial_reconciliation':'UNVERIFIED','admission_authorized':False,'restore_authorized':False,'LIVE':False,
    'target_record':self.old,'target_prepared_at':'2026-10-27T05:13:32Z','ownership':{},'databases':{},'pid_births':{},'retained_prepared':{'synthetic':True},
    'rows':sorted([r for r in data['tables']['runs']if r['run_id']!=A._F70_RUN],key=lambda r:r['digest']),
    'root_summary':A._isolated_summary(data['schema'],lambda n:iter(sorted(data['tables'][n],key=lambda row:tuple(row[k]for k in A._ISOLATED_TABLES[n]))),self.old)}
  raw=P.post_bytes(self.base);(self.control/A._ISOLATED_NAME).write_bytes(raw);(self.control/A._ISOLATED_NAME).chmod(0o600)
  p=patch.object(A,'_F70_REF2_PIN',pin(raw));p.start();self.patches.append(p)
  real=A._isolated_reference
  def routed(c,r):return self.base if r.get('freqtrade_version_required','2026.9')=='2026.9'else real(c,r)
  p=patch.object(A,'_isolated_reference',side_effect=routed);p.start();self.patches.append(p)
  realfile=A._isolated_file
  p=patch.object(A,'_isolated_file',side_effect=lambda path,pin,owner:realfile(path,pin,self.owner));p.start();self.patches.append(p)
  self.runtime=P.post_bytes({'selected_package_sha256':A._F70_PACKAGE,'limits':{},'preflight':{}})
  N.CONFIG.write_bytes(self.runtime);N.CONFIG.chmod(0o600)
  self.up=N.F70EngineUpgrade(self.c,runner=Mock(side_effect=AssertionError('NO REAL ACTUATOR')),clock=lambda:NOW)
  self.up.work.mkdir();self.spec={'original_runtime_sha256':sha256(self.runtime),'package_sha256':self.newpackage,'native_profile_sha256':'a'*64}
 def add_package(self):
  import io,zipfile
  _,m,f=self.store.add(fragment={'pairs':[PAIR],'timeframe':'1m','trading_mode':'futures','margin_mode':'isolated','leverage_max':1})
  e=json.loads(f['evidence.json']);e.update(freqtrade_version='2026.10',trade_count=30,lookahead='PASS',recursive='PASS');f['evidence.json']=json.dumps(e).encode()
  m.update(generated_at='2026-10-31T23:00:00Z',expires_at='2026-11-04T00:00:00Z');m['files']={k:pin(v)for k,v in f.items()};d=identity_hash(m)
  out=io.BytesIO()
  with zipfile.ZipFile(out,'w')as z:
   for k,v in f.items():z.writestr(k,v)
   z.writestr('manifest.json',canonical(m))
  with self.store.connect()as c:c.execute('DELETE FROM packages');c.execute('INSERT INTO packages VALUES(?,?,?,?)',(d,'VERIFIED',canonical(m),out.getvalue()))
  return d,m,f
 def finalize(self):
  row,old=self.up._old()
  with patch.object(self.up,'_quiet'),patch.object(self.up,'_child_quiet'),patch.object(N,'public_quotes',return_value=self.quotes):
   return self.up._finalize_stopped(row,old,self.prior)
 def profile(self):
  from tools.build_input_support import build
  directory=self.root/'support';build(ROOT,directory);pins=json.loads((directory/'BUILD_RECEIPT.json').read_bytes())['daily_support_sha256']
  cfg={'schema_version':1,'environment':'TEST','exchange':'binance','account_id':'qfthin-isolated-20261027-r2','source_commit':'1'*40,'signal_ttl_seconds':120,
   'daily_diagnostic':False,'legacy_run_ids':[],'support_directory':str(directory),'support_sha256':pins,'terminal_model_delete_v2':True,'execution_profile':profile()}
  path=self.control/'profile.json';path.write_bytes(canonical(cfg));path.chmod(0o600);return path
 def prepare(self):
  self.stop=self.finalize();self.nextprofile=self.profile()
  with patch.object(self.up,'readiness',return_value=self.nextprofile),patch.object(self.up,'_quiet'),patch.object(self.up,'_child_quiet'),patch.object(P,'_unit',return_value={'LoadState':'not-found'}),patch.object(P,'_cgroup_members',return_value=set()),patch('executor.freqtrade_consumer.verify'):
   return self.up.prepare_next(self.spec)

class Forward(Fixture):
 def test_actual_original_identity_and_expiry_are_not_rewritten(self):
  self.assertEqual(sha256(canonical(self.old)),A._F70_RECORD_SHA)
  self.assertGreater(A.utc(self.old['expires_at']),NOW)
  A._engine_upgrade_old(self.old)
  bad=copy.deepcopy(self.old);bad['freqtrade_version_required']='2026.10'
  with self.assertRaisesRegex(ContractError,'exact_F70'):A._engine_upgrade_old(bad)
 def test_real_post_cleanup_SQLite_capture_recomputes_risk_and_preserves_scope_basis(self):
  before=sha256((self.control/A._ISOLATED_NAME).read_bytes());stop=self.finalize();A._engine_upgrade_stop(self.c,stop)
  self.assertEqual(set(stop['databases']),set(P.STATE_NAMES));self.assertEqual(stop['initial_equity'],'499.96235039')
  state=json.loads(stop['account_scope_final']['body'])
  self.assertEqual(state['peak_equity'],'500');self.assertEqual(state['day_start_equity'],'499.96235039')
  self.assertEqual(state['risk_day'],'2026-10-31');self.assertFalse(stop['final_risk']['new_entries_allowed'])
  self.assertEqual(stop['financial_reconciliation'],'UNVERIFIED_HISTORY_RETAINED')
  self.assertEqual(sha256((self.control/A._ISOLATED_NAME).read_bytes()),before)
  with self.c.connect()as c:
   self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(A._F70_PACKAGE,)).fetchone(),('STOPPED',))
   self.assertEqual(c.execute('SELECT state FROM account_gate_intents').fetchone(),('SETTLED',))
  self.up.runner.assert_not_called()
 def test_copied_old_gate_or_wrong_snapshot_is_not_a_final_PASS(self):
  stop=self.finalize()
  for kind in ('old_gate','wallet','snapshot','date'):
   bad=copy.deepcopy(stop)
   if kind=='old_gate':bad['final_risk']=bad['prior_risk']
   elif kind=='wallet':bad['initial_equity']='500'
   elif kind=='snapshot':bad['snapshot']['snapshot_sha256']='0'*64
   else:bad['prior_risk']['valid_until']='2026-11-01T00:00:00Z'
   with self.subTest(kind=kind),self.assertRaises(ContractError):A._engine_upgrade_stop(self.c,bad)
 def test_held_intent_or_open_position_never_released_by_stop_contract(self):
  with self.c.connect()as c:c.execute("UPDATE account_gate_intents SET state='UNKNOWN'")
  with self.assertRaisesRegex(ContractError,'still_held'):self.up._old()
  with self.c.connect()as c:c.execute("UPDATE account_gate_intents SET state='SETTLED'")
  with sqlite3.connect(self.state/'trades.dryrun.sqlite')as c:c.execute('UPDATE trades SET is_open=1')
  with self.assertRaisesRegex(ContractError,'wait_natural_flat'):self.up._flat(self.old)
  with self.c.connect()as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(A._F70_PACKAGE,)).fetchone(),('RUNNING',))
 def test_same_account_new_wallet_record_and_ref3_bind_without_resigning_or_old_mutation(self):
  before=(self.control/A._ISOLATED_NAME).read_bytes();record=self.prepare()
  conf=json.loads((self.c.directory/self.newpackage/'input/config.json').read_bytes())
  self.assertEqual(conf['dry_run_wallet'],499.96235039);self.assertEqual(A._isolated_scope(record),A._F70_SCOPE)
  self.assertEqual(record['account_gate_scope']['signal_ttl_seconds'],120)
  ref=A._engine_upgrade_reference(self.c,record)
  self.assertEqual(ref['schema_version'],3);self.assertEqual(len(ref['rows']),11)
  self.assertEqual(ref['rows'],sorted(self.base['rows']+[self.stop['row']],key=lambda r:r['digest']))
  self.assertEqual((self.control/A._ISOLATED_NAME).read_bytes(),before)
  with self.c.connect()as c:
   c.execute('BEGIN');A._isolated_stream_root(c,record,ref)
   self.assertEqual(c.execute('SELECT record FROM runs WHERE digest=?',(A._F70_PACKAGE,)).fetchone()[0],canonical(self.old))
  self.assertEqual(self.c._authoritative(record),record)
 def test_same_scope_old_intents_are_immutable_history_not_new_target(self):
  record=self.prepare()
  with self.c.connect()as c:
   row=P._rows(c,'SELECT * FROM account_gate_intents')[0];typed={k:P.typed(v)for k,v in row.items()}
   with self.assertRaisesRegex(ContractError,'cross_target'):A._isolated_new_delta('account_gate_intents',typed,record)
   self.assertFalse(A._isolated_new_delta('account_gate_intents',typed,record,shared_scope=True))
   ref=A._engine_upgrade_reference(self.c,record);c.execute('BEGIN');A._isolated_stream_root(c,record,ref)
  with self.c.connect()as c:c.execute("UPDATE account_gate_intents SET reason='FORGED' WHERE intent_id='old-intent'")
  with self.c.connect()as c:
   c.execute('BEGIN')
   with self.assertRaisesRegex(ContractError,'old_root_projection'):A._isolated_stream_root(c,record,ref)
 def test_new_wallet_500_or_new_account_or_TTL_change_rejected(self):
  record=self.prepare()
  for field in ('wallet','scope','ttl','stop'):
   bad=copy.deepcopy(record)
   if field=='wallet':
    path=self.c.directory/self.newpackage/'input/config.json';conf=json.loads(path.read_bytes());conf['dry_run_wallet']=500;path.chmod(0o600);path.write_bytes(_json(conf));bad['config_sha256']=sha256(path.read_bytes())
   elif field=='scope':bad['account_gate_scope']['account_id']='new-account'
   elif field=='ttl':bad['account_gate_scope']['signal_ttl_seconds']=60
   else:bad['engine_upgrade_f70_v1']['stop_sha256']='0'*64
   with self.subTest(field=field),self.assertRaises(ContractError):A._engine_upgrade_wallet(self.c,bad,self.stop)
 def test_peak_and_same_UTC_day_baseline_cannot_reset(self):
  record=self.prepare();ref=A._engine_upgrade_reference(self.c,record)
  with self.c.connect()as c:raw=c.execute('SELECT body FROM account_gate_scope').fetchone()[0]
  for field,value in (('peak_equity','499.96235039'),('day_start_equity','500')):
   body=json.loads(raw);body[field]=value
   with self.c.connect()as c:c.execute('UPDATE account_gate_scope SET body=?',(encoded(body),))
   with self.c.connect()as c:
    c.execute('BEGIN')
    with self.subTest(field=field),self.assertRaises(ContractError):A._isolated_stream_root(c,record,ref)
   with self.c.connect()as c:c.execute('UPDATE account_gate_scope SET body=?',(raw,))
 def test_AF5_guard_runs_twice_for_ref3(self):
  record=self.prepare();ref=A._engine_upgrade_reference(self.c,record)
  with patch.object(A,'_isolated_af5_fresh_guard')as guard,self.c.connect()as c:
   c.execute('BEGIN');A._isolated_history_guard(self.c,record,c,ref,stage='native_slot',uid=self.owner)
  self.assertEqual(guard.call_count,2)
 def test_missing_real_readiness_never_fences_healthy_F70(self):
  self.up.work.rmdir()
  with self.assertRaises(ContractError):self.up.stop_once({})
  self.up.runner.assert_not_called();self.assertFalse(self.up.work.exists())
  with self.c.connect()as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(A._F70_PACKAGE,)).fetchone(),('RUNNING',))
 def test_preparation_unknown_keeps_guard_closed_without_rewrite_or_retry(self):
  record=self.prepare();before=(self.c.directory/self.newpackage/'input/config.json').read_bytes()
  with patch.object(self.up,'readiness',return_value=self.nextprofile),patch.object(self.up,'_quiet'),patch.object(self.up,'_child_quiet'):
   with self.assertRaisesRegex(ContractError,'preparation_unknown'):self.up.prepare_next(self.spec)
  self.assertEqual((self.c.directory/self.newpackage/'input/config.json').read_bytes(),before)
 def test_start_send_occurs_outside_all_SQL_transactions_and_is_not_repeated_when_unknown(self):
  record=self.prepare();ref=A._engine_upgrade_reference(self.c,record);supervisor=N.NativeSupervisor.__new__(N.NativeSupervisor)
  supervisor.consumer=self.c;supervisor.limits=NS(uid=65532);active=[];real=self.c.connect
  @contextlib.contextmanager
  def tracked():
   c=real();active.append(c)
   try:
    with c:yield c
   finally:active.remove(c)
  def send(argv):self.assertFalse(active);return NS(returncode=0)
  plan={'unit':'qf-native-'+record['run_id']+'.service','argv':['SYNTHETIC_NO_EXEC'],'plan_sha256':'b'*64}
  with patch.object(self.c,'connect',tracked),patch.object(A,'_isolated_reference',return_value=ref),patch.object(A,'_isolated_history_guard'),patch.object(A,'_isolated_stream_root'),patch.object(supervisor,'_preflight'),patch.object(supervisor,'_inspect',side_effect=[None,{'ActiveState':'active'}]),patch.object(supervisor,'_verify_unit',return_value={'synthetic':True}),patch.object(supervisor,'_command',side_effect=send)as command:
   self.assertEqual(supervisor._start_upgrade_fixed(record,plan,{}),{'synthetic':True});self.assertEqual(command.call_count,1)
  with patch.object(A,'_isolated_reference',return_value=ref),patch.object(A,'_isolated_history_guard'),patch.object(supervisor,'_preflight'),patch.object(supervisor,'_inspect',return_value=None),patch.object(supervisor,'_command')as command:
   with self.assertRaisesRegex(ContractError,'unknown_inspect_only'):supervisor._start_upgrade_fixed(record,plan,{})
   command.assert_not_called()

 def lifecycle_backend(self,unknown_child=False,held_after_fence=False):
  self.up.work.rmdir();self.spec.update(parent_pid=123,parent_birth=456)
  states={'parent':True,'child':True};sent=[]
  def unit(name):
   parent=name=='qf-native-supervisor.service';active=states['parent'if parent else'child']
   value={k:''for k in('SourcePath','DropInPaths','Triggers','TriggeredBy','OnFailure','PartOf','BindsTo','BoundBy','RequiredBy','WantedBy')}
   value.update(LoadState='loaded',ActiveState='active'if active else'inactive',SubState='running'if active else'dead',MainPID=str(123 if parent else 3209920)if active else'0',ControlPID='0',Restart='no',Transient='yes')
   return value
  def birth(pid):
   if pid==123:return 456
   raise FileNotFoundError('synthetic quiet PID')
  def runner(argv,**kw):
   if argv[1]=='stop':
    sent.append(argv[3]);parent=argv[3]=='qf-native-supervisor.service'
    if not parent and unknown_child:raise N.subprocess.TimeoutExpired(argv,6)
    states['parent'if parent else'child']=False
    if parent and held_after_fence:
     with self.c.connect()as c:c.execute("UPDATE account_gate_intents SET state='UNKNOWN'")
    return NS(returncode=0,stdout=b'',stderr=b'')
   return NS(returncode=0,stdout=b'Result=success\nExecMainCode=1\nExecMainStatus=0\n',stderr=b'')
  self.up.runner=Mock(side_effect=runner)
  return sent,[patch.object(self.up,'readiness',return_value=self.root/'synthetic_profile'),patch.object(self.up,'_live_f70'),patch.object(P,'_unit',side_effect=unit),patch.object(P,'_birth',side_effect=birth),patch.object(P,'_cgroup_members',return_value=set()),patch.object(N,'public_quotes',return_value=self.quotes)]
 def test_lifecycle_sends_parent_then_one_child_stop_and_never_holds_SQL_across_send(self):
  sent,patches=self.lifecycle_backend();active=[];real=self.c.connect
  @contextlib.contextmanager
  def tracked():
   c=real();active.append(c)
   try:
    with c:yield c
   finally:active.remove(c)
  runner=self.up.runner.side_effect
  def checked(argv,**kw):self.assertFalse(active);return runner(argv,**kw)
  with contextlib.ExitStack()as stack:
   for p in patches:stack.enter_context(p)
   stack.enter_context(patch.object(self.c,'connect',tracked));self.up.runner.side_effect=checked
   stop=self.up.stop_once(self.spec)
   self.assertEqual(sent,['qf-native-supervisor.service','qf-native-'+A._F70_RUN+'.service'])
   self.assertEqual(stop['reason'],'ENGINE_UPGRADE')
   with self.assertRaises(ContractError):self.up.stop_once(self.spec)
   self.assertEqual(len(sent),2)
 def test_unknown_child_stop_is_inspected_not_resent_and_has_no_STOPPED_or_ref3(self):
  sent,patches=self.lifecycle_backend(unknown_child=True)
  with contextlib.ExitStack()as stack:
   for p in patches:stack.enter_context(p)
   with self.assertRaises(N.subprocess.TimeoutExpired):self.up.stop_once(self.spec)
   self.assertFalse(self.up.inspect()['actuators'])
   with self.assertRaisesRegex(ContractError,'existing_attempt_inspect_only'):self.up.stop_once(self.spec)
  self.assertEqual(len(sent),2);self.assertTrue((self.up.work/'CHILD_STOP_SENT.json').exists())
  self.assertFalse((self.control/A._F70_STOP_NAME).exists());self.assertFalse((self.control/A._F70_REF3_NAME).exists())
  with self.c.connect()as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(A._F70_PACKAGE,)).fetchone(),('RUNNING',))
 def test_new_unknown_intent_after_parent_fence_keeps_original_child_managing(self):
  sent,patches=self.lifecycle_backend(held_after_fence=True)
  with contextlib.ExitStack()as stack:
   for p in patches:stack.enter_context(p)
   with self.assertRaisesRegex(ContractError,'still_held'):self.up.stop_once(self.spec)
  self.assertEqual(sent,['qf-native-supervisor.service']);self.assertFalse((self.up.work/'CHILD_STOP_SENT.json').exists())
  with self.c.connect()as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(A._F70_PACKAGE,)).fetchone(),('RUNNING',))
 def test_interrupted_wallet_files_leave_new_guard_closed_and_never_redo_old_stop(self):
  self.stop=self.finalize();p=self.profile();real=self.up._replace_exact
  def broken(path,*args):
   if path.name=='binding.json':raise OSError('synthetic interruption after config replace')
   return real(path,*args)
  with patch.object(self.up,'readiness',return_value=p),patch.object(self.up,'_quiet'),patch.object(self.up,'_child_quiet'),patch.object(P,'_unit',return_value={'LoadState':'not-found'}),patch.object(P,'_cgroup_members',return_value=set()),patch('executor.freqtrade_consumer.verify'),patch.object(self.up,'_replace_exact',side_effect=broken):
   with self.assertRaises(OSError):self.up.prepare_next(self.spec)
  with self.c.connect()as c:r=json.loads(c.execute('SELECT record FROM runs WHERE digest=?',(self.newpackage,)).fetchone()[0])
  self.assertFalse((self.control/A._F70_REF3_NAME).exists())
  with self.assertRaisesRegex(ContractError,'forward_history_reference_required'):A._engine_upgrade_reference(self.c,r)
  self.up.runner.assert_not_called()
 def test_selection_is_fixed_config_CAS_and_does_not_start_any_service(self):
  record=self.prepare();cfg={'selected_package_sha256':self.newpackage,'limits':{},'preflight':{}}
  raw=P.post_bytes(cfg);path=self.control/'f70_next_native_runtime_v1.json';path.write_bytes(raw);path.chmod(0o600)
  self.spec['next_runtime_sha256']=sha256(raw)
  supervisor=Mock();supervisor.plan.return_value={'synthetic':True}
  with patch.object(self.up,'readiness'),patch.object(self.up,'_quiet'),patch.object(self.up,'_child_quiet'),patch.object(N,'NativeLimits'),patch.object(N,'NativeSupervisor',return_value=supervisor):
   out=self.up.select_next(self.spec,record);self.assertFalse(out['start_sent'])
   self.assertEqual(json.loads(N.CONFIG.read_bytes())['selected_package_sha256'],self.newpackage)
   with self.assertRaisesRegex(ContractError,'selection_CAS_changed'):self.up.select_next(self.spec,record)
  self.up.runner.assert_not_called()

 def readiness_inputs(self):
  original_profile=self.profile();fixed=self.control/'f70_next_native_profile_v1.json';fixed.write_bytes(original_profile.read_bytes());fixed.chmod(0o600)
  frozen={'strategy_sha256':self.manifest['files']['strategy.py']['sha256'],'data_sha256':json.loads(self.files['evidence.json'])['data_sha256'],'config_sha256':'c'*64,'evaluation_sha256':'d'*64,'input_version':'SYNTHETIC_ONLY'}
  ready={'schema_version':1,'package_sha256':self.newpackage,'signed_evidence_sha256':sha256(self.files['evidence.json']),
   'frozen_input_sha256':digest(frozen),'analyses':{},'receiver_intake_sha256':'a'*64,'release_sha256':'b'*64,'TEST':True,'LIVE':False}
  for tag in('lookahead','recursive'):
   output=b''if tag=='lookahead'else b'No variance on indicator(s) found due to recursive formula.\nNo lookahead bias on indicators found.\n'
   streams={'stdout':b'','stderr':output};item={'input_binding_sha256':digest(frozen),'returncode':0,'argv':['-m','freqtrade',tag+'-analysis'],'artifact':None}
   for name,raw in streams.items():
    path=self.control/('f70_'+tag+'.'+name);path.write_bytes(raw);path.chmod(0o600);item[name]=pin(raw)
   artifacts=[]
   if tag=='lookahead':
    raw=('strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\n'+self.manifest['strategy_class']+',False,30,0,0,\n').encode()
    path=self.control/'f70_lookahead.csv';path.write_bytes(raw);path.chmod(0o600);item['artifact']=pin(raw);artifacts=[{'path':'/SYNTHETIC/lookahead.csv',**pin(raw)}]
   invocation={'argv':item['argv'],'input_binding':frozen,'attempt_id':'1'*32}
   result={'exit_code':0,'invocation_binding':digest(invocation),'attempt_id':'1'*32,'stdout_sha256':sha256(streams['stdout']),'stderr_sha256':sha256(streams['stderr']),'artifacts':artifacts,'timed_out':False,'resource_stop':False}
   execution={'status':'EXITED','invocation':invocation,'result':result,'binding':digest(invocation)}
   raw=P.post_bytes(execution);path=self.control/('f70_'+tag+'.execution.json');path.write_bytes(raw);path.chmod(0o600);item['execution']=pin(raw);ready['analyses'][tag]=item
  spec={'schema_version':1,'reason':'ENGINE_UPGRADE','package_sha256':self.newpackage,'native_profile_sha256':sha256(fixed.read_bytes()),'readiness_sha256':'0'*64,
    'parent_pid':123,'parent_birth':456,'receiver_intake_sha256':'a'*64,'release_sha256':'b'*64,'original_runtime_sha256':sha256(self.runtime),'next_runtime_sha256':'e'*64}
  self.save_readiness(spec,ready)
  return spec,ready
 def save_readiness(self,spec,ready):
  raw=P.post_bytes(ready);p=self.control/'f70_engine_upgrade_readiness_v1.json';p.write_bytes(raw);p.chmod(0o600);spec['readiness_sha256']=sha256(raw)
 @contextlib.contextmanager
 def synthetic_source_boundary(self):
  protected=P.protected
  def scoped(path,*args,**kw):
   if str(path).startswith(A._F70_ACTUAL_SDK_ROOT)or str(path).endswith(A._F70_PACKAGE+'/input/strategies/strategy.py'):
    return b'SYNTHETIC ACTUAL SDK BOUNDARY MOCK; no host/source proof claimed'
   return protected(path,*args,**kw)
  with patch.object(P,'protected',side_effect=scoped),patch('producer.contract_v1.verify'),patch('executor.native_prepare_profile.prepare_profile',return_value=({},{})):
   yield
 def test_readiness_binds_original_analysis_receipts_and_allows_empty_original_stream(self):
  spec,ready=self.readiness_inputs()
  with self.synthetic_source_boundary():self.assertEqual(self.up.readiness(spec),self.control/'f70_next_native_profile_v1.json')
  self.assertEqual(ready['analyses']['lookahead']['stdout']['bytes'],0)
  self.up.runner.assert_not_called()
 def test_analysis_from_other_frozen_input_or_cached_csv_cannot_fence_original(self):
  spec,ready=self.readiness_inputs();path=self.control/'f70_lookahead.execution.json';original=path.read_bytes()
  for kind in('other_input','different_attempt','csv_from_other_run'):
   execution=json.loads(original)
   if kind=='other_input':execution['invocation']['input_binding']['data_sha256']='f'*64
   elif kind=='different_attempt':execution['result']['attempt_id']='2'*32
   else:execution['result']['artifacts']=[]
   execution['binding']=digest(execution['invocation']);execution['result']['invocation_binding']=execution['binding']
   raw=P.post_bytes(execution);path.write_bytes(raw);ready['analyses']['lookahead']['execution']=pin(raw);self.save_readiness(spec,ready)
   with self.synthetic_source_boundary(),self.subTest(kind=kind),self.assertRaises(ContractError):self.up.readiness(spec)
  self.up.runner.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
