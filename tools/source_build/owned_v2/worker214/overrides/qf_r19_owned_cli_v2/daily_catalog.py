"""Task-scoped closed data only; no global catalog, issuer or transport."""
from copy import deepcopy
from contextvars import ContextVar
import hashlib,json,re,sys
from pathlib import Path
from . import contract
_TASK_CONTEXT=ContextVar('qf_r25_owned_task_page_v1',default=None)

def _schemas():
    return ('r25_task_scoped_owned_leaf_page_v1','r25_owned_worker_daily_execution_contract_v1')
def validate_original_module_data():
    """Literal pins are in qualified code, not mutable module configuration."""
    from . import qualified,native,runner
    for module in(contract,native,runner):qualified.module(module)
    values=(contract.CLOSED_LEAF_BINDINGS,native.INPUT_SPECS,native.OUTPUT_SPECS,runner.RUNTIME_BINDINGS)
    expected=('0fb294bf0a92179909eb336a4b9daead3415217fcdaa16ed2e73a821ff5d1ec4',
        '8a734fc713d6b4af1b12001c78114eac8ad0874bebae5cb65ff040601152b462',
        '385eb9fdcc0c2fc9be1be35cf352431885b50066bf8c1bbbc84a0654cafbc8fb',
        'cda2f02134cdecc71d37dc873028d4775c73cf944aa817f64f74882f58867e79')
    contract.need(tuple(contract.digest(v)for v in values)==expected,
        'ORIGINAL_CLOSED_TEMPLATE_AND_LIMIT_DATA_CHANGED')

def selected_revision(value):
    return type(value)is dict and value.get('schema')==_schemas()[1]

def validate_task_page_data(params):
    from . import native,runner,qualified
    import qf_owned_leaf_economics_v2 as economics
    for module in(native,runner,economics):qualified.module(module)
    page,baseline=economics._daily_page(params)
    candidate=page['daily_identity'];leaf=page['leaf'];task_id=candidate['task_id'];pair=leaf['pair']
    legacy=contract.fixed_binding(pair)
    contract.need(set(leaf)==contract.SOURCE_FIELDS and leaf['schema']==contract.SCHEMA and
        task_id not in {contract.fixed_binding(p)['trial_task_id']for p in contract.PAIRS}and
        contract.digest({k:v for k,v in leaf.items()if k!='sealed_source_sha256'})==
            leaf['sealed_source_sha256'],'WHOLE_NEW_DAILY_TASK_LEAF')
    contract.resource_policy(leaf['resource_policy'])
    contract.need(leaf['resource_policy']==legacy['resource_policy']and
        leaf['actor_policy_ref']==legacy['actor_policy_ref'],'SAME_DAILY_JOB_AND_WRITER_CAPS')
    for key in('original_task_ref','Main_scope_ref','issuer_scope_ref','profile_ref',
        'input_manifest_ref','output_namespace_authorization_ref','actor_policy_ref'):
        contract.source_ref(leaf[key])
    revision=leaf['source_revision']
    contract.need(selected_revision(revision)and set(revision)==set(legacy['source_revision'])|{
        'daily_identity','Main_variant_ref','rendered_derivation_ref','legacy_obligations_ref'}and
        revision['daily_identity']==candidate,'ACYCLIC_EXACT_DAILY_TASK_REVISION')
    for key in('Main_variant_ref','rendered_derivation_ref','legacy_obligations_ref'):
        contract.source_ref(revision[key])
    runtime=deepcopy(page['runtime_binding']);del runtime['params_sha256'];runtime['params']=baseline
    value={k:deepcopy(page[k])for k in('leaf','input_spec','output_spec')}
    value.update(candidate=deepcopy(candidate),runtime_binding=runtime)
    old_runtime,old_input,old_output=runner.RUNTIME_BINDINGS[pair],native.INPUT_SPECS[pair],native.OUTPUT_SPECS[pair]
    runtime=value['runtime_binding']
    contract.need(type(runtime)is dict and set(runtime)==set(old_runtime)and
        runtime['leaf_source_sha256']==leaf['sealed_source_sha256'],'DAILY_RUNTIME_FIELDS')
    params=runtime['params'];old_params=old_runtime['params']
    contract.need(type(params)is dict and set(params)==set(old_params)and
        contract.digest(params)==leaf['original_params_sha256']and
        params.get('research_semantic_sha256')==candidate['semantic_sha256']and
        contract.digest(params.get('research_identity'))==candidate['semantic_sha256'],
        'DAILY_RESEARCH_SEMANTIC_JOIN')
    identity=params.get('research_identity')
    old_identity=old_params['research_identity']
    contract.need(type(identity)is dict and type(identity.get('intervention'))is dict and
        type(identity['intervention'].get('execution_contract'))is dict and
        identity['intervention']['execution_contract']!=old_identity['intervention']['execution_contract']and
        candidate['semantic_sha256']!=old_params['research_semantic_sha256']and
        all(identity.get(k)==old_identity[k]for k in('information_source','cost_model','window')),
        'NEW_COMPUTATIONAL_SEMANTIC_NOT_RENAMED_OLD')
    # A bounded typed parameter family, not general Python/DSL execution.
    # The original trusted template is reconstructed as text; runtime never
    # imports, compiles, executes or AST-parses a new strategy producer.
    old_dsl=old_identity['intervention']['execution_contract']
    new_dsl=identity['intervention']['execution_contract']
    expected_dsl=deepcopy(old_dsl)
    old_features=[f for f in old_dsl['features']if f.get('name')=='ratio_mean']
    new_features=[f for f in new_dsl.get('features',[])if f.get('name')=='ratio_mean']
    contract.need(len(old_features)==len(new_features)==1 and
        len(old_features[0]['transforms'])==len(new_features[0].get('transforms',[]))==1,
        'ONE_ORIGINAL_RATIO_MEAN_TYPED_TRANSFORM')
    transform=new_features[0]['transforms'][0]
    contract.need(type(transform)is dict and
        type(transform.get('window'))is int and type(transform.get('min_periods'))is int and
        2<=transform['min_periods']<=transform['window']<=4096,
        'BOUNDED_TYPED_ROLLING_WINDOW')
    target=next(f for f in expected_dsl['features']if f['name']=='ratio_mean')['transforms'][0]
    target.update(window=transform['window'],min_periods=transform['min_periods'])
    contract.need(expected_dsl==new_dsl,'ORIGINAL_DSL_ONLY_TYPED_WINDOW_CHANGE')
    old_literal=json.dumps(old_dsl,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False)
    new_literal=json.dumps(new_dsl,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False)
    old_class=old_params['strategy'];new_class=params.get('strategy')
    contract.need(new_class=='QFDevelopment'+candidate['semantic_sha256'][:24],
        'SEMANTIC_DERIVED_STRATEGY_CLASS')
    expected_source=old_params['strategy_file_content']
    anchors=('class '+old_class+'(IStrategy):',
        '    DSL_CONTRACT = json.loads('+repr(old_literal)+')\n')
    contract.need(all(expected_source.count(a)==1 for a in anchors),
        'EXACT_ORIGINAL_CLOSED_TEMPLATE_ANCHORS')
    expected_source=expected_source.replace(anchors[0],'class '+new_class+'(IStrategy):',1)
    expected_source=expected_source.replace(anchors[1],
        '    DSL_CONTRACT = json.loads('+repr(new_literal)+')\n',1)
    contract.need(params.get('strategy_file_content')==expected_source,
        'NO_CODE_CHANGE_OUTSIDE_CLOSED_TYPED_TEMPLATE')
    for key in('freqtrade_version','pair','pairs','timeframe','timerange','initial_balance',
        'fee','slippage_assumption','stress_slippage_assumption','cost_model','cost_model_version',
        'leverage','stake_amount','stake_currency','market_type','trading_mode','margin_mode',
        'exchange','data_fingerprint','data_pairs','data_requirements','fixed_D_input_source',
        'live_forbidden','dry_run_forbidden','research_only',
        'external_fetch_forbidden','auto_download_missing_data'):
        contract.need(params.get(key)==old_params.get(key),'FROZEN_DAILY_DATA_COST_ENGINE_'+key.upper())
    metadata=params.get('deterministic_validator_metadata')
    old_metadata=old_params['deterministic_validator_metadata']
    contract.need(type(metadata)is dict and set(metadata)==set(old_metadata)and
        all(metadata[k]==old_metadata[k]for k in old_metadata if k not in
            ('candidate_id','strategy_contract_sha256','execution_contract_sha256'))and
        metadata['candidate_id']==candidate['candidate_id']and
        metadata['strategy_contract_sha256']==params.get('strategy_contract_sha256')and
        metadata['execution_contract_sha256']==contract.digest({k:v for k,v in metadata.items()
            if k!='execution_contract_sha256'})==params.get('execution_contract_sha256'),
        'SAME_METADATA_BUNDLE_NEW_TYPED_EXECUTION_CONTRACT')
    contract.need(params.get('freqtrade_version')=='2026.9'and
        all(runtime[k]==old_runtime[k]for k in('layout','base_environment','original_runtime_binding')),
        'NO_NEW_COMMAND_ENVIRONMENT_OR_ENGINE')
    inp=value['input_spec'];out=value['output_spec']
    for spec,key in((inp,'input_manifest'),(out,'output_namespace_authorization')):
        contract.need(type(spec)is dict and spec.get('source_ref')==leaf[key+'_ref']and
            spec.get('leaf_source_sha256')==leaf['sealed_source_sha256']and
            spec.get('sealed_source_sha256')==contract.digest({k:v for k,v in spec.items()
                if k!='sealed_source_sha256'}),'WHOLE_DAILY_'+key.upper())
    contract.need(inp.get('files')==old_input['files']and
        all(inp.get('coverage',{}).get(k)==old_input['coverage'][k]for k in
            ('pair','timeframe','timerange','warmup_candles'))and
        inp.get('coverage',{}).get('cost_source_sha256')==leaf['original_params_sha256'],
        'SAME_FROZEN_D_INPUT_IDENTITIES')
    contract.need(out.get('namespace_base')==old_output['namespace_base']and
        out.get('Main_scope_ref')==leaf['Main_scope_ref']and
        set(out.get('roles',{}))==set(old_output['roles'])and
        len(out.get('allowed_relative_files',[]))<=leaf['resource_policy']['max_created_files'],
        'NO_NEW_OUTPUT_ROLE_OR_NAMESPACE_ROOT')
    for role in('config','capsule','evidence','result','metadata'):
        contract.need(out['roles'][role]==old_output['roles'][role],'UNCHANGED_OUTPUT_ROLE_'+role.upper())
    # Strategy source must be a signed-build product in the existing support path.
    strategy=out['roles']['strategy'];preparation=runtime.get('preparation')
    contract.need(type(strategy)is dict and strategy.get('kind')=='static'and
        re.fullmatch(r'strategies\\QFDevelopment[0-9a-f]{24}\.py',strategy.get('relative',''))and
        type(strategy.get('max_bytes'))is int and 0<strategy['max_bytes']<=131072 and
        type(strategy.get('allocated_reservation_bytes'))is int and
        strategy['max_bytes']<=strategy['allocated_reservation_bytes']<=131072 and
        type(preparation)is dict and set(preparation)==set(old_runtime['preparation'])and
        preparation['directories']==old_runtime['preparation']['directories'],
        'CLOSED_SIGNED_STRATEGY_BUILD_PRODUCT')
    for item in preparation['static_source_files']:
        contract.source_ref(item['source_ref'])
        contract.need(set(item)=={'relative','source_ref'}and
            item['relative']in(strategy['relative'],'metadata.json')and
            re.fullmatch(r'support/(?:bnb|btc|eth)/(?:QFDevelopment[0-9a-f]{24}\.py|metadata\.json)',
                item['source_ref']['path']),'NO_ARBITRARY_STATIC_SOURCE_PATH')
    contract.need(len(preparation['static_source_files'])==2,'EXACT_TWO_STATIC_BUILD_FILES')
    static={item['relative']:item['source_ref']for item in preparation['static_source_files']}
    contract.need(set(static)=={strategy['relative'],'metadata.json'}and
        static['metadata.json']==next(item['source_ref']for item in
            old_runtime['preparation']['static_source_files']if item['relative']=='metadata.json'),
        'EXACT_STRATEGY_AND_FROZEN_METADATA')
    strategy_ref=static[strategy['relative']]
    contract.need(type(params.get('strategy_file_content'))is str and
        hashlib.sha256(params['strategy_file_content'].encode()).hexdigest()==
            params.get('strategy_file_sha256')==strategy_ref['sha256']and
        len(params['strategy_file_content'].encode())==strategy_ref['bytes']==strategy['max_bytes']and
        strategy_ref['sha256']!=old_params['strategy_file_sha256']and
        strategy['relative']=='strategies\\'+params.get('strategy','')+'.py',
        'ACTUAL_NEW_STRATEGY_SOURCE_WHOLE_PIN')
    old_strategy=old_output['roles']['strategy']['relative']
    contract.need(set(out['allowed_relative_files'])==
        (set(old_output['allowed_relative_files'])-{old_strategy})|{strategy['relative']}and
        len(out['allowed_relative_files'])==len(set(out['allowed_relative_files'])),
        'EXACT_CLOSED_OUTPUT_FILE_SET')
    expected_writes=deepcopy(old_output['parent_write_bindings'])
    del expected_writes[old_strategy]
    expected_writes[strategy['relative']]={'bytes':strategy_ref['bytes'],
        'sha256':strategy_ref['sha256'],
        'allocated_reservation_bytes':strategy['allocated_reservation_bytes']}
    contract.need(out.get('parent_write_bindings')==expected_writes,
        'EXACT_FROZEN_INPUT_METADATA_AND_NEW_STRATEGY_WRITES')
    return value

def _current_task_value(context):
    from qf_active_state_results import read_state
    worker,task_id,claim_id,generation,lease,whole=context
    task=json.loads(whole)
    actual=read_state(worker);claim=worker._claim_context_for_task(task_id)
    contract.need(actual.get('phase')in('CLAIMED','RUNNING','RUNNING_CHECKPOINT')and
        actual.get('task',{}).get('params')==task['params']and
        worker.node_id=='local-01'and worker._runtime_instance_id==generation and
        all(claim.get(k)==task.get(k)for k in('task_id','claim_id','worker_generation','lease_token'))and
        (task_id,claim_id,generation,lease)==tuple(task[k]for k in
            ('task_id','claim_id','worker_generation','lease_token')),
        'SAME_ACTUAL_ORIGINAL_TASK_CONTEXT')
    return task

def enter_task(worker,task):
    from . import qualified
    qualified.module(sys.modules[__name__]);actual=sys.modules[type(worker).__module__]
    qualified.module(actual)
    if not selected_revision((task.get('params')or{}).get('source_revision')):return None
    contract.need(type(worker)is vars(actual).get('LocalWorker')and
        type(task)is dict and task.get('task_type')=='freqtrade_min_backtest'and
        task.get('target_node')=='local-01'and _TASK_CONTEXT.get()is None,
        'ONE_ORIGINAL_RESEARCH_TASK_CONTEXT')
    value=(worker,task['task_id'],task['claim_id'],task['worker_generation'],
        task['lease_token'],contract.encoded(task))
    _current_task_value(value)
    validate_original_module_data();page=validate_task_page_data(task['params'])
    contract.need(page['leaf']['trial_task_id']==task['task_id'],
        'TASK_CONTEXT_PAGE_FOR_SAME_TASK')
    return _TASK_CONTEXT.set(value)

def exit_task(token):
    if token is not None:
        contract.need(token.var is _TASK_CONTEXT,'TASK_CONTEXT_VARIABLE_CHANGED')
        _TASK_CONTEXT.reset(token)

def entry(task_id,pair):
    from . import qualified
    qualified.module(sys.modules[__name__]);validate_original_module_data()
    context=_TASK_CONTEXT.get()
    contract.need(type(context)is tuple and len(context)==6 and context[1]==task_id,
        'NO_DAILY_BINDING_OUTSIDE_CURRENT_TASK')
    task=_current_task_value(context);value=validate_task_page_data(task['params'])
    contract.need(value['leaf']['pair']==pair and value['leaf']['trial_task_id']==task_id,
        'NO_CROSS_TASK_OR_PAIR_PAGE')
    return value

def economic_by_reference(ref):
    from . import qualified
    import qf_owned_leaf_economics_v2 as economics
    qualified.module(sys.modules[__name__]);qualified.module(economics)
    context=_TASK_CONTEXT.get()
    contract.need(type(context)is tuple and len(context)==6,
        'NO_DAILY_ECONOMIC_REFERENCE_OUTSIDE_CURRENT_TASK')
    task=_current_task_value(context);value=economics.preset(task['params'])
    contract.need(value['task_ref']==ref,'ONLY_THIS_TASK_ECONOMIC_SOURCE_REFERENCE')
    return deepcopy(value)


def static_source_bytes(leaf,ref):
    """Only this leaf's exact built strategy or original metadata; no path IO."""
    value=entry(leaf['trial_task_id'],leaf['pair'])
    contract.need(value['leaf']==leaf,'SAME_CURRENT_DAILY_LEAF')
    rows=value['runtime_binding']['preparation']['static_source_files']
    matches=[r for r in rows if r['source_ref']==ref]
    contract.need(len(matches)==1,'EXACT_DECLARED_DAILY_STATIC_SOURCE')
    if matches[0]['relative']=='metadata.json':
        from . import qualified
        return qualified._read(Path(__file__).absolute().parent/ref['path'],
            ref['bytes'],ref['sha256'])
    raw=value['runtime_binding']['params']['strategy_file_content'].encode()
    contract.need(len(raw)==ref['bytes'] and hashlib.sha256(raw).hexdigest()==ref['sha256'],
        'WHOLE_CLOSED_TEMPLATE_STRATEGY_DATA')
    return raw

def binding(task_id,pair):
    return entry(task_id,pair)['leaf']

def spec(leaf,key):
    name={'input_manifest':'input_spec','output_namespace_authorization':'output_spec'}.get(key)
    contract.need(name is not None,'CLOSED_DAILY_SPEC_ROLE')
    value=entry(leaf['trial_task_id'],leaf['pair'])
    contract.need(value['leaf']==leaf,'DAILY_SPEC_LEAF_IDENTITY')
    return value[name]

def runtime_binding(leaf):
    value=entry(leaf['trial_task_id'],leaf['pair'])
    contract.need(value['leaf']==leaf,'DAILY_RUNTIME_LEAF_IDENTITY')
    return value['runtime_binding']