"""Undeployed function replacement candidate for research_development_supply.py.

Uses that module's existing load/checked/ROOT/FEEDBACK_PROJECTION globals.
Only future generated context changes; frozen requests must never be rewritten.
"""


def compact_context(program,selection,evidence,rounds,root):
    summaries=[]
    for trial,ref in evidence.items():
        interp=ref.get('development_interpretation') or {}
        cash=interp.get('cashflow') or {}
        totals=cash.get('totals') or {}
        definition=next(t for t in program['trials'] if t['trial_id']==trial)
        contract=load(checked(root,{'path':definition['strategy_contract_path'],'sha256':definition['strategy_contract_sha256']}))
        task=load(checked(root,{'path':definition['task_payload_path'],'sha256':definition['task_payload_sha256']}))
        params=task['params']
        cost=params.get('cashflow_evidence_contract') or {}
        summaries.append({'trial':trial,'evidence_sha256':ref.get('sha256'),
          'mechanism':contract.get('economic_mechanism'),'intervention':contract.get('fresh_reason'),
          'classification':interp.get('classification'), 'cashflow_count':cash.get('count'),
          'cashflow':{k:totals[k] for k in ('price_pnl','funding_pnl','fees','native_profit_abs','slippage_cost','net_after_slippage','stress_net') if k in totals},
          'metric_semantics':{
            'version':'development_cost_feedback_v2',
            'currency':params.get('stake_currency','UNKNOWN'),
            'sample_class':program.get('sample_class','UNKNOWN'),
            'task_id':task.get('task_id'),
            'contract_sha256':cash.get('contract_sha256'),
            'task_sha256':definition['task_payload_sha256'],
            'price_pnl':'pure_price_excludes_funding_fees_slippage',
            'native_profit_abs':'price_plus_signed_funding_minus_fees_native_rounding',
            'stress_net':'alternative_registered_stress_from_native_not_double_slippage',
            'cost_policy':{k:cost[k] for k in ('fee_rate_per_leg','slippage','preregistered_stress') if k in cost},
            'inference_scope':'authentic_negative_is_valid;not_family_impossibility;not_independent_OOS_or_live'}})
    previous=[{'status':r['decision']['status'],'reason':r['decision'].get('reason'),
               'hypothesis':r['decision'].get('hypothesis'),'execution_key':r['decision'].get('execution_key')}
              for r in rounds if r.get('decision')][-4:]
    observed_trials=[t for t in program['trials'] if t['trial_id'] in evidence]
    if not observed_trials:raise ValueError('supply_no_consumed_development_parent')
    parent=observed_trials[-1]
    parent_params=load(checked(root,{'path':parent['task_payload_path'],'sha256':parent['task_payload_sha256']}))['params']
    refs=[{'path':r['path'],'sha256':r['sha256']} for r in evidence.values() if r.get('path') and r.get('sha256')]
    return {'predecessor_program':program['program_id'],'predecessor_state':selection['status'],
      'parent_trial':parent['trial_id'],'parent_lineage':parent_params['parent_lineage'],
      'parent_evidence_refs':refs,
      'development_results':summaries,'previous_proposals':previous,
      'no_protected_outcomes':True,'independent_positive_claim':False,
      'feedback_projection_version':FEEDBACK_PROJECTION}
