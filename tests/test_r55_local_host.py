"""Synthetic Host ingress/CLI checks; never start FT, Docker or real state."""
import hashlib,importlib.util,json,os
from pathlib import Path
import sys,tarfile,tempfile,unittest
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
  files={}
  for name in N.SOURCE_FILES+N.LOCAL_EXTRAS:
   target=name.removeprefix('core/')if name.startswith('core/')else'dashboard/PIPELINE.md'if name=='PIPELINE.md'else name
   destination=self.root/target;destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes((HERE/name).read_bytes())
   files[target]={'bytes':destination.stat().st_size,'sha256':S.file_hash(destination),'mode':'100644'}
  manifest={'source_commit':'1'*40,'source_tag':'r53-mini-r55-inert','files':files,'engine_image':N.LOCAL_IMAGE,'engine_profile':N.LOCAL_ENGINE}
  S.atomic(self.root/'NODE_SOURCE_MANIFEST.json',manifest)
  os.environ['QF_NODE_SOURCE_MANIFEST_SHA256']=S.file_hash(self.root/'NODE_SOURCE_MANIFEST.json')
  os.environ['QF_NATIVE_SOURCE_TAG']=manifest['source_tag']
  for name in('state','records','items','strategies','freeze'):(self.root/name).mkdir(exist_ok=True)
  self.manifest=manifest;self.evidence=self.root/'records/local-runs/inert-host';self.evidence.mkdir(parents=True)
  return manifest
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
  self.assertEqual(len([n for n in rows if n in self.manifest['files']]),41)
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
   for runtime in('/qf/other','/qf/runtime/../other'):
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

if __name__=='__main__':unittest.main()
