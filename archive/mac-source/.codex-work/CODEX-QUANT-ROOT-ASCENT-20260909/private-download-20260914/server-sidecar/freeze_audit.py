"""Freeze scoped server counterfactual and exact transport-diagnostic loss proof."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
N = HERE.parent


def identity(path):
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'bytes': path.stat().st_size}


def save(name, value):
    with (HERE / name).open('x') as handle:
        json.dump(value, handle, indent=2)


worker = N / 'source/11_packages/local-worker-client_windows_v1/qf_paired_worker.py'
fn = next(n for n in ast.parse(worker.read_bytes()).body if isinstance(n, ast.FunctionDef) and n.name == 'error_diagnostic')
namespace = {'re': re, 'SAFE_CODE': re.compile(r'[a-z][a-z0-9_]{0,95}\Z')}
exec(compile(ast.Module(body=[fn], type_ignores=[]), str(worker), 'exec'), namespace)


class ArtifactDownloadError(RuntimeError):
    def __init__(self, detail):
        self.detail = detail
        super().__init__(detail['code'])


details = [{'code': 'socket_timeout', 'family': 'transport', 'phase': phase,
            'attempts': index + 1, 'events': [{'phase': phase, 'elapsed_seconds': index + 30}],
            'stage': 'manifest'} for index, phase in enumerate(('open', 'read'))]
context = {'phase': 'private_input_download', 'schema': 'synthetic_no_production_result'}
outputs = [namespace['error_diagnostic'](context, ArtifactDownloadError(detail)) for detail in details]
assert outputs[0] == outputs[1]
assert 'events' not in outputs[0] and outputs[0]['phase'] == 'private_input_download'
save('diagnostic-loss-proof.json', {'source': identity(worker), 'function_line': fn.lineno,
     'input_details': details, 'actual_function_outputs': outputs, 'different_transport_phases_collapse': True,
     'synthetic': True, 'no_worker_execution': True, 'no_production_mutation': True})

facts_path = N / 'transport-facts.json'
facts = json.loads(facts_path.read_bytes())
result = next(row['record'] for row in facts['raw_commits']
              if row['commit'] == 3377 and row['ledger'].endswith('/results.jsonl'))
details = result['details']
access = [line for line in facts['access_window'].splitlines()
          if '/api/research-artifact/private/' in line]
save('fact-selection.json', {'source': identity(facts_path), 'cutoff': facts['at'],
     'result_commit': 3377, 'worker_created_at': details['created_at'],
     'wall_seconds': details['metering']['wall_seconds'],
     'engine_started': details['engine_started'], 'check': details['diagnostic']['check'],
     'phase': details['diagnostic']['phase'], 'input_identity': details['diagnostic']['input'],
     'private_access_lines': access, 'unit_metadata': facts['unit_metadata'],
     'scope': 'Read-only local snapshot; Main owns current runtime and request correlation'})

receipt_path = HERE / 'test-receipt-20260913T171251369105Z.json'
tests = json.loads(receipt_path.read_bytes())
assert tests['pass'] and tests['tests'] == 8 and tests['source_unchanged']
save('audit.json', {
    'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
    'defect': 'QF-DEFECT-PAIRED-PRIVATE-DOWNLOAD-POST-SUCCESSOR-20260913',
    'at': datetime.now(timezone.utc).isoformat(),
    'status': 'BOUNDED_SERVER_COUNTERFACTUAL_COMPLETE_NOT_INCIDENT_ROOT_CLOSURE',
    'received_owner_continuation': identity(N / 'OWNER_CONTINUATION.txt'),
    'findings': [
        {'id': 'S1', 'classification': 'DIRECT_API_SUCCESSOR_REGRESSION_NOT_SUPPORTED',
         'evidence': 'Private route, auth dependency closure, read helper interface and Response AST unchanged. Both API revisions pass isolated authenticated body/length/hash tests with the same fresh helper.',
         'limit': 'Not historical dependency/runtime equivalence or proof against indirect process contention.'},
        {'id': 'S2', 'classification': 'SHARED_POOL_RISK_REPRODUCED_NOT_INCIDENT_CAUSE',
         'evidence': 'Both old/new sync endpoint and auth use the local FastAPI/AnyIO threadpool. A synthetic capacity-one saturation queues requests; file delay leaves event loop running.',
         'limit': 'No Hub threadpool occupancy or historical wait-time telemetry captured.'},
        {'id': 'S3', 'classification': 'RESPONSE_START_IS_NOT_BODY_OR_RECEIVER_COMPLETION',
         'evidence': 'Actual Response emits start then one in-memory body. A controlled send failure leaves start=200 but no completed body. 401 skips private reader.',
         'limit': 'Uvicorn protocol implementation/version not included in snapshot; journal lacks completed-byte counts and per-attempt request correlation.'},
        {'id': 'S4', 'classification': 'CONCRETE_DIAGNOSTIC_INFORMATION_LOSS',
         'evidence': 'Actual Worker error_diagnostic maps distinct ArtifactDownloadError.detail phase/events to identical socket_timeout/private_input_download output.',
         'minimal_candidate': 'Main-owned transport/worker follow-up: retain bounded allowlisted per-attempt phase/status/elapsed/received-byte facts; no raw exception, headers or credentials.'}],
    'server_change_decision': 'NO_API_REWRITE_JUSTIFIED_BY_THIS_COUNTERFACTUAL',
    'reader_bounds': {'manifest_max_bytes': 16384, 'input_max_bytes': 8388608,
                      'ordinary_files_only': True, 'symlink_rejected': True, 'nlink_one': True,
                      'hash_and_receiver_before_response': True, 'network_or_lock_calls_in_helper': False,
                      'filesystem_latency_bounded_by_byte_limit': False},
    'main_next_discriminator': 'Correlate exact private URL and request attempts across front proxy, ASGI headers/body-send completion, and Worker open/read/received bytes. Two loopback 200 records alone do not identify a completed Worker transfer.',
    'do_not_do': ['No timeout-only patch', 'No async-def around synchronous file I/O',
                  'No blanket threadpool enlargement without occupancy evidence', 'No economic rerun for this sidecar'],
    'tests': identity(receipt_path), 'diagnostic_loss': identity(HERE / 'diagnostic-loss-proof.json'),
    'gaps': ['Historical Uvicorn send/log code and loaded versions', 'Real proxy/TLS/socket completion',
             'Actual receiver bytes and per-attempt phase', 'Production threadpool/filesystem timing'],
    'api_source_changed': False, 'hub_writes': False, 'network_calls': 0,
    'economic_evidence_delta': 0, 'independent_acceptance': False})
save('manifest.json', {'status': 'SIDECAR_READY_FOR_MAIN',
     'files': [identity(path) for path in sorted(HERE.glob('*')) if path.is_file()],
     'audit': identity(HERE / 'audit.json'), 'no_self_acceptance': True})
print(json.dumps({'audit': identity(HERE / 'audit.json'), 'manifest': identity(HERE / 'manifest.json')}))
