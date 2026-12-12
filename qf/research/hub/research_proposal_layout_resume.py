"""Scoped declaration-order correction inside the existing supply observer.

No signer, scheduler, task writer, model call, refund or economic retry. The
original decision stays frozen; a qualified proxy consumes its SAME sequence.
"""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from research_proposal_layout_derivation import derive, digest

SCHEMA = 'proposal_layout_resume_v1'
EFFECTS = {'original_requests_and_decisions_unchanged':True,
    'old_proposal_debits_retained':True, 'new_model_calls':0,
    'new_allocation':False, 'refund':False, 'economic_retry':False,
    'permitted_change':'FEATURE_DECLARATION_ORDER_ONLY'}

def require(ok, reason):
    if not ok: raise ValueError('layout_resume:'+reason)

def qualification(root, policy):
    import research_development_supply as S
    import research_supply_migration as M
    pointer = S.load(Path(root)/S.REGISTRY).get('development_supply') or {}
    ref = pointer.get('proposal_layout_resume')
    if ref is None: return None
    scope = M.resolve(root,policy)
    require(scope is not None and scope.get('proposal_layout_resume')==ref,'qualified_current_scope')
    spec = M.reference(root,ref)
    require(set(spec)=={'schema_version','policy','request','original_decision','source',
        'raw_contract_sha256','derived_contract_sha256','algorithm','expires_at','effects'},'descriptor_fields')
    require(spec['schema_version']==SCHEMA and spec['algorithm']=='proposal_feature_layout_derivation_v1'
        and spec['effects']==EFFECTS,'explicit_derivation_semantics')
    require(spec['policy']==scope['policy'] and M.reference(root,spec['policy'])==policy
        and spec['expires_at']==policy['expires_at'],'policy_and_original_window')
    return ref,spec

def authenticated(root, policy, spec):
    import deterministic_hypothesis_dsl as D
    import research_development_supply as S
    import research_supply_migration as M
    request = M.reference(root,spec['request'])
    decision = M.reference(root,spec['original_decision'])
    M.reference(root,spec['source'])
    require(request['policy_sha256']==digest(policy) and decision.get('status')=='PROPOSAL_REJECTED',
        'original_rejection_and_policy')
    path = S.round_root(Path(root),policy)/str(request['sequence']).zfill(3)
    require(spec['request']['path']==str((path/'request.json').relative_to(root))
        and spec['original_decision']['path']==str((path/'decision.json').relative_to(root)),
        'original_numeric_round')
    history = S.canonical_request(root,request['task']['task_id'],policy['canonical_floor'])
    S.authenticate_archival_request(policy,request,history)
    received = S.received_proposal(root,request,history)
    require(received['status']=='RECEIVED' and received['reference']['sha256']==spec['source']['sha256']
        and received['reference']['path']==str(Path(root)/spec['source']['path'])
        and decision['source_reference']['sha256']==spec['source']['sha256'], 'authenticated_original_result')
    original = received['model']['freqtrade_followup']['execution_contract']
    require(digest(original)==spec['raw_contract_sha256'],'raw_contract_identity')
    failure = None
    try: D.validate_execution_contract(original)
    except ValueError as exc: failure = str(exc)
    require(failure==decision.get('reason') and isinstance(failure,str)
        and re.fullmatch(r'feature_[A-Za-z0-9_]+\.transform_[0-9]+\.feature_not_prior:[A-Za-z0-9_]+',failure),
        'declaration_order_failure_only')
    derived,receipt = derive(original)
    require(receipt['changed'] is True and digest(derived)==spec['derived_contract_sha256'],
        'exact_qualified_derivation')
    D.validate_execution_contract(derived)
    return request,decision,received,derived,receipt,path

def trace(ref, spec, request, received, receipt):
    return {'schema_version':SCHEMA,'qualification_reference':ref,
        'original_request':spec['request'],'original_decision':spec['original_decision'],
        'source':spec['source'],'task_id':request['task']['task_id'],
        'claim_id':received['reference']['claim_id'],'derivation':receipt,
        'same_proposal_sequence':request['sequence'],'effects':EFFECTS,
        'economic_evidence':False}

def project_rounds(root, policy, rounds, *, prepare=False):
    qualified = qualification(root,policy)
    if qualified is None: return rounds
    ref,spec = qualified
    request,old,received,derived,receipt,original = authenticated(root,policy,spec)
    matches = [i for i,r in enumerate(rounds) if r['sequence']==request['sequence']]
    require(len(matches)==1 and rounds[matches[0]]['request']==request,'existing_sequence_binding')
    proxy = original/'corrections/layout-v1'/ref['sha256']
    if not proxy.exists() and not prepare: return rounds
    import research_development_supply as S
    other_published = sum(r.get('decision',{}).get('status')=='PROGRAM_PUBLISHED'
        for i,r in enumerate(rounds) if i!=matches[0])
    require(other_published<policy['budget']['max_economic_executions'],'existing_economic_cap')
    expected = trace(ref,spec,request,received,receipt)
    if prepare and not (proxy/'decision.json').exists():
        unexpired = datetime.now(timezone.utc)<datetime.fromisoformat(spec['expires_at'].replace('Z','+00:00'))
        visible = False
        if not unexpired and any((proxy/name).exists() for name in ('publication.json','publication-intent.json')):
            visible = S.visible_publication_for_recovery(root,proxy,request)
        require(unexpired or visible,'original_allocation_expired')
    if prepare and not (proxy/'request.json').exists():
        require(not any((original/name).exists() for name in ('publication.json','publication-intent.json')),
            'original_publication_must_not_compete')
        # The observer already owns its original supply lock. A crash after
        # either write replays identical bytes, never another paid proposal.
        S.frozen(proxy/'derivation.json',S.encoded(expected))
        S.frozen(proxy/'request.json',(Path(root)/spec['request']['path']).read_bytes())
    require((proxy/'request.json').read_bytes()==(Path(root)/spec['request']['path']).read_bytes()
        and S.load(proxy/'derivation.json')==expected,'proxy_custody')
    result=copy.deepcopy(rounds)
    row=result[matches[0]]
    row['directory']=proxy
    row['correction_origin']=spec['original_decision']
    row.pop('decision',None)
    if (proxy/'decision.json').exists(): row['decision']=S.load(proxy/'decision.json')
    require(not (proxy/'publication.json').exists() or 'decision' not in row
        or row.get('decision',{}).get('status')=='PROGRAM_PUBLISHED',
        'proxy_publication_decision_binding')
    return result

def model_for_round(root, policy, request, received, directory):
    directory=Path(directory)
    if not (directory/'derivation.json').exists(): return received
    qualified=qualification(root,policy)
    require(qualified is not None,'proxy_qualification_missing')
    ref,spec=qualified
    bound,old,authenticated_received,derived,receipt,original=authenticated(root,policy,spec)
    require(request==bound and received==authenticated_received
        and directory==original/'corrections/layout-v1'/ref['sha256'],'proxy_request_and_original_source')
    import research_development_supply as S
    expected=trace(ref,spec,request,received,receipt)
    require(S.load(directory/'derivation.json')==expected,'derivation_trace')
    result=copy.deepcopy(received)
    result['model']['freqtrade_followup']['execution_contract']=derived
    result['reference']['layout_derivation']={'path':str((directory/'derivation.json').relative_to(root)),
        'sha256':S.sha((directory/'derivation.json').read_bytes())}
    return result
