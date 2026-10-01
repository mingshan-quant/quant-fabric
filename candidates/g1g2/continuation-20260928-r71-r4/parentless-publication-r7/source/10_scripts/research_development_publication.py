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
    previous=load(checked(root,request['predecessor_program']))
    last=next(t for t in previous['trials'] if t['trial_id']==request['context']['parent_trial'])
    p=load(checked(root,{'path':last['task_payload_path'],'sha256':last['task_payload_sha256']}))['params']
    refs=[{'path':str(Path(r['path']).relative_to(root)) if Path(r['path']).is_absolute() else r['path'],
           'sha256':r['sha256']} for r in request['context'].get('parent_evidence_refs',[])]
    if not refs:raise ValueError('supply_parent_evidence_missing')
    if proposal['experiment_kind']=='MECHANISM':
        identity=digest({'execution_semantics':proposal['execution_key'],
                         'information_source':base['research_input_artifact']['bundle_sha256'],
                         'kind':'unaccepted_development_relation'})
        return {'semantic_lineage_sha256':identity,'mechanism_lineage_id':'mechanism_'+identity[:20],
          'mechanism_family_lineage_sha256':identity,'parent_lineage':p['parent_lineage'],
          'parent_candidate_ids':[p['candidate_id']],'evidence_refs':refs}
    return {**{k:p[k] for k in ('semantic_lineage_sha256','mechanism_lineage_id',
                              'mechanism_family_lineage_sha256','parent_lineage')},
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


def publish_transaction(root,directory,request,package,controller,producer,validate=validate_published):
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
            previous=load(checked(root,request['predecessor_program']))
            choice,_=controller.program_runtime(previous,root)
            if choice['status'] not in QUIESCENT:raise ValueError('supply_predecessor_in_flight')
            after=successor_registry(before,request['predecessor_program'],active_ref)
            plan={'schema_version':'development_supply_publication_v1','program':active_ref,
              'request_task_id':request['task']['task_id'],'policy_sha256':request['policy_sha256'],
              'registry_before_sha256':sha(before),'registry_after_sha256':sha(after),
              'task_owner':'observer_candidate_bridge','economic_acceptance':False,'task_write':False}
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
    return publish_transaction(root,directory,request,package,controller,producer)


def template_for_parent(root,policy,request,directory,producer):
    """Retain market/cost bytes while carrying the actual consumed parent.

    The template adapter has explicit provenance for compatible Worker identity
    replacement; it never rewrites the old task or its execution identity.
    """
    path=directory/'materializer-template.json'
    if path.exists():
        result=load(path)
        for ref in result.values():checked(root,ref)
        return {k:{**v,'path':str(checked(root,v))} for k,v in result.items()}
    base=load(checked(root,policy['template']))
    previous=load(checked(root,request['predecessor_program']))
    trial=next(t for t in previous['trials'] if t['trial_id']==request['context']['parent_trial'])
    taskref={'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']}
    task=load(checked(root,taskref));p=task['params']
    p['require_cashflow_worker_identity']=policy['worker_identity']
    task['require_worker_version']=policy['worker_identity']['version']
    p['require_worker_version']=policy['worker_identity']['version']
    frozen(directory/'compatible-parent-template.task.json',encoded(task))
    snapshot=directory/'metadata-registry.snapshot.json'
    if not snapshot.exists():frozen(snapshot,producer.CONTRACT_REGISTRY.read_bytes())
    artifact=p['research_input_artifact'];metadata=p['deterministic_validator_metadata']
    def pinned(file):
        relative=str(file.relative_to(root))
        return {'path':relative,'sha256':sha(file.read_bytes())}
    result={
      'task':pinned(directory/'compatible-parent-template.task.json'),
      'contract':{'path':trial['strategy_contract_path'],'sha256':trial['strategy_contract_sha256']},
      'artifact_manifest':pinned(root/'11_packages/research_artifacts'/artifact['manifest_url'].rsplit('/',1)[1]),
      'artifact_bundle':pinned(root/'11_packages/research_artifacts'/artifact['bundle_url'].rsplit('/',1)[1]),
      'metadata_bundle':pinned(root/'11_packages'/metadata['bundle_filename']),
      'metadata_registry':pinned(directory/'metadata-registry.snapshot.json'),
      'dsl_source':base['materializer']['dsl_source']}
    for ref in result.values():checked(root,ref)
    frozen(directory/'template-custody.json',encoded({'parent_task':taskref,
      'compatible_worker_identity':policy['worker_identity'],
      'economic_specifications_unchanged':True,'original_execution_identity_preserved':True}))
    frozen(path,encoded(result))
    return {k:{**v,'path':str(checked(root,v))} for k,v in result.items()}
