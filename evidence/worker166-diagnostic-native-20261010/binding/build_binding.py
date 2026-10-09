"""Create-only local166 binding from Main's future SHA-pinned actual receipt."""
import argparse
from datetime import datetime
import difflib
import hashlib
import json
from pathlib import Path
import re

BASE = Path(__file__).resolve().parent
UNBOUND = BASE.parent/'worker166-d-once'
OUTPUT = BASE.parent/'worker166-d-once-bound'
PREIMAGE = 'cba6f98c4e1dd897b13b98651e2540d6f45c74ae9798c7faabc3b45736692679'
TASK = 'qf-worker166-D-readonly-20261010-001'
PINS = {
    'worker_version': '1.1.23.166',
    'package_hash': '14d639931114d1894f5422144622177ba0e16d0909fc88ed5032adf8aa8b196e',
    'runtime_source_hash': '418bd328265c86f91600f0f78a5ae4bb84652d046f152dafca52ffec551e9fa5',
    'manifest_identity_hash': 'cdd67c19c0cdf0c8e3452ec50a63c7cc7281701c4c4a05a2372b3cb2b7b8531e',
}
RAW_MANIFEST = 'b3f519da689e14d4e286bad678ca7b039163151e0e5f59ed8be8634218a76f96'
PRIOR_GENERATIONS = {'6394497aa9ea43a284bc9cf375392ead', 'ecc31737e15047e3b30515d6ea3a8657'}
TASKS_LEDGER = '/opt/quant-fabric/14_ledgers/tasks.jsonl'
RESULTS_LEDGER = '/opt/quant-fabric/14_ledgers/results.jsonl'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp(value):
    need(type(value) is str, 'timestamp_type')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    need(parsed.utcoffset() is not None, 'aware_timestamp')
    return parsed


def verify_preimage():
    raw = (UNBOUND/'MANIFEST.json').read_bytes()
    need(sha(raw) == PREIMAGE, 'unbound_manifest_identity')
    manifest = json.loads(raw)
    for row in manifest['files']:
        part = Path(row['path'])
        need(not part.is_absolute() and '..' not in part.parts, 'manifest_path')
        path = UNBOUND/part
        need(not path.is_symlink(), 'preimage_symlink')
        data = path.read_bytes()
        need(sha(data) == row['sha256'] and len(data) == row['bytes'], 'preimage:'+str(part))
    dependencies = json.loads((UNBOUND/'DEPENDENCIES.json').read_bytes())
    need(dependencies['fixed_generation'] is None and dependencies['readiness'] == 'NOT_READY_GENERATION',
         'preimage_not_unbound')
    need((UNBOUND/'d_once.py').read_text().count('GENERATION = None\n') == 1, 'preimage_generation_constant')
    return manifest


def verify_activation(value):
    need(value.get('readonly') is True and type(value.get('new_tasks')) is int
         and value['new_tasks'] == 0, 'readonly_receipt')
    node = value['worker']
    need(all(node.get(key) == expected for key, expected in PINS.items()), 'activation_four_identity')
    generation = node.get('runtime_instance_id')
    need(type(generation) is str and re.fullmatch('[0-9a-f]{32}', generation)
         and generation not in PRIOR_GENERATIONS and node.get('worker_generation') == generation,
         'actual_new_generation')
    need(type(node.get('runtime_pid')) is int and node['runtime_pid'] > 0, 'actual_process_pid')
    need(stamp(node['process_started_at']) <= stamp(value['observed_utc']), 'actual_process_time')
    need(node.get('startup_owner') == 'task_scheduler_worker_host'
         and node.get('canonical_authoritative') is True and node.get('identity_conflict') is False,
         'canonical_startup_owner')
    need(type(node.get('activation_nonce')) is str and bool(node['activation_nonce']), 'actual_activation_nonce')
    publication_raw = value['publication_raw_utf8'].encode('utf-8')
    need(sha(publication_raw) == value['publication_sha256'], 'publication_raw_identity')
    publication = json.loads(publication_raw)
    for key, expected in (('package_sha256', PINS['package_hash']),
                          ('source_hash', PINS['runtime_source_hash']),
                          ('manifest_identity_hash', PINS['manifest_identity_hash']),
                          ('manifest_sha256', RAW_MANIFEST)):
        need(publication.get(key) == expected, 'publication_pin:'+key)
    rows = value['rows']
    need(type(rows) is list and len(rows) <= 10000, 'activation_rows_bound')
    candidates = [row for row in rows if row.get('ledger_path') == TASKS_LEDGER
        and row.get('payload', {}).get('activation_state') == 'ACTIVE_VERIFIED'
        and row['payload'].get('activation_target_package_hash') == PINS['package_hash']]
    need(len(candidates) == 1, 'one_exact_ACTIVE_VERIFIED_required')
    row = candidates[0]
    need(type(row.get('commit_seq')) is int and row['commit_seq'] > 0, 'actual_activation_commit')
    need(json.loads(row['payload_json']) == row['payload'], 'activation_payload_raw')
    activation = row['payload']
    task = activation.get('task_id')
    need(type(task) is str and re.fullmatch(r'worker-self-update-local-01-[0-9]+-[0-9]+', task)
         and activation.get('target_node') == 'local-01' and activation.get('status') == 'completed',
         'original_activation_task')
    need(activation.get('activated_runtime_instance_id') == generation
         and activation.get('activated_runtime_pid') == node['runtime_pid']
         and activation.get('activated_process_started_at') == node['process_started_at'],
         'activation_process_match')
    for key, expected in (('activation_target_package_hash', PINS['package_hash']),
                          ('activation_target_source_hash', PINS['runtime_source_hash']),
                          ('activation_target_version', PINS['worker_version'])):
        need(activation.get(key) == expected, 'activation_target:'+key)
    checks = activation.get('activation_checks') or {}
    need(all(checks.get(key) is True for key in ('activation_nonce', 'new_generation', 'package_hash',
                                               'source_hash', 'version')), 'activation_checks')
    need(activation.get('activation_nonce') == node['activation_nonce'], 'activation_nonce_match')
    principals = [r for r in rows if r.get('ledger_path') == RESULTS_LEDGER
        and r.get('payload', {}).get('task_id') == task and r['payload'].get('status') == 'success'
        and r['payload'].get('details', {}).get('supervisor_contract', {}).get('parsed_result', {})
             .get('principal') == 'SYSTEM']
    need(bool(principals), 'same_activation_task_SYSTEM_result')
    for principal in principals:
        need(json.loads(principal['payload_json']) == principal['payload'], 'supervisor_payload_raw')
    return {'generation': generation, 'runtime_pid': node['runtime_pid'],
            'process_started_at': node['process_started_at'], 'observed_utc': value['observed_utc'],
            'activation_commit': row['commit_seq'], 'activation_task_id': task,
            'activation_state': 'ACTIVE_VERIFIED', 'supervisor_principal_reported': 'SYSTEM'}


def read_actual(path, expected_sha):
    need(type(expected_sha) is str and re.fullmatch('[0-9a-f]{64}', expected_sha), 'actual_sha_required')
    need(path.name.startswith('WORKER166_ACTUAL') and path.suffix == '.json', 'actual_receipt_name')
    need(path.is_file() and not path.is_symlink() and path.stat().st_size <= 8*1024*1024,
         'actual_plain_bounded_receipt')
    raw = path.read_bytes()
    need(sha(raw) == expected_sha, 'actual_receipt_identity')
    return raw


def plan_binding(actual_raw, original_name):
    """Pure output plan; actual-generation and source checks precede any output."""
    manifest = verify_preimage()
    observed = verify_activation(json.loads(actual_raw))
    generation = observed['generation']
    provenance = {'original_path': original_name, 'bytes': len(actual_raw), 'sha256': sha(actual_raw),
                  'local_copy': 'ACTIVATION_ORIGINAL.json', 'activation_commit': observed['activation_commit']}
    files = {'prebinding/MANIFEST.json': (UNBOUND/'MANIFEST.json').read_bytes(),
             'ACTIVATION_ORIGINAL.json': actual_raw}
    files.update({'prebinding/'+row['path']: (UNBOUND/row['path']).read_bytes() for row in manifest['files']})
    original = (UNBOUND/'d_once.py').read_text()
    files['d_once.py'] = original.replace('GENERATION = None\n', 'GENERATION = '+repr(generation)+'\n', 1).encode()
    for name in ('collect.py', 'INPUT.json', 'DIAGNOSTIC_TASK.NOT_ISSUED.json',
                 'original_profile_once.py', 'REPAIR_LINEAGE.json'):
        files[name] = (UNBOUND/name).read_bytes()
    dependencies = json.loads((UNBOUND/'DEPENDENCIES.json').read_bytes())
    dependencies.update(fixed_generation=generation, readiness='BOUND_PENDING_INDEPENDENT_REVIEW_AND_FRESH_GATE',
                        generation_binding_source=provenance)
    files['DEPENDENCIES.json'] = encode(dependencies)
    files['BINDING.json'] = encode({'schema': 'worker166_actual_generation_binding_v1', 'task_id': TASK,
        'status': 'BOUND_PENDING_INDEPENDENT_REVIEW_AND_FRESH_GATE', 'observation': observed,
        'source': provenance, 'prebinding_manifest_sha256': PREIMAGE,
        'helper_sha256': sha(Path(__file__).read_bytes()),
        'runtime_changes': ['d_once.py:GENERATION', 'DEPENDENCIES.json:generation_binding'],
        'lineage_preserved_as_prebinding_history': True,
        'snapshot_is_not_current_idle_or_dispatch_permission': True,
        'Provider_calls_authorized': 0, 'research_grant': False, 'Hermes_signature': False,
        'resource_grant': False, 'retry_of_165001': False})
    files['GENERATION_BINDING.patch'] = ''.join(''.join(difflib.unified_diff(
        (UNBOUND/name).read_text().splitlines(True), files[name].decode().splitlines(True),
        fromfile='unbound/'+name, tofile='bound/'+name)) for name in ('d_once.py', 'DEPENDENCIES.json')).encode()
    rows = [{'path': name, 'bytes': len(raw), 'sha256': sha(raw)} for name, raw in sorted(files.items())]
    files['MANIFEST.json'] = encode({'schema': 'fixed_worker166_actual_binding_v1',
        'status': 'BOUND_PENDING_INDEPENDENT_REVIEW_AND_FRESH_GATE', 'files': rows})
    verify_preimage()
    return files, observed


def write_create_only(files):
    need(not OUTPUT.is_symlink(), 'output_symlink')
    if OUTPUT.exists():
        existing = {path.relative_to(OUTPUT).as_posix() for path in OUTPUT.rglob('*') if path.is_file()}
        need(existing <= set(files), 'unowned_existing_output')
    # Preflight every existing file before writing any missing file, as in165.
    for name, raw in files.items():
        path = OUTPUT/name
        need(not path.is_symlink() and all(not part.is_symlink() for part in path.parents), 'output_symlink')
        if path.exists():
            need(path.is_file() and path.read_bytes() == raw, 'create_only_conflict:'+name)
    for name, raw in files.items():
        path = OUTPUT/name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            with path.open('xb') as stream:
                stream.write(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--actual', required=True, type=Path)
    parser.add_argument('--actual-sha256', required=True)
    args = parser.parse_args()
    raw = read_actual(args.actual, args.actual_sha256)
    files, observed = plan_binding(raw, args.actual.name)
    write_create_only(files)
    print(json.dumps({'status': 'BOUND_PENDING_INDEPENDENT_REVIEW_AND_FRESH_GATE',
        'output': str(OUTPUT), 'generation': observed['generation'],
        'actual_receipt_sha256': sha(raw), 'manifest_sha256': sha(files['MANIFEST.json']),
        'production_actions': 0}))


if __name__ == '__main__':
    main()
