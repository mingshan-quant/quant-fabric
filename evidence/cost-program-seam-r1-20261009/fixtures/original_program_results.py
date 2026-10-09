"""Exact isolated functions from signed-candidate source54b279; mock canonical rows only."""
def requested(params):
    # Keep legacy deployments lazy: importing this selector needs no new provider.
    cash = params.get('cashflow_evidence_contract') or {}
    native = params.get('native_execution_contract') or {}
    return (params.get('freqtrade_version') == '2026.9' or
            isinstance(cash, dict) and cash.get('schema') == 'cashflow_evidence_v2' or
            isinstance(native, dict) and native.get('schema') == 'qf_native_execution_contract_v3')

def program_results(program, tasks, root, *, deadline_monotonic=None):
    """Connect the existing program reader to results, not a fabricated v1 index."""
    import qf_freqtrade_cost_consumer as cost
    deadline = min(float('inf') if deadline_monotonic is None else deadline_monotonic, time.monotonic() + 12)
    selected = {}
    for task in tasks:
        params = task.get('params') or {}
        if params.get('research_program_id') == program['program_id'] and requested(params):
            selected[task['task_id']] = params
    require(len(selected) <= 8, 'versioned_program_task_bound')
    outcomes, references = {}, {}
    for task_id, params in selected.items():
        cost.validate_request(params)
        for ledger, result in history(root, task_id, deadline_monotonic=deadline):
            if ledger != 'results.jsonl' or result.get('status') not in ('success', 'partial'):
                continue
            ref = recompute_result(root, task_id, result['result_id'], deadline_monotonic=deadline)
            require(ref['params_sha256'] == cost.sha(cost.canonical(params)), 'versioned_program_params')
            trial = params['research_program_trial_id']
            cash = ref['report']['cashflow']
            require(trial not in outcomes or outcomes[trial] == cash, 'versioned_conflicting_results')
            outcomes[trial], references[trial] = cash, ref
    return outcomes, references
