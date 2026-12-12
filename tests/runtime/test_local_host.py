"""Synthetic Host ingress/CLI checks; never start FT, Docker or real state."""
import hashlib,importlib.util,json,os
from pathlib import Path
import sys,tarfile,tempfile,unittest,subprocess,shutil
from types import SimpleNamespace
from unittest.mock import patch

HERE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HERE/'tests'),str(HERE),str(HERE/'core/producer'),str(HERE/'producer')]
import test_r53_local_readiness as B
import node_runtime_v1 as N
from producer import runtime_context_v1 as R
import supply_core as S

class LocalHost(unittest.TestCase):
 setUp=B.LocalReadiness.setUp
 snapshot=B.LocalReadiness.snapshot
 def fixture(self):
  B.LocalReadiness.runtime(self)
  R.preregister_local(self.root,self.version)
  manifest=self.source_fixture()
  for name in('state','records','items','strategies','freeze'):(self.root/name).mkdir(exist_ok=True)
  self.manifest=manifest;self.evidence=self.root/'records/local-runs/inert-host';self.evidence.mkdir(parents=True)
  return manifest
 def source_fixture(self):
  files={}
  for name in N.SOURCE_FILES+N.LOCAL_EXTRAS:
   target=N.installed_source_name(name)
   destination=self.root/target;destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes((HERE/name).read_bytes())
   files[target]={'bytes':destination.stat().st_size,'sha256':S.file_hash(destination),'mode':'100644'}
  manifest={'source_commit':'1'*40,'source_tag':'r53-mini-r55-inert','files':files,'engine_image':N.LOCAL_IMAGE,'engine_profile':N.LOCAL_ENGINE}
  S.atomic(self.root/'NODE_SOURCE_MANIFEST.json',manifest)
  os.environ['QF_NODE_SOURCE_MANIFEST_SHA256']=S.file_hash(self.root/'NODE_SOURCE_MANIFEST.json')
  os.environ['QF_NATIVE_SOURCE_COMMIT']=manifest['source_commit']
  os.environ['QF_NATIVE_SOURCE_TAG']=manifest['source_tag']
  return manifest
 def test_ft11_source_and_result_require_the_same_official_engine(self):
  manifest=self.source_fixture()
  old_manifest_path=self.root/'NODE_SOURCE_MANIFEST.json'
  with patch.dict(os.environ, {'QF_NATIVE_ENGINE_IMAGE': N.LOCAL_IMAGE_11}):
   with self.assertRaisesRegex(ValueError,'local_fixed_source_or_engine'):
    N._local_source_contract(self.root)
   manifest=dict(manifest, engine_image=N.LOCAL_IMAGE_11, engine_profile=N.LOCAL_ENGINE_11)
   S.atomic(old_manifest_path,manifest)
   os.environ['QF_NODE_SOURCE_MANIFEST_SHA256']=S.file_hash(old_manifest_path)
   self.assertEqual(N._local_source_contract(self.root),manifest)
   unlisted=self.root/'executor/unlisted.py'
   unlisted.write_text('# outside the signed source plan\n')
   with self.assertRaisesRegex(ValueError,'local_source_extra_or_missing_files'):
    N._local_source_contract(self.root)
   unlisted.unlink()
  observed={'freqtrade':'2026.11'}
  record={'engine_version':'2026.11','actual_engine':observed}
  identity={'engine':'2026.11','engine_manifest_digest':N.LOCAL_ENGINE_11['manifest_digest']}
  N._check_local_result_engine({'identity':identity},record,observed)
  for field,value in (('engine','2026.10'),('engine_manifest_digest',N.LOCAL_ENGINE['manifest_digest'])):
   with self.subTest(field=field),self.assertRaisesRegex(ValueError,'local_result_engine_binding'):
    N._check_local_result_engine({'identity':dict(identity,**{field:value})},record,observed)

 def test_signer_requires_the_real_profile_before_the_dependency_or_key_paths(self):
  for image in (N.LOCAL_IMAGE,N.LOCAL_IMAGE_11):
   with (self.subTest(image=image),patch.dict(os.environ,{'QF_NATIVE_ENGINE_IMAGE':image}),
         patch.object(N,'_inside_local_check'),
         patch.object(R,'engine_metadata',side_effect=ValueError('local_actual_engine_metadata')) as actual,
         patch.object(N.sys,'stdin',SimpleNamespace(buffer=SimpleNamespace(read=self.fail)))):
    with self.assertRaisesRegex(ValueError,'local_actual_engine_metadata'):
     N._inside_native_resident(self.root,'unused')
    actual.assert_called_once_with()

 def test_ft11_signer_requires_prospective_publisher_and_pinned_selection(self):
  import refresh_hub_status as IO
  config={'paper_engine':'2026.11','paper_shadow':{'selection_id':'a'*64}}
  with patch.dict(os.environ,{'QF_NATIVE_ENGINE_IMAGE':N.LOCAL_IMAGE_11}),patch.object(R,'engine_metadata'):
   with patch.object(IO,'_native_paper_mount',None,create=True),self.assertRaisesRegex(ValueError,'native_ft11_publisher_not_adopted'):
    N.native_signer_profile(self.root,forward=config)
   with patch.object(IO,'_native_paper_mount',return_value=Path('/papers/native_frozen_rounds'),create=True):
    with self.assertRaisesRegex(ValueError,'native_ft11_publisher_not_adopted'):
     N.native_signer_profile(self.root,forward=config)
   with patch.object(IO,'_native_paper_mount',return_value=Path('/paper-trials/native_frozen_rounds'),create=True):
    self.assertIs(N.native_signer_profile(self.root,forward=config),R)
    for wrong in ({},dict(config,paper_engine='2026.10'),dict(config,paper_shadow={'package_id':'old'}),
                  dict(config,paper_shadow={'selection_id':int('1'*64)}),
                  dict(config,paper_shadow_rollover='true')):
     with self.subTest(config=wrong),self.assertRaisesRegex(ValueError,'native_ft11_forward_paper_policy'):
      N.native_signer_profile(self.root,forward=wrong)

 def test_ft11_generated_signer_uses_the_original_registration_for_the_root_paper(self):
  import refresh_hub_status as io
  from producer.generated_return_probe import STRATEGY_CLASS
  choice={'family':'GENERATED_PAST_RETURN_1H','prereg_path':'/registered/original.json',
          'paper_root':'/papers/registered','prereg_sha256':'c'*64}
  config={'paper_engine':'2026.11','strategy_class':STRATEGY_CLASS,'generated_return_selection':choice}
  with patch.dict(os.environ,{'QF_NATIVE_ENGINE_IMAGE':N.LOCAL_IMAGE_11}),patch.object(R,'engine_metadata'):
   with patch.object(io,'_native_paper_mount',return_value=Path('/papers/native_frozen_rounds')):
    with self.assertRaisesRegex(ValueError,'native_ft11_publisher_not_adopted'):
     N.native_signer_profile(self.root,forward=config)
   with patch.object(io,'_native_paper_mount',return_value=Path('/paper-trials/native_frozen_rounds')):
    self.assertIs(N.native_signer_profile(self.root,forward=config),R)
    parallel=dict(config,development_sample_sha256='e'*64,development_paper_shadow=True)
    self.assertIs(N.native_signer_profile(self.root,forward=parallel),R)
    for wrong in (dict(parallel,development_sample_sha256='invalid'),dict(parallel,development_paper_shadow=False)):
     with self.assertRaisesRegex(ValueError,'native_ft11_development_paper_policy'):
      N.native_signer_profile(self.root,forward=wrong)
    with self.assertRaisesRegex(ValueError,'native_ft11_forward_paper_policy'):
     N.native_signer_profile(self.root,forward=dict(parallel,generated_return_selection=None))
    for changed in (dict(config,paper_engine='2026.10'),dict(config,paper_shadow={'selection_id':'c'*64}),
                    dict(config,paper_shadow_rollover=False),dict(config,model_selection={}),
                    dict(config,strategy_class='QFThinNRFrozenRidge'),dict(config,generated_return_selection=None),
                    *(dict(config,generated_return_selection=dict(choice,**fields)) for fields in
                      ({'prereg_sha256':'not-a-digest'},{'paper_root':'relative'},{'prereg_path':False},
                       {'family':'OTHER'},{'selection_id':'d'*64}))):
     with self.subTest(config=changed),self.assertRaisesRegex(ValueError,'native_ft11_forward_paper_policy'):
      N.native_signer_profile(self.root,forward=changed)

 def test_tail_modules_missing_or_tampered_are_rejected(self):
  self.source_fixture();self.assertTrue(N._local_source_contract(self.root))
  for name in ('producer/automatic_research_tail.py','producer/research_reservation_snapshot.py','producer/research_tail_shards.py'):
   path=self.root/name;raw=path.read_bytes()
   path.write_bytes(raw+b'\n# altered\n')
   with self.assertRaisesRegex(ValueError,'local_source_bytes_mode'):N._local_source_contract(self.root)
   path.unlink()
   with self.assertRaisesRegex(ValueError,'local_source_extra_or_missing_files'):N._local_source_contract(self.root)
   path.write_bytes(raw)
  self.assertTrue(N._local_source_contract(self.root))
 def test_exact_manifest_requires_profile_and_41_products(self):
  manifest=self.fixture();self.assertEqual(N._local_source_contract(self.root),manifest)
  for change in('profile','missing','extra','symlink'):
   value=json.loads(json.dumps(manifest))
   if change=='profile':value['engine_profile']['version']='2026.9'
   elif change=='missing':value['files'].pop('producer/__init__.py')
   elif change=='extra':value['files']['producer/inert_extra.py']={'bytes':1,'sha256':'a'*64,'mode':'100644'}
   else:
    p=self.root/'producer/__init__.py';raw=p.read_bytes();p.unlink();p.symlink_to(HERE/'producer/__init__.py')
   S.atomic(self.root/'NODE_SOURCE_MANIFEST.json',value);os.environ['QF_NODE_SOURCE_MANIFEST_SHA256']=S.file_hash(self.root/'NODE_SOURCE_MANIFEST.json')
   with self.assertRaises(ValueError):N._local_source_contract(self.root)
   if change=='symlink':p.unlink();p.write_bytes(raw)
 def test_ingress_preserves_selected_old95_and_never_copies_keys_or_unused_config(self):
  self.fixture();original=(self.root/'state/continuation.json').read_bytes()
  lock=self.root/'items/1/.research.lock';lock.parent.mkdir(parents=True);lock.write_bytes(b'0')
  latest=self.root/'items/1/stages/main/artifacts/.last_result.json';latest.parent.mkdir(parents=True);latest.write_bytes(b'{"latest_backtest":"backtest-result-2026-10-29_22-19-23.zip"}')
  # This forbidden top-level tree is outside the explicit selection, unopened.
  (self.root/'keys').mkdir();(self.root/'keys/private.key').write_text('INERT_NOT_A_KEY')
  (self.root/'config').mkdir();(self.root/'config/accounts.json').write_text('INERT_NOT_OPENED')
  rows=N._host_snapshot(self.root,self.manifest,self.evidence)
  self.assertFalse(any(n.startswith(('keys/','config/'))for n in rows))
  self.assertEqual((self.root/'state/continuation.json').read_bytes(),original)
  with tarfile.open(self.evidence/'data.tar')as archive:
   info=archive.getmember('runtime/state/continuation.json')
   self.assertEqual(archive.extractfile(info).read(),original)
   self.assertEqual(archive.extractfile('runtime/items/1/.research.lock').read(),b'0')
   self.assertEqual(archive.extractfile('runtime/items/1/stages/main/artifacts/.last_result.json').read(),latest.read_bytes())
   for i in archive:
    self.assertEqual((i.uid,i.gid),(1000,1000));self.assertFalse(i.issym()or i.islnk()or i.isdev())
    self.assertFalse(i.name.startswith('/')or'..'in Path(i.name).parts)
  with tarfile.open(self.evidence/'source.tar')as archive:
   names=archive.getnames();self.assertIn('runtime/data/input_versions/'+self.version+'/config.json',names)
   self.assertNotIn('runtime/state/continuation.json',names)
  # Every source product of the current signed plan is carried (41 when written; the plan has grown).
  self.assertEqual({n for n in rows if n in self.manifest['files']},set(self.manifest['files']))
 def test_ingress_rejects_link_secret_name_and_changed_source(self):
  self.fixture();secret=self.root/'state/privateKey.json';secret.write_text('INERT')
  with self.assertRaisesRegex(ValueError,'local_ingress_no_secret_path'):N._host_snapshot(self.root,self.manifest,self.evidence)
  secret.unlink();alias=self.root/'items/inert.json';alias.parent.mkdir(exist_ok=True);alias.symlink_to(self.root/'state/continuation.json')
  with self.assertRaises(ValueError):N._host_snapshot(self.root,self.manifest,self.evidence)
  alias.unlink();hidden=self.root/'items/.unknown.json';hidden.write_text('{}')
  with self.assertRaisesRegex(ValueError,'local_ingress_no_secret_path'):N._host_snapshot(self.root,self.manifest,self.evidence)
  hidden.unlink();p=self.root/'producer/__init__.py';p.write_bytes(p.read_bytes()+b'\n')
  with self.assertRaisesRegex(ValueError,'local_ingress_source_changed'):N._host_snapshot(self.root,self.manifest,self.evidence)
 def test_start_without_explicit_fixed_host_never_calls_docker(self):
  self.fixture();before=self.snapshot()
  with patch.object(N.sys,'platform','linux'),patch.object(N.subprocess,'run',side_effect=AssertionError('no Docker')):
   with self.assertRaisesRegex(ValueError,'local_unprivileged_macos_host'):N.start_local_once({'root':str(self.root)},self.root/'records/local-runs/new')
  self.assertEqual(self.snapshot(),before)
 def test_existing_host_pointer_never_reseeds_or_calls_docker(self):
  self.fixture();pointer=self.root/'records/local-runs/HOST_VOLUME_POINTER.json';pointer.write_text('INERT_PENDING_INSPECT')
  with patch.object(N.sys,'platform','darwin'),patch.object(N.os,'getuid',return_value=501),patch.object(N.subprocess,'run',side_effect=AssertionError('no Docker')):
   with self.assertRaises(FileExistsError):N.start_local_once({'schema_version':2,'root':str(self.root),'runtime_root':'/qf/runtime',
    'input_version':self.version,'platform':'darwin','python':sys.executable,'data_dir':str(self.base)},self.root/'records/local-runs/new')
   for runtime in('/qf/other','/qf/runtime/../other','/Users/inert:exec'):
    with self.assertRaisesRegex(ValueError,'local_runtime_root_scope'):N.start_local_once({'schema_version':2,'root':str(self.root),'runtime_root':runtime,
     'input_version':self.version,'platform':'darwin','python':sys.executable,'data_dir':str(self.base)},self.root/'records/local-runs/invalid')
  self.assertEqual(pointer.read_text(),'INERT_PENDING_INSPECT')
 def test_new_execution_identity_is_ten_and_frozen_input_rule_stays_nine(self):
  self.fixture();state=S.state_locked(self.root);plan=R.local_plan(self.root,state)
  self.assertEqual(plan['identity']['engine'],'2026.10')
  self.assertEqual(plan['identity']['engine_manifest_digest'],N.LOCAL_ENGINE['manifest_digest'])
  self.assertEqual(plan['identity']['engine_manifest_digest'],R.ENGINE_IMAGE.partition('@')[2])
  self.assertEqual(plan['identity']['engine_manifest_digest'],N.LOCAL_EXECUTION_ID)
  self.assertEqual(S.load(self.base/'rules.json')['engine']['version_expected'],'2026.9')
  self.assertFalse(plan['first_discovery_countable']);self.assertEqual(plan['global_total_trials'],'UNKNOWN_NOT_RESET')
  import platform
  observed=R.engine_metadata()if platform.system()=='Linux'and platform.machine()=='aarch64'else{'freqtrade':'2026.10','purpose':'INERT_METADATA_NOT_ENGINE_PROBE'}
  record={'engine_version':'2026.10','actual_engine':dict(observed)}
  N._check_local_result_engine(plan,record,observed)
  for changed in (dict(record,engine_version='2026.9'),dict(record,actual_engine=dict(observed,freqtrade='2026.9')),
                  dict(record,actual_engine=dict(observed,child_extra='untrusted'))):
   with self.assertRaisesRegex(ValueError,'local_result_engine_binding'):N._check_local_result_engine(plan,changed,observed)
  old_plan=dict(plan,identity=dict(plan['identity'],engine='2026.9'))
  old_record={'engine_version':'2026.9','actual_engine':dict(observed,freqtrade='2026.9')}
  with self.assertRaisesRegex(ValueError,'local_result_engine_binding'):N._check_local_result_engine(old_plan,old_record,observed)
 def test_native_research_routes_with_either_supported_network(self):
  args=['node_runtime_v1.py','--root',str(self.root)]
  for offline in (False,True):
   with self.subTest(offline=offline):
    env={'QF_NATIVE_TEST_RESIDENT':'1'}
    if offline:env['QF_NATIVE_TEST_OFFLINE_ONCE']='1'
    with patch.dict(os.environ,env,clear=True),patch.object(sys,'path',list(sys.path)), \
         patch.object(N,'_inside_local_check')as check, \
         patch.object(N,'_inside_native_research',return_value=0)as research, \
         patch.object(N,'_inside_native_resident',return_value=0)as signed:
     with patch.object(sys,'argv',args+['--inside-native-research']):
      self.assertEqual(N.main(),0)
     research.assert_called_once_with(str(self.root))
     with patch.object(sys,'argv',args+['--inside-native-resident','--ca-file','/inert.pem']):
      if offline:
       with self.assertRaisesRegex(ValueError,'native_explicit_entry_and_CA_required'):N.main()
       signed.assert_not_called()
      else:
       self.assertEqual(N.main(),0)
       signed.assert_called_once_with(str(self.root),'/inert.pem')
     self.assertEqual(check.call_count,2)

 def test_cache_server_uses_real_cache_and_access_logging_handler(self):
  self.fixture()
  import public_market_proxy_v1 as P
  from types import SimpleNamespace
  cache=SimpleNamespace(sha256='a'*64);seen={}
  class End(Exception):pass
  class Server:
   def __init__(self,address,value):seen.update(address=address,cache=value)
   def serve_forever(server):
    self.assertIs(seen['cache'],cache);self.assertEqual(seen['address'],('127.0.0.1',8080))
    self.assertTrue(issubclass(server.RequestHandlerClass,P.Handler))
    self.assertIn('log_request',vars(server.RequestHandlerClass));raise End()
  with patch.object(N,'_inside_local_check'),patch.object(P,'FrozenPublicCache',return_value=cache),patch.object(P,'Server',Server):
   with self.assertRaises(End):N._inside_cache('/inert')
 def test_distinct_host_staging_preserves_original_runtime_path_and_bytes(self):
  import shutil
  self.fixture();before=self.snapshot();cfg=(self.base/'config.json').read_bytes()
  stage=Path(self.tmp.name).resolve()/'fresh-staging';shutil.copytree(self.root,stage)
  state=json.loads((stage/'state/continuation.json').read_bytes());pointer=state.pop('local_development')
  (stage/pointer['manifest']).unlink();S.atomic(stage/'state/continuation.json',state)
  folder=stage/'records/local-runs/new-ingress';folder.mkdir()
  rows=N._host_snapshot(stage,self.manifest,folder,input_version=self.version)
  with tarfile.open(folder/'source.tar')as archive:
   copied=archive.extractfile('runtime/data/input_versions/'+self.version+'/config.json').read()
  self.assertEqual(copied,cfg);self.assertEqual(json.loads(copied)['datadir'],str(self.base));self.assertEqual(before,self.snapshot())
  value={'schema_version':2,'node_id':'inert-mini','platform':'darwin','root':str(stage),'runtime_root':str(self.root),
   'python':sys.executable,'data_dir':str(self.base),'input_version':self.version}
  path=stage/'node.json';S.atomic(path,value);self.assertEqual(N.load_node(path),value)
  plan=N.execution_plan(value);self.assertEqual(plan['execution'],'NOT_STARTED');self.assertNotIn('argv',plan)
  self.assertEqual(plan['container_runtime_root'],str(self.root));self.assertEqual(plan['host_staging_root'],str(stage))
  value['input_version']='not-frozen';S.atomic(path,value)
  with self.assertRaises(ValueError):N.load_node(path)

 def test_missing_loop_api_or_cli_stops_before_registration(self):
  self.fixture();fake=SimpleNamespace(__file__=str(self.root/'producer/loop.py'))
  with patch.dict(sys.modules,loop=fake,research_item=SimpleNamespace()),patch.object(R,'preregister_local',side_effect=AssertionError('no registration')),patch.object(N.subprocess,'Popen',side_effect=AssertionError('no child')):
   with patch.object(N,'_inside_local_check'),patch.object(R,'loaded_execution'),patch.object(R,'engine_metadata'),patch.object(R,'local_context'),patch.dict(os.environ,QF_LOCAL_RUN_RECORD=str(self.root/'records/local-runs/preflight'),QF_LOCAL_INPUT_VERSION=self.version,QF_PREREGISTER_LOCAL='1'):
    with self.assertRaisesRegex(ValueError,'local_loop_api_absent'):N._inside_local_once(self.root)
   for name in('_local_job_binding','_local_runtime','local_once'):setattr(fake,name,lambda:None)
   with patch.object(N.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=b'old CLI',stderr=b'')):
    with self.assertRaisesRegex(ValueError,'local_loop_cli_absent'):N._local_loop_preflight(self.root)
   with patch.object(N.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=b'--local-once',stderr=b'')):N._local_loop_preflight(self.root)
 def test_failed_result_stops_at_first_missing_metrics(self):
  good={'trades':0};rows=[{'metrics':good}for _ in range(4)]
  self.assertEqual(N._local_result_runs({'research_status':'LOCAL_UNSIGNED_COMPLETE','runs':rows}),rows)
  for count in range(1,5):
   failed=[{'metrics':good}for _ in range(count-1)]+[{'metrics':None}]
   self.assertEqual(N._local_result_runs({'research_status':'LOCAL_UNSIGNED_FAILED','runs':failed}),failed)
  for status,runs in(('LOCAL_UNSIGNED_FAILED',[{'metrics':None},{'metrics':good},{'metrics':None}]),('LOCAL_UNSIGNED_FAILED',rows),('LOCAL_UNSIGNED_COMPLETE',rows[:-1]),('LOCAL_UNSIGNED_COMPLETE',rows[:-1]+[{'metrics':None}])):
   with self.assertRaises(ValueError):N._local_result_runs({'research_status':status,'runs':runs})
 @unittest.skipUnless(shutil.which('git'),'Host-only Git verification; official FT runtime has no Git')
 def test_host_source_recomputed_from_real_git_tag_and_blobs(self):
  repo=Path(self.tmp.name)/'git-source';repo.mkdir()
  for name in N.SOURCE_FILES+N.LOCAL_EXTRAS:
   p=repo/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((HERE/name).read_bytes())
  def git(*argv):return subprocess.check_output(['git','-C',str(repo),*argv],stderr=subprocess.DEVNULL,env=dict(os.environ,GIT_AUTHOR_NAME='Inert',GIT_AUTHOR_EMAIL='inert@example.invalid',GIT_COMMITTER_NAME='Inert',GIT_COMMITTER_EMAIL='inert@example.invalid'))
  git('init','-q');git('add','.');git('commit','-qm','inert source fixture');head=git('rev-parse','HEAD').decode().strip();tag='r53-mini-inert-git-source';git('tag',tag)
  manifest=N.local_installation_plan(repo,head,tag);N._verify_local_source(repo,head,tag,manifest)
  bad=json.loads(json.dumps(manifest));next(iter(bad['files'].values()))['sha256']='0'*64
  with self.assertRaisesRegex(ValueError,'local_git_manifest_mismatch'):N._verify_local_source(repo,head,tag,bad)
  git('commit','--allow-empty','-qm','different commit');git('tag','-f',tag)
  with self.assertRaisesRegex(ValueError,'local_tag_commit_mismatch'):N._verify_local_source(repo,head,tag,manifest)
 def test_configured_budget_launch_and_boundary_readback(self):
  self.resources=dict(memory_bytes=8*1024**3,nano_cpus=4_500_000_000)
  self.test_complete_host_replay_and_known_failure_preserves_namespace()
 def test_complete_host_replay_and_known_failure_preserves_namespace(self):
  self.fixture();pointer=self.root/'records/local-runs/HOST_VOLUME_POINTER.json';before=self.snapshot();calls=[];created={}
  node={'schema_version':2,'root':str(self.root),'runtime_root':'/qf/runtime','input_version':self.version,'platform':'darwin','python':sys.executable,'data_dir':'/qf/runtime/data/input_versions/'+self.version}
  image={'Id':N.LOCAL_EXECUTION_ID,'Descriptor':{'digest':N.LOCAL_EXECUTION_ID},'Architecture':'arm64','Os':'linux','Config':{'User':'ftuser','Entrypoint':['freqtrade'],'Env':['PATH=/inert/vendor']}}
  resources=getattr(self,'resources',dict(memory_bytes=4*1024**3,nano_cpus=N.RESEARCH_CONTAINER_NANO_CPUS))
  if hasattr(self,'resources'):node['container_resources']=resources
  # Docker29 actual inspect projection: original full 19543B sha256
  # f34382303d76ac03c00da68ee1a0ad9ff17c2a99d2a8aed3bd1752e2a8934c9a.
  # Subpath is in HostConfig.Mounts, never top-level Mounts.
  def command(folder,label,args,**kwargs):
   calls.append(label);rc=0;out=b'';err=b''
   if label.startswith('prior-'):rc=1;err=b'Error response from daemon: no such volume'
   elif label=='image':
    if failure=='image':rc=1;err=b'image not found'
    else:out=json.dumps([image]).encode()
   elif label.startswith('create-volume-'):
    self.assertTrue(pointer.is_file());self.assertTrue((folder/'ingress-inventory.json').is_file());out=(args[-1]+'\n').encode()
   elif label.startswith('init-'):out=(('a'if label.endswith('source')else'b')*64+'\n').encode()
   elif label=='create':
    self.assertEqual(args[args.index('--memory')+1],str(resources['memory_bytes']))
    self.assertEqual(args[args.index('--cpus')+1],str(resources['nano_cpus']//1_000_000_000)+'.'+str(resources['nano_cpus']%1_000_000_000).zfill(9))
    created['argv']=args;created['env']=[args[i+1]for i,x in enumerate(args)if x=='--env'];out=('c'*64+'\n').encode()
   elif label=='before-start':
    mounts=[];declared=[]
    for i,x in enumerate(created['argv']):
     if x!='--mount':continue
     v=dict(y.split('=',1)if'='in y else(y,True)for y in created['argv'][i+1].split(','))
     mounts.append({'Type':'volume','Name':v['src'],'Destination':v['dst'],'RW':'readonly'not in v})
     declared.append({'Type':'volume','Source':v['src'],'Target':v['dst'],'ReadOnly':'readonly'in v,'VolumeOptions':{'Subpath':v['volume-subpath']}})
    observed={'Image':N.LOCAL_EXECUTION_ID,'Mounts':mounts,'HostConfig':{'NetworkMode':'none','PortBindings':{},'ReadonlyRootfs':True,'Privileged':False,'CapDrop':['ALL'],'SecurityOpt':['no-new-privileges'],'PidsLimit':128,'Memory':resources['memory_bytes'],'NanoCpus':resources['nano_cpus'],'Mounts':declared,'Tmpfs':{'/qf/runtime/tmp':'rw,nosuid,nodev,noexec,size=64m,mode=0700,uid=1000,gid=1000'}},'Config':{'User':'1000:1000','WorkingDir':'/qf/runtime','Entrypoint':[N.LOCAL_ENGINE['executable']],'Cmd':['-B','/qf/runtime/producer/node_runtime_v1.py','--inside-local-once','--root','/qf/runtime'],'Env':image['Config']['Env']+created['env']}}
    if failure=='subpath':observed['HostConfig']['Mounts'][0]['VolumeOptions']['Subpath']=''
    elif failure=='entrypoint':observed['Config']['Entrypoint']=['freqtrade']
    elif failure=='resources':observed['HostConfig']['NanoCpus']-=1
    elif failure=='env':observed['Config']['Env'].append('HTTP_PROXY=http://inert.invalid')
    out=json.dumps([observed]).encode()
   elif label=='after-exit':out=json.dumps([{'State':{'Status':'exited','Running':False,'ExitCode':0}}]).encode()
   elif label=='wait':out=b'0\n'
   (folder/(label+'.stdout')).write_bytes(out);(folder/(label+'.stderr')).write_bytes(err);return rc
  with patch.object(N.sys,'platform','darwin'),patch.object(N.os,'getuid',return_value=501),patch.object(N,'_verify_local_source'),patch.object(N,'_host_command',side_effect=command):
   for failure in('image','state','subpath','entrypoint','env','resources',None):
    with self.subTest(failure=failure):
     calls.clear();created.clear();folder=self.root/'records/local-runs'/('replay-'+str(failure));saved=(self.root/'state/continuation.json').read_bytes();state=json.loads(saved)
     if failure=='state':state.pop('local_development');S.atomic(self.root/'state/continuation.json',state)
     try:
      if failure is None:self.assertEqual(N.start_local_once(node,folder),0)
      else:
       with self.assertRaises(ValueError):N.start_local_once(node,folder)
      if failure in('image','state'):
       self.assertFalse(pointer.exists());self.assertFalse(any(x.startswith('create-volume-')for x in calls))
      else:
       self.assertTrue(pointer.exists())
       if failure is not None:self.assertNotIn('start',calls)
       else:self.assertEqual(calls[-5:],['readback-'+f for f in('state','records','items','strategies','freeze')]);self.assertTrue((folder/'exit.json').is_file())
       with self.assertRaises(FileExistsError):N.start_local_once(node,folder/'never-reseed')
     finally:
      (self.root/'state/continuation.json').write_bytes(saved)
      if pointer.exists():pointer.unlink() # Only inert fixture reset between subcases.
  self.assertEqual(before,{n:v for n,v in self.snapshot().items()if not n.startswith('records/local-runs/replay-')})

if __name__=='__main__':unittest.main()
