"""Explicit qualified factory: original API plus exact frozen-R4 actor gate.

This Source is not deployed. Main must qualify its new immutable RUN closure.
The original declared-pin function remains byte-for-byte and handles generic
tasks. Only a whole-source-qualified R4 task gets an ephemeral actor-pin view;
canonical/task/reply params and every economic/data/cost field remain unchanged.
This does not repair the separate Worker rejection of controller-only metadata.
"""
import ast,importlib,json,re,sys,types
from pathlib import Path
from qf_typed_engine_r1.source import need,read_source,nested
from qf_typed_migration_r2 import loaded,native_source
import qf_current_eligible_p_r8 as producer
import ft9_original_qf_ft9_exact_r4_adapter_r2 as exact
import research_program_controller as controller

BASE_API=Path('/opt/quant-fabric/06_services/cloud-hub-api/main.py')
BASE_SHA='f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'
ROOT=Path('/opt/quant-fabric')
FROZEN_PATH='11_packages/research_programs/ft9-first-real-research-20261018-r1/registration-r4-complete-data/trial.task.json'
FROZEN_SHA='ab12118623f3678742431b0539f21864003368976e86993f9352b0afcf265b9a'
FROZEN_BYTES=34467
CONTROLLER_SHA='0c207cf2af1ebd83984863c6ac12077424e5f5c8d505a00aab38b31b5d0617c4'
ACTOR = {'schema': 'qf_actor_transport_binding_v1', 'worker_version': '1.1.23.211', 'source_hash': 'e950f133ae4a4280f9312b2432ed025a52d02049eac6bfc0bf7a2e03791b8204', 'package_hash': '9ee7fa0322b870542cbdb345de749e283e0834200ccc818ed13b323e421dad86', 'manifest_identity_hash': '89ab1d1d980b76cc208fbd6d0f63af29c5a06aa9a9e182841e26c5b783c42a6f'}
OBSERVATIONAL_KEYS=frozenset(('pre_emit_gate','research_identity_v7','mechanism_lineage_id',
 'artifact_instance_id','experiment_id','validation_window_id','evidence_instance_id'))


def _controller_source():
    # The original controller has source-declared root=ROOT defaults. The
    # generic literal-only checker deliberately does not accept ast.Name.
    # Match that one fixed name here, without relaxing its general grammar.
    path=loaded.INDEX_PATH.parent/'runtime/research_program_controller.py'
    need(type(controller) is types.ModuleType and controller.__file__==str(path)
         and type(controller.ROOT) is type(ROOT) and controller.ROOT==ROOT,
         'exact_R4_controller_physical_ROOT_changed')
    raw=read_source(path,CONTROLLER_SHA);tree=ast.parse(raw)
    code=compile(raw,str(path),'exec',dont_inherit=True)
    native_source.constants(controller,tree)
    declarations={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
    needed=set();pending=['load','resolve','file_sha','validate_program','digest','build_task']
    while pending:
        name=pending.pop()
        if name in needed:
            continue
        needed.add(name)
        for call in ast.walk(declarations[name]):
            if isinstance(call,ast.Call) and isinstance(call.func,ast.Name) and call.func.id in declarations:
                pending.append(call.func.id)
    need(needed=={'build_task','digest','file_sha','load','resolve','timestamp',
                  'validate_program','validate_program_contract'},'exact_R4_controller_dependency_closure_changed')
    # Unused writers/contextmanager admission guards are never constructed or
    # invoked by this source-qualified read-only builder closure.
    for name in sorted(needed):
        node=declarations[name]
        value=vars(controller).get(node.name)
        need(type(value) is types.FunctionType and value.__globals__ is vars(controller)
             and value.__code__==nested(code,node.name) and not value.__closure__
             and not hasattr(value,'__wrapped__') and not node.decorator_list,
             'exact_R4_controller_function_changed')
        actual=value.__defaults__ or ();declared=node.args.defaults
        need(len(actual)==len(declared),'exact_R4_controller_defaults_changed')
        for item,declaration in zip(actual,declared):
            if isinstance(declaration,ast.Name):
                need(declaration.id=='ROOT' and item is controller.ROOT and item==ROOT,
                     'exact_R4_controller_ROOT_default_changed')
            else:
                need(native_source.default_matches(item,declaration,controller,code),
                     'exact_R4_controller_literal_default_changed')
        expected={arg.arg:d for arg,d in zip(node.args.kwonlyargs,node.args.kw_defaults) if d is not None}
        actual=value.__kwdefaults__ or {}
        need(set(actual)==set(expected),'exact_R4_controller_kwdefaults_changed')
        for key,declaration in expected.items():
            need(native_source.default_matches(actual[key],declaration,controller,code),
                 'exact_R4_controller_kwdefault_changed')
    return controller


def _original_function(api,value):
    raw=producer.read_API_source(BASE_API)
    compiled=compile(raw,str(BASE_API),'exec',dont_inherit=True)
    tree=ast.parse(raw)
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='task_declared_runtime_pin_blockers')
    loaded.function(value,nested(compiled,node.name),node,api,compiled)
    for name in ('stat_key','load_latest_node_state_file','normalize_worker_version','parse_iso'):
        producer.api_function(api,raw,name)
    need(api.PROJECT_ROOT==ROOT and api.LATEST_NODE_STATE==ROOT/'14_ledgers/latest_node_state.json'
         and api.NODES_LEDGER==ROOT/'14_ledgers/nodes.jsonl'
         and api.HEARTBEATS_LEDGER==ROOT/'14_ledgers/heartbeats.jsonl',
         'exact_R4_original_canonical_paths_changed')
    return value


def _qualified_r4(task,node_id):
    loaded.module(exact);_controller_source()
    params=task.get('params') if type(task)is dict else None
    revision=params.get('source_revision') if type(params)is dict else None
    if type(revision)is dict and revision.get('schema')=='r19_owned_worker_leaf_execution_contract_v2':
        import research_deterministic_grant as issuer
        import qf_owned_leaf_resource_v2 as owned
        loaded.module(issuer);loaded.module(owned)
        need(node_id=='local-01' and task.get('target_node')=='local-01' and
            task.get('task_type')=='freqtrade_min_backtest' and
            task.get('source_metric')=='governed_research_program','owned_v2_original_governed_receiver')
        registry=controller.load(ROOT/'09_configs/research_programs_v1.json')
        policy=issuer.obj(ROOT,params['deterministic_grant'])
        issuer.verify_policy(ROOT,policy,registry)
        issuer.validate_policy(policy,controller.datetime.now(controller.timezone.utc))
        binding=owned.resolve(ROOT,policy,issuer)
        need(type(binding)is dict and binding['task_id']==task.get('task_id'),'owned_v2_signed_catalog_task')
        refs=[r for r in registry['programs']if r.get('enabled')]
        need(len(refs)==1,'owned_v2_registered_program_ambiguous')
        program=issuer.obj(ROOT,{k:refs[0][k]for k in ('path','sha256')})
        controller.validate_program(program,controller.datetime.now(controller.timezone.utc))
        need(program['program_id']==params.get('research_program_id'),'owned_v2_registered_program_identity')
        trials=[t for t in program['trials']if t['trial_id']==params.get('research_program_trial_id')]
        need(len(trials)==1,'owned_v2_registered_trial')
        trial=trials[0]
        expected=controller.build_task(program,{'status':'READY','trial':trial,
            'research_semantic_sha256':controller.digest(trial['research_identity'])},ROOT)
        need(set(params)-set(expected['params'])<=OBSERVATIONAL_KEYS,'owned_v2_unregistered_parameter')
        need(all(exact.encoded(params.get(k))==exact.encoded(v)for k,v in expected['params'].items()) and
            all(type(task.get(k))is type(v)and task[k]==v for k,v in expected.items()if k!='params'),
            'owned_v2_original_builder_identity')
        control=exact.validate(params);actor=exact.actor_transport(control['actor_transport_binding'])
        need(actor.get('schema')=='qf_actor_transport_binding_v2_owned_leaf' and
            params.get('require_worker_version')==actor['worker_version'] and
            params.get('require_cashflow_worker_identity')=={'version':actor['worker_version'],
                'source_hash':actor['source_hash'],'package_hash':actor['package_hash'],
                'manifest_identity_hash':actor['manifest_identity_hash']},'owned_v2_canonical_declared_actor')
        return actor
    need(type(task) is dict and node_id=='local-01' and task.get('target_node')=='local-01'
         and task.get('task_type')=='freqtrade_min_backtest','exact_R4_task_receiver')
    raw=read_source(ROOT/FROZEN_PATH,FROZEN_SHA)
    need(len(raw)==FROZEN_BYTES,'exact_R4_whole_original_bytes')
    original=json.loads(raw)
    need(original.get('task_type')=='freqtrade_min_backtest' and original.get('target_node')=='local-01',
         'exact_R4_original_task_source')
    for key,value in original.items():
        if key!='params':
            need(type(task.get(key)) is type(value) and task[key]==value,'exact_R4_frozen_envelope_changed')
    params=task.get('params')
    need(type(params) is dict and task.get('source_metric')=='governed_research_program',
         'exact_R4_governed_original_program_required')
    control=params.get(exact.CONTROL_KEY)
    need(type(control) is dict,'exact_R4_typed_control_required')
    ref=control.get('original_task_ref')
    need(type(ref) is dict and set(ref)=={'path','bytes','sha256'}
         and ref.get('path') in (FROZEN_PATH,str(ROOT/FROZEN_PATH))
         and ref.get('bytes')==FROZEN_BYTES and ref.get('sha256')==FROZEN_SHA,
         'exact_R4_fixed_original_task_reference')
    registry=controller.load(ROOT/'09_configs/research_programs_v1.json')
    refs=[r for r in registry['programs'] if r.get('enabled')]
    need(len(refs)==1,'exact_R4_registered_program_ambiguous')
    path=controller.resolve(refs[0]['path'],ROOT)
    need(controller.file_sha(path)==refs[0]['sha256'],'exact_R4_registered_program_source')
    program=controller.validate_program(controller.load(path),controller.datetime.now(controller.timezone.utc))
    need(program['program_id']==original['params']['research_program_id']==params.get('research_program_id'),
         'exact_R4_registered_program_identity')
    trials=[t for t in program['trials'] if t['trial_id']==original['params']['research_program_trial_id']]
    need(len(trials)==1,'exact_R4_registered_trial_identity')
    trial=trials[0]
    # Use the original builder, with its exact whole-hash trial/template input,
    # without program_runtime, issue/reserve/claim or outcome consumption.
    expected=controller.build_task(program,{'status':'READY','trial':trial,
        'research_semantic_sha256':controller.digest(trial['research_identity'])},ROOT)
    expected_params=expected['params']
    need(set(params)-set(expected_params)<=OBSERVATIONAL_KEYS,'exact_R4_unregistered_parameter')
    for key,value in expected.items():
        if key=='params':
            for name,v in value.items():
                need(name in params and exact.encoded(params[name])==exact.encoded(v),
                     'exact_R4_registered_parameter_changed')
        else:
            need(type(task.get(key)) is type(value) and task[key]==value,'exact_R4_registered_envelope_changed')
    need(exact.encoded(original['params'])==exact.encoded(exact.BASELINE),
         'exact_R4_original_BASELINE_source')
    # These controller metadata fields remain in the canonical and wire task.
    # Only this qualification view removes keys the frozen helper cannot parse.
    projection={k:v for k,v in params.items() if k in exact.BASELINE or k in exact.CONTROL_EXTRAS}
    qualified=exact.validate(projection)
    need(qualified['actor_transport_binding']==ACTOR,'exact_R4_qualified_actor198_identity')
    return qualified['actor_transport_binding']


class _ExactR4DeclaredRuntimeGate:
    def __init__(self,api,original):
        self.api=api
        self.original=_original_function(api,original)

    def __call__(self,task,node_id,worker_generation):
        loaded.instance(self,sys.modules[__name__],'_ExactR4DeclaredRuntimeGate')
        producer.prove_api(self.api)
        need(type(self.api) is types.ModuleType and vars(self.api).get('__file__')==str(BASE_API)
             and vars(self.api).get('task_declared_runtime_pin_blockers') is self,
             'exact_R4_declared_gate_binding_changed')
        original=_original_function(self.api,self.original)
        params=task.get('params') if type(task) is dict else None
        if type(params) is not dict or exact.CONTROL_KEY not in params:
            return original(task,node_id,worker_generation)
        try:
            actor=_qualified_r4(task,node_id)
        except (ValueError,OSError,KeyError,TypeError,AttributeError):
            return ['task_exact_R4_declared_runtime_qualification_failed']
        # The original function performs freshness, authoritative snapshot,
        # conflict, caller-generation and every exact actual tuple comparison.
        # No literal []/ALLOW or task/ledger mutation substitutes for that gate.
        view=dict(task);view['params']=dict(params)
        view['params']['require_cashflow_worker_identity']={'version':actor['worker_version'],
            'package_hash':actor['package_hash'],'source_hash':actor['source_hash'],
            'manifest_identity_hash':actor['manifest_identity_hash']}
        return original(view,node_id,worker_generation)


def create_app():
    loaded.module(sys.modules[__name__]);loaded.module(producer);loaded.module(exact);_controller_source()
    need(producer.API_SHA==BASE_SHA and producer.API_SOURCE_PATH==str(BASE_API),
         'eligible_API_factory_original_source_binding_changed')
    producer.read_API_source(BASE_API)
    api=importlib.import_module('main')
    need(vars(api).get('__file__')==str(BASE_API),'eligible_API_factory_wrong_original_module')
    producer.prove_api(api)
    original=producer.api_function(api,producer.read_API_source(BASE_API),'task_declared_runtime_pin_blockers')
    gate=_ExactR4DeclaredRuntimeGate(api,original)
    api.task_declared_runtime_pin_blockers=gate
    receipt=producer.register_route(api)
    need(receipt.get('path')==producer.PATH and receipt.get('existing_routes_replaced') is False,
         'eligible_API_factory_route_changed')
    api.app.state.typed_current_dispatch_source_receipt=receipt
    producer.prove_api(api);loaded.instance(gate,sys.modules[__name__],'_ExactR4DeclaredRuntimeGate')
    loaded.module(sys.modules[__name__]);loaded.module(producer)
    return api.app
