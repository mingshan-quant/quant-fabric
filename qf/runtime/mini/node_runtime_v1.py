"""Explicit local unsigned profile; the default interface only prepares node plans.
Local execution uses the original Loop lock/job and runner process receipt protocols.
"""
from pathlib import Path
import argparse,ast,hashlib,json,math,os,re,subprocess,sys
FIELDS={'schema_version','node_id','platform','root','python','data_dir'}
LOCAL_FIELDS=FIELDS|{'runtime_root','input_version'}
SOURCE_DIRS=('core/producer/',)
SHARED_SOURCE_FILES=('producer/closed_jobs_v1.py', 'producer/cost_quote_units_v2.py', 'producer/cost_quote_window_v2.py', 'producer/node_installation_v1.json', 'producer/node_runtime_v1.py', 'producer/forward_paper_eligibility.py', 'producer/paper_account_snapshot.py', 'producer/paper_forward_comparison.py', 'producer/freqai_research.py', 'producer/freqai_frozen_strategy.py', 'producer/native_daily_summary.py')
SOURCE_FILES=SHARED_SOURCE_FILES+('core/producer/consume_cost_observation.py', 'core/producer/consume_cost_quote_v2.py', 'core/producer/consume_feedback.py', 'core/producer/continuing_plan.py', 'core/producer/contract_v1.py', 'core/producer/cost_application_preparer_v1.py', 'core/producer/cost_application_proposal_v1.py', 'core/producer/cost_application_runtime_v1.py', 'core/producer/cost_application_target_v1.py', 'core/producer/cost_feedback_v1.py', 'core/producer/feedback_state.py', 'core/producer/historical_research_v1.py', 'core/producer/history_runtime.py', 'core/producer/input_versions.py', 'core/producer/loop.py', 'core/producer/pack_new.py', 'core/producer/pair_context_v1.py', 'core/producer/refresh_hub_status.py', 'core/producer/result_delivery.py', 'core/producer/supply_core.py', 'core/producer/throughput.py', 'core/runner/research_item.py')
SOURCE_FILES=SOURCE_FILES+('core/producer/semantic_ast_v1.py','core/producer/analysis_gate_v1.py','core/producer/forward_paper_prepare.py')
# Registered native history and paired-cost jobs are consumers of this same
# installed runtime, including their dynamically loaded strategies and model.
SOURCE_FILES=SOURCE_FILES+('producer/freqai_historical_run.py','producer/paired_backtest.py',
 'producer/research_evaluation.py','producer/backtest_observation.py','producer/research_funding_clock.py','producer/funding_source_lineage_v1.py',
 'producer/expression_inputs_v1.py','producer/expression_snapshot_v1.py','producer/expression_reference_runner_v1.py','producer/expression_b_structural_v1.py',
 'producer/expression_f8_recursive_child_v1.py','producer/expression_f8_recursive_proof_v1.py','producer/expression_f8_analysis_child_v1.py',
 'producer/expression_generic_analysis_child_v1.py',
 'producer/freqai_historical_strategy.py','producer/freqai_multi_target_strategy.py','producer/freqai_fit_observation.py',
 'producer/freqai/QFMultiTargetRegressor.py','producer/freqai/QFCachedPredictionReader.py','producer/historical_trend_strategy.py',
 'producer/historical_panel_strategy.py', 'producer/historical_return_strategy.py',
 'producer/generated_history_supply.py','producer/fine_analysis_bridge.py','producer/fine_analysis_plan_v1.py','core/producer/research_generator.py','core/producer/research_allocation.py')
SOURCE_FILES += ('producer/fine_analysis_plan_v4_research.py','producer/expression_startup_identity_research_v1.py',
 'producer/expression_closed_comparison_research_v1.py')
SOURCE_FILES += ('producer/expression_renderer_research_v1.py','producer/expression_input_research_v1.py',
 'producer/expression_preheat_research_v1.py','producer/expression_pit_lineage_v1.py','producer/pit_history.py','core/producer/development_funnel.py',
 'tools/run_research_block.py','tools/alpha_factory.py','tools/research_batch.py','tools/panel_from_pit.py','tools/vec_panel_screen.py')

SOURCE_FILES += (
    'core/producer/generated_return_package.py',
    'core/producer/generated_return_replay.py',
    'core/producer/generated_return_risk.py',
    'producer/generated_return_probe.py',
    'producer/contract_v1.py',
    'producer/live_retirement_signer_v1.py',
)
SOURCE_FILES += ('producer/expression_generic_activity_v1.py',)

LEGACY_SOURCE_FILES = SOURCE_FILES
SOURCE_FILES += ('core/producer/automatic_research_tail.py',
                 'core/producer/research_reservation_snapshot.py')
SHARDLESS_SOURCE_FILES = SOURCE_FILES
SOURCE_FILES += ('core/producer/research_tail_shards.py',)
PRE_FEE_SOURCE_FILES = SOURCE_FILES
SOURCE_FILES += ('core/producer/research_fee_snapshot.py',)
PRE_FORWARD_SOURCE_FILES = SOURCE_FILES
SOURCE_FILES += ('producer/expression_dynamic_research_v1.py',)

# Exact ordered policy from the pre-integration main release; never inferred from the current list.
MAIN_846_SOURCE_FILES = (
    'producer/closed_jobs_v1.py',
    'producer/cost_quote_units_v2.py',
    'producer/cost_quote_window_v2.py',
    'producer/node_installation_v1.json',
    'producer/node_runtime_v1.py',
    'producer/forward_paper_eligibility.py',
    'producer/paper_account_snapshot.py',
    'producer/paper_forward_comparison.py',
    'producer/freqai_research.py',
    'producer/freqai_frozen_strategy.py',
    'producer/native_daily_summary.py',
    'core/producer/consume_cost_observation.py',
    'core/producer/consume_cost_quote_v2.py',
    'core/producer/consume_feedback.py',
    'core/producer/continuing_plan.py',
    'core/producer/contract_v1.py',
    'core/producer/cost_application_preparer_v1.py',
    'core/producer/cost_application_proposal_v1.py',
    'core/producer/cost_application_runtime_v1.py',
    'core/producer/cost_application_target_v1.py',
    'core/producer/cost_feedback_v1.py',
    'core/producer/feedback_state.py',
    'core/producer/historical_research_v1.py',
    'core/producer/history_runtime.py',
    'core/producer/input_versions.py',
    'core/producer/loop.py',
    'core/producer/pack_new.py',
    'core/producer/pair_context_v1.py',
    'core/producer/refresh_hub_status.py',
    'core/producer/result_delivery.py',
    'core/producer/supply_core.py',
    'core/producer/throughput.py',
    'core/runner/research_item.py',
    'core/producer/semantic_ast_v1.py',
    'core/producer/analysis_gate_v1.py',
    'core/producer/forward_paper_prepare.py',
    'producer/freqai_historical_run.py',
    'producer/paired_backtest.py',
    'producer/research_evaluation.py',
    'producer/backtest_observation.py',
    'producer/research_funding_clock.py',
    'producer/freqai_historical_strategy.py',
    'producer/freqai_multi_target_strategy.py',
    'producer/freqai_fit_observation.py',
    'producer/freqai/QFMultiTargetRegressor.py',
    'producer/freqai/QFCachedPredictionReader.py',
    'producer/historical_trend_strategy.py',
    'producer/historical_panel_strategy.py',
    'producer/historical_return_strategy.py',
    'producer/generated_history_supply.py',
    'core/producer/research_generator.py',
    'core/producer/research_allocation.py',
    'core/producer/generated_return_package.py',
    'core/producer/generated_return_replay.py',
    'core/producer/generated_return_risk.py',
    'producer/generated_return_probe.py',
    'producer/contract_v1.py',
    'producer/live_retirement_signer_v1.py',
    'core/producer/automatic_research_tail.py',
    'core/producer/research_reservation_snapshot.py',
    'core/producer/research_tail_shards.py',
    'core/producer/research_fee_snapshot.py',
)
MAIN_HISTORY_POLICIES = (MAIN_846_SOURCE_FILES, MAIN_846_SOURCE_FILES[:61],
                         MAIN_846_SOURCE_FILES[:60], MAIN_846_SOURCE_FILES[:58])

def _need(ok,reason):
 if not ok:raise ValueError(reason)
RESEARCH_CONTAINER_NANO_CPUS=14_000_000_000  # real VM CPU count (Colima quant-fabric), was 2

def container_resources(node):
 # Serialized into the existing frozen guest_env; old installations keep their budget.
 value=node.get('container_resources',{'memory_bytes':4*1024**3,'nano_cpus':RESEARCH_CONTAINER_NANO_CPUS})
 _need(type(value)is dict and set(value)=={'memory_bytes','nano_cpus'}
  and type(value['memory_bytes'])is int and 6*1024**2<=value['memory_bytes']<2**63
  and type(value['nano_cpus'])is int and 0<value['nano_cpus']<2**63,'container_resources')
 return value

def load_node(path,*,require_paths=False):
 path=Path(path);_need(not path.is_symlink()and path.is_file()and path.stat().st_size<=8192,'node_config_regular_bound')
 def pairs(rows):
  v={}
  for k,x in rows:_need(k not in v,'duplicate_node_field');v[k]=x
  return v
 value=json.loads(path.read_bytes(),object_pairs_hook=pairs)
 _need(type(value)is dict and type(value.get('schema_version'))is int and value['schema_version']in(1,2)
  and (set(value)==FIELDS if value['schema_version']==1 else set(value)in(LOCAL_FIELDS,LOCAL_FIELDS|{'container_resources'})),'node_schema')
 local=value['schema_version']==2
 if local:container_resources(value)
 if local:_need(value['platform']=='darwin'and type(value['input_version'])is str and re.fullmatch('[0-9a-f]{64}',value['input_version']),'local_node_frozen_input')
 _need(type(value['node_id'])is str and re.fullmatch('[a-z0-9][a-z0-9-]{1,63}',value['node_id'])and value['platform']in('linux','darwin'),'node_identity_shape')
 for k in ('root','python','data_dir')+ (('runtime_root',)if local else()):
  x=value[k];_need(type(x)is str and 0<len(x)<=1024 and '\0'not in x,'node_path_type')
  _need(Path(x).is_absolute()and '..'not in Path(x).parts and '\\'not in x,'node_absolute_path')
 if require_paths:
  expected='windows'if os.name=='nt'else'darwin'if sys.platform=='darwin'else'linux'
  _need(value['platform']==expected,'node_platform_not_this_host')
  for k in (('root','python')if local else('root','data_dir','python')):
   p=Path(value[k]);_need(p.resolve(strict=True)==p and not p.is_symlink(),'node_physical_path')
   _need(p.is_file()if k=='python'else p.is_dir(),'node_path_missing')
  if not local:
   cfg=Path(value['root'])/'config/qfthin_bt.json';_need(cfg.resolve(strict=True)==cfg and cfg.is_file()and cfg.stat().st_size<=50000,'node_research_config')
   c=json.loads(cfg.read_bytes());_need(c.get('datadir')==value['data_dir'],'node_data_binding_not_overridden')
 return value

def execution_plan(value):
 # The existing runner resolves its frozen per-job datadir from config; do not
 # inject a rejected task field or silently rewrite existing data identities.
 if value['schema_version']==2:
  return {'execution':'NOT_STARTED','required_entry':'--start-local-once; explicit --preregister-local for pre-outcome registration',
   'host_staging_root':value['root'],'container_runtime_root':value['runtime_root'],'input_version':value['input_version'],
   'engine_profile':LOCAL_ENGINE,'scope':'SINGLE_LOCAL_UNSIGNED; NO_HUB_SIGN_UPLOAD_LIVE'}
 root=value['root'];loop=root.rstrip('/')+'/producer/loop.py'
 return {'node_id':value['node_id'],'argv':[value['python'],'-B',loop,'--root',root,'--resident'],
  'environment':{'QF_THIN_ROOT':root,'QF_THIN_PYTHON':value['python']},'data_dir_required_in_frozen_config':value['data_dir'],
   'execution':'NOT_STARTED','pairing':'RESEARCH_01_REQUIRED','producer_id':'UNKNOWN','required_producer_id':'research-01','source_version':'FIXED_TAG_REQUIRED',
   'runtime_acceptance':'ARM64_CONFIGURATION_AND_FEEDBACK_RECOVERY_NOT_VERIFIED',
   'old_R41_history':'SOURCE_CHANGED_MANIFESTS_REQUIRE_REVIEW_NO_AUTOMATIC_REBIND',
   'research_01_registration_receipt':'UNKNOWN','old_producer_new_writes_frozen_receipt':'UNKNOWN',
  'old_worker214_migrated':False,'accounts_or_private_keys_copied':False}

def installed_source_name(git_path):
 # Both contracts have existing users. Keep the thin package protocol at its old path.
 if git_path == 'producer/contract_v1.py':
  return 'producer/signed_wire_contract_v1.py'
 if git_path == 'core/producer/development_funnel.py':return git_path
 return git_path.removeprefix('core/')


def installation_plan(repo,commit,*,source=None):
 _need(type(commit)is str and re.fullmatch('[0-9a-f]{40}',commit),'fixed_node_commit')
 repo=Path(repo).resolve()
 def git(*args):return subprocess.check_output(['git','-C',str(repo),'--no-replace-objects',*args],stderr=subprocess.DEVNULL,timeout=10)
 policy_name='producer/node_installation_v1.json'
 if source is None:
  _need(git('cat-file','-t',commit).strip()==b'commit','node_commit_object')
  _need(0<int(git('cat-file','-s',commit+':'+policy_name))<=8192,'node_installation_policy_bound')
 else:
  _need(source.repo==repo and source.commit==commit,'node_git_source_identity')
 def read(name,limit=262144):
  return git('show',commit+':'+name) if source is None else source.read(name,max_bytes=limit)
 policy_raw=read(policy_name,8192)
 _need(0<len(policy_raw)<=8192,'node_installation_policy_bound')
 policy=json.loads(policy_raw)
 directories=SOURCE_DIRS
 declared=policy.get('source_files')
 policies=(SOURCE_FILES,PRE_FORWARD_SOURCE_FILES,PRE_FEE_SOURCE_FILES,SHARDLESS_SOURCE_FILES,
           LEGACY_SOURCE_FILES,*MAIN_HISTORY_POLICIES)
 required=next((p for p in policies if declared==list(p)),None)
 _need(required is not None,'node_installation_allowlist')
 main_history=any(required is p for p in MAIN_HISTORY_POLICIES)
 _need(type(policy.get('schema_version'))is int and policy['schema_version']==3 and policy.get('consumer')=='producer/node_runtime_v1.py'and policy.get('source_directories')==list(directories),'node_installation_allowlist')
 if required is PRE_FORWARD_SOURCE_FILES:
  plan=read('producer/fine_analysis_plan_v4_research.py')
  _need(b'expression_dynamic_research_v1' not in plan,'node_legacy_source_requires_forward_module')
 if required is not SOURCE_FILES and required is not PRE_FORWARD_SOURCE_FILES and not (main_history and len(required)==62):
  # A historical manifest is valid only if it does not hide this new import.
  for name in required:
   if name.endswith('.py'):
    raw=read(name)
    if name=='producer/node_runtime_v1.py':
     try:tree=ast.parse(raw)
     except (SyntaxError,ValueError) as error:raise ValueError('node_legacy_source_invalid') from error
     imports=[alias.name for node in ast.walk(tree) if isinstance(node,ast.Import) for alias in node.names]
     imports += [node.module or '' for node in ast.walk(tree) if isinstance(node,ast.ImportFrom)]
     imports += [alias.name for node in ast.walk(tree) if isinstance(node,ast.ImportFrom) for alias in node.names]
     _need(not any('research_fee_snapshot' in module.split('.') for module in imports),'node_legacy_source_requires_fee_module')
    else:
     _need(b'research_fee_snapshot' not in raw,'node_legacy_source_requires_fee_module')
  # Historical releases must not declare a list which hides code they import.
  previous_input=read('core/producer/input_versions.py')
  if (main_history and len(required)<=60) or (not main_history and required is not PRE_FEE_SOURCE_FILES):
   _need(b'research_tail_shards' not in previous_input,'node_legacy_source_requires_tail_modules')
  if (main_history and len(required)==60) or (not main_history and required is SHARDLESS_SOURCE_FILES):
   previous_tail=read('core/producer/automatic_research_tail.py')
   _need(b'research_tail_shards' not in previous_tail,'node_legacy_source_requires_tail_modules')
  if (main_history and len(required)==58) or (not main_history and required is LEGACY_SOURCE_FILES):
   _need(b'automatic_research_tail' not in previous_input and b'research_reservation_snapshot' not in previous_input,'node_legacy_source_requires_tail_modules')
 names=source.names() if source is not None else [p.decode()for p in git('ls-tree','-r','--name-only','-z',commit).split(b'\0')if p]
 selected=sorted(n for n in names if n in required)
 _need(set(required)<=set(selected)and 1<=len(selected)<=128,'node_source_set')
 rows={}
 moved={}
 for n in selected:
  path=n
  if source is None:
   row=git('ls-tree','-z',commit,'--',path).split(b'\0')
   _need(len(row)==2 and row[0].startswith((b'100644 blob ',b'100755 blob ')),'node_regular_source_blob')
  else:
   path,_=source.position(n)
  raw=read(n);_need(0<len(raw)<=262144,'node_source_bound')
  target=installed_source_name(n)
  _need(target not in rows and not target.endswith(('.cmd','.vbs','.ps1')),'node_target_boundary')
  # Installed readers bind the original logical name. Keep Git locations separate.
  if path!=n:moved[n]=path
  rows[target]={'git_path':n,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
 result={'schema_version':policy['schema_version'],'source_commit':commit,'files':rows,'installation':'NOT_PERFORMED','windows_startup_adapters_included':False,'worker214_or_secrets_included':False}
 if moved:result['source_git_paths']=moved
 result['source_layout']='R53_CORE_SOURCE_CANDIDATE'
 return result

LOCAL_IMAGE="freqtradeorg/freqtrade@sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c"
# This backend's image ID is the OCI target manifest, not the config blob.
LOCAL_EXECUTION_ID="sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c"
LOCAL_ENGINE={"version":"2026.10","platform":"linux/arm64",
 "manifest_digest":"sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c",
 "config_digest":"sha256:2db48eaa849310f0b5d274882b0aa53eeb5e72eee4ec97e9c10131bdd14cfcf4",
 "python":"3.14.10","numpy":"2.5.4","pandas":"3.0.6","psutil":"7.2.2","ccxt":"4.5.90",
 "executable":"/usr/local/bin/python3.14","uid":1000,"gid":1000,"home":"/home/ftuser"}
LOCAL_ENGINE_11 = dict(
    LOCAL_ENGINE, version="2026.11",
    manifest_digest="sha256:0aca0d03bcddab1a767b3e1afb859f8ea27be6b588bdad614997b6dbc99b0f4a",
    config_digest="sha256:da5eb20da593129c597db43d88bc70918774584ea2f6cc4703913efa7c4a4a63",
    numpy="2.5.5", pandas="3.1.1", ccxt="4.5.94",
)
LOCAL_IMAGE_11 = "freqtradeorg/freqtrade@" + LOCAL_ENGINE_11["manifest_digest"]
LOCAL_ENGINES = {LOCAL_IMAGE: LOCAL_ENGINE, LOCAL_IMAGE_11: LOCAL_ENGINE_11}
LOCAL_EXTRAS=("producer/__init__.py","producer/runtime_context_v1.py","producer/public_market_proxy_v1.py",
 # Paper readiness, forward capture and retained-feedback readers all verify this contract.
 "executor/__init__.py","executor/account_native_client.py","executor/daily_probe_ctl.py","executor/position_policy.py")


def local_installation_plan(repo,commit,tag,*,engine_image=LOCAL_IMAGE,source=None):
 _need(type(engine_image) is str and engine_image in LOCAL_ENGINES,'local_fixed_source_or_engine')
 _need(type(tag)is str and re.fullmatch(
  r'(?:r53-mini-|r55-mini-)[a-z0-9][a-z0-9.-]{0,90}'if os.environ.get('QF_NATIVE_TEST_RESIDENT')=='1'
  else r'r53-mini-[a-z0-9][a-z0-9.-]{0,90}',tag),'local_fixed_tag')
 result=installation_plan(repo,commit) if source is None else installation_plan(repo,commit,source=source)
 _need(result['schema_version']==3,'local_current_core_required')
 for name in LOCAL_EXTRAS:
  path=name
  if source is None:
   raw=subprocess.check_output(['git','-C',str(repo),'--no-replace-objects','show',commit+':'+name],timeout=10)
  else:
   path,_=source.position(name)
   raw=source.read(name,max_bytes=262144)
  _need(0<len(raw)<=262144,'local_optional_source_bound')
  if path!=name:result.setdefault('source_git_paths',{})[name]=path
  result['files'][name]={'git_path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
 for row in result['files'].values():
  physical=result.get('source_git_paths',{}).get(row['git_path'],row['git_path'])
  tree=subprocess.check_output(['git','-C',str(repo),'--no-replace-objects','ls-tree',commit,'--',physical],timeout=10).decode().split()
  _need(tree[0]in('100644','100755'),'local_regular_source');row['mode']=tree[0]
 result.update(source_tag=tag,engine_image=engine_image,engine_profile=LOCAL_ENGINES[engine_image],
  scope='LOCAL_UNSIGNED_ONE_EXISTING_PLAN',installation='NOT_PERFORMED')
 return result


def _local_source_contract(root):
 import stat
 root=Path(root);_need(root.is_absolute()and root.resolve()==root,'local_resolved_root')
 manifest=root/'NODE_SOURCE_MANIFEST.json';_need(manifest.resolve()==manifest and manifest.is_file()and not manifest.is_symlink(),'local_manifest_regular')
 with manifest.open('rb')as f:raw=f.read(524289)
 _need(0<len(raw)<=524288 and hashlib.sha256(raw).hexdigest()==os.environ.get('QF_NODE_SOURCE_MANIFEST_SHA256'),'local_manifest_pin')
 value=json.loads(raw)
 image=os.environ.get('QF_NATIVE_ENGINE_IMAGE',LOCAL_IMAGE)
 _need(value.get('source_commit')==os.environ.get('QF_NATIVE_SOURCE_COMMIT')and value.get('source_tag')==os.environ.get('QF_NATIVE_SOURCE_TAG')
  and re.fullmatch(r'[0-9a-f]{40}',value.get('source_commit',''))and re.fullmatch(
   r'(?:r53-mini-|r55-mini-)[a-z0-9][a-z0-9.-]{0,90}'if os.environ.get('QF_NATIVE_TEST_RESIDENT')=='1'
   else r'r53-mini-[a-z0-9][a-z0-9.-]{0,90}',value.get('source_tag',''))
  and image in LOCAL_ENGINES and value.get('engine_image')==image
  and value.get('engine_profile')==LOCAL_ENGINES[image],'local_fixed_source_or_engine')
 targets={installed_source_name(n) for n in SOURCE_FILES}|set(LOCAL_EXTRAS)
 _need(set(value.get('files',{}))==targets,'local_exact_source_set')
 for folder in('producer','runner','dashboard','executor'):
  actual={p.relative_to(root).as_posix()for p in(root/folder).rglob('*')if p.is_file()or p.is_symlink()}
  _need(actual=={n for n in targets if n.startswith(folder+'/')},'local_source_extra_or_missing_files')
 for name,pin in value['files'].items():
  _need(type(name)is str and not name.startswith('/')and '..'not in name.split('/')and '\\'not in name,'local_source_path')
  path=root/name;_need(path.resolve()==path and path.is_file()and not path.is_symlink(),'local_source_regular')
  st=path.stat()
  with path.open('rb')as f:body=f.read(262145)
  _need(0<len(body)<=262144 and len(body)==pin['bytes']and hashlib.sha256(body).hexdigest()==pin['sha256']
   and pin['mode']==('100755'if st.st_mode&0o111 else'100644'),'local_source_bytes_mode')
 return value


def _inside_local_check(root):
 native=os.environ.get('QF_NATIVE_TEST_RESIDENT')=='1'
 offline=os.environ.get('QF_NATIVE_TEST_OFFLINE_ONCE')=='1'
 interfaces=sorted(p.name for p in Path('/sys/class/net').iterdir())
 _need(sys.platform=='linux'and interfaces==(['eth0','lo']if native and not offline else['lo']),
  'native_explicit_bridge_required'if native else'local_network_none_required')
 _need(os.getuid()==1000 and os.getgid()==1000 and os.environ.get('HOME')==LOCAL_ENGINE['home']
  and str(Path(sys.executable).resolve())==LOCAL_ENGINE['executable'],'local_vendor_identity')
 _need(os.environ.get('QF_LOCAL_RESEARCH_ONLY')=='1'and os.environ.get('QF_RESEARCH_CONCURRENCY')=='1','local_single_unsigned_mode')
 _need(sys.dont_write_bytecode and os.environ.get('PYTHONDONTWRITEBYTECODE')=='1'and sys.pycache_prefix==str(Path(root)/'tmp/fresh-pycache'),'local_empty_pycache_contract')
 _need(not Path(sys.pycache_prefix).exists()or not any(Path(sys.pycache_prefix).rglob('*')),'local_empty_pycache_required')
 result=_local_source_contract(root)
 if native:
  from producer import runtime_context_v1 as R
  R.native_policy(root)
 return result


def local_backtest_config(context, *, cost2x=False):
    """Only the frozen economic projection plus fixed offline execution paths."""
    from producer import runtime_context_v1 as R
    import public_market_proxy_v1 as Public
    cfg=R.execution_config(context["config"],input_manifest=context.get("manifest"))
    if type(cost2x)is not bool:raise ValueError("local_cost2x_type")
    fee=cfg["fee"]
    cfg["fee"]=fee*2 if cost2x else fee
    if not math.isfinite(cfg["fee"])or cfg["fee"]<0:raise ValueError("local_fee_finite")
    cfg.update(datadir=context["config"]["datadir"],dataformat_ohlcv="json",dataformat_trades="json")
    cfg["exchange"]["ccxt_config"]={"enableRateLimit":True,"options":{"fetchMarkets":{"types":["linear"]}},
        "urls":{"api":{"fapiPublic":Public.ENDPOINT}}}
    return cfg


def _metrics_regular_file(path, *, keep_bytes=False, max_bytes=None, copy_to=None):
    """Read one stable regular file without blocking on a substituted FIFO."""
    import stat
    path = Path(path)
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    fd = os.open(path, flags)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or (max_bytes is not None and before.st_size > max_bytes):
            raise ValueError("metrics_regular_file_required")
        digest = hashlib.sha256()
        chunks = [] if keep_bytes else None
        total = 0
        while True:
            chunk = os.read(fd, min(1024 * 1024, before.st_size - total + 1))
            if not chunk:
                break
            total += len(chunk)
            if total > before.st_size:
                raise ValueError("metrics_regular_file_changed")
            digest.update(chunk)
            if copy_to is not None:
                copy_to.write(chunk)
            if chunks is not None:
                chunks.append(chunk)
        after = os.fstat(fd)
        current = os.stat(path, follow_symlinks=False)
        def identity(s):
            return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        if identity(before) != identity(after) or identity(after) != identity(current) or total != after.st_size:
            raise ValueError("metrics_regular_file_changed")
        return total, digest.hexdigest(), b"".join(chunks) if chunks is not None else None
    finally:
        os.close(fd)


def exact_backtest_metrics(artifacts, invocation):
    """Financial metrics come from the unique stage-private original ZIP."""
    import io,math,zipfile
    import supply_core as S
    import research_item as Core
    args,frozen = invocation["argv"],invocation["input_binding"]
    if 'backtest_valuation_grid' in frozen and 'backtest_observation' not in frozen:
        raise ValueError('metrics_valuation_grid_requires_original_observation')
    def arg(name):
        if args.count(name) != 1 or args.index(name)+1 >= len(args):raise ValueError("metrics_invocation_option")
        return args[args.index(name)+1]
    def pairs(rows):
        result = {}
        for key,value in rows:
            if key in result:raise ValueError("metrics_duplicate_json_key")
            result[key] = value
        return result
    def nonfinite(_):raise ValueError("metrics_nonfinite_json")
    def document(raw):return json.loads(raw,object_pairs_hook=pairs,parse_constant=nonfinite)
    if args[:3] != ["-m","freqtrade","backtesting"] or arg("--cache") != "none":
        raise ValueError("metrics_requires_fresh_backtesting")
    strategy,interval = arg("--strategy"),arg("--timerange")
    directory = Path(arg("--backtest-directory")).resolve()
    zipped = [a for a in artifacts if a["path"].endswith(".zip")]
    if len(zipped) != 1:raise ValueError("metrics_unique_fresh_zip_required")
    artifact = zipped[0];path = Path(artifact["path"])
    if path.resolve().parent != directory:raise ValueError("metrics_artifact_binding")
    size, artifact_hash, zip_raw = _metrics_regular_file(path, keep_bytes=True, max_bytes=16_000_000)
    if size != artifact["bytes"] or not size or artifact_hash != artifact["sha256"]:
        raise ValueError("metrics_artifact_binding")
    cfg_path = Path(arg("--config"))
    _, _, cfg_raw = _metrics_regular_file(cfg_path, keep_bytes=True, max_bytes=16_000_000)
    cfg = document(cfg_raw)
    if Core.sha256_bytes(cfg_raw) != invocation["execution_config_sha256"] or cfg.get("datadir") != arg("--datadir"):
        raise ValueError("metrics_execution_config_binding")
    for name,pin in frozen["data_sha256"].items():
        source = Path(arg("--datadir"))/"futures"/name
        if Path(name).name != name:raise ValueError("metrics_data_changed")
        _, data_hash, _ = _metrics_regular_file(source, max_bytes=2_000_000_000)
        if data_hash != pin:raise ValueError("metrics_data_changed")
    with zipfile.ZipFile(io.BytesIO(zip_raw)) as archive:
        members = archive.infolist();names = [i.filename for i in members]
        if (not 1 <= len(members) <= 16 or len(set(names)) != len(names)
                or sum(i.file_size for i in members) > 64_000_000
                or any(i.is_dir() or i.flag_bits & 1 or i.file_size > 32_000_000
                    or Path(i.filename).name != i.filename or "\\" in i.filename
                    or (i.external_attr >> 16) & 0o170000 == 0o120000 for i in members)):
            raise ValueError("metrics_zip_boundary")
        documents = {n:document(archive.read(n)) for n in names if n.endswith(".json")}
        reports = [n for n,v in documents.items() if type(v) is dict and type(v.get("strategy")) is dict]
        configs = [n for n in names if n.endswith("_config.json")]
        strategies = [n for n in names if n.endswith("_"+strategy+".py")]
        if len(reports) != 1 or len(configs) != 1 or len(strategies) != 1:raise ValueError("metrics_zip_members")
        parameters = [n for n in documents if n.endswith("_"+strategy+".json")]
        if set(documents) != set(reports+configs+parameters) or len(parameters)>1:
            raise ValueError("metrics_unknown_json_member")
        # This literal D24 arm declares no parameter file/API/hyperopt override.
        # 2026.10 may export a separate used-parameters JSON; it is not a report.
        for name in parameters:
            value=documents[name]
            if (type(value) is not dict or value.get("strategy_name")!=strategy
                    or value.get("params")!={} or type(value.get("ft_stratparam_v"))is not int
                    or value["ft_stratparam_v"]!=1):raise ValueError("metrics_unfrozen_parameters")
        report_raw,export_raw,source_raw = [archive.read(rows[0]) for rows in (reports,configs,strategies)]
        if Core.sha256_bytes(source_raw) != frozen["strategy_sha256"]:raise ValueError("metrics_strategy_bytes")
        report,exported = document(report_raw),document(export_raw)
        if type(report) is not dict or type(report.get("strategy")) is not dict or set(report["strategy"]) != {strategy}:
            raise ValueError("metrics_strategy_class")
        result = report["strategy"][strategy]
        if (type(result) is not dict or result.get("strategy_name") != strategy or result.get("timerange") != interval
                or result.get("timeframe") != arg("--timeframe") or result.get("pairlist") != cfg["exchange"]["pair_whitelist"]):
            raise ValueError("metrics_report_input_binding")
        economics = ("fee","dry_run","stake_amount","dry_run_wallet","max_open_trades","trading_mode","margin_mode")
        if type(exported) is not dict or cfg.get("dry_run") is not True or any(exported.get(k) != cfg.get(k) for k in economics):
            raise ValueError("metrics_export_config_binding")
        count,trades = result.get("total_trades"),result.get("trades")
        if type(count) is not int or count < 0 or type(trades) is not list or len(trades) != count:
            raise ValueError("metrics_trade_count")
        if 'expression_b_economic_window' in frozen:
            _expression_b_check_trades(trades, frozen['expression_b_economic_window'])
        values = {"trades":count,"Absolute profit":result.get("profit_total_abs"),"Profit factor":result.get("profit_factor"),
            "Absolute drawdown":result.get("max_drawdown_abs"),"Total profit %":result.get("profit_total"),
            "Starting balance":result.get("starting_balance"),"Final balance":result.get("final_balance")}
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in values.values()):raise ValueError("metrics_required_numeric")
        values["Total profit %"] *= 100
        evidence = {"source":"EXACT_FRESH_BACKTEST_ZIP_V1","invocation_binding":S.digest(invocation),
            "artifact":artifact,"report_member":reports[0],"report_sha256":Core.sha256_bytes(report_raw),
            "strategy_sha256":Core.sha256_bytes(source_raw),"execution_config_sha256":Core.sha256_bytes(cfg_raw),
            "export_config_sha256":Core.sha256_bytes(export_raw),
            "parameter_files":{n:Core.sha256_bytes(archive.read(n))for n in parameters},
            "input_binding":frozen,"timerange":interval}
        if 'generated_return_costs' in frozen:
            from producer.historical_return_strategy import cost_breakdown
            evidence['generated_return_execution'] = cost_breakdown(
                trades, values["Absolute profit"], frozen['generated_return_costs'], cfg['qf_return_history'])
        if 'backtest_observation' in frozen:
            if (exported.get('available_capital') != cfg.get('available_capital')
                    or cfg['available_capital'] != cfg['dry_run_wallet']
                    or result['starting_balance'] != cfg['dry_run_wallet']):
                raise ValueError('metrics_observation_capital_binding')
            from producer.backtest_observation import read_observation, observation_name, MAX_BYTES
            import tempfile
            grid = frozen.get('backtest_valuation_grid')
            options = {'engine': frozen['backtest_observation'].get('engine', '2026.10')}
            if 'backtest_valuation_grid' in frozen:
                if type(grid) is not dict or set(grid) != {'start','end','step_seconds'}:
                    raise ValueError('metrics_observation_grid_binding')
                options.update(grid_step_seconds=grid['step_seconds'],expected_window=(grid['start'],grid['end']))
            observed = directory/observation_name(frozen)
            matches = [a for a in artifacts if a['path'] == str(observed)]
            if len(matches) != 1:raise ValueError('metrics_observation_original_required')
            with tempfile.TemporaryFile() as snapshot:
                try:
                    size, digest, _ = _metrics_regular_file(observed, max_bytes=MAX_BYTES, copy_to=snapshot)
                except (OSError, ValueError) as exc:
                    raise ValueError('metrics_observation_original_required') from exc
                if not size or size != matches[0]['bytes'] or digest != matches[0]['sha256']:
                    raise ValueError('metrics_observation_original_required')
                snapshot.seek(0)
                view = read_observation(observed,binding=frozen,initial_capital=cfg['dry_run_wallet'],
                    final_balance=result['final_balance'],source=snapshot,**options)
            from datetime import datetime
            frame = re.fullmatch(r'([1-9][0-9]*)([mhdw])',arg('--timeframe'))
            if (not frame or view.get('native_grid_step_seconds',view['grid_step_seconds']) !=
                    int(frame[1])*dict(m=60,h=3600,d=86400,w=604800)[frame[2]]
                    or any(type(result.get('backtest_'+key+'_ts')) is not int
                        or round(datetime.fromisoformat(view[key]).timestamp()*1000) != result['backtest_'+key+'_ts']
                        for key in ('start','end'))):
                raise ValueError('metrics_observation_engine_window')
            # Full per-bar positions/opportunities stay in the immutable Mini original,
            # never duplicated into every F journal line or light Hub result.
            evidence['observation'] = dict(artifact=matches[0],**{
                k:v for k,v in view.items() if k != 'equity_path'})
        return values,evidence


def _local_binding(job):
 result={k:job[k]for k in('strategy_sha256','data_sha256','config_sha256','evaluation_sha256','input_version')}
 if _is_native_h9(job):result['native_h9_version']=job['native_h9_version']
 return result


NATIVE_H9_PROFILE='R55_NATIVE_H9_ETH_TEST_V1'


def _is_native_h9(job):
 if 'native_h9_version'not in job:return False
 _need(type(job['native_h9_version'])is str and re.fullmatch('[0-9a-f]{64}',job['native_h9_version'])
  and job.get('stage')=='LOCAL_DEV_H9'and job.get('param_id')in('P1','BO1','MR1'),'native_h9_job_scope')
 return True


def _native_h9_parameters(plan,job=None):
 """Three fixed arms only. Legacy P1 identities retain their original shape."""
 from analysis_gate_v1 import native_h9_arm_fields
 identity=plan['identity'];names=('native_h9_arm','analysis_config_policy','param_id','strategy_class')
 if any(name in identity for name in names):
  expected=native_h9_arm_fields(identity.get('param_id'))
  _need(expected and all(identity.get(k)==v for k,v in expected.items())
   and plan.get('param_id')==expected['param_id'],'native_h9_frozen_arm_markers')
  param,strategy,policy=expected['param_id'],expected['strategy_class'],expected['analysis_config_policy']
 else:
  _need(plan.get('param_id','P1')=='P1','native_h9_legacy_arm');param,strategy,policy='P1','QFThinP1',None
 if job is not None:_need(job.get('param_id')==param,'native_h9_job_frozen_arm')
 return param,strategy,policy


def _native_h9_analysis_config(context):
 from analysis_gate_v1 import native_h9_diagnostic_config
 _,strategy,policy=_native_h9_parameters(context['native_h9_plan'])
 base=local_backtest_config(context)
 if policy is None:return base,None
 return native_h9_diagnostic_config(base,analysis_config_policy=policy,strategy=strategy)


def _native_h9_budget(execution,core):
 """One authorized TEST computation, not a claim on unknown old H9 credit."""
 import historical_research_v1 as H
 import supply_core as S
 plan=execution['plan'];identity=plan['identity'];folds=H.folds()
 _native_h9_parameters(plan)
 _need(plan.get('native_profile')==NATIVE_H9_PROFILE and identity.get('pair')=='ETH/USDT:USDT'
  and identity.get('timeframe')=='1h'and identity.get('timerange')==H.IS_RANGE
  and type(identity.get('preheat_hours'))is int and identity['preheat_hours']==240
  and identity.get('engine')=='2026.10'and identity.get('folds')==folds
  and identity.get('data_sha256')==execution['context']['data_sha256'],'native_h9_frozen_scope')
 expected={'per_stage':{'wall_seconds':300,'cpu_seconds':400},'max_stages':9,
  'aggregate_wall_seconds':2700,'aggregate_cpu_budget_charge':3600,
  'source_ref':{'git_path':'core/runner/research_item.py','sha256':S.file_hash(Path(core.__file__)),
                'folds_count':len(folds)}}
 _need(type(plan.get('budget'))is dict and S.canonical(plan['budget'])==S.canonical(expected)
  and getattr(core,'HISTORICAL_JOB',None)is None,'native_h9_computation_budget')
 return expected


def _native_h9_manifest(root,context):
 import supply_core as S
 ref=context['frozen_h9_manifest_ref'];_need(type(ref)is dict and type(ref.get('path'))is str
  and re.fullmatch('[0-9a-f]{64}',str(ref.get('sha256',''))),'native_h9_manifest_reference')
 base=Path(root).resolve();path=Path(ref['path'])
 if not path.is_absolute():path=base/path
 _need(path.is_relative_to(base)and path.resolve()==path and not path.is_symlink()
  and path.is_file()and 0<path.stat().st_size<=S.MAX_STATE
  and S.file_hash(path)==ref['sha256'],'native_h9_manifest_changed')
 return ref


def _local_stages(job,core):
 if job.get('research_folds') is not None:
  return [('main',job['timerange']),('cost2x',job['timerange'])]+[
   ('wf'+str(i),row['validation_interval'])for i,row in enumerate(job['research_folds'],1)]
 if _is_native_h9(job):
  import historical_research_v1 as H
  return [('main',job['timerange']),('cost2x',job['timerange'])]+[
   ('wf'+str(i),row['validation_interval'])for i,row in enumerate(H.folds(job['timerange']),1)]
 return [('main',job['timerange']),('cost2x',job['timerange'])]+[('wf'+str(i),v)for i,v in enumerate(core.split_timerange(job['timerange']),1)]


def _local_artifacts(item,tag,rows):
 import supply_core as S
 directory=(Path(item)/'stages'/tag/'user_data/backtest_results').resolve()
 _need(len(rows)<=8 and sum(a['bytes']for a in rows)<=32000000,'local_artifact_total_bound')
 for a in rows:
  p=Path(a['path'])
  _need(p.resolve().parent==directory,'local_artifact_scope')
  try:size,digest,_=_metrics_regular_file(p,max_bytes=16000000)
  except (OSError,ValueError) as exc:raise ValueError('local_artifact_scope') from exc
  _need(0<size==a['bytes'] and digest==a['sha256'],'local_artifact_scope')


def _native_h9_artifacts(item,tag,rows):
 import supply_core as S
 csv=Path(item)/'lookahead.csv';matches=[a for a in rows if a.get('path')==str(csv)]
 _need(len(matches)<=1 and (not matches or tag=='lookahead'),'native_h9_csv_artifact_scope')
 if matches:
  _need(not csv.is_symlink()and csv.resolve()==csv and csv.is_file()and 0<csv.stat().st_size<=50000
   and matches==[{'path':str(csv),'bytes':csv.stat().st_size,'sha256':S.file_hash(csv)}],'native_h9_csv_artifact_changed')
 _local_artifacts(item,tag,[a for a in rows if a not in matches])


def _expression_b_window(interval):
 """One prior signal candle; economic observation remains [start,end)."""
 from datetime import datetime, timezone
 if type(interval) is not str or re.fullmatch(r'[0-9]{8}-[0-9]{8}',interval) is None:
  raise ValueError('expression_b_window_invalid')
 try:
  start,end=(int(datetime.strptime(x,'%Y%m%d').replace(tzinfo=timezone.utc).timestamp()) for x in interval.split('-'))
 except ValueError as exc:raise ValueError('expression_b_window_invalid') from exc
 if start>=end or start<3600:raise ValueError('expression_b_window_invalid')
 return {'economic_interval':interval,'execution_interval':str(start-3600)+'-'+str(end),
         'start_ms':start*1000,'end_ms':end*1000}


def _expression_b_check_trades(trades,window):
 if type(trades) is not list or type(window) is not dict:raise ValueError('expression_b_trade_window_invalid')
 for trade in trades:
  if type(trade) is not dict:raise ValueError('expression_b_trade_window_invalid')
  a,b=trade.get('open_timestamp'),trade.get('close_timestamp')
  if (type(a) is not int or type(b) is not int or not window['start_ms']<=a<=b<window['end_ms']):
   raise ValueError('expression_b_trade_outside_economic_window')


def _generic_exact_window(job,packet,source_schema):
 """Bind the analysis CLI interval to the verified original request and packet."""
 from datetime import datetime,timezone
 _need(source_schema in ('qf.expression-research-source.v2','qf.expression-research-source.v3'),
  'generic_exact_window_schema')
 interval=job.get('timerange');original=job.get('analysis_execution_timerange')
 _need(type(interval)is str and re.fullmatch(r'[0-9]{8}-[0-9]{8}',interval) is not None
  and type(original)is str and re.fullmatch(r'[0-9]+-[0-9]+',original) is not None,
  'generic_exact_window_identity')
 try: left,right=(int(datetime.strptime(x,'%Y%m%d').replace(tzinfo=timezone.utc).timestamp()) for x in interval.split('-'))
 except ValueError as exc:raise ValueError('generic_exact_window_identity') from exc
 first=packet.get('rebalance_points',[])
 _need(type(first)is list and bool(first) and type(first[0])is dict,'generic_exact_window_packet')
 start=left if source_schema.endswith('.v2') else left-3600
 end=packet.get('data_end_ms')
 _need(type(end)is int and end%3600000==0 and (right-86400)*1000<end<=right*1000
  and first[0].get('decision_candle_open_ms')==start*1000
  and first[0].get('executable_open_ms')==start*1000+3600000
  and original==str(start)+'-'+str(end//1000) and start<end//1000,
  'generic_exact_window_changed')
 return original


def _generic_decision_clocks(root,execution):
 import supply_core as S
 descriptor=execution['context']['research_configuration']['research_expression_generic']
 path=Path(root)/'freeze'/'coarse-books'/descriptor['packet_sha256']/'PACKET.json'
 _need(path.is_file() and not path.is_symlink() and S.file_hash(path)==descriptor['packet_sha256'],
  'generic_analysis_packet_changed')
 packet=json.loads(path.read_bytes());points=packet.get('rebalance_points')
 _need(type(points)is list and points,'generic_recursive_decisions');clocks=[]
 prepared=execution.get('analysis_proposal')
 if prepared is not None and prepared['identity'].get('schema')==FORWARD_ANALYSIS_SCHEMA:
  target=prepared['terminal_target']
  identity=prepared['identity']
  body={key:value for key,value in target.items() if key!='identity_sha256'}
  last=points[-1]
  _need(target.get('schema')=='qf.expression-forward-terminal-target-research.v1'
   and target.get('identity_sha256')==S.digest(body)==identity['terminal_target_sha256']
   and target.get('packet_sha256')==identity['packet_sha256']==descriptor['packet_sha256']
   and target.get('receipt_sha256')==packet['coarse_original_receipt']
   and target.get('executable_open_ms')==identity['finite_last_execution_ms']==last['executable_open_ms']
   and target.get('decision_candle_open_ms')==last['decision_candle_open_ms']
   and last.get('long')==last.get('short')==[]
   and all(type(target.get(side)) is list and target[side] and len(set(target[side]))==len(target[side])
           for side in ('long','short'))
   and set(target['long']+target['short'])<=set(packet['pool'])
   and not set(target['long'])&set(target['short']),'generic_forward_terminal_target_changed')
  points=[*points[:-1],dict(last,long=target['long'],short=target['short'])]
  packet=dict(packet,rebalance_points=points)
 for point in points:
  _need(type(point)is dict and type(point.get('long'))is list and type(point.get('short'))is list,
   'generic_recursive_decisions')
  if not point['long'] and not point['short']:continue
  clock=point.get('decision_candle_open_ms')
  _need(type(clock)is int and clock%3600000==0 and (not clocks or clocks[-1]<clock),'generic_recursive_decisions')
  clocks.append(clock)
 _need(clocks,'generic_recursive_decisions')
 return packet,clocks


FORWARD_ANALYSIS_SCHEMA='qf.fine-analysis-plan.v5-forward-research'
BOUND_ANALYSIS_SCHEMAS=('qf.fine-analysis-plan.v4-research',FORWARD_ANALYSIS_SCHEMA)


def _analysis_strategy(job):
 """Return the exact SDK class and staged source filename."""
 if job.get('analysis_plan_schema')==FORWARD_ANALYSIS_SCHEMA:
  name=job.get('analysis_strategy_class')
  _need(type(name) is str and re.fullmatch(r'QFForward[0-9a-f]{16}',name) is not None,
        'generic_forward_strategy_class')
  return name,name.lower()+'.py'
 param=job['param_id']
 return 'QFThin'+param,'qfthin_'+param.lower()+'.py'


def _stage_spec(root,job,execution,tag,interval):
 import copy
 import supply_core as S
 root=Path(root);item=root/'items'/job['item'];stage=item/'stages'/tag
 h9=_is_native_h9(job);configured=job.get('research_pair') is not None
 f8match=re.fullmatch(r'f8_recursive_([0-9]{13})',tag)
 f8_clock=int(f8match.group(1)) if f8match else None
 genericmatch=re.fullmatch(r'generic_recursive_([0-9]{13})',tag)
 generic_clock=int(genericmatch.group(1)) if genericmatch else None
 if generic_clock is not None:
  _need(execution['plan']['identity'].get('profile')=='ORIGINAL_GENERIC_EXPRESSION' and configured
   and generic_clock in _generic_decision_clocks(root,execution)[1],'generic_recursive_stage_scope')
 if f8_clock is not None:
  from producer import expression_f8_recursive_proof_v1 as F8Proof
  _need(execution['plan']['identity'].get('profile')=='FIXED_EXPRESSION_F8' and configured
   and f8_clock in F8Proof._pairs_and_clocks(execution['context']['expression_originals']['packet'])[1],
   'f8_recursive_stage_scope')
 analysis=(h9 or configured) and (tag in('lookahead','recursive') or f8_clock is not None or generic_clock is not None)
 allowed=(tuple(t for t,_ in _local_stages(job,None))
          if h9 or job.get('research_folds') is not None else ('main','cost2x','wf1','wf2'))
 if h9 or configured:allowed+=('lookahead','recursive')
 if f8_clock is not None:allowed+=(tag,)
 if generic_clock is not None:allowed+=(tag,)
 _need(tag in allowed,'local_fixed_stage')
 if h9:_need(execution['plan'].get('native_profile')==NATIVE_H9_PROFILE,'native_h9_profile_required')
 cfg=local_backtest_config(execution['context'],cost2x=(tag=='cost2x' or job.get('stage')=='FINE_ANALYSIS'))
 strategy_name,strategy_filename=_analysis_strategy(job)
 config=item/'execution'/('config_cost2x.json'if tag=='cost2x'else'config.json')
 normalization=None
 if h9:
  _,strategy,policy=_native_h9_parameters(execution['plan'],job)
  if analysis and policy is not None:
   cfg,normalization=_native_h9_analysis_config(execution['context'])
   config=item/'execution/config_analysis.json'
 if configured and analysis:
  from analysis_gate_v1 import configured_analysis_config
  strategy=strategy_name
  cfg,normalization=configured_analysis_config(cfg,strategy=strategy)
  config=item/'execution/config_analysis.json'
 binding=_local_binding(job)
 b_window=(_expression_b_window(interval) if execution['plan']['identity'].get('profile') in ('FIXED_EXPRESSION_B','FIXED_EXPRESSION_F8') else None)
 if b_window is not None:binding['expression_b_economic_window']=b_window
 binding['public_market_metadata_sha256']=execution['public_cache']['sha256']
 if job.get('research_funding_contract') == 'RAW_MS_FUNDING_EXIT_ENTRY_V1':
  from producer import runtime_context_v1 as R
  from producer import research_funding_clock as Funding
  module=Path(Funding.__file__).resolve()
  source={'bytes':module.stat().st_size,'sha256':S.file_hash(module)}
  contract=Funding.make_binding(Path(cfg['datadir']),execution['context']['manifest'],
                                cfg['exchange']['pair_whitelist'])
  retained=execution['loaded']['loaded_files'].get('producer/research_funding_clock.py')
  if retained is not None and retained['sha256']!=source['sha256']:
   # The result reader already validated the retained manifest and old plan.
   # Reconstruct the old receipt shape; never run a stage with these pins.
   old_sha=R._ORIGINAL_MARK_FUNDING_SHA256
   _need(retained['sha256']==old_sha==execution['plan']['identity']['research_funding']['model_sha256']
    and all(p['rate_type_coverage']=='LEGACY_NOT_STOCK_VERIFIED' for p in contract['pairs'].values()),
    'local_original_funding_stage_binding')
   source={k:retained[k] for k in ('bytes','sha256')}
   for p in contract['pairs'].values():del p['rate_type_coverage']
  binding['research_funding_clock']={'path':str(module),**source,'contract':contract}
  if any('archive_parent' in value for value in contract['pairs'].values()):
   helper=module.parent/'funding_source_lineage_v1.py'
   expected=execution['loaded']['loaded_files'].get('producer/funding_source_lineage_v1.py')
   _need(type(expected)is dict and helper.is_file() and not helper.is_symlink()
    and helper.resolve()==helper and helper.stat().st_size==expected.get('bytes')
    and S.file_hash(helper)==expected.get('sha256'),'research_funding_parent_source_changed')
   binding['research_funding_clock']['lineage']={'path':str(helper),'bytes':expected['bytes'],'sha256':expected['sha256']}
 args=['-m','freqtrade','backtesting','--config',str(config),'--datadir',cfg['datadir'],'--userdir',str(stage/'user_data'),
  '--strategy-path',str(item/'execution/strategies'),'--strategy',strategy_name,'--timeframe','1h',
  '--timerange',interval,'--cache','none','--export','trades','--backtest-directory',str(stage/'user_data/backtest_results')]
 if analysis and h9:
  from analysis_gate_v1 import native_h9_argv
  _need(interval==job['timerange'],'native_h9_analysis_interval')
  args=native_h9_argv(root,job['item'],tag,cfg,job['timerange'],analysis_config_policy=policy,strategy=strategy)
 elif analysis:
  from analysis_gate_v1 import configured_analysis_argv
  _need(interval==job['timerange'],'configured_analysis_interval')
  args=configured_analysis_argv(root,job['item'],'recursive' if f8_clock is not None or generic_clock is not None else tag,cfg,interval,strategy=strategy)
  if f8_clock is not None or generic_clock is not None:
   args[args.index('--userdir')+1]=str(stage/'user_data')
 if b_window is not None:
  _need(args.count('--timerange')==1,'expression_b_stage_timerange')
  args[args.index('--timerange')+1]=b_window['execution_interval']
 if job.get('stage')=='FINE_ANALYSIS' and execution['plan']['identity'].get('profile')=='ORIGINAL_GENERIC_EXPRESSION':
  descriptor=execution['context']['research_configuration']['research_expression_generic']
  if descriptor.get('schema') in ('qf.expression-research-source.v2','qf.expression-research-source.v3'):
   packet_path=Path(root)/'freeze'/'coarse-books'/descriptor['packet_sha256']/'PACKET.json'
   _need(packet_path.is_file() and not packet_path.is_symlink() and S.file_hash(packet_path)==descriptor['packet_sha256'],
    'generic_analysis_packet_changed')
   original_window=_generic_exact_window(job,json.loads(packet_path.read_bytes()),descriptor['schema'])
   binding['generic_original_request_window']=original_window
   if generic_clock is None:
    _need(args.count('--timerange')==1,'generic_exact_window_argv')
    args[args.index('--timerange')+1]=original_window
 if f8_clock is not None:
  from producer import expression_f8_recursive_child_v1 as F8Child
  from producer import expression_inputs_v1 as F8Inputs, expression_snapshot_v1 as F8Snapshot
  from producer import expression_b_structural_v1 as F8Structural, expression_f8_recursive_proof_v1 as F8Proof
  modules=(F8Inputs,F8Snapshot,F8Structural,F8Proof,F8Child);pins=[]
  for module in modules:
   path=Path(module.__file__).resolve();relative='producer/'+path.name
   expected=execution['loaded']['loaded_files'].get(relative)
   _need(type(expected)is dict and path.is_file() and not path.is_symlink() and path.stat().st_size==expected.get('bytes')
    and S.file_hash(path)==expected.get('sha256'),'f8_recursive_source_changed')
   pins.append({'path':str(path),'bytes':expected['bytes'],'sha256':expected['sha256']})
  source=item/'execution'/'strategies'/('qfthin_'+job['param_id'].lower()+'.py')
  binding['f8_recursive_adapter']={'modules':pins,'contract':{'data_root':cfg['datadir'],'clock_ms':f8_clock,
   'strategy_path':str(source),'strategy_sha256':job['strategy_sha256'],
   'candidate_hash':job['candidate_hash'],'attempt_id':job['attempt_id']}}
  args[args.index('--timerange')+1]=str(f8_clock//1000-200*3600)+'-'+str(f8_clock//1000+3600)
  args+=['--startup-candle','192','199','256','288','312']
 if generic_clock is not None:
  args[args.index('--timerange')+1]=str(generic_clock//1000-24*3600)+'-'+str(generic_clock//1000+3600)
  if job.get('analysis_plan_schema') in BOUND_ANALYSIS_SCHEMAS:
   packet,_=_generic_decision_clocks(root,execution)
   proposal=execution['analysis_proposal']['identity']
   _generic_recursive_startups(packet,proposal)
   args+=['--startup-candle']+[str(x) for x in proposal['startup_proposal']['requested']]
  else:args+=['--startup-candle','25','30','40']
 if (generic_clock is None and tag=='recursive' and job.get('analysis_plan_schema') in BOUND_ANALYSIS_SCHEMAS
     and execution['plan']['identity'].get('profile')=='ORIGINAL_GENERIC_EXPRESSION'):
  packet,_=_generic_decision_clocks(root,execution)
  proposal=execution['analysis_proposal']['identity']
  _generic_recursive_startups(packet,proposal)
  args+=['--startup-candle']+[str(x) for x in proposal['startup_proposal']['requested']]
 if job.get('stage')=='FINE_ANALYSIS' and tag in ('lookahead','recursive') and execution['plan']['identity'].get('profile')=='FIXED_EXPRESSION_F8':
  from producer import expression_f8_analysis_child_v1 as AnalysisChild, expression_inputs_v1 as F8Inputs, expression_snapshot_v1 as F8Snapshot
  from producer import expression_b_structural_v1 as F8Structural, expression_f8_recursive_proof_v1 as F8Proof
  modules=(F8Inputs,F8Snapshot,F8Structural,F8Proof,AnalysisChild);pins=[]
  for module in modules:
   path=Path(module.__file__).resolve();relative='producer/'+path.name;expected=execution['loaded']['loaded_files'].get(relative)
   _need(type(expected)is dict and path.is_file() and not path.is_symlink() and path.stat().st_size==expected.get('bytes')
    and S.file_hash(path)==expected.get('sha256'),'f8_analysis_source_changed')
   pins.append({'path':str(path),'bytes':path.stat().st_size,'sha256':S.file_hash(path)})
  source=item/'execution'/'strategies'/('qfthin_'+job['param_id'].lower()+'.py')
  binding['f8_analysis_adapter']={'modules':pins,'contract':{'data_root':cfg['datadir'],
   'strategy_path':str(source),'strategy_sha256':job['strategy_sha256'],'candidate_hash':job['candidate_hash'],
   'attempt_id':job['attempt_id'],'mode':args[2],'timerange':args[args.index('--timerange')+1]}}
 if job.get('stage')=='FINE_ANALYSIS' and (tag in ('lookahead','recursive') or generic_clock is not None) and execution['plan']['identity'].get('profile')=='ORIGINAL_GENERIC_EXPRESSION':
  from producer import expression_snapshot_v1 as Snapshot, backtest_observation as Observation, expression_generic_analysis_child_v1 as AnalysisChild
  descriptor=execution['context']['research_configuration']['research_expression_generic']
  modules=(Snapshot,Observation,AnalysisChild)
  if descriptor.get('schema')=='qf.expression-research-source.v3':
   from producer import expression_generic_activity_v1 as Activity, expression_inputs_v1 as Inputs
   modules=(Snapshot,Observation,Inputs,Activity,AnalysisChild)
  if job.get('analysis_plan_schema') in BOUND_ANALYSIS_SCHEMAS:
   from producer import expression_startup_identity_research_v1 as Startup
   modules=modules[:-1]+(Startup,AnalysisChild)
  forward=job.get('analysis_plan_schema')==FORWARD_ANALYSIS_SCHEMA
  if forward:
   from producer import expression_renderer_research_v1 as Renderer
   modules=modules[:-1]+(Renderer,AnalysisChild)
  pins=[]
  for module in modules:
   path=Path(module.__file__).resolve();relative='producer/'+path.name;expected=execution['loaded']['loaded_files'].get(relative)
   _need(type(expected)is dict and path.is_file() and not path.is_symlink() and path.stat().st_size==expected.get('bytes')
    and S.file_hash(path)==expected.get('sha256'),'generic_analysis_source_changed')
   pins.append({'path':str(path),'bytes':path.stat().st_size,'sha256':S.file_hash(path)})
  source=item/'execution'/'strategies'/strategy_filename
  packet=root/'freeze'/'coarse-books'/descriptor['packet_sha256']/'PACKET.json'
  _need(packet.is_file() and not packet.is_symlink() and S.file_hash(packet)==descriptor['packet_sha256'],
   'generic_analysis_packet_changed')
  package=root/'producer/__init__.py';package_pin=execution['loaded']['loaded_files'].get('producer/__init__.py')
  _need(type(package_pin)is dict and package.is_file() and package.resolve()==package
   and S.file_hash(package)==package_pin.get('sha256'),'generic_analysis_package_changed')
  binding['generic_analysis_adapter']={'modules':pins,'contract':{'data_root':cfg['datadir'],
   'packet_path':str(packet),'packet_sha256':descriptor['packet_sha256'],'strategy_path':str(source),
   'strategy_sha256':job['strategy_sha256'],'candidate_hash':job['candidate_hash'],'attempt_id':job['attempt_id'],
   'mode':args[2],'timerange':args[args.index('--timerange')+1]}}
  if descriptor.get('schema')=='qf.expression-research-source.v3':
   from producer import runtime_context_v1 as R
   activity=R.C._safe(root,descriptor['activity_path'])
   _need(activity.is_file() and not activity.is_symlink() and S.file_hash(activity)==descriptor['activity_sha256'],
    'generic_activity_input_changed')
   binding['generic_analysis_adapter']['contract'].update(activity_path=str(activity),activity_sha256=descriptor['activity_sha256'],
    original_futures_dir=str(packet.parent/'futures'))
  if job.get('analysis_plan_schema') in BOUND_ANALYSIS_SCHEMAS:
   original=json.loads(packet.read_bytes());receipt=packet.parent/'RECEIPT.json'
   _need(receipt.is_file() and not receipt.is_symlink() and S.file_hash(receipt)==original.get('coarse_original_receipt'),
    'generic_v4_receipt_changed')
   proposal=execution['analysis_proposal']['identity'];_generic_recursive_startups(original,proposal)
   binding['generic_analysis_adapter']['contract'].update(v4_startup=json.loads(S.canonical(proposal['startup_proposal'])),
    receipt_path=str(receipt),receipt_sha256=original['coarse_original_receipt'],
    source_root=str(root),package_sha256=package_pin['sha256'])
   if 'funding_rate_last' in original.get('expression',''):
    funding=binding.get('research_funding_clock')
    _need(type(funding)is dict and 'lineage' in funding,'generic_funding_unbound')
    binding['generic_analysis_adapter']['contract']['funding_pins']={
     'clock':funding['sha256'],'lineage':funding['lineage']['sha256'],
     'manifest':funding['contract']['manifest']['sha256'],'binding':S.digest(funding['contract'])}
   if forward:
    ancestor=item/'execution'/'finite-strategy.py'
    _need(not ancestor.is_symlink() and ancestor.is_file()
     and S.file_hash(ancestor)==proposal['finite_source_sha256']
     and strategy_name==proposal['strategy_class'],'generic_forward_stage_source_changed')
    binding['generic_analysis_adapter']['contract'].update(
     forward={'finite_source_path':str(ancestor),'finite_source_sha256':proposal['finite_source_sha256'],
              'strategy_class':strategy_name,'terminal_target_sha256':proposal['terminal_target_sha256'],
              'analysis_plan_id':job['analysis_plan_id']})
  else:binding['generic_analysis_adapter']['package_sha256']=package_pin['sha256']
  if generic_clock is not None:binding['generic_analysis_adapter']['contract']['clock_ms']=generic_clock
 data={'ROOT':str(stage),'PY':str(Path(sys.executable).resolve()),
  'INPUT_BINDING':dict(copy.deepcopy(binding),attempt_id=job['attempt_id'],candidate_hash=job['candidate_hash'],stage_tag=tag)}
 if job.get('stage')=='FINE_ANALYSIS':data['INPUT_BINDING']['fine_analysis_execution']=True
 if h9:
  del data['INPUT_BINDING']['stage_tag']
  data['INPUT_BINDING'].update(native_h9_profile=NATIVE_H9_PROFILE,
   actual_execution_config_sha256=hashlib.sha256(S.canonical(cfg)+b'\n').hexdigest())
  if normalization is not None:
   data['INPUT_BINDING']['analysis_config_normalization']=copy.deepcopy(normalization)
 if configured and analysis:
  from analysis_gate_v1 import CONFIGURED_TEST_PROFILE
  data['INPUT_BINDING'].update(configured_test_profile=CONFIGURED_TEST_PROFILE,
   configured_plan_id=job['local_plan_id'],analysis_config_normalization=copy.deepcopy(normalization),
   actual_execution_config_sha256=hashlib.sha256(S.canonical(cfg)+b'\n').hexdigest())
 result={'schema':'R53_EXISTING_CORE_STAGE_V1','tag':tag,'attempt_id':job['attempt_id'],'candidate_hash':job['candidate_hash'],
  'data_context':data,'core_invocation':{'argv':copy.deepcopy(args),'python':data['PY'],'input_binding':copy.deepcopy(data['INPUT_BINDING'])},
  'validation_invocation':{'argv':copy.deepcopy(args),'input_binding':copy.deepcopy(binding),
   'execution_config_sha256':hashlib.sha256(S.canonical(cfg)+b'\n').hexdigest()},'public_cache':copy.deepcopy(execution['public_cache']),'source_code_before':execution['loaded']}
 if h9:
  result['core_invocation']['attempt_id']=job['attempt_id']
  result['core_invocation']['auxiliary_limits']=dict(execution['plan']['budget']['per_stage'])
  result['native_h9_version']=job['native_h9_version']
  if tag=='lookahead':result['analysis_artifact_preimage']={'path':str(item/'lookahead.csv'),'exists':False}
 if configured and analysis:
  from analysis_gate_v1 import CONFIGURED_TEST_PROFILE
  result['configured_test_profile']=CONFIGURED_TEST_PROFILE
  result['core_invocation'].update(attempt_id=job['attempt_id'],
    auxiliary_limits=({'wall_seconds':None,'cpu_seconds':None} if job.get('stage')=='FINE_ANALYSIS'
                      else {'wall_seconds':300,'cpu_seconds':400}))
  if tag=='lookahead':result['analysis_artifact_preimage']={'path':str(item/'lookahead.csv'),'exists':False}
 return result


def _f8_recursive_evidence(root,job,execution):
 """Reconstruct and check seven same-attempt Core receipts; never grants trading."""
 import supply_core as S
 from producer import expression_f8_recursive_proof_v1 as Proof, expression_f8_recursive_child_v1 as Child
 root=Path(root);item=root/'items'/job['item']
 _need(execution['plan']['identity'].get('profile')=='FIXED_EXPRESSION_F8','f8_recursive_evidence_scope')
 _,clocks=Proof._pairs_and_clocks(execution['context']['expression_originals']['packet']);traces=[]
 def pairs(rows):
  result={}
  for key,value in rows:
   if key in result:raise ValueError('f8_recursive_duplicate_json_key')
   result[key]=value
  return result
 def bad_constant(_):raise ValueError('f8_recursive_nonfinite_json')
 for clock in clocks:
  tag='f8_recursive_'+str(clock);expected=_stage_spec(root,job,execution,tag,job['timerange'])
  intent=item/(tag+'.local_intent.json');running=item/(tag+'.local_running.json');checkpoint=item/(tag+'.execution.json')
  for path in (intent,running,checkpoint):
   _need(path.is_file() and not path.is_symlink() and path.resolve()==path,'f8_recursive_receipt_missing')
  saved=S.load(intent);run=S.load(running);receipt=S.load(checkpoint);invocation=expected['core_invocation'];digest=S.digest(invocation)
  _need(S.canonical(saved)==S.canonical(expected) and type(run)is dict and run.get('checkpoint_path')==str(checkpoint)
   and run.get('attempt_id')==job['attempt_id'] and type(run.get('receipt'))is dict
   and run['receipt'].get('status')=='RUNNING' and run['receipt'].get('binding')==digest
   and type(receipt)is dict and receipt.get('status')=='EXITED' and receipt.get('binding')==digest
   and receipt.get('invocation')==invocation and receipt.get('pid')==run['receipt'].get('pid')
   and receipt.get('born')==run['receipt'].get('born'),'f8_recursive_receipt_changed')
  result=receipt.get('result');_need(type(result)is dict and result.get('exit_code')==0
   and result.get('timed_out')is False and result.get('resource_stop')is None
   and result.get('attempt_id')==job['attempt_id'] and result.get('invocation_binding')==digest,
   'f8_recursive_exit_invalid')
  for stream in ('stdout','stderr'):
   path=item/(tag+'.'+stream+'.txt')
   try:_,actual,raw=_metrics_regular_file(path,keep_bytes=True,max_bytes=16000000)
   except (OSError,ValueError) as exc:raise ValueError('f8_recursive_log_changed') from exc
   _need(result.get(stream+'_path')==str(path) and result.get(stream+'_sha256')==actual,'f8_recursive_log_changed')
   if stream=='stdout':stdout=raw
  lines=[line[len(Child.MARKER):] for line in stdout.decode('utf-8').splitlines() if line.startswith(Child.MARKER)]
  _need(len(lines)==1,'f8_recursive_trace_missing')
  try:traces.append(json.loads(lines[0],object_pairs_hook=pairs,parse_constant=bad_constant))
  except (ValueError,TypeError) as exc:raise ValueError('f8_recursive_trace_invalid') from exc
 return Proof.validate_coverage(execution['context']['expression_originals']['packet'],traces)


def _f8_process_failed(row):
 result=row['core_result']
 return result['exit_code']!=0 or result['timed_out'] or bool(result.get('resource_stop'))


def _run_f8_recursive_stages(root,job,execution,core,diagnostics,*,analysis_job=None):
 """Run same-attempt evidence stages; coverage is never authorization."""
 if execution['plan']['identity'].get('profile')!='FIXED_EXPRESSION_F8':return None
 _need(type(diagnostics)is list and len(diagnostics)==2,'f8_prior_diagnostics_missing')
 if any(_f8_process_failed(row) for row in diagnostics):
  return {'stages':[],'coverage':{'status':'UNKNOWN','reason':'DIAGNOSTIC_FAILED','qualification':'NOT_GRANTED'}}
 from producer import expression_f8_recursive_proof_v1 as Proof
 _,clocks=Proof._pairs_and_clocks(execution['context']['expression_originals']['packet'])
 rows=[]
 for clock in clocks:
  tag='f8_recursive_'+str(clock)
  options={'analysis_job':analysis_job} if analysis_job is not None else {}
  row=_original_api_stage(root,job,execution,core,tag,job['timerange'],**options);rows.append(row)
  result=row['core_result']
  if result['exit_code']!=0 or result['timed_out'] or result.get('resource_stop'):
   return {'stages':rows,'coverage':{'status':'UNKNOWN','reason':'STAGE_FAILED','qualification':'NOT_GRANTED'}}
 return {'stages':rows,'coverage':_f8_recursive_evidence(root,job,execution)}


def _generic_recursive_startups(packet,proposal=None):
 # The historical contract includes 25/30/40. A v4 proposal instead fixes
 # expression-specific lengths; the real instance still must be verified.
 from producer import expression_preheat_research_v1 as P
 lookback=P.required({'expression':packet.get('expression')})['lookback_hours']
 if proposal is None:return tuple(sorted({25,30,40,max(24,lookback)}))
 _need(type(proposal)is dict and proposal.get('schema') in BOUND_ANALYSIS_SCHEMAS,
       'generic_v4_proposal_scope')
 expected=P.recursive_startups_research({'expression':packet.get('expression')},strategy_startup=max(24,lookback))
 _need(proposal.get('startup_proposal')==expected and proposal.get('actual_loaded_startup')=='REQUIRED_AT_RUNTIME',
       'generic_v4_startup_changed')
 return expected['effective']


def _generic_validate_trace(trace,packet,clock,packet_sha256,*,expected_startups=(25,30,40),v4=False):
 import struct
 pairs=[s[:-4]+'/USDT:USDT' for s in packet['pool']];samples=trace.get('samples')
 _need(type(expected_startups)is tuple and expected_startups==tuple(sorted(set(expected_startups)))
  and (v4 or {25,30,40}<=set(expected_startups)) and all(type(x)is int and x>0 for x in expected_startups),
  'generic_recursive_startups_invalid')
 _need(len(pairs)==30 and len(set(pairs))==30 and trace.get('packet_sha256')==packet_sha256
  and trace.get('clock_ms')==clock and type(samples)is list and len(samples)==30*len(expected_startups),'generic_recursive_trace_changed')
 targets=[x for x in packet.get('rebalance_points',[]) if x.get('decision_candle_open_ms')==clock]
 _need(len(targets)==1 and type(targets[0].get('long'))is list and type(targets[0].get('short'))is list
  and len(set(targets[0]['long']))==len(targets[0]['long']) and len(set(targets[0]['short']))==len(targets[0]['short'])
  and set(targets[0]['long']+targets[0]['short'])<=set(packet['pool'])
  and not set(targets[0]['long'])&set(targets[0]['short']),'generic_recursive_targets_changed')
 seen=set()
 for sample in samples:
  _need(type(sample)is dict and sample.get('pair') in pairs and sample.get('startup') in expected_startups
   and type(sample.get('base_rows'))is int and sample['base_rows']>0
   and type(sample.get('part_rows'))is int and sample['part_rows']>0,'generic_recursive_sample_invalid')
  key=(sample['pair'],sample['startup']);_need(key not in seen,'generic_recursive_duplicate_sample');seen.add(key)
  base=sample.get('base');part=sample.get('part')
  _need(type(base)is dict and type(part)is dict and base==part and set(base)=={'clock_ms','score','eligible','rebalance','long','short'}
   and all(type(base[k])is type(part[k]) for k in base)
   and type(base['clock_ms'])is int and base['clock_ms']==clock and type(base['score'])in(int,float)
   and math.isfinite(base['score']) and type(base['eligible'])is int and base['eligible']>0
   and base['rebalance'] is True and type(base['long'])is bool and type(base['short'])is bool,
   'generic_recursive_sample_changed')
  _need(struct.pack('>d',base['score'])==struct.pack('>d',part['score']),'generic_recursive_sample_changed')
  symbol=sample['pair'].split('/')[0]+'USDT'
  _need(base['long']==(symbol in targets[0]['long']) and base['short']==(symbol in targets[0]['short']),
   'generic_recursive_targets_changed')
 _need(seen=={(pair,startup) for pair in pairs for startup in expected_startups},'generic_recursive_sample_missing')
 return len(samples)


def _v4_startup_evidence(root,job,execution,row):
 """Read bound child loader records; this is coverage, not authorization."""
 import supply_core as S
 tag=row['tag'];path=Path(root)/'items'/job['item']/(tag+'.stdout.txt')
 _need(path.is_file() and not path.is_symlink() and S.file_hash(path)==row.get('stdout_sha256'),
       'generic_v4_startup_output_changed')
 forward=job.get('analysis_plan_schema')==FORWARD_ANALYSIS_SCHEMA
 prefix='QF_FORWARD_STARTUP_BINDING_V1 ' if forward else 'QF_V4_STARTUP_BINDING_V1 '
 lines=[line[len(prefix):] for line in path.read_text(encoding='utf-8').splitlines() if line.startswith(prefix)]
 _need(lines,'generic_v4_startup_missing')
 proposal=execution['analysis_proposal']['identity'];packet,_=_generic_decision_clocks(root,execution)
 expected={'schema':'qf.expression-startup-binding-research.v1','scope':'ISOLATED_UNAUTHENTICATED',
   'qualification':'NOT_GRANTED','source_sha256':job['strategy_sha256'],'packet_sha256':proposal['packet_sha256'],
   'receipt_sha256':packet['coarse_original_receipt'],'startup_hours':proposal['startup_proposal']['strategy_startup'],
   'attempt_id':job['attempt_id'],'candidate_hash':job['candidate_hash']}
 if forward:
  expected.update(schema='qf.expression-forward-startup-binding-research.v1',
    strategy_class=proposal['strategy_class'],finite_source_sha256=proposal['finite_source_sha256'],
    finite_last_execution_ms=proposal['finite_last_execution_ms'],
    terminal_target_sha256=proposal['terminal_target_sha256'],analysis_plan_id=job['analysis_plan_id'])
 def unique(pairs):
  value={}
  for key,item in pairs:
   if key in value:raise ValueError('generic_v4_startup_duplicate_key')
   value[key]=item
  return value
 for raw in lines:
  value=json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('generic_v4_startup_nonfinite')))
  _need(type(value)is dict and value==expected,'generic_v4_startup_binding_changed')
 return {'count':len(lines),'startup_hours':expected['startup_hours'],'qualification':'NOT_GRANTED'}


def _generic_recursive_evidence(root,job,execution,core,rows):
 """Verify same-attempt, nonempty decision samples; never grant trading."""
 import supply_core as S
 packet,clocks=_generic_decision_clocks(root,execution);pairs=[s[:-4]+'/USDT:USDT' for s in packet['pool']]
 proposal=execution.get('analysis_proposal') if job.get('analysis_plan_schema') in BOUND_ANALYSIS_SCHEMAS else None
 startups=_generic_recursive_startups(packet,proposal['identity'] if proposal is not None else None)
 _need(len(pairs)==30 and len(set(pairs))==30 and len(rows)==len(clocks),'generic_recursive_coverage')
 item=Path(root)/'items'/job['item'];count=0
 for clock,row in zip(clocks,rows):
  tag='generic_recursive_'+str(clock);_validate_native_h9_stage(root,job,execution,core,row,tag,job['timerange'])
  if proposal is not None:_v4_startup_evidence(root,job,execution,row)
  spec=_stage_spec(root,job,execution,tag,job['timerange']);running=S.load(item/(tag+'.local_running.json'))
  receipt=S.load(item/(tag+'.execution.json'))
  _need(type(running)is dict and running.get('attempt_id')==job['attempt_id']
   and running.get('checkpoint_path')==str(item/(tag+'.execution.json'))
   and running.get('receipt',{}).get('status')=='RUNNING'
   and running['receipt'].get('binding')==S.digest(spec['core_invocation'])
   and running['receipt'].get('pid')==receipt.get('pid') and running['receipt'].get('born')==receipt.get('born'),
   'generic_recursive_running_changed')
  result=row['core_result'];_need(result.get('exit_code')==0 and not result.get('timed_out')
   and not result.get('resource_stop'),'generic_recursive_stage_failed')
  text=(item/(tag+'.stdout.txt')).read_text(encoding='utf-8');prefix='QF_GENERIC_RECURSIVE_V1 '
  lines=[line[len(prefix):] for line in text.splitlines() if line.startswith(prefix)]
  _need(len(lines)==1,'generic_recursive_trace_missing')
  def unique(items):
   out={}
   for key,value in items:
    if key in out:raise ValueError('generic_recursive_duplicate_key')
    out[key]=value
   return out
  trace=json.loads(lines[0],object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('generic_recursive_nonfinite')))
  count+=_generic_validate_trace(trace,packet,clock,
   execution['context']['research_configuration']['research_expression_generic']['packet_sha256'],expected_startups=startups,v4=proposal is not None)
 result={'status':'PASS','scope':'ORIGINAL_DECISIONS_FULL_POOL_25_30_40',
  'decision_count':len(clocks),'pair_count':len(pairs),'samples':count,'qualification':'NOT_GRANTED'}
 if startups!=(25,30,40):
  result.update(scope='ORIGINAL_DECISIONS_FULL_POOL_DECLARED_AND_STRATEGY',startup_candles=list(startups))
 if job.get('analysis_plan_schema')==FORWARD_ANALYSIS_SCHEMA:
  result.update(scope='FORWARD_DECISIONS_AND_TERMINAL_FULL_POOL',
                terminal_target_sha256=proposal['identity']['terminal_target_sha256'])
 return result


def _run_generic_recursive_stages(root,job,execution,core,reports):
 if any(_f8_process_failed(row) for row in reports):
  return {'stages':[],'coverage':{'status':'UNKNOWN','reason':'DIAGNOSTIC_FAILED','qualification':'NOT_GRANTED'}}
 _,clocks=_generic_decision_clocks(root,execution);rows=[]
 for clock in clocks:
  tag='generic_recursive_'+str(clock)
  row=_original_api_stage(root,job,execution,core,tag,job['timerange'],analysis_job=job);rows.append(row)
  if _f8_process_failed(row):
   return {'stages':rows,'coverage':{'status':'UNKNOWN','reason':'STAGE_FAILED','qualification':'NOT_GRANTED'}}
 try:coverage=_generic_recursive_evidence(root,job,execution,core,rows)
 except (ValueError,KeyError,TypeError,OSError) as exc:
  coverage={'status':'UNKNOWN','reason':'EVIDENCE_INVALID','error':str(exc),'qualification':'NOT_GRANTED'}
 return {'stages':rows,'coverage':coverage}


def _prune_finished_stage_dirs(stage):
 """Retire only empty CLI scaffolding after its stage evidence is verified."""
 import errno
 def diagnostic(error,name):
  if error.errno not in(errno.ENOENT,errno.ENOTEMPTY):
   print('EMPTY_STAGE_DIR_CLEANUP:'+str(error.errno)+':'+str(stage)+'/'+name,file=sys.stderr)
 def prune(fd,names):
  for name in names:
   try:os.rmdir(name,dir_fd=fd)
   except OSError as error:diagnostic(error,name)
 flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW;stage_fd=data_fd=None
 try:
  stage_fd=os.open(stage,flags);prune(stage_fd,('tmp',))
  try:data_fd=os.open('user_data',flags,dir_fd=stage_fd)
  except OSError as error:diagnostic(error,'user_data')
  if data_fd is not None:
   prune(data_fd,('data','freqaimodels','hyperopt_results','hyperopts','logs','notebooks','plot','strategies'))
 except OSError as error:diagnostic(error,'.')
 finally:
  for fd in(data_fd,stage_fd):
   if fd is not None:
    try:os.close(fd)
    except OSError as error:diagnostic(error,'close')

def _expression_stage_conclusion(root,job,execution,tag,row):
 """F8 requires nonvacuous bound recursive evidence, not generic log text."""
 from analysis_gate_v1 import native_h9_analysis_conclusion, CONFIGURED_ANALYSIS_POLICY
 if _is_native_h9(job):_,strategy,policy=_native_h9_parameters(execution['plan'],job)
 else:strategy,policy=_analysis_strategy(job)[0],CONFIGURED_ANALYSIS_POLICY
 result=native_h9_analysis_conclusion(root,job['item'],tag,row,analysis_config_policy=policy,strategy=strategy)
 if tag=='recursive' and execution['plan']['identity'].get('profile')=='FIXED_EXPRESSION_F8':
  # A trusted same-attempt seven-clock, 30-pair, nonempty proof producer has
  # not yet been connected. A generic success sentence is demonstrably vacuous.
  return 'UNKNOWN'
 if (tag=='recursive' and execution['plan']['identity'].get('profile')=='ORIGINAL_GENERIC_EXPRESSION'
     and result=='PASS'):
  # A success sentence can describe an all-NaN, non-decision clock. It is
  # not evidence of this candidate's decision-point recursive stability.
  return 'UNKNOWN'
 return result


def _original_api_stage(root,job,execution,core,tag,interval,*,backtest_launcher=None,plan_view=None,analysis_job=None):
 import copy,resource
 import supply_core as S
 from producer import runtime_context_v1 as R
 item=Path(root)/'items'/job['item'];stage=R.C._safe(root,'items/'+job['item']+'/stages/'+tag);stage.mkdir(parents=True,exist_ok=False)
 artifacts=stage/'user_data/backtest_results';artifacts.mkdir(parents=True)
 h9=_is_native_h9(job);configured=job.get('research_pair') is not None
 analysis=(h9 or configured) and (tag in('lookahead','recursive')
  or re.fullmatch(r'f8_recursive_[0-9]{13}',tag) is not None
  or re.fullmatch(r'generic_recursive_[0-9]{13}',tag) is not None)
 if h9:_native_h9_budget(execution,core)
 if tag=='lookahead'and (h9 or configured):
  _need(not os.path.lexists(item/'lookahead.csv'),'native_h9_prior_analysis_artifact_requires_inspection')
 spec=_stage_spec(root,job,execution,tag,interval)
 closure_options={'plan_view':plan_view}if plan_view is not None else{}
 if analysis_job is not None:closure_options['analysis_job']=analysis_job
 _need(R.loaded_execution(root,core,**closure_options)==spec['source_code_before'],'local_stage_source_changed')
 intent=item/(tag+'.local_intent.json');S.exclusive(intent,S.canonical(spec)+b'\n')
 prior={k:(hasattr(core,k),getattr(core,k,None))for k in('ROOT','PY','INPUT_BINDING')}
 def running(path,receipt):
  _need(Path(path)==item/(tag+'.execution.json')and receipt.get('status')=='RUNNING'
   and receipt.get('binding')==S.digest(spec['core_invocation']),'local_original_callback_binding')
  S.exclusive(item/(tag+'.local_running.json'),S.canonical({'attempt_id':job['attempt_id'],
   'checkpoint_path':str(path),'receipt':copy.deepcopy(receipt)})+b'\n')
 usage=resource.getrusage(resource.RUSAGE_CHILDREN)
 try:
  for key,value in spec['data_context'].items():setattr(core,key,copy.deepcopy(value))
  options={'on_running':running}
  if backtest_launcher is not None:options['backtest_launcher']=backtest_launcher
  if h9 or configured and analysis:options['auxiliary_limits']=copy.deepcopy(spec['core_invocation']['auxiliary_limits'])
  original=core.run_freqtrade(copy.deepcopy(spec['core_invocation']['argv']),tag,str(item),**options)
 finally:
  for key,(existed,value)in prior.items():
   if existed:setattr(core,key,value)
   else:delattr(core,key)
  _need(R.loaded_execution(root,core,**closure_options)==spec['source_code_before'],'local_source_changed_after_data_scope')
 after=resource.getrusage(resource.RUSAGE_CHILDREN)
 checkpoint=item/(tag+'.execution.json');receipt=S.load(checkpoint)
 _need(receipt.get('status')=='EXITED'and receipt.get('binding')==S.digest(spec['core_invocation'])
  and receipt.get('result')==original,'local_original_exit_required')
 row={'tag':tag,'interval':interval,'core_result':copy.deepcopy(original),'core_receipt_sha256':S.file_hash(checkpoint),
  'intent_sha256':S.file_hash(intent),'cpu_seconds':(after.ru_utime-usage.ru_utime)+(after.ru_stime-usage.ru_stime),
  'cpu_source':'kernel waited children delta; one sequential core child','metrics':None}
 if 'research_funding_clock' in spec['core_invocation']['input_binding']:
  row['research_funding_clock_sha256']=S.digest(spec['core_invocation']['input_binding']['research_funding_clock'])
 if h9 and tag.startswith('wf'):
  row.update(copy.deepcopy(execution['plan']['identity']['folds'][int(tag[2:])-1]))
 for stream in('stdout','stderr'):
  path=item/(tag+'.'+stream+'.txt')
  try:_,row[stream+'_sha256'],_=_metrics_regular_file(path,max_bytes=16000000)
  except (OSError,ValueError) as exc:raise ValueError('local_log_bound') from exc
 rows=original.get('artifacts',[])
 if analysis:_native_h9_artifacts(item,tag,rows)
 else:_local_artifacts(item,tag,rows)
 if analysis:
  row['analysis_artifacts']=[]
  if tag=='lookahead'and (item/'lookahead.csv').exists():
   p=item/'lookahead.csv';_need(not p.is_symlink()and p.resolve()==p and p.is_file()
    and 0<p.stat().st_size<=50000,'native_h9_analysis_artifact_bound')
   row['analysis_artifacts']=[a for a in rows if a['path']==str(p)]
  row['analysis_status']=_expression_stage_conclusion(root,job,execution,tag,row)
 elif original['exit_code']==0 and not original['timed_out']and not original.get('resource_stop'):
  row['metrics'],row['metrics_evidence']=exact_backtest_metrics(rows,spec['validation_invocation'])
 if original['exit_code']==0 and not original['timed_out']and not original.get('resource_stop'):
  _prune_finished_stage_dirs(stage)
 return row


def _check_local_result_engine(plan,record,observed):
 # observed is separately measured by each caller using R.engine_metadata(),
 # never accepted from a child's result or the old frozen rules.
 identity=plan['identity'];version=observed['freqtrade']
 _need(record.get('actual_engine')==observed
  and record.get('engine_version')==identity['engine']==version
  and (version=='2026.10' or version=='2026.11'
       and identity.get('engine_manifest_digest')==LOCAL_ENGINE_11['manifest_digest']),
  'local_result_engine_binding')


def _native_h9_usage(record,budget):
 """Conservative Core charge is separate from measured waited child CPU."""
 rows=list(record['runs'])+[record[tag]for tag in('lookahead','recursive')
  if type(record.get(tag))is dict and 'core_result'in record[tag]]
 wall=charge=measured=0.0;valid=len(rows)<=budget['max_stages']
 for row in rows:
  result=row['core_result'];w=result.get('wall_seconds');c=result.get('cpu_seconds_budget_charge');m=row.get('cpu_seconds')
  if any(type(v)not in(int,float)or not math.isfinite(v)or v<0 for v in(w,c,m)):
   valid=False;continue
  wall+=w;charge+=c;measured+=m
  valid=valid and w<=300 and c<=400
 valid=valid and wall<=budget['aggregate_wall_seconds']and charge<=budget['aggregate_cpu_budget_charge']
 return {'stages_observed':len(rows),'wall_seconds':wall,'cpu_budget_charge':charge,
  'kernel_waited_child_cpu_seconds':measured,'budget_charge_is_not_measured_CPU':True,
  'old_H9_spend_or_remaining':'UNKNOWN_NOT_RESET','within_single_candidate_bound':valid}


def _local_refusal_directory(root,job):
 from producer import runtime_context_v1 as R
 base=R.C._safe(root,'items/'+job['item'])
 _need(base.is_dir()and base.resolve()==base,'local_refusal_item_directory')
 for path in base.iterdir():
  _need(path.name in('runner.stdout.txt','runner.stderr.txt','worker_refusal.json')
   and not path.is_symlink()and path.is_file()and path.stat().st_nlink==1,'local_refusal_execution_artifact')
 return base


def _record_local_worker_refusal(root,job,core,error):
 import psutil
 import supply_core as S
 from producer import runtime_context_v1 as R
 reason=str(error)
 _need(re.fullmatch(r'local_resource_admission_wait:[A-Z0-9_|]+',reason)is not None,'local_refusal_not_resource_admission')
 base=_local_refusal_directory(root,job);pid=os.getpid();born=psutil.Process(pid).create_time()
 value={'schema_version':1,'kind':'LOCAL_RESOURCE_NO_EXECUTION','item':job['item'],
  'candidate_hash':job['candidate_hash'],'attempt_id':job['attempt_id'],'pid':pid,'born':born,
  'loaded':R.loaded_execution(root,core),'reason':reason,'created_at':S.now()}
 raw=S.canonical(value)+b'\n';_need(len(raw)<=16384,'local_refusal_bound')
 S.exclusive(base/'worker_refusal.json',raw)
 return value


def local_worker_refusal(root,job,code):
 """Exact exited-worker NO_EXECUTION evidence, never an FT result or retry."""
 import supply_core as S
 import research_item as core
 from producer import runtime_context_v1 as R
 from datetime import datetime,timedelta
 path=R.C._safe(root,'items/'+job['item']+'/worker_refusal.json')
 if not path.exists()and not path.is_symlink():return None
 try:
  _need(code is None or type(code)is int and code==75,'local_refusal_exit_code')
  _local_refusal_directory(root,job)
  _need(path.stat().st_size<=16384,'local_refusal_bound');raw=path.read_bytes()
  _need(len(raw)<=16384,'local_refusal_bound');value=json.loads(raw)
  _need(type(value)is dict and set(value)=={'schema_version','kind','item','candidate_hash','attempt_id','pid','born','loaded','reason','created_at'}
   and type(value['schema_version'])is int and value['schema_version']==1
   and value['kind']=='LOCAL_RESOURCE_NO_EXECUTION','local_refusal_schema')
  rows=[row for row in S.jobs(root)if row.get('candidate_hash')==job.get('candidate_hash')]
  _need(len(rows)==1 and set(job)==set(rows[0])and all(type(job[k])is type(rows[0][k])and job[k]==rows[0][k]for k in job),'local_refusal_persistent_job')
  _need(all(type(value[k])is str and value[k]==job[k]for k in('item','candidate_hash','attempt_id'))
   and type(value['pid'])is int and value['pid']>0 and type(job.get('pid'))is int and value['pid']==job['pid']
   and type(value['born'])in(int,float)and math.isfinite(value['born'])and value['born']>0
   and type(job.get('born'))in(int,float)and value['born']==job['born'],'local_refusal_child_identity')
  _need(S.process_alive(value['pid'],value['born'])is False,'local_refusal_child_not_known_gone')
  _need(value['loaded']==R.loaded_execution(root,core)
   and type(value['reason'])is str and re.fullmatch(r'local_resource_admission_wait:[A-Z0-9_|]+',value['reason'])is not None
   and type(value['created_at'])is str and len(value['created_at'])<=64
   and datetime.fromisoformat(value['created_at'].replace('Z','+00:00')).utcoffset()==timedelta(0),'local_refusal_source_or_reason')
  return dict(value,receipt_sha256=hashlib.sha256(raw).hexdigest())
 except (OSError,ValueError,TypeError,KeyError,AttributeError)as error:
  raise ValueError('local_worker_refusal_invalid')from error


def _fine_analysis_engine(native,R):
 """Apply the existing original runner's interpreter and engine identity checks."""
 _need(str(Path(sys.executable).resolve())==str(Path(os.environ.get('QF_THIN_PYTHON','')).resolve()),
       'local_runner_explicit_unsigned_job')
 observed=R.engine_metadata();_,profile=R.configured_engine();identity=native['identity']
 _need(identity.get('engine')==profile['version']==observed['freqtrade']
       and (profile['version']=='2026.10' or identity.get('engine_manifest_digest')==profile['manifest_digest']),
       'local_result_engine_binding')
 return observed


def _fine_analysis_context(root,job,core):
 """Rebuild the same original data/profile while leaving native active pointer alone."""
 import loop as L
 import supply_core as S
 from producer import runtime_context_v1 as R
 from public_market_proxy_v1 import FrozenPublicCache
 rows=[j for j in S.jobs(root) if j.get('candidate_hash')==job.get('candidate_hash')]
 _need(len(rows)==1 and rows[0].get('attempt_id')==job.get('attempt_id'),'fine_analysis_current_job_changed')
 L._local_job_binding(root,rows[0])
 spec=L._fine_analysis_job_spec(job)
 prepared,_=L._fine_analysis_fields(root,spec);native,_=L._fine_analysis_native(root,spec,prepared)
 _fine_analysis_engine(native,R)
 context=R.local_context(root,job['analysis_input_version'])
 context=R.C.research_pair(context,job['research_pair'],panel=job.get('research_panel',False),
                           panel_kind=job.get('research_panel_kind','futures'))
 loaded=R.loaded_execution(root,core,analysis_job=job)
 cache=FrozenPublicCache(os.environ.get('QF_PUBLIC_CACHE_DIR',''),R.C._safe(root,'freeze/public_egress.json'),
     ledger_sha256=os.environ.get('QF_PUBLIC_CACHE_LEDGER_SHA256'),freeze_sha256=os.environ.get('QF_PUBLIC_FREEZE_SHA256'))
 metadata_declared=native['identity'].get('public_market_metadata_sha256')
 generic_unpinned=(native['identity'].get('profile')=='ORIGINAL_GENERIC_EXPRESSION'
                   and metadata_declared is None and R.public_input_pin(root) is None)
 if not generic_unpinned:
  _need(cache.sha256==metadata_declared==R.public_input_pin(root),'fine_analysis_public_cache_changed')
 source=R.C._safe(root,'freeze/fine-analysis-sources/'+job['analysis_plan_id']+'.py')
 _need(source.is_file() and not source.is_symlink() and S.file_hash(source)==job['strategy_sha256']
       and source.read_bytes()==prepared['strategy_source'].encode(),'fine_analysis_reserved_source_changed')
 public_cache={'sha256':cache.sha256,'bytes':len(cache.raw),'freeze_sha256':cache.freeze_sha256,
               'ledger_sha256':cache.ledger_sha256}
 if generic_unpinned:public_cache['declaration']='EXECUTION_TIME_ONLY_NOT_PREDECLARED'
 result={'context':context,'plan':native,'loaded':loaded,'source':source,'public_cache':public_cache}
 if job.get('analysis_plan_schema') in BOUND_ANALYSIS_SCHEMAS:result['analysis_proposal']=prepared
 return result


def _fine_diagnostic_scope(job,execution):
 if job.get('analysis_plan_schema')==FORWARD_ANALYSIS_SCHEMA:return 'FORWARD_ADAPTED_FULL_POOL'
 profile=execution['plan']['identity'].get('profile')
 return {'FIXED_EXPRESSION_F8':'F8_ADAPTED_FULL_POOL',
         'ORIGINAL_GENERIC_EXPRESSION':'GENERIC_ADAPTED_FULL_POOL'}.get(profile,'ORIGINAL_PROFILE')


def _forward_plan_originals(job,execution):
 """The S24 reader uses these exact bytes alongside the process receipts."""
 import supply_core as S
 proposal=execution['analysis_proposal'];plan=proposal['identity'];terminal=proposal['terminal_target']
 raw=json.dumps(plan,sort_keys=True,allow_nan=False).encode('utf-8')
 target_body={key:value for key,value in terminal.items() if key!='identity_sha256'}
 _need(S.digest(raw)==job['analysis_plan_id']==proposal['plan_id']
       and S.digest(target_body)==terminal['identity_sha256']==plan['terminal_target_sha256'],
       'fine_analysis_forward_plan_original_changed')
 return {'forward-plan.json':raw,'forward-terminal.json':S.canonical(terminal)}


def _inside_fine_analysis(root,job,core):
 """One original attempt, two raw analyses; unknown exits are never replayed."""
 import supply_core as S
 from analysis_gate_v1 import configured_analysis_config
 root=Path(root)
 with S.lock(root/'state/.core-research.lock'):
  execution=_fine_analysis_context(root,job,core);item=root/'items'/job['item'];directory=item/'execution';path=item/'result.json'
  _need(not path.exists() and not directory.exists(),'fine_analysis_existing_work_requires_inspection')
  strategy,filename=_analysis_strategy(job)
  cfg,_=configured_analysis_config(local_backtest_config(execution['context'],cost2x=True),strategy=strategy)
  S.exclusive(directory/'config_analysis.json',S.canonical(cfg)+b'\n')
  S.exclusive(directory/'strategies'/filename,execution['source'].read_bytes())
  if job.get('analysis_plan_schema')==FORWARD_ANALYSIS_SCHEMA:
   ancestor=execution['analysis_proposal']['finite_strategy_source'].encode('utf-8')
   S.exclusive(directory/'finite-strategy.py',ancestor)
   for name,raw in _forward_plan_originals(job,execution).items():S.exclusive(directory/name,raw)
  record=dict(schema='qf.fine-analysis-result.v1',item=job['item'],attempt_id=job['attempt_id'],
      candidate_hash=job['candidate_hash'],analysis_plan_id=job['analysis_plan_id'],
      analysis_request_id=job['analysis_request_id'],source_code=execution['loaded'],public_cache=execution['public_cache'],
      analysis_config_sha256=S.file_hash(directory/'config_analysis.json'),
      diagnostic_scope=_fine_diagnostic_scope(job,execution),
      execution_status='COMPLETE',qualification='NOT_GRANTED',reports={},decision_coverage={'status':'UNKNOWN'},
      bounded_recursive={'status':'UNKNOWN'})
  for tag in ('lookahead','recursive'):
   row=_original_api_stage(root,job,execution,core,tag,job['timerange'],analysis_job=job);record['reports'][tag]=row
   if row['core_result']['exit_code']!=0 or row['core_result']['timed_out'] or row['core_result'].get('resource_stop'):
    record['execution_status']='FAILED';record['failed_stage']=tag;break
   if job.get('analysis_plan_schema') in BOUND_ANALYSIS_SCHEMAS:_v4_startup_evidence(root,job,execution,row)
   if tag=='lookahead' and job.get('analysis_plan_schema')==FORWARD_ANALYSIS_SCHEMA and row.get('analysis_status')!='PASS':
    record['execution_status']='FAILED';record['failed_stage']=tag;break
  if record['execution_status']=='COMPLETE' and len(record['reports'])==2 and execution['plan']['identity'].get('profile')=='FIXED_EXPRESSION_F8':
   record['decision_coverage']=_run_f8_recursive_stages(root,job,execution,core,
       [record['reports']['lookahead'],record['reports']['recursive']],analysis_job=job)
   if record['decision_coverage']['coverage'].get('status')=='UNKNOWN':
    record['execution_status']='FAILED';record['failed_stage']=record['decision_coverage']['stages'][-1]['tag']
   else:
    record['bounded_recursive']={'status':'PASS','scope':'F8_SEVEN_DECISIONS_30_PAIRS_FIVE_STARTUPS',
       'qualification':'NOT_GRANTED'}
  if record['execution_status']=='COMPLETE' and len(record['reports'])==2 and execution['plan']['identity'].get('profile')=='ORIGINAL_GENERIC_EXPRESSION':
   record['decision_coverage']=_run_generic_recursive_stages(root,job,execution,core,
       [record['reports']['lookahead'],record['reports']['recursive']])
   if record['decision_coverage']['coverage'].get('status')!='PASS':
    record['execution_status']='FAILED';record['failed_stage']='generic_recursive_coverage'
   else:record['bounded_recursive']=record['decision_coverage']['coverage']
  record['completed_at']=S.now();S.atomic(path,record)
  return 0 if record['execution_status']=='COMPLETE' else 1


def read_legacy_generic_result(root,job,source_root):
 """Read a prior adapted result under its original source; never grant it."""
 import supply_core as S
 root=Path(root);source_root=Path(source_root)
 _need(source_root.is_absolute() and source_root.resolve()==source_root and source_root.is_dir(),
  'legacy_analysis_source_root')
 _need(type(job)is dict and job.get('stage')=='FINE_ANALYSIS' and job.get('status') in ('FINE_ANALYSIS_FAILED','FINE_ANALYSIS_RESULT_READY')
  and job.get('analysis_input_evidence')=='PACKET_BOUND','legacy_analysis_job_scope')
 matches=[row for row in S.jobs(root) if row.get('item')==job.get('item')]
 _need(len(matches)==1 and matches[0]==job,'legacy_analysis_job_changed')
 item=root/'items'/job['item'];path=item/'result.json'
 _need(path.is_file() and not path.is_symlink() and S.file_hash(path)==job.get('result_sha256'),
  'legacy_analysis_result_changed')
 record=S.load(path);source=record.get('source_code',{}) if type(record)is dict else {}
 failed=job['status']=='FINE_ANALYSIS_FAILED'
 _need(record.get('schema')=='qf.fine-analysis-result.v1'
  and record.get('diagnostic_scope')==('ORIGINAL_PROFILE' if failed else 'GENERIC_ADAPTED_FULL_POOL')
  and record.get('execution_status')==('FAILED' if failed else 'COMPLETE')
  and (not failed or record.get('failed_stage')=='lookahead')
  and record.get('qualification')=='NOT_GRANTED'
  and all(record.get(k)==job.get(k) for k in ('item','attempt_id','candidate_hash','analysis_plan_id','analysis_request_id')),
  'legacy_analysis_result_scope')
 if not failed:
  _need(record.get('decision_coverage')=={'status':'UNKNOWN'} and record.get('bounded_recursive')=={'status':'UNKNOWN'},
   'legacy_analysis_result_scope')
 manifest_path=source_root/'NODE_SOURCE_MANIFEST.json'
 _need(manifest_path.is_file() and not manifest_path.is_symlink()
  and S.file_hash(manifest_path)==source.get('manifest_sha256'),'legacy_analysis_manifest_changed')
 manifest=S.load(manifest_path);_need(type(manifest)is dict and manifest.get('source_commit')==source.get('source_commit')
  and manifest.get('source_tag')==source.get('source_tag'),'legacy_analysis_manifest_changed')
 loaded=source.get('loaded_files');_need(type(loaded)is dict and loaded,'legacy_analysis_source_changed')
 for relative,pin in loaded.items():
  rel=Path(relative);p=source_root/rel
  _need(not rel.is_absolute() and '..' not in rel.parts and p.resolve()==p and p.is_file() and not p.is_symlink()
   and manifest.get('files',{}).get(relative)==pin and p.stat().st_size==pin.get('bytes')
   and S.file_hash(p)==pin.get('sha256'),'legacy_analysis_source_changed')
 reports=record.get('reports');_need(type(reports)is dict and list(reports)==(['lookahead'] if failed else ['lookahead','recursive']),
  'legacy_analysis_reports_scope')
 for tag,row in reports.items():
  intent=item/(tag+'.local_intent.json');receipt=item/(tag+'.execution.json')
  _need(intent.is_file() and receipt.is_file() and not intent.is_symlink() and not receipt.is_symlink()
   and S.file_hash(intent)==row.get('intent_sha256') and S.file_hash(receipt)==row.get('core_receipt_sha256'),
   'legacy_analysis_receipt_changed')
  original=S.load(intent);exit_record=S.load(receipt);result=row.get('core_result',{})
  adapter=original.get('data_context',{}).get('INPUT_BINDING',{}).get('generic_analysis_adapter')
  _need(type(adapter)is dict and original.get('attempt_id')==job['attempt_id']
   and original.get('candidate_hash')==job['candidate_hash'] and original.get('source_code_before')==source
   and exit_record.get('status')=='EXITED' and exit_record.get('result')==result
   and exit_record.get('invocation')==original.get('core_invocation')
   and exit_record.get('binding')==result.get('invocation_binding')==S.digest(original.get('core_invocation'))
   and result.get('attempt_id')==job['attempt_id'] and type(result.get('exit_code'))is int
   and (result['exit_code']!=0 if failed else result['exit_code']==0),
   'legacy_analysis_receipt_changed')
  for name in ('stdout','stderr'):
   file=item/(tag+'.'+name+'.txt')
   _need(file.is_file() and not file.is_symlink() and result.get(name+'_path')==str(file)
    and S.file_hash(file)==row.get(name+'_sha256')
    and result.get(name+'_sha256')==row.get(name+'_sha256'),'legacy_analysis_log_changed')
  if not failed and tag=='lookahead':
   artifact=item/'lookahead.csv';refs=row.get('analysis_artifacts')
   _need(artifact.is_file() and not artifact.is_symlink() and type(refs)is list and len(refs)==1
    and refs[0]=={'path':str(artifact),'bytes':artifact.stat().st_size,'sha256':S.file_hash(artifact)}
    and refs[0] in result.get('artifacts',[]),'legacy_analysis_artifact_changed')
 return {'item':job['item'],'attempt_id':job['attempt_id'],'execution_status':record['execution_status'],
  'recorded_scope':record['diagnostic_scope'],'corrected_scope':'GENERIC_ADAPTED_FULL_POOL',
  'recursive_conclusion':'NOT_EXECUTED' if failed else 'UNKNOWN',
  'source_manifest_sha256':source['manifest_sha256'],'qualification':'NOT_GRANTED',
  'scope':'ORIGINAL_SOURCE_PINNED_READ_ONLY_NO_AUTHORITY'}


def read_legacy_generic_failed_result(root,job,source_root):
 _need(type(job)is dict and job.get('status')=='FINE_ANALYSIS_FAILED','legacy_analysis_job_scope')
 return read_legacy_generic_result(root,job,source_root)


def validate_fine_analysis_result(root,job,core):
 """Revalidate original stage files; coverage alone never grants admission."""
 import supply_core as S
 execution=_fine_analysis_context(root,job,core);path=Path(root)/'items'/job['item']/'result.json';record=S.load(path)
 _need(type(record)is dict and record.get('schema')=='qf.fine-analysis-result.v1'
  and all(record.get(k)==job[k] for k in ('item','attempt_id','candidate_hash','analysis_plan_id','analysis_request_id'))
  and record.get('qualification')=='NOT_GRANTED' and record.get('source_code')==execution['loaded']
  and record.get('diagnostic_scope')==_fine_diagnostic_scope(job,execution)
  and record.get('public_cache')==execution['public_cache'] and record.get('execution_status') in ('COMPLETE','FAILED'),
  'fine_analysis_result_identity')
 from analysis_gate_v1 import configured_analysis_config
 expected_cfg,_=configured_analysis_config(local_backtest_config(execution['context'],cost2x=True),strategy=_analysis_strategy(job)[0])
 cfgpath=Path(root)/'items'/job['item']/'execution/config_analysis.json'
 _need(not cfgpath.is_symlink() and S.load(cfgpath)==expected_cfg and S.file_hash(cfgpath)==record.get('analysis_config_sha256'),
       'fine_analysis_double_cost_config_changed')
 if job.get('analysis_plan_schema')==FORWARD_ANALYSIS_SCHEMA:
  for name,raw in _forward_plan_originals(job,execution).items():
   original=cfgpath.parent/name
   _need(not original.is_symlink() and original.is_file() and original.stat().st_size==len(raw)
         and original.read_bytes()==raw,
         'fine_analysis_forward_plan_original_changed')
 reports=record.get('reports');_need(type(reports)is dict and list(reports) in (['lookahead'],['lookahead','recursive']),
  'fine_analysis_reports_scope')
 for tag,row in reports.items():
  _validate_native_h9_stage(root,job,execution,core,row,tag,job['timerange'])
  if job.get('analysis_plan_schema') in BOUND_ANALYSIS_SCHEMAS and not _f8_process_failed(row):
   _v4_startup_evidence(root,job,execution,row)
 failed=next((tag for tag,row in reports.items() if row['core_result']['exit_code']!=0
  or row['core_result']['timed_out'] or row['core_result'].get('resource_stop')),None)
 if (job.get('analysis_plan_schema')==FORWARD_ANALYSIS_SCHEMA
     and reports['lookahead'].get('analysis_status')!='PASS'):
  _need(list(reports)==['lookahead'],'generic_forward_analysis_after_failed_lookahead')
  failed='lookahead'
 coverage=record.get('decision_coverage');coverage_failed=None
 if len(reports)==2 and failed is None and execution['plan']['identity'].get('profile')=='FIXED_EXPRESSION_F8':
  from producer import expression_f8_recursive_proof_v1 as Proof
  _,clocks=Proof._pairs_and_clocks(execution['context']['expression_originals']['packet'])
  _need(type(coverage)is dict and type(coverage.get('stages'))is list and type(coverage.get('coverage'))is dict,
        'fine_analysis_coverage_scope')
  _need([row.get('tag') for row in coverage['stages']]==['f8_recursive_'+str(clock) for clock in clocks[:len(coverage['stages'])]]
        and len(coverage['stages'])<=len(clocks) and not any(_f8_process_failed(row) for row in coverage['stages'][:-1]),
        'fine_analysis_coverage_order')
  for row in coverage['stages']:
   _validate_native_h9_stage(root,job,execution,core,row,row['tag'],job['timerange'])
  if coverage['coverage'].get('status')=='UNKNOWN':
   _need(coverage['stages'] and coverage['coverage'].get('reason')=='STAGE_FAILED','fine_analysis_coverage_failed')
   row=coverage['stages'][-1];result=row['core_result']
   _need(result['exit_code']!=0 or result['timed_out'] or result.get('resource_stop'),'fine_analysis_coverage_failed')
   coverage_failed=row['tag']
  else:_need(coverage['coverage']==_f8_recursive_evidence(root,job,execution),'fine_analysis_coverage_changed')
 if len(reports)==2 and failed is None and execution['plan']['identity'].get('profile')=='ORIGINAL_GENERIC_EXPRESSION':
  _,clocks=_generic_decision_clocks(root,execution)
  _need(type(coverage)is dict and type(coverage.get('stages'))is list and type(coverage.get('coverage'))is dict,
   'generic_recursive_coverage_scope')
  rows=coverage['stages'];_need(len(rows)<=len(clocks)
   and [row.get('tag') for row in rows]==['generic_recursive_'+str(c) for c in clocks[:len(rows)]]
   and not any(_f8_process_failed(row) for row in rows[:-1]),'generic_recursive_coverage_order')
  for row in rows:_validate_native_h9_stage(root,job,execution,core,row,row['tag'],job['timerange'])
  value=coverage['coverage']
  if value.get('status')=='PASS':
   _need(value==_generic_recursive_evidence(root,job,execution,core,rows),'generic_recursive_coverage_changed')
  elif value.get('reason')=='STAGE_FAILED':
   _need(rows and _f8_process_failed(rows[-1]),'generic_recursive_coverage_failed');coverage_failed='generic_recursive_coverage'
  elif value.get('reason')=='EVIDENCE_INVALID':
   try:_generic_recursive_evidence(root,job,execution,core,rows)
   except (ValueError,KeyError,TypeError,OSError) as exc:
    _need(value.get('error')==str(exc),'generic_recursive_coverage_changed')
   else:raise ValueError('generic_recursive_coverage_changed')
   coverage_failed='generic_recursive_coverage'
  else:raise ValueError('generic_recursive_coverage_changed')
 failed=failed or coverage_failed
 expected_bounded=({'status':'PASS','scope':'F8_SEVEN_DECISIONS_30_PAIRS_FIVE_STARTUPS','qualification':'NOT_GRANTED'}
   if len(reports)==2 and not failed and execution['plan']['identity'].get('profile')=='FIXED_EXPRESSION_F8'
   else coverage['coverage'] if len(reports)==2 and not failed
     and execution['plan']['identity'].get('profile')=='ORIGINAL_GENERIC_EXPRESSION'
   else {'status':'UNKNOWN'})
 _need(record.get('bounded_recursive')==expected_bounded,'fine_analysis_bounded_recursive_changed')
 _need((record['execution_status']=='FAILED' and failed==record.get('failed_stage')) or
       (record['execution_status']=='COMPLETE' and failed is None and len(reports)==2),'fine_analysis_execution_status')
 return record


def _inside_worker(root,item):
 import resource
 _inside_local_check(root);root=Path(root)
 import supply_core as S
 import loop as L
 from producer import runtime_context_v1 as R
 job=next((j for j in S.jobs(root)if j.get('item')==item),None)
 L._local_job_binding(root,job)
 _need(job['attempt_id']==os.environ.get('QF_JOB_ATTEMPT')and job['status']in('STARTING','RESEARCHING'),'local_worker_attempt')
 _,core=L._local_runtime(root)
 if job.get('stage')=='FINE_ANALYSIS':return _inside_fine_analysis(root,job,core)
 # A reserved sole worker waits for the existing research owner. Lock
 # contention is not an unknown Freqtrade execution and creates no trial.
 with S.lock(root/'state/.core-research.lock'):
  try:execution=R.runner_context(root,job,core)
  except BlockingIOError as error:
   if not re.fullmatch(r'local_resource_admission_wait:[A-Z0-9_|]+',str(error)):raise
   value=_record_local_worker_refusal(root,job,core,error)
   print('LOCAL_RESOURCE_NO_EXECUTION',value['item'],value['attempt_id'],flush=True);return 75
  h9=_is_native_h9(job)
  # L1 stays unsigned and immutable. The separate ranked TEST package stage
  # can project a committed schema2 result without rewriting this research.
  configured_policy=(R.native_policy(root).get('configured_test')
   if job.get('research_pair') is not None
   and execution['plan']['research_configuration']['value']['schema_version']==1 else None)
  if h9:
   budget=_native_h9_budget(execution,core);_native_h9_manifest(root,execution['context'])
   _,strategy,analysis_policy=_native_h9_parameters(execution['plan'],job)
  path=root/'items'/item/'result.json';directory=path.parent/'execution'
  _need(not path.exists()and not directory.exists(),'local_existing_work_requires_reconciliation')
  for limit,bound in((resource.RLIMIT_FSIZE,16000000),(resource.RLIMIT_CPU,400)):
   _,hard=resource.getrlimit(limit);value=bound if hard<0 else min(bound,hard);resource.setrlimit(limit,(value,value))
  for tag,name in((False,'config.json'),(True,'config_cost2x.json')):
   S.exclusive(directory/name,S.canonical(local_backtest_config(execution['context'],cost2x=tag))+b'\n')
  if h9 and analysis_policy is not None:
   analysis_cfg,normalization=_native_h9_analysis_config(execution['context'])
   S.exclusive(directory/'config_analysis.json',S.canonical(analysis_cfg)+b'\n')
  if configured_policy is not None or job.get('execution_pairs'):
   from analysis_gate_v1 import configured_analysis_config
   analysis_cfg,normalization=configured_analysis_config(
    local_backtest_config(execution['context']),strategy='QFThin'+job['param_id'])
   S.exclusive(directory/'config_analysis.json',S.canonical(analysis_cfg)+b'\n')
  S.exclusive(directory/'strategies'/('qfthin_'+job['param_id'].lower()+'.py'),execution['plan']['strategy_source'].encode())
  binding=_local_binding(job)
  binding['public_market_metadata_sha256']=execution['public_cache']['sha256']
  record={k:job[k]for k in('item','param_id','stage','timerange','candidate_hash','attempt_id','local_plan_id','continuing_plan_id')}
  record.update(input_binding=binding,runtime=execution['loaded'],engine_version=execution['engine']['freqtrade'],
   actual_engine=execution['engine'],public_cache=execution['public_cache'],
   generated_at=S.now(),research_purpose='DEVELOPMENT_ONLY',first_discovery_countable=False,historical_dedup='UNKNOWN',
   global_total_trials='UNKNOWN_NOT_RESET',economic_evidence='UNKNOWN',formal_qualification='NOT_EVALUATED',funding_evidence='UNKNOWN',runs=[])
  if h9:
   record.update(native_h9_version=job['native_h9_version'],native_h9_profile=NATIVE_H9_PROFILE,
    strategy_class=strategy,history_protocol='R55-native-H9-v1',native_h9_budget=budget,
    frozen_h9_manifest_ref=execution['context']['frozen_h9_manifest_ref'],
    actual_execution_config_sha256=S.file_hash(directory/'config.json'),
    actual_cost2x_config_sha256=S.file_hash(directory/'config_cost2x.json'),
    lookahead={'status':'UNKNOWN','reason':'BACKTESTS_NOT_COMPLETE'},
    recursive={'status':'UNKNOWN','reason':'BACKTESTS_NOT_COMPLETE'})
   if analysis_policy is not None:
    record.update(actual_analysis_config_sha256=S.file_hash(directory/'config_analysis.json'),
     analysis_config_normalization=normalization)
  if configured_policy is not None:
   from analysis_gate_v1 import CONFIGURED_TEST_PROFILE,frozen_job_family
   record.update(configured_test_profile=CONFIGURED_TEST_PROFILE,
    configured_test_policy_sha256=S.digest(configured_policy),configured_test_selected=False,
    strategy_class='QFThin'+job['param_id'],family=frozen_job_family(root,execution['plan']),
    actual_execution_config_sha256=S.file_hash(directory/'config.json'),
    actual_cost2x_config_sha256=S.file_hash(directory/'config_cost2x.json'),
    actual_analysis_config_sha256=S.file_hash(directory/'config_analysis.json'),
    analysis_config_normalization=normalization,
    lookahead={'status':'UNKNOWN','reason':'BACKTESTS_NOT_COMPLETE'},
    recursive={'status':'UNKNOWN','reason':'BACKTESTS_NOT_COMPLETE'})
  _check_local_result_engine(execution['plan'],record,R.engine_metadata())
  stages=_local_stages(job,core)
  launcher=None
  if (os.environ.get('QF_NATIVE_TEST_OFFLINE_ONCE')=='1' and not h9 and configured_policy is None
      and job.get('research_pair') is not None and not job.get('execution_pairs')
      and job.get('research_funding_contract') is None):
   launcher=core.warm_backtest_launcher()
  options={'backtest_launcher':launcher}if launcher is not None else{}
  if launcher is not None and R.native_mode():options['plan_view']=S._job_store().ActivePlanView(root)
  for tag,interval in stages:
   row=_original_api_stage(root,job,execution,core,tag,interval,**options);record['runs'].append(row)
   if h9:record['native_h9_budget_observation']=_native_h9_usage(record,budget)
   if row['metrics']is None or h9 and not record['native_h9_budget_observation']['within_single_candidate_bound']:
    if h9:record['failed_stage']=tag
    record.update(research_status='LOCAL_UNSIGNED_FAILED',completed_at=S.now())
    record.update(R.C.research_result_fields(record,job));S.atomic(path,record);return 1
   if tag=='main':record['economic_evidence']='INSUFFICIENT'if row['metrics']['trades']<30 else'NOT_FORMALLY_EVALUATED'
  if h9:
   for tag in('lookahead','recursive'):record[tag]={'status':'UNKNOWN','reason':'ANALYSIS_NOT_EXECUTED'}
   for tag in('lookahead','recursive'):
    record[tag]=_original_api_stage(root,job,execution,core,tag,job['timerange'])
    record['native_h9_budget_observation']=_native_h9_usage(record,budget)
    if not record['native_h9_budget_observation']['within_single_candidate_bound']:
     record.update(research_status='LOCAL_UNSIGNED_FAILED',failed_stage=tag,completed_at=S.now());S.atomic(path,record);return 1
   failed=next((tag for tag in('lookahead','recursive')if record[tag]['core_result']['exit_code']!=0
    or record[tag]['core_result']['timed_out']or record[tag]['core_result'].get('resource_stop')),None)
   record.update(research_status='LOCAL_UNSIGNED_FAILED'if failed else'LOCAL_UNSIGNED_COMPLETE',completed_at=S.now())
   if failed:record['failed_stage']=failed
  else:
   record.update(research_status='LOCAL_UNSIGNED_COMPLETE',completed_at=S.now(),
    lookahead={'status':'UNKNOWN','reason':'L1_skip_extra_no_package'},recursive={'status':'UNKNOWN','reason':'L1_skip_extra_no_package'})
   if job.get('execution_pairs'):
    for tag in ('lookahead','recursive'):
     if (tag=='recursive' and execution['plan']['identity'].get('profile')=='FIXED_EXPRESSION_F8'
         and _f8_process_failed(record['lookahead'])):
      record[tag]={'skipped':True,'reason':'PRIOR_DIAGNOSTIC_FAILED','cpu_seconds':0}
      break
     record[tag]=_original_api_stage(root,job,execution,core,tag,job['timerange'])
    record['analysis_cpu_seconds']=sum(record[tag]['cpu_seconds']for tag in ('lookahead','recursive'))
    record['completed_at']=S.now()
    f8_evidence=_run_f8_recursive_stages(root,job,execution,core,[record['lookahead'],record['recursive']])
    if f8_evidence is not None:record['f8_recursive_evidence']=f8_evidence
    record['completed_at']=S.now()
   if configured_policy is not None:
    from analysis_gate_v1 import select_configured_test
    fields=R.C.research_result_fields(record,job)
    if fields['counts_as_effective_research'] and select_configured_test(
      root,job,record['family'],configured_policy):
     record['configured_test_selected']=True
     selected=S.load(root/'state/continuation.json')['native_test']['configured_candidate']
     declared=path.parent/'configured_test_selection.json'
     S.exclusive(declared,S.canonical(selected)+b'\n')
     record['configured_test_selection_ref']={'path':str(declared.relative_to(root)),
       'sha256':S.file_hash(declared)}
     for tag in('lookahead','recursive'):
      record[tag]=_original_api_stage(root,job,execution,core,tag,job['timerange'])
     record['analysis_cpu_seconds']=sum(record[tag]['cpu_seconds']for tag in('lookahead','recursive'))
     record['completed_at']=S.now()
  record.update(R.C.research_result_fields(record,job))
  S.atomic(path,record)
  if record.get('configured_test_selected') is True:
   from analysis_gate_v1 import finish_configured_test
   finish_configured_test(root,job,record)
  print(record['research_status'],item,job['attempt_id'],flush=True)
  return 0 if record['research_status']=='LOCAL_UNSIGNED_COMPLETE'else 1


# This runner transition adds a launch path only. The prior bound
# terminal result retains its own runner/intent/ZIP identities.
_RETAINED_WARM_RUNNER_TRANSITION = (
    {"git_path": "core/runner/research_item.py", "bytes": 26206, "mode": "100644",
     "sha256": "4c5a0dbb73f1e5f1ab73b72eef278cbd796751fca4d62839f55f2221adf1646e"},
    {"git_path": "core/runner/research_item.py", "bytes": 29946, "mode": "100644",
     "sha256": "9593cf2b6ee3d1dfcf9c312006ad5c2389f8d5ae69eea37284f355f0c178ba74"},
)


def _retained_local_runtime(root,job,record,current):
 """Read a committed execution; never relabel it as the current reader."""
 import copy
 import supply_core as S
 old=record.get('runtime')
 if old==current:return current
 _need(job.get('research_pair')is not None and job.get('status')in('LOCAL_RESULT_READY','PACKAGED'),
  'local_result_identity')
 _need(job.get('result_sha256')==S.file_hash(Path(root)/'items'/job['item']/'result.json')
  and type(old)is dict and set(old)==set(current),'local_result_retained_runtime_binding')
 for key,pattern in(('source_commit','[0-9a-f]{40}'),('manifest_sha256','[0-9a-f]{64}'),
   ('source_tag','(?:r53-mini-|r55-mini-)[a-z0-9][a-z0-9.-]{0,90}')):
  _need(type(old.get(key))is str and re.fullmatch(pattern,old[key]),'local_result_retained_runtime_binding')
 pins=old.get('loaded_files');expected=current['loaded_files']
 _need(type(pins)is dict and set(pins)==set(expected)and 'runner/research_item.py'in pins,
  'local_result_retained_runtime_binding')
 for name,pin in pins.items():
  _need(type(pin)is dict and set(pin)=={'git_path','bytes','sha256','mode'}
   and pin['git_path']==expected[name]['git_path']and type(pin['bytes'])is int and 0<pin['bytes']<=262144
   and type(pin['sha256'])is str and re.fullmatch('[0-9a-f]{64}',pin['sha256'])
   and pin['mode']in('100644','100755'),'local_result_retained_runtime_binding')
 previous_runner=pins['runner/research_item.py'];current_runner=expected['runner/research_item.py']
 _need(old['engine_image']==current['engine_image'] and old['engine_image'] in LOCAL_ENGINES
  and old['contextlib_source_sha256']==current['contextlib_source_sha256']
  and old['pyc_policy']==current['pyc_policy']
  and (previous_runner==current_runner or (previous_runner,current_runner)==_RETAINED_WARM_RUNNER_TRANSITION),
  'local_result_retained_runtime_engine_or_runner')
 # The caller still reconstructs and verifies every frozen intent, execution
 # receipt, raw log, ZIP/report/config, analysis conclusion and assessment.
 return copy.deepcopy(old)


def validate_local_result(root,job):
 import supply_core as S
 import loop as L
 from producer import runtime_context_v1 as R
 L._local_job_binding(root,job);_,core=L._local_runtime(root)
 path=Path(root)/'items'/job['item']/'result.json';record=S.load(path)
 if _is_native_h9(job):
  context=R.native_h9_context(root,job['native_h9_version'])
  return validate_native_h9_result(root,job,record,context,core)
 _need(record.get('research_purpose')=='DEVELOPMENT_ONLY'and record.get('first_discovery_countable')is False
  and record.get('global_total_trials')=='UNKNOWN_NOT_RESET'and record.get('formal_qualification')=='NOT_EVALUATED'
  and record.get('funding_evidence')=='UNKNOWN','local_result_scope')
 plan=R.frozen_job_plan(root,S.state_locked(root),job)
 _check_local_result_engine(plan,record,R.engine_metadata())
 from public_market_proxy_v1 import FrozenPublicCache
 cache=FrozenPublicCache(os.environ['QF_PUBLIC_CACHE_DIR'],Path(root)/'freeze/public_egress.json',
  ledger_sha256=os.environ['QF_PUBLIC_CACHE_LEDGER_SHA256'],freeze_sha256=os.environ['QF_PUBLIC_FREEZE_SHA256'])
 public={'sha256':cache.sha256,'bytes':len(cache.raw),'freeze_sha256':cache.freeze_sha256,'ledger_sha256':cache.ledger_sha256}
 execution={'context':R.local_context(root,plan['binding']['input_version']),'plan':plan,
  'loaded':_retained_local_runtime(root,job,record,R.loaded_execution(root,core)),
  'public_cache':public}
 if job.get('research_pair') is not None:
  execution['context']=R.C.research_pair(execution['context'],job['research_pair'],panel=job.get('research_panel',False))
 binding=_local_binding(job)
 binding['public_market_metadata_sha256']=plan['identity']['public_market_metadata_sha256']
 _need(record.get('runtime')==execution['loaded']and record.get('attempt_id')==job['attempt_id']
  and record.get('candidate_hash')==job['candidate_hash']and record.get('local_plan_id')==job['local_plan_id']
  and record.get('input_binding')==binding and type(execution['public_cache'])is dict
  and record.get('public_cache')==public
  and execution['public_cache'].get('sha256')==binding['public_market_metadata_sha256']
  and record.get('research_status')in('LOCAL_UNSIGNED_COMPLETE','LOCAL_UNSIGNED_FAILED'),'local_result_identity')
 stages=_local_stages(job,core)
 runs=_local_result_runs(record,len(stages))
 for row,(tag,interval)in zip(runs,stages):
  expected=_stage_spec(root,job,execution,tag,interval);item=path.parent
  intent=item/(tag+'.local_intent.json');checkpoint=item/(tag+'.execution.json')
  _need(row.get('tag')==tag and row.get('interval')==interval and S.load(intent)==expected
   and S.file_hash(intent)==row['intent_sha256']and S.file_hash(checkpoint)==row['core_receipt_sha256'],'local_stage_original_pins')
  funding=expected['core_invocation']['input_binding'].get('research_funding_clock')
  if funding is not None:
   _need(row.get('research_funding_clock_sha256')==S.digest(funding),'research_funding_stage_binding')
  receipt=S.load(checkpoint);original=row['core_result']
  _need(receipt.get('status')=='EXITED'and receipt.get('binding')==S.digest(expected['core_invocation'])and receipt.get('result')==original,'local_stage_exit_binding')
  for stream in('stdout','stderr'):
   try:_,digest,_=_metrics_regular_file(item/(tag+'.'+stream+'.txt'),max_bytes=16000000)
   except (OSError,ValueError) as exc:raise ValueError('local_stage_log_changed') from exc
   _need(digest==row[stream+'_sha256'],'local_stage_log_changed')
  _local_artifacts(item,tag,original['artifacts'])
  if row['metrics']is not None:
   metrics,evidence=exact_backtest_metrics(original['artifacts'],expected['validation_invocation'])
   _need(metrics==row['metrics']and evidence==row['metrics_evidence'],'local_stage_zip_changed')
  else:_need(record['research_status']=='LOCAL_UNSIGNED_FAILED','local_complete_without_metrics')
 m=runs[0]['metrics'];economic='UNKNOWN'if m is None else'INSUFFICIENT'if m['trades']<30 else'NOT_FORMALLY_EVALUATED'
 if job.get('research_pair') is not None:
  expected=R.C.research_result_fields(record,job)
  _need(all(record.get(k)==v for k,v in expected.items()),'research_result_assessment_changed')
  economic=expected['economic_evidence']
 if job.get('execution_pairs'):
  for tag in ('lookahead','recursive'):
   if (tag=='recursive' and plan['identity'].get('profile')=='FIXED_EXPRESSION_F8'
       and _f8_process_failed(record['lookahead'])):
    _need(record[tag]=={'skipped':True,'reason':'PRIOR_DIAGNOSTIC_FAILED','cpu_seconds':0},'f8_recursive_skip_changed')
    break
   _validate_native_h9_stage(root,job,execution,core,record[tag],tag,job['timerange'])
  _need(record.get('analysis_cpu_seconds')==sum(record[tag]['cpu_seconds']for tag in ('lookahead','recursive')),
   'joint_analysis_CPU_changed')
  f8=record.get('f8_recursive_evidence')
  if plan['identity'].get('profile')=='FIXED_EXPRESSION_F8':
   from producer import expression_f8_recursive_proof_v1 as F8Proof
   _need(type(f8)is dict and type(f8.get('stages'))is list and type(f8.get('coverage'))is dict
    and f8['coverage'].get('qualification')=='NOT_GRANTED','f8_recursive_result_scope')
   _,clocks=F8Proof._pairs_and_clocks(execution['context']['expression_originals']['packet'])
   rows=f8['stages'];_need(len(rows)<=len(clocks),'f8_recursive_stage_count')
   if not rows:
    _need(f8['coverage']=={'status':'UNKNOWN','reason':'DIAGNOSTIC_FAILED','qualification':'NOT_GRANTED'}
     and any(_f8_process_failed(record[tag]) for tag in ('lookahead','recursive')),
     'f8_recursive_prior_status')
   for clock,row in zip(clocks,rows):
    tag='f8_recursive_'+str(clock)
    _validate_native_h9_stage(root,job,execution,core,row,tag,job['timerange'])
    _need(row.get('analysis_status')==_expression_stage_conclusion(root,job,execution,tag,row),'f8_recursive_stage_conclusion')
   if rows and f8['coverage'].get('status')=='UNKNOWN':
    result=rows[-1]['core_result']
    _need(f8['coverage']=={'status':'UNKNOWN','reason':'STAGE_FAILED','qualification':'NOT_GRANTED'}
     and (result['exit_code']!=0 or result['timed_out'] or result.get('resource_stop')),'f8_recursive_failed_status')
   elif rows:
    _need(len(rows)==len(clocks) and f8['coverage']==_f8_recursive_evidence(root,job,execution),'f8_recursive_result_changed')
 _need(record.get('economic_evidence')==economic,'local_result_economic_evidence')
 if 'configured_test_profile' in record:
  from analysis_gate_v1 import CONFIGURED_TEST_PROFILE,configured_analysis_config,frozen_job_family
  policy=R.native_policy(root).get('configured_test')
  _need(policy is not None and record['configured_test_profile']==CONFIGURED_TEST_PROFILE
   and record.get('configured_test_policy_sha256')==S.digest(policy)
   and type(record.get('configured_test_selected'))is bool
   and record.get('strategy_class')=='QFThin'+job['param_id']
   and record.get('family')==frozen_job_family(root,plan),'configured_result_profile')
  cfg,norm=configured_analysis_config(local_backtest_config(execution['context']),
   strategy=record['strategy_class'])
  directory=path.parent/'execution'
  for name,field in(('config.json','actual_execution_config_sha256'),
     ('config_cost2x.json','actual_cost2x_config_sha256'),('config_analysis.json','actual_analysis_config_sha256')):
   _need(S.file_hash(directory/name)==record.get(field),'configured_execution_config_changed')
  _need(S.load(directory/'config_analysis.json')==cfg
   and S.canonical(record.get('analysis_config_normalization'))==S.canonical(norm),
   'configured_analysis_configuration_changed')
  if record['configured_test_selected']:
   _need(record.get('counts_as_effective_research')is True and job['research_pair']==policy['pair'],
    'configured_TEST_sample_or_lane')
   ref=record.get('configured_test_selection_ref',{})
   declared=R.C._safe(root,'items/'+job['item']+'/configured_test_selection.json')
   _need(ref=={'path':str(declared.relative_to(Path(root))),'sha256':S.file_hash(declared)},
    'configured_TEST_declaration_changed')
   selected=S.load(declared)
   _need(selected.get('state')=='DECLARED'and selected.get('profile')==CONFIGURED_TEST_PROFILE
    and selected.get('policy_sha256')==S.digest(policy)
    and selected.get('family')==record['family']and selected.get('pair')==job['research_pair']
    and all(selected.get(k)==job[k]for k in('item','attempt_id','candidate_hash')),
    'configured_TEST_declaration_identity')
   for tag in('lookahead','recursive'):
    _validate_native_h9_stage(root,job,execution,core,record[tag],tag,job['timerange'])
   _need(record.get('analysis_cpu_seconds')==sum(record[tag]['cpu_seconds']for tag in('lookahead','recursive')),
    'configured_analysis_CPU_changed')
  else:
   reason='L1_skip_extra_no_package'if record['research_status']=='LOCAL_UNSIGNED_COMPLETE'else'BACKTESTS_NOT_COMPLETE'
   _need(all(record.get(tag)=={'status':'UNKNOWN','reason':reason}for tag in('lookahead','recursive')),
    'configured_unselected_analysis_changed')
 return record


def _validate_native_h9_stage(root,job,execution,core,row,tag,interval):
 import supply_core as S
 expected=_stage_spec(root,job,execution,tag,interval);item=Path(root)/'items'/job['item']
 funding=expected['core_invocation']['input_binding'].get('research_funding_clock')
 if funding is not None:
  _need(row.get('research_funding_clock_sha256')==S.digest(funding),'research_funding_stage_binding')
 intent=item/(tag+'.local_intent.json');checkpoint=item/(tag+'.execution.json')
 _need(type(row)is dict and row.get('tag')==tag and row.get('interval')==interval
  and not intent.is_symlink()and not checkpoint.is_symlink()
  and S.load(intent)==expected and S.file_hash(intent)==row.get('intent_sha256')
  and S.file_hash(checkpoint)==row.get('core_receipt_sha256'),'native_h9_stage_original_pins')
 receipt=S.load(checkpoint);original=row.get('core_result')
 _need(type(original)is dict and receipt.get('status')=='EXITED'
  and receipt.get('binding')==S.digest(expected['core_invocation'])
  and receipt.get('invocation')==expected['core_invocation']
  and original.get('invocation_binding')==receipt['binding']and original.get('attempt_id')==job['attempt_id']
  and receipt.get('result')==original,'native_h9_stage_exit_binding')
 for stream in('stdout','stderr'):
  path=item/(tag+'.'+stream+'.txt')
  try:_,digest,_=_metrics_regular_file(path,max_bytes=16000000)
  except (OSError,ValueError) as exc:raise ValueError('native_h9_stage_log_changed') from exc
  _need(original.get(stream+'_path')==str(path)
   and digest==row.get(stream+'_sha256')==original.get(stream+'_sha256'),'native_h9_stage_log_changed')
 if tag in('lookahead','recursive'):_native_h9_artifacts(item,tag,original.get('artifacts',[]))
 else:_local_artifacts(item,tag,original.get('artifacts',[]))
 if tag=='lookahead':_need(receipt.get('artifact_preimage')==expected['analysis_artifact_preimage'],'native_h9_csv_preimage')
 if tag.startswith('wf'):
  frozen=execution['plan']['identity']['folds'][int(tag[2:])-1]
  _need(all(row.get(k)==v for k,v in frozen.items()),'native_h9_fold_changed')
 if tag in('lookahead','recursive'):
  _need(row.get('metrics')is None and row.get('analysis_status')==
   _expression_stage_conclusion(root,job,execution,tag,row),
   'native_h9_analysis_output_changed')
 elif row.get('metrics')is not None:
  metric,evidence=exact_backtest_metrics(original['artifacts'],expected['validation_invocation'])
  _need(metric==row['metrics']and evidence==row.get('metrics_evidence'),'native_h9_stage_zip_changed')
 return original


def validate_native_h9_result(root,job,record,context,core):
 """Recheck immutable H9 originals by version, not today's active plan pointer."""
 import supply_core as S
 from producer import runtime_context_v1 as R
 _need(_is_native_h9(job)and type(record)is dict,'native_h9_result_scope')
 plan=context['native_h9_plan'];loaded=R.loaded_execution(root,core,native_h9=True)
 param,strategy_class,analysis_policy=_native_h9_parameters(plan,job)
 _native_h9_manifest(root,context)
 execution={'plan':plan,'context':context,'loaded':loaded,'public_cache':record.get('public_cache')}
 budget=_native_h9_budget(execution,core)
 _need(record.get('native_h9_profile')==NATIVE_H9_PROFILE
  and record.get('native_h9_version')==job['native_h9_version']
  and record.get('history_protocol')=='R55-native-H9-v1'
  and record.get('strategy_class')==strategy_class and record.get('timerange')=='20250601-20260228'
  and record.get('research_status')in('LOCAL_UNSIGNED_COMPLETE','LOCAL_UNSIGNED_FAILED')
  and record.get('runtime')==loaded and record.get('native_h9_budget')==budget
  and record.get('frozen_h9_manifest_ref')==context['frozen_h9_manifest_ref']
  and record.get('first_discovery_countable')is False and record.get('historical_dedup')=='UNKNOWN'
  and record.get('global_total_trials')=='UNKNOWN_NOT_RESET'and record.get('formal_qualification')=='NOT_EVALUATED'
  and record.get('funding_evidence')=='UNKNOWN','native_h9_result_scope')
 for k in('item','param_id','stage','candidate_hash','attempt_id','local_plan_id','continuing_plan_id'):
  _need(record.get(k)==job[k]and type(record.get(k))is type(job[k]),'native_h9_result_job_identity')
 _check_local_result_engine(plan,record,R.engine_metadata())
 binding=_local_binding(job);binding['public_market_metadata_sha256']=record['public_cache']['sha256']
 _need(record.get('input_binding')==binding and context['data_sha256']==binding['data_sha256']
  and S.file_hash(Path(context['config_path']))==binding['config_sha256']
  and S.digest(context['rules'])==binding['evaluation_sha256'],'native_h9_result_input_binding')
 item=Path(root)/'items'/job['item'];directory=item/'execution'
 strategy=directory/('strategies/qfthin_'+param.lower()+'.py')
 _need(not strategy.is_symlink()and S.file_hash(strategy)==binding['strategy_sha256']
  and strategy.read_text()==plan['strategy_source'],'native_h9_execution_strategy_changed')
 for doubled,name,key in((False,'config.json','actual_execution_config_sha256'),
                          (True,'config_cost2x.json','actual_cost2x_config_sha256')):
  path=directory/name;expected=S.canonical(local_backtest_config(context,cost2x=doubled))+b'\n'
  _need(not path.is_symlink()and path.read_bytes()==expected
   and S.file_hash(path)==record.get(key),'native_h9_execution_config_changed')
 if analysis_policy is not None:
  cfg,normalization=_native_h9_analysis_config(context);path=directory/'config_analysis.json'
  _need(not path.is_symlink()and path.read_bytes()==S.canonical(cfg)+b'\n'
   and S.file_hash(path)==record.get('actual_analysis_config_sha256')
   and record.get('analysis_config_normalization')==normalization,'native_h9_diagnostic_config_changed')
 else:
  _need('actual_analysis_config_sha256'not in record and 'analysis_config_normalization'not in record
   and not os.path.lexists(directory/'config_analysis.json'),'native_h9_legacy_analysis_mapping_changed')
 from public_market_proxy_v1 import FrozenPublicCache
 cache=FrozenPublicCache(os.environ['QF_PUBLIC_CACHE_DIR'],Path(root)/'freeze/public_egress.json',
  ledger_sha256=os.environ['QF_PUBLIC_CACHE_LEDGER_SHA256'],freeze_sha256=os.environ['QF_PUBLIC_FREEZE_SHA256'])
 _need(record['public_cache']=={'sha256':cache.sha256,'bytes':len(cache.raw),
  'freeze_sha256':cache.freeze_sha256,'ledger_sha256':cache.ledger_sha256},'native_h9_public_cache_changed')
 runs=record.get('runs');stages=_local_stages(job,core)
 _need(type(runs)is list and 1<=len(runs)<=7,'native_h9_result_stage_count')
 for index,(row,(tag,interval))in enumerate(zip(runs,stages)):
  _validate_native_h9_stage(root,job,execution,core,row,tag,interval)
  _need(row.get('metrics')is not None or index==len(runs)-1 and record['research_status']=='LOCAL_UNSIGNED_FAILED',
   'native_h9_result_stop_at_failure')
 if record['research_status']=='LOCAL_UNSIGNED_COMPLETE':_need(len(runs)==7,'native_h9_result_stage_count')
 for tag in('lookahead','recursive'):
  row=record.get(tag)
  if type(row)is dict and 'core_result'in row:
   _need(len(runs)==7 and all(r.get('metrics')is not None for r in runs),'native_h9_analysis_before_backtests')
   _validate_native_h9_stage(root,job,execution,core,row,tag,job['timerange'])
  else:
   why='ANALYSIS_NOT_EXECUTED'if len(runs)==7 and all(r.get('metrics')is not None for r in runs)else'BACKTESTS_NOT_COMPLETE'
   _need(record['research_status']=='LOCAL_UNSIGNED_FAILED'and row=={'status':'UNKNOWN','reason':why},
    'native_h9_analysis_original_missing')
 usage=_native_h9_usage(record,budget)
 _need(record.get('native_h9_budget_observation')==usage,'native_h9_budget_observation_changed')
 if record['research_status']=='LOCAL_UNSIGNED_COMPLETE':
  _need(usage['stages_observed']==9 and usage['within_single_candidate_bound'],'native_h9_budget_incomplete')
 m=runs[0].get('metrics');economic='UNKNOWN'if m is None else'INSUFFICIENT'if m['trades']<30 else'NOT_FORMALLY_EVALUATED'
 _need(record.get('economic_evidence')==economic,'native_h9_result_economic_evidence')
 return record


def _local_result_runs(record,stage_count=4):
 runs=record.get('runs')
 _need(type(stage_count)is int and 4<=stage_count<=12 and type(runs)is list and 1<=len(runs)<=stage_count and all(type(row)is dict for row in runs),'local_result_stage_count')
 _need(all(row.get('metrics')is not None for row in runs[:-1])
  and (len(runs)==stage_count and runs[-1].get('metrics')is not None if record.get('research_status')=='LOCAL_UNSIGNED_COMPLETE'
       else record.get('research_status')=='LOCAL_UNSIGNED_FAILED'and runs[-1].get('metrics')is None),'local_result_stop_at_first_failure')
 return runs


def _local_loop_preflight(root):
 import loop as L
 _need(Path(getattr(L,'__file__','')).resolve()==Path(root)/'producer/loop.py'
  and all(callable(getattr(L,name,None))for name in('_local_job_binding','_local_runtime','local_once')),'local_loop_api_absent')
 result=subprocess.run([sys.executable,'-B',str(Path(root)/'producer/loop.py'),'--help'],capture_output=True,timeout=5)
 _need(result.returncode==0 and len(result.stdout)<=16000 and len(result.stderr)<=16000
  and b'--local-once'in result.stdout,'local_loop_cli_absent')


def _inside_cache(root):
 import time
 _inside_local_check(root)
 import public_market_proxy_v1 as P
 class LoggedHandler(P.Handler):
  def log_request(self,code='-',size='-'):
   print(json.dumps({'event':'PUBLIC_CACHE_ACCESS','at_epoch':time.time(),'status':str(code),'size':str(size)},sort_keys=True),flush=True)
 cache=P.FrozenPublicCache(Path(root)/'public-cache',Path(root)/'freeze/public_egress.json',
  ledger_sha256=os.environ['QF_PUBLIC_CACHE_LEDGER_SHA256'],freeze_sha256=os.environ['QF_PUBLIC_FREEZE_SHA256'])
 server=P.Server(('127.0.0.1',8080),cache);server.RequestHandlerClass=LoggedHandler
 print(json.dumps({'state':'CACHE_READY','pid':os.getpid(),'metadata_sha256':cache.sha256},sort_keys=True),flush=True)
 server.serve_forever()


def _inside_local_once(root):
 import time,importlib,http.client,socket
 _inside_local_check(root);root=Path(root);record=Path(os.environ['QF_LOCAL_RUN_RECORD'])
 _need(record.resolve()==record and record.is_relative_to(root/'records/local-runs'),'local_persistent_run_record')
 record.mkdir(mode=0o700,parents=True,exist_ok=False)
 from producer import runtime_context_v1 as R
 import research_item as core
 code=R.loaded_execution(root,core);metadata=R.engine_metadata();paths={}
 version=os.environ.get('QF_LOCAL_INPUT_VERSION','')
 _need(re.fullmatch('[0-9a-f]{64}',version),'local_explicit_frozen_input')
 active=R.local_plan(root,R.S.state_locked(root))if R.native_mode()else None
 h9=active is not None and active.get('native_profile')==NATIVE_H9_PROFILE
 if h9:
  _need(active['native_h9_version']==version,'native_h9_predeclared_input_required')
  R.native_h9_context(root,version)
 else:R.local_context(root,version)  # Read-only checks before registration.
 _local_loop_preflight(root)  # No plan may be registered without the final Loop API.
 if os.environ.get('QF_PREREGISTER_LOCAL')!='1'and not R.native_mode():
  plan=R.local_plan(root,R.S.state_locked(root))
  _need(plan is not None and plan['binding']['input_version']==version,'local_predeclared_input_required')
 for name in('freqtrade','numpy','pandas','psutil'):
  module=importlib.import_module(name);path=Path(module.__file__).resolve();paths[name]=str(path)
  _need(str(path)=='/freqtrade/freqtrade/__init__.py'if name=='freqtrade'else str(path).startswith('/home/ftuser/.local/lib/python3.14/site-packages/'),'local_actual_vendor_module_path')
 preflight={'state':'SOURCE_AND_VENDOR_PREFLIGHT','uid':os.getuid(),'HOME':os.environ.get('HOME'),'executable':sys.executable,
  'prefix':sys.prefix,'sys_path':sys.path,'modules':paths,'metadata':metadata,'source_code':code,'engine_profile':LOCAL_ENGINE,'new_job_reserved_by_preflight':False}
 (record/'preflight.json').write_text(json.dumps(preflight,sort_keys=True,indent=2)+'\n')
 cacheout=record/'cache.stdout';cacheerr=record/'cache.stderr';loopout=record/'loop.stdout';looperr=record/'loop.stderr'
 with cacheout.open('xb')as co,cacheerr.open('xb')as ce,loopout.open('xb')as lo,looperr.open('xb')as le:
  cache=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'--inside-cache','--root',str(root)],stdout=co,stderr=ce,env=dict(os.environ),cwd=root)
  loop=None
  try:
   deadline=time.monotonic()+5
   while True:
    if cache.poll()is not None:raise RuntimeError('local_cache_child_exited')
    if cacheout.stat().st_size>4096:raise RuntimeError('local_cache_ready_bound')
    first=cacheout.read_bytes()
    if b'\n'in first:
     ready=json.loads(first.split(b'\n',1)[0]);_need(ready.get('state')=='CACHE_READY'and ready.get('pid')==cache.pid,'local_cache_ready_identity');break
    if time.monotonic()>deadline:raise TimeoutError('local_cache_ready_timeout')
    time.sleep(.05)
   resolved={row[4][0]for row in socket.getaddrinfo('qf-public-egress',8080,type=socket.SOCK_STREAM)}
   _need(resolved=={'127.0.0.1'},'local_cache_loopback_alias')
   connection=http.client.HTTPConnection('qf-public-egress',8080,timeout=3)
   try:
    connection.request('GET','/https://fapi.binance.com/fapi/v1/exchangeInfo');response=connection.getresponse();body=response.read(8000001)
    _need(response.status==200 and len(body)<=8000000 and hashlib.sha256(body).hexdigest()==os.environ['QF_PUBLIC_METADATA_SHA256'],'local_actual_cache_response')
   finally:connection.close()
   (record/'namespace-cache-preflight.json').write_text(json.dumps({'status':200,'body_bytes':len(body),'body_sha256':hashlib.sha256(body).hexdigest(),
    'alias_ips':sorted(resolved),'network_interfaces':['lo'],'new_job_reserved_by_preflight':False},sort_keys=True,indent=2)+'\n')
   if R.native_mode()and not h9:
    registration=R.preregister_native(root,version)
    _need(registration['state']!='WAIT_NATIVE_NEW_FROZEN_INPUT','native_new_frozen_input_required')
    (record/'native-preregistration.json').write_text(json.dumps(registration,sort_keys=True)+'\n')
   elif os.environ.get('QF_PREREGISTER_LOCAL')=='1':
    registration=R.preregister_native(root,version)if R.native_mode()else R.preregister_local(root,version)
    with(record/'preregistration.json').open('x')as out:json.dump(registration,out,sort_keys=True);out.write('\n')
   argv=[sys.executable,'-B',str(root/'producer/loop.py'),'--root',str(root),'--local-once']
   loop=subprocess.Popen(argv,cwd=root,env=dict(os.environ),stdout=lo,stderr=le)
   print(json.dumps({'state':'LOCAL_STARTER','pid':os.getpid(),'uid':os.getuid(),'cache_pid':cache.pid,'loop_pid':loop.pid,'loop_argv':argv},sort_keys=True),flush=True)
   deadline=time.monotonic()+(2750 if h9 else 1250)
   while loop.poll()is None:
    if cache.poll()is not None or time.monotonic()>deadline or any(p.stat().st_size>16000000 for p in(cacheout,cacheerr,loopout,looperr)):
     loop.terminate();raise RuntimeError('local_child_unknown_preserve_attempt')
    time.sleep(.25)
   return loop.wait()
  finally:
   # The container PID 1 exiting also ends its children. Preserve an unknown
   # attempt; never start another child to compensate for a failed observer.
   if loop is not None and loop.poll()is None:
    loop.terminate()
    try:loop.wait(timeout=3)
    except subprocess.TimeoutExpired:loop.kill();loop.wait()
   cache.terminate()
   try:cache.wait(timeout=3)
   except subprocess.TimeoutExpired:cache.kill();cache.wait()


def native_signer_profile(root,*,forward=None):
 """The existing Host also runs this check without keys or a network."""
 image=os.environ.get('QF_NATIVE_ENGINE_IMAGE',LOCAL_IMAGE)
 _need(image in LOCAL_ENGINES,'native_signer_engine_not_adopted')
 from producer import runtime_context_v1 as R
 R.engine_metadata()
 if image==LOCAL_IMAGE_11:
  import refresh_hub_status
  import supply_core as S
  mount=getattr(refresh_hub_status,'_native_paper_mount',None)
  _need(callable(mount)and mount('2026.11')==Path('/paper-trials/native_frozen_rounds'),
        'native_ft11_publisher_not_adopted')
  if forward is None:forward=S.load(Path(root)/'config/forward_prepare.json',{})
  _need(forward.get('paper_engine')=='2026.11','native_ft11_forward_paper_policy')
  if 'development_paper_shadow' in forward:
   selected=forward.get('development_sample_sha256')
   standalone=set(forward)=={'development_paper_shadow','development_sample_sha256','paper_engine'}
   _need(forward['development_paper_shadow']is True and type(selected)is str
         and re.fullmatch(r'[0-9a-f]{64}',selected)
         and (standalone or 'generated_return_selection' in forward),'native_ft11_development_paper_policy')
   if standalone:return R
  if 'generated_return_selection' in forward:
   from producer.generated_return_probe import STRATEGY_CLASS
   selected=forward['generated_return_selection']
   _need(type(selected)is dict and set(selected)=={'family','paper_root','prereg_path','prereg_sha256'}
         and selected['family']=='GENERATED_PAST_RETURN_1H' and forward.get('strategy_class')==STRATEGY_CLASS
         and type(selected['prereg_sha256']) is str and re.fullmatch(r'[0-9a-f]{64}',selected['prereg_sha256'])
         and all(type(selected[k])is str and Path(selected[k]).is_absolute() for k in ('paper_root','prereg_path'))
         and not {'paper_shadow','paper_shadow_rollover'}.intersection(forward) and forward.get('model_selection')is None,
         'native_ft11_forward_paper_policy')
  else:
   shadow=forward.get('paper_shadow')
   _need(type(shadow)is dict and set(shadow)=={'selection_id'}and type(shadow['selection_id'])is str
         and re.fullmatch(r'[0-9a-f]{64}',shadow['selection_id'])
         and type(forward.get('paper_shadow_rollover',False))is bool,'native_ft11_forward_paper_policy')
 return R


def _inside_native_resident(root,ca_file):
 """One existing Loop owns the RAM signer; no signer server or new queue."""
 import signal,ssl,threading,time,urllib.request,stat
 _inside_local_check(root);root=Path(root)
 R=native_signer_profile(root)
 import supply_core as S
 import contract_v1 as C
 # The already verified separate dependency volume remains immutable. No pip,
 # copied account, Host keyfile or inherited proxy is used by this entry.
 deps=Path('/qf/deps');raw=(deps/'DEPENDENCY_MANIFEST.json').read_bytes()
 _need(hashlib.sha256(raw).hexdigest()=='abc25036deadb82140da0ee0ab067c65026b9e0e676362e48a81e6c996006d0b','native_signing_dependency_manifest')
 entries={row['path']:row for row in json.loads(raw)['files']}
 _need({str(p.relative_to(deps))for p in deps.rglob('*')if p!=deps/'DEPENDENCY_MANIFEST.json'}==set(entries),'native_signing_dependency_set')
 for name,pin in entries.items():
  path=deps/name;info=path.lstat()
  _need(not path.is_symlink()and stat.S_IMODE(info.st_mode)==int(pin['mode'],8),'native_signing_dependency_mode')
  if pin['type']=='file':
   body=path.read_bytes();_need(path.is_file()and len(body)==pin['bytes']and hashlib.sha256(body).hexdigest()==pin['sha256'],'native_signing_dependency_bytes')
  else:_need(pin['type']=='directory'and path.is_dir(),'native_signing_dependency_type')
 sys.path.insert(0,'/qf/deps/site')
 from cryptography.hazmat.primitives import serialization
 from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
 import cryptography
 _need(cryptography.__version__=='50.0.2'and Path(cryptography.__file__).resolve().is_relative_to(deps/'site'),'native_loaded_signing_dependency')
 import research_item as core
 import loop as L
 R.loaded_execution(root,core);_local_loop_preflight(root)
 pem=sys.stdin.buffer.read(8193)
 _need(0<len(pem)<=8192,'native_stdin_key_bound')
 try:signer=serialization.load_pem_private_key(pem,password=None)
 except Exception:raise ValueError('native_stdin_key_decode')from None
 del pem
 handoff=S.load(root/'handoff/HANDOFF.json')
 _need(isinstance(signer,Ed25519PrivateKey)and handoff.get('producer_id')=='research-01'
  and C.public_key_hex(signer.public_key())==handoff.get('public_key'),'native_signer_identity')
 ca=Path(ca_file);_need(ca.is_absolute()and ca.resolve()==ca and ca.is_file()and not ca.is_symlink()
  and ca.stat().st_size<=16384 and S.file_hash(ca)==R.NATIVE_CA_SHA256,'native_CA_pin')
 context=ssl.create_default_context(cafile=str(ca))
 from refresh_hub_status import NoRedirect
 def opener():return urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=context))
 return _run_native_loop(root,signer=signer,opener=opener)


def _inside_native_research(root):
 """Same local research lifecycle without a signer or Hub transport."""
 _inside_local_check(root);root=Path(root)
 from producer import runtime_context_v1 as R
 import research_item as core
 R.loaded_execution(root,core);_local_loop_preflight(root)
 return _run_native_loop(root,research_only=True)


def _run_native_loop(root,*,signer=None,opener=None,research_only=False):
 import signal,threading,time
 import loop as L
 record=root/'records/native-runs'/str(time.time_ns());record.mkdir(parents=True,exist_ok=False)
 stop=threading.Event()
 for sig in(signal.SIGTERM,signal.SIGINT):signal.signal(sig,lambda *_:stop.set())
 with(record/'cache.stdout').open('xb')as out,(record/'cache.stderr').open('xb')as err:
  cache=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'--inside-cache','--root',str(root)],
   cwd=root,env=dict(os.environ),stdin=subprocess.DEVNULL,stdout=out,stderr=err)
  try:
   deadline=time.monotonic()+5
   while True:
    _need(cache.poll()is None,'native_cache_child_exited')
    body=(record/'cache.stdout').read_bytes();_need(len(body)<=4096,'native_cache_ready_bound')
    if b'\n'in body:
     ready=json.loads(body.split(b'\n',1)[0]);_need(ready.get('state')=='CACHE_READY'and ready.get('pid')==cache.pid,'native_cache_ready_identity');break
    if time.monotonic()>deadline:raise TimeoutError('native_cache_ready_timeout')
    time.sleep(.05)
   import socket
   _need({x[4][0]for x in socket.getaddrinfo('qf-public-egress',8080,type=socket.SOCK_STREAM)}=={'127.0.0.1'},'native_cache_loopback_alias')
   def watch_cache():
    while not stop.wait(1):
     if cache.poll()is not None or any((record/n).stat().st_size>16000000 for n in('cache.stdout','cache.stderr')):
      stop.set();return
   watcher=threading.Thread(target=watch_cache,name='qf-existing-cache-observer',daemon=True);watcher.start()
   print(json.dumps({'state':'NATIVE_RESEARCH_ONLY_READY'if research_only else'NATIVE_TEST_NODE_PREFLIGHT_READY','pid':os.getpid(),'cache_pid':cache.pid,
    'mode':'TEST','live':False,'full_feedback_ACK':False,'record':str(record)},sort_keys=True),flush=True)
   L.native_resident(root,signer=signer,opener=opener,python=sys.executable,stop=stop,research_only=research_only)
   watcher.join(timeout=2)
   return 0
  finally:
   stop.set();cache.terminate()
   try:cache.wait(timeout=3)
   except subprocess.TimeoutExpired:cache.kill();cache.wait()


def _host_snapshot(root,manifest,evidence,*,input_version=None):
 """Bounded regular-only ingress. Preserve every selected original byte.

 Only selected source/data and original mutable trees enter the volumes;
 known original lock/latest dotfiles and execution bits are preserved. This
 consumes a sealed, quiesced staging view, never a live producer directory.
 """
 import stat,tarfile,io
 root=Path(root);entries={};total=0
 def add(name):
  nonlocal total
  if name in entries:return
  path=root/name
  _need(path.resolve()==path and not path.is_symlink(),'local_ingress_physical_path')
  info=path.lstat()
  _need(stat.S_ISREG(info.st_mode)and info.st_nlink==1 and 0<=info.st_size<=64000000,'local_ingress_regular_bound')
  parts=Path(name).parts
  oldlock=re.fullmatch(r'items/[1-9][0-9]*/\.research\.lock',name)is not None
  oldlatest=re.fullmatch(r'items/[1-9][0-9]*/stages/(main|cost2x|wf1|wf2)/artifacts/\.last_result\.json',name)is not None
  _need(not any(p.startswith('.')and not(oldlock or oldlatest or p.startswith('.core-')and p.endswith('.lock'))
   or re.search(r'(?i)(private|credential|token|secret|\.pem$|\.key$)',p)for p in parts),'local_ingress_no_secret_path')
  with path.open('rb')as stream:raw=stream.read(64000001)
  after=path.stat()
  _need(len(raw)==info.st_size and (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns)==(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),'local_ingress_changed')
  _need(not oldlock or raw in(b'',b'0'),'local_original_item_lock_shape')
  _need(not oldlatest or len(raw)<=4096,'local_original_latest_bound')
  total+=len(raw);_need(total<=768000000 and len(entries)<10000,'local_ingress_total_bound')
  entries[name]=(raw,'100755'if info.st_mode&0o111 else'100644')
 for name in sorted(manifest['files']):add(name)
 add('NODE_SOURCE_MANIFEST.json')
 add('state/continuation.json');state=json.loads(entries['state/continuation.json'][0])
 pointer=state.get('local_development');version=input_version
 if pointer is not None:
  relative=pointer.get('manifest','')
  _need(type(relative)is str and re.fullmatch(r'freeze/continuing/[0-9a-f]{64}\.json',relative),'local_ingress_frozen_plan')
  add(relative);plan_raw=entries[relative][0]
  _need(hashlib.sha256(plan_raw).hexdigest()==pointer.get('manifest_sha256'),'local_ingress_plan_pin')
  plan=json.loads(plan_raw);bound=plan.get('binding',{}).get('input_version')
  _need(version is None or version==bound,'local_ingress_existing_plan_input');version=bound
 _need(type(version)is str and re.fullmatch('[0-9a-f]{64}',version),'local_ingress_frozen_input')
 add('public-data/public_metadata/exchangeInfo.json');add('public-cache/exchangeInfo.json');add('public-cache/ledger.json')
 for folder in('data/input_versions/'+version,'state','records','items','strategies','freeze'):
  base=root/folder;_need(base.is_dir()and base.resolve()==base,'local_ingress_required_directory')
  for path in sorted(base.rglob('*')):
   name=path.relative_to(root).as_posix()
   if name=='records/local-runs'or name.startswith('records/local-runs/'):continue
   _need(not path.is_symlink(),'local_ingress_no_links')
   if path.is_dir():continue
   _need(path.suffix in('.json','.jsonl','.py','.txt','.stdout','.stderr','.log','.zip','.feather','.pkl','.lock'),'local_ingress_file_type')
   add(name)
 for name,pin in manifest['files'].items():
  raw,mode=entries[name]
  _need(len(raw)==pin['bytes']and hashlib.sha256(raw).hexdigest()==pin['sha256']and mode==pin['mode'],'local_ingress_source_changed')
 inventory={name:{'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'mode':mode}for name,(raw,mode)in entries.items()}
 for kind in('source','data'):
  selected={name:value for name,value in entries.items()if (name.split('/')[0]in('state','records','items','strategies','freeze'))==(kind=='data')}
  dirs={'runtime','runtime/tmp'}|{'runtime/'+n for n in('state','records','items','strategies','freeze')}
  for name in selected:
   parent=Path('runtime')/name
   dirs.update(p.as_posix()for p in parent.parents if p.as_posix()!='.')
  with tarfile.open(evidence/(kind+'.tar'),'w',format=tarfile.USTAR_FORMAT)as archive:
   for name in sorted(dirs,key=lambda x:(x.count('/'),x)):
    info=tarfile.TarInfo(name);info.type=tarfile.DIRTYPE;info.mode=0o700;info.uid=info.gid=1000;archive.addfile(info)
   for name,(raw,mode)in sorted(selected.items()):
    info=tarfile.TarInfo('runtime/'+name);info.size=len(raw);info.mode=0o700 if mode=='100755'else 0o600;info.uid=info.gid=1000;archive.addfile(info,io.BytesIO(raw))
 (evidence/'ingress-inventory.json').write_text(json.dumps(inventory,sort_keys=True,indent=2)+'\n')
 return inventory


def _host_command(evidence,label,args,*,stdin=None,timeout=30):
 import time
 argv=['docker','--context','colima-quant-fabric']+args
 start=time.monotonic_ns()
 with(evidence/(label+'.stdout')).open('xb')as out,(evidence/(label+'.stderr')).open('xb')as err:
  result=subprocess.run(argv,stdin=stdin,stdout=out,stderr=err,timeout=timeout)
 (evidence/(label+'.json')).write_text(json.dumps({'argv':argv,'rc':result.returncode,'elapsed_ns':time.monotonic_ns()-start},sort_keys=True,indent=2)+'\n')
 return result.returncode


def _verify_local_source(repo,commit,tag,manifest,*,source=None):
 _need(repo is not None and commit==manifest['source_commit']and tag==manifest['source_tag'],'local_authenticated_source_required')
 resolved=subprocess.check_output(['git','-C',str(repo),'--no-replace-objects','rev-parse','--verify','refs/tags/'+tag+'^{commit}'],timeout=10).decode().strip()
 _need(resolved==commit,'local_tag_commit_mismatch')
 expected=local_installation_plan(repo,commit,tag,engine_image=manifest['engine_image'],source=source)
 _need(expected['files']==manifest['files']and expected['engine_image']==manifest['engine_image']
  and expected.get('source_git_paths')==manifest.get('source_git_paths')
  and expected['engine_profile']==manifest['engine_profile'],'local_git_manifest_mismatch')


def start_local_once(node,evidence,*,preregister=False,source_repo=None,source_commit=None,source_tag=None,source=None):
 """Explicit one-shot Host adoption; Docker volumes outlive every observer.

 Existing volume/pointer/container means inspect, never overwrite or reseed.
 This interface does not implement daemon adoption or autonomous new plans.
 """
 root=Path(node['root']);evidence=Path(evidence)
 _need(sys.platform=='darwin'and os.getuid()>0,'local_unprivileged_macos_host')
 _need(node.get('schema_version')==2 and type(preregister)is bool and node.get('platform')=='darwin'
  and Path(node.get('python','')).resolve()==Path(sys.executable).resolve(),'local_host_launcher_profile')
 runtime=Path(node['runtime_root'])
 _need(runtime.is_absolute()and '..'not in runtime.parts and (runtime==Path('/qf/runtime')or str(runtime).startswith('/Users/'))
  and ','not in str(runtime)and ':'not in str(runtime),'local_runtime_root_scope')
 _need(root.resolve()==root and ','not in str(root)and ':'not in str(root),'local_host_root')
 _need(evidence.is_absolute()and evidence.resolve()==evidence and evidence.is_relative_to(root/'records/local-runs'),'local_owned_run_record')
 pointer=root/'records/local-runs/HOST_VOLUME_POINTER.json'
 if pointer.exists():raise FileExistsError('local_existing_pointer_inspect_required')
 value=_local_source_contract(root)
 _need(value['engine_image']==LOCAL_IMAGE,'local_once_engine_not_adopted')
 _verify_local_source(source_repo,source_commit,source_tag,value,source=source)
 evidence.mkdir(mode=0o700,parents=True,exist_ok=False)
 identity=hashlib.sha256(str(root).encode()).hexdigest()[:20]
 names={'source':'qf-r55-'+identity+'-source','data':'qf-r55-'+identity+'-data'}
 for kind,name in names.items():
  rc=_host_command(evidence,'prior-'+kind,['volume','inspect',name])
  _need(rc!=0 and b'no such volume'in(evidence/('prior-'+kind+'.stderr')).read_bytes().lower(),'local_existing_or_unknown_volume_inspect')
 _need(_host_command(evidence,'image',['image','inspect',LOCAL_EXECUTION_ID])==0,'local_fixed_image_missing')
 info=json.loads((evidence/'image.stdout').read_bytes())[0]
 _need(info['Id']==LOCAL_EXECUTION_ID and info['Descriptor']['digest']==LOCAL_EXECUTION_ID and info['Architecture']=='arm64'and info['Os']=='linux'
  and info['Config']['User']=='ftuser'and info['Config']['Entrypoint']==['freqtrade'],'local_fixed_image_identity')
 inventory=_host_snapshot(root,value,evidence,input_version=node['input_version'])
 state=json.loads((root/'state/continuation.json').read_bytes())
 _need(preregister or state.get('local_development')is not None,'local_predeclared_input_required')
 configs=[n for n in inventory if re.fullmatch(r'data/input_versions/[0-9a-f]{64}/config.json',n)]
 _need(len(configs)==1 and node.get('data_dir')==str((runtime/configs[0]).parent),'local_node_selected_frozen_input')
 resources=container_resources(node)
 env={'QF_LOCAL_RESEARCH_ONLY':'1','QF_RESEARCH_CONCURRENCY':'1','QF_THIN_ROOT':str(runtime),'QF_THIN_PYTHON':LOCAL_ENGINE['executable'],
  'QF_NATIVE_SOURCE_COMMIT':value['source_commit'],'QF_NATIVE_SOURCE_TAG':value['source_tag'],'QF_NODE_SOURCE_MANIFEST_SHA256':os.environ['QF_NODE_SOURCE_MANIFEST_SHA256'],
  'QF_NATIVE_ENGINE_IMAGE':LOCAL_IMAGE,'QF_PUBLIC_CACHE_DIR':str(runtime/'public-cache'),'QF_THIN_DATA_DIR':str(runtime/'public-data'),
  'QF_CACHE_ONLY_INTERNAL_NETWORK':'1','QF_LOCAL_RUN_RECORD':str(runtime/evidence.relative_to(root)),'HOME':LOCAL_ENGINE['home'],'TMPDIR':str(runtime/'tmp'),
  'QF_LOCAL_INPUT_VERSION':node['input_version'],'QF_PREREGISTER_LOCAL':'1'if preregister else'0',
  'PYTHONDONTWRITEBYTECODE':'1','PYTHONPYCACHEPREFIX':str(runtime/'tmp/fresh-pycache'),'MPLCONFIGDIR':str(runtime/'tmp/mpl')}
 if 'container_resources'in node:env['QF_RESEARCH_RESOURCES']=json.dumps(resources,sort_keys=True,separators=(',',':'))
 for key in('QF_PUBLIC_METADATA_SHA256','QF_PUBLIC_CACHE_LEDGER_SHA256','QF_PUBLIC_FREEZE_SHA256'):
  _need(re.fullmatch(r'[0-9a-f]{64}',os.environ.get(key,''))is not None,'local_public_input_pins');env[key]=os.environ[key]
 # Known preflight errors above do not occupy this namespace. From the first
 # Docker write onward, every unknown outcome requires inspection, not reseed.
 with pointer.open('x')as out:json.dump({'host_root':str(root),'runtime_root':str(runtime),'volumes':names,'source_commit':value['source_commit'],'manifest_sha256':os.environ['QF_NODE_SOURCE_MANIFEST_SHA256'],'evidence':str(evidence),'input_version':node['input_version'],'explicit_preregister':preregister},out,sort_keys=True);out.write('\n');out.flush();os.fsync(out.fileno())
 for kind,name in names.items():
  _need(_host_command(evidence,'create-volume-'+kind,['volume','create','--label','quant-fabric.scope=R55_LOCAL_UNSIGNED',name])==0,'local_volume_create_unknown')
  _need(_host_command(evidence,'init-'+kind,['create','--pull=never','--network','none','--read-only','--mount','type=volume,src='+name+',dst=/init','--entrypoint',LOCAL_ENGINE['executable'],LOCAL_EXECUTION_ID,'-B','-c','pass'])==0,'local_initializer_create_unknown')
  cid=(evidence/('init-'+kind+'.stdout')).read_text().strip();_need(re.fullmatch('[0-9a-f]{64}',cid),'local_init_container_identity')
  with(evidence/(kind+'.tar')).open('rb')as raw:
   _need(_host_command(evidence,'seed-'+kind,['cp','-a','-',cid+':/init'],stdin=raw,timeout=120)==0,'local_seed_unknown_no_retry')
  _need(_host_command(evidence,'remove-initializer-'+kind,['rm',cid])==0,'local_initializer_cleanup_unknown')
 args=['create','--pull=never','--network','none','--add-host','qf-public-egress:127.0.0.1','--read-only','--cap-drop','ALL',
  '--security-opt','no-new-privileges','--pids-limit','128','--memory',str(resources['memory_bytes']),'--cpus',str(resources['nano_cpus']//1_000_000_000)+'.'+str(resources['nano_cpus']%1_000_000_000).zfill(9),'--user','1000:1000','--workdir',str(runtime),
  '--mount','type=volume,src='+names['source']+',dst='+str(runtime)+',volume-subpath=runtime,readonly']
 for folder in('state','records','items','strategies','freeze'):
  args+=['--mount','type=volume,src='+names['data']+',dst='+str(runtime/folder)+',volume-subpath=runtime/'+folder]
 args+=['--tmpfs',str(runtime/'tmp')+':rw,nosuid,nodev,noexec,size=64m,mode=0700,uid=1000,gid=1000']
 for key,val in sorted(env.items()):args+=['--env',key+'='+val]
 args+=['--entrypoint',LOCAL_ENGINE['executable'],LOCAL_EXECUTION_ID,'-B',str(runtime/'producer/node_runtime_v1.py'),'--inside-local-once','--root',str(runtime)]
 _need(_host_command(evidence,'create',args)==0,'local_container_create_unknown')
 cid=(evidence/'create.stdout').read_text().strip();_need(re.fullmatch('[0-9a-f]{64}',cid),'local_container_identity')
 (evidence/'container.id').write_text(cid+'\n')
 _need(_host_command(evidence,'before-start',['inspect',cid])==0,'local_container_inspect_unknown')
 observed=json.loads((evidence/'before-start.stdout').read_bytes())[0];config=observed['HostConfig']
 mounts={m['Destination']:(m['Name'],m['RW'])for m in observed['Mounts']}
 expected={str(runtime):(names['source'],False)}
 expected.update({str(runtime/folder):(names['data'],True)for folder in('state','records','items','strategies','freeze')})
 _need(config['NetworkMode']=='none'and not config['PortBindings']and observed['Image']==LOCAL_EXECUTION_ID and config['ReadonlyRootfs']
  and not config['Privileged']and 'ALL'in config['CapDrop']and observed['Config']['User']=='1000:1000'
  and all(m['Type']=='volume'for m in observed['Mounts'])and mounts==expected,'local_actual_container_boundary')
 declared={m['Target']:(m['Source'],m.get('ReadOnly',False),m.get('VolumeOptions',{}).get('Subpath'))for m in config['Mounts']}
 expected_subpaths={str(runtime):(names['source'],True,'runtime')}
 expected_subpaths.update({str(runtime/f):(names['data'],False,'runtime/'+f)for f in('state','records','items','strategies','freeze')})
 actual_env=dict(v.split('=',1)for v in observed['Config']['Env'])
 expected_env=dict(v.split('=',1)for v in info['Config'].get('Env',[]));expected_env.update(env)
 _need(declared==expected_subpaths and len(config['Mounts'])==6
  and config['SecurityOpt']==['no-new-privileges']and config['PidsLimit']==128
  and config['Memory']==resources['memory_bytes']and config['NanoCpus']==resources['nano_cpus']
  and set(config['Tmpfs'])=={str(runtime/'tmp')}
  and set(config['Tmpfs'][str(runtime/'tmp')].split(','))=={'rw','nosuid','nodev','noexec','size=64m','mode=0700','uid=1000','gid=1000'}
  and observed['Config']['Entrypoint']==[LOCAL_ENGINE['executable']]
  and observed['Config']['Cmd']==['-B',str(runtime/'producer/node_runtime_v1.py'),'--inside-local-once','--root',str(runtime)]
  and observed['Config']['WorkingDir']==str(runtime)and actual_env==expected_env,'local_declared_container_boundary')
 _need(_host_command(evidence,'start',['start',cid])==0,'local_start_unknown_do_not_repeat')
 _need(_host_command(evidence,'wait',['wait',cid],timeout=1300)==0,'local_wait_unknown_do_not_repeat')
 _need(_host_command(evidence,'logs',['logs','--timestamps',cid])==0,'local_logs_unknown')
 _need(_host_command(evidence,'after-exit',['inspect',cid])==0,'local_exit_inspect_unknown')
 observed=json.loads((evidence/'after-exit.stdout').read_bytes())[0]
 _need(observed['State']['Status']=='exited'and not observed['State']['Running'],'local_container_exit_unknown')
 for folder in('state','records','items','strategies','freeze'):
  _need(_host_command(evidence,'readback-'+folder,['cp',cid+':'+str(runtime/folder),'-'],timeout=120)==0,'local_readback_unknown')
 result={'container_id':cid,'container_state':observed['State'],'volumes':names,'engine_profile':LOCAL_ENGINE,
  'initial_inventory_sha256':hashlib.sha256((evidence/'ingress-inventory.json').read_bytes()).hexdigest(),
  'research_success':'READ_ORIGINAL_RESULT_REQUIRED','host_state_not_reseeded':True,'next_action':'INSPECT_PERSISTENT_VOLUME; NEVER_REPEAT_SEED'}
 (evidence/'exit.json').write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
 return observed['State']['ExitCode']


def main():
 if any(x in sys.argv for x in('--inside-local-once','--inside-cache','--inside-worker','--inside-native-resident','--inside-native-research','--inside-native-once')):
  a=argparse.ArgumentParser();a.add_argument('--root',required=True);a.add_argument('--item');g=a.add_mutually_exclusive_group(required=True)
  for name in('--inside-local-once','--inside-cache','--inside-worker','--inside-native-resident','--inside-native-research','--inside-native-once'):g.add_argument(name,action='store_true')
  a.add_argument('--ca-file')
  v=a.parse_args();sys.path[:0]=[v.root,str(Path(v.root)/'producer'),str(Path(v.root)/'runner'),str(Path(v.root)/'tools')]
  if os.environ.get('QF_NATIVE_TEST_RESIDENT')=='1':
   sys.path.extend(['/freqtrade','/home/ftuser/.local/lib/python3.14/site-packages'])
  if v.inside_native_once:
   _need(os.environ.get('QF_NATIVE_TEST_RESIDENT')=='1','native_explicit_mode_required')
   os.environ['QF_NATIVE_TEST_OFFLINE_ONCE']='1'
  _inside_local_check(v.root)
  if v.inside_native_research:
   # The keyless loop and its frozen cache can both use the existing offline network check.
   _need(os.environ.get('QF_NATIVE_TEST_RESIDENT')=='1','native_explicit_research_entry_required')
   return _inside_native_research(v.root)
  if v.inside_native_resident:
   _need(os.environ.get('QF_NATIVE_TEST_RESIDENT')=='1'and os.environ.get('QF_NATIVE_TEST_OFFLINE_ONCE')!='1'
    and bool(v.ca_file),'native_explicit_entry_and_CA_required')
   return _inside_native_resident(v.root,v.ca_file)
  return _inside_cache(v.root)if v.inside_cache else _inside_worker(v.root,v.item)if v.inside_worker else _inside_local_once(v.root)
 a=argparse.ArgumentParser();a.add_argument('--node-config',type=Path,required=True);a.add_argument('--source-root',type=Path);a.add_argument('--source-commit');a.add_argument('--source-layout-map',type=Path);a.add_argument('--check-paths',action='store_true');a.add_argument('--local-source-tag');a.add_argument('--start-local-once',type=Path);a.add_argument('--preregister-local',action='store_true');v=a.parse_args()
 source=None
 if v.source_layout_map is not None:
  _need(v.source_root is not None and v.source_commit is not None,'node_layout_source_required')
  # This host tool comes from the launcher's own checkout, never the input tree.
  tool_root=subprocess.check_output(['git','-C',str(Path(__file__).resolve().parent),'rev-parse','--show-toplevel'],timeout=10).decode().strip()
  sys.path.insert(0,tool_root)
  try:
   from tools.repository_layout import GitSource,load_map
  finally:
   sys.path.pop(0)
  source=GitSource(v.source_root,v.source_commit,load_map(v.source_layout_map))
 node=load_node(v.node_config,require_paths=v.check_paths);out={'node':node,'launch_plan':execution_plan(node),'actual_core_started':False,'actual_node_accepted':False}
 # The local profile consumes its bound I.resolve input, never the legacy
 # Windows/default config path checked by --check-paths.
 if v.start_local_once is not None:return start_local_once(node,v.start_local_once,preregister=v.preregister_local,
  source_repo=v.source_root,source_commit=v.source_commit,source_tag=v.local_source_tag,source=source)
 _need(not v.preregister_local,'local_registration_requires_explicit_host_entry')
 if v.source_root is not None:
  _need(v.source_commit is not None,'node_source_commit_required')
  out['installation_plan']=(local_installation_plan(v.source_root,v.source_commit,v.local_source_tag,source=source)
   if v.local_source_tag else installation_plan(v.source_root,v.source_commit,source=source))
 print(json.dumps(out,sort_keys=True));return 0
if __name__=='__main__':raise SystemExit(main())
