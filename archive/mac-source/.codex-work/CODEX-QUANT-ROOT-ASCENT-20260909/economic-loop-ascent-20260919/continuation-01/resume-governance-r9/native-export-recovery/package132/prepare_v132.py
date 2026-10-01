"""Offline CAS131->132 preparation. No fetch, deployment or task creation."""
import ast
import fcntl
import hashlib
import importlib.util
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
OLD = HERE.parent/'package131'
N = HERE.parents[1]
PUB = N.parent/'worker-publication'
SHARED_SHA = '399306f9d6b5a8288ec7e48adf26554a02d7dfedc7874464ad68d4840330dd9c'
if hashlib.sha256((PUB/'prepare_publication.py').read_bytes()).hexdigest() != SHARED_SHA:
    raise ValueError('shared_builder_drift')
sys.path.insert(0, str(PUB))
import prepare_publication as shared
sha, enc, read, freeze, require = shared.sha, shared.enc, shared.read, shared.freeze, shared.require
NAME = shared.NAME
BASE = {'archive': '8709d483d6ecf39569e20712db25642fb65db5fa402aa2ac8bebf1dd23e3fda7',
        'manifest': '79debf39de86be1919d3fcfcc5d13a1c6ddef4bde71c63ba0c044d5f07c2ae20',
        'source': '3df64b4d184c3e64b5fe5bc4d22c8067c00d9776082fa7553e230c85218f861c'}
UPSTREAM = {'publish_worker_v131.py': '3e713f035381b4f20d5da5478cb1dcc2d1cea496e89eb9d5a58461c134c7e9e0',
            'test_frozen131.py': 'cc39bb96da4972bc605ce6f5e60f2bd9cc0576c36d505d83969e599ffe7e84aa',
            'test-fixture/worker_dispatch_gate.py': 'e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87'}
CASHFLOW = HERE.parent/'candidate/qf_research_cashflow.py'
CASHFLOW_SHA = 'bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b'


class Shift(ast.NodeTransformer):
    def visit_Constant(self, node):
        mapping = {130: 131, 131: 132}
        if type(node.value) is int and node.value in mapping:
            node.value = mapping[node.value]
        elif isinstance(node.value, str):
            node.value = ''.join(s if re.fullmatch('[0-9a-f]{64}', s) else
                re.sub('130|131', lambda m: str(mapping[int(m.group())]), s)
                for s in re.split('([0-9a-f]{64})', node.value))
        return node


def validate_delta(old, new):
    before, after = ast.parse(old), ast.parse(new)
    previous = {n.name: ast.dump(n) for n in before.body if isinstance(n, ast.FunctionDef)}
    current = {n.name: ast.dump(n) for n in after.body if isinstance(n, ast.FunctionDef)}
    require(set(current) == set(previous) | {'_export_number'}, 'cashflow_function_scope')
    require({n for n in previous if previous[n] != current[n]} == {'_validate_tree'}, 'money_or_contract_changed')
    require(next(n.value.value for n in after.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == 'IMPLEMENTATION_VERSION' for t in n.targets))
            == '1.0.2', 'cashflow_version')
    compile(new, 'qf_research_cashflow.py', 'exec')


def derive(publisher, tests, pins, receipt_sha):
    tree = Shift().visit(ast.parse(publisher))
    tree = shared.Pins({131: BASE, 132: pins}, receipt_sha).visit(tree)
    ast.fix_missing_locations(tree)
    result = ast.unparse(tree)+'\n'
    old_guard = "set(new.members) == set(current.members) | {'qf_normal_run_source_recovery.py'} and {n for n in current.members if current.members[n] != new.members[n]} == {CLIENT, 'qf_native_execution_artifact.py'}"
    new_guard = "set(new.members) == set(current.members) and {n for n in current.members if current.members[n] != new.members[n]} == {CLIENT, 'qf_research_cashflow.py'}"
    require(result.count(old_guard) == 1, 'exact_prior_inventory_guard')
    result = result.replace(old_guard, new_guard)
    test_text = tests.decode().replace('import publish_worker_v131 as pub', 'import publish_worker_v132 as pub')
    tree = Shift().visit(ast.parse(test_text)); ast.fix_missing_locations(tree)
    test_text = ast.unparse(tree)+'\n'
    compile(result, 'publish_worker_v132.py', 'exec')
    compile(test_text, 'test_frozen132.py', 'exec')
    return result.encode(), test_text.encode()


def prepare():
    inputs = {OLD/name: read(OLD/name) for name in UPSTREAM}
    for name, pin in UPSTREAM.items():
        require(sha(inputs[OLD/name]) == pin, 'upstream_drift:'+name)
    inputs[CASHFLOW] = read(CASHFLOW)
    require(sha(inputs[CASHFLOW]) == CASHFLOW_SHA, 'cashflow_pin')
    decoder = shared.module(OLD/'publish_worker_v131.py')
    old = decoder.staged_release(OLD/'stage-v131')
    require(decoder.PINS[131] == BASE and len(old.members) == 29, 'base_identity')
    validate_delta(old.members['qf_research_cashflow.py'], inputs[CASHFLOW])
    members = dict(old.members)
    source = members['local_worker_client.py']
    needle = b'VERSION = "1.1.23.131"'
    require(source.count(needle) == 1, 'unique_version')
    members['local_worker_client.py'] = source.replace(needle, b'VERSION = "1.1.23.132"')
    members['qf_research_cashflow.py'] = inputs[CASHFLOW]
    require(set(members) == set(old.members) and len(members) == 29, 'exact_same_members')
    changed = {n for n in members if members[n] != old.members[n]}
    require(changed == {'local_worker_client.py', 'qf_research_cashflow.py'}, 'exact_two_changes')
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, raw in sorted(members.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 20, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED; info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, raw)
    zipped = output.getvalue()
    manifest = json.loads(old.manifest)
    manifest['worker_version'] = manifest['current_worker_version'] = 'V1.1.23.132'
    manifest['manifest_id'] = NAME+'_V1.1.23.132'
    manifest['generated_at'] = manifest['updated_at'] = '2026-09-20T06:13:00+00:00'
    manifest['package_hash'] = manifest['zip_sha256'] = sha(zipped)
    manifest['package_size_bytes'] = len(zipped)
    manifest['source_hash'] = sha(members['local_worker_client.py'])
    manifest['files'] = [{'path': n, 'sha256': sha(b)} for n, b in sorted(members.items())]
    manifest['based_on_local_release'] = {'version': '1.1.23.131', **BASE}
    manifest['rollback'] = {'base': {'version': '1.1.23.131', **BASE},
        'scope': 'Hub desired package before activation only; Windows reverse activation not proved'}
    manifest['independent_package_acceptance'] = False
    manifest['publication_artifact_provenance'] = {'role': 'FORMAL_IMMUTABLE_RELEASE_SPECIFICATION',
        'publication_and_activation_state_is_external': True, 'base_manifest_sha256': BASE['manifest'],
        'scope': 'BOUNDED_EXPORT_STATISTIC_NUMBERS_UNCHANGED_MONETARY_VALIDATION',
        'cashflow_candidate_sha256': CASHFLOW_SHA}
    manifest['export_statistic_numeric_bound_patch_v102'] = {
        'implementation_version': '1.0.2', 'cashflow_source_sha256': CASHFLOW_SHA,
        'general_export_numbers': {'max_digits': 32, 'min_exponent': -350, 'max_exponent': 24, 'max_abs': '1e24'},
        'monetary_validator_unchanged': True, 'schema_unchanged': True,
        'reason': 'Original retained Freqtrade p_value 4.514436253738811E-21 has exponent -36; analytics are not monetary fields',
        'historical_evidence_unchanged': True, 'economic_rerun': False,
        'no_account_capital_risk_or_research_authority_change': True}
    formal = enc(manifest)+b'\n'
    pins = {'archive': sha(zipped), 'manifest': sha(formal), 'source': manifest['source_hash']}
    decoder.decode_release(zipped, formal, 132, pins)
    receipt = {'schema_version': 'worker_publication_stage_receipt_v1', 'target_version': '1.1.23.132',
        'base_pins': BASE, 'source_sha256': pins['source'], 'package_sha256': pins['archive'],
        'manifest_sha256': pins['manifest'], 'manifest_identity_sha256': sha(enc(manifest)),
        'package_members': 29, 'base_members': 29, 'changed_members': sorted(changed), 'added_members': [],
        'cashflow_candidate_sha256': CASHFLOW_SHA, 'client_change': 'VERSION_LITERAL_ONLY',
        'production_writes': 0, 'publication_performed': False, 'activation_performed': False,
        'independent_acceptance': False, 'parser_behavior_tests_owner': 'Main'}
    cas = enc(receipt)+b'\n'
    publisher, tests = derive(inputs[OLD/'publish_worker_v131.py'], inputs[OLD/'test_frozen131.py'], pins, sha(cas))
    for path, raw in inputs.items():
        require(read(path) == raw, 'input_changed:'+path.name)
    require(decoder.staged_release(OLD/'stage-v131').archive == old.archive, 'base_changed')
    for name, raw in old.files().items():
        freeze(HERE/'base-v131'/name, raw)
    for name, raw in members.items():
        freeze(HERE/'stage-v132'/name, raw)
    for name, raw in [(NAME+'_v132.zip', zipped), (NAME+'_v132_manifest.json', formal), ('CAS_RECEIPT.json', cas)]:
        freeze(HERE/'stage-v132'/name, raw)
    freeze(HERE/'publish_worker_v132.py', publisher)
    freeze(HERE/'test_frozen132.py', tests)
    freeze(HERE/'test-fixture/worker_dispatch_gate.py', inputs[OLD/'test-fixture/worker_dispatch_gate.py'])
    result = {'status': 'LOCAL_STAGE_READY_NOT_PUBLISHED', **receipt, 'target': pins,
        'publisher_sha256': sha(publisher), 'tests_sha256': sha(tests), 'cas_receipt_sha256': sha(cas),
        'upstream_pins': UPSTREAM, 'prepare_sha256': sha(read(Path(__file__)))}
    freeze(HERE/'preparation-receipt.json', enc(result)+b'\n')
    return result


def main():
    prepared = prepare(); runs = []
    for name, args in [('stage', ['publish_worker_v132.py', '--action', 'validate-stage', '--stage', str(HERE/'stage-v132')]),
                        ('normal', ['test_frozen132.py']), ('optimized', ['-O', 'test_frozen132.py']),
                        ('delta', ['test_delta132.py']), ('delta-optimized', ['-O', 'test_delta132.py'])]:
        result = subprocess.run([sys.executable, '-B', *args], cwd=HERE, capture_output=True, timeout=180,
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'TMPDIR': str(HERE)})
        freeze(HERE/(name+'.stdout.txt'), result.stdout); freeze(HERE/(name+'.stderr.txt'), result.stderr)
        runs.append({'name': name, 'exit_code': result.returncode,
            'stdout_sha256': sha(result.stdout), 'stderr_sha256': sha(result.stderr)})
        require(result.returncode == 0, name+':'+result.stderr.decode()[-2400:])
    for name, pin in UPSTREAM.items():
        require(sha(read(OLD/name)) == pin, 'upstream_changed')
    require(sha(read(CASHFLOW)) == CASHFLOW_SHA, 'candidate_changed')
    delivery = {'schema_version': 'worker132_local_delivery_v1', 'status': 'TESTED_READY_FOR_MAIN_NO_DEPLOYMENT',
        'preparation': prepared, 'tests': runs, 'production_writes': 0, 'network_calls': 0,
        'model_calls': 0, 'economic_attempts': 0, 'tasks_dispatched': 0,
        'independent_acceptance': False, 'activation_performed': False,
        'rollback_scope': 'Inherited isolated Hub CAS and original updater tests; no Windows activation proof',
        'artifacts': {str(p.relative_to(HERE)): sha(read(p)) for p in sorted(HERE.rglob('*'))
                      if p.is_file() and p.name != 'delivery-staged-v132.json' and not p.name.startswith('.')}}
    raw = enc(delivery)+b'\n'; freeze(HERE/'delivery-staged-v132.json', raw)
    return {'delivery': str(HERE/'delivery-staged-v132.json'), 'sha256': sha(raw),
        'target': prepared['target'], 'publisher_sha256': prepared['publisher_sha256'],
        'manifest_identity_sha256': prepared['manifest_identity_sha256'], 'cas_receipt_sha256': prepared['cas_receipt_sha256']}


if __name__ == '__main__':
    fd = os.open(HERE/'.input-collection.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        require(os.fstat(fd).st_uid == os.getuid() and os.fstat(fd).st_nlink == 1, 'foreign_collection_lock')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print(json.dumps(main(), sort_keys=True))
    finally:
        os.close(fd)
