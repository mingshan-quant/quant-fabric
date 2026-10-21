def _r13_exact_budget(budget):
    """Map the existing signed-off finite budget; capacity is still fresh-read."""
    _r9_need(budget['schema'] == 'Main_k_published_recovery_finite_measurement_budget_v1' and
             budget['status'] == 'MEASURED_FINITE_BOUNDS_NOT_RUNTIME_ACCEPTANCE' and
             budget['Root_child'] == {'AS_bytes':704643072,'CPU_seconds':60,'concurrency':1,
                 'conservative_full_tree_bytes':1073741824,'stderr_max_bytes':16384,
                 'stdout_max_bytes':32768,'wall_seconds':90} and
             budget['Root_preflight'] == {'RAM_after_full_tree_min_fraction':0.25,
                 'available_inodes_min':256,'disk_free_min_bytes':138412032,'fresh_IMDS':True} and
             budget['canonical_query'] == {'AS_bytes':268435456,'CPU_seconds':2,
                 'complete_two_EOF_required':True,'original_BPF_unchanged':True,'wall_seconds':10} and
             budget['limits'] == {'actual_execution_ceiling':3,'cumulative_reserved_executions':6,
                 'epoch_window_seconds':1800,'new_cpu_seconds':540,'new_executions':3,
                 'new_output_bytes':402653184,'new_persistent_bytes':805306368,
                 'new_wall_seconds':900,'old_actual_worker_seconds':None,
                 'old_reserved_executions':3,'old_reserved_worker_seconds':900,
                 'paid_API_calls':0,'parallel':1} and
             budget['no_refund'] is True and budget['old_unknown_not_refunded'] is True and
             budget['original_T_run_deadlines_fees_unchanged'] is True and
             budget['source_refs'] == _R13_SOURCE_REFS,
             'EXACT_MAIN_BUDGET_MAPPING')
    # JSON numeric aliases such as true==1 cannot widen a fixed integer limit.
    for name in ('Root_child','canonical_query','limits'):
        for key,value in budget[name].items():
            if key in {'complete_two_EOF_required','original_BPF_unchanged'}:
                _r9_need(type(value) is bool and value is True, 'BUDGET_BOOLEAN_TYPE')
            elif key == 'old_actual_worker_seconds':
                _r9_need(value is None, 'OLD_UNKNOWN_RETAINED')
            else:
                _r9_need(type(value) is int, 'BUDGET_INTEGER_TYPE')
    _r9_need(type(budget['Root_preflight']['fresh_IMDS']) is bool and
             type(budget['Root_preflight']['available_inodes_min']) is int and
             type(budget['Root_preflight']['disk_free_min_bytes']) is int and
             type(budget['Root_preflight']['RAM_after_full_tree_min_fraction']) is float,
             'PREFLIGHT_TYPES')
