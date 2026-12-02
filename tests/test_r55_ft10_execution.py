"""Fixed 9/10 contracts and preparation only; not a Hub/image/trade PASS.

Real engine/module evidence is collected separately. Signatures are explicitly
mocked only in the existing deterministic Consumer fixture.
"""
import copy,io,json,os,sqlite3,sys,tempfile,unittest,zipfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from producer.contract_v1 import ContractError,canonical,identity_hash,sha256
from executor import native_prepare_profile as P,account_native_client as A,freqtrade_bootstrap as B
from executor import freqtrade_native_supervisor as N
from test_freqtrade_consumer import IntakeFixture,mod,NOW
from test_native_supervisor import limits

def profile(engine=A.OFFICIAL_FT10_ENGINE):
 e=copy.deepcopy(engine);r=e['rootfs']
 return {'schema_version':1,'engine':e,'readonly_runtime_mounts':[[r+src,dst] for src,dst in
     (('/usr/local','/usr/local'),('/usr/lib','/usr/lib'),('/usr/lib','/lib'),('/usr/lib/x86_64-linux-gnu','/lib64'),
      ('/freqtrade','/freqtrade'),('/usr/share','/usr/share'))]+[[str(Path(r).parent/'official-site'),'/qf-official-site']]}
def binding(engine=A.OFFICIAL_FT10_ENGINE):
 p=profile(engine);h=sha256(canonical(p));d='a'*64
 version=engine['freqtrade_version']
 return {'mode':'DRYRUN','freqtrade_version_required':version,'package_sha256':d,'run_id':P.execution_run_id(d,version),
         'execution_profile':p,'execution_profile_sha256':h,'native_profile_sha256':'b'*64,
         'native_account_adapter_status':P.ADAPTER,'account_execution_role':'ORIGINAL_STRATEGY',
         'daily_support_sha256':{n:'b'*64 for n in P.SUPPORT},
         'account_gate_scope':{'environment':'TEST','execution_profile_sha256':h,'entry_mode':'STRATEGY','adapter_status':P.ADAPTER}}
class FixedContracts(unittest.TestCase):
 def test_seven_file_TEST_support_needs_no_new_mode_module_and_cannot_enable_LIVE(self):
  r=binding();r['account_gate_scope']['live_enabled']=False
  r['daily_support_sha256'].pop('executor/execution_environment.py',None)
  with patch.dict(sys.modules,{'executor.execution_environment':None}):
   self.assertEqual(B.execution_environment(r),'TEST')
   self.assertTrue(B.exchange_mode_matches(r,{'dry_run':True}))
   self.assertFalse(B.exchange_mode_matches(r,{'dry_run':False}))
   self.assertTrue(B.order_id_valid(r,'dry_run_original'));self.assertFalse(B.order_id_valid(r,'123'))
   live=dict(r,mode='LIVE',account_gate_scope={'environment':'LIVE','live_enabled':True})
   with self.assertRaises(ModuleNotFoundError):B.execution_environment(live)
 def test_support_builder_uses_current_release_without_old_hash_whitelist(self):
  from tools.build_input_support import consumer_source
  raw,receipt=consumer_source(ROOT)
  self.assertEqual(receipt['current_sha256'],sha256((ROOT/'executor/freqtrade_consumer.py').read_bytes()))
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory).resolve();(root/'executor').mkdir()
   (root/'executor/freqtrade_consumer.py').write_bytes((ROOT/'executor/freqtrade_consumer.py').read_bytes()+b'\n# unknown complete source\n')
   changed,receipt=consumer_source(root)
   self.assertEqual(changed,(root/'executor/freqtrade_consumer.py').read_bytes())
   self.assertEqual(receipt['selected_sha256'],sha256(changed))
   self.assertEqual(receipt['selection'],'current_frozen_release')
 def test_legacy_pins_and_run_salt_unchanged(self):
  self.assertEqual(A.MODEL_DELETE_SDK_FILES['freqtradebot.py'],'74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294')
  self.assertEqual(P.execution_run_id('a'*64,'2026.9'),'dry-'+sha256(('a'*64+':freqtrade2026.9:v1').encode())[:32])
  self.assertNotEqual(P.execution_run_id('a'*64,'2026.9'),P.execution_run_id('a'*64,'2026.10'))
  self.assertEqual(A.model_sdk_files(),A.MODEL_DELETE_SDK_FILES)
 def test_fixed10_profile_and_version_specific_sdk(self):
  r=binding();self.assertEqual(P.check_execution_binding(r),'2026.10');self.assertEqual(A.model_sdk_files(r),A.MODEL_DELETE_SDK_FILES_2026_10)
  for key in ('image','image_id','platform','rootfs','python_entry_sha256'):
   bad=copy.deepcopy(r);bad['execution_profile']['engine'][key]='untrusted'
   with self.subTest(key=key),self.assertRaises((ContractError,A.Blocked)):P.check_execution_binding(bad)
  bad=copy.deepcopy(r);bad['execution_profile']['readonly_runtime_mounts'][0][0]='/var/lib/containers/private'
  with self.assertRaisesRegex(ContractError,'official_mount_boundary'):P.check_execution_binding(bad)
  bad=copy.deepcopy(r);bad['freqtrade_version_required']='2027.1'
  with self.assertRaises(ContractError):P.check_execution_binding(bad)
 def test_hub_official11_rejects_wrong_architecture_and_interpreter_before_file_checks(self):
  r=binding(A.OFFICIAL_FT11_ENGINE)
  r['account_gate_scope']['live_enabled']=False
  for machine, interpreter in (('aarch64',r['execution_profile']['engine']['python_entry']),
                               ('x86_64','/tmp/different-python')):
   with self.subTest(machine=machine, interpreter=interpreter), \
        patch.dict(sys.modules,{'freqtrade':NS(__version__='2026.11')}), \
        patch('platform.machine',return_value=machine), \
        patch.object(sys,'version_info',(3,14,0)),patch.object(sys,'executable',interpreter):
    with self.assertRaisesRegex(RuntimeError,'native_TEST_runtime_required'):
     B.verify_engine_runtime(r)
 def test_native11_plan_refuses_mismatched_or_missing_official_limits(self):
  r=binding(A.OFFICIAL_FT11_ENGINE)
  c=NS(_authoritative=lambda row:row)
  for prior in (None,profile()):
   with patch.object(N.NativeLimits,'validate'):
    with self.assertRaisesRegex(ContractError,'native_run_engine_profile_mismatch'):
     N.NativeSupervisor(c,limits(execution_profile=prior)).plan(r)
 def test_readonly_site_cannot_cross_engine_roots(self):
  with tempfile.TemporaryDirectory() as tmp:
   parent=Path(tmp).resolve()
   old=parent/'old'/'rootfs';old.mkdir(parents=True)
   site=old.parent/'official-site';site.mkdir()
   new=parent/'new'/'rootfs';new.mkdir(parents=True)
   with self.assertRaisesRegex(ContractError,'native_official_physical_source'):
    N._official_readonly(site,new,directory=True)
 def test_process_engine_rejects_mixed_sdk_bytes(self):
  engine=copy.deepcopy(A.OFFICIAL_FT11_ENGINE)
  with tempfile.TemporaryDirectory() as tmp:
   fake=Path(tmp).resolve();pid=131
   proc=fake/str(pid);proc.mkdir();(proc/'stat').write_text('131 (test) '+' '.join(str(i) for i in range(26)))
   pin=proc/'exe';pin.write_bytes(b'interpreter')
   sdk=proc/'root/freqtrade/freqtrade/persistence/trade_model.py';sdk.parent.mkdir(parents=True)
   sdk.write_bytes(b'old version')
   engine.update(python_entry_sha256=sha256(pin.read_bytes()),
                 sdk_sha256={'persistence/trade_model.py':sha256(b'new version')},
                 sdk_bytes={'persistence/trade_model.py':len(b'new version')})
   with patch.object(N,'Path',side_effect=lambda value:fake if value=='/proc' else Path(value)):
    with self.assertRaisesRegex(ContractError,'native_actual_engine_file_changed'):
     N._check_process_engine(pid,dict(engine=engine))
 def test_no_observer_bypass_or_profile_rebind(self):
  for key in ('native_profile_sha256','native_account_adapter_status','execution_profile_sha256'):
   bad=binding();bad.pop(key)
   with self.subTest(key=key),self.assertRaises(ContractError):P.check_execution_binding(bad)
 def test_completed_upgrade_keeps_reference_but_ordinary10_does_not_repeat_it(self):
  from executor import account_native_root as R
  with tempfile.TemporaryDirectory() as directory,patch.object(R,'_isolated_source',return_value=NS(CONTROL=Path(directory))):
   old=binding();old['engine_upgrade_f70_v1']={}
   with self.assertRaisesRegex(ContractError,'forward_history_reference_required'):R._isolated_reference(NS(),old)
   self.assertIsNone(R._isolated_reference(NS(),binding()))
   self.assertIsNone(R._isolated_reference(NS(),{'freqtrade_version_required':'2026.9'}))
 def test_original_legacy_runtime_does_not_import_new_sdk_registry(self):
  with patch.dict(sys.modules,{'freqtrade':NS(__version__='2026.9'),'executor.account_native_client':None}):
   self.assertEqual(B.verify_engine_runtime({'freqtrade_version_required':'2026.9'}),{})
 def test_hub_bootstrap_with_immutable_old_10_support_does_not_enable_11(self):
  import executor
  binary=b'old-10-python'
  engine={**A.OFFICIAL_FT10_ENGINE,'python_entry_sha256':sha256(binary)}
  old_client=NS(OFFICIAL_FT10_ENGINE=engine,model_sdk_files=lambda record:engine['sdk_sha256'],
                model_sdk_identity=lambda bot,trade,record:engine['sdk_sha256'])
  record=binding(engine)
  modules={'executor.account_native_client':old_client,'freqtrade':NS(__version__='2026.10'),
           'freqtrade.freqtradebot':NS(FreqtradeBot=object),'freqtrade.persistence':NS(Trade=object)}
  with patch.dict(sys.modules,modules),patch.object(executor,'account_native_client',old_client), \
       patch('platform.machine',return_value='x86_64'), \
       patch.object(sys,'version_info',(3,14,0)),patch.object(sys,'executable',engine['python_entry']), \
       patch.object(B,'open',return_value=io.BytesIO(binary),create=True):
   self.assertEqual(B.verify_engine_runtime(record)['sdk_sha256'],engine['sdk_sha256'])
  modules['freqtrade']=NS(__version__='2026.11')
  with patch.dict(sys.modules,modules),patch.object(executor,'account_native_client',old_client), \
       self.assertRaisesRegex(RuntimeError,'freqtrade_bound_version_required'):
   B.verify_engine_runtime(binding(A.OFFICIAL_FT11_ENGINE))
 def test_mini_paper_profile_cannot_pass_hub_bootstrap(self):
  for version in A.MINI_PAPER_ENGINES:
   record={'freqtrade_version_required':version,'execution_profile':{'scope':A.MINI_PAPER_PROFILE}}
   with self.subTest(version=version),patch.dict(sys.modules,{'freqtrade':NS(__version__=version)}), \
        self.assertRaisesRegex(RuntimeError,'freqtrade_bound_version_required'):
    B.verify_engine_runtime(record,mini_paper=False)
 def test_11_writer_cannot_select_legacy_held_10_equivalent_source(self):
  from executor import account_native_root
  writer=binding(A.OFFICIAL_FT11_ENGINE)
  candidate={**binding(),'package_sha256':'c'*64,'expires_at':'2030-01-01T00:00:00Z'}
  account=NS(record=writer,clock=lambda:NOW,incident=None,
             consumer=NS(_authoritative=lambda row:row,prepare=lambda *a,**kw:candidate))
  with self.assertRaisesRegex(ContractError,'held_TEST_entry_source_ineligible'):
   account_native_root.NativeAccountRoot.select_equivalent_entry(account,candidate)
 def test_held_11_does_not_accept_matching_nonofficial_engine_metadata(self):
  from executor import account_native_root as root
  engine=copy.deepcopy(A.OFFICIAL_FT11_ENGINE)
  engine['image_id']='sha256:'+'0'*64
  def check(installed, reason):
   base=binding(installed)
   config=root.digest(base['account_gate_scope'])
   writer={**base,'params_mode':'OFFICIAL_SIDECAR','receipt_id':'writer',
           'expires_at':'2030-01-01T00:00:00Z','account_gate_config_sha256':config,
           'native_prepared_files':{'account_gate_config.json':config},'strategy_class':'A'}
   candidate={**writer,'run_id':P.execution_run_id('c'*64,'2026.11'),
              'package_sha256':'c'*64,'receipt_id':'source','strategy_class':'B'}
   account=NS(record=writer,clock=lambda:NOW,incident=None,cfg={},
              consumer=NS(_authoritative=lambda row:row,prepare=lambda *a,**kw:candidate))
   with self.assertRaisesRegex(ContractError,reason):
    root.NativeAccountRoot.select_equivalent_entry(account,candidate)
  check(engine,'held_TEST_entry_source_ineligible')
  check(A.OFFICIAL_FT11_ENGINE,'held_TEST_entry_recipe_changed')
 def test_unknown_actual_engine_rejected_before_hooks(self):
  with patch.dict(sys.modules,{'freqtrade':NS(__version__='2027.1')}):
   with self.assertRaisesRegex(RuntimeError,'bound_version'):B.verify_engine_runtime({'freqtrade_version_required':'2027.1'})
 def test_actual_parameter_value_and_special_fields_not_metadata_only(self):
  v=NS(space='buy',load=True,value=7);s=NS(buy_period=v,enumerate_parameters=lambda:[('buy_period',v)],minimal_roi={0:.1},stoploss=-.02,max_open_trades=1)
  values={'buy':{'buy_period':7},'roi':{'0':.1},'stoploss':{'stoploss':-.02},'max_open_trades':{'max_open_trades':1}}
  B.verify_parameter_values(s,values);v.value=5
  with self.assertRaisesRegex(RuntimeError,'parameter_value'):B.verify_parameter_values(s,values)
  v.value=7
  with self.assertRaises(RuntimeError):B.verify_parameter_values(s,{'buy':{'missing':7}})
  v.load=False
  with self.assertRaises(RuntimeError):B.verify_parameter_values(s,values)
  v.load=True;s.stoploss=-.2
  with self.assertRaisesRegex(RuntimeError,'special_parameter'):B.verify_parameter_values(s,values)
 def test_decimal_cost_funding_and_precision_survive_real_sqlite_collection(self):
  from decimal import Decimal as D
  from executor.freqtrade_supervisor import collect_native,risk_control
  with tempfile.TemporaryDirectory() as temp:
   state=Path(temp).resolve();r=binding();r.update(strategy_class='PublicFixture',pairs=['ETH/USDT:USDT'],leverage_max=1,expires_at='2026-10-24T00:00:00Z')
   with sqlite3.connect(state/'trades.dryrun.sqlite') as c:
    c.execute('CREATE TABLE trades(id INTEGER,strategy TEXT,pair TEXT,is_open INTEGER,is_short INTEGER,amount TEXT,open_rate TEXT,leverage TEXT,fee_open TEXT,fee_close TEXT,funding_fees TEXT,realized_profit TEXT,amount_precision INTEGER,price_precision INTEGER,contract_size TEXT)')
    c.execute('CREATE TABLE orders(order_id TEXT,ft_trade_id INTEGER,ft_pair TEXT,ft_order_side TEXT,filled TEXT,status TEXT,order_date TEXT,ft_is_open INTEGER NOT NULL,amount TEXT NOT NULL)')
    c.execute('INSERT INTO trades VALUES(1,?,?,1,0,?,?,?,?,?,?,?,?,?,?)',('PublicFixture',r['pairs'][0],'0.00900001','2000.12','1','0.0005','0.0007','-0.12345','0.01000',8,2,'1'))
    c.execute('INSERT INTO orders VALUES(?,1,?,?,?,?,?,0,?)',('dry_run_public',r['pairs'][0],'buy','0.00900001','closed',NOW.isoformat(),'0.00900001'))
   snap=collect_native(state,r);t=snap['trades'][0]
   self.assertEqual((t['amount_precision'],t['price_precision'],t['funding_fees'],t['amount']),(8,2,'-0.12345','0.00900001'))
   self.assertEqual(snap['orders'][0]['ft_is_open'],0)
   gate=risk_control(snap,{r['pairs'][0]:{'mark':'2010.13','observed_at':NOW.isoformat().replace('+00:00','Z')}},r,now=NOW)
   expected=D(500)+(D('2010.13')-D('2000.12'))*D('0.00900001')-D('2000.12')*D('0.00900001')*D('.0005')-D('2010.13')*D('0.00900001')*D('.0007')-D('.12345')+D('.01000')
   self.assertEqual(D(gate['equity']),expected);self.assertEqual(gate['snapshot_sha256'],snap['snapshot_sha256'])
 def test_fixed_native_plan_keeps_original_uid_namespace_account_path(self):
  r=binding();root=Path(tempfile.mkdtemp()).resolve()
  try:
   for name in ('input','state','control'):(root/r['package_sha256']/name).mkdir(parents=True)
   c=NS(directory=root,_authoritative=lambda x:x)
   l=limits(python_entry='/usr/local/bin/python3.14',readonly_runtime_mounts=tuple(tuple(x) for x in r['execution_profile']['readonly_runtime_mounts']),execution_profile=r['execution_profile'])
   n=N.NativeSupervisor(c,l);real=Path.stat
   def stat(path,*a,**kw):
    z=real(path,*a,**kw)
    if path==root/r['package_sha256']/'state':v=list(z);v[4]=65532;return os.stat_result(v)
    return z
   with patch.object(N,'_physical',side_effect=lambda p,**kw:Path(p)),patch.object(N,'_official_readonly'),patch.object(N,'_check_official_files'),patch.object(n,'_network_files'),patch.object(Path,'stat',stat):plan=n.plan(r)
   bw=plan['bwrap_argv'];self.assertNotIn('--clearenv',bw);self.assertIn('--unshare-pid',bw);self.assertIn('--unshare-user',bw)
   self.assertIn('/freqtrade:/qf-official-site',bw);self.assertIn('/etc/qf-public-ca.pem',bw)
   self.assertEqual(bw[-3:],['/usr/local/bin/python3.14','-B','/input/qf_runtime_bootstrap.py'])
   self.assertEqual(bw.count('--bind'),1);self.assertEqual(bw.count('--ro-bind'),12)
   self.assertIn('/usr/bin/env',plan['argv']);self.assertIn('-i',plan['argv']);self.assertIn('--launch-fixed',plan['argv'])
  finally:__import__('shutil').rmtree(root)

class Preparation(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name).resolve();self.store=IntakeFixture(self.root/'intake.db');self.c=mod.Consumer(self.store,self.root/'consumer')
  self.v=patch.object(mod,'verify',return_value=None);self.v.start()
 def tearDown(self):self.v.stop();self.t.cleanup()
 def add(self,version,*,dynamic=False,evidence=None):
  d,m,f=self.store.add();e=json.loads(f['evidence.json']);e['freqtrade_version']=version;e.update(evidence or {});f['evidence.json']=json.dumps(e,sort_keys=True,separators=(',',':')).encode()
  if dynamic:
   fragment=json.loads(f['config_fragment.json']);fragment['leverage_max']='EXCHANGE'
   f['config_fragment.json']=canonical(fragment)
   m['files']['config_fragment.json']={'sha256':sha256(f['config_fragment.json']), 'bytes':len(f['config_fragment.json'])}
  m['files']['evidence.json']={'sha256':sha256(f['evidence.json']),'bytes':len(f['evidence.json'])};d2=identity_hash(m);out=io.BytesIO()
  with zipfile.ZipFile(out,'w') as z:
   for name,raw in f.items():z.writestr(name,raw)
   z.writestr('manifest.json',canonical(m))
  with self.store.connect() as c:c.execute('DELETE FROM packages');c.execute('INSERT INTO packages VALUES(?,?,?,?)',(d2,'VERIFIED',canonical(m),out.getvalue()))
  return d2
 def make_profile(self):
  from tools.build_input_support import build
  source=self.root/'support';build(ROOT,source);pins=json.loads((source/'BUILD_RECEIPT.json').read_bytes())['daily_support_sha256']
  cfg={'schema_version':1,'environment':'TEST','exchange':'binance','account_id':'ft10-unit','source_commit':'1'*40,'signal_ttl_seconds':120,'daily_diagnostic':False,'legacy_run_ids':[],'support_directory':str(source),'support_sha256':pins,'terminal_model_delete_v2':True,'execution_profile':profile()}
  p=self.root/'profile.json';p.write_bytes(canonical(cfg));p.chmod(0o600);return p
 def test_new10_prepare_and_resume_bound_to_protected_profile(self):
  d=self.add('2026.10');p=self.make_profile();r=self.c.prepare(d,now=NOW,native_profile=p)
  self.assertEqual(r['run_id'],P.execution_run_id(d,'2026.10'));self.assertEqual(r['freqtrade_version_required'],'2026.10');P.check_execution_binding(r)
  raw=(self.c.directory/d/'input/binding.json').read_bytes();again=self.c.prepare(d,now=NOW)
  self.assertTrue(again['resumed']);self.assertEqual((self.c.directory/d/'input/binding.json').read_bytes(),raw)
  p.write_bytes(p.read_bytes()+b' ')
  with self.assertRaisesRegex(ContractError,'existing_run_native_profile_immutable'):self.c.prepare(d,now=NOW,native_profile=p)
 def test_official11_test_requires_its_own_amd64_profile_and_reopens_same_binding(self):
  digest=self.add('2026.11')
  with self.assertRaisesRegex(ContractError,'native_fixed_2026_11_profile_required'):
   self.c.prepare(digest,now=NOW)
  path=self.make_profile()
  with self.assertRaisesRegex(ContractError,'native_fixed_hub_engine_required'):
   self.c.prepare(digest,now=NOW,native_profile=path)
  cfg=json.loads(path.read_bytes())
  cfg['execution_profile']=profile(A.OFFICIAL_FT11_ENGINE)
  path.write_bytes(canonical(cfg))
  with self.assertRaisesRegex(ContractError,'native_hub_engine_delete_unverified'):
   self.c.prepare(digest,now=NOW,native_profile=path)
  cfg.pop('terminal_model_delete_v2')
  path.write_bytes(canonical(cfg))
  with self.assertRaisesRegex(ContractError,'native_profile_exact_fields'):
   self.c.prepare(digest,now=NOW,native_profile=path,execution_mode='LIVE')
  for name in ('executor/account_native_client.py','executor/daily_native_intents.py'):
   stale=Path(cfg['support_directory'])/name
   original=stale.read_bytes()
   stale.chmod(0o644)
   stale.write_bytes(original+b'\n# different reviewed source\n')
   cfg['support_sha256'][name]=sha256(stale.read_bytes())
   path.write_bytes(canonical(cfg))
   with self.subTest(support=name),self.assertRaisesRegex(ContractError,'native_hub_engine_support_release_mismatch'):
    self.c.prepare(digest,now=NOW,native_profile=path)
   stale.write_bytes(original)
   cfg['support_sha256'][name]=sha256(original)
  path.write_bytes(canonical(cfg))
  record=self.c.prepare(digest,now=NOW,native_profile=path)
  with self.assertRaisesRegex(ContractError,'consumer_TEST_LIVE_namespace_conflict'):
   self.c.prepare(digest,now=NOW,native_profile=path,execution_mode='LIVE')
  self.assertEqual(P.check_execution_binding(record),'2026.11')
  self.assertEqual(A.model_sdk_files(record),A.OFFICIAL_FT11_ENGINE['sdk_sha256'])
  self.assertNotEqual(record['run_id'],P.execution_run_id(digest,'2026.10'))
  original=(self.c.directory/digest/'input/binding.json').read_bytes()
  self.assertTrue(self.c.prepare(digest,now=NOW)['resumed'])
  self.assertEqual((self.c.directory/digest/'input/binding.json').read_bytes(),original)
  for other_engine in (A.OFFICIAL_FT10_ENGINE,A.MINI_TEST_FT11_ENGINE):
   changed=copy.deepcopy(record)
   changed['execution_profile']['engine']=other_engine
   changed['execution_profile_sha256']=sha256(canonical(changed['execution_profile']))
   changed['account_gate_scope']['execution_profile_sha256']=changed['execution_profile_sha256']
   with self.subTest(engine=other_engine['platform']),self.assertRaisesRegex(ContractError,'native_fixed_hub_engine_required'):
    P.check_execution_binding(changed)
 def test_11_stored_binding_rejects_real_10_delete_scope(self):
  path=self.make_profile()
  old=self.c.prepare(self.add('2026.10'),now=NOW,native_profile=path)
  self.assertIs(old['account_gate_scope']['terminal_model_delete_v2'],True)
  cfg=json.loads(path.read_bytes())
  cfg['execution_profile']=profile(A.OFFICIAL_FT11_ENGINE)
  cfg.pop('terminal_model_delete_v2')
  path.write_bytes(canonical(cfg))
  record=self.c.prepare(self.add('2026.11'),now=NOW,native_profile=path)
  record['account_gate_scope']['terminal_model_delete_v2']=old['account_gate_scope']['terminal_model_delete_v2']
  with self.assertRaisesRegex(ContractError,'native_hub_engine_delete_unverified'):
   P.check_execution_binding(record)
  with self.assertRaisesRegex(A.Blocked,'account_hub_engine_delete_unverified'):
   A.native_hub_engine(record)
 def test_same_digest_cannot_resume_a_different_engine_record(self):
  d=self.add('2026.10');r=self.c.prepare(d,now=NOW,native_profile=self.make_profile())
  with self.c.connect() as c:
   old=json.loads(c.execute('SELECT record FROM runs WHERE digest=?',(d,)).fetchone()[0]);old['freqtrade_version_required']='2026.9'
   c.execute('UPDATE runs SET record=? WHERE digest=?',(canonical(old),d))
  with self.assertRaisesRegex(ContractError,'existing_run_engine_immutable'):self.c.prepare(d,now=NOW)
 def test_protected_minimum_is_part_of_prepared_account_scope_and_root_checks(self):
  from executor.account_gate_v1 import AccountGate, stamp
  from executor.position_policy import MINIMUM_ENTRY_SIZING, dynamic_policy

  digest=self.add('2026.10',dynamic=True);path=self.make_profile();cfg=json.loads(path.read_bytes())
  cfg['entry_sizing']=MINIMUM_ENTRY_SIZING
  path.write_bytes(canonical(cfg))
  with self.assertRaisesRegex(ContractError,'native_entry_sizing_profile'):
   self.c.prepare(digest,now=NOW,native_profile=path)

  policy=dynamic_policy()
  cfg.update(account_policy=policy,simulation_wallet='500',entry_sizing=23)
  path.write_bytes(canonical(cfg))
  with self.assertRaisesRegex(ContractError,'native_entry_sizing_profile'):
   self.c.prepare(digest,now=NOW,native_profile=path)
  cfg['entry_sizing']=MINIMUM_ENTRY_SIZING;path.write_bytes(canonical(cfg))
  record=self.c.prepare(digest,now=NOW,native_profile=path)
  raw=(self.c.directory/digest/'input/account_gate_config.json').read_bytes()
  self.assertEqual(json.loads(raw),record['account_gate_scope'])
  self.assertEqual(record['account_gate_scope']['entry_sizing'],MINIMUM_ENTRY_SIZING)
  self.assertEqual(record['account_gate_config_sha256'],sha256(raw))
  with self.c.connect() as db:
   db.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(digest,))

  gate=AccountGate(self.c.db,environment='TEST',exchange='binance',account_id=cfg['account_id'],
                   policy=policy,clock=lambda:NOW)
  gate.observe_account(dict(environment='TEST',exchange='binance',account_id=cfg['account_id'],
      source_kind='SIMULATOR_ALL_RUNS',source_sha256='b'*64,observed_at=stamp(NOW),
      execution_version=cfg['source_commit'],equity='500',available_balance='100',
      position_margin='0',pair_notionals={},unknown_orders=0,reconciled=True,reflected_client_order_ids=[]))
  plan=dict(entry_sizing=MINIMUM_ENTRY_SIZING,original_allocation_notional='18',
      notional='7',margin='3.5',leverage='2',price='100',stop_price='95',liquidation_price='50',
      side='long',policy=policy)
  def intent(name,position):
   return dict(intent_id=name,client_order_id='qf-'+name,signal_id=name,signal_at=stamp(NOW),
       run_id=record['run_id'],package_sha256=digest,execution_version=cfg['source_commit'],
       strategy_id=record['strategy_class'],pair=record['pairs'][0],notional='7',leverage='2',position_plan=position)

  for name,bad in (('bad-list',[]),('bad-null',None),('bad-string','invalid')):
   refusal=gate.reserve_intent(intent(name,bad))
   self.assertEqual((refusal['state'],refusal['reason']),('REJECTED','POSITION_PLAN_INVALID'))
   self.assertEqual(gate.reserve_intent(intent(name,bad)),refusal)
  bare={key:value for key,value in plan.items() if key!='entry_sizing'}
  self.assertEqual(gate.reserve_intent(intent('missing',bare))['reason'],'POSITION_PLAN_INVALID')
  self.assertEqual(gate.reserve_intent(intent('invalid-allocation',dict(plan,original_allocation_notional='0')))['reason'],
                   'POSITION_PLAN_INVALID')
  venue_minimum=dict(plan,original_allocation_notional='6')
  reserved=gate.reserve_intent(intent('valid-minimum',venue_minimum))
  self.assertEqual(reserved['state'],'RESERVED')
  self.assertTrue(gate.begin_submit('valid-minimum')['submit_once'])
  self.assertFalse(gate.begin_submit('valid-minimum')['submit_once'])

 def test_new10_requires_native_profile_and_unknown_version_denied(self):
  d=self.add('2026.10')
  with self.assertRaisesRegex(ContractError,'fixed_2026_10_profile'):self.c.prepare(d,now=NOW)
  self.assertFalse((self.c.directory/d).exists())
  d=self.add('2026.12')
  with self.assertRaisesRegex(ContractError,'version_not_accepted'):self.c.prepare(d,now=NOW)
 def test_old9_resume_keeps_original_bytes(self):
  d=self.add('2026.9');r=self.c.prepare(d,now=NOW);raw=(self.c.directory/d/'input/binding.json').read_bytes()
  self.assertNotIn('execution_profile',r);self.c.prepare(d,now=NOW);self.assertEqual(raw,(self.c.directory/d/'input/binding.json').read_bytes())
if __name__=='__main__':unittest.main()
