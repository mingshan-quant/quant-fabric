"""Exact component handoff boundaries on private SQLite, no actuator or venue."""
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import importlib.util,json,os,sqlite3,tempfile,unittest

ROOT=Path(__file__).resolve().parents[1]
def operator():
 p=ROOT/'deploy/owner_r187/OWNER_R187_R166_SPLIT_DRAFT.py'
 spec=importlib.util.spec_from_file_location('component_cutover_fixture',p)
 m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

class ClosedHistoryBoundary(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
  self.base=Path(t.name);self.state=self.base/'state';self.state.mkdir()
  self.o=operator()
  self.binding=dict(mode='LIVE',strategy_class='Synthetic',pairs=['ETH/USDT:USDT'],
   package_sha256='a'*64,run_id='live-'+'b'*32)
  self.db=self.state/'trades.live.sqlite';self.journal=self.state/'entry_attempts.sqlite3'
  with sqlite3.connect(self.db) as c:
   c.executescript("""CREATE TABLE trades(id INTEGER,strategy TEXT,pair TEXT,is_open INT,amount REAL,
    open_rate REAL,is_short INT,leverage REAL);
    CREATE TABLE orders(id INTEGER,ft_trade_id INTEGER,ft_pair TEXT,order_id TEXT,status TEXT,
    filled REAL,amount REAL,average REAL,price REAL,order_date TEXT,ft_order_side TEXT,ft_is_open INT);""")
   c.execute("INSERT INTO trades VALUES(1,'Synthetic','ETH/USDT:USDT',0,.01,2000,0,2)")
   c.execute("INSERT INTO orders VALUES(1,1,'ETH/USDT:USDT','101','closed',.01,.01,2000,2000,'2026-11-18 01:00:00','buy',0)")
   c.execute("INSERT INTO orders VALUES(2,1,'ETH/USDT:USDT','102','closed',.01,.01,2001,2001,'2026-11-18 02:00:00','sell',0)")
  with sqlite3.connect(self.journal) as c:
   c.executescript("""CREATE TABLE order_bindings(pair TEXT,order_id TEXT,signal_at TEXT,kind TEXT);
    CREATE TABLE account_native_requests(phase TEXT);
    CREATE TABLE live_wire_v1(state TEXT);
    CREATE TABLE daily_native_intents(state TEXT);""")
   c.execute("INSERT INTO live_wire_v1 VALUES('ADOPTED')")
  from executor.freqtrade_supervisor import collect_native
  self.p=dict(m={},oldbase=self.base,old=NS(limits=NS(uid=os.getuid())),
   oldrec=self.binding,D={'collect_native':collect_native})
 def test_closed_history_is_accepted_and_retained_byte_for_byte(self):
  before=[p.read_bytes() for p in (self.db,self.journal)]
  value=self.o.old_flat(self.p)
  self.assertEqual((value['trades'],value['orders'],value['open_trades'],value['open_orders']),(1,2,0,0))
  self.assertEqual(before,[p.read_bytes() for p in (self.db,self.journal)])
 def test_open_trade_and_open_or_unknown_order_refuse(self):
  for kind in ('trade','open','unknown'):
   with self.subTest(kind=kind):
    if kind=='trade':
     with sqlite3.connect(self.db) as c:c.execute('UPDATE trades SET is_open=1,amount=0')
    else:
     with sqlite3.connect(self.db) as c:c.execute("INSERT INTO orders VALUES(3,1,'ETH/USDT:USDT','103',?,0,.01,NULL,NULL,'2026-11-18 03:00:00','buy',?)",(kind,kind=='open'))
    with self.assertRaisesRegex(RuntimeError,'OLD_EXPOSURE_OR_UNKNOWN_ORDER_DEFER'):self.o.old_flat(self.p)
    with sqlite3.connect(self.db) as c:
     c.execute('UPDATE trades SET is_open=0,amount=.01');c.execute('DELETE FROM orders WHERE id=3')
 def test_unsettled_worker_intent_or_wire_is_not_hidden_by_closed_trades(self):
  for table,value in (('account_native_requests','UNKNOWN'),('live_wire_v1','UNKNOWN'),('daily_native_intents','UNKNOWN')):
   with self.subTest(table=table):
    with sqlite3.connect(self.journal) as c:c.execute('INSERT INTO '+table+' VALUES(?)',(value,))
    before=self.journal.read_bytes()
    with self.assertRaisesRegex(RuntimeError,'PENDING_DEFER|UNSETTLED_DEFER'):self.o.old_flat(self.p)
    self.assertEqual(self.journal.read_bytes(),before)
    with sqlite3.connect(self.journal) as c:c.execute('DELETE FROM '+table+" WHERE "+('phase' if table=='account_native_requests' else 'state')+"='UNKNOWN'")

class FrozenSourceBoundary(unittest.TestCase):
 def test_parent_component_source_does_not_replace_the_financial_binding(self):
  o=operator();manifest=dict(source_commit='parent',scope='INACTIVE_PARENT_ONLY',runtime_financial_profile_separate=True)
  self.assertTrue(o.old_financial_source_matches('financial','financial','financial',manifest))
  self.assertTrue(o.old_financial_source_matches('same','same','same',{'source_commit':'same'}))
  self.assertFalse(o.old_financial_source_matches('financial','changed','financial',manifest))
  self.assertFalse(o.old_financial_source_matches('financial','financial','changed',manifest))
  for change in ({'scope':'EXECUTION_RELEASE'},{'runtime_financial_profile_separate':False},
                 {'runtime_financial_profile_separate':'true'}):
   self.assertFalse(o.old_financial_source_matches('financial','financial','financial',dict(manifest,**change)))

 def test_future_worker_predecessor_requires_the_pinned_financial_profile(self):
  o=operator()
  with tempfile.TemporaryDirectory() as folder:
   release=Path(folder).resolve()
   support=release/'live-input-support';support.mkdir()
   root_member=release/'parent.py';root_member.write_bytes(b'parent = 1\n')
   worker=support/'worker.py';worker.write_bytes(b'worker = 1\n')
   profile=dict(source_commit='financial',support_directory=str(support),
                support_sha256={'worker.py':o.sha(worker.read_bytes())})
   profile_path=release/'live-profile.json';profile_path.write_bytes(o.wire(profile))
   manifest=dict(source_commit='parent',scope='INACTIVE_PARENT_AND_FUTURE_WORKER_ONLY',
                 runtime_financial_profile_separate=True,files={'parent.py':o.sha(root_member.read_bytes())},
                 live_prepare_profile_sha256=o.sha(profile_path.read_bytes()))
   manifest_path=release/'SOURCE_MANIFEST.json';manifest_path.write_bytes(o.wire(manifest))
   pin=o.sha(manifest_path.read_bytes())
   protected_read=o.read
   def owned_read(path,*,maximum=4_000_000):
    return protected_read(path,maximum=maximum,owner=os.getuid())
   with patch.object(o,'read',owned_read):
    actual,verified=o.verify_release(release,pin)
    self.assertEqual(verified,profile)
    prepared=manifest['live_prepare_profile_sha256']
    self.assertTrue(o.old_financial_source_matches('financial','financial','financial',actual,verified,prepared))
    self.assertFalse(o.old_financial_source_matches('financial','financial','financial',actual))
    self.assertFalse(o.old_financial_source_matches('financial','financial','financial',actual,verified,'a'*64))
    self.assertFalse(o.old_financial_source_matches('financial','financial','financial',actual,dict(verified,source_commit='other'),prepared))
    self.assertFalse(o.old_financial_source_matches('financial','changed','financial',actual,verified,prepared))
    worker.write_bytes(b'worker = 2\n')
    with self.assertRaisesRegex(RuntimeError,'SUPPORT_MEMBER_CHANGED'):
     o.verify_release(release,pin)
    worker.write_bytes(b'worker = 1\n')
    profile_path.write_bytes(o.wire(dict(profile,source_commit='other')))
    with self.assertRaisesRegex(RuntimeError,'PROFILE_CHANGED'):
     o.verify_release(release,pin)

 def test_before_post_metadata_accepts_pinned_healthy_source_without_historical_r185_identity(self):
  with tempfile.TemporaryDirectory() as t:
   o=operator();o.CANDIDATES=Path(t).resolve();work=o.CANDIDATES/'fixed';work.mkdir()
   original=Path(o.__file__).read_bytes();o.__file__=str(work/'operator.py');Path(o.__file__).write_bytes(original)
   tag='r55-net-isolated-collateral-20261120-pr515';releases=o.HOME/'06_services/research-executor-v1/releases'
   m=dict(ready=True,operator_sha256=o.sha(original),source_commit='b'*40,work=str(work),tag=tag,
    release=str(releases/tag),old_run_id='live-'+'a'*32,receiver_source_commit='c'*40,
    standby=str(releases/tag)+'-standby',standby_profile_sha256='d'*64)
   for k in ('manifest_sha256','profile_sha256','old_package_sha256','old_record_sha256','old_manifest_sha256','old_policy_hash'):m[k]='a'*64
   path=work/o.BEFORE_POST_META_NAME;read=o.read
   def freeze(value):
    raw=o.wire(value);path.write_bytes(raw);o._PINNED_BEFORE_POST_META_SHA256=o.sha(raw)
   freeze(m)
   with patch.object(o,'read',side_effect=lambda p,**kw:read(p,**dict(kw,owner=os.getuid()))),\
        patch.object(o,'command',side_effect=AssertionError('metadata must not actuate')):
    self.assertEqual(o.before_post_meta()[0],m)
    freeze({k:v for k,v in m.items()if k!='receiver_source_commit'})
    with self.assertRaisesRegex(RuntimeError,'BEFORE_POST_RECEIVER_SOURCE_REQUIRED'):o.before_post_meta()
    freeze(dict(m,standby_profile_sha256='not-a-hash'))
    with self.assertRaisesRegex(RuntimeError,'BEFORE_POST_STANDBY_REQUIRED'):o.before_post_meta()
    freeze(m)
    path.write_bytes(o.wire(dict(m,source_commit='c'*40)))
    with self.assertRaisesRegex(RuntimeError,'BEFORE_POST_META_PIN'):o.before_post_meta()
    freeze(dict(m,release=str(releases/'different-target'),standby=str(releases/'different-target')+'-standby'))
    with self.assertRaisesRegex(RuntimeError,'FIXED_STAGED_RELEASE_REQUIRED'):o.before_post_meta()
    freeze(dict(m,source_commit='not-a-commit'))
    with self.assertRaisesRegex(RuntimeError,'BEFORE_POST_HASH_REQUIRED'):o.before_post_meta()
    freeze(dict(m,ready=False))
    with self.assertRaisesRegex(RuntimeError,'BEFORE_POST_META_NOT_READY'):o.before_post_meta()
    freeze(dict(m,uninitialized_predecessor={'kind':'R185_EXECUTOR_IMPORT_FAILED',
     'work':str(work),'selection_sha256':'not-a-hash','failure_sha256':'a'*64}))
    with self.assertRaisesRegex(RuntimeError,'PREDECESSOR_INITIALIZATION_REQUIRED'):o.before_post_meta()

 def test_before_post_checks_tag_standby_and_receiver_before_any_command(self):
  for failure in ('tag','standby','standby-profile','receiver'):
   with self.subTest(failure=failure):
    o=operator();m=dict(source_commit='b'*40,tag='fixed',release='/inert/fixed',standby='/inert/fixed-standby',
     old_release='/inert/old',manifest_sha256='a'*64,profile_sha256='b'*64,
     standby_profile_sha256='c'*64,old_manifest_sha256='d'*64,receiver_source_commit='e'*40)
    verify=[({'tag':'wrong'if failure=='tag'else'fixed'},{}),
     ({'tag':'fixed'},{'policy':'incompatible'}if failure=='standby-profile'else{}),({},{})]
    if failure=='standby':verify[1]=RuntimeError('STANDBY_HASH_CHANGED')
    controller=NS(intake_ready=Mock(side_effect=RuntimeError('INTAKE_NOT_READY')))
    constructor=Mock(return_value=controller);modules=Mock(return_value={'ReadOnlyConsumer':lambda:NS(),
     'N':NS(),'R':NS(),'Controller':constructor})
    with patch.object(o.os,'geteuid',return_value=0),patch.object(o,'before_post_meta',return_value=(m,'pin')),\
         patch.object(o,'verify_release',side_effect=verify)as validation,patch.object(o,'modules',modules),\
         patch.object(o,'command',side_effect=AssertionError('NO_ACTUATOR'))as command:
     expected={'tag':'STAGED_TAG_CHANGED','standby':'STANDBY_HASH_CHANGED',
      'standby-profile':'STANDBY_COMPATIBILITY_CHANGED','receiver':'INTAKE_NOT_READY'}[failure]
     with self.assertRaisesRegex(RuntimeError,expected):o.prepare_before_post()
     command.assert_not_called()
     if failure!='receiver':modules.assert_not_called()
     else:controller.intake_ready.assert_called_once_with(m['receiver_source_commit'])

 def test_post_prepare_metadata_accepts_exact_new_source_but_still_needs_external_pin(self):
  with tempfile.TemporaryDirectory() as t:
   o=operator();o.CANDIDATES=Path(t);work=Path(t)/'fixed';work.mkdir()
   original=Path(o.__file__).read_bytes();o.__file__=str(work/'operator.py');Path(o.__file__).write_bytes(original)
   source='f'*40;tag='fixed-reviewed-component';releases=o.HOME/'06_services/research-executor-v1/releases'
   m=dict(ready=True,operator_sha256=o.sha(original),source_commit=source,work=str(work),tag=tag,
    release=str(releases/tag),standby=str(releases/tag)+'-standby',old_release=str(releases/'old'),
    old_run_id='live-'+'a'*32,run_id='live-'+'b'*32)
   for k in ('old_package_sha256','package_sha256','old_record_sha256','record_sha256','manifest_sha256',
             'old_manifest_sha256','profile_sha256','new_runtime_sha256','old_policy_hash','new_policy_hash',
             'archive_sha256','standby_profile_sha256'):m[k]=('a' if k.startswith('old_') else 'b')*64
   raw=o.wire(m);path=work/o.META_NAME;path.write_bytes(raw)
   read=o.read
   with patch.object(o,'read',side_effect=lambda p,**kw:read(p,**dict(kw,owner=os.getuid()))):
    with self.assertRaisesRegex(RuntimeError,'EXTERNAL_META_PIN'):o.meta()
    o._PINNED_META_SHA256=o.sha(raw);self.assertEqual(o.meta()['source_commit'],source)
    path.write_bytes(o.wire(dict(m,source_commit='c'*40)))
    with self.assertRaisesRegex(RuntimeError,'EXTERNAL_META_PIN'):o.meta()


# Use separate execution sources for the predecessor and successor fixtures.
from tests import test_r187_exact_helper_integration as exact_fixture

class NativeExactPreparation(exact_fixture.ExactHelperIntegration):
 def package(self,version):
  from producer.contract_v1 import canonical
  profile=self.release/'live-profile.json'
  value=json.loads(profile.read_bytes())
  value['source_commit']=self.receiver if version=='old' else self.commit
  profile.write_bytes(canonical(value))
  return super().package(version)
 def test_netted_minimum_after_empty_expiry(self):
  # The component cutover deliberately changes source. Admission must stop
  # before the same-source fixture can publish or use an idle projection.
  from executor.live_account_v1 import LiveAccountRoot
  from producer.contract_v1 import ContractError
  self.assertNotEqual(self.receiver,self.commit)
  self.assertEqual(self.oldrec['account_gate_scope']['source_commit'],self.receiver)
  with patch.object(LiveAccountRoot,'publish_rule_inputs',side_effect=AssertionError('unexpected publication')):
   with self.assertRaisesRegex(ContractError,'^live_rule_account_or_engine_changed$'):
    super().test_netted_minimum_after_empty_expiry()
  with self.consumer.connect() as db:
   status,record=db.execute('SELECT status,record FROM runs WHERE digest=?',(self.digest,)).fetchone()
   self.assertEqual((status,json.loads(record)['account_gate_scope']['source_commit']),('PREPARED',self.commit))
   self.assertEqual(db.execute('SELECT status,record FROM runs WHERE digest=?',(self.old,)).fetchone(),
                    ('RUNNING',self.oldraw))
   for table in ('live_rule_revisions','live_rule_publications','live_rule_net_targets'):
    if db.execute('SELECT 1 FROM sqlite_schema WHERE name=?',(table,)).fetchone():
     self.assertEqual(db.execute('SELECT COUNT(*) FROM '+table).fetchone(),(0,))
 def _refused_before_any_offer(self,inherited):
  # #1331: the inherited same-source retry and restart cases must stop at admission here, before
  # any rule publication, pricing, offer or publication attempt row.
  from executor.live_account_v1 import LiveAccountRoot
  from producer.contract_v1 import ContractError
  self.assertNotEqual(self.receiver,self.commit)
  with patch.object(LiveAccountRoot,'publish_rule_inputs',side_effect=AssertionError('unexpected publication')):
   with self.assertRaisesRegex(ContractError,'^live_rule_account_or_engine_changed$'):
    inherited()
  with self.consumer.connect() as db:
   status,record=db.execute('SELECT status,record FROM runs WHERE digest=?',(self.digest,)).fetchone()
   self.assertEqual((status,json.loads(record)['account_gate_scope']['source_commit']),('PREPARED',self.commit))
   self.assertEqual(db.execute('SELECT status,record FROM runs WHERE digest=?',(self.old,)).fetchone(),
                    ('RUNNING',self.oldraw))
   for table in ('live_rule_revisions','live_rule_publications','live_rule_net_targets','live_rule_pricing_requests',
                 'live_rule_pricing_results','live_rule_net_order_offers','live_rule_net_order_publish_attempts',
                 'live_rule_net_order_publish_refusals','live_rule_net_order_offers_retired'):
    if db.execute('SELECT 1 FROM sqlite_schema WHERE name=?',(table,)).fetchone():
     self.assertEqual(db.execute('SELECT COUNT(*) FROM '+table).fetchone(),(0,))
 def test_undelivered_expired_offer_is_priced_again_under_the_same_client_id(self):
  self._refused_before_any_offer(super().test_undelivered_expired_offer_is_priced_again_under_the_same_client_id)
 def test_worker_restart_endorses_the_same_lot_under_its_new_generation(self):
  self._refused_before_any_offer(super().test_worker_restart_endorses_the_same_lot_under_its_new_generation)
 def test_archived_payload_is_refused_before_new_preparation_or_any_runtime_write(self):
  from producer.contract_v1 import sha256
  with self.consumer.connect() as c:c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(self.old,))
  with self.intake.connect() as c:c.execute('UPDATE packages SET archive=? WHERE digest=?',(b'',self.digest))
  target=dict(release=str(self.release),source=self.commit,
   manifest=sha256((self.release/'SOURCE_MANIFEST.json').read_bytes()),
   profile=sha256((self.release/'live-profile.json').read_bytes()))
  bound=dict(old_package_sha256=self.old,old_run_id=self.oldrec['run_id'],old_record_sha256=sha256(self.oldraw))
  before=self.cfgpath.read_bytes()
  from executor.freqtrade_consumer import Consumer
  with self.isolated_host(),patch.object(Consumer,'prepare',side_effect=AssertionError('NEW_PREPARATION_FORBIDDEN')) as prepare:
   with self.assertRaisesRegex(AssertionError,'ACTIVE_VERIFIED_PACKAGE_REQUIRED'):
    self.helper.prepare_exact_unselected(self.digest,str(self.work),target=target,current=bound,commission_source=self.fee)
  prepare.assert_not_called()
  self.assertEqual(self.cfgpath.read_bytes(),before)
  self.assertFalse((self.work/'PREPARED_NATIVE_LIVE_RUNTIME.json').exists())
  self.assertFalse((self.consumer.directory/self.digest).exists())
  with self.consumer.connect() as c:
   self.assertEqual(c.execute('SELECT status,record FROM runs WHERE digest=?',(self.old,)).fetchone(),('RUNNING',self.oldraw))
   self.assertIsNone(c.execute('SELECT status FROM runs WHERE digest=?',(self.digest,)).fetchone())
 def test_original_live_ranker_excludes_retired_payload_even_with_future_manifest_expiry(self):
  from executor.native_test_rotation import ranked_packages
  with self.intake.connect() as c:c.execute('UPDATE packages SET archive=? WHERE digest=?',(b'',self.digest))
  candidates=ranked_packages(self.consumer,live=True)
  self.assertNotIn(self.digest,candidates)
  self.assertIn(self.old,candidates)
 def test_running_predecessor_prepares_only_exact_new_target_without_selection(self):
  from executor.freqtrade_consumer import _json
  from producer.contract_v1 import sha256
  with self.consumer.connect() as c:c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(self.old,))
  target=dict(release=str(self.release),source=self.commit,
   manifest=sha256((self.release/'SOURCE_MANIFEST.json').read_bytes()),
   profile=sha256((self.release/'live-profile.json').read_bytes()))
  bound=dict(old_package_sha256=self.old,old_run_id=self.oldrec['run_id'],old_record_sha256=sha256(self.oldraw))
  before=self.cfgpath.read_bytes()
  with self.isolated_host():
   result=self.helper.prepare_exact_unselected(self.digest,str(self.work),
    target=target,current=bound,commission_source=self.fee)
  self.assertEqual(result['record']['account_gate_scope']['source_commit'],self.commit)
  self.assertEqual(result['archive_sha256'],sha256(self.archive))
  self.assertEqual(self.oldrec['account_gate_scope']['source_commit'],self.receiver)
  self.assertNotEqual(self.receiver,self.commit)
  self.assertEqual(self.cfgpath.read_bytes(),before)
  with self.consumer.connect() as c:
   self.assertEqual(c.execute('SELECT status,record FROM runs WHERE digest=?',(self.old,)).fetchone(),('RUNNING',self.oldraw))
  runtime=json.loads((self.work/'PREPARED_NATIVE_LIVE_RUNTIME.json').read_bytes())
  self.assertEqual(runtime['commission_source'],self.fee)
 def test_healthy_coordinator_reaches_real_exact_helper_with_current_and_commission(self):
  import builtins
  from producer.contract_v1 import sha256
  spec=importlib.util.spec_from_file_location('healthy_root_coordinator',
   ROOT/'deploy/owner_r187/R187_OWNER_HUB_COORDINATE.py')
  h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
  with self.consumer.connect()as c:c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(self.old,))
  m=dict(source_commit=self.commit,receiver_source_commit=self.receiver,tag='synthetic',
   release=str(self.release),standby=str(self.standby),
   manifest_sha256=sha256((self.release/'SOURCE_MANIFEST.json').read_bytes()),
   profile_sha256=sha256((self.release/'live-profile.json').read_bytes()),
   standby_profile_sha256=sha256((self.standby/'live-profile.json').read_bytes()),
   old_package_sha256=self.old,old_run_id=self.oldrec['run_id'],old_record_sha256=sha256(self.oldraw),
   commission_source=self.fee)
  packet=dict(digest=self.digest,receipt_id='package-'+self.digest,
   archive_sha256=sha256(self.archive),expires_at=self.signed['expires_at'])
  helper=self.work/'R187_PREPARE_EXACT_CANDIDATE.py';before=self.cfgpath.read_bytes()
  def fixture_exec(code,namespace):
   builtins.exec(code,namespace)
   namespace['Path']=self.mapped_path  # Only the declared Root filesystem boundary.
  with self.isolated_host(),patch.object(h,'WORK',self.work),\
       patch.object(h,'helper_source',return_value=(helper,helper.read_bytes())),\
       patch.object(h,'exec',side_effect=fixture_exec,create=True):
   result=h.prepare_exact({},packet,p0={'m':m})
  self.assertEqual(result['record']['account_gate_scope']['source_commit'],self.commit)
  self.assertEqual(self.cfgpath.read_bytes(),before)
  self.assertEqual(json.loads((self.work/'PREPARED_NATIVE_LIVE_RUNTIME.json').read_bytes())['commission_source'],self.fee)
  with self.consumer.connect()as c:
   self.assertEqual(c.execute('SELECT status,record FROM runs WHERE digest=?',(self.old,)).fetchone(),('RUNNING',self.oldraw))
 def test_changed_predecessor_or_target_is_rejected_before_preparation(self):
  from producer.contract_v1 import sha256
  target=dict(release=str(self.release),source=self.commit,
   manifest=sha256((self.release/'SOURCE_MANIFEST.json').read_bytes()),
   profile=sha256((self.release/'live-profile.json').read_bytes()))
  bound=dict(old_package_sha256=self.old,old_run_id=self.oldrec['run_id'],old_record_sha256=sha256(self.oldraw))
  with self.consumer.connect() as c:c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(self.old,))
  before=self.cfgpath.read_bytes()
  for change in ('record','run','source'):
   with self.subTest(change=change):
    expected=dict(bound);wanted=dict(target)
    if change=='record':expected['old_record_sha256']='0'*64
    if change=='run':expected['old_run_id']='live-'+'0'*32
    if change=='source':wanted['source']='f'*40
    with self.isolated_host(),self.assertRaisesRegex(AssertionError,'EXACT_PREDECESSOR_CHANGED|TARGET_MANIFEST_SOURCE_CHANGED'):
     self.helper.prepare_exact_unselected(self.digest,str(self.work),target=wanted,current=expected,commission_source=self.fee)
    self.assertEqual(self.cfgpath.read_bytes(),before)
    with self.consumer.connect() as c:self.assertIsNone(c.execute('SELECT status FROM runs WHERE digest=?',(self.digest,)).fetchone())

if __name__=='__main__':unittest.main()
