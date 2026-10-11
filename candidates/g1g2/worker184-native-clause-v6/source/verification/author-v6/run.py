from pathlib import Path
import ast,hashlib,importlib,io,itertools,json,os,sys,unittest
from unittest.mock import patch
B=Path(__file__).absolute().parents[2];sys.dont_write_bytecode=True
D=B/'candidate/runtime/d_claimed_shared_preserving_r6';old=B/'verification/d-claimed-shared-preserving-source-snapshot-r3/install'
sys.path[:0]=[str(D),str(old)]
n=importlib.import_module('qf_d_project_native_pages_diagnostic_v6');health=importlib.import_module('qf_freqtrade_candidate_health')
sha=hashlib.sha256(Path(n.__file__).read_bytes()).hexdigest()
class Cases(unittest.TestCase):
 def info(self,**kw):
  value=dict(directory=False,reparse=False,delete_pending=False,links=1,allocated_bytes=4096);value.update(kw);return value
 def test_same_acceptance_over_all_five_clause_combinations(self):
  checked=0
  for directory,reparse,deleted,links,allocated in itertools.product((False,True),(False,True),(False,True),(0,1,2),(0,4096,-1,True,1.5,None)):
   i=self.info(directory=directory,reparse=reparse,delete_pending=deleted,links=links,allocated_bytes=allocated)
   expected=not i['reparse'] and not i.get('delete_pending',False) and (i['directory'] or i['links']==1) and type(i['allocated_bytes']) is int and i['allocated_bytes']>=0
   try:n.object_allocation_guard(i);actual=True
   except ValueError:actual=False
   self.assertEqual(actual,expected);checked+=1
  self.assertEqual(checked,144)
 def test_ten_specific_first_clause_codes_and_original_wire(self):
  cases=[]
  for directory,kind in ((False,'NON_DIRECTORY'),(True,'DIRECTORY')):
   for kw,suffix in ((dict(reparse=True),'reparse_FORBIDDEN'),(dict(delete_pending=True),'delete_pending_FORBIDDEN'),(dict(allocated_bytes=True),'allocation_type_UNKNOWN'),(dict(allocated_bytes=-1),'allocation_negative_UNKNOWN')):
    cases.append((self.info(directory=directory,**kw),'native_object_'+kind+'_'+suffix))
  cases.append((self.info(links=2),'native_object_NON_DIRECTORY_links_MULTIPLE_FORBIDDEN'))
  cases.append((self.info(links=0),'native_object_NON_DIRECTORY_links_ZERO_UNQUALIFIED'))
  for info,code in cases:
   with self.assertRaises(ValueError) as caught:n.object_allocation_guard(info)
   self.assertEqual(str(caught.exception),code)
   envelope=n.safe_child_failure('CHILD_NATIVE','directory',sha,caught.exception)
   self.assertEqual(envelope['predicate'],code)
   self.assertEqual(set(envelope),{'schema','stage','operation','source_sha256','predicate','exception_class','raw_error_exported'})
   reply=dict(returncode=1,timeout=False,tree_exit_confirmed=True,_stdout_full=json.dumps(envelope),_stderr_full='PRIVATE NEVER EXPORT')
   with patch.object(health,'bounded_process',return_value=reply),patch.dict(os.environ,{'SystemRoot':r'C:\Windows'}):
    with self.assertRaises(n.NativePageFailure) as outer:n.NativePages('temp',[r'D:\root']).call('directory',path=r'D:\root\leaf')
   receipt=n.native_failure_projection(outer.exception)
   self.assertEqual(receipt['child']['predicate'],code);self.assertEqual(receipt['root_ordinal'],0)
   self.assertNotIn('PRIVATE',json.dumps(receipt));self.assertEqual(receipt['source_recheck'],'MATCH')
 def test_first_guard_preserved_not_later_derived_alias(self):
  with self.assertRaisesRegex(ValueError,'NON_DIRECTORY_reparse_FORBIDDEN'):
   n.object_allocation_guard(self.info(reparse=True,delete_pending=True,links=2,allocated_bytes=-1))
 def test_directory_original_link_exemption_and_zero_current_allocation(self):
  for links in (0,1,2):n.object_allocation_guard(self.info(directory=True,links=links,allocated_bytes=0))
 def test_non_directory_links_zero_or_two_refused_neither_proven_alias(self):
  for links in (0,2):
   with self.assertRaisesRegex(ValueError,'links_'+('ZERO_UNQUALIFIED' if links==0 else 'MULTIPLE_FORBIDDEN')):n.object_allocation_guard(self.info(links=links))
 def test_missing_required_original_field_still_refuses(self):
  i=self.info();del i['allocated_bytes']
  with self.assertRaisesRegex(ValueError,'required_field_MISSING'):n.object_allocation_guard(i)
 def test_native_field_unknown_types_are_finite_refusals(self):
  for value,code in ((None,'info_shape_UNKNOWN'),({'directory':False},'required_field_MISSING'),
      (self.info(directory=1),'directory_type_UNKNOWN'),(self.info(reparse=0),'reparse_type_UNKNOWN'),
      (self.info(delete_pending=None),'delete_pending_type_UNKNOWN'),(self.info(links=True),'NON_DIRECTORY_links_type_UNKNOWN'),(self.info(links=-1),'NON_DIRECTORY_links_negative_UNKNOWN')):
   with self.assertRaisesRegex(ValueError,code):n.object_allocation_guard(value)
 def test_private_text_not_new_fixed_code(self):
  p=n.safe_child_failure('CHILD_NATIVE','directory',sha,ValueError('PRIVATE path token'))
  self.assertEqual(p['predicate'],'D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION');self.assertNotIn('PRIVATE',json.dumps(p))
 def test_three_new_runtime_imports_and_insert_selector_match(self):
  for p in D.glob('*.py'):ast.parse(p.read_bytes())
  insert=(D/'qf_d_ft2026_8_preflight_diagnostic_insert_v6.py').read_text()
  self.assertIn('original_ft2026_8_claimed_source_preflight_v6_shared180',insert)
  self.assertIn('qf_d_ft2026_8_unadopted_preflight_v6',insert)
  for p in D.glob('*.py'):self.assertNotIn('_v5',p.read_text())
blocked=[]
def audit(event,args):
 if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn','os.fork','ctypes.dlopen','sqlite3.connect'):
  blocked.append(event);raise RuntimeError('forbidden_effect')
sys.addaudithook(audit)
out=io.StringIO();r=unittest.TextTestRunner(stream=out,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases));here=Path(__file__).parent
v=dict(schema='native_object_clause_v6_author_r1',tests_run=r.testsRun,failures=len(r.failures),errors=len(r.errors),native_source_sha256=sha,blocked=blocked,Windows=False,real_child_executed=False,actual183_cause_proven=False,Provider_calls=0,network_calls=0,guard_acceptance_combinations=144,new_clause_codes=10,unknown_shape_codes=7)
(here/'RESULTS.json').write_text(json.dumps(v,indent=2)+'\n');(here/'unittest.txt').write_text(out.getvalue());print(json.dumps(v));print(out.getvalue());sys.exit(not r.wasSuccessful())
