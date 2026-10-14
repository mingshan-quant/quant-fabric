"""Extract fixed source spans only; never import application or read runtime config."""
import ast
import hashlib
import json
from pathlib import Path
import re
import sys


def read_source(path, expected):
    raw = path.read_bytes()
    if len(raw) > 1048576 or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('fixed_source_identity')
    text = raw.decode('utf-8')
    return raw, text.splitlines(keepends=True), ast.parse(text)


def main():
    worker, api, output = map(Path, sys.argv[1:4])
    additional = sys.argv[4:] == ['--additional']
    if sys.argv[4:] not in ([], ['--additional']):
        raise ValueError('fixed_extraction_mode')
    records = []
    sources = []

    def emit(path, raw, lines, node, name):
        decorators = getattr(node, 'decorator_list', [])
        start = min([node.lineno] + [x.lineno for x in decorators])
        body = ''.join(lines[start - 1:node.end_lineno])
        if re.search(r'(?:apikey_|ghp_|github_pat_|sk-proj-)[A-Za-z0-9_-]{16,}', body):
            raise ValueError('credential_literal_refused')
        records.append(dict(source_name=path.name, source_sha256=hashlib.sha256(raw).hexdigest(),
            symbol=name, line_start=start, line_end=node.end_lineno,
            body_bytes=len(body.encode()), body_sha256=hashlib.sha256(body.encode()).hexdigest(),
            original_utf8=body))

    wr, wl, wt = read_source(worker, 'be0c5830f60a474aa63def8592dd99c7b3340e946cc4d2d9bbd9514df634a16b')
    classes = {n.name: n for n in wt.body if isinstance(n, ast.ClassDef)}
    needed = ['__init__', 'claim_task', '_claim_context_for_task', '_write_active_task_state',
              '_research_d_atomic_active_state', '_release_local_task_after_commit', '_restore_durable_task_state']
    if additional:
        needed = ['_run_structured_backtest', '_metadata_compact_workspace',
            '_prepare_deterministic_validator_metadata', '_write_public_freqtrade_config',
            '_freqtrade_execution_command', '_execute_freqtrade_min_backtest',
            '_extract_backtest_metrics', '_native_execution_conformance',
            '_secure_transport_fallback', '_commit_secure_transport', '_activate_random_node_credential',
            '_perform_update_handoff_if_ready', '_perform_supervisor_restart_if_ready',
            '_release_instance_lock', 'shutdown']
    methods = {n.name: n for n in classes['LocalWorker'].body
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for name in needed:
        emit(worker, wr, wl, methods[name], 'LocalWorker.' + name)
    if not additional:
        emit(worker, wr, wl, classes['ApiClient'], 'ApiClient_COMPLETE_CLASS')
    sources.append(dict(name=worker.name, bytes=len(wr), sha256=hashlib.sha256(wr).hexdigest()))

    ar, al, at = read_source(api, '9861abdc43e0042c0dcbfa2a2923dbef095164f05647ca7153e1dd534cc3beba')
    defs = {n.name: n for n in at.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    routes = [n for n in defs.values() if any(isinstance(d, ast.Call) and
        isinstance(d.func, ast.Attribute) and d.func.attr == 'post' and d.args and
        isinstance(d.args[0], ast.Constant) and d.args[0].value == '/api/node/heartbeat'
        for d in getattr(n, 'decorator_list', []))]
    if len(routes) != 1:
        raise ValueError('single_actual_heartbeat_route')
    selected_api = ['HeartbeatRequest', routes[0].name, 'update_latest_node_state',
        'append_jsonl', 'heartbeat_identity_authority', 'auth_required',
        'require_node_auth', 'require_secure_bootstrap_transport']
    if additional:
        selected_api = ['merge_worker_observation', 'write_latest_node_state_file',
                        'worker_runtime_identity_authority']
    visited = set(selected_api)
    referenced = set()
    for name in selected_api:
        node = defs[name]
        emit(api, ar, al, node, name)
        referenced.update(n.id for n in ast.walk(node) if isinstance(n, ast.Name) and n.id in defs)
    if additional:
        for node in at.body:
            if isinstance(node, ast.Assign):
                names = [n.id for n in node.targets if isinstance(n, ast.Name)]
            elif isinstance(node, ast.ImportFrom):
                names = [n.asname or n.name for n in node.names]
            else:
                names = []
            chosen = set(names) & {'PROJECT_ROOT', 'LEDGERS_DIR', 'HEARTBEATS_LEDGER',
                                   'V8_CORE_LEDGER_NAMES', 'v8_submit_single_projection'}
            if chosen:
                emit(api, ar, al, node, ','.join(sorted(chosen)))
    sources.append(dict(name=api.name, bytes=len(ar), sha256=hashlib.sha256(ar).hexdigest()))
    result = dict(schema='fixed_resource_hook_original_source_slices_v1', sources=sources,
        requested_Worker_methods=needed, actual_API_route=routes[0].name, records=records,
        referenced_other_definitions=sorted(referenced - visited),
        scope='Requested method and projection spans, not the full application closure',
        application_imported=False, runtime_secrets_read=False, network=False, production_write=False)
    raw = (json.dumps(result, ensure_ascii=True, indent=2) + '\n').encode()
    if additional and sum(r['body_bytes'] for r in records) > 131072:
        raise ValueError('aggregate_original_source_128KiB')
    if len(raw) > 262144:
        raise ValueError('source_output_bound')
    with output.open('xb') as stream:
        stream.write(raw)
    print(json.dumps(dict(records=len(records), bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
        API_definitions=sorted(visited))))


if __name__ == '__main__':
    main()
