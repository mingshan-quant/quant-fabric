"""Exact three-member diagnostic successor: local build/stage only, no publication."""
import argparse
import ast
from datetime import datetime, timezone
import fcntl
import hashlib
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
PUB = HERE.parents[1]
C = PUB.parent
sys.path.insert(0, str(PUB))
import prepare_publication as shared

NAME = shared.NAME
BASE = {
    'archive': 'a045705848bb4250de8e72674e15e8b3fcb6b274861f514b4747e5eff83853fc',
    'manifest': 'd496a3ae47acd6684902a5f019e0475a34c32b1415116a69edf90981e273dd9d',
    'source': 'da6e0f4592758acc5d9412d751b3d265a4c6e62890bf9c800595b0d90d297dbc',
}
MEMBERS = {
    'deepseek_harness_canary.py': 'bd3c34d67ec1845ea59b1b7e9864ca6ed03fb9f97fabde1a2904f84e2d5391dc',
    'local_worker_client.py': '68a69138905689e2f034240d20336f24e3be31e204b0bde2d7790d052d00d2fe',
    'qf_research_profile_guard.mjs': '8f1ad197f1a553cd374788e1dc818e7706ddfb067d25a2d2651bbe3f15fcfdff',
}
PINS_SHA = '62077563b723748d6458a6f252d583c60f406a0dade1e81f58a7ba834e65b34e'
PREPARE126_SHA = 'bbda0991bba83470b7651e98eb2d1d5b28d94ab0b5bcf53b5e6bf24d72cf1169'
PUBLISH126_SHA = '9abe7566412f938888aaae84cf9f438239fa8510aa69f73e3fadc2f879f23d45'
TEST126_SHA = 'a6ce076b7b2947f2e0a140aad973aefa6ec7562ba3cb340f01e8f836411a2f62'
sha, enc, read, freeze, require = shared.sha, shared.enc, shared.read, shared.freeze, shared.require


class Successor(ast.NodeTransformer):
    """Mechanical version shift without altering hexadecimal identity values."""
    def visit_Constant(self, node):
        if type(node.value) is int and node.value in (125, 126):
            node.value += 1
        elif isinstance(node.value, str):
            node.value = ''.join(part if re.fullmatch('[0-9a-f]{64}', part) else
                                 re.sub('125|126', lambda m: str(int(m.group())+1), part)
                                 for part in re.split('([0-9a-f]{64})', node.value))
            node.value = node.value.replace('04478ba9c514ef708a893ebdfa5945f8c80120b778247dc5a4c2638d61884db3', PUBLISH126_SHA)
            node.value = node.value.replace('80edcc5a617a329442a96169318425fb997dadd8f8c3dfce44949a647cdb31d2', TEST126_SHA)
            node.value = node.value.replace('worker127-repair', 'worker127-diagnostic')
            node.value = node.value.replace('MODEL_TRANSPORT_REPAIR_PROOF_PENDING', 'MODEL_FREE_FULL_PUBLIC_PIN_AUDIT')
        return node


def adapted():
    original = read(PUB/'targets/v126/prepare_v126.py')
    require(sha(original) == PREPARE126_SHA, 'retained126_adapter_drift')
    tree = Successor().visit(ast.parse(original))
    ast.fix_missing_locations(tree)
    ns = {'__name__': 'adapted127', '__file__': str(HERE/'prepare_v127.py')}
    exec(compile(tree, '<mechanical-126-to-127-adapter>', 'exec'), ns)
    ns['BASE'] = dict(BASE)
    ns['CHANGED'] = set(MEMBERS)
    ns['Versions'] = Successor
    ns['closure_proof'] = closure_proof
    original_publisher = ns['publisher_source']

    def publisher_source(pins, receipt_sha):
        raw = original_publisher(pins, receipt_sha).decode()
        old = "== {CLIENT, 'deepseek_harness_canary.py'}"
        require(raw.count(old) == 1, 'exact_changed_guard_shape')
        raw = raw.replace(old, "== {CLIENT, 'deepseek_harness_canary.py', 'qf_research_profile_guard.mjs'}")
        compile(raw, 'publish_worker_v127.py', 'exec')
        return raw.encode()

    ns['publisher_source'] = publisher_source
    return ns


def test_inputs():
    paths = [C/'worker127-closure-proof.json',
             C/'worker127-integration-tests/results.json',
             C/'worker127-integration-tests/public-audit-results.json',
             C/'worker127-integration-tests/official-runtime-results.json']
    raws = [read(p) for p in paths]
    proof, python_tests, audit, official = map(json.loads, raws)
    require(proof.get('passed') is True and proof.get('tests') == 78
            and proof.get('model_calls') == 0, 'closure_status')
    for key, name in [('helper_sha256', 'deepseek_harness_canary.py'),
                      ('client_sha256', 'local_worker_client.py'),
                      ('guard_sha256', 'qf_research_profile_guard.mjs')]:
        require(proof.get(key) == MEMBERS[name], 'closure_member_pin:'+name)
    require(python_tests.get('tests') == 78 and python_tests.get('failures') == 0
            and python_tests.get('errors') == 0 and python_tests.get('paid_calls') == 0,
            'python_tests_not_passing')
    require(len(audit['cases']) == 5 and all(x['passed'] is True for x in audit['cases'])
            and audit['model_calls'] == 0 and audit['network_calls'] == 0, 'public_audit_tests')
    require(official.get('exit_code') == 0, 'official_runtime_tests_exit')
    result_line = [line for line in official['stderr'].splitlines() if line.startswith('QF_NATIVE_TEST_RESULT ')]
    require(len(result_line) == 1, 'official_runtime_summary_absent')
    result = json.loads(result_line[0].split(' ', 1)[1])
    require(result['status'] == 'PASS' and len(result['summary']) == 7
            and result['paid_model_calls'] == 0, 'official_runtime_tests_not_passing')
    return paths, raws, proof


def closure_proof(root, receipt, members):
    paths, raws, proof = test_inputs()
    require(receipt.get('builder_tests') == proof, 'closure_receipt_binding')
    require(receipt.get('builder_test_refs') == [
        {'path': str(p.relative_to(C)), 'sha256': sha(raw)} for p, raw in zip(paths, raws)],
        'closure_test_refs_binding')
    require(all(sha(members[k]) == v for k, v in MEMBERS.items()), 'closure_source_binding')
    for p, raw in zip(paths, raws):
        freeze(HERE/'candidate-custody'/p.name, raw)
    return paths[0], raws[0], paths[1], raws[1]


def build_candidate():
    source = C/'worker127-diagnostic'
    target = source/'release127'
    ns = adapted()
    old = ns['decoder']().current_release(HERE/'base-v126', 126)
    members = {name: read(source/name) for name in old.members}
    require({n for n in members if members[n] != old.members[n]} == set(MEMBERS), 'exact_three_member_diff')
    require(all(sha(members[k]) == v for k, v in MEMBERS.items()), 'source_pins')
    require(sha(members['qf_research_profile_pins.json']) == PINS_SHA, 'reviewed_pins_unchanged')
    paths, raws, proof = test_inputs()
    for name, raw in members.items():
        if name.endswith('.py'):
            compile(raw, name, 'exec')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        for name, raw in sorted(members.items()):
            item = zipfile.ZipInfo(name, (2026, 9, 19, 0, 0, 0))
            item.compress_type = zipfile.ZIP_DEFLATED
            item.external_attr = 0o100644 << 16
            z.writestr(item, raw)
    archive = buffer.getvalue()
    manifest_path = target/(NAME+'_v127_manifest.json')
    stamp = (json.loads(read(manifest_path))['generated_at'] if manifest_path.exists()
             else datetime.now(timezone.utc).isoformat())
    manifest = json.loads(old.manifest)
    manifest.update(worker_version='V1.1.23.127', current_worker_version='V1.1.23.127',
                    manifest_id=NAME+'_V1.1.23.127', generated_at=stamp, updated_at=stamp,
                    source_hash=MEMBERS['local_worker_client.py'], package_hash=sha(archive),
                    zip_sha256=sha(archive), package_size_bytes=len(archive),
                    files=[{'path': n, 'sha256': sha(b)} for n, b in sorted(members.items())],
                    based_on_local_release=dict(BASE, version='1.1.23.126'),
                    candidate_status='LOCAL_FROZEN_REPAIR_CANDIDATE', published=False,
                    rollback={'scope': 'formal126 Hub package recovery; Windows reverse activation unproven',
                              'base': dict(BASE, version='1.1.23.126')})
    manifest.pop('publication_artifact_provenance', None)
    profile = manifest['real_research_profile_guard']
    profile['helper_sha256'] = MEMBERS['deepseek_harness_canary.py']
    profile['guard_sha256'] = MEMBERS['qf_research_profile_guard.mjs']
    require(profile['pins_sha256'] == PINS_SHA, 'manifest_reviewed_pins')
    manifest['notes'] += '\nV1.1.23.127: bounded complete public component pin/version audit on profile failure; strict reviewed pins retained. Diagnostic does not authorize model execution. Actual Windows proof pending.'
    manifest_raw = enc(manifest)+b'\n'
    receipt = {'schema_version': 'worker127_repair_frozen_receipt_v1',
               'status': 'LOCAL_FROZEN_REPAIR_CANDIDATE', 'intended_scope': 'MODEL_FREE_FULL_PUBLIC_PIN_AUDIT',
               'base': dict(BASE, version='1.1.23.126'), 'target_version': '1.1.23.127',
               'target': {'archive': sha(archive), 'manifest': sha(manifest_raw), 'source': manifest['source_hash']},
               'manifest_identity_sha256': sha(enc(manifest)), 'changed_members': sorted(MEMBERS),
               'added_members': [], 'member_hashes': dict(MEMBERS), 'published': False, 'dispatched': False,
               'runtime_transport_proved': False, 'builder_tests': proof,
               'builder_test_refs': [{'path': str(p.relative_to(C)), 'sha256': sha(raw)} for p, raw in zip(paths, raws)]}
    require(all(read(source/n) == raw for n, raw in members.items()), 'inputs_changed_during_build')
    require(all(read(p) == raw for p, raw in zip(paths, raws)), 'tests_changed_during_build')
    freeze(manifest_path, manifest_raw)
    freeze(target/(NAME+'_v127.zip'), archive)
    freeze(target/'RECEIPT.json', enc(receipt)+b'\n')
    return {'path': str(target), 'receipt_sha256': sha(enc(receipt)+b'\n'), 'target': receipt['target']}


def verify_and_deliver():
    ns = adapted()
    candidate = C/'worker127-diagnostic/release127'
    preparation = ns['prepare'](candidate, sha(read(candidate/'RECEIPT.json')))
    runs = []
    for name, args in [('stage', ['publish_worker_v127.py', '--action', 'validate-stage', '--stage', str(HERE/'stage-v127')]),
                       ('publication', ['test_frozen127.py'])]:
        p = subprocess.run([sys.executable, '-B']+args, cwd=HERE, capture_output=True, timeout=180,
                           env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
        freeze(HERE/f'{name}-tests.stdout.txt', p.stdout)
        freeze(HERE/f'{name}-tests.stderr.txt', p.stderr)
        runs.append({'name': name, 'exit_code': p.returncode,
                     'stdout_sha256': sha(p.stdout), 'stderr_sha256': sha(p.stderr)})
        require(p.returncode == 0, 'local_test_failed:'+name+':'+p.stderr.decode(errors='replace')[-1600:])
    def ref(p):
        return {'path': str(p.relative_to(C)), 'sha256': sha(read(p)), 'bytes': len(read(p))}
    delivery = {'schema_version': 'worker127_staged_successor_delivery_v1',
                'status': 'FROZEN127_STAGE_TESTED_READY_FOR_MAIN_DRYRUN', 'preparation': preparation,
                'publisher': ref(HERE/'publish_worker_v127.py'), 'tests': runs,
                'stage': [ref(p) for p in sorted((HERE/'stage-v127').iterdir())],
                'support': [ref(HERE/n) for n in ('prepare_v127.py', 'test_frozen127.py', 'base-readonly.json',
                                                'preparation-receipt.json')],
                'candidate': ref(candidate/'RECEIPT.json'), 'production_writes': 0,
                'dispatch': False, 'model_calls': 0, 'independent_acceptance': False,
                'runtime_transport_proved': False, 'allocation126': 'HELD_FAILED_PREFLIGHT_NO_ACTIVATION',
                'scope': 'MODEL_FREE_FULL_PUBLIC_PIN_AUDIT',
                'rollback_scope': 'isolated Hub package behavior only; no Windows rollback proof',
                'next_consumer': 'Main native dryrun/publication/diagnostic; no new task writer'}
    raw = enc(delivery)+b'\n'
    freeze(HERE/'delivery-staged-v127.json', raw)
    return {'delivery': str(HERE/'delivery-staged-v127.json'), 'sha256': sha(raw),
            'publisher': delivery['publisher'], 'preparation': preparation, 'tests': runs}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch-base', action='store_true')
    parser.add_argument('--build', action='store_true')
    parser.add_argument('--stage-test', action='store_true')
    args = parser.parse_args()
    fd = os.open(HERE/'.input-collection.lock', os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW, 0o600)
    try:
        require(os.fstat(fd).st_uid == os.getuid() and os.fstat(fd).st_nlink == 1, 'foreign_lock')
        fcntl.flock(fd, fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.fetch_base:
            result = adapted()['fetch_base']()
        elif args.build:
            result = build_candidate()
        elif args.stage_test:
            result = verify_and_deliver()
        else:
            parser.error('select a local preparation operation')
        print(json.dumps(result, sort_keys=True))
    finally:
        os.close(fd)
