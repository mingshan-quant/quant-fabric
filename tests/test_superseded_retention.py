"""Synthetic signed packages / real SQLite; no production data or network writes."""
from pathlib import Path
from datetime import datetime,timedelta,timezone
from contextlib import closing
import io,json,os,sqlite3,sys,tempfile,unittest,zipfile
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from producer.contract_v1 import canonical,identity_hash,sha256,sign,ContractError
from executor.intake_v1 import Intake,unpack
from executor.freqtrade_consumer import Consumer
from executor import rejected_retention_v1 as R
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat

class Superseded(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=ROOT);self.root=Path(self.tmp.name).resolve()
  self.store=Intake(self.root/'intake');self.consumer=Consumer(self.store,self.root/'consumer')
  self.key=Ed25519PrivateKey.generate();self.now=datetime.now(timezone.utc).replace(microsecond=0)
  self.old=self.make(False);self.new=self.make(True);self.om,_=unpack(self.old);self.nm,_=unpack(self.new)
  self.od=identity_hash(self.om);self.nd=identity_hash(self.nm)
  pub=self.key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
  self.store.register(R.PRODUCER,pub,self.om,trusted_receipt_sha256='a'*64,receiver='Main')
  self.store.package(self.old);self.store.package(self.new)
  self.production_mapping=dict(R.ALLOWED_SUPERSEDED)
  self.pins={self.od:dict(replacement=self.nd,old_archive_sha256=sha256(self.old),new_archive_sha256=sha256(self.new))}
  self.allow=patch.object(R,'ALLOWED_SUPERSEDED',self.pins);self.allow.start()
 def tearDown(self):self.allow.stop();self.tmp.cleanup()
 def make(self,latest,changes=None):
  evidence={'data_interval':'SYNTHETIC','data_sha256':('1' if latest else '0')*64,'freqtrade_version':'2026.9','fee_basis':'SYNTHETIC','funding_basis':'SYNTHETIC_NEW' if latest else 'SYNTHETIC_OLD','trade_count':0,'profit':0,'max_drawdown':0,'walk_forward':'UNKNOWN','double_cost':'UNKNOWN','lookahead':'UNKNOWN','recursive':'UNKNOWN','decision':'TEST','generated_at':self.now.isoformat().replace('+00:00','Z')}
  files={'strategy.py':b'class SyntheticRetention: pass\n','params.json':b'{}','config_fragment.json':canonical({'pairs':['BTC/USDT:USDT'],'timeframe':'1h','trading_mode':'futures','margin_mode':'isolated','leverage_max':1}),'evidence.json':canonical(evidence)}
  if changes:files.update(changes)
  m={'schema_version':1,'producer_id':R.PRODUCER,'package_version':'1.2.0','test':True,'strategy_class':'SyntheticRetention','generated_at':self.now.isoformat().replace('+00:00','Z'),'expires_at':(self.now+timedelta(days=1,minutes=1 if latest else 0)).isoformat().replace('+00:00','Z'),'files':{k:{'bytes':len(v),'sha256':sha256(v)} for k,v in files.items()}}
  m=sign(m,self.key);out=io.BytesIO()
  with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
   for k,v in files.items():z.writestr(k,v)
   z.writestr('manifest.json',canonical(m))
  return out.getvalue()
 def retire(self,**changes):return R.retire_superseded(self.store,self.od,**(dict(consumer_directory=self.consumer.directory,evidence_sha256='b'*64,actor='Main')|changes))
 def rows(self):
  with self.store.connect() as c:return c.execute('SELECT * FROM packages ORDER BY digest').fetchall(),c.execute('SELECT * FROM events ORDER BY id').fetchall(),c.execute('SELECT * FROM payload_retirements').fetchall()
 def test_fixed_production_scope_only_six_old_revisions(self):
  self.assertEqual(len(self.production_mapping),6);self.assertNotIn(self.od,self.production_mapping)
  self.allow.stop()
  with self.assertRaisesRegex(ContractError,'authority_or_scope'):self.retire()
  self.allow.start()
 def test_verified_original_receipt_events_and_replacement_preserved(self):
  before=self.rows();event=self.retire();after=self.rows()
  self.assertEqual(before[1],after[1]);self.assertEqual(len(after[2]),1)
  for row in before[0]:
   got=next(v for v in after[0] if v[0]==row[0]);self.assertEqual(got[:-1],row[:-1]);self.assertEqual(got[-1],b'' if row[0]==self.od else row[-1])
  self.assertEqual(Path(event['recovery_path']).read_bytes(),self.old)
  self.assertEqual(event['usage']['active_packages'],1);self.assertEqual(event['status_preserved'],'VERIFIED')
  self.assertEqual(event['physical_bytes_reclaimed_claimed'],0);self.assertFalse(event['relation']['economic_rejection_claimed'])
  self.assertGreaterEqual(datetime.fromisoformat(event['delete_not_before'])-datetime.fromisoformat(event['retired_at']),timedelta(days=14))
 def test_same_package_duplicate_keeps_exact_old_receipt_and_no_new_event(self):
  original=self.store.package(self.old);self.retire();before=self.rows()
  with patch('executor.intake_v1.MAX_STORED_PACKAGES',0):self.assertEqual(self.store.package(self.old),original)
  self.assertEqual(self.rows(),before)
 def test_repeated_retirement_same_forward_event_after_process_restart(self):
  one=self.retire();self.store=Intake(self.root/'intake');two=self.retire()
  self.assertFalse(one['duplicate']);self.assertTrue(two['duplicate'])
  self.assertEqual({k:v for k,v in one.items() if k!='duplicate'},{k:v for k,v in two.items() if k!='duplicate'})
 def test_known_consumer_status_even_stopped_protects_old(self):
  with self.consumer.connect() as c:c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(self.od,'dry-existing','STOPPED','t',b'{}'))
  before=self.rows()
  with self.assertRaisesRegex(ContractError,'consumer_reference'):self.retire()
  self.assertEqual(self.rows(),before)
 def test_consumer_directory_without_run_protects_old(self):
  (self.consumer.directory/self.od).mkdir()
  with self.assertRaisesRegex(ContractError,'directory_reference'):self.retire()
 def test_replacement_consumer_stopped_remains_untouched(self):
  with self.consumer.connect() as c:c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(self.nd,'dry-new','STOPPED','t',b'{}'))
  before=(self.consumer.db).read_bytes();self.retire();self.assertEqual(self.consumer.db.read_bytes(),before)
 def test_consumer_prepare_race_is_locked_then_verified_recovery_is_read(self):
  original=R._write_recovery;checks=[]
  def raced(*a,**kw):
   with closing(sqlite3.connect(self.consumer.db,timeout=0,isolation_level=None)) as c:
    try:c.execute('BEGIN IMMEDIATE')
    except sqlite3.OperationalError as e:checks.append('locked' in str(e))
    else:self.fail('consumer lock not held')
   return original(*a,**kw)
  with patch.object(R,'_write_recovery',raced):self.retire()
  self.assertEqual(checks,[True])
  self.assertEqual(self.consumer.prepare(self.od)['package_sha256'],self.od)
  self.assertTrue((self.consumer.directory/self.od).is_dir())
  with self.store.connect() as c:self.assertEqual(c.execute('SELECT archive FROM packages WHERE digest=?',(self.od,)).fetchone()[0],b'')
 def test_bad_hash_or_other_status_never_clears(self):
  self.pins[self.od]['old_archive_sha256']='0'*64;before=self.rows()
  with self.assertRaisesRegex(ContractError,'original_hash_or_state'):self.retire()
  self.assertEqual(self.rows(),before)
  self.pins[self.od]['old_archive_sha256']=sha256(self.old)
  with self.store.connect() as c:c.execute("UPDATE packages SET status='DRYRUN' WHERE digest=?",(self.od,))
  with self.assertRaisesRegex(ContractError,'original_hash_or_state'):self.retire()
 def test_changed_params_not_evidence_only_even_if_new_pins_authorized(self):
  raw=self.make(True,{'params.json':b'{"different":true}'});m,_=unpack(raw);nd=identity_hash(m);self.store.package(raw)
  self.pins[self.od].update(replacement=nd,new_archive_sha256=sha256(raw))
  with self.assertRaisesRegex(ContractError,'semantics_not_exact'):self.retire()
 def test_crash_after_copy_keeps_active_and_counts_orphan_until_safe_resume(self):
  original=R._write_recovery;before=self.rows()
  def fail(*a,**kw):original(*a,**kw);raise RuntimeError('synthetic power loss')
  with patch.object(R,'_write_recovery',fail),self.assertRaises(RuntimeError):self.retire()
  self.assertEqual(self.rows(),before)
  with self.store.connect() as c:usage=R.retention_usage(c)
  self.assertEqual(usage['total_retained_archive_bytes'],2*len(self.old)+len(self.new))
  self.assertFalse(self.retire()['duplicate'])
 def test_crash_after_sql_rolls_back_and_no_duplicate_event(self):
  original=R._commit_retirement;before=self.rows()
  def fail(*a,**kw):original(*a,**kw);raise RuntimeError('synthetic precommit loss')
  with patch.object(R,'_commit_retirement',fail),self.assertRaises(RuntimeError):self.retire()
  self.assertEqual(self.rows(),before);self.assertFalse(self.retire()['duplicate']);self.assertEqual(len(self.rows()[2]),1)
 def test_total_cap_includes_recovery_and_copy_peak(self):
  with patch('executor.intake_v1.MAX_STORED_ARCHIVE_BYTES',len(self.old)+len(self.new)):
   with self.assertRaisesRegex(ContractError,'capacity_reached'):self.retire()
  self.retire()
  with self.store.connect() as c:u=R.retention_usage(c)
  self.assertEqual(u['total_retained_archive_bytes'],len(self.old)+len(self.new))
 def test_missing_or_changed_recovery_blocks_future_new_intake(self):
  event=self.retire();Path(event['recovery_path']).unlink()
  with self.store.connect() as c:
   with self.assertRaisesRegex(ContractError,'backup_missing'):R.retention_usage(c)
 def test_symlink_recovery_fails_closed(self):
  root=self.store.directory/R.RECOVERY_DIR;root.mkdir(mode=0o700);outside=self.root/'outside';outside.write_bytes(self.old);(root/(self.od+'.zip')).symlink_to(outside)
  with self.assertRaisesRegex(ContractError,'symlink'):self.retire()
  self.assertEqual(outside.read_bytes(),self.old)

if __name__=='__main__':unittest.main(verbosity=2)
