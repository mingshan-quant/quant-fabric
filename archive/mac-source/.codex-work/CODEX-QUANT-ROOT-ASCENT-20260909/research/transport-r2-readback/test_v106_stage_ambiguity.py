"""Run hash-bound v106 methods with memory-only paths, HTTP and evidence sinks."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.request import Request
import zipfile

HERE = Path(__file__).resolve().parent
D = HERE.parent.parent
SOURCE = D / 'independent-cashflow-check/worker107/snapshot/v106_local_worker_client.py'
EXPECTED_SOURCE = '47cb59dbf9bc45028cfc0147ca30d1e1d4bdd42a6d5cd8cf1326784cfdfe8268'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


raw = SOURCE.read_bytes()
assert sha(raw) == EXPECTED_SOURCE
package = D / 'worker-v106/local-worker-client_windows_v1_v106.zip'
assert sha(package.read_bytes()) == '5dc5ecea158a64e26b06eff52a1016e3d5e2e68f951cda776a09e12a7e7a73c9'
with zipfile.ZipFile(package) as archive:
    assert archive.read('local_worker_client.py') == raw
manifest_raw = (D / 'worker-v108/local-worker-client_windows_v1_v108_manifest.json').read_bytes()
assert sha(manifest_raw) == '9f803385c2afd1d1a7e816941a6ed3221579904903387a26bca2b8a3aa52abea'
manifest = json.loads(manifest_raw)
names = {'_execute_worker_self_update', '_fetch_worker_manifest', '_download_url_to_file',
         '_manifest_identity_hash', 'normalize_worker_version'}
selected = [n for n in ast.walk(ast.parse(raw)) if isinstance(n, ast.FunctionDef) and n.name in names]
assert {n.name for n in selected} == names and len(selected) == len(names)
namespace = {'datetime': datetime, 'timezone': timezone, 'hashlib': hashlib, 'json': json,
             'Request': Request, 'VERSION': '1.1.23.106',
             'now_iso': lambda: '2000-01-01T00:00:00+00:00'}
exec(compile(ast.Module(body=selected, type_ignores=[]), str(SOURCE), 'exec'), namespace)


class MemoryPath:
    def __init__(self, name):
        self.name = name

    def __truediv__(self, other):
        return MemoryPath(self.name + '/' + str(other))

    def __str__(self):
        return self.name

    def mkdir(self, **kwargs):
        pass

    def write_bytes(self, raw):
        raise AssertionError('No completed ZIP should reach the memory destination')


class FakeResponse:
    def __init__(self, client, stage):
        self.client = client
        self.stage = stage

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self):
        self.client.trace.append(self.stage + ':read')
        if self.client.failure == self.stage + '_body':
            raise TimeoutError('The read operation timed out')
        assert self.stage == 'manifest'
        return manifest_raw


class FakeClient:
    def __init__(self, failure):
        self.failure = failure
        self.trace = []

    def open(self, request, timeout):
        stage = 'manifest' if request.full_url.endswith('_manifest.json') else 'zip'
        assert timeout == (30 if stage == 'manifest' else 600)
        self.trace.append(stage + ':open')
        if self.failure == stage + '_open':
            raise TimeoutError('The read operation timed out')
        return FakeResponse(self, stage)


class FakeWorker:
    _execute_worker_self_update = namespace['_execute_worker_self_update']
    _fetch_worker_manifest = namespace['_fetch_worker_manifest']
    _download_url_to_file = namespace['_download_url_to_file']
    _manifest_identity_hash = namespace['_manifest_identity_hash']

    def __init__(self, failure):
        self.client = FakeClient(failure)
        self.node_id = 'local-01'
        self.work_dir = MemoryPath('memory-work')
        self.evidence_dir = MemoryPath('memory-evidence')
        self._runtime_source_hash = EXPECTED_SOURCE
        self._runtime_instance_id = 'synthetic-runtime'
        self.uploads = []
        self.writes = []

    def _local_package_identity(self, force=False):
        return {}

    def _safe_write_json(self, path, value):
        self.writes.append(copy.deepcopy(value))

    def upload_evidence(self, task_id, path, kind):
        self.uploads.append(copy.deepcopy(self.writes[-1]))
        return {'status': 'stored', 'file_id': 'synthetic-evidence-only'}


params = {'manifest_url': 'https://47.239.19.85:18080/api/package/local-worker-client_windows_v1_manifest.json',
          'download_url': 'https://47.239.19.85:18080/api/package/local-worker-client_windows_v1.zip',
          'package_hash': manifest['package_hash'], 'source_hash': manifest['source_hash'],
          'manifest_identity_hash': sha(json.dumps(manifest, sort_keys=True, ensure_ascii=False,
                                                  separators=(',', ':')).encode())}
cases = []
evidence_shapes = []
for failure in ('manifest_open', 'manifest_body', 'zip_open', 'zip_body'):
    worker = FakeWorker(failure)
    result = worker._execute_worker_self_update('synthetic-stage-test', params)
    evidence = worker.uploads[0]
    assert result['status'] == 'failed'
    assert result['summary'] == 'worker_self_update failed target=unknown state=STAGE_FAILED'
    assert evidence['error'] == 'The read operation timed out'
    assert 'target_version' not in evidence
    assert not any(k in evidence for k in ('fetch_stage', 'failure_phase', 'bytes_received'))
    assert not evidence['activation_pending'] and not evidence['restart_after_result']
    evidence_shapes.append(evidence)
    cases.append({'synthetic_failure': failure, 'fake_http_trace': worker.client.trace,
                  'public_summary': result['summary'], 'public_error': evidence['error'],
                  'target_version_present': 'target_version' in evidence,
                  'stage_or_byte_telemetry_present': False})
assert all(view == evidence_shapes[0] for view in evidence_shapes)
print(json.dumps({'observed_at': datetime.now(timezone.utc).isoformat(),
    'source_path': str(SOURCE), 'source_sha256': sha(raw),
    'package_member_matches_authenticated_source': True,
    'actual_methods_executed': [{'name': n.name, 'start': n.lineno, 'end': n.end_lineno} for n in selected],
    'tests_passed': len(cases), 'cases': cases,
    'all_four_raw_public_evidence_objects_identical': True,
    'network_calls': 0, 'filesystem_write_calls': 0,
    'production_cause_reproduced': False, 'production_candidate_created': False,
    'conclusion': 'The existing v106 evidence cannot distinguish manifest/ZIP or open/body timeout.'}, indent=2))
