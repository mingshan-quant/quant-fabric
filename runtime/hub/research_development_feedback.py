"""Proposed functions for Main's existing governance module, not a new service.

Call ONLY for research_development_parent_allocation_v2. Keep the old v1 branch
byte-for-byte for frozen request reconstruction. No task, registry or I/O writes.
"""
import copy
import json

from research_development_supply import (
    checked, load, rounds_at, digest, observed_input_feedback, feedback_text,
)

PARENT_SCHEMA = 'research_development_parent_allocation_v2'
METRICS = ('price_pnl','funding_pnl','fees','native_profit_abs',
           'slippage_cost','net_after_slippage','stress_net')


def inherited_feedback_v2(root, policy, governance=None):
    if governance is None:
        import research_development_governance as governance
    value, _ = governance.verify_child(root, policy)
    if value['schema_version'] != PARENT_SCHEMA:
        raise ValueError('feedback_parent_v2_only')
    rows = []
    for ref in policy['delegated_allocation']['prior_policies']:
        prior = governance.read(root, ref)
        for row in rounds_at(root, prior):
            if not row.get('decision'):raise ValueError('feedback_unresolved_predecessor')
            request = row['request'];context = request.get('context')
            if not isinstance(context,dict) or not request.get('predecessor_program'):
                raise ValueError('feedback_legacy_context_missing_requires_source_recovery')
            # Read the original hash-bound predecessor, never today's active program.
            program = load(checked(root, request['predecessor_program']))
            if program.get('sample_class') != prior['sample_class']:
                raise ValueError('feedback_sample_class')
            results = []
            for result in context.get('development_results',[]):
                trial = next(t for t in program['trials'] if t['trial_id']==result['trial'])
                contract = load(checked(root,{'path':trial['strategy_contract_path'],
                                            'sha256':trial['strategy_contract_sha256']}))
                task = load(checked(root,{'path':trial['task_payload_path'],
                                        'sha256':trial['task_payload_sha256']}))
                results.append(dict(copy.deepcopy(result),
                    currency=task['params'].get('stake_currency','UNKNOWN'),
                    cost_policy=task['params'].get('cashflow_evidence_contract',{}),
                    observed_input=observed_input_feedback(contract)))
            rows.append({'policy_directory':str(row['directory'].parent.parent.relative_to(root)),
                'policy_sha256':ref['sha256'],'sequence':row['sequence'],
                'request_sha256':governance.ref_at(root,row['directory']/'request.json')['sha256'],
                'decision_sha256':governance.ref_at(root,row['directory']/'decision.json')['sha256'],
                'task_id':request['task']['task_id'],'decision':row['decision'],
                'development_results':results})
    return project_history(rows)


def project_history(rows):
    """Derived prompt projection of existing frozen records; never authority.

    Full prose remains in original decisions. Numeric facts are not truncated.
    The material composer relocates decision_reference to frozen context custody.
    """
    if len(rows)>64:raise ValueError('feedback_history_bound')
    policies=[];references=[];proposals=[];reasons=[];reason_index={}
    seen_rounds=set();costs=[];cost_index={};inputs=[];input_index={};results={}
    def reason(value):
        if value is None:return None
        if not isinstance(value,str):raise ValueError('feedback_reason_type')
        key=digest(value)
        if key not in reason_index:
            reason_index[key]=len(reasons)
            excerpt=feedback_text(value,64)
            reasons.append([excerpt['text'],excerpt['abridged']])
        return reason_index[key]
    def unique(value, table, index):
        key=digest(value)
        if key not in index:index[key]=len(table);table.append(value)
        return index[key]
    for row in rows:
        identity=(row['policy_directory'],row['sequence'])
        if identity in seen_rounds:raise ValueError('feedback_duplicate_round')
        seen_rounds.add(identity)
        policy=[row['policy_directory'],row['policy_sha256']]
        if policy not in policies:policies.append(policy)
        pi=policies.index(policy);d=row['decision'];ri=len(references)
        references.append([pi,row['sequence'],row['request_sha256'],row['decision_sha256']])
        reopening=d.get('reopen_if') or []
        if not isinstance(reopening,list):raise ValueError('feedback_reopen_type')
        proposals.append([ri,d['status'],reason(d.get('reason')),[reason(v) for v in reopening]])
        for result in row.get('development_results',[]):
            cash=result.get('cashflow') or {}
            key=(result.get('evidence_sha256'),result.get('trial'))
            if not key[0]:raise ValueError('feedback_missing_result_identity')
            cost=copy.deepcopy(result.get('cost_policy') or {})
            # Per-run registration ID is custody, not a different cost rate.
            if 'preregistered_stress' in cost:cost['preregistered_stress'].pop('registration_id',None)
            cost={k:cost[k] for k in ('fee_rate_per_leg','slippage','preregistered_stress') if k in cost}
            ci=unique(cost,costs,cost_index)
            observed=copy.deepcopy(result.get('observed_input') or {'status':'UNKNOWN'})
            observed.pop('execution_key',None)
            oi=unique(observed,inputs,input_index)
            record=[key[0],result.get('cashflow_count'),result.get('currency','UNKNOWN'),ci,oi]+[cash.get(k) for k in METRICS]
            if key in results and results[key] != record:raise ValueError('feedback_conflicting_result')
            results[key]=record
    # Intern repeated source/transform structures once, not once per child.
    sources=[];source_index={};transforms=[];transform_index={};input_rows=[];roles=[]
    for item in inputs:
        if item.get('status'):
            input_rows.append([None,None,None,item['status'],None])
        else:
            si=unique(item['sources'],sources,source_index)
            ti=unique(item['transforms'],transforms,transform_index)
            role=item.get('information_role','UNKNOWN')
            if role not in roles:roles.append(role)
            input_rows.append([item['feature_expression_sha256'],si,ti,roles.index(role),
                               item.get('independent_mechanism_increment',False)])
    result_keys=[list(key) for key in results]
    result_rows=[[i]+record[1:] for i,record in enumerate(results.values())]
    packet={'projection':'bounded_advisory_history_v1',
        'scope':'DEVELOPMENT_EXPOSED;proposal_failure_not_economic_reject;no_family_impossibility',
        'round_columns':['custody_row','status','reason','reopen_reasons'],
        'rounds':proposals,'reason_columns':['excerpt','abridged'],'reasons':reasons,
        'result_columns':['result_identity_in_custody','trades','currency','cost_policy','observed_input']+list(METRICS),
        'results':result_rows,'cost_policies':costs,
        'input_columns':['feature_sha256','sources','transforms','role_or_unknown','independent_increment'],
        'observed_inputs':input_rows,'sources':sources,'transforms':transforms,'roles':roles,
        'missing_metric':'null_is_unknown_not_zero',
        'prose_policy':'Reason excerpts are advisory, not full decisions. Full hypotheses and exact reopen conditions remain in custody. No inference of missing data from omitted prose.',
        'decision_reference':{'policy_columns':['directory','policy_sha256'],'policies':policies,
            'result_key_columns':['evidence_sha256','trial'],'result_keys':result_keys,
            'row_columns':['policy','sequence','request_sha256','decision_sha256'],'rows':references,
            'resolution':'directory/requests/NNN/{request,decision}.json'},
    }
    # In the actual prompt, this one field is relocated by the existing composer.
    visible={k:v for k,v in packet.items() if k!='decision_reference'}
    if len(json.dumps(visible,ensure_ascii=True,separators=(',',':'),allow_nan=False))>7500:
        raise ValueError('feedback_advisory_history_size_requires_bounded_review')
    return [packet]
