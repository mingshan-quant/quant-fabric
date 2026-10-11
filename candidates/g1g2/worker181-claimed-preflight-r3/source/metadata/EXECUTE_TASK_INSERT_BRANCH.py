if normalized_type in {'worker_system_observability', 'system_observability'} and 'D_source_preflight' in params:
    from qf_d_ft2026_8_unadopted_preflight_v3 import run as run_D_source_preflight
    try:
        return run_D_source_preflight(self, task)
    except Exception as error:
        return {'status': 'failed', 'summary': 'D_claimed_source_preflight_held', 'details': {'exception_class': type(error).__name__, 'error_text_exported': False, 'engine_started': False, 'admission_issued': False, 'automatic_retry': False}, 'evidence_count': 0}
