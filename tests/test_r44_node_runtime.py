"""Node preparation fixtures; no pairing, real installation, daemon or secret use."""
from pathlib import Path
import importlib.util,json,unittest,tempfile,os,subprocess,sys,shutil
HERE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('node_runtime',HERE/'producer/node_runtime_v1.py');N=importlib.util.module_from_spec(spec);spec.loader.exec_module(N)
class Node(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.r=Path(self.t.name).resolve();self.p=self.r/'node.json';self.v={'schema_version':1,'node_id':'mini-pending-pairing','platform':'darwin','root':'/var/lib/qf_thin','python':'/opt/qf/bin/python3','data_dir':'/var/lib/qf_thin/data'};self.put()
 def tearDown(self):self.t.cleanup()
 def put(self):self.p.write_text(json.dumps(self.v))
 def test_example_gives_existing_loop_argv_without_execution(self):
  p=N.execution_plan(N.load_node(self.p));self.assertEqual(p['execution'],'NOT_STARTED');self.assertFalse(p['old_worker214_migrated']);self.assertEqual(p['argv'][-1],'--resident');self.assertEqual(p['environment']['QF_THIN_ROOT'],self.v['root'])
 def test_preparation_plan_never_inherits_retired_producer_identity(self):
  p=N.execution_plan(N.load_node(self.p));self.assertEqual(p['producer_id'],'UNKNOWN');self.assertEqual(p['required_producer_id'],'research-01');self.assertEqual(p['pairing'],'RESEARCH_01_REQUIRED');self.assertNotIn('local-01-qfthin',json.dumps(p));self.assertEqual(p['old_R41_history'],'SOURCE_CHANGED_MANIFESTS_REQUIRE_REVIEW_NO_AUTOMATIC_REBIND')
 def test_local_config_accepts_budget_and_rejects_invalid_quantity(self):
  self.v.update(schema_version=2,runtime_root='/qf/runtime',input_version='a'*64,
   container_resources=dict(memory_bytes=8*1024**3,nano_cpus=4_500_000_000));self.put()
  self.assertEqual(N.load_node(self.p),self.v)
  for field,value in [('memory_bytes',True),('memory_bytes',0),('nano_cpus',0),('nano_cpus',float('inf'))]:
   old=self.v['container_resources'][field];self.v['container_resources'][field]=value;self.put()
   with self.subTest(field=field,value=value),self.assertRaisesRegex(ValueError,'container_resources'):N.load_node(self.p)
   self.v['container_resources'][field]=old
 def test_extra_secret_or_unknown_fields_rejected(self):
  self.v['token']='FICTIONAL-NOT-A-SECRET';self.put()
  with self.assertRaisesRegex(ValueError,'node_schema'):N.load_node(self.p)
 def test_relative_traversal_platform_and_boolean_schema_rejected(self):
  for k,x in [('root','relative'),('data_dir','/a/../b'),('platform','unknown'),('schema_version',True)]:
   old=self.v[k];self.v[k]=x;self.put()
   with self.assertRaises(ValueError):N.load_node(self.p)
   self.v[k]=old
 def test_retired_windows_node_rejected_before_preparation(self):
  self.v.update(platform='windows',root='D:\\qf_thin',python='C:\\qf-ft9\\python.exe',data_dir='D:\\qf_thin\\data');self.put()
  with self.assertRaisesRegex(ValueError,'node_identity_shape'):N.load_node(self.p)
 def test_duplicate_and_over_limit_config_rejected(self):
  self.p.write_text('{"schema_version":1,"schema_version":1}')
  with self.assertRaisesRegex(ValueError,'duplicate_node_field'):N.load_node(self.p)
  self.p.write_text('x'*8193)
  with self.assertRaisesRegex(ValueError,'node_config_regular_bound'):N.load_node(self.p)
 def test_physical_paths_and_frozen_datadir_must_match(self):
  root=self.r/'qf';data=root/'data';data.mkdir(parents=True);(root/'config').mkdir();py=self.r/'python';py.write_text('test-fixture-no-execution');cfg=root/'config/qfthin_bt.json';cfg.write_text(json.dumps({'datadir':str(data)}));self.v.update(platform='windows'if os.name=='nt'else'darwin'if sys.platform=='darwin'else'linux',root=str(root),python=str(py),data_dir=str(data));self.put()
  self.assertEqual(N.load_node(self.p,require_paths=True),self.v);cfg.write_text(json.dumps({'datadir':'/different/frozen/input'}))
  with self.assertRaisesRegex(ValueError,'node_data_binding_not_overridden'):N.load_node(self.p,require_paths=True)
 def test_symlink_config_rejected(self):
  other=self.r/'linked.json';other.symlink_to(self.p)
  with self.assertRaisesRegex(ValueError,'node_config_regular_bound'):N.load_node(other)
 def git(self,*args):
  env=dict(os.environ,GIT_AUTHOR_NAME='Node synthetic fixture',GIT_COMMITTER_NAME='Node synthetic fixture',GIT_AUTHOR_EMAIL='fixture@invalid',GIT_COMMITTER_EMAIL='fixture@invalid');return subprocess.check_output(['git','-C',str(self.r),*args],env=env,text=True).strip()
 def source_fixture(self):
  for n in N.SOURCE_FILES:
   p=self.r/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((HERE/n).read_bytes()if (HERE/n).is_file()else b'# bounded synthetic source\n')
  p=self.r/N.SOURCE_DIRS[0]/'loop.py';p.parent.mkdir(parents=True,exist_ok=True);p.write_text('# synthetic loop\n')
  self.git('init','-q');self.git('add','.');self.git('commit','-qm','fixed synthetic node install source');return self.git('rev-parse','HEAD')
 def test_fixed_installation_has_hashes_and_excludes_old_worker(self):
  commit=self.source_fixture();r=N.installation_plan(self.r,commit);self.assertEqual(r['installation'],'NOT_PERFORMED');self.assertIn('producer/loop.py',r['files']);self.assertFalse(any('214'in n or n.endswith(('.cmd','.vbs','.ps1'))for n in r['files']));self.assertTrue(all(len(v['sha256'])==64 for v in r['files'].values()))
 def test_moving_ref_or_missing_fixed_source_rejected(self):
  self.source_fixture()
  with self.assertRaisesRegex(ValueError,'fixed_node_commit'):N.installation_plan(self.r,'main')
  self.git('rm','core/producer/loop.py');self.git('commit','-qm','synthetic missing source')
  with self.assertRaisesRegex(ValueError,'node_source_set'):N.installation_plan(self.r,self.git('rev-parse','HEAD'))
 def test_expanded_installation_allowlist_rejected(self):
  self.source_fixture();p=self.r/'producer/node_installation_v1.json';v=json.loads(p.read_text());v['source_directories'].append('runtime/worker/');p.write_text(json.dumps(v));self.git('add','.');self.git('commit','-qm','synthetic forbidden expansion')
  with self.assertRaisesRegex(ValueError,'node_installation_allowlist'):N.installation_plan(self.r,self.git('rev-parse','HEAD'))
 def test_retired_installation_schemas_rejected_before_source_mapping(self):
  self.source_fixture();p=self.r/'producer/node_installation_v1.json'
  for version in (1,2):
   with self.subTest(schema_version=version):
    v=json.loads(p.read_text());v['schema_version']=version;p.write_text(json.dumps(v));self.git('add','.');self.git('commit','-qm','synthetic retired installation schema')
    with self.assertRaisesRegex(ValueError,'node_installation_allowlist'):N.installation_plan(self.r,self.git('rev-parse','HEAD'))
 def test_tail_sources_are_required_and_old_fixed_release_is_supported(self):
  self.source_fixture()
  for name in ('core/producer/automatic_research_tail.py','core/producer/research_reservation_snapshot.py'):
   self.assertIn(N.installed_source_name(name),N.installation_plan(self.r,self.git('rev-parse','HEAD'))['files'])
  self.git('rm','core/producer/automatic_research_tail.py');self.git('commit','-qm','missing tail module')
  with self.assertRaisesRegex(ValueError,'node_source_set'):N.installation_plan(self.r,self.git('rev-parse','HEAD'))
 def test_fee_source_is_required_and_pre_fee_release_remains_supported(self):
  self.source_fixture();name='core/producer/research_fee_snapshot.py'
  self.assertIn(N.installed_source_name(name),N.installation_plan(self.r,self.git('rev-parse','HEAD'))['files'])
  self.git('rm',name);self.git('commit','-qm','missing fee source')
  with self.assertRaisesRegex(ValueError,'node_source_set'):N.installation_plan(self.r,self.git('rev-parse','HEAD'))
  p=self.r/'producer/node_installation_v1.json';policy=json.loads(p.read_text());policy['source_files']=list(N.PRE_FEE_SOURCE_FILES);p.write_text(json.dumps(policy))
  self.git('add','.');self.git('commit','-qm','pre fee release')
  self.assertEqual(N.installation_plan(self.r,self.git('rev-parse','HEAD'))['installation'],'NOT_PERFORMED')
  runtime=self.r/'producer/node_runtime_v1.py';original=runtime.read_text()
  for statement in ('import research_fee_snapshot\n','from producer import research_fee_snapshot\n'):
   runtime.write_text(original+'\n'+statement);self.git('add','.');self.git('commit','-qm','hidden runtime fee import')
   with self.assertRaisesRegex(ValueError,'node_legacy_source_requires_fee_module'):N.installation_plan(self.r,self.git('rev-parse','HEAD'))
  runtime.write_text(original)
  (self.r/'producer/generated_history_supply.py').write_text('import research_fee_snapshot\n')
  self.git('add','.');self.git('commit','-qm','hidden fee dependency')
  with self.assertRaisesRegex(ValueError,'node_legacy_source_requires_fee_module'):N.installation_plan(self.r,self.git('rev-parse','HEAD'))
 def test_legacy_list_cannot_hide_new_input_dependencies(self):
  self.source_fixture();p=self.r/'producer/node_installation_v1.json';policy=json.loads(p.read_text());policy['source_files']=list(N.LEGACY_SOURCE_FILES);p.write_text(json.dumps(policy))
  self.git('add','.');self.git('commit','-qm','invalid legacy dependency')
  with self.assertRaisesRegex(ValueError,'node_legacy_source_requires_tail_modules'):N.installation_plan(self.r,self.git('rev-parse','HEAD'))
  previous=self.r/'core/producer/input_versions.py';previous.write_text('# original legacy source without new imports\n')
  self.git('rm','core/producer/automatic_research_tail.py','core/producer/research_reservation_snapshot.py');self.git('add','.');self.git('commit','-qm','genuine legacy shape')
  self.assertEqual(N.installation_plan(self.r,self.git('rev-parse','HEAD'))['installation'],'NOT_PERFORMED')
 def test_shardless_release_cannot_hide_new_reader_dependency(self):
  self.source_fixture();p=self.r/'producer/node_installation_v1.json';policy=json.loads(p.read_text());policy['source_files']=list(N.SHARDLESS_SOURCE_FILES);p.write_text(json.dumps(policy))
  self.git('rm','core/producer/research_tail_shards.py');self.git('add','.');self.git('commit','-qm','invalid shardless dependency')
  with self.assertRaisesRegex(ValueError,'node_legacy_source_requires_tail_modules'):N.installation_plan(self.r,self.git('rev-parse','HEAD'))
  previous=self.r/'core/producer/input_versions.py';previous.write_text('import automatic_research_tail\nimport research_reservation_snapshot\n')
  self.git('add','.');self.git('commit','-qm','invalid hidden shard dependency')
  with self.assertRaisesRegex(ValueError,'node_legacy_source_requires_tail_modules'):N.installation_plan(self.r,self.git('rev-parse','HEAD'))
  (self.r/'core/producer/automatic_research_tail.py').write_text('# original shardless source\n')
  self.git('add','.');self.git('commit','-qm','shardless original shape')
  self.assertEqual(N.installation_plan(self.r,self.git('rev-parse','HEAD'))['installation'],'NOT_PERFORMED')
 def test_original_loop_consumes_node_environment_and_keeps_default(self):
  # Execute only constant assignments from the real loop AST, never its main.
  import ast
  tree=ast.parse(((HERE / ("core" if (HERE / "core").is_dir() else "producer/windows_runtime")) / 'producer/loop.py').read_text());assign=[n for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(x,ast.Name)and x.id in ('ROOT','PY')for x in n.targets)];code=compile(ast.Module(body=assign,type_ignores=[]),'loop-constant-consumer','exec');env={'Path':Path,'os':os}
  old={n:os.environ.get(n)for n in ('QF_THIN_ROOT','QF_THIN_PYTHON')};env.update(__file__=str(HERE/'core/producer/loop.py'),sys=sys)
  try:
   os.environ.update(QF_THIN_ROOT='/synthetic/qf',QF_THIN_PYTHON='/synthetic/ft9/python');exec(code,env);self.assertEqual(str(env['ROOT']),'/synthetic/qf');self.assertEqual(env['PY'],'/synthetic/ft9/python');self.assertEqual(N.execution_plan(self.v)['argv'][-2],self.v['root'])
   for n in old:os.environ.pop(n,None)
   exec(code,env);self.assertEqual(env['ROOT'],HERE/'core');self.assertEqual(env['PY'],sys.executable)
  finally:
   for k,v in old.items():
    if v is None:os.environ.pop(k,None)
    else:os.environ[k]=v
if __name__=='__main__':unittest.main(verbosity=2)
