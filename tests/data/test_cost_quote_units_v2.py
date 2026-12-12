"""Synthetic fixed-path/uid/pin fixture seams only; no Root/network access."""
from pathlib import Path
from datetime import datetime, timedelta, timezone
from contextlib import ExitStack
import copy, hashlib, importlib.util, json, os, stat, tempfile, types, unittest
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('private_cost_quote_units_v2',HERE.parent/'producer/cost_quote_units_v2.py')
U=importlib.util.module_from_spec(spec);spec.loader.exec_module(U)
ROOT208_AUDIT={}
PRODUCTION_SOURCES=copy.deepcopy(U.SOURCE_PINS);PRODUCTION_METADATA=copy.deepcopy(U.METADATA_PIN)
PRODUCTION_PHYSICAL_PATH=U._physical_path
def at(t):return t.isoformat().replace('+00:00','Z')
def js(v):return json.dumps(v,sort_keys=True,separators=(',',':')).encode()+b'\n'
class Units(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(prefix='unit-evidence-');self.root=Path(self.temp.name).resolve()
  self.base=self.root/('a'*64);(self.base/'control').mkdir(parents=True,mode=0o700)
  self.run={'mode':'DRYRUN','run_id':'synthetic','package_sha256':'a'*64,'strategy_class':'SyntheticStrategy','pairs':list(U.PAIRS)}
  now=datetime.now(timezone.utc);observed=U._stamp(PRODUCTION_METADATA['observed_at']);now=max(now,observed+timedelta(seconds=60))
  self.body={'schema_version':2,'contract_revision':2,'kind':'COST_QUOTE_WINDOW_V2','window_id':'synthetic-window','run_id':self.run['run_id'],'package_sha256':'a'*64,'strategy_class':'SyntheticStrategy','pair':'ETH/USDT:USDT','mode':'DRYRUN','frozen_at':at(now-timedelta(seconds=20)),'starts_at':at(now+timedelta(minutes=5)),'ends_at':at(now+timedelta(minutes=15)),'clock':'PRE_FILL_RECEIVED_ASOF_EXCHANGE_TIME_V2','max_pre_fill_age_ms':5000,'max_http_elapsed_ms':2000,'source':'BINANCE_FUTURES_PUBLIC_BOOK_TICKER','fill_clock':'NATIVE_ORDER_FILLED_DATE_UTC','qualification':'ASOF_SIMULATED_FILL_REFERENCE_NOT_LIVE_SLIPPAGE'}
  self.window={'body':self.body,'policy_sha256':U._sha(U._canonical(self.body))}
  self.mapping={};pins=[]
  for i,pin in enumerate(PRODUCTION_SOURCES):
   raw=('synthetic source '+str(i)+'\n').encode();f=self.root/'fixed'/('source'+str(i)+'.py');f.parent.mkdir(exist_ok=True,mode=0o700);f.write_bytes(raw);f.chmod(0o644)
   self.mapping[pin['path']]=f;pins.append({**pin,'bytes':len(raw),'sha256':U._sha(raw)})
  self.sources=tuple(pins);self.rawpath=self.root/'fixed/exchangeInfo.json';self.mapping[PRODUCTION_METADATA['path']]=self.rawpath
  self.doc={'serverTime':1,'symbols':[U._symbol(p) for p in U.PAIRS]}
  self.rawpath.write_bytes(js(self.doc));self.rawpath.chmod(0o600)
  self.metadata={**PRODUCTION_METADATA,'bytes':self.rawpath.stat().st_size,'sha256':U._sha(self.rawpath.read_bytes())}
  self.stack=ExitStack()
  for q in [patch.object(U,'SOURCE_PINS',self.sources),patch.object(U,'METADATA_PIN',self.metadata),patch.object(U,'_physical_path',side_effect=lambda p:self.mapping.get(str(p),Path(p))),patch.object(U,'_trust_root',return_value=self.root),patch.object(U,'_owner_uid',return_value=os.getuid())]:self.stack.enter_context(q)
  self.evidence={'schema_version':2,'kind':U.EVIDENCE_KIND,'binding':U._binding(self.run,self.window),'frozen_at':at(now-timedelta(seconds=10)),'metadata':copy.deepcopy(self.metadata),'sources':list(copy.deepcopy(self.sources))}
  self.file=self.base/'control'/U.EVIDENCE_FILE;self.save()
 def tearDown(self):self.stack.close();self.temp.cleanup()
 def save(self):self.file.write_bytes(js(self.evidence));self.file.chmod(0o600)
 def load(self):return U.load_price_only_units(self.base,self.run,self.window)
 def replace_raw(self,doc):
  self.rawpath.write_bytes(js(doc));self.rawpath.chmod(0o600);self.metadata.update(bytes=self.rawpath.stat().st_size,sha256=U._sha(self.rawpath.read_bytes()));self.evidence['metadata']=copy.deepcopy(self.metadata);self.save()
 def test_01_all_three_pairs_price_only_and_provenance(self):
  for pair in U.PAIRS:
   with self.subTest(pair=pair):
    self.body['pair']=pair;self.window['policy_sha256']=U._sha(U._canonical(self.body));self.evidence['binding']=U._binding(self.run,self.window);self.save();got=self.load()
    self.assertEqual(got['units'],U.PRICE_ONLY);s=got['provenance'];self.assertEqual(s['symbol'],U._symbol(pair));self.assertEqual(s['representation'],'PROTECTED_ROOT_ATTESTED_SUBSET_NOT_RAW');self.assertEqual(s['evidence_source']['sha256'],U._sha(self.file.read_bytes()));self.assertEqual(s['metadata'],self.metadata);self.assertEqual(s['sources'],list(self.sources));self.assertLess(len(U._canonical(s)),8192)
 def test_02_missing_disabled_and_units_config_cannot_assert_authority(self):
  self.file.unlink();self.assertIsNone(self.load());self.save();self.evidence['units']={'amount_unit':'BASE','price_unit':'QUOTE_PER_BASE','quote_currency':'USDT'};self.save();self.assertIsNone(self.load())
 def test_03_run_window_version_binding_mismatch(self):
  for key,value in [('run_id','foreign'),('package_sha256','b'*64),('strategy_class','Foreign'),('policy_sha256','b'*64),('pair','BTC/USDT:USDT')]:
   with self.subTest(key=key):
    old=copy.deepcopy(self.evidence);self.evidence['binding'][key]=value;self.save();self.assertIsNone(self.load());self.evidence=old
  self.save();self.run['mode']='LIVE';self.assertIsNone(self.load());self.run['mode']='DRYRUN';self.run['pairs']=[];self.assertIsNone(self.load())
 def test_04_evidence_and_raw_need_exact_0600_source_allows_0444_0644(self):
  for f in [self.file,self.rawpath]:
   f.chmod(0o644);self.assertIsNone(self.load());f.chmod(0o600)
  source=self.mapping[self.sources[0]['path']]
  for mode in [0o444,0o644]:source.chmod(mode);self.assertIsNotNone(self.load())
  source.chmod(0o666);self.assertIsNone(self.load())
 def test_05_symlink_hardlink_fifo_and_writable_parent_rejected(self):
  target=self.file.with_name('real.json');self.file.rename(target);self.file.symlink_to(target);self.assertIsNone(self.load());self.file.unlink();target.rename(self.file)
  hard=self.file.with_name('hard.json');os.link(self.file,hard);self.assertIsNone(self.load());hard.unlink()
  self.file.unlink();os.mkfifo(self.file,0o600);self.assertIsNone(self.load());self.file.unlink();self.save()
  self.file.parent.chmod(0o777);self.assertIsNone(self.load());self.file.parent.chmod(0o700)
 def test_06_parent_symlink_not_followed(self):
  parent=self.rawpath.parent;real=parent.with_name('fixed-real');parent.rename(real);parent.symlink_to(real,target_is_directory=True)
  self.assertIsNone(self.load())
 def test_07_wrong_owner_or_source_and_metadata_tamper_wait(self):
  with patch.object(U,'_owner_uid',return_value=os.getuid()+1):self.assertIsNone(self.load())
  f=self.mapping[self.sources[0]['path']];before=f.read_bytes();f.write_bytes(before+b'tamper');self.assertIsNone(self.load());f.write_bytes(before)
  self.rawpath.write_bytes(self.rawpath.read_bytes()+b' ');self.assertIsNone(self.load())
 def test_08_arbitrary_url_path_and_wrong_source_claims_rejected(self):
  for key,value in [('url','https://example.invalid/metadata'),('path','/tmp/foreign'),('sha256','c'*64),('observed_at','2026-10-25T16:00:00Z')]:
   old=copy.deepcopy(self.evidence);self.evidence['metadata'][key]=value;self.save();self.assertIsNone(self.load());self.evidence=old
  self.evidence['sources'][0]['sha256']='c'*64;self.save();self.assertIsNone(self.load())
 def test_09_all_three_official_rows_required_and_derived_not_asserted(self):
  for key,value in [('quoteAsset','EUR'),('marginAsset','BTC'),('baseAsset','BAD'),('contractType','CURRENT_QUARTER'),('status','BREAK'),('pair','WRONG')]:
   doc=copy.deepcopy(self.doc);doc['symbols'][2][key]=value;self.replace_raw(doc);self.assertIsNone(self.load())
  self.replace_raw({'symbols':self.doc['symbols'][:-1]});self.assertIsNone(self.load())
  self.replace_raw({'symbols':self.doc['symbols']+[self.doc['symbols'][0]]});self.assertIsNone(self.load())
 def test_10_frozen_after_start_or_before_observation_rejected(self):
  for value in [self.body['starts_at'],'2026-10-25T16:00:00Z']:
   self.evidence['frozen_at']=value;self.save();self.assertIsNone(self.load())
 def test_11_backdated_late_creation_and_late_mtime_rejected(self):
  future=U._stamp(self.body['starts_at']).timestamp()+1;os.utime(self.file,(future,future));self.assertIsNone(self.load())
  now=datetime.now(timezone.utc);self.body.update(frozen_at=at(now-timedelta(minutes=5)),starts_at=at(now-timedelta(minutes=1)),ends_at=at(now+timedelta(minutes=5)));self.window['policy_sha256']=U._sha(U._canonical(self.body));self.evidence['binding']=U._binding(self.run,self.window);self.evidence['frozen_at']=at(now-timedelta(minutes=4));self.save();back=(now-timedelta(minutes=3)).timestamp();os.utime(self.file,(back,back));self.assertIsNone(self.load())
 def test_12_duplicate_json_nonfinite_and_bounds_rejected(self):
  for raw in [b'{"schema_version":2,"schema_version":2}',b'{"value":NaN}',b'{"value":1.5}',b'x'*(U.MAX_EVIDENCE+1)]:
   self.file.write_bytes(raw);self.file.chmod(0o600);self.assertIsNone(self.load())
 def test_13_source_and_raw_two_mib_bound(self):
  self.rawpath.write_bytes(b'x'*(U.MAX_METADATA+1));self.assertIsNone(self.load());self.replace_raw(self.doc)
  source=self.mapping[self.sources[0]['path']];source.write_bytes(b'x'*(U.MAX_SOURCE+1));self.assertIsNone(self.load())
 def test_14_file_change_during_read_is_detected(self):
  self.assertIsNotNone(self.load())
  real=os.read;changed=False
  def read(fd,n):
   nonlocal changed
   raw=real(fd,n)
   if not changed:
    before=os.fstat(fd)
    self.assertTrue(os.path.samestat(before,self.file.stat()))
    os.utime(fd,ns=(before.st_atime_ns,before.st_mtime_ns-2_000_000_000))
    self.assertNotEqual(os.fstat(fd).st_mtime_ns,before.st_mtime_ns)
    changed=True
   return raw
  with patch.object(U.os,'read',side_effect=read):self.assertIsNone(self.load())
  self.assertTrue(changed)
 def test_15_summary_validation_has_no_io_and_keeps_unknown_amount(self):
  s=self.load()['provenance']
  with patch.object(U,'_read_protected',side_effect=AssertionError('no IO')),patch.object(U,'_physical_path',side_effect=AssertionError('no IO')):
   self.assertEqual(U.validate_summary(s,self.run,self.window),U.PRICE_ONLY)
  self.assertEqual(s['units']['amount_unit'],'UNKNOWN')
 def test_16_summary_tamper_and_wrong_schema_fail_closed(self):
  original=self.load()['provenance']
  for edit in [lambda s:s['units'].update(amount_unit='BASE'),lambda s:s['units'].update(price_unit='QUOTE_PER_CONTRACT'),lambda s:s.update(representation='HTTP_BODY_AS_RECEIVED'),lambda s:s['binding'].update(run_id='foreign'),lambda s:s['metadata'].update(sha256='a'*64),lambda s:s['sources'][0].update(sha256='a'*64),lambda s:s['symbol'].update(quoteAsset='EUR'),lambda s:s['evidence_source'].update(ref='/tmp/other'),lambda s:s.update(extra='ignored')]:
   s=copy.deepcopy(original);edit(s);self.assertIsNone(U.validate_summary(s,self.run,self.window))
 def test_17_subset_is_not_independent_authentication(self):
  s=self.load()['provenance'];s['evidence_source']['sha256']='b'*64
  self.assertEqual(U.validate_summary(s,self.run,self.window),U.PRICE_ONLY)
  self.assertEqual(s['representation'],'PROTECTED_ROOT_ATTESTED_SUBSET_NOT_RAW')
 def test_18_window_hash_clock_scope_and_package_path_required(self):
  self.body['source']='OTHER';self.window['policy_sha256']=U._sha(U._canonical(self.body));self.assertIsNone(self.load());self.body['source']='BINANCE_FUTURES_PUBLIC_BOOK_TICKER';self.window['policy_sha256']='a'*64;self.assertIsNone(self.load())
  self.window['policy_sha256']=U._sha(U._canonical(self.body));self.assertIsNone(U.load_price_only_units(self.root,self.run,self.window))
 def test_19_read_only_does_not_change_input_bytes(self):
  before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()};self.assertIsNotNone(self.load());self.assertEqual(before,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
 def test_20_import_portable_and_production_pins_match_received_203(self):
  original=json.loads((HERE/'fixtures/r41_units_root203.public.json').read_text())
  self.assertEqual([(p['path'],p['bytes'],p['sha256']) for p in PRODUCTION_SOURCES],[(p['path'],p['bytes'],p['sha256']) for p in original['sources']])
  self.assertEqual(PRODUCTION_METADATA['sha256'],original['public']['sha256']);self.assertEqual(PRODUCTION_METADATA['bytes'],original['public']['bytes']);self.assertEqual(PRODUCTION_METADATA['path'],original['public']['raw_path'])
  tree=__import__('ast').parse((HERE.parent/'producer/cost_quote_units_v2.py').read_text());imports=[__import__('ast').unparse(n) for n in tree.body if isinstance(n,(__import__('ast').Import,__import__('ast').ImportFrom))];self.assertFalse(any('fcntl' in n or 'urllib' in n or 'subprocess' in n for n in imports))
 def test_21_summary_integer_pins_cannot_be_reencoded_as_floats(self):
  original=self.load()['provenance']
  for edit in [lambda s:s['metadata'].update(bytes=float(s['metadata']['bytes'])),lambda s:s['sources'][0].update(bytes=float(s['sources'][0]['bytes']))]:
   s=copy.deepcopy(original);edit(s);self.assertIsNone(U.validate_summary(s,self.run,self.window))
 def test_22_unrelated_official_metadata_finite_decimals_do_not_assert_units(self):
  doc=copy.deepcopy(self.doc);doc['unrelatedOfficialValue']=1.5;self.replace_raw(doc)
  self.assertEqual(self.load()['units'],U.PRICE_ONLY)
 def test_23_control_evidence_exact_8192_and_8193_boundary(self):
  self.assertEqual(U.MAX_EVIDENCE,8192);self.assertEqual(U.MAX_METADATA,2*1024*1024);self.assertEqual(U.MAX_SOURCE,2*1024*1024)
  raw=js(self.evidence);raw+=b' '*(8192-len(raw));self.file.write_bytes(raw);self.file.chmod(0o600)
  got=self.load();self.assertEqual(got['provenance']['evidence_source']['bytes'],8192)
  self.file.write_bytes(raw+b' ');self.assertIsNone(self.load())

 def test_28_runtime_custody_is_one_fixed_mapping_not_a_path_override(self):
  self.assertEqual(PRODUCTION_PHYSICAL_PATH(PRODUCTION_METADATA['path']),Path(U.METADATA_CUSTODY))
  for path in ['/root/other.json','/tmp/metadata.json',PRODUCTION_SOURCES[0]['path']]:
   self.assertEqual(PRODUCTION_PHYSICAL_PATH(path),Path(path))
  self.assertEqual(PRODUCTION_METADATA['path'],'/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/r41-203-binance-futures-exchangeInfo.raw.json')

 def test_29_runtime_replica_must_exist_before_window_not_backdated(self):
  future=U._stamp(self.body['starts_at']).timestamp()+1
  os.utime(self.rawpath,(future,future));self.assertIsNone(self.load())
  now=datetime.now(timezone.utc)
  self.body.update(frozen_at=at(now-timedelta(minutes=5)),starts_at=at(now-timedelta(minutes=1)),ends_at=at(now+timedelta(minutes=5)))
  self.window['policy_sha256']=U._sha(U._canonical(self.body));self.evidence['binding']=U._binding(self.run,self.window)
  self.evidence['frozen_at']=at(now-timedelta(minutes=4));self.save()
  back=(now-timedelta(minutes=3)).timestamp()
  os.utime(self.file,(back,back));os.utime(self.rawpath,(back,back));self.assertIsNone(self.load())

 def test_30_replica_ctime_gate_is_independent_of_valid_control_witness(self):
  original=U._read_protected;start=U._ns(U._stamp(self.body['starts_at']))
  def reader(mtime,ctime):
   def read(logical,*a,**kw):
    raw,witness=original(logical,*a,**kw)
    if str(logical)==U.METADATA_PIN['path']:
     witness=types.SimpleNamespace(st_mtime_ns=mtime,st_ctime_ns=ctime)
    return raw,witness
   return read
  with patch.object(U,'_read_protected',side_effect=reader(start-1,start-1)):
   self.assertEqual(self.load()['units'],U.PRICE_ONLY)
  for mtime,ctime in [(start-1,start),(start-1,start+1),(start,start-1)]:
   with self.subTest(mtime=mtime,ctime=ctime),patch.object(U,'_read_protected',side_effect=reader(mtime,ctime)):
    self.assertIsNone(self.load())

 def root208_window(self):
  declared_ns=1792946359030123000;secs,ns=divmod(declared_ns,1000000000);frozen=datetime.fromtimestamp(secs,timezone.utc).replace(microsecond=ns//1000)
  self.body.update(window_id='ROOT_ORIGINALS_READ_ONLY_NOT_PRODUCTION',run_id='synthetic-root-unit-read-only',strategy_class='SyntheticRootUnits',frozen_at='2026-10-25T16:39:19.029982Z',starts_at='2026-10-25T16:44:19.029982Z',ends_at='2026-10-25T16:54:19.029982Z')
  self.run.update(run_id=self.body['run_id'],strategy_class=self.body['strategy_class'])
  self.window['policy_sha256']=U._sha(U._canonical(self.body));self.evidence['binding']=U._binding(self.run,self.window);self.evidence['frozen_at']=at(frozen);self.save()
  return declared_ns,U._ns(U._stamp(self.body['starts_at']))

 def witness_reader(self,module,mtime_ns,ctime_ns):
  original=module._read_protected
  def read(logical,*a,**kw):
   raw,witness=original(logical,*a,**kw)
   if str(logical)==str(self.file):witness=types.SimpleNamespace(st_mtime_ns=mtime_ns,st_ctime_ns=ctime_ns)
   # These old control-time vectors now have an explicitly SYNTHETIC earlier
   # replica witness. They do not claim Root208 had the new runtime custody.
   elif str(logical)==U.METADATA_PIN['path']:
    earlier=U._ns(U._stamp(self.body['starts_at']))-60_000_000_000
    witness=types.SimpleNamespace(st_mtime_ns=earlier,st_ctime_ns=earlier)
   return raw,witness
  return read

 def test_24_supplied_Root208_ns_passes_new_reader(self):
  declared,start=self.root208_window();fs_ns=1792946359028442887
  with patch.object(U,'_read_protected',side_effect=self.witness_reader(U,fs_ns,fs_ns)):
   self.assertEqual(self.load()['units'],U.PRICE_ONLY)

 def test_25_exact_1_679_ms_pre_frozen_fs_time_passes(self):
  declared,start=self.root208_window();fs_ns=declared-1679000
  with patch.object(U,'_read_protected',side_effect=self.witness_reader(U,fs_ns,fs_ns)):
   self.assertEqual(self.load()['units'],U.PRICE_ONLY)
  ROOT208_AUDIT['exact_1_679_ms']={'gap_ns':1679000,'price_only':True}

 def test_26_exact_start_and_late_mtime_or_ctime_still_rejected(self):
  declared,start=self.root208_window()
  with patch.object(U,'_read_protected',side_effect=self.witness_reader(U,start-1,start-1)):
   self.assertEqual(self.load()['units'],U.PRICE_ONLY)
  for mtime,ctime in [(start,start-1),(start-1,start),(start+1,start-1),(declared-1679000,start+1)]:
   with self.subTest(mtime=mtime,ctime=ctime),patch.object(U,'_read_protected',side_effect=self.witness_reader(U,mtime,ctime)):
    self.assertIsNone(self.load())
  ROOT208_AUDIT['upper_bounds']={'last_ns_before_start_passes':True,'at_start_or_late_mtime_and_ctime_rejected':True,'backdated_mtime_does_not_hide_late_ctime':True}

 def test_27_rebound_window_or_post_start_declared_freeze_still_rejected(self):
  declared,start=self.root208_window();fs_ns=declared-1679000
  with patch.object(U,'_read_protected',side_effect=self.witness_reader(U,fs_ns,fs_ns)):
   for key,value in [('window_id','other-window'),('starts_at',at(U._stamp(self.body['starts_at'])+timedelta(seconds=1)))]:
    original=self.body[key];self.body[key]=value;self.window['policy_sha256']=U._sha(U._canonical(self.body));self.assertIsNone(self.load());self.body[key]=original;self.window['policy_sha256']=U._sha(U._canonical(self.body))
   self.evidence['frozen_at']=self.body['starts_at'];self.save();self.assertIsNone(self.load())
  ROOT208_AUDIT['window_binding_and_declared_freeze_upper_bound_retained']=True

if __name__=='__main__':unittest.main(verbosity=2)
