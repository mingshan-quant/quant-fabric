"""Fixed three existing artifacts; private committed fixtures, no field adoption."""
import ast,copy,hashlib,importlib.util,io,json,os,shutil,subprocess,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('application_builder',ROOT/'tools/build_engineering_delivery.py')
B=importlib.util.module_from_spec(spec);spec.loader.exec_module(B)
TEMPLATE='producer/windows_runtime/release_template.json'

class ApplicationBuild(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).parent);self.addCleanup(self.tmp.cleanup)
  self.repo=Path(self.tmp.name);self.git('init','-q','--object-format=sha1')
  for k,v in [('user.name','Synthetic'),('user.email','synthetic@example.invalid'),('gc.auto','0'),('maintenance.auto','false')]:self.git('config',k,v)
  self.marker=self.repo/'SOURCE_MUST_NOT_EXECUTE';self.source={};self.old={};self.mapping={t:p for mp in B.COST_APPLICATION_MAPS.values()for t,p in mp.items()}
  for target,path in self.mapping.items():
   body=('# fixed '+target+'\n').encode();self.source[target]=body
   self.old[target]=None if target in B.COST_APPLICATION_CREATES else('# old '+target+'\n').encode()
  self.deps={t:('# unchanged '+t+'\n').encode()for t in B.COST_APPLICATION_UNCHANGED}
  H=lambda b:hashlib.sha256(b).hexdigest()
  down=H(self.deps['producer/l0_downstream_selector_v2.py'])
  self.source['producer/l0_pair_selector_v1.py']=('BTC_V2_SHA256 = '+repr(down)+'\n').encode()
  self.source['producer/continuing_l0.py']=('RUNNER_SHA256 = "'+H(self.source['runner/research_item.py'])+'"\nDOWNSTREAM_SELECTOR_SHA256 = '+repr(down)+'\nPAIR_SELECTOR_SHA256 = '+repr(H(self.source['producer/l0_pair_selector_v1.py']))+'\n').encode()
  self.source['producer/l0_run_files_v1.py']=('PINS = '+repr({n:H(self.source.get('producer/'+n,self.deps.get('producer/'+n)))for n in ('supply_core.py','historical_research_v1.py','throughput.py')})+'\n').encode()
  self.rows={t:{'git_relative_path':p,'bytes':len(self.source[t]),'sha256':hashlib.sha256(self.source[t]).hexdigest(),
   'operation':'create_if_absent'if self.old[t]is None else'replace_cas','old_bytes':len(self.old[t])if self.old[t]else None,
   'old_sha256':hashlib.sha256(self.old[t]).hexdigest()if self.old[t]else None,'allow_same_bytes':True}for t,p in self.mapping.items()}
  self.template={'schema_version':2,'core_release_kind':B.COST_APPLICATION_RELEASE_KIND,'files':self.rows,
   'unchanged_dependencies':{t:{'git_relative_path':p,'bytes':len(self.deps[t]),'sha256':hashlib.sha256(self.deps[t]).hexdigest()}for t,p in B.COST_APPLICATION_UNCHANGED.items()}}
  for t,p in self.mapping.items():self.write(p,self.source[t])
  for t,p in B.COST_APPLICATION_UNCHANGED.items():self.write(p,self.deps[t])
  self.write('producer/windows_runtime/README.md',b'SYNTHETIC_NO_ADOPTION\n');self.write('producer/windows_runtime/STARTUP_ADOPTION.json',b'{"synthetic":true}\n')
  self.save_template();self.commit=self.save()
 def git(self,*args,input=None):
  return subprocess.check_output(['git','--no-replace-objects',*args],cwd=self.repo,input=input,stderr=subprocess.PIPE).decode().strip()
 def write(self,p,b):
  x=self.repo/p;x.parent.mkdir(parents=True,exist_ok=True);x.write_bytes(b)
 def save_template(self):self.write(TEMPLATE,B.raw_json(self.template))
 def save(self):self.git('add','-A');self.git('commit','-qm','synthetic test tree');return self.git('rev-parse','HEAD')
 def build(self,commit=None):
  c=commit or self.commit
  return {'producer_core_v1.zip':B.producer_core(self.repo,c),'cost_runtime_v1.zip':B.cost_runtime_component(self.repo,c),'l0_runtime_component_v1.zip':B.l0_runtime_component(self.repo,c)}
 def manifest(self,raw):
  with zipfile.ZipFile(io.BytesIO(raw))as z:return json.loads(z.read('CORE_MANIFEST.json'if'CORE_MANIFEST.json'in z.namelist()else'COMPONENT_MANIFEST.json'))
 def observed(self):return {**self.old,**self.deps}
 def rewrite_zip(self,raw,mutate):
  with zipfile.ZipFile(io.BytesIO(raw))as z:
   files={n:z.read(n)for n in z.namelist()};infos={i.filename:i for i in z.infolist()}
  mutate(files);out=io.BytesIO()
  with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED)as z:
   for n,b in files.items():z.writestr(infos[n],b)
  return out.getvalue()
 def test_exact_three_deterministic_disjoint_artifacts_and_companions(self):
  a=self.build();self.assertEqual(a,self.build());owned=[]
  for kind,name in B.COST_APPLICATION_ARTIFACTS.items():
   self.assertLessEqual(len(a[name]),50000);m=self.manifest(a[name]);self.assertEqual(m['source_commit'],self.commit)
   self.assertEqual(set(m['files']),set(B.COST_APPLICATION_MAPS[kind]));owned.extend(m['files'])
   self.assertEqual(set(m['required_companion_dependencies']),set(self.mapping)-set(m['files']))
   with zipfile.ZipFile(io.BytesIO(a[name]))as z:
    for t in m['files']:self.assertEqual(z.read(t),self.source[t])
    for info in z.infolist():self.assertEqual((info.date_time,info.create_system,info.external_attr>>16),((1980,1,1,0,0,0),3,0o100600))
  self.assertEqual(len(owned),22);self.assertEqual(len(set(owned)),22);self.assertEqual(owned.count('producer/loop.py'),1)
 def test_old_cas_absence_and_already_new_never_grants_adoption(self):
  a=self.build();v=B.cost_application_install_view(a,self.observed());self.assertFalse(v['field_adoption_authorized'])
  for t in self.mapping:self.assertEqual(v['actions'][t],'CREATE'if self.old[t]is None else'REPLACE_CAS')
  v=B.cost_application_install_view(a,{**self.source,**self.deps});self.assertEqual(set(v['actions'].values()),{'KEEP_IDENTICAL'})
 def test_unknown_old_preimage_and_unknown_absence_reject(self):
  a=self.build()
  for t in self.mapping:
   with self.subTest(t=t),self.assertRaisesRegex(ValueError,'unknown_field_preimage'):B.cost_application_install_view(a,{**self.observed(),t:b'UNKNOWN'})
  for t in self.deps:
   with self.subTest(t=t),self.assertRaisesRegex(ValueError,'field_dependency_changed'):B.cost_application_install_view(a,{**self.observed(),t:b'changed'})
 def test_unknown_template_old_pin_blocks_formal_build(self):
  r=self.rows['producer/loop.py'];r['old_bytes']=r['old_sha256']=None;self.save_template();c=self.save()
  for f in (B.producer_core,B.cost_runtime_component,B.l0_runtime_component):
   with self.assertRaisesRegex(ValueError,'unknown_old_preimage'):f(self.repo,c)
 def test_new_opt_in_never_recurses_to_old_core(self):
  self.template['core_base_source_commit']='b'*40;self.save_template();c=self.save()
  with self.assertRaisesRegex(ValueError,'must_not_fallback'):B.producer_core(self.repo,c)
 def test_single_package_or_mixed_commits_rejected(self):
  a=self.build()
  for n in a:
   with self.assertRaisesRegex(ValueError,'all_three'):B.cost_application_install_view({k:v for k,v in a.items()if k!=n},self.observed())
  self.write('producer/windows_runtime/README.md',b'new docs');c=self.save();other=self.build(c)
  with self.assertRaisesRegex(ValueError,'mixed_commit'):B.cost_application_install_view({**a,'cost_runtime_v1.zip':other['cost_runtime_v1.zip']},self.observed())
 def test_payload_or_required_companion_tamper_rejected(self):
  a=self.build();name='cost_runtime_v1.zip'
  bad=self.rewrite_zip(a[name],lambda f:f.__setitem__('producer/input_versions.py',b'changed'))
  with self.assertRaisesRegex(ValueError,'payload_pin'):B.cost_application_install_view({**a,name:bad},self.observed())
  def wrong(f):
   m=json.loads(f['COMPONENT_MANIFEST.json']);m['required_companion_dependencies']['producer/loop.py']['sha256']='0'*64;f['COMPONENT_MANIFEST.json']=B.raw_json(m)
  bad=self.rewrite_zip(a[name],wrong)
  with self.assertRaisesRegex(ValueError,'required_companion_pin'):B.cost_application_install_view({**a,name:bad},self.observed())
 def test_pending_runner_pin_is_rejected(self):
  t='producer/continuing_l0.py';raw=b'RUNNER_SHA256 = "'+b'0'*64+b'"\n';self.write(self.mapping[t],raw);self.rows[t].update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest());self.save_template();c=self.save()
  with self.assertRaisesRegex(ValueError,'hardpin_mismatch'):self.build(c)
 def test_dirty_files_and_git_replace_cannot_substitute_source(self):
  expected=self.build();self.write(self.mapping['producer/loop.py'],b'changed');later=self.save()
  subprocess.check_call(['git','replace',self.commit,later],cwd=self.repo,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  self.assertEqual(self.build(),expected);self.assertFalse(self.marker.exists())
 def test_regular_blob_and_declared_source_hash_required(self):
  t='producer/loop.py';p=self.repo/self.mapping[t];p.unlink();p.symlink_to('missing.fixture');c=self.save()
  with self.assertRaisesRegex(ValueError,'regular_blob'):self.build(c)
  p.unlink();self.write(self.mapping[t],b'changed');c=self.save()
  with self.assertRaisesRegex(ValueError,'source_pin'):self.build(c)
 def test_unchanged_dependency_means_exact_bytes_not_label(self):
  p=next(iter(B.COST_APPLICATION_UNCHANGED.values()));self.write(p,b'changed');c=self.save()
  with self.assertRaisesRegex(ValueError,'unchanged_dependency_pin'):self.build(c)
 def test_combined_zip_and_source_caps_enforced(self):
  for t in ('producer/loop.py','producer/consume_feedback.py'):
   raw=hashlib.shake_256(t.encode()).digest(40000);self.write(self.mapping[t],raw);self.rows[t].update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
  self.save_template();c=self.save()
  with self.assertRaisesRegex(ValueError,'artifact_bound'):B.producer_core(self.repo,c)
  self.write(self.mapping['producer/loop.py'],b'x'*50001);c=self.save()
  with self.assertRaisesRegex(ValueError,'source_bound'):B.producer_core(self.repo,c)
 def test_fixed_kind_paths_commit_no_arbitrary_loader(self):
  for c in ('HEAD','main','a'*39,None,True):
   with self.assertRaisesRegex(ValueError,'fixed_commit_required'):B.producer_core(self.repo,c)
  with self.assertRaisesRegex(ValueError,'fixed_component'):B._cost_application_component(self.repo,self.commit,'other')
  self.rows['producer/loop.py']['git_relative_path']='secret';self.save_template();c=self.save()
  with self.assertRaisesRegex(ValueError,'fixed_file_policy'):self.build(c)
 def test_zip_inflation_bound_and_operation_cannot_hide_behind_identical_bytes(self):
  a=self.build();name='cost_runtime_v1.zip'
  bad=self.rewrite_zip(a[name],lambda f:f.__setitem__('producer/input_versions.py',b'x'*50001))
  with self.assertRaisesRegex(ValueError,'member_bound_or_mode'):B.cost_application_install_view({**a,name:bad},self.observed())
  def invalid(f):
   m=json.loads(f['COMPONENT_MANIFEST.json']);m['files']['producer/input_versions.py']['operation']='arbitrary';f['COMPONENT_MANIFEST.json']=B.raw_json(m)
  bad=self.rewrite_zip(a[name],invalid)
  with self.assertRaisesRegex(ValueError,'fixed_operation'):B.cost_application_install_view({**a,name:bad},{**self.source,**self.deps})

 def test_all_active_hardpin_edges_reject_one_wrong_literal(self):
  closure={**self.source,**self.deps};B._cost_application_hardpins(closure)
  for path,name in [('producer/continuing_l0.py','DOWNSTREAM_SELECTOR_SHA256'),('producer/continuing_l0.py','PAIR_SELECTOR_SHA256'),('producer/l0_pair_selector_v1.py','BTC_V2_SHA256'),('producer/l0_run_files_v1.py','PINS')]:
   tree=ast.parse(closure[path]);node=next(n for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id==name for t in n.targets))
   value=ast.literal_eval(node.value)
   if isinstance(value,dict):value['supply_core.py']='0'*64
   else:value='0'*64
   node.value=ast.parse(repr(value),mode='eval').body;bad=ast.unparse(ast.fix_missing_locations(tree)).encode()
   with self.subTest(path=path,name=name),self.assertRaisesRegex(ValueError,'hardpin_mismatch'):B._cost_application_hardpins({**closure,path:bad})

class ActualRunnerCoupling(unittest.TestCase):
 def test_actual_cl_loader_requires_exact_cost_runner_before_import(self):
  from types import SimpleNamespace
  path=(ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer/continuing_l0.py'
  tree=ast.parse(path.read_bytes());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='_runner')
  pin=next(ast.literal_eval(n.value)for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='RUNNER_SHA256'for t in n.targets))
  runner=(ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'runner/research_item.py';body=runner.read_bytes()
  self.assertEqual(hashlib.sha256(body).hexdigest(),pin)
  # Execute only the existing loader function; the runner module itself is not executed.
  loader=SimpleNamespace(exec_module=lambda module:None);spec=SimpleNamespace(loader=loader);module=SimpleNamespace()
  util=SimpleNamespace(spec_from_file_location=lambda *args:spec,module_from_spec=lambda *args:module)
  F=SimpleNamespace(_path=lambda root,rel:root/rel,_file=lambda path:body)
  ns={'F':F,'L':SimpleNamespace(_hash=lambda b:hashlib.sha256(b).hexdigest()),'RUNNER_SHA256':pin,'importlib':SimpleNamespace(util=util)}
  exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),ns)
  root=(ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime"))
  with patch.object(util,'spec_from_file_location',wraps=util.spec_from_file_location)as opened:
   with patch.object(F,'_file',return_value=body+b' '),self.assertRaisesRegex(ValueError,'l0_runner_source_pin'):ns['_runner'](root)
   opened.assert_not_called()
   self.assertIs(ns['_runner'](root),module);opened.assert_called_once_with('qf_l0_original_runner',root/'runner/research_item.py')
  self.assertEqual(module.ROOT,str(root));self.assertIsNone(module.HISTORICAL_JOB)

class ActualCommittedArtifacts(unittest.TestCase):
 def test_current_commit_refuses_legacy_cost_source_pins(self):
  # Current R7 changes receipt storage without re-authorizing
  # the old R51 delivery template. Test the real current Git consumer refusal.
  head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip()
  for build in (B.producer_core,B.cost_runtime_component,B.l0_runtime_component):
   with self.subTest(builder=build.__name__),self.assertRaisesRegex(ValueError,'cost_application_source_(pin|bound)'):
    build(ROOT,head)

class FrozenR51CommittedArtifacts(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory(prefix='r7-frozen-r51-build-')
  cls.frozen=Path(cls.tmp.name)/'source'
  cls.head='9a8a0d9e997aa746c4d4348830675e5ceb3a0f0e'
  subprocess.check_call(['git','clone','-q','--no-hardlinks','--no-checkout',str(ROOT),str(cls.frozen)])
  subprocess.check_call(['git','--no-replace-objects','-C',str(cls.frozen),'checkout','-q','--detach',cls.head])
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def test_frozen_r51_commit_builds_all_three_coherent_artifacts(self):
  # Retain the original success assertions for their actual frozen R51
  # contract; they are additional history, not current R7 acceptance.
  frozen=self.frozen;head=self.head
  builders=(B.producer_core,B.cost_runtime_component,B.l0_runtime_component)
  for build in builders:
   first=build(frozen,head)
   self.assertEqual(first,build(frozen,head))
   self.assertLessEqual(len(first),50000)
   with zipfile.ZipFile(io.BytesIO(first)) as z:
    name='CORE_MANIFEST.json' if 'CORE_MANIFEST.json' in z.namelist() else 'COMPONENT_MANIFEST.json'
    self.assertEqual(json.loads(z.read(name))['source_commit'],head)

if __name__=='__main__':unittest.main(verbosity=2)
