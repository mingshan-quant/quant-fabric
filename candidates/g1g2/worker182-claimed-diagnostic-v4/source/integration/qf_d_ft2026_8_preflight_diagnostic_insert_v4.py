"""Method insertion before actual181's v3 branch; this is not a Worker overlay.

The pinned runtime produces the nonsecret predicate from its sealed first-error
receipt. No exception string, traceback, task body or path is projected here.
"""
if normalized_type in {'worker_system_observability', 'system_observability'} and params.get('D_source_preflight') == 'original_ft2026_8_claimed_source_preflight_v4_shared180':
    run_D_source_preflight = None
    D_preflight_failure_projection = None
    D_preflight_projected_predicates = None
    D_preflight_safe_classes = None
    try:
        from qf_d_ft2026_8_unadopted_preflight_v4 import run as run_D_source_preflight, failure_projection as D_preflight_failure_projection, PROJECTED_PREDICATES as D_preflight_projected_predicates, SAFE_EXCEPTION_CLASSES as D_preflight_safe_classes
        return run_D_source_preflight(self, task)
    except Exception as error:
        safe_classes = ('ValueError', 'OSError', 'FileNotFoundError', 'PermissionError', 'TimeoutError', 'KeyError', 'TypeError', 'RuntimeError', 'AttributeError', 'OverflowError', 'ModuleNotFoundError', 'ImportError')
        if type(D_preflight_safe_classes) is frozenset:
            safe_classes = D_preflight_safe_classes
        exception_class = type(error).__name__ if type(error).__name__ in safe_classes else 'OTHER'
        diagnostic = {
            'schema': 'bounded_claimed_preflight_first_failure_v4',
            'stage': 'ENTRY', 'predicate': 'UNAVAILABLE',
            'exception_class': exception_class,
            'first_failure_preserved': False, 'raw_error_exported': False,
            'admission_issued': False, 'engine_started': False,
            'native_child': None,
        }
        if D_preflight_failure_projection is not None:
            try:
                projected = D_preflight_failure_projection(self, task, error)
                def bounded_native_child(value):
                    if value is None:
                        return True
                    if type(value) is not dict or set(value) != {'schema', 'operation', 'root_ordinal', 'source_sha256', 'returncode', 'timeout', 'tree_exit_confirmed', 'process_outcome', 'child', 'source_recheck', 'raw_error_exported'}:
                        return False
                    if not (value['schema'] == 'bounded_native_page_process_failure_v4'
                        and value['operation'] in ('head', 'changes', 'directory', 'verify_roots', 'UNAVAILABLE')
                        and (value['root_ordinal'] is None or type(value['root_ordinal']) is int and 0 <= value['root_ordinal'] <= 10)
                        and type(value['source_sha256']) is str and len(value['source_sha256']) == 64
                        and all(char in '0123456789abcdef' for char in value['source_sha256'])
                        and (value['returncode'] is None or type(value['returncode']) is int and -2**31 <= value['returncode'] < 2**32)
                        and (value['timeout'] is None or type(value['timeout']) is bool)
                        and (value['tree_exit_confirmed'] is None or type(value['tree_exit_confirmed']) is bool)
                        and value['process_outcome'] in ('UNAVAILABLE', 'RUNNER_EXCEPTION', 'TERMINAL_UNPROVEN', 'RESULT_SHAPE_UNKNOWN')
                        and value['source_recheck'] in ('UNOBSERVED', 'MATCH', 'CHANGED')
                        and value['raw_error_exported'] is False):
                        return False
                    child = value['child']
                    if child is None:
                        return True
                    from qf_d_project_native_pages_diagnostic_v4 import NATIVE_FAILURE_CODES
                    return (type(child) is dict and set(child) == {'schema', 'stage', 'operation', 'source_sha256', 'predicate', 'exception_class', 'raw_error_exported'}
                        and child['schema'] == 'bounded_native_page_child_failure_v4'
                        and child['stage'] in ('CHILD_ENTRY', 'CHILD_CONTRACT', 'CHILD_NATIVE', 'CHILD_TERMINAL')
                        and child['operation'] == value['operation']
                        and child['source_sha256'] == value['source_sha256']
                        and child['predicate'] in NATIVE_FAILURE_CODES | {'D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION'}
                        and child['exception_class'] in ('ValueError', 'ZoneInfoNotFoundError', 'FileNotFoundError', 'PermissionError', 'OSError', 'TimeoutError', 'KeyError', 'TypeError', 'ImportError', 'ModuleNotFoundError', 'JSONDecodeError', 'OTHER')
                        and child['raw_error_exported'] is False)
                # The runtime authenticates its own receipt/error identity and
                # selects static predicate tokens. This checks its finite wire
                # contract without reading a caller-supplied worker dictionary.
                if (type(projected) is dict and set(projected) == set(diagnostic)
                    and projected['schema'] == diagnostic['schema']
                    and projected['stage'] in ('ENTRY', 'ENTRY_CONTRACT', 'CUSTODY', 'PACKAGE', 'SOURCE_PINS', 'STATE_LOCK', 'NATIVE_PAGES', 'CHECKPOINT', 'RESOURCE_OBSERVATION', 'COMPUTE_OBSERVATION', 'RESOURCE_PROJECTION', 'TERMINAL', 'UNAVAILABLE')
                    and type(D_preflight_projected_predicates) is frozenset
                    and projected['predicate'] in D_preflight_projected_predicates | {'UNAVAILABLE', 'UNMAPPED'}
                    and projected['exception_class'] == exception_class
                    and type(projected['first_failure_preserved']) is bool
                    and projected['raw_error_exported'] is False
                    and projected['admission_issued'] is False
                    and projected['engine_started'] is False):
                    if bounded_native_child(projected['native_child']):
                        diagnostic = projected
            except Exception:
                # Projection failure cannot replace the original task failure.
                pass
        return {'status': 'failed', 'summary': 'D_claimed_source_preflight_held',
            'details': {'exception_class': exception_class, 'error_text_exported': False,
                'engine_started': False, 'admission_issued': False, 'automatic_retry': False,
                'D_preflight_failure': diagnostic}, 'evidence_count': 0}
