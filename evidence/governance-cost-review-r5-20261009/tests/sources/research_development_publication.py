"""Publish a frozen development successor into the existing program registry.

No task writer. A crash can leave inert files/metadata, never a half-visible
active program. The atomic registry pointer is the final operational transition.
"""
import copy
import json
from datetime import datetime, timezone
from pathlib import Path

from research_development_supply_contract import encoded,sha,digest,QUIESCENT
from research_development_supply import checked,load,frozen,replace_checked,lock,REGISTRY

PARENT_REFERENCE_CONTRACT='explicit_historical_parent_publication_v1'


def economic_parent_reference(root,request):
    """Separate source parent from the active registry CAS owner.

    The governed caller authenticates policy/claim/result through supply. This
    reader rechecks the frozen relation and source bytes; it grants nothing.
    Legacy requests retain their original reference and output bytes.
    """
    context=request['context']
    if 'historical_parent' not in context:return request['predecessor_program']
    from research_development_supply import HISTORICAL_PARENT,_historical_json
    binding=context['historical_parent']
    if (request.get('context_sha256')!=digest(context) or
        binding.get('schema_version')!=HISTORICAL_PARENT):
        raise ValueError('supply_historical_publication_context')
    descriptor=_historical_json(root,binding['selection_reference'],65536)
    if (descriptor['parent_program']!=binding['parent_program'] or
        descriptor['parent_task']!=binding['parent_task'] or
        descriptor['parent_trial']!=context['parent_trial'] or
        descriptor['semantic_lineage_sha256']!=context['parent_lineage'] or
        descriptor['semantic_lineage_sha256']!=binding['semantic_lineage_sha256'] or
        descriptor['experiment_kind']!=binding['experiment_kind'] or
        descriptor['target_sequence']!=request['sequence'] or
        any(descriptor['latest_predecessor'][k]!=request['predecessor_program'].get(k)
            for k in ('path','sha256'))):
        raise ValueError('supply_historical_publication_relation')
    previous=_historical_json(root,binding['parent_program'],1048576)
    if previous['program_id']!=binding['parent_program_id']:
        raise ValueError('supply_historical_publication_program')
    trials=[t for t in previous['trials'] if t['trial_id']==context['parent_trial']]
    if len(trials)!=1:raise ValueError('supply_parent_trial_missing_or_ambiguous')
    trial=trials[0]
    if any(binding['parent_task'][k]!=trial[v] for k,v in
           (('path','task_payload_path'),('sha256','task_payload_sha256'))):
        raise ValueError('supply_historical_publication_task')
    task=_historical_json(root,binding['parent_task'],2097152)
    if task['params']['semantic_lineage_sha256']!=context['parent_lineage']:
        raise ValueError('supply_historical_publication_lineage')
    _historical_json(root,{'path':trial['strategy_contract_path'],
                          'sha256':trial['strategy_contract_sha256']},2097152)
    _historical_json(root,descriptor['parent_evidence'],16777216)
    latest=_historical_json(root,descriptor['latest_predecessor'],1048576)
    if context['predecessor_program']!=latest['program_id']:
        raise ValueError('supply_historical_publication_latest')
    return binding['parent_program']


def historical_plan_binding(request):
    if 'historical_parent' not in request['context']:return {}
    if request.get('context_sha256')!=digest(request['context']):
        raise ValueError('supply_historical_publication_context')
    binding=request['context']['historical_parent']
    return {'parent_reference_contract':PARENT_REFERENCE_CONTRACT,
            'historical_parent_binding_sha256':digest(binding),
            'request_context_sha256':request['context_sha256'],
            'economic_parent_program':copy.deepcopy(binding['parent_program'])}


def validate_historical_publication(root,policy,request,registry):
    if 'historical_parent' not in request['context']:return
    from research_development_supply import validate_historical_parent_context
    if (request['policy_sha256']!=digest(policy) or
        request['context']['historical_parent']['selection_reference']!=policy.get('historical_parent_selection') or
        [r for r in registry['programs'] if r.get('enabled')]!=[request['predecessor_program']]):
        raise ValueError('supply_historical_publication_policy_or_owner')
    validate_historical_parent_context(root,policy,registry,request['sequence'],request['context'])
    economic_parent_reference(root,request)


class ProposalInputError(ValueError):
    """A model proposal is invalid; template/custody failures are not this type."""


def merge_metadata(current,incoming,producer):
    if any(x.get('schema_version')!=producer.CONTRACT_REGISTRY_SCHEMA or
           x.get('contract_hash_algorithm')!=producer.CONTRACT_HASH_ALGORITHM for x in (current,incoming)):
        raise ValueError('supply_metadata_schema')
    result=copy.deepcopy(current)
    for row in incoming['entries']:
        if not producer.contract_matches(row,row['execution_contract']):raise ValueError('supply_metadata_identity')
        matches=[r for r in result['entries'] if r.get('candidate_id')==row['candidate_id']]
        if matches and matches!=[row]:raise ValueError('supply_metadata_conflict')
        if not matches:result['entries'].append(row)
    return result


def successor_registry(before,previous,program):
    value=json.loads(before)
    if value.get('schema_version')!='governed_research_program_registry_v1':raise ValueError('supply_registry_schema')
    active=[r for r in value['programs'] if r.get('enabled')]
    if active!=[previous]:raise ValueError('supply_previous_owner_changed')
    if any(r['path']==program['path'] for r in value['programs']):raise ValueError('supply_program_duplicate')
    for row in value['programs']:
        if row.get('enabled'):
            row.update(enabled=False,historical_economic_result_preserved=True,completed_followed_by=program)
    value['programs'].append(dict(program,enabled=True))
    return encoded(value)


def parent_context(root,request,proposal,template):
    base=load(Path(template['task']['path']))['params']
    if request['context']['parent_trial'] is None:
        if request['context'].get('parent_lineage') is not None or proposal.get('parent_lineage') is not None:
            raise ProposalInputError('supply_parentless_identity_conflict')
        if proposal['experiment_kind']!='MECHANISM':
            raise ProposalInputError('supply_parent_required_for_experiment_kind')
        identity=digest({'execution_semantics':proposal['execution_key'],
                         'information_source':base['research_input_artifact']['bundle_sha256'],
                         'kind':'unaccepted_development_relation'})
        request_ref={'path':str(Path(template['task']['path']).with_name('request.json').relative_to(root.resolve())),
                     'sha256':sha(encoded(request))}
        checked(root,request_ref)
        return {'semantic_lineage_sha256':identity,'mechanism_lineage_id':'mechanism_'+identity[:20],
          'mechanism_family_lineage_sha256':identity,'parent_lineage':None,
          'parent_candidate_ids':[], 'evidence_refs':[],
          'research_origin':{'schema_version':'development_research_origin_v1',
            'kind':'DECLARED_PARENTLESS_MECHANISM',
            'request_task_id':request['task']['task_id'],
            'request_reference':request_ref,
            'request_sha256':sha(encoded(request)),
            'context_sha256':digest(request['context']),
            'template_task_sha256':template['task']['sha256'],
            'source_bundle_sha256':base['research_input_artifact']['bundle_sha256'],
            'template_is_economic_parent':False}}
    previous=load(checked(root,economic_parent_reference(root,request)))
    matches=[t for t in previous['trials'] if t['trial_id']==request['context']['parent_trial']]
    if len(matches)!=1:raise ValueError('supply_parent_trial_missing_or_ambiguous')
    last=matches[0]
    p=load(checked(root,{'path':last['task_payload_path'],'sha256':last['task_payload_sha256']}))['params']
    refs=[{'path':str(Path(r['path']).relative_to(root)) if Path(r['path']).is_absolute() else r['path'],
           'sha256':r['sha256']} for r in request['context'].get('parent_evidence_refs',[])]
    if not refs:raise ValueError('supply_parent_evidence_missing')
    if 'historical_parent' in request['context']:
        from research_development_supply import validate_historical_parent_proposal
        try:validate_historical_parent_proposal(request['context'],proposal)
        except ValueError as exc:raise ProposalInputError(str(exc)) from exc
    if proposal['experiment_kind']=='MECHANISM':
        identity=digest({'execution_semantics':proposal['execution_key'],
                         'information_source':base['research_input_artifact']['bundle_sha256'],
                         'kind':'unaccepted_development_relation'})
        return {'semantic_lineage_sha256':identity,'mechanism_lineage_id':'mechanism_'+identity[:20],
          'mechanism_family_lineage_sha256':identity,'parent_lineage':p['semantic_lineage_sha256'],
          'parent_candidate_ids':[p['candidate_id']],'evidence_refs':refs}
    return {**{k:p[k] for k in ('semantic_lineage_sha256','mechanism_lineage_id',
                              'mechanism_family_lineage_sha256')},
      'parent_lineage':p['semantic_lineage_sha256'],
      'parent_candidate_ids':[p['candidate_id']],'evidence_refs':refs}


def validate_published(root,program,controller):
    choice,_=controller.program_runtime(program,root)
    if choice['status']!='READY':raise ValueError('supply_new_program_not_ready:'+choice['status'])
    task=controller.build_task(program,choice,root)
    controller.validate_registered_task(task,root)
    import hypothesis_execution_gate as gate
    import safe_task_ingestion as ingestion
    old=gate.load_or_refresh
    try:
        current=gate.build_registries(write=False)
        gate.load_or_refresh=lambda:current
        check=gate.annotate_task(task)
        if check['status']!='PASS':raise ValueError('supply_hypothesis_gate:'+str(check.get('errors')))
        ingestion.validate_task_semantics(task)
    finally:gate.load_or_refresh=old
    return {'first_task_id':task['task_id'],'semantic_admission':'PASS','canonical_write':False}


def checked_publication_plan(directory,request,active_ref):
    plan=load(directory/'publication-intent.json')
    original=(directory/'program-registry.preimage.json').read_bytes()
    after=(directory/'program-registry.successor.json').read_bytes()
    expected={'schema_version':'development_supply_publication_v1','program':active_ref,
              'request_task_id':request['task']['task_id'],'policy_sha256':request['policy_sha256'],
              'registry_before_sha256':sha(original),'registry_after_sha256':sha(after),
              'task_owner':'observer_candidate_bridge','economic_acceptance':False,'task_write':False}
    expected.update(historical_plan_binding(request))
    if (plan!=expected or after!=successor_registry(original,request['predecessor_program'],active_ref)):
        raise ValueError('supply_publication_recovery_hash_or_request')
    return plan,original,after


def checked_current_publication(root,active_ref):
    registry=load(root/REGISTRY)
    rows=registry.get('programs',[])
    matches=[r for r in rows if r.get('path')==active_ref['path']]
    if (registry.get('schema_version')!='governed_research_program_registry_v1' or len(matches)!=1 or
        matches[0].get('sha256')!=active_ref['sha256'] or
        sum(r.get('enabled') is True for r in rows)!=1):
        raise ValueError('supply_publication_current_registry_binding')
    checked(root,active_ref)


def publish_transaction(root,directory,request,package,controller,producer,validate=validate_published,*,policy=None):
    if 'historical_parent' in request['context']:
        if policy is None:raise ValueError('supply_historical_publication_policy_required')
        economic_parent_reference(root,request)
    reg=root/REGISTRY
    active_path=Path(package['program']['path']).with_name('active-program.json')
    draft=load(checked(directory/'materialized',package['program']))
    active={**draft,'enabled':True,'registered':True,
            'supply_request_task_id':request['task']['task_id'],
            'package_manifest_sha256':package['manifest_sha256']}
    active_ref={'path':str(active_path),'sha256':sha(encoded(active))}
    receipt=directory/'publication.json'
    for reference in package['files']:
        checked(directory/'materialized',reference)
    if receipt.exists():
        prior=load(receipt)
        if prior['program']!=active_ref:raise ValueError('supply_publication_replay_conflict')
        plan,_,_=checked_publication_plan(directory,request,active_ref)
        if prior.get('status')!='PUBLISHED' or any(prior.get(k)!=v for k,v in plan.items()):
            raise ValueError('supply_publication_receipt_request_binding')
        proof=load(directory/'prepublication-validation.json')
        if (proof.get('program')!=active_ref or proof.get('validated_before_cas') is not True or
            proof.get('package_manifest_sha256')!=package['manifest_sha256'] or
            proof.get('registry_after_sha256')!=prior.get('registry_after_sha256') or
            proof.get('admission_preview',{}).get('semantic_admission')!='PASS'):
            raise ValueError('supply_publication_replay_validation')
        checked_current_publication(root,active_ref)
        for reference in package['files']:checked(root,reference)
        incoming=load(checked(directory/'materialized',package['metadata_registry']))
        current_meta=load(producer.CONTRACT_REGISTRY)
        if merge_metadata(current_meta,incoming,producer)!=current_meta:
            raise ValueError('supply_publication_recovery_metadata')
        return prior
    # Files are immutable, available only through pinned identities. Copying a
    # file is not admission; metadata and registry validation still follow.
    for reference in package['files']:
        source=checked(directory/'materialized',reference)
        frozen(root/reference['path'],source.read_bytes())
    frozen(root/active_path,encoded(active))
    controller.validate_program(active,datetime.now(timezone.utc))
    incoming=load(checked(directory/'materialized',package['metadata_registry']))
    with lock(root/'14_ledgers/.research_program_admission.lock'),lock(producer.LOCK_PATH):
        intent=directory/'publication-intent.json'
        before=reg.read_bytes()
        if intent.exists():
            plan,original,after=checked_publication_plan(directory,request,active_ref)
            if before==after:
                proof=load(directory/'prepublication-validation.json')
                if (proof.get('program')!=active_ref or proof.get('registry_after_sha256')!=sha(after) or
                    proof.get('package_manifest_sha256')!=package['manifest_sha256'] or proof.get('validated_before_cas') is not True or
                    proof.get('admission_preview',{}).get('semantic_admission')!='PASS'):
                    raise ValueError('supply_publication_recovery_validation')
                for ref in package['files']:checked(root,ref)
                current_meta=load(producer.CONTRACT_REGISTRY)
                if merge_metadata(current_meta,incoming,producer)!=current_meta:
                    raise ValueError('supply_publication_recovery_metadata')
                result={**plan,'status':'PUBLISHED','recovery':'PREVALIDATED_POINTER_VISIBLE_NO_REDISPATCH',
                        'admission_preview':proof['admission_preview']}
                frozen(receipt,encoded(result));return result
            if before!=original:raise ValueError('supply_foreign_registry_preserved')
            # An unpublished intent is not execution permission if the parent
            # became active again while this transaction was interrupted.
            previous=load(checked(root,request['predecessor_program']))
            choice,_=controller.program_runtime(previous,root)
            if choice['status'] not in QUIESCENT:raise ValueError('supply_predecessor_in_flight')
        else:
            validate_historical_publication(root,policy,request,json.loads(before))
            previous=load(checked(root,request['predecessor_program']))
            choice,_=controller.program_runtime(previous,root)
            if choice['status'] not in QUIESCENT:raise ValueError('supply_predecessor_in_flight')
            after=successor_registry(before,request['predecessor_program'],active_ref)
            plan={'schema_version':'development_supply_publication_v1','program':active_ref,
              'request_task_id':request['task']['task_id'],'policy_sha256':request['policy_sha256'],
              'registry_before_sha256':sha(before),'registry_after_sha256':sha(after),
              'task_owner':'observer_candidate_bridge','economic_acceptance':False,'task_write':False}
            plan.update(historical_plan_binding(request))
            frozen(directory/'program-registry.preimage.json',before)
            frozen(directory/'program-registry.successor.json',after)
            frozen(intent,encoded(plan))
        metapath=producer.CONTRACT_REGISTRY
        metaraw=metapath.read_bytes()
        merged=encoded(merge_metadata(json.loads(metaraw),incoming,producer))
        for row in incoming['entries']:
            checked(root,{'path':row['raw_artifact_path'],'sha256':row['raw_artifact_sha256']})
            checked(root,{'path':'11_packages/'+row['execution_contract']['bundle_filename'],
                          'sha256':row['execution_contract']['bundle_sha256']})
        if metaraw!=merged:replace_checked(metapath,metaraw,merged)
        # Validate against the prospective registry inside this single observer
        # process, before it can be observed by any task consumer.
        old_load=controller.load
        try:
            controller.load=lambda p:json.loads(after) if Path(p)==reg else old_load(p)
            proof=validate(root,active,controller)
        finally:controller.load=old_load
        # A validation callback may read a changed source. Recheck the selected
        # relation and canonical result before making the latest-owner CAS visible.
        validate_historical_publication(root,policy,request,json.loads(before))
        frozen(directory/'prepublication-validation.json',encoded({
            'program':active_ref,'registry_after_sha256':sha(after),
            'package_manifest_sha256':package['manifest_sha256'],
            'validated_before_cas':True,'admission_preview':proof}))
        replace_checked(reg,before,after)
        try:
            result={**plan,'status':'PUBLISHED','admission_preview':proof}
            frozen(receipt,encoded(result))
            return result
        except BaseException:
            # No task can be admitted while this lock is held. Inert metadata
            # remains traceable and can be reused on an identical recovery.
            if not receipt.exists():replace_checked(reg,after,before)
            raise


def publish_program(root,policy,request,proposal,evidence,directory):
    if policy['budget']['max_economic_executions'] == 0:
        raise ValueError('finite_zero_economic_publication_forbidden')
    if 'historical_parent' in request['context']:
        if request['policy_sha256']!=digest(policy):
            raise ValueError('supply_historical_publication_policy_or_owner')
        economic_parent_reference(root,request)
    import research_program_controller as controller
    import deterministic_validator_metadata_artifact_producer as producer
    from research_development_materializer import build_proposal_package, _template, _dsl_module, _validate_dsl
    template=template_for_parent(root,policy,request,directory,producer)
    # Only model-controlled semantic errors settle an idea as rejected. A
    # corrupt template or failed publication remains a recoverable system fault.
    _,template_task,_,template_manifest,_=_template(template)
    module=_dsl_module(template['dsl_source'])
    try:
        _validate_dsl(proposal['execution_contract'],module,template_task['params'],template_manifest,policy['risk_limits'])
    except ValueError as exc:
        raise ProposalInputError(str(exc)) from exc
    allocation={'schema_version':'bounded_development_round_allocation_v1',
      'mission_source':policy['mission_source'],'sop_source':policy['sop_source'],
      'policy_sha256':digest(policy),'sequence':request['sequence'],
      'request_task_id':request['task']['task_id'],'new_model_calls':0,
      'budget':{'max_executions':1,'max_task_seconds':policy['budget']['max_task_seconds']},
      'max_concurrent_executions':1,'no_real_funds':True,'no_retry':True,
      'expires_at':policy['expires_at'],'no_refund':True}
    allocation_path=directory/'allocation.json';frozen(allocation_path,encoded(allocation))
    material_policy={**policy,'created_at':request['created_at'],
      'program_id':policy['policy_id']+'-run-'+str(request['sequence']).zfill(2),
      'research_root':str(root),'worker_identity':policy['worker_identity'],
      'owner_allocation':{'path':str(allocation_path.relative_to(root)),'sha256':sha(encoded(allocation))}}
    parent=parent_context(root,request,proposal,template)
    parent['evidence_refs'].append({'path':str(Path(evidence['path']).relative_to(root)), 'sha256':evidence['sha256']})
    package=build_proposal_package(proposal,template,material_policy,parent,directory/'materialized')
    if 'historical_parent' in request['context']:
        return publish_transaction(root,directory,request,package,controller,producer,policy=policy)
    return publish_transaction(root,directory,request,package,controller,producer)


def template_for_parent(root,policy,request,directory,producer):
    """Retain market/cost bytes while carrying the actual consumed parent.

    The template adapter has explicit provenance for compatible Worker identity
    replacement; it never rewrites the old task or its execution identity.
    """
    path=directory/'materializer-template.json'
    parentless=request['context']['parent_trial'] is None
    from research_supply_migration import renderer_reference
    selected_renderer=renderer_reference(root,policy,request['context'])
    historical='historical_parent' in request['context']
    if path.exists() and not parentless and not historical:
        result=load(path)
        if result.get('dsl_source') != selected_renderer:
            raise ValueError('supply_cached_renderer_revision_mismatch')
        for ref in result.values():checked(root,ref)
        return {k:{**v,'path':str(checked(root,v))} for k,v in result.items()}
    base=load(checked(root,policy['template']))
    base['materializer']['dsl_source'] = selected_renderer
    if parentless:
        # A frozen input template is custody, not an invented economic parent.
        from research_development_material_reopen import verify_material_context
        proof=verify_material_context(root,policy,request['context'])
        taskref=proof['descriptor']['source_inputs']['task']
        original_task=load(checked(root,taskref));original_params=original_task['params']
        contract_ref={'path':original_params['candidate_contract_path'],
                      'sha256':original_params['strategy_contract_sha256']}
        checked(root,contract_ref)
        if (original_params['research_input_artifact']['bundle_sha256'] !=
                proof['descriptor']['source_inputs']['bundle']['sha256']):
            raise ValueError('supply_initial_template_bundle_mismatch')
    else:
        previous=load(checked(root,economic_parent_reference(root,request)))
        matches=[t for t in previous['trials'] if t['trial_id']==request['context']['parent_trial']]
        if len(matches)!=1:raise ValueError('supply_parent_trial_missing_or_ambiguous')
        trial=matches[0]
        taskref={'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']}
        contract_ref={'path':trial['strategy_contract_path'],'sha256':trial['strategy_contract_sha256']}
    task=load(checked(root,taskref));p=task['params']
    p['require_cashflow_worker_identity']=policy['worker_identity']
    task['require_worker_version']=policy['worker_identity']['version']
    p['require_worker_version']=policy['worker_identity']['version']
    taskpath=directory/'compatible-parent-template.task.json'
    custody={'compatible_worker_identity':policy['worker_identity'],
      'economic_specifications_unchanged':True,'original_execution_identity_preserved':True}
    if parentless:
        custody.update(schema_version='parentless_template_custody_v1',template_task=taskref,
          economic_parent_trial=None,template_is_economic_parent=False,
          request_sha256=sha(encoded(request)))
        if path.exists():
            if (not (directory/'template-custody.json').exists() or
                    load(directory/'template-custody.json')!=custody or
                    not taskpath.exists() or taskpath.read_bytes()!=encoded(task)):
                raise ValueError('supply_parentless_cached_custody_mismatch')
    else:
        custody['parent_task']=taskref
        if historical:
            custody.update(schema_version=PARENT_REFERENCE_CONTRACT,
                economic_parent_program=economic_parent_reference(root,request),
                predecessor_program=copy.deepcopy(request['predecessor_program']),
                request_sha256=sha(encoded(request)),context_sha256=request['context_sha256'],
                selected_renderer=copy.deepcopy(selected_renderer))
            if path.exists() and (not (directory/'template-custody.json').exists() or
                    load(directory/'template-custody.json')!=custody or
                    not taskpath.exists() or taskpath.read_bytes()!=encoded(task)):
                raise ValueError('supply_historical_cached_custody_mismatch')
    frozen(taskpath,encoded(task))
    snapshot=directory/'metadata-registry.snapshot.json'
    if (parentless or historical) and path.exists() and not snapshot.exists():
        raise ValueError('supply_parentless_cached_metadata_missing')
    if not snapshot.exists():frozen(snapshot,producer.CONTRACT_REGISTRY.read_bytes())
    artifact=p['research_input_artifact'];metadata=p['deterministic_validator_metadata']
    def pinned(file):
        relative=str(file.relative_to(root))
        return {'path':relative,'sha256':sha(file.read_bytes())}
    result={
      'task':pinned(directory/'compatible-parent-template.task.json'),
      'contract':contract_ref,
      'artifact_manifest':pinned(root/'11_packages/research_artifacts'/artifact['manifest_url'].rsplit('/',1)[1]),
      'artifact_bundle':pinned(root/'11_packages/research_artifacts'/artifact['bundle_url'].rsplit('/',1)[1]),
      'metadata_bundle':pinned(root/'11_packages'/metadata['bundle_filename']),
      'metadata_registry':pinned(directory/'metadata-registry.snapshot.json'),
      'dsl_source':base['materializer']['dsl_source']}
    for ref in result.values():checked(root,ref)
    if (parentless or historical) and path.exists() and load(path)!=result:
        raise ValueError('supply_parentless_cached_reference_mismatch')
    if historical:economic_parent_reference(root,request)
    frozen(directory/'template-custody.json',encoded(custody))
    frozen(path,encoded(result))
    return {k:{**v,'path':str(checked(root,v))} for k,v in result.items()}
