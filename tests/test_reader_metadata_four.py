"""Synthetic fixed-path stat/hash evidence; no Root/filesystem mutation."""
import ast,copy,hashlib,importlib.util,json,sys,unittest
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
HERE=Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE))
from executor import keyless_test_incident_root_source_v1 as P
sp=importlib.util.spec_from_file_location('four_reader_candidate',HERE/'tools/r44_isolated_history_reference.py');B=importlib.util.module_from_spec(sp);sp.loader.exec_module(B)
def need(ok,why):
 if not ok:raise ValueError(why)
def pin(raw):return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
class MetadataFour(unittest.TestCase):
 def setUp(self):
  self.f=copy.deepcopy(B._POSTSTOP675_FACTS);self.basis={}
  # Only literal path identities are production policy; all four stat/content rows are synthetic.
  for i,n in enumerate(sorted(B.READER730_PATHS)):
   self.f['physical'][n[:-4]][n[-4:]]={'exists':True,'bytes':10+i,'sha256':hashlib.sha256(('synthetic'+str(i)).encode()).hexdigest(),'dev':1,'inode':100+i,'mtime_ns':1700000000000000000,'ctime_ns':1700000000000000000}
  for n in B.READER730_PATHS:
   old=self.f['physical'][n[:-4]][n[-4:]]
   self.basis[n]=dict(old,uid=65532,gid=65532,mode=33152,nlink=1,ctime_ns=old['ctime_ns']+10)
   if n.endswith('-shm'):self.basis[n]['mtime_ns']+=10
  self.now=max(v['ctime_ns']for v in self.basis.values())+1000000000
  self.shm=next(n for n in self.basis if n.endswith('-shm'));self.wal=self.shm[:-4]+'-wal'
 def check(self,n=None,current=None,basis=True,previous=None):
  n=n or self.shm
  return B.reader_metadata_match(need,n,self.f['physical'][n[:-4]][n[-4:]],current or self.basis[n],self.now,self.basis if basis else None,previous)
 def doc(self):
  ns=self.now-100000000;at=datetime.fromtimestamp(ns//10**9,timezone.utc).replace(microsecond=(ns%10**9)//1000).isoformat().replace('+00:00','Z')
  names=('qf-native-supervisor.service','qf-native-dry-d1e7d07a8095bf19bd6b7429699bae85.service','qf-native-dry-2fb8de446a2c0d00ea8ef5245642c9cf.service')
  return {'kind':'R44_EXACT_FOUR_READER_METADATA730_ONLY_NOT_AUTHORITY','observed_at':at,'observed_ns':ns,'rows':self.basis,
   'old_units':{n:{'LoadState':'not-found','ActiveState':'inactive','MainPID':'0','ControlPID':'0'}for n in names},
   'uid65532_empty':True,'origin':'UNKNOWN','source_sqlite_opens':False,'financial_reconciliation':'UNVERIFIED','admission_authorized':False,'restore_authorized':False,'LIVE':False}
 def load(self,doc=None,pinned=True):
  raw=P.post_bytes(doc or self.doc());p=NS(need=need,protected=lambda *a,**kw:raw,parse=P.parse,post_bytes=P.post_bytes,utc=P.utc)
  with patch.object(B,'READER730_PIN',pin(raw)if pinned else None),patch.object(B.time,'time_ns',return_value=self.now):return B._reader_metadata_basis(p,self.f)
 def test_four_exact_paths_and_directions_pass(self):
  self.assertEqual(len(B.READER730_PATHS),4)
  for n,v in self.basis.items():
   now=dict(v,ctime_ns=v['ctime_ns']+10)
   if n.endswith('-shm'):now['mtime_ns']+=10
   self.check(n,now,previous=v)
 def test_basis_missing_default_refuses(self):
  with self.assertRaisesRegex(ValueError,'BASIS_REQUIRED'):self.check(basis=False)
 def test_pin_missing_before_io(self):
  with patch.object(B,'READER730_PIN',None):
   with self.assertRaisesRegex(ValueError,'DEFAULT_OFF'):B._reader_metadata_basis(NS(need=need,protected=lambda *a,**k:self.fail('IO')),self.f)
 def test_fixed_document_schema_and_all_four_matches(self):self.assertEqual(self.load(),self.basis)
 def test_unknown_fifth_path_refuses(self):
  self.basis['/other-wal']=dict(self.basis[self.wal])
  with self.assertRaisesRegex(ValueError,'BASIS_REQUIRED'):self.check()
 def test_missing_one_path_refuses(self):
  self.basis.pop(self.wal)
  with self.assertRaisesRegex(ValueError,'BASIS_REQUIRED'):self.check()
 def test_wal_mtime_refuses(self):
  x=dict(self.basis[self.wal]);x['mtime_ns']+=1
  with self.assertRaisesRegex(ValueError,'CONTENT_OR_IDENTITY'):self.check(self.wal,x)
 def test_bytehash_refuses(self):
  for name in ('bytes','sha256','dev','inode'):
   with self.subTest(field=name):
    x=dict(self.basis[self.shm]);x[name]='0'*64 if name=='sha256'else x[name]+1
    with self.assertRaisesRegex(ValueError,'CONTENT_OR_IDENTITY'):self.check(current=x)
 def test_protection_refuses(self):
  for name in ('uid','gid','mode','nlink'):
   with self.subTest(field=name):
    x=dict(self.basis[self.shm]);x[name]+=1
    with self.assertRaisesRegex(ValueError,'PROTECTION'):self.check(current=x)
 def test_basis_cannot_reauthorize_protection_change(self):
  self.basis[self.shm]['uid']=0
  with self.assertRaisesRegex(ValueError,'PROTECTION'):self.check()
 def test_basis_cannot_reauthorize_changed_bytes(self):
  self.basis[self.shm]['sha256']='0'*64
  with self.assertRaisesRegex(ValueError,'CONTENT_OR_IDENTITY'):self.check()
 def test_deletion_refuses(self):
  x=dict(self.basis[self.shm],exists=False)
  with self.assertRaisesRegex(ValueError,'MISSING_FILE'):self.check(current=x)
 def test_extra_field_refuses(self):
  with self.assertRaisesRegex(ValueError,'EXACT_FIELDS'):self.check(current=dict(self.basis[self.shm],ignore=True))
 def test_bool_stat_refuses(self):
  with self.assertRaisesRegex(ValueError,'TYPED_STAT'):self.check(current=dict(self.basis[self.shm],inode=True))
 def test_ctime_backward_refuses(self):
  x=dict(self.basis[self.shm]);x['ctime_ns']-=1
  with self.assertRaisesRegex(ValueError,'BACKWARD_OR_FUTURE'):self.check(current=x)
 def test_shm_mtime_backward_refuses(self):
  x=dict(self.basis[self.shm]);x['mtime_ns']-=1
  with self.assertRaisesRegex(ValueError,'BACKWARD_OR_FUTURE'):self.check(current=x)
 def test_clock_future_refuses(self):
  x=dict(self.basis[self.shm],ctime_ns=self.now+1)
  with self.assertRaisesRegex(ValueError,'BACKWARD_OR_FUTURE'):self.check(current=x)
 def test_previous_observation_floor_refuses(self):
  prior=dict(self.basis[self.shm]);prior['ctime_ns']+=10
  with self.assertRaisesRegex(ValueError,'BACKWARD_OR_FUTURE'):self.check(previous=prior)
 def test_unknown_sidecar_stays_strict(self):
  old=self.f['physical'][self.shm[:-4]][self.shm[-4:]];now=dict(old,ctime_ns=old['ctime_ns']+1)
  with self.assertRaisesRegex(ValueError,'POST678'):B.reader_metadata_match(need,'/unknown-shm',old,now,self.now,self.basis)
 def test_root_main_database_stays_strict(self):
  path=str(B.BASE/'consumer.sqlite3');old=self.f['physical'][path][''];now=dict(old,ctime_ns=old['ctime_ns']+1)
  with self.assertRaisesRegex(ValueError,'POST678'):B.reader_metadata_match(need,path,old,now,self.now,self.basis)
 def test_original_ten_delegate_without_new_basis(self):
  for n,v in B.METADATA693.items():
   old=self.f['physical'][n[:-4]][n[-4:]]
   B.reader_metadata_match(need,n,old,v,1794000000000000000)
 def test_original_ten_wal_mtime_still_refuses(self):
  n=next(n for n in B.METADATA693 if n.endswith('-wal'));v=dict(B.METADATA693[n]);v['mtime_ns']+=1
  with self.assertRaisesRegex(ValueError,'CONTENT_OR_IDENTITY'):B.reader_metadata_match(need,n,self.f['physical'][n[:-4]][n[-4:]],v,1794000000000000000,self.basis)
 def test_original_comparator_and_financial_bridge_unchanged(self):
  nodes={n.name:n for n in ast.parse((HERE/'tools/r44_isolated_history_reference.py').read_bytes()).body if isinstance(n,ast.FunctionDef)}
  for name,want in {'metadata_match': '75246ff2d17382324408a1f88663c3ed183120d0673a6847db57617cf4710f19', '_af5_current_root_bridge': 'f0521c9e0c025766b8055f4e8b424865853fda2462e875b963dc45eea289abfb', '_poststop675_certificate': 'f93c69510943f0c89ea0d642741d8e774d93c441b6dd65dc1dfab8feffb2b027'}.items():
   self.assertEqual(hashlib.sha256(ast.dump(nodes[name],include_attributes=False).encode()).hexdigest(),want,name)
 def test_basis_origin_must_stay_unknown(self):
  doc=self.doc();doc['origin']='SQLITE_READ'
  with self.assertRaisesRegex(ValueError,'FACT_CONTRACT'):self.load(doc)
 def test_basis_no_new_authority(self):
  doc=self.doc();doc['admission_authorized']=True
  with self.assertRaisesRegex(ValueError,'FACT_CONTRACT'):self.load(doc)
 def test_basis_unknown_process_fact_refuses(self):
  doc=self.doc();next(iter(doc['old_units'].values()))['MainPID']='1'
  with self.assertRaisesRegex(ValueError,'QUIET_FACT'):self.load(doc)
 def test_basis_future_clock_refuses(self):
  doc=self.doc();doc['observed_ns']=self.now+1
  with self.assertRaisesRegex(ValueError,'OBSERVATION_CLOCK'):self.load(doc)
 def test_basis_old_permissions_not_claimed_at678(self):
  for n in self.basis:self.assertNotIn('uid',self.f['physical'][n[:-4]][n[-4:]])
  self.load()
 def test_synthetic_four_original_identity_and_protection(self):
  doc=self.doc();self.assertEqual(set(doc['rows']),B.READER730_PATHS)
  for path,value in doc['rows'].items():
   B.reader_metadata_match(need,path,self.f['physical'][path[:-4]][path[-4:]],value,doc['observed_ns'],doc['rows'])
 def test_basis_missing_protected_file_refuses(self):
  def missing(*a,**k):raise FileNotFoundError('fixed730 missing')
  with self.assertRaises(FileNotFoundError):B._reader_metadata_basis(NS(need=need,protected=missing),self.f)
 def test_original_historical40_prefix_not_changed(self):
  raw=(HERE/'tools/r44_isolated_history_reference.py').read_text()
  prefix=raw.split('def _poststop675_metadata',1)[1].split('    basis730=',1)[0]
  self.assertEqual(hashlib.sha256(prefix.encode()).hexdigest(),'7c0dadbaa5dae876a84ba8b0a598b9d83ccd90241853d0b2e3bc3faad6c691f1')
 def test_synthetic_canonical730_loader_checks_pin_and_path(self):
  raw=P.post_bytes(self.doc());want=pin(raw)
  def protected(path,cap,pin=None,private=False):
   self.assertEqual(path,B.READER730_PATH);self.assertEqual(cap,20000);self.assertTrue(private)
   need(pin==want,'protected_pin');return raw
  p=NS(need=need,protected=protected,parse=P.parse,post_bytes=P.post_bytes,utc=P.utc)
  with patch.object(B,'READER730_PIN',want),patch.object(B.time,'time_ns',return_value=self.now):
   self.assertEqual(B._reader_metadata_basis(p,self.f),self.basis)
  with patch.object(B,'READER730_PIN',dict(want,sha256='0'*64)),patch.object(B.time,'time_ns',return_value=self.now):
   with self.assertRaisesRegex(ValueError,'protected_pin'):B._reader_metadata_basis(p,self.f)


class CurrentRead(unittest.TestCase):
 def setUp(self):
  helper=MetadataFour();helper.setUp();self.f=helper.f;self.basis=helper.basis
  # Construct original forty-step schema from the unchanged ten policy rows.
  trajectory=[]
  for phase in ('initial','clone','post_backup','commit'):
   for name,value in B.METADATA693.items():
    trajectory.append({'path':name,'phase':phase,'observed_ns':1793084000000000000,'value':dict(value)})
  old=B.EVENT/'R44_7EF_POSTSTOP675_FINALIZER_R1'
  prior={str(old/name):want for name,want in B.SOURCES690.items()}
  prior.update({str(old/'MAIN690.stderr.private'):B.TRACE690,str(old/'MAIN690.stdout.json'):pin(b''),str(B.EVENT/'R44_FINALIZER690_CALL_ONCE.json'):pin(b'synthetic marker')})
  self.doc={'observed_at':'2026-10-27T07:00:00Z','metadata_compatibility':{'kind':'EXACT_TEN_FORWARD_METADATA_NOT_RETROACTIVE_PROTECTION','basis693':B.METADATA693_PIN,'origin':'UNKNOWN','trajectory':trajectory,'prior690':prior}}
  self.before=copy.deepcopy(self.doc)
  latest={r['path']:r['value']for r in self.doc['metadata_compatibility']['trajectory']}
  self.values={name+s:dict(v)for name,row in self.f['physical'].items()for s,v in row.items()if v['exists']}
  self.values.update(latest);self.values.update(copy.deepcopy(self.basis));self.path=next(iter(self.basis));self.mutate=None
  self.now=1793084400000000000
  def lstat(path):
   v=self.values[str(path)];return NS(st_dev=v['dev'],st_ino=v['inode'],st_size=v['bytes'],st_mtime_ns=v['mtime_ns'],st_ctime_ns=v['ctime_ns'],st_mode=v.get('mode',33152),st_uid=v.get('uid',0 if str(path)==str(B.BASE/'consumer.sqlite3')else 65532),st_gid=v.get('gid',65532),st_nlink=v.get('nlink',1))
  def protected(path,*a,**k):
   if str(path).endswith('R44_FINALIZER690_CALL_ONCE.json'):return P.post_bytes({'at':'original','sources':B.SOURCES690,'kind':'NO_ACTUATOR_EVIDENCE_ONLY'})
   if str(path)==self.path and self.mutate:self.mutate(self.values[self.path])
   return b''
  self.p=NS(need=need,protected=protected,parse=P.parse,utc=P.utc)
  for obj,name,value in((Path,'lstat',lstat),(B.os.path,'lexists',lambda p:False),(B,'_reader_metadata_basis',lambda p,f:self.basis),(B.time,'time_ns',lambda:self.now)):
   x=patch.object(obj,name,value);x.start();self.addCleanup(x.stop)
 def test_actual_loop_checks_four_and_preserves_historical40(self):
  out=B._poststop675_metadata(self.p,self.doc,self.f)
  self.assertEqual(len(out['samples']),4);self.assertEqual(out['basis730'],B.READER730_PIN);self.assertEqual(self.doc,self.before)
  self.assertEqual({r['path']for r in out['samples']},B.READER730_PATHS)
 def test_stat_time_changes_inside_stream_refuses(self):
  self.mutate=lambda v:v.update(ctime_ns=v['ctime_ns']+1)
  with self.assertRaisesRegex(ValueError,'stream_stat_changed'):B._poststop675_metadata(self.p,self.doc,self.f)
 def test_stat_owner_changes_inside_stream_refuses(self):
  self.mutate=lambda v:v.update(uid=0)
  with self.assertRaisesRegex(ValueError,'stream_stat_changed'):B._poststop675_metadata(self.p,self.doc,self.f)
 def test_protected_content_hash_failure_propagates(self):
  def fail(v):raise ValueError('actual protected hash mismatch')
  self.mutate=fail
  with self.assertRaisesRegex(ValueError,'hash mismatch'):B._poststop675_metadata(self.p,self.doc,self.f)
 def test_prepared_root_uses_original_full_bridge(self):
  record={'actual_record':'AF6'}
  with patch.object(B,'_af5_current_root_bridge',return_value={'unchanged_guard':True})as guard:
   B._poststop675_metadata(self.p,self.doc,self.f,record);guard.assert_called_once_with(self.p,record)
 def test_original_root_bridge_refusal_propagates(self):
  with patch.object(B,'_af5_current_root_bridge',side_effect=ValueError('only_new_PREPARED_delta')):
   with self.assertRaisesRegex(ValueError,'PREPARED_delta'):B._poststop675_metadata(self.p,self.doc,self.f,{'actual_record':'AF6'})

if __name__=='__main__':unittest.main(verbosity=2)
