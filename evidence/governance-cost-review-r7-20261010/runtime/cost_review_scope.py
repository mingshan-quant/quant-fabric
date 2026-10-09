"""One fixed independent review using existing SDK, cap journal and acceptors.

Preparation is readonly source custody. Main's original governing consumer must
qualify the actual independent Hermes actor/resource before execution/consumption.
This module does not mint a grant, sign HMAC itself, create a scheduler or retry.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

SOURCES = {'qf_native_execution_contract.py': 'e7fa0d4f0558d92aacc8bc3ec9adf51e058c6c9f965646d9b17f88f29a936dac', 'qf_research_cashflow.py': '50fa8bb871dfa718e59c94245714e7e0b6392b4a0b276eff3b7d871ff98154e6', 'research_development_publication.py': 'f573014b51191dfa38efcee85433a5b8cf604b0a9f0505df287e7757a356f08f', 'research_development_supply.parent-r4.py': '55c22ba3c7cb01b392252cce676e00c20e34c0108af9dd989faa26d7272556d0', 'research_development_supply.py': 'cefda6c8299efec43559830347bf575eb9969b7e825d6479716260c9bc86df79', 'research_material_projection.py': '8cd96b4705569f13d5ffe720159dca11cbf817b74a4422a7714924eaf994fdd9', 'research_supply_migration.py': '69f8a21fe510022a03248a8e143141e19b902faf71f51a51213901b7f4ba7f04'}

CONSUMERS = {
    'hub_canonical_accept.py':'b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d',
    'canonical_delivery_registry.py':'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff',
    'active_root_contract.py':'d6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68',
}
ROOT=Path('/opt/quant-fabric')
REQUEST_LIMIT=614400
MAX_REVIEW_RISK=15000000
SCOPE_NAME='cost-review-scope-reference-r6.json'
REQUEST_NAME='cost-source-independent-review-r6.request.md'
TARGET_SOURCES = {
    'historical-parent-source-epoch': {
        'research_development_supply.py': SOURCES['research_development_supply.parent-r4.py'],
        'research_development_publication.py': SOURCES['research_development_publication.py']},
    'first-initial-transport': {name: SOURCES[name] for name in (
        'research_development_supply.py','research_material_projection.py','research_supply_migration.py')},
    'historical-cashflow-replay': {name:SOURCES[name] for name in (
        'qf_research_cashflow.py','qf_native_execution_contract.py')},
}
DEPENDENCY_SOURCES={'research_development_supply_contract.py':'e5f2131c0579caa3cfd62c67500d225ffe01c44f1c6776154935933580812259'}

def selected_sources(scope):
    import task_authority as a
    if scope.get('schema')=='qf_cost_affected_source_independent_review_scope_v2':return dict(SOURCES)
    a.need(scope.get('schema')=='qf_cost_affected_source_independent_review_scope_v3','review_scope_schema')
    stage=scope.get('review_stage');a.need(stage in a.NEW_REVIEW_ROLES,'review_new_stage')
    roles=[x.get('role') for x in scope.get('acceptance_targets',[]) if type(x) is dict]
    a.need(len(roles)==len(scope.get('acceptance_targets',[])) and tuple(roles)==a.NEW_REVIEW_ROLES[stage],'review_exact_stage_roles')
    wanted={}
    for role in roles:
        for name,pin in TARGET_SOURCES[role].items():
            actual='research_development_supply.parent-r4.py' if role=='historical-parent-source-epoch' and name=='research_development_supply.py' else name
            a.need(actual not in wanted or wanted[actual]==pin,'review_source_alias_conflict');wanted[actual]=pin
        if role!='historical-cashflow-replay':wanted.update(DEPENDENCY_SOURCES)
    a.need(scope.get('reasoning_profile') in ('THINKING_LOW_V1','THINKING_DISABLED_V1'),'review_reasoning_profile')
    return wanted

def stage_names(stage):
    import task_authority as a
    a.need(a.is_review(stage),'review_stage')
    if stage==a.REVIEW_STAGE:return SCOPE_NAME,REQUEST_NAME,'cost-review-r6-preparation.json'
    return stage+'.scope-reference.json',stage+'.request.md',stage+'.preparation.json'

def scope_reasoning(directory,stage):
    import task_authority as a
    if stage==a.REVIEW_STAGE:return None
    reference=a.strict(a.read(directory/stage_names(stage)[0]));scope,_,_=load_scope(directory,reference)
    a.need(scope['review_stage']==stage,'review_scope_stage_mismatch')
    return scope['reasoning_profile']

CURRENT_CRITERIA_MODE='PINNED_AFFECTED_REVIEW_ENTRY_V1_ORIGINAL_SIGNER_LEGACY'
CRITERIA_CHECKS={
    'SOURCE_AUTHENTICITY_AND_CLOSURE','HISTORICAL_READONLY_VS_CURRENT_DISPATCH',
    'CANONICAL_CLAIM_TERMINAL_AND_LATEST_CAS','CASHFLOW_EXACT_HISTORICAL_REPLAY',
    'FIRST_TRANSPORT_LOSSLESS_ROWS_AND_LIMITS','WORKER_PROFILE_AND_SOURCE24_SCOPE',
    'FAIL_CLOSED_QUALIFICATION_COUNTEREXAMPLES'}


def role_at(root,pointer):
    import task_authority as a
    a.need(type(pointer) is list and 1<=len(pointer)<=8 and
        all(type(k) is str and k and len(k)<=128 for k in pointer),'review_role_locator')
    value=root
    for key in pointer:
        a.need(type(value) is dict and key in value,'review_role_locator_missing')
        value=value[key]
    a.need(value=='Hermes','review_original_root_role')
    return pointer[-1]


def root_roles(raw,binding):
    """Root may be the real V9 .txt, not an invented JSON policy object.

    Text interpretation is Main/original lawful operator's semantic duty. The
    exact original text spans and normalized facts are bound into its verifier
    and the review material, never asserted by a Builder boolean.
    """
    import task_authority as a
    a.need(type(binding) is dict and set(binding)=={'format','issuer','decision_owner'},
        'review_root_role_binding')
    if binding['format']=='JSON_POINTERS':
        root=a.strict(raw);issuer=role_at(root,binding['issuer']);owner=role_at(root,binding['decision_owner'])
        a.need(issuer in {'formal_task_issuer','task_issuer','issuer'} and
            owner in {'decision_owner','task_decision_owner'},'review_role_locator_semantics')
    else:
        a.need(binding['format']=='ORIGINAL_ROOT_TEXT_SPANS','review_root_format')
        for key,semantic in [('issuer','FORMAL_TASK_ISSUER'),('decision_owner','GOVERNANCE_DECISION_OWNER')]:
            span=binding[key]
            a.need(type(span) is dict and set(span)=={'start_byte','end_byte','sha256',
                'normalized_actor','semantic'} and type(span['start_byte']) is int and
                type(span['end_byte']) is int and 0<=span['start_byte']<span['end_byte']<=len(raw) and
                span['end_byte']-span['start_byte']<=4096 and
                span['normalized_actor']=='Hermes' and span['semantic']==semantic,
                'review_original_root_text_span')
            text=raw[span['start_byte']:span['end_byte']]
            a.need(h(text)==span['sha256'] and 'hermes' in text.decode('utf-8').casefold(),
                'review_original_root_text_identity')


def current_controls(directory,registration,scope,target,manifest,criteria,attestation):
    """Applicable current standards; no backdated pre-construction or V9-R2 claim."""
    import task_authority as a
    role=target['role'];now=datetime.now(timezone.utc)
    keys={'schema','criteria_id','contract','freeze_boundary','frozen_at',
        'active_root_sha256','complete_task_id','owner_sha256','target_role',
        'reviewed_source_hashes','target_source_hashes','checks'}
    a.need(type(criteria) is dict and set(criteria)==keys and
        criteria['schema']=='qf_affected_source_review_criteria_v1' and
        criteria['contract']=='SOURCE24_PARENT_FIRST_TRANSPORT_CASHFLOW_QUALIFICATION_V1' and
        criteria['freeze_boundary']=='BEFORE_INDEPENDENT_REVIEW_PREPARATION' and
        type(criteria['criteria_id']) is str and 1<=len(criteria['criteria_id'])<=128,
        'review_current_criteria_schema')
    a.need(criteria['criteria_id']!='v9-r2-compatibility-repair-20260825' and
        a.stamp(criteria['frozen_at'])<=now,'review_current_freeze_not_historical_or_future')
    a.need(criteria['active_root_sha256']==scope['active_root_sha256'] and
        criteria['complete_task_id']==a.COMPLETE_TASK and criteria['owner_sha256']==a.OWNER_SHA and
        criteria['target_role']==role and criteria['reviewed_source_hashes']==selected_sources(scope) and
        criteria['target_source_hashes']==TARGET_SOURCES[role] and
        type(criteria['checks']) is dict and set(criteria['checks'])==CRITERIA_CHECKS and
        all(type(v) is str and 1<=len(v.encode())<=4096 for v in criteria['checks'].values()),
        'review_current_criteria_scope')
    controls=manifest.get('affected_source_review_controls')
    a.need(type(controls) is dict and set(controls)=={'schema','mode','criteria_sha256',
        'criteria_id','target_role','reviewed_source_hashes','target_source_hashes'} and
        controls=={'schema':'qf_affected_source_review_controls_v1','mode':CURRENT_CRITERIA_MODE,
        'criteria_sha256':target['criteria']['sha256'],'criteria_id':criteria['criteria_id'],
        'target_role':role,'reviewed_source_hashes':selected_sources(scope),'target_source_hashes':TARGET_SOURCES[role]},
        'review_signed_manifest_current_criteria_binding')
    # True selects the stock historical V9-R2 compatibility contract, not this
    # new current standard. Neither change that contract nor pretend it ran.
    a.need(manifest.get('frozen_review_criteria_required') is False,
        'review_original_signer_mode_must_be_explicit_legacy')
    keys={'schema','actor','independent_of_implementation','active_root_sha256',
        'complete_task_id','target_role','manifest_sha256','source_hashes',
        'runtime_source_qualification','observed_utc','expires_at','sdk_version',
        'sdk_source_commit','original_signer_criteria_mode'}
    a.need(type(attestation) is dict and set(attestation)==keys and
        attestation['schema']=='qf_actual_hermes_affected_review_runtime_attestation_v1' and
        attestation['actor']=='Hermes' and attestation['independent_of_implementation'] is True and
        attestation['active_root_sha256']==scope['active_root_sha256'] and
        attestation['complete_task_id']==a.COMPLETE_TASK and attestation['target_role']==role and
        attestation['manifest_sha256']==target['manifest']['sha256'] and
        attestation['source_hashes']==selected_sources(scope) and
        attestation['runtime_source_qualification']==registration['governance_source_qualification'] and
        attestation['sdk_version']=='0.21.5' and
        attestation['sdk_source_commit']=='f97608f178d1ffeca59860195ab7da295f7c8e5f' and
        attestation['original_signer_criteria_mode']=='LEGACY_ACCEPTANCE_CONTRACT',
        'review_actual_runtime_attestation_scope')
    a.need(a.stamp(attestation['observed_utc'])<=now<a.stamp(attestation['expires_at'])<=
        a.stamp(registration['deadline_utc']),'review_runtime_expiry')
    preparation=directory/stage_names(scope.get('review_stage','cost-source-independent-review'))[2]
    if preparation.exists():
        recorded=a.strict(a.read(preparation))
        a.need(a.stamp(criteria['frozen_at'])<=a.stamp(recorded['prepared_utc']),
            'review_criteria_not_frozen_before_actual_preparation')


def authority_controls(directory,registration,scope,permission,target_pins,controls_pins):
    """Validate Main's sourced facts; not a new issuer or a self-written grant."""
    import task_authority as a
    authority_raw=a.ref(directory,permission['original_authority_record'])
    authority=a.strict(authority_raw)
    keys={'schema','actor','complete_task_id','owner_sha256','active_root',
        'role_bindings','resource_binding','runtime_binding',
        'observed_utc','expires_at'}
    a.need(type(authority) is dict and set(authority)==keys and
        authority['schema']=='qf_existing_hermes_review_authority_binding_v1' and
        authority['actor']=='Hermes' and authority['complete_task_id']==a.COMPLETE_TASK and
        authority['owner_sha256']==a.OWNER_SHA and
        authority['active_root']['sha256']==scope['active_root_sha256'] and
        authority['resource_binding']==registration['resource_binding'] and
        authority['runtime_binding']==registration['governance_source_qualification'],
        'review_original_authority_scope')
    root_raw=a.ref(directory,authority['active_root'])
    root_roles(root_raw,authority['role_bindings'])
    supporting={key:a.ref(directory,authority[key]) for key in ('resource_binding','runtime_binding')}
    for value in supporting.values():a.strict(value)
    now=datetime.now(timezone.utc)
    a.need(a.stamp(authority['observed_utc'])<=now<a.stamp(authority['expires_at'])<=
        a.stamp(registration['deadline_utc']),'review_authority_expiry')
    verification_raw=a.ref(directory,permission['original_consumer_verification'])
    verification=a.strict(verification_raw)
    expected={'schema':'qf_original_affected_review_consumer_verification_v1','verified_by':'Main',
        'onsite_thread':'019e40ff-ce83-7791-9a83-5768cfa08586','actor':'Hermes',
        'complete_task_id':a.COMPLETE_TASK,'owner_sha256':a.OWNER_SHA,
        'registration_sha256':registration['raw_sha256'],'active_root_sha256':scope['active_root_sha256'],
        'authority_sha256':permission['original_authority_record']['sha256'],
        'role_binding_sha256':h(json.dumps(authority['role_bindings'],sort_keys=True,
            separators=(',',':'),allow_nan=False).encode()),
        'target_manifest_sha256s':target_pins,'source_hashes':selected_sources(scope),
        'criteria_sha256s':controls_pins['criteria'],
        'runtime_attestation_sha256s':controls_pins['judge_runtime_attestation'],
        'original_consumer_source_hashes':CONSUMERS,
        'outcome':'VERIFIED_EXISTING_ROOT_ROLE_RESOURCE_RUNTIME_CURRENT_SCOPE',
        'original_signer_criteria_mode':'LEGACY_ACCEPTANCE_CONTRACT',
        'current_batch_criteria_adopted_by':'PINNED_AFFECTED_REVIEW_ENTRY'}
    a.need(type(verification) is dict and set(verification)==set(expected)|{'observed_utc'} and
        all(verification[k]==v for k,v in expected.items()) and
        a.stamp(verification['observed_utc'])<=now,'review_original_consumer_semantic_verification')
    for key,value in supporting.items():
        a.need(a.ref(directory,authority[key])==value,'review_authority_support_late_drift')
    a.need(a.ref(directory,authority['active_root'])==root_raw and
        a.ref(directory,permission['original_authority_record'])==authority_raw and
        a.ref(directory,permission['original_consumer_verification'])==verification_raw,
        'review_authority_late_drift')
    # This observation is produced by Main/the original lawful consumer after
    # real checks. Cloud parser tests never establish these production facts.
    return {'original-current-root':root_raw,'original-authority-observation':authority_raw,
        'original-consumer-semantic-verification':verification_raw}


def target_sources(role, manifest):
    """Bind each original consumer target to its reviewed subset, not one reused receipt."""
    import task_authority as a
    a.need(type(manifest) is dict and role in TARGET_SOURCES,'review_target_manifest_shape')
    if role=='historical-cashflow-replay':
        scope=manifest.get('cashflow_replay_scope')
        a.need(type(scope) is dict and set(scope)=={'schema','source_pins','cost_math_changed'} and
            scope['schema']=='qf_historical_cashflow_replay_scope_v1' and
            scope['cost_math_changed'] is False,'review_cashflow_scope')
        pins=scope['source_pins']
        a.need(type(pins) is dict and pins==TARGET_SOURCES[role],'review_cashflow_source_subset')
    else:
        scope=manifest.get('consumer_migration_scope')
        schema=('research_source24_historical_parent_epoch_v1' if
            role=='historical-parent-source-epoch' else
            'research_supply_consumer_migration_v5_first_initial_transport')
        a.need(type(scope) is dict and scope.get('schema_version')==schema,
            'review_source_epoch_scope')
        pins=scope.get('source_pins' if role=='historical-parent-source-epoch' else
            'replacement_source_pins')
        a.need(type(pins) is dict and len(pins)==24 and all(pins.get(k)==v
            for k,v in TARGET_SOURCES[role].items()),'review_epoch_source_subset')
    return TARGET_SOURCES[role]


def h(raw):return hashlib.sha256(raw).hexdigest()


def load_scope(directory,ref):
    import task_authority as a
    registration=a.registration(directory,require_fresh=False)
    registration_raw=a.read(directory/'task-budget-registration.json')
    a.need(h(registration_raw)==registration['raw_sha256'],'review_registration_late_drift')
    original_registration=a.strict(registration_raw)
    registration={**registration,**{k:original_registration[k] for k in (
        'resource_binding','governance_source_qualification')}}
    raw=a.ref(directory,ref);scope=a.strict(raw)
    keys={'schema','complete_task_id','owner_sha256','registration_sha256','actor',
          'independent_of_implementation','modules','evidence','acceptance_targets',
          'active_root_sha256','reviewer_permission'}
    a.need(type(scope) is dict and (set(scope)==keys and scope.get('schema')=='qf_cost_affected_source_independent_review_scope_v2' or
        set(scope)==keys|{'review_stage','reasoning_profile'} and scope.get('schema')=='qf_cost_affected_source_independent_review_scope_v3'),'review_scope_schema')
    reviewed=selected_sources(scope)
    a.need(scope['complete_task_id']==a.COMPLETE_TASK and scope['owner_sha256']==a.OWNER_SHA and
        scope['registration_sha256']==registration['raw_sha256'],'review_same_task')
    a.need(scope['actor']=='Hermes' and scope['independent_of_implementation'] is True,
        'review_actor_independence')
    a.need(type(scope['active_root_sha256']) is str and len(scope['active_root_sha256'])==64 and
        all(c in '0123456789abcdef' for c in scope['active_root_sha256']),'review_root_hash')
    a.need(type(scope['modules']) is dict and set(scope['modules'])==set(reviewed),'review_exact_affected_sources')
    bodies={}
    for name,pin in reviewed.items():
        body=a.ref(directory,scope['modules'][name])
        a.need(h(body)==pin,'review_source_pin')
        bodies[name]=body
    a.need(type(scope['evidence']) is list and 1<=len(scope['evidence'])<=8,'review_evidence_bound')
    for i,e in enumerate(scope['evidence']):bodies['evidence-'+str(i)]=a.ref(directory,e)
    targets=scope['acceptance_targets']
    a.need(type(targets) is list and 1<=len(targets)<=3,'review_target_bound')
    roles=[];target_pins={};controls_pins={'criteria':{},'judge_runtime_attestation':{}}
    for target in targets:
        a.need(type(target) is dict and set(target)=={'role','manifest','criteria',
            'judge_runtime_attestation'},'review_target_schema')
        role=target['role'];a.need(role in TARGET_SOURCES and role not in roles,'review_unique_target_role')
        roles.append(role)
        for key in ('manifest','criteria','judge_runtime_attestation'):
            body=a.ref(directory,target[key]);value=a.strict(body)
            bodies[role+'.'+key]=body
            if key=='manifest':
                target_sources(role,value);target_pins[role]=h(body)
            else:controls_pins[key][role]=h(body)
        current_controls(directory,registration,scope,target,
            a.strict(bodies[role+'.manifest']),a.strict(bodies[role+'.criteria']),
            a.strict(bodies[role+'.judge_runtime_attestation']))
    if scope.get('schema')=='qf_cost_affected_source_independent_review_scope_v3':
        for target in targets:
            if target['role']!='historical-cashflow-replay':
                manifest=a.strict(bodies[target['role']+'.manifest']);epoch=manifest['consumer_migration_scope']
                pins=epoch.get('source_pins') if target['role']=='historical-parent-source-epoch' else epoch.get('replacement_source_pins')
                a.need(all(pins.get(k)==v for k,v in DEPENDENCY_SOURCES.items()),'review_source24_dependency_binding')
    a.need(len(set(target_pins.values()))==len(target_pins),'review_distinct_scope_manifest')
    permission_raw=a.ref(directory,scope['reviewer_permission'])
    permission=a.strict(permission_raw)
    # This is the original consumer's qualification carrier, not a new
    # cryptographic authority. Main must source it from the existing lawful
    # actor/Root/resource consumer, never from a Builder boolean or this code.
    a.need(type(permission) is dict and set(permission)=={
        'schema','actor','purpose','owner_sha256','registration_sha256','root_sha256',
        'target_manifest_sha256s','independent_of_implementation','not_before','expires_at',
        'original_authority_record','original_consumer_verification'},'review_permission_schema')
    a.need(permission['schema']=='qf_existing_hermes_acceptor_targets_qualification_v2' and
        permission['actor']=='Hermes' and permission['purpose']=='INDEPENDENT_SOURCE_QUALIFICATION' and
        permission['owner_sha256']==a.OWNER_SHA and
        permission['registration_sha256']==registration['raw_sha256'] and
        permission['root_sha256']==scope['active_root_sha256'] and
        permission['target_manifest_sha256s']==target_pins and
        permission['independent_of_implementation'] is True,'review_permission_binding')
    now=datetime.now(timezone.utc)
    a.need(a.stamp(permission['not_before'])<=now<a.stamp(permission['expires_at'])<=
        a.stamp(registration['deadline_utc']),'review_original_expiry')
    bodies.update(authority_controls(directory,registration,scope,permission,target_pins,controls_pins))
    # Close every read after the last control/authority parser, not just scope.
    for name,reference in scope['modules'].items():
        a.need(a.ref(directory,reference)==bodies[name],'review_source_late_drift')
    for i,reference in enumerate(scope['evidence']):
        a.need(a.ref(directory,reference)==bodies['evidence-'+str(i)],'review_evidence_late_drift')
    for target in targets:
        for key in ('manifest','criteria','judge_runtime_attestation'):
            a.need(a.ref(directory,target[key])==bodies[target['role']+'.'+key],
                'review_control_late_drift')
    a.need(a.ref(directory,ref)==raw,'review_scope_late_drift')
    a.need(a.ref(directory,scope['reviewer_permission'])==permission_raw,
        'review_permission_late_drift')
    a.need(a.read(directory/'task-budget-registration.json')==registration_raw,
        'review_registration_late_drift')
    return scope,bodies,raw


def build_request(scope,bodies,raw):
    # Full fixed source bytes are read into this private prompt. No general
    # terminal/filesystem tool is enabled. Formal writes use only existing
    # pinned consumers after the actual native decision, not arbitrary argv.
    instruction=(
        'You are the independently qualified original Hermes reviewer, not the Builder. '
        'Review ONLY this target-selected pinned source/dependency closure and supplied exact evidence. '
        'Do not dispatch research, change costs/expiry, invoke tools, sign new resource grants or retry. '
        'A technical test is not formal acceptance. Return one JSON object with exact keys '
        'schema,scope_sha256,active_root_sha256,source_hashes,decision,p0,p1,p2. '
        'schema=qf_cost_independent_review_decision_v2. decision=ACCEPTED or HELD. '
        'Each p0/p1/p2 has exact keys status,findings; status=PASS or HOLD; findings is an array '
        'of bounded factual strings. ACCEPTED requires all PASS and no unresolved findings. '
        'Check source authenticity, complete arithmetic/custody, historical-readonly versus '
        'current dispatch, disabled history, canonical claim/terminal and latest CAS, qualification '
        'boundaries and rejection counterexamples. If evidence is insufficient, HOLD. '
        'Original signing/Registry is a separate bounded consumer phase; do not claim it occurred.\n')
    binding={'scope_sha256':h(raw),'active_root_sha256':scope['active_root_sha256'],'source_hashes':selected_sources(scope)}
    chunks=[instruction,json.dumps(binding,sort_keys=True)]
    for name,body in sorted(bodies.items()):
        text=body.decode('utf-8')
        chunks.append('\nFIXED_SOURCE '+name+' SHA256='+h(body)+'\n'+text+'\nEND_FIXED_SOURCE\n')
    request='\n'.join(chunks).encode('utf-8')
    import task_authority as a
    a.need(len(request)<=REQUEST_LIMIT,'review_full_material_request_bound')
    return request


def prepared_request(directory,stage='cost-source-independent-review'):
    import task_authority as a
    ref=a.strict(a.read(directory/stage_names(stage)[0]))
    scope,bodies,raw=load_scope(directory,ref)
    a.need(scope.get('review_stage','cost-source-independent-review')==stage,'review_scope_stage_mismatch')
    stage=scope.get('review_stage','cost-source-independent-review')
    request=build_request(scope,bodies,raw)
    a.need(a.read(directory/stage_names(stage)[1],REQUEST_LIMIT)==request,
        'review_prepared_request_drift')
    return request


def prepare(directory,ref):
    import shared_peak_send as g
    scope,bodies,raw=load_scope(directory,ref)
    stage=scope.get('review_stage','cost-source-independent-review')
    request=build_request(scope,bodies,raw)
    g.exclusive(directory,stage_names(stage)[2],{
        'prepared_utc':datetime.now(timezone.utc).isoformat(),'scope_sha256':h(raw),
        'provider_called':False,'acceptance_signed':False})
    g.exclusive(directory,stage_names(stage)[0],ref)
    import task_authority as a
    g.exclusive_bytes(directory,stage_names(stage)[1],request,REQUEST_LIMIT)
    return {'status':'FIXED_REVIEW_MATERIAL_PREPARED_NOT_AUTHORIZATION','request_sha256':h(request),
        'scope_sha256':h(raw),'source_hashes':selected_sources(scope),'request_bytes':len(request),
        'physical_sends_max':1,'per_request_upper_micro_cny':a.REVIEW_SEND,
        'maximum_stage_risk_micro_cny':a.REVIEW_SEND,'unused_six_call_capacity_not_granted':5,
        'provider_called':False,'acceptance_signed':False}


def validate_decision(raw,scope,scope_raw):
    import task_authority as a
    value=a.strict(raw)
    a.need(type(value) is dict and set(value)=={'schema','scope_sha256','active_root_sha256',
        'source_hashes','decision','p0','p1','p2'},'review_decision_schema')
    a.need(value['schema']=='qf_cost_independent_review_decision_v2' and
        value['scope_sha256']==h(scope_raw) and value['active_root_sha256']==scope['active_root_sha256']
        and value['source_hashes']==selected_sources(scope),'review_decision_identity')
    a.need(value['decision'] in ('ACCEPTED','HELD'),'review_decision_type')
    for layer in ('p0','p1','p2'):
        x=value[layer]
        a.need(type(x) is dict and set(x)=={'status','findings'} and x['status'] in ('PASS','HOLD') and
            type(x['findings']) is list and len(x['findings'])<=32 and
            all(type(t) is str and len(t.encode())<=2048 for t in x['findings']),'review_layer_shape')
    if value['decision']=='ACCEPTED':
        a.need(all(value[k]['status']=='PASS' and value[k]['findings']==[] for k in ('p0','p1','p2')),
            'review_acceptance_with_unresolved_findings')
    return value


def consumer_paths():
    import task_authority as a
    paths={}
    for name,pin in CONSUMERS.items():
        path=ROOT/'10_scripts'/name
        a.need(path.resolve()==path and not any(p.is_symlink() for p in [path,*path.parents]) and
            path.is_file() and h(path.read_bytes())==pin,'review_original_consumer_pin')
        paths[name]=path
    return paths


def verify_live_root(directory,stage='cost-source-independent-review'):
    """Readonly original getter before a paid reservation; no signer/Registry run."""
    import task_authority as a
    import types
    reference=a.strict(a.read(directory/stage_names(stage)[0]))
    scope_raw=a.ref(directory,reference);scope=a.strict(scope_raw)
    paths=consumer_paths();path=paths['active_root_contract.py']
    source=path.read_bytes()
    a.need(h(source)==CONSUMERS[path.name],'review_live_root_getter_pin')
    # Execute exactly the verified source, not a second mutable disk import or
    # a metadata-spoofed sys.modules object.
    module=types.ModuleType('_qf_original_root_readonly');module.__file__=str(path)
    exec(compile(source,str(path),'exec'),module.__dict__)
    current=module.load_active_root(ROOT)
    a.need(current['sha256']==scope['active_root_sha256'] and path.read_bytes()==source and
        a.ref(directory,reference)==scope_raw,'review_current_root_drift_before_send')
    return {'sha256':current['sha256'],'original_getter_sha256':h(source),'readonly':True}


REGISTRY_LIMIT=2097152

def run_original(argv,directory,name):
    from consumer_capture import capture
    import shared_peak_send as g
    registry=name=='original-registry'
    result=capture(argv,directory,name,cwd=ROOT,stdout_limit=REGISTRY_LIMIT if registry else 524288,stderr_limit=524288,timeout=120)
    g.check(result['exit_code']==0 and result['capture_complete'] is True,'review_original_consumer_failed_or_unknown')
    return g.strict(g.read_private(directory/(name+'.stdout.private'),REGISTRY_LIMIT if registry else 524288))


def verify_registry_consumption(registry,accepted,scope,target):
    import task_authority as a
    a.need(type(registry) is dict and registry.get('active_root_sha256')==scope['active_root_sha256'],
        'review_registry_root')
    rows=registry.get('canonical_accepted')
    a.need(type(rows) is list,'review_registry_accepted_rows')
    matches=[r for r in rows if type(r) is dict and
        r.get('delivery_identity')==accepted.get('delivery_identity') and
        r.get('acceptance_evidence_path')==accepted.get('acceptance_path') and
        r.get('acceptance_evidence_sha256')==accepted.get('acceptance_sha256') and
        r.get('manifest_sha256')==target['manifest']['sha256'] and
        r.get('active_root_sha256')==scope['active_root_sha256'] and
        r.get('canonical_decision')=='ACCEPTED' and
        r.get('canonical_accepted') is True and r.get('status')=='CANONICAL_ACCEPTED' and
        r.get('source')=='signed_hub_acceptance_v3']
    a.need(len(matches)==1,'review_signature_not_consumed_by_original_registry')
    return matches[0]


def original_record(path,parent,limit=2097152):
    """Bounded public authority record; never key/config/environment access."""
    import stat
    import task_authority as a
    a.need(path.is_absolute() and path.resolve()==path and path.is_relative_to(parent) and
        not any(p.is_symlink() for p in [path,*path.parents]),'review_authority_record_path')
    before=path.stat()
    a.need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_uid==os.geteuid()
        and before.st_size<=limit,'review_authority_record_identity')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        opened=os.fstat(fd)
        with os.fdopen(fd,'rb',closefd=False) as stream:raw=stream.read(limit+1)
    finally:os.close(fd)
    after=path.stat()
    key=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
    a.need(key(before)==key(opened)==key(after) and len(raw)==before.st_size,'review_authority_record_drift')
    return raw


def require_original_acceptor_authority():
    import task_authority as a
    a.need(os.geteuid()==0,'original_acceptor_root_authority_required')


def _consume(directory,stage='cost-source-independent-review'):
    import task_authority as a
    import shared_peak_send as g
    from task_ledger import Ledger
    registration=a.registration(directory,require_fresh=False)
    ledger=Ledger(directory,registration)
    a.need(not ledger.status()['busy_stages'],'review_local_concurrency')
    scope_ref=a.strict(a.read(directory/stage_names(stage)[0]))
    scope,bodies,scope_raw=load_scope(directory,scope_ref)
    prepared_request(directory,stage)
    attempt=directory/stage
    terminal=a.strict(a.read(attempt/'execution-terminal-cap100.json'))
    native=g.strict(a.read(attempt/'execution-native-result.private.json',2097152))
    observation=g.read_provider_observation(attempt)
    a.need(terminal['status']=='GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE' and
        terminal.get('local_sdk_closed') is True and g.terminal_qualified(native,observation),
        'review_complete_native_provider_result')
    rows=ledger.rows()
    sessions=[r for r in rows if r['kind']=='SESSION' and r['stage']==stage]
    sends=[r for r in rows if r['kind']=='PHYSICAL' and r['stage']==stage]
    a.need(len(sessions)==len(sends)==1 and
        sessions[0]['reserved_upper_micro_cny']==a.REVIEW_SEND,'review_same_cap_real_send')
    a.need(terminal.get('native_result_sha256')==h(a.read(attempt/'execution-native-result.private.json',2097152)),
        'review_native_terminal_hash')
    decision=validate_decision(native['final_response'].encode(),scope,scope_raw)
    if decision['decision']=='HELD':
        return {'status':'HELD_BY_INDEPENDENT_REVIEW','acceptance_signed':False}
    require_original_acceptor_authority()
    original_record(ROOT/'14_ledgers/canonical_delivery_registry_state.json',ROOT/'14_ledgers',REGISTRY_LIMIT)
    paths=consumer_paths()
    sys.path.insert(0,str(ROOT/'10_scripts'))
    import active_root_contract as root_module
    a.need(Path(root_module.__file__)==paths['active_root_contract.py'] and
        h(Path(root_module.__file__).read_bytes())==CONSUMERS['active_root_contract.py'],
        'review_loaded_original_root_source')
    a.need(root_module.load_active_root(ROOT)['sha256']==scope['active_root_sha256'],'review_current_root_drift')
    python=(ROOT/'06_services/hermes/hermes-agent/venv/bin/python')
    # Existing supported venv entrance: retain invocation semantics, not resolved
    # base interpreter. The actual native qualification binds its binary/source.
    a.need(python.is_absolute() and python.is_file(),'review_existing_venv')
    prepared_request(directory,stage)
    g.exclusive(attempt,'formal-consumption-start.json',{'scope_sha256':h(scope_raw),
        'native_final_sha256':h(native['final_response'].encode()),'automatic_retry':False})
    snapshots={}
    for layer in ('p0','p1','p2'):
        path=attempt/(layer+'.json')
        g.exclusive(attempt,path.name,dict(decision[layer],schema='qf_native_independent_review_layer_v1',
            scope_sha256=h(scope_raw),native_final_sha256=h(native['final_response'].encode()),
            source_hashes=selected_sources(scope)))
        snapshots[layer]=path
    accepted_targets=[]
    # One provider decision can review several explicit source scopes. Each
    # actual target still receives its own original acceptance/Registry record.
    # A partial first target is preserved; no replay or automatic repair follows.
    for target in scope['acceptance_targets']:
        prepared_request(directory,stage);consumer_paths()
        args=[str(python),'-B',str(paths['hub_canonical_accept.py']),
            '--manifest',str(directory/target['manifest']['file']),
            '--criteria',str(directory/target['criteria']['file']),
            '--judge-runtime-attestation',str(directory/target['judge_runtime_attestation']['file']),
            '--decision','ACCEPTED']
        for layer,path in snapshots.items():args.extend(['--'+layer,str(path)])
        accepted=run_original(args,attempt,'original-acceptor-'+target['role'])
        a.need(accepted.get('status')=='HUB_ACCEPTANCE_RECORDED','review_acceptor_not_recorded')
        accepted_targets.append((target,accepted))
    consumer_paths();prepared_request(directory,stage)
    registry=run_original([str(python),'-B',str(paths['canonical_delivery_registry.py']),
        '--refresh'],attempt,'original-registry')
    consumer_paths();prepared_request(directory,stage)
    stored_registry=g.strict(original_record(ROOT/'14_ledgers/canonical_delivery_registry_state.json',
        ROOT/'14_ledgers'))
    a.need(stored_registry==registry,'review_registry_stdout_not_stored_state')
    for target,accepted in accepted_targets:
        acceptance=Path(str(accepted.get('acceptance_path','')))
        raw_acceptance=original_record(acceptance,ROOT/'15_hub_acceptance')
        a.need(h(raw_acceptance)==accepted.get('acceptance_sha256'),'review_original_acceptance_readback')
        verify_registry_consumption(registry,accepted,scope,target)
    return {'status':'ORIGINAL_HERMES_SIGNATURE_AND_REGISTRY_CONSUMED',
        'acceptor_results':[{ 'role':t['role'],'result':v} for t,v in accepted_targets],
        'registry_output_sha256':h(json.dumps(registry,sort_keys=True).encode()),
        'registry_matching_acceptance_verified':True,'accepted_source_scope_only':True,
        'original_signer_criteria_mode':'LEGACY_ACCEPTANCE_CONTRACT',
        'current_batch_criteria_adopted_by':'PINNED_AFFECTED_REVIEW_ENTRY',
        'original_V9_R2_compatibility_branch_verified_current_batch':False,
        'research_or_economic_gate_granted':False,'automatic_retry':False}


def consume(directory,stage='cost-source-independent-review'):
    """Durable local consumer outcome is distinct from partial signature writes."""
    import task_authority as a
    import shared_peak_send as g
    attempt=directory/stage
    # Exclusive intent precedes every consumer invocation. No implicit replay.
    a.private(attempt, True)
    g.exclusive(attempt,'review-consumption-intent.json',{'status':'STARTING','automatic_retry':False})
    primary=None;result=None;secondary=None
    try:
        result=_consume(directory,stage)
    except BaseException as exc:
        primary=exc
    try:
        g.exclusive(attempt,'review-consumption-terminal.json',{
            'status':result.get('status') if result is not None else 'HELD_OR_UNKNOWN',
            'exception_type':type(primary).__name__ if primary else None,
            'automatic_retry':False,'partial_original_consumer_artifacts_preserved':True,
            'acceptance_claimed':bool(result and result.get('registry_matching_acceptance_verified') is True)})
    except BaseException as exc:
        secondary=exc
    if primary is not None:raise primary
    if secondary is not None:raise secondary
    return result


def recover_readonly(directory,stage='cost-source-independent-review'):
    """Reconcile existing original acceptance/Registry only. No signer/refresh/retry.

    An unconsumed or ambiguous partial acceptance remains HELD. Main may separately
    authorize the ORIGINAL Registry refresh after proving its old process exited;
    this entry never does that automatically and never re-signs a target.
    """
    import task_authority as a
    import shared_peak_send as g
    from task_ledger import Ledger
    registration=a.registration(directory,require_fresh=False);ledger=Ledger(directory,registration)
    a.need(not ledger.status()['busy_stages'],'review_local_concurrency')
    scope_ref=a.strict(a.read(directory/stage_names(stage)[0]));scope,bodies,raw_scope=load_scope(directory,scope_ref)
    prepared_request(directory,stage);consumer_paths();verify_live_root(directory,stage)
    attempt=directory/stage
    native_raw=a.read(attempt/'execution-native-result.private.json',2097152)
    native=g.strict(native_raw);terminal=a.strict(a.read(attempt/'execution-terminal-cap100.json'))
    observation=g.read_provider_observation(attempt)
    a.need(terminal.get('native_result_sha256')==h(native_raw) and terminal.get('local_sdk_closed') is True
        and g.terminal_qualified(native,observation),'review_recovery_native_identity')
    a.need(validate_decision(native['final_response'].encode(),scope,raw_scope)['decision']=='ACCEPTED','review_recovery_decision')
    rows=ledger.rows()
    a.need(sum(r['kind']=='SESSION' and r.get('stage')==stage for r in rows)==1 and
        sum(r['kind']=='PHYSICAL' and r.get('stage')==stage for r in rows)==1,'review_recovery_real_stage')
    state_path=ROOT/'14_ledgers/canonical_delivery_registry_state.json'
    state_raw=original_record(state_path,ROOT/'14_ledgers',REGISTRY_LIMIT);registry=g.strict(state_raw)
    a.need(registry.get('active_root_sha256')==scope['active_root_sha256'],'review_registry_root')
    found=[];missing=[];originals=[]
    for target in scope['acceptance_targets']:
        matches=[x for x in registry.get('canonical_accepted',[]) if type(x) is dict and
            x.get('manifest_sha256')==target['manifest']['sha256'] and
            x.get('active_root_sha256')==scope['active_root_sha256'] and
            x.get('status')=='CANONICAL_ACCEPTED' and x.get('canonical_accepted') is True and
            x.get('canonical_decision')=='ACCEPTED' and x.get('source')=='signed_hub_acceptance_v3']
        a.need(len(matches)<=1,'review_recovery_ambiguous_acceptance')
        if not matches:missing.append(target['role']);continue
        row=matches[0]
        accepted={'delivery_identity':row.get('delivery_identity'),'acceptance_path':row.get('acceptance_evidence_path'),
            'acceptance_sha256':row.get('acceptance_evidence_sha256')}
        path=Path(str(accepted['acceptance_path']));b=original_record(path,ROOT/'15_hub_acceptance')
        a.need(h(b)==accepted['acceptance_sha256'],'review_original_acceptance_readback')
        verify_registry_consumption(registry,accepted,scope,target);originals.append((path,b));found.append({'role':target['role'],**accepted})
    for path,b in originals:a.need(original_record(path,ROOT/'15_hub_acceptance')==b,'review_recovery_acceptance_drift')
    a.need(original_record(state_path,ROOT/'14_ledgers',REGISTRY_LIMIT)==state_raw,'review_recovery_registry_drift')
    prepared_request(directory,stage);verify_live_root(directory,stage);consumer_paths()
    return {'status':'EXISTING_ORIGINAL_SIGNATURE_AND_REGISTRY_READONLY_RECONCILED' if not missing else 'HELD_PARTIAL_OR_UNCONSUMED_ORIGINAL_ACCEPTANCE',
        'scope_sha256':h(raw_scope),'registry_sha256':h(state_raw),'verified_targets':found,'missing_roles':missing,
        'all_current_targets_consumed':not missing,'signer_calls':0,'registry_refresh_calls':0,
        'old_intent_and_failure_unchanged':True,'risk_retained_micro_cny':ledger.status()['reserved_or_committed_risk_micro_cny'],
        'automatic_retry':False,'resource_or_economic_gate_granted':False}
