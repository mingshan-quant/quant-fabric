"""Offline exact V130->V131 stage; never fetch, deploy, dispatch or activate."""
import argparse
import ast
from datetime import datetime, timezone
import fcntl
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
N = HERE.parents[1]
C = N.parent
PUB = C / 'worker-publication'
OLD = PUB / 'targets/v130'
SHARED_SHA = '399306f9d6b5a8288ec7e48adf26554a02d7dfedc7874464ad68d4840330dd9c'
import hashlib
if hashlib.sha256((PUB / 'prepare_publication.py').read_bytes()).hexdigest() != SHARED_SHA:
    raise ValueError('shared_builder_drift')
sys.path.insert(0, str(PUB))
import prepare_publication as shared
sha, enc, read, freeze, require = shared.sha, shared.enc, shared.read, shared.freeze, shared.require
NAME = shared.NAME
BASE = {'archive': '559157b17f913abaa5201363151ebbb246a66696874ed6f08614851912eb41d4',
        'manifest': '1250aa2e4b08c8457ad6eb07f4bfea2fbe43e9035a170d25ee33131b0a692c17',
        'source': '508f789ac3bcf0a0cbb9c47a990bf9b21665680c24652645fbe226ad61e336ed'}
UPSTREAM = {'prepare_v130.py': 'a457d38271b319af779f10e69a3a156669dc664a63c0d13f14f520fcfa203193',
            'publish_worker_v130.py': 'e8bc8ab5f42b4c9718a673dd9a1fcf258ea049681242913acd1db05fcf4b3308',
            'test_frozen130.py': 'ad48a22bc2144197405dca9c9523c60eda7f44a82e656722272150b12e418b8b',
            'test-fixture/worker_dispatch_gate.py': 'e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87'}
HELPER = N / 'export-recovery-analysis/candidate/qf_normal_run_source_recovery.py'
HELPER_SHA = '935235ec103e77b612a25540101c9da2de5b1d11efe2f8657f16ffbd606f6684'
METHODS = HERE.parent / 'candidate/worker_recovery_methods.py'
CAPTURE = N / 'export-parser-analysis/source-capture-candidate'
CAPTURE_PINS = {'local_worker_client.py': '5044977278bd6f860449348af2aad2c9862dd74118d2cf4e5e3b874858e86ece',
                'qf_native_execution_artifact.py': '9dbbc4140fac2dbcfb8eaad2cc968f9b1fa01d1766609a85257dcd83ef33331c'}
HANDOFF = CAPTURE.parent / 'HANDOFF.json'
CAPABILITY = 'freqtrade_normal_run_source_recovery_v2'
ADDED = 'qf_normal_run_source_recovery.py'
METHOD = '_execute_normal_run_source_recovery'
BRANCH = "        if params.get('schema_version') == 'normal_run_source_recovery_request_v2':\n            return self._execute_normal_run_source_recovery(task_id, params, task)\n"


def splice(source, methods):
    tree, supplied = ast.parse(source), ast.parse(methods)
    require(len(supplied.body) == 1 and isinstance(supplied.body[0], ast.ClassDef)
            and supplied.body[0].name == 'RecoveryMethods', 'methods_class')
    body = supplied.body[0].body
    require(len(body) == 1 and isinstance(body[0], ast.FunctionDef)
            and body[0].name == METHOD and not body[0].decorator_list, 'methods_scope')
    worker = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker']
    require(len(worker) == 1, 'unique_worker')
    functions = {n.name: n for n in worker[0].body if isinstance(n, ast.FunctionDef)}
    require(METHOD not in functions, 'method_already_exists')
    old = functions['_execute_freqtrade_original_export_recovery']
    caps = functions['capabilities']
    lists = [n for n in caps.body if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == 'static_capabilities' for t in n.targets)]
    require(len(lists) == 1 and isinstance(lists[0].value, ast.List), 'static_capability_list')
    version = [n for n in tree.body if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == 'VERSION' for t in n.targets)]
    require(len(version) == 1 and version[0].value.value == '1.1.23.130', 'base_version')
    lines = source.decode().splitlines(keepends=True)
    method_lines = methods.decode().splitlines(keepends=True)
    method_text = ''.join(method_lines[body[0].lineno-1:body[0].end_lineno]).rstrip() + '\n'
    require(method_text.startswith('    def '), 'method_indentation')
    changes = [(old.body[0].lineno-1, old.body[0].lineno-1, BRANCH),
               (worker[0].end_lineno, worker[0].end_lineno, '\n' + method_text),
               (lists[0].value.lineno, lists[0].value.lineno, '            '+repr(CAPABILITY)+',\n'),
               (version[0].lineno-1, version[0].end_lineno, 'VERSION = "1.1.23.131"\n')]
    for start, end, replacement in sorted(changes, reverse=True):
        lines[start:end] = [replacement]
    result = ''.join(lines).encode()
    compile(result, 'local_worker_client.py', 'exec')
    return result


class Shift(ast.NodeTransformer):
    def visit_Constant(self, node):
        mapping = {129: 130, 130: 131}
        if type(node.value) is int and node.value in mapping:
            node.value = mapping[node.value]
        elif isinstance(node.value, str):
            node.value = ''.join(s if re.fullmatch('[0-9a-f]{64}', s) else
                re.sub('129|130', lambda m: str(mapping[int(m.group())]), s)
                for s in re.split('([0-9a-f]{64})', node.value))
        return node


def derive(raw, tests, pins, receipt_sha):
    tree = Shift().visit(ast.parse(raw))
    tree = shared.Pins({130: BASE, 131: pins}, receipt_sha).visit(tree)
    ast.fix_missing_locations(tree)
    publisher = ast.unparse(tree) + '\n'
    old_guard = "set(new.members) == set(current.members) and {n for n in current.members if current.members[n] != new.members[n]} == {CLIENT, 'deepseek_harness_canary.py', 'qf_research_profile_guard.mjs', 'qf_research_profile_pins.json'}"
    new_guard = "set(new.members) == set(current.members) | {'qf_normal_run_source_recovery.py'} and {n for n in current.members if current.members[n] != new.members[n]} == {CLIENT, 'qf_native_execution_artifact.py'}"
    require(publisher.count(old_guard) == 1, 'publisher_inventory_guard')
    publisher = publisher.replace(old_guard, new_guard)
    count = "len(release.members) == receipt['package_members'] == 28"
    require(publisher.count(count) == 1, 'publisher_count_guard')
    publisher = publisher.replace(count, count.replace('28', '29'))
    tests = tests.decode().replace('import publish_worker_v130 as pub', 'import publish_worker_v131 as pub')
    tree = Shift().visit(ast.parse(tests))
    ast.fix_missing_locations(tree)
    tests = ast.unparse(tree) + '\n'
    require(tests.count("self.assertEqual(result['members'], 28)") == 1, 'test_count_guard')
    tests = tests.replace("self.assertEqual(result['members'], 28)", "self.assertEqual(result['members'], 29)")
    tests = tests.replace("added = self.source / 'qf_research_profile_guard.mjs'", "added = self.source / 'qf_normal_run_source_recovery.py'")
    compile(publisher, 'publish_worker_v131.py', 'exec')
    compile(tests, 'test_frozen131.py', 'exec')
    return publisher.encode(), tests.encode()


def prepare(methods_sha):
    require(re.fullmatch('[0-9a-f]{64}', methods_sha or ''), 'explicit_methods_pin_required')
    inputs = {OLD / name: read(OLD / name) for name in UPSTREAM}
    for name, expected in UPSTREAM.items():
        require(sha(inputs[OLD / name]) == expected, 'upstream_drift:'+name)
    inputs[METHODS] = read(METHODS)
    inputs[HELPER] = read(HELPER)
    inputs[HANDOFF] = read(HANDOFF)
    handoff = json.loads(inputs[HANDOFF])
    require(handoff['passed'] is True and handoff['activity']['production_changes'] == 0
            and handoff['activity']['acceptance'] is False, 'capture_handoff_status')
    for name, pin in CAPTURE_PINS.items():
        path = CAPTURE/name
        inputs[path] = read(path)
        require(sha(inputs[path]) == pin, 'capture_source_pin:'+name)
        require(any(row['path'] == str(path) and row['sha256'] == pin
                    for row in handoff['files_changed']), 'capture_handoff_binding:'+name)
    for name in ('results.json', 'source-capture-results.json'):
        path = CAPTURE.parent/name
        inputs[path] = read(path)
        require(any(row['path'] == str(path) and row['sha256'] == sha(inputs[path])
                    for row in handoff['files_changed']), 'capture_test_receipt:'+name)
    require(sha(inputs[METHODS]) == methods_sha, 'methods_CAS')
    require(sha(inputs[HELPER]) == HELPER_SHA, 'helper_CAS')
    decoder = shared.module(OLD / 'publish_worker_v130.py')
    old = decoder.staged_release(OLD / 'stage-v130')
    require(len(old.members) == 28 and decoder.PINS[130] == BASE, 'frozen_base_identity')
    members = dict(old.members)
    members['local_worker_client.py'] = splice(inputs[CAPTURE/'local_worker_client.py'], inputs[METHODS])
    members['qf_native_execution_artifact.py'] = inputs[CAPTURE/'qf_native_execution_artifact.py']
    members[ADDED] = inputs[HELPER]
    require(len(members) == 29 and set(members) == set(old.members) | {ADDED}, 'exact_29_members')
    require({n for n in old.members if members[n] != old.members[n]} == set(CAPTURE_PINS), 'exact_two_changes')
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, raw in sorted(members.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 20, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, raw)
    zipped = output.getvalue()
    manifest = json.loads(old.manifest)
    for key in ('worker_version', 'current_worker_version'):
        manifest[key] = 'V1.1.23.131'
    manifest['manifest_id'] = NAME + '_V1.1.23.131'
    manifest['updated_at'] = manifest['generated_at'] = '2026-09-20T05:56:00+00:00'
    manifest['package_hash'] = manifest['zip_sha256'] = sha(zipped)
    manifest['package_size_bytes'] = len(zipped)
    manifest['source_hash'] = sha(members['local_worker_client.py'])
    manifest['files'] = [{'path': name, 'sha256': sha(raw)} for name, raw in sorted(members.items())]
    for key in ('capabilities', 'runtime_capabilities', 'routing_capabilities'):
        require(isinstance(manifest[key], list) and CAPABILITY not in manifest[key], 'base_capabilities')
        manifest[key] = [*manifest[key], CAPABILITY]
    if 'freqtrade_original_export_recovery' not in manifest['supported_task_types']:
        manifest['supported_task_types'].append('freqtrade_original_export_recovery')
    manifest['based_on_local_release'] = {'version': '1.1.23.130', **BASE}
    manifest['rollback'] = {'base': {'version': '1.1.23.130', **BASE},
        'scope': 'Hub desired package before activation only; Windows reverse activation not proved'}
    manifest['independent_package_acceptance'] = False
    manifest['publication_artifact_provenance'] = {'role': 'FORMAL_IMMUTABLE_RELEASE_SPECIFICATION',
        'scope': 'NORMAL_RUN_SOURCE_CUSTODY_ONLY_NO_ECONOMIC_RERUN',
        'publication_and_activation_state_is_external': True,
        'methods_sha256': methods_sha, 'helper_sha256': HELPER_SHA, 'base_manifest_sha256': BASE['manifest'],
        'source_capture_pins': CAPTURE_PINS, 'source_capture_handoff_sha256': sha(inputs[HANDOFF])}
    manifest['normal_run_source_recovery_v2'] = {'schema': 'normal_run_source_recovery_request_v2',
        'task_type': 'freqtrade_original_export_recovery', 'capability': CAPABILITY,
        'historical_v1_unchanged': True, 'source_only': True, 'economic_rerun': False,
        'independent_acceptance': False}
    formal = enc(manifest) + b'\n'
    pins = {'archive': sha(zipped), 'manifest': sha(formal), 'source': manifest['source_hash']}
    decoder.decode_release(zipped, formal, 131, pins)
    receipt = {'schema_version': 'worker_publication_stage_receipt_v1', 'target_version': '1.1.23.131',
        'base_pins': BASE, 'source_sha256': pins['source'], 'package_sha256': pins['archive'],
        'manifest_sha256': pins['manifest'], 'manifest_identity_sha256': sha(enc(manifest)),
        'package_members': 29, 'base_members': 28, 'changed_members': sorted(CAPTURE_PINS),
        'added_members': [ADDED], 'methods_sha256': methods_sha, 'helper_sha256': HELPER_SHA,
        'production_writes': 0, 'publication_performed': False, 'activation_performed': False,
        'independent_acceptance': False}
    cas = enc(receipt) + b'\n'
    publisher, tests = derive(inputs[OLD/'publish_worker_v130.py'], inputs[OLD/'test_frozen130.py'], pins, sha(cas))
    for path, raw in inputs.items():
        require(read(path) == raw, 'input_changed:'+path.name)
    require(decoder.staged_release(OLD/'stage-v130').archive == old.archive, 'base_changed')
    for name, raw in old.files().items():
        freeze(HERE/'base-v130'/name, raw)
    for name, raw in members.items():
        freeze(HERE/'stage-v131'/name, raw)
    for name, raw in [(NAME+'_v131.zip', zipped), (NAME+'_v131_manifest.json', formal), ('CAS_RECEIPT.json', cas)]:
        freeze(HERE/'stage-v131'/name, raw)
    freeze(HERE/'publish_worker_v131.py', publisher)
    freeze(HERE/'test_frozen131.py', tests)
    freeze(HERE/'test-fixture/worker_dispatch_gate.py', inputs[OLD/'test-fixture/worker_dispatch_gate.py'])
    freeze(HERE/'candidate-custody/worker_recovery_methods.py', inputs[METHODS])
    for name in ('HANDOFF.json', 'results.json', 'source-capture-results.json'):
        freeze(HERE/'candidate-custody'/name, inputs[CAPTURE.parent/name])
    result = {'status': 'LOCAL_STAGE_READY_NOT_PUBLISHED', **receipt, 'target': pins,
        'publisher_sha256': sha(publisher), 'tests_sha256': sha(tests), 'cas_receipt_sha256': sha(cas),
        'upstream_pins': UPSTREAM, 'prepare_sha256': sha(read(Path(__file__))),
        'wrapper_behavior_tests_owned_by': 'Main', 'worker_activation_proved': False}
    freeze(HERE/'preparation-receipt.json', enc(result)+b'\n')
    return result


def test_and_deliver(methods_sha):
    prepared = prepare(methods_sha)
    runs = []
    for label, args in [('stage', ['publish_worker_v131.py', '--action', 'validate-stage', '--stage', str(HERE/'stage-v131')]),
                        ('normal', ['test_frozen131.py']), ('optimized', ['-O', 'test_frozen131.py']),
                        ('adaptation', ['test_package131.py']), ('adaptation-optimized', ['-O', 'test_package131.py'])]:
        process = subprocess.run([sys.executable, '-B', *args], cwd=HERE, capture_output=True, timeout=180,
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'TMPDIR': str(HERE)})
        freeze(HERE/(label+'.stdout.txt'), process.stdout)
        freeze(HERE/(label+'.stderr.txt'), process.stderr)
        runs.append({'name': label, 'exit_code': process.returncode,
            'stdout_sha256': sha(process.stdout), 'stderr_sha256': sha(process.stderr)})
        require(process.returncode == 0, label+':'+process.stderr.decode()[-2000:])
    for name, expected in UPSTREAM.items():
        require(sha(read(OLD/name)) == expected, 'upstream_changed')
    require(sha(read(METHODS)) == methods_sha and sha(read(HELPER)) == HELPER_SHA, 'candidate_changed')
    for name, pin in CAPTURE_PINS.items():
        require(sha(read(CAPTURE/name)) == pin, 'capture_changed')
    result = {'schema_version': 'worker131_local_delivery_v1', 'status': 'TESTED_READY_FOR_MAIN_NO_DEPLOYMENT',
        'preparation': prepared, 'tests': runs, 'production_writes': 0, 'network_calls': 0,
        'model_calls': 0, 'economic_attempts': 0, 'tasks_dispatched': 0,
        'independent_acceptance': False, 'activation_performed': False,
        'rollback_scope': 'Inherited isolated Hub CAS and original updater tests; no Windows activation proof',
        'artifacts': {str(p.relative_to(HERE)): sha(read(p)) for p in sorted(HERE.rglob('*'))
                      if p.is_file() and p.name != 'delivery-staged-v131.json' and not p.name.startswith('.')}}
    freeze(HERE/'delivery-staged-v131.json', enc(result)+b'\n')
    return {'delivery': str(HERE/'delivery-staged-v131.json'), 'sha256': sha(enc(result)+b'\n'), 'target': prepared['target']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['prepare', 'stage-test'])
    parser.add_argument('--methods-sha256', required=True)
    args = parser.parse_args()
    fd = os.open(HERE/'.input-collection.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        require(os.fstat(fd).st_uid == os.getuid() and os.fstat(fd).st_nlink == 1, 'foreign_collection_lock')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print(json.dumps((prepare if args.operation == 'prepare' else test_and_deliver)(args.methods_sha256), sort_keys=True))
    finally:
        os.close(fd)
