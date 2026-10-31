"""Standalone historical evidence API; fixtures are not entry/Drive activation."""
from pathlib import Path
import ast,importlib.util,json,os,shutil,subprocess,tempfile,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('sop_authority',ROOT/'tools/r53_sop_authority.py')
A=importlib.util.module_from_spec(spec);spec.loader.exec_module(A)

def copy_fixture(root):
 for name in (A.R53_AUTHORITY_RECEIPT,A.R53_AUTHORITY_BINDING,A.R53_COLD_READ,A.R53_POINTER_RAW):
  p=root/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,p)
 fixed=subprocess.check_output(['git','-C',str(ROOT),'show',A.R53_FIXED_COMMIT+':SOP.md'])
 parts=fixed.split(b'\n\n',2)
 (root/'SOP.md').write_bytes(parts[0]+b'\n\n'+A.R53_HEADER_CANDIDATE.encode()+b'\n\n'+parts[2])
 subprocess.run(['git','init','--quiet',str(root)],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 objects=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','--path-format=absolute','--git-path','objects']).decode().strip()
 (root/'.git/objects/info/alternates').write_text(objects+'\n',encoding='utf-8')
 (root/'.git/refs/tags'/A.R53_FIXED_TAG).write_text(subprocess.check_output(['git','-C',str(ROOT),'rev-parse','refs/tags/'+A.R53_FIXED_TAG]).decode('utf-8'),encoding='utf-8')

class HistoricalSopAuthority(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name)/'repo';copy_fixture(self.root)
 def mutate(self,name,change):
  p=self.root/name;old=p.read_bytes()
  try:p.write_bytes(change(old.decode('utf-8')).encode('utf-8'));return A.inspect(self.root)
  finally:p.write_bytes(old)
 def test_original_effective_cutover_cannot_be_replaced_by_a_template(self):
   self.assertIn('r53_effective_authority_original_evidence',self.mutate(A.R53_AUTHORITY_RECEIPT,lambda s:s.replace('GIT_SOP_SINGLE_CANONICAL_AUTHORITY_EFFECTIVE','NOT_RUN'))['issues'])

 def test_one_character_sop_drift_is_unpublished_not_current(self):
   r=self.mutate('SOP.md',lambda s:s.replace('原Mission','原MissioN',1))
   self.assertIn('sop_unpublished_amendment_claimed_current',r['issues'])
   self.assertNotEqual(r['authority_phase'],'GIT_SINGLE_CANONICAL_EFFECTIVE')

 def test_actual_tag_object_chain_is_required(self):
   with tempfile.TemporaryDirectory()as td:
    root=Path(td)/'repo';copy_fixture(root)
    (root/'.git/refs/tags'/A.R53_FIXED_TAG).write_text(A.R53_FIXED_COMMIT+'\n',encoding='utf-8')
    r=A.inspect(root)
    self.assertIn('r53_effective_authority_original_evidence',r['issues'])
    self.assertNotEqual(r['authority_phase'],'GIT_SINGLE_CANONICAL_EFFECTIVE')

 def test_original_cold_pointer_and_review_subject_are_all_required(self):
   for name,change in ((A.R53_COLD_READ,lambda s:s+'\n'),(A.R53_POINTER_RAW,lambda s:s+'\n'),(A.R53_AUTHORITY_BINDING,lambda s:s.replace('7f26ebce75ca55fa238c2feed9891696c9d478c2935605f2d2bcc8a672cc1110','0'*64))):
    with self.subTest(name=name):
     self.assertIn('r53_effective_authority_original_evidence',self.mutate(name,change)['issues'])

 def test_original_receipt_dict_shape_refuses_without_traceback(self):
   for value in ('[]','null','"x"'):
    with self.subTest(value=value):
     r=self.mutate(A.R53_AUTHORITY_RECEIPT,lambda _:value)
     self.assertFalse(r['ok']);self.assertIn('r53_effective_authority_original_evidence',r['issues'])

 def test_historical_business_status_is_strict_false_int_zero_not_started(self):
   cases=(('runtime_or_producer_adopted',True),('migration_deliveries_accepted',1),
     ('migration_deliveries_accepted',False),('observation_24h','STARTED'))
   for key,value in cases:
    def changed(text):
     receipt=json.loads(text);receipt[key]=value;return json.dumps(receipt)
    with self.subTest(key=key,value=value):
     self.assertIn('r53_effective_authority_original_evidence',self.mutate(A.R53_AUTHORITY_RECEIPT,changed)['issues'])

 def test_original_receipt_single_byte_or_same_schema_superset_refuses(self):
   for change in (lambda s:s+'\n',lambda s:s.replace('19:03:35','19:03:36'),
     lambda s:json.dumps(dict(json.loads(s),fixed_sop_bytes=16368))):
    self.assertIn('r53_effective_authority_original_evidence',self.mutate(A.R53_AUTHORITY_RECEIPT,change)['issues'])

 def test_binding_schema_shape_and_unknown_fields_refuse(self):
   for text in ('[]','null','"x"',json.dumps(dict(json.loads((self.root/A.R53_AUTHORITY_BINDING).read_text(encoding='utf-8')),unknown=True))):
    with self.subTest(text=text):
     self.assertIn('r53_effective_authority_original_evidence',self.mutate(A.R53_AUTHORITY_BINDING,lambda _:text)['issues'])

 def test_binding_original_and_historical_r6_identity_are_exact(self):
   for key,value in (('schema','qf.r53.sop-authority-switch-binding.v1'),
     ('original_receipt_path','docs/sop/UNKNOWN.json'),('original_receipt_bytes',True),
     ('original_receipt_sha256','0'*64),('fixed_sop_bytes',16369),
     ('fixed_sop_sha256','0'*64),('cold_read_receipt_path','docs/sop/UNKNOWN.json'),
     ('drive_pointer_path','docs/sop/UNKNOWN.md'),('historical_r6_review_receipt_sha256','0'*64),
     ('historical_r6_review_input_sources_sha256','0'*64),
     ('historical_r6_review_receipt_path','docs/reviews/r53/entry-authority-data-opus-high-r1/review-receipt.json')):
    def changed(text):
     binding=json.loads(text);binding[key]=value;return json.dumps(binding)
    with self.subTest(key=key,value=value):
     self.assertIn('r53_effective_authority_original_evidence',self.mutate(A.R53_AUTHORITY_BINDING,changed)['issues'])

 def test_historical_receipt_never_counts_as_current_change_review(self):
   r=A.inspect(self.root)
   self.assertTrue(r['ok'],r['issues']);self.assertFalse(r['authority_binding']['current_change_review_verified'])
   self.assertEqual(r['authority_binding']['historical_r6_review_subject_sha256'],'7f26ebce75ca55fa238c2feed9891696c9d478c2935605f2d2bcc8a672cc1110')
   self.assertNotIn('review_subject_sha256',r['authority_binding'])

 def test_candidate_header_is_pending_not_new_fixed_blob_evidence(self):
   r=A.inspect(self.root)
   self.assertEqual(r['authority_phase'],'HEADER_PUBLICATION_PENDING');self.assertFalse(r['entry_step0_complete'])
   self.assertEqual(r['header_publication_status'],'PENDING_NEW_FIXED_TAG_COLD_READ_AND_DRIVE_FULL_READBACK')
   fixed=subprocess.check_output(['git','-C',str(self.root),'show',A.R53_FIXED_COMMIT+':SOP.md'])
   current=(self.root/'SOP.md').read_bytes();self.assertNotEqual(fixed,current)
   self.assertEqual(fixed.split(b'\n\n',2)[2],current.split(b'\n\n',2)[2])
   self.assertIn('sop_unpublished_amendment_claimed_current',self.mutate('SOP.md',lambda s:s.replace('状态按同版回证核定','已经现役无须回证'))['issues'])

 def test_historical_fixed_blob_does_not_claim_new_entry_activation(self):
   fixed=subprocess.check_output(['git','-C',str(self.root),'show',A.R53_FIXED_COMMIT+':SOP.md']).decode()
   r=self.mutate('SOP.md',lambda _:fixed)
   self.assertEqual(r['authority_phase'],'GIT_SINGLE_CANONICAL_EFFECTIVE');self.assertFalse(r['entry_step0_complete'])

 def test_header_status_is_derived_for_pending_historical_and_failed(self):
   self.assertEqual(A.inspect(self.root)['header_publication_status'],'PENDING_NEW_FIXED_TAG_COLD_READ_AND_DRIVE_FULL_READBACK')
   fixed=subprocess.check_output(['git','-C',str(self.root),'show',A.R53_FIXED_COMMIT+':SOP.md']).decode()
   self.assertEqual(self.mutate('SOP.md',lambda _:fixed)['header_publication_status'],'NO_HEADER_CANDIDATE')
   r=self.mutate(A.R53_AUTHORITY_RECEIPT,lambda _:'[]')
   self.assertEqual(r['authority_phase'],'UNKNOWN_UNVERIFIED');self.assertEqual(r['header_publication_status'],'UNKNOWN')

 def test_git_environment_cannot_make_archive_a_published_clone(self):
   gitdir=subprocess.check_output(['git','-C',str(self.root),'rev-parse','--absolute-git-dir']).decode().strip()
   with tempfile.TemporaryDirectory()as td:
    root=Path(td)/'repo';copy_fixture(root);shutil.rmtree(root/'.git')
    injected=dict(os.environ,GIT_DIR=gitdir,GIT_WORK_TREE=str(root))
    probe=subprocess.run(['git','-C',str(root),'rev-parse','--show-toplevel'],env=injected,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    self.assertEqual(probe.returncode,0);self.assertEqual(Path(probe.stdout.decode().strip()).resolve(),root.resolve())
    with patch.dict(os.environ,injected,clear=True):r=A.inspect(root)
    self.assertFalse(r['ok']);self.assertIn('r53_effective_authority_original_evidence',r['issues'])
    self.assertEqual(r['authority_phase'],'UNKNOWN_UNVERIFIED')
    print('GIT_ENV_ARCHIVE_PROBE rc='+str(probe.returncode)+' raw_top='+probe.stdout.decode().strip()+' sanitized='+r['authority_phase'],flush=True)
 def test_historical_mode_does_not_treat_unpublished_current_bytes_as_authority(self):
  before=A.inspect_historical(self.root)
  self.assertTrue(before['ok'],before['issues'])
  (self.root/'SOP.md').write_bytes(b'# Unpublished revision\n\nChanged header and rules.\n')
  r=A.inspect_historical(self.root)
  self.assertEqual(r,before)
  self.assertEqual(r['authority_phase'],'HISTORICAL_RECEIPT_GIT_SINGLE_CANONICAL')
  self.assertEqual(r['authority_evidence_basis'],'OFFLINE_HISTORICAL')
  self.assertIsNone(r['authority_binding']['current_sop_sha256'])
  self.assertEqual(r['header_publication_status'],'NOT_EVALUATED_HISTORICAL_ONLY')
  for key in ('entry_step0_complete','business_or_consumer_adoption','online_link_readback_verified'):
   self.assertIs(r[key],False)
  current=A.inspect(self.root)
  self.assertFalse(current['ok'])
  self.assertIn('sop_unpublished_amendment_claimed_current',current['issues'])
  self.assertFalse(current['entry_step0_complete'])
 def test_tracked_python_has_only_exact_authorized_historical_consumer(self):
  marker='r53_sop_authority'
  def mentions_api(text):
   for node in ast.walk(ast.parse(text)):
    if isinstance(node,ast.Import):
     if any(marker in alias.name.split('.')for alias in node.names):return True
    elif isinstance(node,ast.ImportFrom):
     if marker in (node.module or '').split('.')or any(alias.name==marker for alias in node.names):return True
    elif isinstance(node,ast.Constant)and isinstance(node.value,str)and marker in node.value:return True
   return False
  for source in ('import tools.r53_sop_authority as a',
    'from tools.r53_sop_authority import inspect','from tools import r53_sop_authority',
    'importlib.util.spec_from_file_location("alias", "tools/r53_sop_authority.py")'):
   with self.subTest(source=source):self.assertTrue(mentions_api(source))
  self.assertFalse(mentions_api('import json\nvalue="unrelated"'))
  tracked=subprocess.check_output(['git','-C',str(ROOT),'ls-files','-z','--','*.py']).decode('utf-8').split('\0')
  excluded={'tools/r53_sop_authority.py','tests/test_r53_sop_authority.py'}
  scanned=[name for name in tracked if name and name not in excluded]
  self.assertTrue(scanned)
  found=[name for name in scanned if mentions_api((ROOT/name).read_text(encoding='utf-8'))]
  self.assertEqual(found,['tools/validate_current_entry.py'],'unexpected historical consumer: '+repr(found))
  consumer=ast.parse((ROOT/found[0]).read_text(encoding='utf-8'))
  calls=[node.func.attr for node in ast.walk(consumer)if isinstance(node,ast.Call)
    and isinstance(node.func,ast.Attribute)and isinstance(node.func.value,ast.Name)
    and node.func.value.id=='_sop_api']
  self.assertEqual(calls,['inspect_historical'])
 def test_missing_or_symlink_source_and_oversize_sop_refuse(self):
  p=self.root/'SOP.md';p.unlink()
  self.assertFalse(A.inspect(self.root)['ok'])
  p.symlink_to(ROOT/'SOP.md');self.assertFalse(A.inspect(self.root)['ok']);p.unlink()
  p.write_bytes(b'x'*32769);self.assertFalse(A.inspect(self.root)['ok'])
 def test_git_timeout_refuses_and_does_not_retry(self):
  with patch.object(A.subprocess,'check_output',side_effect=subprocess.TimeoutExpired('git',5))as command:
   r=A.inspect(self.root)
  self.assertEqual(command.call_count,1)
  self.assertEqual(r['authority_phase'],'UNKNOWN_UNVERIFIED');self.assertFalse(r['ok'])
  self.assertIn('r53_effective_authority_original_evidence',r['issues'])
 def test_all_inherited_git_variables_are_removed_from_actual_call(self):
  real=subprocess.check_output;seen=[]
  def inspect_env(argv,**kw):
   seen.append(kw['env'])
   self.assertEqual({k for k in kw['env']if k.startswith('GIT_')},{'GIT_CONFIG_NOSYSTEM','GIT_CONFIG_GLOBAL'})
   return real(argv,**kw)
  with patch.dict(os.environ,{'GIT_DIR':'wrong','GIT_OBJECT_DIRECTORY':'wrong','GIT_ALTERNATE_OBJECT_DIRECTORIES':'wrong','GIT_CONFIG_COUNT':'1'}),patch.object(A.subprocess,'check_output',side_effect=inspect_env):
   r=A.inspect(self.root)
  self.assertTrue(r['ok'],r['issues']);self.assertGreater(len(seen),1)
 def test_source_reader_rejects_unsafe_relative_path(self):
  for name in ('../SOP.md','/SOP.md','docs/../SOP.md','docs//SOP.md','docs:SOP.md','docs\\SOP.md'):
   with self.subTest(name=name),self.assertRaises(ValueError):A.source_file(self.root,name)
 def test_basis_is_historical_offline_and_never_current_review(self):
  r=A.inspect(self.root)
  self.assertTrue(r['ok'],r['issues'])
  self.assertEqual(r['authority_evidence_basis'],'OFFLINE_HISTORICAL')
  self.assertEqual(r['authority_binding']['authority_basis'],'OFFLINE_HISTORICAL')
  self.assertFalse(r['authority_binding']['current_change_review_verified'])
  self.assertEqual(r['authority_binding']['reviewed_source_commit'],'fe52b78e02d7315757b92112298f2ccb2a58b929')
  self.assertTrue(r['authority_binding']['reviewed_SOP_equals_fixed_SOP'])
 def test_reviewed_source_sop_must_equal_fixed_tag_blob(self):
  real=subprocess.check_output;seen=[]
  def wrong_blob(argv,**kw):
   raw=real(argv,**kw)
   if argv[-1]==A.R53_REVIEWED_SOURCE+':SOP.md':
    seen.append(argv);return raw+b'\n'
   return raw
  with patch.object(A.subprocess,'check_output',side_effect=wrong_blob):r=A.inspect(self.root)
  self.assertEqual(len(seen),1);self.assertFalse(r['ok'])
  self.assertEqual(r['authority_phase'],'UNKNOWN_UNVERIFIED')
 def test_original_receipt_read_once_hash_and_parse_same_bytes(self):
  real=A.source_file;reads=[]
  def once(root,name,*args):
   if name==A.R53_AUTHORITY_RECEIPT:reads.append(name)
   return real(root,name,*args)
  with patch.object(A,'source_file',side_effect=once):r=A.inspect(self.root)
  self.assertTrue(r['ok'],r['issues']);self.assertEqual(reads,[A.R53_AUTHORITY_RECEIPT])
 def test_invalid_utf8_and_deep_json_refuse_without_traceback(self):
  p=self.root/A.R53_AUTHORITY_BINDING;original=p.read_bytes()
  try:
   for raw in (b'\xff',b'['*1005+b']'*1005):
    with self.subTest(raw_size=len(raw)):
     p.write_bytes(raw);r=A.inspect(self.root)
     self.assertFalse(r['ok']);self.assertEqual(r['authority_phase'],'UNKNOWN_UNVERIFIED')
   p.write_bytes(original)
   for entry in (A.inspect,A.inspect_historical):
    with self.subTest(entry=entry.__name__),patch.object(A.json,'loads',side_effect=RecursionError('controlled parser recursion'))as command:
     r=entry(self.root)
     command.assert_called_once()
     self.assertFalse(r['ok']);self.assertEqual(r['authority_phase'],'UNKNOWN_UNVERIFIED')
     for key in ('entry_step0_complete','business_or_consumer_adoption','online_link_readback_verified'):
      self.assertIs(r[key],False)
  finally:p.write_bytes(original)
 def test_real_linked_worktree_outside_gitdir_is_accepted(self):
  command=['git','-C',str(self.root)]
  subprocess.run(command+['add','--all'],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  subprocess.run(command+['-c','user.name=fixture','-c','user.email=fixture@example.invalid','commit','--quiet','-m','controlled fixture'],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  linked=Path(self.temp.name)/'linked'
  subprocess.run(command+['worktree','add','--detach',str(linked),'HEAD'],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  self.assertTrue((linked/'.git').is_file());self.assertFalse((linked/'.git').is_dir())
  r=A.inspect(linked)
  self.assertTrue(r['ok'],r['issues']);self.assertEqual(r['authority_binding']['repository_layout'],'LINKED_WORKTREE')
  self.assertFalse(r['entry_step0_complete'])
 def test_subject_parsed_commit_and_sop_after_must_match_fixed_release(self):
  # The original object is immutable/hash-checked; inject a parsed-object
  # fault here to exercise these semantic guards independently of that hash.
  real=json.loads
  cases=(('reviewed_commit','0'*40),('sop_sha256','0'*64),('sop_bytes',True),('sop_mode','100755'))
  for field,value in cases:
   seen=[]
   def wrong_subject(raw,*args,**kwargs):
    result=real(raw,*args,**kwargs)
    if type(result)is dict and result.get('schema')=='qf.r53.native-review-subject.v1':
     seen.append(field)
     if field=='reviewed_commit':result[field]=value
     else:result['changes']['SOP.md']['after'][{'sop_sha256':'sha256','sop_bytes':'bytes','sop_mode':'mode'}[field]]=value
    return result
   with self.subTest(field=field),patch.object(A.json,'loads',side_effect=wrong_subject):r=A.inspect(self.root)
   self.assertEqual(seen,[field]);self.assertFalse(r['ok']);self.assertEqual(r['authority_phase'],'UNKNOWN_UNVERIFIED')
 def test_historical_interface_does_not_read_or_activate_current_sop(self):
  (self.root/'SOP.md').unlink()
  real=A.source_file;seen=[]
  def observe(root,name,*args):
   seen.append(name);return real(root,name,*args)
  with patch.object(A,'source_file',side_effect=observe):r=A.inspect_historical(self.root)
  self.assertTrue(r['ok'],r['issues']);self.assertNotIn('SOP.md',seen)
  self.assertEqual(seen.count(A.R53_AUTHORITY_RECEIPT),1)
  self.assertEqual(r['authority_phase'],'HISTORICAL_RECEIPT_GIT_SINGLE_CANONICAL')
  self.assertIsNone(r['authority_binding']['current_sop_sha256'])
  self.assertEqual(r['authority_evidence_basis'],'OFFLINE_HISTORICAL')
  self.assertEqual(r['header_publication_status'],'NOT_EVALUATED_HISTORICAL_ONLY')
  for key in ('entry_step0_complete','business_or_consumer_adoption','online_link_readback_verified'):
   self.assertIs(r[key],False)
 def test_historical_interface_keeps_original_integrity_guard(self):
  p=self.root/A.R53_AUTHORITY_RECEIPT;p.write_bytes(p.read_bytes()+b'\n')
  r=A.inspect_historical(self.root)
  self.assertFalse(r['ok']);self.assertEqual(r['authority_phase'],'UNKNOWN_UNVERIFIED')
  self.assertFalse(r['entry_step0_complete'])
 def test_foreign_primary_gitfile_redirect_is_not_linked_worktree(self):
  archive=Path(self.temp.name)/'archive';copy_fixture(archive);shutil.rmtree(archive/'.git')
  (archive/'.git').write_bytes(('gitdir: '+str(self.root/'.git')+'\n').encode('utf-8'))
  raw=subprocess.check_output(['git','-C',str(archive),'rev-parse','--show-toplevel'])
  self.assertEqual(Path(raw.decode('utf-8').strip()).resolve(),archive.resolve())
  r=A.inspect_historical(archive)
  self.assertFalse(r['ok']);self.assertEqual(r['authority_phase'],'UNKNOWN_UNVERIFIED')
if __name__=='__main__':unittest.main(verbosity=2)
