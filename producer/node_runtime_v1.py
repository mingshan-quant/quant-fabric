"""Local node preparation only: validate paths and produce a bounded launch/install plan.
No scheduler, subprocess launch, pairing, credential access, state mutation or remote command API.
"""
from pathlib import Path,PureWindowsPath
import argparse,hashlib,json,os,re,subprocess,sys
FIELDS={'schema_version','node_id','platform','root','python','data_dir'}
FIELDS_V2=FIELDS|{'producer','runtime','source_commit','source_manifest_sha256'}
FT_IMAGE='freqtradeorg/freqtrade@sha256:ffa963a33bae681258e22da0679b72ffd0639ab4c23163f34e6d0a9fe7fdd6de'
LEGACY_SOURCE_DIRS=('producer/windows_runtime/producer/',)
LEGACY_SOURCE_FILES=('producer/closed_jobs_v1.py', 'producer/cost_quote_units_v2.py', 'producer/cost_quote_window_v2.py', 'producer/l0_downstream_selector_v2.py', 'producer/l0_pair_selector_v1.py', 'producer/l0_refinement_v1.py', 'producer/l0_run_files_v1.py', 'producer/l0_vectorized_v1.py', 'producer/node_installation_v1.json', 'producer/node_runtime_v1.py', 'producer/windows_runtime/runner/research_item.py')
SOURCE_DIRS=('core/producer/','core/dashboard/')
SHARED_SOURCE_FILES=('producer/closed_jobs_v1.py', 'producer/cost_quote_units_v2.py', 'producer/cost_quote_window_v2.py', 'producer/l0_downstream_selector_v2.py', 'producer/l0_pair_selector_v1.py', 'producer/l0_refinement_v1.py', 'producer/l0_run_files_v1.py', 'producer/l0_vectorized_v1.py', 'producer/node_installation_v1.json', 'producer/node_runtime_v1.py', 'adapters/macos/run_local_factory.py')
SOURCE_FILES=SHARED_SOURCE_FILES+('core/producer/consume_cost_observation.py', 'core/producer/consume_cost_quote_v2.py', 'core/producer/consume_feedback.py', 'core/producer/continuing_l0.py', 'core/producer/continuing_plan.py', 'core/producer/contract_v1.py', 'core/producer/cost_application_preparer_v1.py', 'core/producer/cost_application_proposal_v1.py', 'core/producer/cost_application_runtime_v1.py', 'core/producer/cost_application_target_v1.py', 'core/producer/cost_feedback_v1.py', 'core/producer/feedback_state.py', 'core/producer/historical_research_v1.py', 'core/producer/incomplete_history_v1.py', 'core/producer/history_runtime.py', 'core/producer/input_versions.py', 'core/producer/native_input_v1.py', 'core/producer/loop.py', 'core/producer/runtime_context_v1.py', 'core/producer/analysis_gate_v1.py', 'core/producer/public_market_proxy_v1.py', 'core/producer/pack_new.py', 'core/producer/pair_context_v1.py', 'core/producer/refresh_hub_status.py', 'core/producer/result_delivery.py', 'core/producer/semantic_ast_v1.py', 'core/producer/supply_core.py', 'core/producer/throughput.py', 'core/runner/research_item.py', 'core/dashboard/board.py', 'core/dashboard/view_contract.py', 'PIPELINE.md')

PORTABLE_SOURCE_FILES=tuple(n for n in SOURCE_FILES if n not in {'adapters/macos/run_local_factory.py','core/producer/runtime_context_v1.py','core/producer/analysis_gate_v1.py','core/producer/public_market_proxy_v1.py','core/producer/native_input_v1.py','core/producer/semantic_ast_v1.py','core/producer/incomplete_history_v1.py'})

def _need(ok,reason):
 if not ok:raise ValueError(reason)
def load_node(path,*,require_paths=False):
 path=Path(path);_need(not path.is_symlink()and path.is_file()and path.stat().st_size<=8192,'node_config_regular_bound')
 def pairs(rows):
  v={}
  for k,x in rows:_need(k not in v,'duplicate_node_field');v[k]=x
  return v
 value=json.loads(path.read_bytes(),object_pairs_hook=pairs)
 _need(type(value)is dict and type(value.get('schema_version'))is int and ((value['schema_version']==1 and set(value)==FIELDS) or (value['schema_version']==2 and set(value)==FIELDS_V2)),'node_schema')
 _need(type(value['node_id'])is str and re.fullmatch('[a-z0-9][a-z0-9-]{1,63}',value['node_id'])and value['platform']in('windows','linux','darwin'),'node_identity_shape')
 for k in ('root','python','data_dir'):
  x=value[k];_need(type(x)is str and 0<len(x)<=1024 and '\0'not in x,'node_path_type')
  if value['platform']=='windows':_need(PureWindowsPath(x).is_absolute()and '..'not in PureWindowsPath(x).parts,'node_absolute_path')
  else:_need(Path(x).is_absolute()and '..'not in Path(x).parts and '\\'not in x,'node_absolute_path')
 if value['schema_version']==2:
  _need(value['platform']=='darwin','mini_host_must_be_darwin')
  _need(value['producer']=={'producer_id':'research-01','display_name':'研究工蜂一号'},'mini_producer_binding')
  r=value['runtime'];_need(type(r)is dict and set(r)=={'kind','docker_context','image','cpus','memory_bytes','concurrency','total_threads'},'mini_runtime_schema')
  _need(r['kind']=='colima-arm64' and r['docker_context']=='colima-quant-fabric' and r['image']==FT_IMAGE,'mini_fixed_arm64_engine')
  _need(type(r['cpus'])is int and r['cpus']==14 and type(r['memory_bytes'])is int and r['memory_bytes']==32*1024**3,'mini_vm_headroom')
  _need(type(r['concurrency'])is int and r['concurrency']==1 and type(r['total_threads'])is int and 1<=r['total_threads']<=9,'mini_parallel_requires_separate_adoption')
  _need(type(value['source_commit'])is str and re.fullmatch('[0-9a-f]{40}',value['source_commit']) and type(value['source_manifest_sha256'])is str and re.fullmatch('[0-9a-f]{64}',value['source_manifest_sha256']),'mini_fixed_source_release')
 if require_paths:
  expected='windows'if os.name=='nt'else'darwin'if sys.platform=='darwin'else'linux'
  _need(value['platform']==expected,'node_platform_not_this_host')
  for k in ('root','data_dir','python'):
   p=Path(value[k]);_need(p.resolve(strict=True)==p and not p.is_symlink(),'node_physical_path')
   _need(p.is_file()if k=='python'else p.is_dir(),'node_path_missing')
  cfg=Path(value['root'])/'config/qfthin_bt.json';_need(cfg.resolve(strict=True)==cfg and cfg.is_file()and cfg.stat().st_size<=50000,'node_research_config')
  c=json.loads(cfg.read_bytes());_need(c.get('datadir')==('/qf/data' if value['schema_version']==2 else value['data_dir']),'node_data_binding_not_overridden')
 return value

def execution_plan(value):
 if value['schema_version']==2:
  return {'node_id':value['node_id'],'producer_id':'research-01','display_name':'研究工蜂一号','execution':'NOT_STARTED','mode':'LOCAL_RESEARCH_ONLY','container_root':'/qf/runtime','container_data':'/qf/data','argv':[value['python'],'-B',value['root']+'/adapters/macos/run_local_factory.py','--node-config',value['root']+'/node.json'],'host_mounts':[],'private_keys_mounted':False,'network':'none','source_commit':value['source_commit'],'source_manifest_sha256':value['source_manifest_sha256'],'N':1,'runtime_acceptance':'CANDIDATE_REQUIRES_REAL_RESEARCH_AND_RECOVERY_PROOF'}
 # The existing runner resolves its frozen per-job datadir from config; do not
 # inject a rejected task field or silently rewrite existing data identities.
 root=value['root'];sep='\\'if value['platform']=='windows'else'/'
 loop=root.rstrip('/\\')+sep+'producer'+sep+'loop.py'
 return {'node_id':value['node_id'],'argv':[value['python'],'-B',loop,'--root',root,'--resident'],
  'environment':{'QF_THIN_ROOT':root,'QF_THIN_PYTHON':value['python']},'data_dir_required_in_frozen_config':value['data_dir'],
   'execution':'NOT_STARTED','pairing':'SAME_PRODUCER_EXPLICIT_SERIAL_KEY_ROTATION_REQUIRED','producer_id':'local-01-qfthin','source_version':'FIXED_TAG_REQUIRED',
   'runtime_acceptance':'ARM64_L0_CONFIGURATION_AND_FEEDBACK_RECOVERY_NOT_VERIFIED',
  'old_worker214_migrated':False,'accounts_or_private_keys_copied':False}

def installation_plan(repo,commit):
 _need(type(commit)is str and re.fullmatch('[0-9a-f]{40}',commit),'fixed_node_commit')
 repo=Path(repo).resolve()
 def git(*args):return subprocess.check_output(['git','-C',str(repo),'--no-replace-objects',*args],stderr=subprocess.DEVNULL,timeout=10)
 _need(git('cat-file','-t',commit).strip()==b'commit','node_commit_object')
 _need(0<int(git('cat-file','-s',commit+':producer/node_installation_v1.json'))<=8192,'node_installation_policy_bound')
 policy=json.loads(git('show',commit+':producer/node_installation_v1.json'))
 legacy=policy.get('schema_version')==1
 directories,required=(LEGACY_SOURCE_DIRS,LEGACY_SOURCE_FILES)if legacy else(SOURCE_DIRS,PORTABLE_SOURCE_FILES if policy.get('schema_version')==2 else SOURCE_FILES)
 _need(type(policy.get('schema_version'))is int and policy['schema_version']in(1,2,3)and policy.get('consumer')=='producer/node_runtime_v1.py'and policy.get('source_directories')==list(directories)and policy.get('source_files')==list(required),'node_installation_allowlist')
 names=[p.decode()for p in git('ls-tree','-r','--name-only','-z',commit).split(b'\0')if p]
 selected=sorted(n for n in names if n in required or legacy and any(n.startswith(p)and n.endswith('.py')for p in directories))
 _need(set(required)<=set(selected)and 1<=len(selected)<=128,'node_source_set')
 rows={}
 for n in selected:
  row=git('ls-tree','-z',commit,'--',n).split(b'\0');_need(len(row)==2 and row[0].startswith((b'100644 blob ',b'100755 blob ')),'node_regular_source_blob')
  raw=git('show',commit+':'+n);_need(0<len(raw)<=262144,'node_source_bound')
  prefix='producer/windows_runtime/'if legacy else'core/'
  target=n.removeprefix(prefix)if n.startswith(prefix)else'dashboard/PIPELINE.md'if n=='PIPELINE.md'else n
  _need(target not in rows and not target.endswith(('.cmd','.vbs','.ps1')),'node_target_boundary')
  rows[target]={'git_path':n,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
 result={'schema_version':policy['schema_version'],'source_commit':commit,'files':rows,'installation':'NOT_PERFORMED','windows_startup_adapters_included':False,'worker214_or_secrets_included':False}
 if not legacy:result['source_layout']='R51_CORE_CANDIDATE' if policy['schema_version']==2 else 'R53_MINI_LOCAL_FACTORY_CANDIDATE'
 return result

def main():
 a=argparse.ArgumentParser();a.add_argument('--node-config',type=Path,required=True);a.add_argument('--source-root',type=Path);a.add_argument('--source-commit');a.add_argument('--check-paths',action='store_true');v=a.parse_args()
 node=load_node(v.node_config,require_paths=v.check_paths);out={'node':node,'launch_plan':execution_plan(node),'actual_core_started':False,'actual_node_accepted':False}
 if v.source_root is not None:_need(v.source_commit is not None,'node_source_commit_required');out['installation_plan']=installation_plan(v.source_root,v.source_commit)
 print(json.dumps(out,sort_keys=True));return 0
if __name__=='__main__':raise SystemExit(main())
