"""Create-only local binding of the frozen caller to Main's actual activation."""
import difflib
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
UNBOUND = BASE.parent / 'worker165-d-once'
ACTUAL = BASE.parent / 'WORKER165_ACTUAL_20261009T155129Z.json'
PREIMAGE = '06cb4b3758563b66f302ed015bcc761bd8ea3632b655ffd5b03a6aaedba169bb'
ACTUAL_SHA = '4e1d956a0667355c7beaab33526d897cb3dee2d691383bcb8dea6862f0351f0f'
GENERATION = 'ecc31737e15047e3b30515d6ea3a8657'
TASK = 'qf-worker165-D-readonly-20261009-001'
PINS = {
    'worker_version': '1.1.23.165',
    'package_hash': '7206d08bea15a437d69c97069ee31919df81654e12d57a56d3b4f7c64b7b95a3',
    'runtime_source_hash': 'a4536f966de93e9e562e62c71caeb5cf7eee732cfc788f001e0c2edee33da0b6',
    'manifest_identity_hash': 'ddb000d7c00161c1c4e864ac24865b55fc7fd7f488379b49f5f4abe2ad85a2fd',
}
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify_preimage():
    raw = (UNBOUND / 'MANIFEST.json').read_bytes()
    need(sha(raw) == PREIMAGE, 'unbound_manifest_identity')
    manifest = json.loads(raw)
    need(manifest['status'] == 'NOT_READY_GENERATION', 'preimage_status')
    for row in manifest['files']:
        path = Path(row['path'])
        need(not path.is_absolute() and '..' not in path.parts, 'manifest_path')
        data = (UNBOUND / path).read_bytes()
        need(sha(data) == row['sha256'] and len(data) == row['bytes'], 'preimage:' + str(path))
    return manifest


def exclusive(name, raw):
    path = BASE / name
    path.parent.mkdir(parents=True, exist_ok=True)
    need(not path.is_symlink(), 'symlink_output')
    if path.exists():
        need(path.read_bytes() == raw, 'create_only_conflict:' + name)
    else:
        with path.open('xb') as stream:
            stream.write(raw)


def replace_once(source, old, new):
    need(source.count(old) == 1, 'source_preimage:' + old)
    return source.replace(old, new, 1)


def verify_activation(value):
    node = value['worker']
    need(value['readonly'] is True and value['new_tasks'] == 0, 'readonly_receipt')
    need(all(node.get(key) == expected for key, expected in PINS.items()), 'activation_four_identity')
    need(node['runtime_instance_id'] == GENERATION and node['worker_generation'] == GENERATION,
         'actual_generation')
    need(node['runtime_pid'] == 7752 and node['process_started_at'] == '2026-10-09T15:50:50.450880+00:00',
         'actual_process')
    need(node['startup_owner'] == 'task_scheduler_worker_host'
         and node['canonical_authoritative'] is True and node['identity_conflict'] is False,
         'canonical_startup_owner')
    publication_raw = value['publication_raw_utf8'].encode()
    need(sha(publication_raw) == value['publication_sha256'], 'publication_raw_identity')
    publication = json.loads(publication_raw)
    for key, expected in (('package_sha256', PINS['package_hash']),
                          ('source_hash', PINS['runtime_source_hash']),
                          ('manifest_identity_hash', PINS['manifest_identity_hash']),
                          ('manifest_sha256', '07c1e600e7123c8b8e6d9a1d8b2689df361d865cedac5fdfa3111bb798287fba')):
        need(publication[key] == expected, 'publication_pin:' + key)
    rows = [row for row in value['rows'] if row['commit_seq'] == 6825
            and row['payload'].get('activation_state') == 'ACTIVE_VERIFIED']
    need(len(rows) == 1, 'activation_commit6825')
    row = rows[0]
    need(json.loads(row['payload_json']) == row['payload'], 'activation_payload_raw')
    activation = row['payload']
    need(activation['task_id'] == 'worker-self-update-local-01-001-144'
         and activation['status'] == 'completed', 'activation_original_task')
    need(activation['activated_runtime_instance_id'] == GENERATION
         and activation['activated_runtime_pid'] == node['runtime_pid']
         and activation['activated_process_started_at'] == node['process_started_at'], 'activation_process_match')
    for key, expected in (('activation_target_package_hash', PINS['package_hash']),
                          ('activation_target_source_hash', PINS['runtime_source_hash']),
                          ('activation_target_version', PINS['worker_version'])):
        need(activation[key] == expected, 'activation_target:' + key)
    checks = activation['activation_checks']
    need(all(checks.get(key) is True for key in ('activation_nonce', 'new_generation', 'package_hash',
                                               'source_hash', 'version')), 'activation_checks')
    need(activation['activation_nonce'] == node['activation_nonce'], 'activation_nonce_match')
    principals = [row['payload'].get('details', {}).get('supervisor_contract', {})
                  .get('parsed_result', {}).get('principal') for row in value['rows']]
    need('SYSTEM' in principals, 'reported_supervisor_principal')
    return {'observed_utc': value['observed_utc'], 'worker': node,
            'activation_commit': row['commit_seq'],
            'activation_task_id': activation['task_id'],
            'activation_state': activation['activation_state'],
            'supervisor_principal_reported': 'SYSTEM'}


def main():
    manifest = verify_preimage()
    actual_raw = ACTUAL.read_bytes()
    need(sha(actual_raw) == ACTUAL_SHA, 'actual_receipt_identity')
    observation = verify_activation(json.loads(actual_raw))
    for name in ['MANIFEST.json'] + [row['path'] for row in manifest['files']]:
        exclusive('prebinding/' + name, (UNBOUND / name).read_bytes())
    exclusive('ACTIVATION_ORIGINAL.json', actual_raw)
    original = (UNBOUND / 'd_once.py').read_text()
    caller = replace_once(original, 'GENERATION = None', 'GENERATION = ' + repr(GENERATION))
    exclusive('d_once.py', caller.encode())
    for name in ('collect.py', 'INPUT.json', 'DIAGNOSTIC_TASK.NOT_ISSUED.json', 'original_profile_once.py'):
        exclusive(name, (UNBOUND / name).read_bytes())
    provenance = {'original_path': ACTUAL.name, 'bytes': len(actual_raw), 'sha256': ACTUAL_SHA,
                  'local_copy': 'ACTIVATION_ORIGINAL.json', 'activation_commit': 6825}
    dependencies = json.loads((UNBOUND / 'DEPENDENCIES.json').read_bytes())
    dependencies.update(fixed_generation=GENERATION, readiness='BOUND_PENDING_INDEPENDENT_REVIEW_AND_FRESH_GATE',
                        generation_binding_source=provenance)
    exclusive('DEPENDENCIES.json', encode(dependencies))
    lineage = json.loads((UNBOUND / 'REPAIR_LINEAGE.json').read_bytes())
    lineage.update(actual165_generation=GENERATION, status='BOUND_PENDING_INDEPENDENT_REVIEW_AND_FRESH_GATE',
                   generation_binding_source=provenance, prebinding_manifest_sha256=PREIMAGE)
    exclusive('REPAIR_LINEAGE.json', encode(lineage))
    binding = {'schema': 'worker165_actual_generation_binding_v1', 'task_id': TASK,
               'status': 'BOUND_PENDING_INDEPENDENT_REVIEW_AND_FRESH_GATE',
               'actual165_generation': GENERATION, 'source': provenance, 'observation': observation,
               'prebinding_manifest_sha256': PREIMAGE, 'runtime_change': 'GENERATION_CONSTANT_ONLY',
               'snapshot_is_not_current_idle_or_dispatch_permission': True,
               'production_canary_not_interrupted': True, 'retry_of_old_task': False,
               'Provider_calls_authorized': 0, 'research_grant': False, 'Hermes_signature': False,
               'resource_grant': False, 'diagnostic_success_is_not_2GB_window_qualification': True}
    exclusive('BINDING.json', encode(binding))
    tests = (UNBOUND / 'test_once.py').read_text()
    tests = replace_once(tests,
        "        self.assertIsNone(d.GENERATION)",
        "        self.assertEqual(d.GENERATION, 'ecc31737e15047e3b30515d6ea3a8657')")
    tests = replace_once(tests, "        self.assertIsNone(deps['fixed_generation'])",
        "        self.assertEqual(deps['fixed_generation'], 'ecc31737e15047e3b30515d6ea3a8657')\n"
        "        import build_binding as binding\n"
        "        raw = (BASE/'ACTIVATION_ORIGINAL.json').read_bytes()\n"
        "        self.assertEqual(d.sha(raw), binding.ACTUAL_SHA)\n"
        "        actual_receipt = json.loads(raw)\n"
        "        observed = binding.verify_activation(actual_receipt)\n"
        "        self.assertEqual(observed['worker']['runtime_instance_id'], deps['fixed_generation'])\n"
        "        for key in ('runtime_instance_id', 'worker_generation', 'package_hash',\n"
        "                    'runtime_source_hash', 'manifest_identity_hash'):\n"
        "            with self.subTest(receipt_field=key), self.assertRaises(ValueError):\n"
        "                bad_receipt = copy.deepcopy(actual_receipt)\n"
        "                bad_receipt['worker'][key] = 'wrong'\n"
        "                binding.verify_activation(bad_receipt)")
    exclusive('test_once.py', tests.encode())
    delta = ''
    for name in ('d_once.py', 'DEPENDENCIES.json', 'REPAIR_LINEAGE.json', 'test_once.py'):
        delta += ''.join(difflib.unified_diff((UNBOUND/name).read_text().splitlines(True),
            (BASE/name).read_text().splitlines(True), fromfile='prebinding/'+name, tofile='bound/'+name))
    exclusive('GENERATION_BINDING.patch', delta.encode())
    verify_preimage()
    print(json.dumps({'status': binding['status'], 'generation': GENERATION,
                      'actual_receipt_sha256': ACTUAL_SHA, 'production_calls': 0}))


if __name__ == '__main__':
    main()
