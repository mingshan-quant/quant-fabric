import ast,copy,hashlib,importlib.util,json,sqlite3,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
HERE=Path(__file__).resolve().parents[1]
W=HERE.parents[2]/'local-producer-hub-executor-worktree'
sys.dont_write_bytecode=True;sys.path.insert(0,str(W));sys.path.insert(0,str(HERE/'source'));sys.path.insert(0,str(HERE))
import prepare_once as Q,ordinary_context as P,ordinary_stages as M,generate_fixed as G
from executor import freqtrade_consumer as C,account_native_root as A,keyless_test_incident_root_source_v1 as R,native_prepare_profile as NP
from producer import contract_v1 as K
P.initialize_helpers((HERE/'source/original_prepare_483c.py').read_bytes(),(HERE/'source/original_adopt.py').read_bytes())
NOW=datetime(2026,10,27,6,tzinfo=timezone.utc)
class Clock:
 @classmethod
 def now(cls,tz):return NOW
class PreparationTests(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory(dir=HERE/'tests');self.addCleanup(t.cleanup);self.base=Path(t.name)
  self.c=C.Consumer(None,self.base/'consumer');self.events=[];self.current=None
  with self.c.connect()as db:
   db.execute('CREATE TABLE account_gate_scope(scope TEXT PRIMARY KEY,value BLOB)')
   db.execute('CREATE TABLE account_gate_intents(scope TEXT,intent_id TEXT,body BLOB,PRIMARY KEY(scope,intent_id))')
   db.execute('INSERT INTO runs VALUES(?,?,?,?,?)',('a'*64,'old','UNVERIFIED','2026-10-26T00:00:00Z',b'{"old":true}'))
  self.x=NS(C=C,A=A,P=R,K=K);self.old=Q.summary_connection(self.x,sqlite3.connect(self.c.db))
  cfg={'environment':'TEST','exchange':'binance','account_id':Q.ACCOUNT,'source_commit':Q.RELEASE.name,
   'legacy_run_ids':[],'entry_mode':'STRATEGY','live_enabled':False,'adapter_status':'TEST_NATIVE_SHARED_BRIDGE_V2',
   'max_order_notional':'50','leverage':'1','signal_ttl_seconds':120}
  extra={'account_gate_scope':cfg,'account_gate_config_sha256':A.digest(cfg),'account_execution_role':'ORIGINAL_STRATEGY',
   'native_profile_sha256':G.PROFILE}
  manifest={'strategy_class':'QFDiagShort1mV3','producer_id':'synthetic','expires_at':'2026-11-04T00:00:00Z'}
  files={'params.json':b'{}\n','strategy.py':b'class QFDiagShort1mV3: pass\n','config_fragment.json':b'{"pairs":["ETH/USDT:USDT"],"leverage_max":1}'}
  intake=self.base/'intake.sqlite3'
  with sqlite3.connect(intake)as db:
   db.execute('CREATE TABLE packages(digest TEXT,status TEXT,manifest BLOB,archive BLOB)')
   db.execute('INSERT INTO packages VALUES(?,?,?,?)',(Q.PACKAGE,'VERIFIED',K.canonical(manifest),b'archive'))
  self.c.intake=NS(connect=lambda:sqlite3.connect(intake),key=lambda producer:'synthetic-not-real-key')
  def fresh(target,db):
   self.assertTrue(db.in_transaction);self.assertEqual(target['run_id'],Q.RUN);self.assertEqual(target['account_gate_scope']['account_id'],Q.ACCOUNT)
   self.events.append(('fresh',db.in_transaction));self.current=db
  for obj,name,val in ((C,'unpack',lambda b:(manifest,files)),(C,'validate_manifest',lambda *a,**kw:None),(C,'verify',lambda *a:None),
    (C,'validate_contents',lambda *a:None),(C,'identity_hash',lambda m:Q.PACKAGE),(C,'parameter_mode',lambda *a:'DEFAULTS'),
    (C,'config_for',lambda f:{}),(NP,'prepare_profile',lambda *a,**kw:(extra,{})),(NP,'check_profile',lambda *a,**kw:None),
    (A,'_isolated_af5_fresh_guard',fresh),(Q,'datetime',Clock)):
   p=patch.object(obj,name,val);p.start();self.addCleanup(p.stop)
  self.tail=lambda:self.events.append(('tail',self.current.in_transaction))
 def execute(self):return Q.original_prepare_once(self.x,self.c,self.old,self.base/'fixed-profile',self.tail)
 def count(self):
  with sqlite3.connect(self.c.db)as db:return db.execute('SELECT COUNT(*) FROM runs').fetchone()[0]
 def test_original_consumer_prepare_real_sqlite_commits_only_one_blob(self):
  r=self.execute();self.assertFalse(r['resumed']);self.assertEqual(self.count(),2);self.assertNotIn('connect',self.c.__dict__)
  self.assertEqual(self.events,[('fresh',True),('tail',True),('fresh',True)])
  with sqlite3.connect(self.c.db)as db:
   self.assertEqual(db.execute('SELECT typeof(record),status FROM runs WHERE digest=?',(Q.PACKAGE,)).fetchone(),('blob','PREPARED'))
   self.assertEqual(Q.summary_connection(self.x,db,self.c._authoritative(r)),self.old)
 def test_before_fresh_refusal_no_prepare_writes(self):
  with patch.object(A,'_isolated_af5_fresh_guard',side_effect=RuntimeError('AF5_CHANGED')):
   with self.assertRaisesRegex(RuntimeError,'AF5_CHANGED'):self.execute()
  self.assertEqual(self.count(),1);self.assertFalse((self.c.directory/Q.PACKAGE).exists());self.assertNotIn('connect',self.c.__dict__)
 def test_after_old_record_change_rolls_back_preserves_preimage(self):
  self.tail=lambda:self.current.execute("UPDATE runs SET status='RUNNING' WHERE run_id='old'")
  with self.assertRaisesRegex(RuntimeError,'ROOT10'):self.execute()
  self.assertEqual(self.count(),1)
  with sqlite3.connect(self.c.db)as db:self.assertEqual(db.execute("SELECT status FROM runs WHERE run_id='old'").fetchone(),('UNVERIFIED',))
 def test_new_scope_is_not_filtered(self):
  self.tail=lambda:self.current.execute('INSERT INTO account_gate_scope VALUES(?,?)',('newscope',b'500'))
  with self.assertRaisesRegex(RuntimeError,'ROOT10'):self.execute()
  self.assertEqual(self.count(),1)
 def test_new_order_is_not_filtered(self):
  self.tail=lambda:self.current.execute('INSERT INTO order_events VALUES(?,?,?)',('new',Q.RUN,b'{}'))
  with self.assertRaisesRegex(RuntimeError,'ROOT10'):self.execute()
 def test_new_intent_is_not_filtered(self):
  self.tail=lambda:self.current.execute('INSERT INTO account_gate_intents VALUES(?,?,?)',('newscope','id',b'{}'))
  with self.assertRaisesRegex(RuntimeError,'ROOT10'):self.execute()
 def test_new_run_status_change_rejects(self):
  self.tail=lambda:self.current.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(Q.PACKAGE,))
  with self.assertRaisesRegex(RuntimeError,'PREPARED_BLOB'):self.execute()
 def test_new_blob_to_text_rejects(self):
  self.tail=lambda:self.current.execute('UPDATE runs SET record=CAST(record AS TEXT) WHERE digest=?',(Q.PACKAGE,))
  with self.assertRaisesRegex(RuntimeError,'PREPARED_BLOB'):self.execute()
 def test_tail_interruption_rolls_back_and_leaves_created_inputs_query_only(self):
  def fail():raise KeyboardInterrupt('before commit')
  self.tail=fail
  with self.assertRaises(KeyboardInterrupt):self.execute()
  self.assertEqual(self.count(),1);self.assertTrue((self.c.directory/Q.PACKAGE/'input/binding.json').exists());self.assertNotIn('connect',self.c.__dict__)
  with self.assertRaisesRegex(K.ContractError,'orphan_preparation'):self.execute()
 def test_repeat_existing_record_rejected_before_resume(self):
  self.execute()
  with self.assertRaisesRegex(RuntimeError,'EXISTING_RUN'):self.execute()
  self.assertEqual(self.count(),2)
 def test_window_starts_while_prepare_work_rejects_before_commit(self):
  def tail():Q.datetime=NS(now=lambda tz:datetime(2026,10,27,6,30,tzinfo=timezone.utc))
  self.tail=tail
  with self.assertRaisesRegex(RuntimeError,'WINDOW_ALREADY'):self.execute()
  self.assertEqual(self.count(),1)
 def test_transaction_lost_rejects(self):
  c=sqlite3.connect(self.c.db)
  with self.assertRaisesRegex(RuntimeError,'TRANSACTION_LOST'):
   with Q._PrepareTransaction(c,lambda c:None,lambda c:None)as proxy:proxy.execute('BEGIN IMMEDIATE');proxy.rollback()

class BindingTests(unittest.TestCase):
 def setUp(self):
  files=json.loads((HERE/'evidence/EXECUTION62_MEMBER_PINS.json').read_bytes());files['executor/account_native_root.py']={'bytes':65,'sha256':'9'*64}
  self.actual={'controller_head':'b'*40,'controller_manifest':G.canonical({'files':files})+b'\n','controller_custody':b'{"synthetic":true}\n','record':None,'committed':None}
  p=patch.object(G,'KNOWN_CONTROLLER',{'head':'b'*40,'manifest':G.pin(self.actual['controller_manifest']),'custody':G.pin(self.actual['controller_custody']),'account_root':files['executor/account_native_root.py']});p.start();self.addCleanup(p.stop)
 def prepared(self):
  r={'package_sha256':Q.PACKAGE,'run_id':Q.RUN,'mode':'DRYRUN','native_profile_sha256':G.PROFILE,'account_execution_role':'ORIGINAL_STRATEGY',
   'account_gate_scope':{'environment':'TEST','exchange':'binance','account_id':Q.ACCOUNT,'source_commit':G.HEAD,'legacy_run_ids':[]}}
  raw=G.canonical(r);v=G.bind('prepare',self.actual)
  c={'kind':'CONSUMER_PREPARED_INPUTS_ONLY_QUOTA_NOT_YET_MOUNTED','record':r,'source_commit':G.HEAD,'controller_source_commit':self.actual['controller_head'],
   'controller_manifest':v['CONTROLLER_MANIFEST_PIN'],'controller_custody':v['CONTROLLER_CUSTODY_PIN'],'old_ledger_unchanged':True,
   'row':{'digest':Q.PACKAGE,'run_id':Q.RUN,'status':'PREPARED','prepared_at':'2026-10-27T06:00:00Z','record':{'sqlite_blob_hex':raw.hex()}},
   **{k:False for k in('filesystem_quota_ready','stop','start','financial_admission','LIVE')}}
  self.actual.update(record=raw,committed=G.canonical(c));return r,c
 def test_defaults_refuse_before_io(self):
  with patch.object(Q,'components',side_effect=AssertionError('IO')):
   with self.assertRaisesRegex(RuntimeError,'SEAL_NOT_FROZEN'):Q.prepare(lambda:None)
  with patch.object(G.Path,'read_bytes',side_effect=AssertionError('IO')):
   with self.assertRaisesRegex(ValueError,'DEFAULT_OFF'):G.generate('install')
 def test_record_default_refuses_before_io(self):
  with patch.object(P,'read',side_effect=AssertionError('IO')):
   with self.assertRaisesRegex(ValueError,'PINS_REQUIRED'):P.record_row(None)
 def test_actual_fields_separate_execution_controller(self):
  v=G.bind('prepare',self.actual);self.assertEqual(v['CONTROLLER_HEAD'],'b'*40);self.assertNotIn('RECORD_PIN',v);self.assertEqual(P.HEAD,G.HEAD)
 def test_unfixed_controller_even_with_same_members_rejects(self):
  self.actual['controller_head']='c'*40
  with self.assertRaisesRegex(ValueError,'ROOT713'):G.bind('prepare',self.actual)
 def test_custody_bytes_not_just_shape_rejects(self):
  self.actual['controller_custody']=b'{"synthetic":false}\n'
  with self.assertRaisesRegex(ValueError,'ROOT713'):G.bind('prepare',self.actual)
 def test_one_other_member_change_rejects(self):
  m=json.loads(self.actual['controller_manifest']);n=next(n for n in m['files']if n!='executor/account_native_root.py');m['files'][n]['sha256']='a'*64;self.actual['controller_manifest']=G.canonical(m)
  with self.assertRaisesRegex(ValueError,'OTHER26'):G.bind('prepare',self.actual)
 def test_extra_command_field_rejects(self):
  self.actual['command']='ignored?'
  with self.assertRaisesRegex(ValueError,'DEFAULT_OFF'):G.bind('prepare',self.actual)
 def test_controller_path_rejects(self):
  self.actual['controller_head']='../../root'
  with self.assertRaisesRegex(ValueError,'HEAD'):G.bind('prepare',self.actual)
 def test_preparation_may_not_accept_fake_future_record(self):
  self.prepared()
  with self.assertRaisesRegex(ValueError,'NO_PRETEND'):G.bind('prepare',self.actual)
 def test_stage_requires_actual_record(self):
  with self.assertRaisesRegex(ValueError,'ORIGINAL_BYTES'):G.bind('cold',self.actual)
 def test_exact_prepared_binding(self):
  self.prepared();v=G.bind('cold',self.actual);self.assertEqual(v['RECORD_PIN'],G.pin(self.actual['record']))
 def test_wrong_scope_rejects(self):
  r,c=self.prepared();r['account_gate_scope']['account_id']='qfthin-isolated-20261027';self.actual['record']=G.canonical(r)
  with self.assertRaisesRegex(ValueError,'AF6_RECORD'):G.bind('cold',self.actual)
 def test_text_record_rejects(self):
  r,c=self.prepared();c['row']['record']=self.actual['record'].decode();self.actual['committed']=G.canonical(c)
  with self.assertRaisesRegex(ValueError,'PREPARE_COMMIT'):G.bind('cold',self.actual)
 def test_parent_two_fixed_readonly_bindings_only(self):
  with patch.object(P,'controller_release',return_value=P.RELEASE.parent/('b'*40)):
   old=P.parent_argv(P.controller_release());new=M.parent_argv(P)
  a=[v for v in old if v.startswith('--property=BindReadOnlyPaths=')][0];b=[v for v in new if v.startswith('--property=BindReadOnlyPaths=')][0]
  self.assertEqual(b,a+' '+str(P.E/'R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE'));self.assertEqual([v for v in old if v!=a],[v for v in new if v!=b])
 def test_parent_wrong_existing_bind_refuses(self):
  with patch.object(P,'controller_release',return_value=P.RELEASE),patch.object(P,'parent_argv',return_value=['--property=BindReadOnlyPaths=/root','--property=ProtectHome=tmpfs']):
   with self.assertRaisesRegex(ValueError,'NAMESPACE'):M.parent_argv(P)
 def test_runner_complete_ast_identical(self):
  def get(path):return ast.dump(next(n for n in ast.parse(path.read_bytes()).body if isinstance(n,ast.ClassDef)and n.name=='_OnceNativeStart'),include_attributes=False)
  self.assertEqual(get(HERE/'original/ordinary_stages.py'),get(HERE/'source/ordinary_stages.py'))
 def test_original_four_helpers_exact(self):
  fixed=json.loads((HERE/'SOURCE_TEMPLATE_PINS.json').read_bytes())
  for n in('probe_adapter.py','original_prepare_483c.py','original_adopt.py','original_cold.py'):
   self.assertEqual(G.pin((HERE/'source'/n).read_bytes()),fixed['source/'+n])
 def test_generate_prepare_create_only_and_stage_complete(self):
  # R2 reuses existing cold proof: no prepare/cold generation is available.
  for mode in ('prepare','cold'):
   with self.assertRaisesRegex(ValueError,'POST_COLD'):G.generate(mode,self.actual)
  t=tempfile.TemporaryDirectory(dir=HERE/'tests');self.addCleanup(t.cleanup);temp=Path(t.name)
  import shutil
  for name in('source','evidence'):shutil.copytree(HERE/name,temp/name)
  shutil.copyfile(HERE/'SOURCE_TEMPLATE_PINS.json',temp/'SOURCE_TEMPLATE_PINS.json')
  with patch.object(G,'HERE',temp):
   self.prepared();p={'bytes':3,'sha256':'a'*64};seal={'reference_pin':p,'proof_pins':{n:p for n in G.PROOFS},'install_pin':None,'start_pin':None,'loaded_pin':None}
   out,info=G.generate('install',self.actual,seal);self.assertEqual(len(info['files']),8)
   with self.assertRaisesRegex(ValueError,'QUERY_ONLY'):G.generate('install',self.actual,seal)
   self.assertEqual(info['bindings']['RECORD_PIN'],G.pin(self.actual['record']))
   self.assertEqual(set(info['files']),{'source/'+n for n in G.NAMES}|{'evidence/SDK523.json','AF6_INSTALL_DRIVER.py'})

if __name__=='__main__':unittest.main(verbosity=2)
