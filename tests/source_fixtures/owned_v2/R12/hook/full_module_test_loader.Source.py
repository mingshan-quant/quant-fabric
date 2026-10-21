"""Execute actual complete daemon definitions; project/API imports are fixtures.

No hook or standard-library global is injected into the module namespace.
No daemon main, run_cycle, issuer or service function is called by this loader.
"""
from pathlib import Path
import sys
import types

def load_complete(source):
    names = ('capacity_guard', 'jsonl_safe_reader', 'worker_dispatch_gate',
             'safe_task_ingestion', 'topology_policy', 'main')
    saved = {key: sys.modules.get(key) for key in names}
    path_before = list(sys.path)
    for key in names:
        sys.modules[key] = types.ModuleType(key)
    sys.modules['capacity_guard'].current_policy = lambda *a, **k: {}
    sys.modules['jsonl_safe_reader'].iter_jsonl_stream = lambda *a, **k: iter(())
    sys.modules['jsonl_safe_reader'].read_jsonl_tail = lambda *a, **k: []
    sys.modules['worker_dispatch_gate'].evaluate_worker_dispatch = lambda *a, **k: {}
    sys.modules['safe_task_ingestion'].ingest_tasks = lambda *a, **k: {}
    sys.modules['topology_policy'].active_worker_nodes = lambda *a, **k: []
    sys.modules['topology_policy'].retired_worker_nodes = lambda *a, **k: []
    sys.modules['main'].reconcile_task_states = lambda *a, **k: []
    namespace = {'__file__': str(source), '__name__': 'actual_complete_daemon_no_main'}
    try:
        exec(compile(Path(source).read_bytes(), str(source), 'exec', dont_inherit=True), namespace)
    finally:
        sys.path[:] = path_before
        for key, value in saved.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value
    return namespace
