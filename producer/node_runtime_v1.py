"""Local node preparation only: validate paths and produce a bounded launch/install plan.
No scheduler, subprocess launch, pairing, credential access, state mutation or remote command API.
"""
from pathlib import Path,PureWindowsPath
import argparse,hashlib,json,os,re,subprocess,sys
FIELDS={'schema_version','node_id','platform','root','python','data_dir'}
SOURCE_DIRS=('producer/windows_runtime/producer/',)
SOURCE_FILES=('producer/closed_jobs_v1.py', 'producer/cost_quote_units_v2.py', 'producer/cost_quote_window_v2.py', 'producer/l0_downstream_selector_v2.py', 'producer/l0_pair_selector_v1.py', 'producer/l0_refinement_v1.py', 'producer/l0_run_files_v1.py', 'producer/l0_vectorized_v1.py', 'producer/node_installation_v1.json', 'producer/node_runtime_v1.py', 'producer/windows_runtime/runner/research_item.py')

def _need(ok,reason):
 if not ok:raise ValueError(reason)
def load_node(path,*,require_paths=False):
 path=Path(path);_need(not path.is_symlink()and path.is_file()and path.stat().st_size<=8192,'node_config_regular_bound')
 def pairs(rows):
  v={}
  for k,x in rows:_need(k not in v,'duplicate_node_field');v[k]=x
  return v
 value=json.loads(path.read_bytes(),object_pairs_hook=pairs)
 _need(type(value)is dict and set(value)==FIELDS and type(value['schema_version'])is int and value['schema_version']==1,'node_schema')
 _need(type(value['node_id'])is str and re.fullmatch('[a-z0-9][a-z0-9-]{1,63}',value['node_id'])and value['platform']in('windows','linux','darwin'),'node_identity_shape')
 for k in ('root','python','data_dir'):
  x=value[k];_need(type(x)is str and 0<len(x)<=1024 and '\0'not in x,'node_path_type')
  if value['platform']=='windows':_need(PureWindowsPath(x).is_absolute()and '..'not in PureWindowsPath(x).parts,'node_absolute_path')
  else:_need(Path(x).is_absolute()and '..'not in Path(x).parts and '\\'not in x,'node_absolute_path')
 if require_paths:
  expected='windows'if os.name=='nt'else'darwin'if sys.platform=='darwin'else'linux'
  _need(value['platform']==expected,'node_platform_not_this_host')
  for k in ('root','data_dir','python'):
   p=Path(value[k]);_need(p.resolve(strict=True)==p and not p.is_symlink(),'node_physical_path')
   _need(p.is_file()if k=='python'else p.is_dir(),'node_path_missing')
  cfg=Path(value['root'])/'config/qfthin_bt.json';_need(cfg.resolve(strict=True)==cfg and cfg.is_file()and cfg.stat().st_size<=50000,'node_research_config')
  c=json.loads(cfg.read_bytes());_need(c.get('datadir')==value['data_dir'],'node_data_binding_not_overridden')
 return value

def execution_plan(value):
 # The existing runner resolves its frozen per-job datadir from config; do not
 # inject a rejected task field or silently rewrite existing data identities.
 root=value['root'];sep='\\'if value['platform']=='windows'else'/'
 loop=root.rstrip('/\\')+sep+'producer'+sep+'loop.py'
 return {'node_id':value['node_id'],'argv':[value['python'],'-B',loop,'--root',root,'--resident'],
  'environment':{'QF_THIN_ROOT':root,'QF_THIN_PYTHON':value['python']},'data_dir_required_in_frozen_config':value['data_dir'],
  'execution':'NOT_STARTED','pairing':'EXISTING_INDEPENDENT_NEW_IDENTITY_REQUIRED','source_version':'FIXED_TAG_REQUIRED',
  'old_worker214_migrated':False,'accounts_or_private_keys_copied':False}

def installation_plan(repo,commit):
 _need(type(commit)is str and re.fullmatch('[0-9a-f]{40}',commit),'fixed_node_commit')
 repo=Path(repo).resolve()
 def git(*args):return subprocess.check_output(['git','-C',str(repo),'--no-replace-objects',*args],stderr=subprocess.DEVNULL,timeout=10)
 _need(git('cat-file','-t',commit).strip()==b'commit','node_commit_object')
 _need(0<int(git('cat-file','-s',commit+':producer/node_installation_v1.json'))<=8192,'node_installation_policy_bound')
 policy=json.loads(git('show',commit+':producer/node_installation_v1.json'))
 _need(policy.get('schema_version')==1 and policy.get('consumer')=='producer/node_runtime_v1.py'and policy.get('source_directories')==list(SOURCE_DIRS)and policy.get('source_files')==list(SOURCE_FILES),'node_installation_allowlist')
 names=[p.decode()for p in git('ls-tree','-r','--name-only','-z',commit).split(b'\0')if p]
 selected=sorted(n for n in names if n in SOURCE_FILES or any(n.startswith(p)and n.endswith('.py')for p in SOURCE_DIRS))
 _need(set(SOURCE_FILES)<=set(selected)and 1<=len(selected)<=128,'node_source_set')
 rows={}
 for n in selected:
  row=git('ls-tree','-z',commit,'--',n).split(b'\0');_need(len(row)==2 and row[0].startswith((b'100644 blob ',b'100755 blob ')),'node_regular_source_blob')
  raw=git('show',commit+':'+n);_need(0<len(raw)<=262144,'node_source_bound')
  target=n.removeprefix('producer/windows_runtime/')if n.startswith('producer/windows_runtime/')else n
  rows[target]={'git_path':n,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
 return {'schema_version':1,'source_commit':commit,'files':rows,'installation':'NOT_PERFORMED','windows_startup_adapters_included':False,'worker214_or_secrets_included':False}

def main():
 a=argparse.ArgumentParser();a.add_argument('--node-config',type=Path,required=True);a.add_argument('--source-root',type=Path);a.add_argument('--source-commit');a.add_argument('--check-paths',action='store_true');v=a.parse_args()
 node=load_node(v.node_config,require_paths=v.check_paths);out={'node':node,'launch_plan':execution_plan(node),'actual_core_started':False,'actual_node_accepted':False}
 if v.source_root is not None:_need(v.source_commit is not None,'node_source_commit_required');out['installation_plan']=installation_plan(v.source_root,v.source_commit)
 print(json.dumps(out,sort_keys=True));return 0
if __name__=='__main__':raise SystemExit(main())
