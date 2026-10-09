"""Builder isolated checks only; never creates a real reviewer signature."""
import ast
import contextlib
import ctypes
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.dont_write_bytecode = True
shutil._use_fd_functions = False
OUT = Path(__file__).resolve().parent
ROOT = OUT / 'tests-evidence'
BASE = OUT.parent / 'worker160-candidate'
REPO = OUT.parent.parent / 'r72-research-continuation-20261002/main-docs'
ROOT.mkdir(exist_ok=True)
sha = lambda b: hashlib.sha256(b).hexdigest()
AUDIT = {'outside_write_attempts': [], 'forbidden_runtime_attempts': []}
CASES, OLD_CASES = [], []
# Reuse the already reviewed write/network/process guard, not the review verdict.
tree = ast.parse((OUT.parent / 'worker156/review/run_review.py').read_bytes())
for name in ('audit', 'load_module', 'archive'):
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    if name == 'archive':
        continue
    exec(compile(ast.Module(body=[node], type_ignores=[]), 'reused160_test_guard', 'exec'), globals())
sys.addaudithook(audit)
(ROOT / 'scratch').mkdir(exist_ok=True)
tempfile.tempdir = str((ROOT / 'scratch').resolve())

def save(name, obj):
    (ROOT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')

def redact(s):
    return s.replace(str(OUT), '$CANDIDATE').replace(str(REPO), '$REPO')

started = datetime.now(timezone.utc).isoformat()
build = json.loads((OUT / 'build.json').read_bytes())
blobs = {}
for version in ('160', '161'):
    directory = BASE if version == '160' else OUT
    for kind, suffix in (('zip', '.zip'), ('manifest', '_manifest.json')):
        blobs[version + '_' + kind] = (directory / ('local-worker-client_windows_v1.1.23.' + version + suffix)).read_bytes()
template_raw = (OUT / 'publish_worker161.py').read_bytes()
assert sha(template_raw) == build['publisher_sha256']
assert sha(blobs['161_zip']) == build['package_sha256']
assert sha(blobs['161_manifest']) == build['manifest_sha256']
assert sha(blobs['160_zip']) == build['baseline_package_sha256']
assert sha(blobs['160_manifest']) == build['baseline_manifest_sha256']
assert not (OUT / 'review/results.json').exists()
sys.path.insert(0, str(OUT / 'runtime/worker'))
import qf_windows_private_maintenance as preflight
import qf_factory_maintenance_snapshot as snapshot
manifest = json.loads(blobs['161_manifest'])
assert manifest['windows_private_maintenance'] == preflight.SCOPE
assert manifest['factory_maintenance_snapshot'] == snapshot.SCOPE
for name, digest in build['source_pins'].items():
    assert sha((OUT / 'runtime/worker' / name).read_bytes()) == digest

tests = ROOT / 'tests'
tests.mkdir(exist_ok=True)
sys.path.insert(0, str(tests))
sources = [(OUT / 'cloud/tests/test_acl_observation.py', 'test_acl_observation.py')]
modules = []
test_pins = []
for source, name in sources:
    raw = source.read_bytes()
    test_pins.append({'file': name, 'sha256': sha(raw)})
    modules.append(load_module(name[:-3], source))
suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in modules)
stream = io.StringIO()
# Python 3.13 omits empty AST fields by default; Cloud pins use the 3.12 form.
original_ast_dump = ast.dump
def pinned_ast_dump(node, **kwargs):
    if sys.version_info >= (3, 13):
        kwargs.setdefault('show_empty', True)
    return original_ast_dump(node, **kwargs)
with mock.patch.object(ast, 'dump', pinned_ast_dump):
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
(ROOT / 'unit-output.txt').write_text(redact(stream.getvalue()))
save('unit-summary.json', {'count': result.testsRun, 'failures': len(result.failures),
                          'errors': len(result.errors), 'pins': test_pins})
assert result.wasSuccessful(), 'ISOLATED_UNIT_FAILURE'

client = (OUT / 'runtime/worker/local_worker_client.py').read_bytes()
method = next(n for n in ast.walk(ast.parse(client)) if isinstance(n, ast.FunctionDef)
              and n.name == '_execute_worker_system_observability')
ns = {'VERSION': '1.1.23.161'}
exec(compile(ast.Module(body=[method], type_ignores=[]), 'fixed_dispatcher161', 'exec'), ns)
worker = SimpleNamespace(node_id='local-01', _runtime_instance_id='synthetic161',
    _runtime_source_hash=build['source_hash'], _finalize_light_evidence=lambda t,k,r:r)
typed = []
for contract in (None, '', False, 0, [], {},
                 'qf-windows-private-preflight-20261009-v3',
                 'qf-windows-private-preflight-20261009-v7',
                 'qf-windows-private-preflight-20261008-v2',
                 'qf-factory-maintenance-snapshot-20261008-v2'):
    with (mock.patch.object(snapshot, 'run_snapshot', side_effect=AssertionError('unexpected')),
          mock.patch.object(preflight, 'run_preflight', side_effect=AssertionError('unexpected'))):
        output = ns[method.name](worker, 'synthetic', {'maintenance_contract': contract})
    assert output['first_cause'] == 'unknown_maintenance_contract'
    assert output['legacy_fallthrough_allowed'] is False and not output['engine_started']
    typed.append({'contract': contract, 'result': output['first_cause']})
payload = json.loads((OUT / build['payload']['filename']).read_bytes())
assert sha((OUT / build['payload']['filename']).read_bytes()) == build['payload']['sha256']
assert payload['task_id'] == preflight.TASK_ID and preflight.TASK_ID.endswith('-008')
assert payload['require_worker_version'] == '1.1.23.161'
assert payload['params']['maintenance_contract'] == preflight.CONTRACT
assert not list(OUT.glob('*snapshot-003.json'))
assert len(list(OUT.glob('*preflight-008.json'))) == 1
for helper, function in ((preflight, 'run_preflight'), (snapshot, 'run_snapshot')):
    with mock.patch.object(helper, function, return_value={'status_ok': False, 'fixture': 'NOT_NATIVE'}) as call:
        output = ns[method.name](worker, helper.TASK_ID, {'maintenance_contract': helper.CONTRACT})
    call.assert_called_once_with(helper.TASK_ID, {'maintenance_contract': helper.CONTRACT}, worker=worker)
    assert output['worker_version'] == '1.1.23.161' and not output['engine_started']
    typed.append({'contract': helper.CONTRACT, 'result': 'exact_dispatch_only_no_native'})
for task_id, params, reason in (
    (preflight.TASK_ID.replace('-008', '-007'), payload['params'], 'fixed_task_required'),
    (preflight.TASK_ID, dict(payload['params'], maintenance_contract='qf-windows-private-preflight-20261009-v3'), 'fixed_params_required'),
    (preflight.TASK_ID, dict(payload['params'], no_model_call=False), 'literal_true_guards_required')):
    with (mock.patch.object(preflight.platform, 'system', return_value='Windows'),
          mock.patch.object(preflight, '_claim', side_effect=AssertionError('must_not_reach_claim'))):
        output = preflight.run_preflight(task_id, params, worker=worker)
    assert output['first_cause'] == reason and not output['status_ok']
    typed.append({'task_id': task_id, 'result': reason})
save('typed-and-identity-cases.json', typed)

TEMPLATE = OUT / 'publish_worker161.py'
pub = load_module('publisher161_ISOLATED_ONLY', TEMPLATE)
assert (pub.NEW_ZIP, pub.NEW_MANIFEST, pub.NEW_SOURCE) == (
    build['package_sha256'], build['manifest_sha256'], build['source_hash'])
assert (pub.OLD_ZIP, pub.OLD_MANIFEST, pub.OLD_SOURCE) == (
    sha(blobs['160_zip']), sha(blobs['160_manifest']), json.loads(blobs['160_manifest'])['source_hash'])
assert not any(x in template_raw for x in (b'1.1.23.159', b'idle159', b'worker159', b'qf160-r1-next'))
function_raw = (BASE / 'tests-evidence/reused160-simulate.py').read_bytes()
function = function_raw.decode()
changes = {'1.1.23.160': '1.1.23.161', '1.1.23.159': '1.1.23.160', '1.1.23.156': '1.1.23.159',
           '160_': '161_', '159_': '160_', 'zip_is160': 'zip_is161',
           'manifest_is160': 'manifest_is161', 'old156_baseline': 'old159_baseline'}
pattern = re.compile('|'.join(re.escape(k) for k in sorted(changes, key=len, reverse=True)))
function = pattern.sub(lambda m: changes[m[0]], function)
# Hash inventories retain crash evidence; avoid three redundant archive copies.
function = function.replace('            shutil.copytree(root, retained)', '            retained = None')
(ROOT / 'reused161-simulate.py').write_text(function)
exec(compile(function, 'isolated_publisher_simulator', 'exec'), globals())
selected = ['control', 'initial_busy', 'missing_generation', 'package_lock_busy', 'cycle_lock_busy',
    'canonical_drift_during_stage', 'candidate_stage_drift', 'failure_mid_publication',
    'unqualified_review', 'published_named_valid']
outputs = {kind: simulate(kind) for kind in selected}
assert outputs['control']['error'] is None and outputs['control']['zip_is161'] and outputs['control']['manifest_is161']
for kind in selected[1:7] + ['unqualified_review']:
    assert outputs[kind]['error'] is not None and not outputs[kind]['zip_is161'] and not outputs[kind]['manifest_is161'], kind
assert outputs['failure_mid_publication']['first_hashes']['zip'] == pub.NEW_ZIP
assert outputs['failure_mid_publication']['first_hashes']['manifest'] == pub.OLD_MANIFEST
assert outputs['failure_mid_publication']['rerun_error'] is None and outputs['failure_mid_publication']['manifest_is161']
assert outputs['published_named_valid']['replay_error'] is None
replayed = outputs['published_named_valid']['operations']
assert sum(r['operation']=='replace' and r['destination'].endswith('/local-worker-client_windows_v1.zip') for r in replayed) == 1
assert sum(r['operation']=='replace' and r['destination'].endswith('/local-worker-client_windows_v1_manifest.json') for r in replayed) == 1
assert sum(r['operation']=='link' for r in replayed) == 1
(ROOT / 'publisher-cases.json').write_text(redact(json.dumps(CASES, ensure_ascii=False, indent=2)) + '\n')
save('simulator-provenance.json', {'source_sha256': sha(function_raw), 'transformed_sha256': sha(function.encode()),
    'changes': changes, 'hash_inventory_instead_of_redundant_crash_archives': True})
assert not (OUT / 'review/results.json').exists()
assert not (OUT / 'publication.json').exists()
assert not any((ROOT / 'scratch').iterdir())
assert not AUDIT['outside_write_attempts'] and not AUDIT['forbidden_runtime_attempts']
summary = {'started_utc': started, 'finished_utc': datetime.now(timezone.utc).isoformat(),
    'builder_thread': os.environ.get('CODEX_THREAD_ID'), 'role': 'BUILDER_NOT_INDEPENDENT_REVIEWER',
    'unit_tests': result.testsRun, 'unit_errors': len(result.errors), 'unit_failures': len(result.failures),
    'python_version': sys.version, 'ast_empty_fields_compatibility': sys.version_info >= (3, 13),
    'typed_identity_cases': len(typed), 'publisher_isolated_cases': len(CASES),
    'all_assertions_pass': True, 'audit': AUDIT,
    'native_windows_qualified': False, 'real_publisher_executed': False,
    'independent_review_issued': False, 'task_dispatches': 0, 'model_calls': 0,
    'hub_dedup_not_proven_by_isolated_cases': True,
    'pins': {k: build[k] for k in ('package_sha256','manifest_sha256','publisher_sha256','source_hash')}}
save('test-summary.json', summary)
print(json.dumps(summary))
