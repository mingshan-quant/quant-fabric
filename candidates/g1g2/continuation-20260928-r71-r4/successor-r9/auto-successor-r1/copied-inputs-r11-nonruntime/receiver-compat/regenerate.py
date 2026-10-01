"""Local-only acyclic receiver regeneration. Returns bytes/patch; never deploys."""
import argparse
import ast
import builtins
import copy
import hashlib
import json
from pathlib import Path
import re
import types

HERE = Path(__file__).resolve().parent
HUB = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
PLACEHOLDER = '__SIGNED_MIGRATION_MANIFEST_SHA256__'
AUTHORITY_PINS = {
    'active_root_contract.py':'d6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68',
    'canonical_delivery_registry.py':'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff'}
ADDED = {'research_consumer_bootstrap.py','research_supply_migration.py',
         'research_proposal_abstention.py','research_proposal_rejection.py'}
ARTIFACTS = ('receiver_identity21.py','prepare_native_intake21.py','handoff21.py',
             'qualification_adapter21.py','receiver_runner21.py','intake-release21.json',
             'receiver-engineering21.json','receiver-config21.template.json')
RESUME_REASON = 'REGISTERED_SAME_POLICY_RESUME_NOT_NEW_AUTHORITY'
CURRENT_POLICY = '11_packages/research_supply/economic-loop-c01-finite-governed-successor-09/policy.json'
CONFIG_REPLACED = {'intake_helper','release','qualification_adapter','runner',
                   'engineering_manifest','engineering_reuse','pinned_inputs','eligible_predecessors'}

def require(ok, reason):
    if not ok:
        raise ValueError('receiver_regenerate:' + reason)

def sha(value):
    return hashlib.sha256(value).hexdigest()

def encoded(value):
    return (json.dumps(value,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+'\n').encode()

def source_bytes(text):
    return (text.rstrip('\n')+'\n').encode()

def policy_ref(value):
    require(isinstance(value,dict) and set(value)=={'path','sha256'}
            and isinstance(value['path'],str) and isinstance(value['sha256'],str)
            and re.fullmatch('[0-9a-f]{64}',value['sha256']), 'policy_reference')
    path=Path(value['path'])
    require(not path.is_absolute() and '..' not in path.parts
            and str(path)==value['path'] and path.parts[:2]==('11_packages','research_supply')
            and len(path.parts)==4 and path.name=='policy.json', 'policy_reference')
    return copy.deepcopy(value)

def eligible_resume(before,policy):
    require(isinstance(before,list),'eligible_predecessors_shape')
    refs=[policy_ref(value) for value in before]
    require(len({ref['path'] for ref in refs})==len(refs),'ambiguous_eligible_predecessors')
    require(all(ref['path']!=policy['path'] or ref==policy for ref in refs),
            'conflicting_current_policy')
    return refs if policy in refs else refs+[copy.deepcopy(policy)]

def preserved_config(config):
    return {key:value for key,value in config.items() if key not in CONFIG_REPLACED}

def resume_semantics(original,config_raw,scope):
    policy=policy_ref(scope['policy'])
    require(policy['path']==CURRENT_POLICY,'registered_current09_only')
    before=original['eligible_predecessors']
    after=eligible_resume(before,policy)
    return dict(schema_version='receiver_same_policy_resume_v1',reason=RESUME_REASON,
        policy=policy,eligible_predecessors_before=copy.deepcopy(before),eligible_predecessors_after=after,
        config_before_sha256=sha(config_raw),preserved_config_sha256=sha(encoded(preserved_config(original))),
        pinned_inputs_before=copy.deepcopy(original['pinned_inputs']),
        engineering_reuse=copy.deepcopy(original['engineering_manifest']),
        prerequisite='MAIN_ORIGINAL_F_VALIDATE_PLAN_AND_CURRENT09_AUTHENTICATION',
        allocation_authority_changed=False,event_history_changed=False,consumed_claims_changed=False)

def validate_resume(config,semantic,scope,artifacts):
    require(set(semantic)=={'schema_version','reason','policy','eligible_predecessors_before',
        'eligible_predecessors_after','config_before_sha256','preserved_config_sha256',
        'pinned_inputs_before','engineering_reuse','prerequisite','allocation_authority_changed',
        'event_history_changed','consumed_claims_changed'},'resume_semantic_fields')
    policy=policy_ref(scope['policy'])
    require(policy['path']==CURRENT_POLICY and semantic['policy']==policy
        and semantic['schema_version']=='receiver_same_policy_resume_v1' and semantic['reason']==RESUME_REASON
        and semantic['prerequisite']=='MAIN_ORIGINAL_F_VALIDATE_PLAN_AND_CURRENT09_AUTHENTICATION'
        and semantic['allocation_authority_changed'] is False and semantic['event_history_changed'] is False
        and semantic['consumed_claims_changed'] is False,'same_policy_resume_only')
    after=eligible_resume(semantic['eligible_predecessors_before'],policy)
    require(semantic['eligible_predecessors_after']==after and config['eligible_predecessors']==after
        and sha(encoded(preserved_config(config)))==semantic['preserved_config_sha256']
        and config['engineering_reuse']==semantic['engineering_reuse'],'preserved_receiver_config')
    require(isinstance(semantic['pinned_inputs_before'],list),'original_pinned_inputs')
    require(all(isinstance(semantic[key],str) and re.fullmatch('[0-9a-f]{64}',semantic[key])
                for key in ('config_before_sha256','preserved_config_sha256')),'config_semantic_hashes')
    for key,name in (('intake_helper','prepare_native_intake21.py'),('release','intake-release21.json'),
                     ('qualification_adapter','qualification_adapter21.py'),('runner','receiver_runner21.py')):
        require(config[key]==artifacts[name],'exact_mechanical_config_reference')
    pins=copy.deepcopy(semantic['pinned_inputs_before'])
    for name in ('receiver_identity21.py','prepare_native_intake21.py','handoff21.py',
                 'qualification_adapter21.py','receiver_runner21.py','receiver-engineering21.json','intake-release21.json'):
        if artifacts[name] not in pins:
            pins.append(artifacts[name])
    # The original pin prefix is retained; only the signed mechanical refs follow.
    return pins

def raw(path, pin=None, limit=8388608):
    path = Path(path)
    require(path.is_absolute() and path.resolve()==path and path.is_file()
            and path.stat().st_size<=limit,'physical_bounded_file')
    value = path.read_bytes()
    require(len(value)<=limit and (pin is None or sha(value)==pin),'file_hash')
    return value

def relative(value):
    path = Path(value)
    require(not path.is_absolute() and '..' not in path.parts
            and path.parts and not any(p.startswith('.') for p in path.parts)
            and all(re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]*',p) for p in path.parts)
            and path.is_relative_to(HUB),'fixed_report_scope')
    return path

def module(path,pin,name,import_override=None):
    value = types.ModuleType(name)
    value.__file__=str(path)
    if import_override:
        value.__dict__['__builtins__']=dict(vars(builtins),__import__=import_override)
    exec(compile(raw(path,pin),str(path),'exec',dont_inherit=True),value.__dict__)
    return value

def original_authority(root):
    import os
    os.environ['QF_ROOT']=str(root)
    h=module(root/HUB/'deploy-versioned-r1/qualification-integration-r1/handoff.py',
             'e91d33b159c813524a82df299ad5e989d3030d41438c0fc911f1a3e748a246b9','original_handoff')
    adapter=module(root/'10_scripts/research_settlement_qualification.py',
             'b6056a78d4fa1e6cae636c2c822988c844e657fd4302ac3947c39192caa16c3b','original_acceptance')
    active=module(root/'10_scripts/active_root_contract.py',AUTHORITY_PINS['active_root_contract.py'],'original_root')
    def imported(name,globals=None,locals=None,fromlist=(),level=0):
        return active if name=='active_root_contract' and level==0 else builtins.__import__(name,globals,locals,fromlist,level)
    registry=module(root/'10_scripts/canonical_delivery_registry.py',AUTHORITY_PINS['canonical_delivery_registry.py'],
                    'original_registry_authentication_only',imported)
    require(Path(registry.ROOT)==root,'original_root_binding')
    return h,adapter,registry

def plan(scope_path,scope_ref,manifest_path,namespace,code_root,config_path):
    """Offline build only. Manifest need not exist yet and its hash is NEVER an input."""
    ns=relative(namespace)
    manifest=relative(manifest_path)
    require(manifest.name=='manifest.json' and 'review-r3' not in manifest.parts
            and 'review-r3' not in ns.parts,'stale_r3_not_final')
    require(set(scope_ref)=={'path','sha256'} and re.fullmatch('[0-9a-f]{64}',scope_ref['sha256']),
            'scope_reference')
    relative(scope_ref['path'])
    scope_raw=raw(scope_path,scope_ref['sha256'])
    scope=json.loads(scope_raw)
    require(scope.get('schema_version')=='research_supply_consumer_migration_v1','scope_schema')
    require(scope.get('effects')==dict(automatic_economic_retry=False,economic_promotion=False,
        historical_negative_interpretation='verified_null_execution_abstention_v1',new_allocation=False,
        original_policy_unchanged=True,original_requests_and_decisions_unchanged=True,
        refund=False,refill=False),'mechanical_scope_only')
    pins,before=scope['replacement_source_pins'],scope['original_source_pins']
    require(len(pins)==21 and len(before)==17 and set(pins)-set(before)==ADDED
            and set(before)<=set(pins),'exact21_source_set')
    require(all(before.get(n)==p and pins.get(n)==p for n,p in AUTHORITY_PINS.items()),'original_authority_unchanged')
    observed={}
    for name,pin in pins.items():
        require(Path(name).name==name and name.endswith('.py') and name[:-3].isidentifier(),'source_name')
        observed[name]=raw(code_root/'10_scripts'/name,pin,524288)
    config_raw=raw(config_path)
    original=json.loads(config_raw)
    require(original['runner']=={'path':'10_scripts/research_settlement_runner_r1.py',
            'sha256':'6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f'},'retained_runner_identity')
    semantic=resume_semantics(original,config_raw,scope)
    outputs={}
    def put(name,value):
        outputs[name]=value if isinstance(value,bytes) else encoded(value)
        return dict(path=str(ns/name),sha256=sha(outputs[name]))
    proof=dict(schema_version='receiver_engineering_compatibility_v1',status='QUALIFIED',
        economic_execution=False,source_pins=pins,
        qualification_basis='EXISTING_SIGNED_CONSUMER_MIGRATION_ONLY_NOT_NEW_AUTHORITY',
        migration_manifest_path=str(manifest),migration_scope=scope_ref,
        independent_acceptance=False,new_allocation=False,refund=False,refill=False)
    qref=put('receiver-engineering21.json',proof)
    release=dict(schema_version='finite_receiver_intake_release21_v1',authority=False,
        version='finite-receiver-compat-r1-21-only',source_pins=pins,original_source_pins=before,
        migration_manifest_path=str(manifest),migration_scope=scope_ref,engineering_qualification=qref)
    rref=put('intake-release21.json',release)
    substitutions=dict(__RECEIVER_NAMESPACE__=str(ns),
        __RECEIVER_NAMESPACE_FROM_HUB__=str(ns.relative_to(HUB)),
        __RELEASE_SHA__=rref['sha256'],__ENGINEERING_REF__=repr(qref),
        __MIGRATION_MANIFEST_PATH__=str(manifest),__MIGRATION_SCOPE_REF__=repr(scope_ref),
        __CONFIG_SEMANTICS__=repr(semantic))
    def render(name):
        text=raw(HERE/'templates'/(name+'.in')).decode()
        for token,value in substitutions.items():
            text=text.replace(token,value)
        require(not re.search(r'__[A-Z][A-Z0-9_]*__',text),'unresolved_source_token')
        compile(text,name,'exec')
        return put(name,source_bytes(text))
    identity=render('receiver_identity21.py')
    substitutions['__IDENTITY_SHA__']=identity['sha256']
    prep=render('prepare_native_intake21.py')
    substitutions['__PREP_SHA__']=prep['sha256']
    handoff=render('handoff21.py')
    substitutions['__HANDOFF_SHA__']=handoff['sha256']
    adapter=render('qualification_adapter21.py')
    runner=render('receiver_runner21.py')
    config=copy.deepcopy(original)
    config['eligible_predecessors']=copy.deepcopy(semantic['eligible_predecessors_after'])
    config['engineering_reuse']=original['engineering_manifest']
    config.update(intake_helper=prep,release=rref,qualification_adapter=adapter,runner=runner,
                  engineering_manifest=dict(path=str(manifest),sha256=PLACEHOLDER))
    for ref in (identity,prep,handoff,adapter,runner,qref,rref,scope_ref,config['engineering_manifest']):
        if ref not in config['pinned_inputs']:
            config['pinned_inputs'].append(ref)
    put('receiver-config21.template.json',config)
    artifacts={n:dict(path=str(ns/n),sha256=sha(outputs[n])) for n in ARTIFACTS}
    binding=dict(schema_version='finite_receiver_compatibility_binding_v1',namespace=str(ns),
        migration_manifest_path=str(manifest),migration_scope=scope_ref,artifacts=artifacts,
        config_resolution='EXACT_SIGNED_MANIFEST_SHA256_ONLY_NO_OTHER_FIELD_CHANGE',
        config_semantics=semantic,
        authority=False,refund=False,refill=False,new_allocation=False)
    put('receiver-binding.json',binding)
    put('GENERATION.json',dict(status='CANDIDATE_NOT_ACCEPTED',namespace=str(ns),
        migration_manifest_path=str(manifest),scope_ref=scope_ref,code_pins=pins,
        config_before_sha256=sha(config_raw),manifest_self_hash_input=False,
        dependency_order=['scope','engineering_projection','release','identity','prep','handoff','adapter_and_runner',
                          'config_template','semantic_binding','MAIN_FINAL_MANIFEST','original_acceptance','resolved_active_config'],
        authority=False,signatures_created=0,model_calls=0,production_writes=0))
    require(raw(scope_path,scope_ref['sha256'])==scope_raw and raw(config_path)==config_raw,'input_changed')
    for n,value in observed.items():
        require(raw(code_root/'10_scripts'/n,pins[n],524288)==value,'source_changed')
    return outputs,binding

def emit_patch(outputs,out):
    out=Path(out)
    require(out.is_absolute() and out.resolve()==out and out.is_relative_to(HERE)
            and out!=HERE,'new_local_output_only')
    rows=['*** Begin Patch']
    for name,value in outputs.items():
        path=out/name
        require(Path(name).name==name and not path.exists(),'immutable_output_no_overwrite')
        rows.append('*** Add File: '+str(path))
        rows.extend('+'+line for line in value.decode().rstrip('\n').split('\n'))
    rows.append('*** End Patch')
    return '\n'.join(rows)+'\n'

def resolve_config(root,namespace,manifest_path):
    """Read-only resolution AFTER genuine acceptance. Returns config; never saves it."""
    root=Path(root)
    ns,mp=relative(namespace),relative(manifest_path)
    require(root.is_absolute() and root.resolve()==root and root.is_dir(),'physical_root')
    h,adapter,registry=original_authority(root)
    accepted=adapter._accepted(h,registry,root,root/mp)
    manifest_raw=h.read(root/mp)
    manifest=h.decode(manifest_raw)
    binding=manifest['receiver_compatibility']
    require(binding['namespace']==str(ns) and binding['migration_manifest_path']==str(mp),
            'fixed_signed_namespace')
    for name in ARTIFACTS:
        ref=binding['artifacts'][name]
        require(ref['path']==str(ns/name),'exact_artifact_path')
        rows=[v for v in manifest['files'] if v.get('path')==ref['path']]
        require(len(rows)==1 and rows[0]['sha256']==ref['sha256'],'signed_artifact')
        h.checked_ref(root,ref)
    release=h.decode(h.checked_ref(root,binding['artifacts']['intake-release21.json']))
    scope=h.decode(h.checked_ref(root,release['migration_scope']))
    require(manifest['consumer_migration_scope']==scope
            and scope['replacement_source_pins']==release['source_pins']
            and release['migration_manifest_path']==str(mp)
            and binding['migration_scope']==release['migration_scope'],'signed_scope')
    expected=dict(schema_version='finite_receiver_compatibility_binding_v1',namespace=str(ns),
        migration_manifest_path=str(mp),migration_scope=release['migration_scope'],artifacts=binding['artifacts'],
        config_resolution='EXACT_SIGNED_MANIFEST_SHA256_ONLY_NO_OTHER_FIELD_CHANGE',
        config_semantics=binding['config_semantics'],
        authority=False,refund=False,refill=False,new_allocation=False)
    require(binding==expected,'binding_effects')
    config=h.decode(h.checked_ref(root,binding['artifacts']['receiver-config21.template.json']))
    pins=validate_resume(config,binding['config_semantics'],scope,binding['artifacts'])
    for value in (release['migration_scope'],dict(path=str(mp),sha256=PLACEHOLDER)):
        if value not in pins:
            pins.append(value)
    require(config['pinned_inputs']==pins,'exact_original_and_mechanical_pins')
    ref=dict(path=str(mp),sha256=sha(manifest_raw))
    require(config['engineering_manifest']==dict(path=str(mp),sha256=PLACEHOLDER),'signed_config_placeholder')
    found=0
    def resolve(value):
        nonlocal found
        if isinstance(value,dict):
            if value.get('sha256')==PLACEHOLDER:
                require(value==dict(path=str(mp),sha256=PLACEHOLDER),'only_manifest_self_resolution')
                found+=1
                return ref
            return {k:resolve(v) for k,v in value.items()}
        return [resolve(v) for v in value] if isinstance(value,list) else value
    result=resolve(config)
    require(found==2 and result['engineering_manifest'] in result['pinned_inputs'],'two_exact_self_refs')
    require(adapter._accepted(h,registry,root,root/mp)==accepted,'acceptance_changed')
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--scope',type=Path,required=True)
    p.add_argument('--scope-rel',required=True)
    p.add_argument('--scope-sha256',required=True)
    p.add_argument('--manifest-rel',required=True)
    p.add_argument('--namespace',required=True)
    p.add_argument('--code-root',type=Path,required=True)
    p.add_argument('--config-before',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    outputs,_=plan(args.scope,dict(path=args.scope_rel,sha256=args.scope_sha256),
                   args.manifest_rel,args.namespace,args.code_root,args.config_before)
    print(emit_patch(outputs,args.output),end='')

if __name__=='__main__':
    main()
