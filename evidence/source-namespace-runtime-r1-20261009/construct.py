"""Pure construction from exact previously delivered sources and actual live bindings.

CLI: python -B construct.py --workspace /workspace --out <fresh local directory>
Never imports the 40 project modules, touches a production Root or builds a receipt.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

LIVE_SHA = '36b70597806270bccaaaa6bbb6e82b15beb6eea49332891a39481caa31491699'
BUILDER_SHA = '781bb86b49a8f2214fe209969d73b3476470cb3f5297ec897d2df39eb2693a05'
DEST_REL = '04_reports/freqtrade-upgrade-capacity-20261007/cost-source-namespace-r3'


def raw(path, pin=None):
    data = path.read_bytes()
    if pin is not None and hashlib.sha256(data).hexdigest() != pin:
        raise ValueError('construction_source_pin:' + path.name)
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    w, here = args.workspace, Path(__file__).resolve().parent
    live = json.loads(raw(w / 'source-namespace-integration-r1-20261009/CLOUD_LIVE_CONTEXT_OBSERVED_B1.json', LIVE_SHA))
    for key in ('base_migration', 'original_owner_scope'):
        value = live[key]; body = value['utf8'].encode()
        if len(body) != value['bytes'] or hashlib.sha256(body).hexdigest() != value['sha256']:
            raise ValueError('live_original_bytes:' + key)
    old = w / 'source-namespace-integration-r1-20261009/delivery'
    # This source identity is filled by the delivery producer, never from a task.
    builder_raw = raw(old / 'build_definition.py', BUILDER_SHA)
    spec = importlib.util.spec_from_file_location('fixed_construction', old / 'build_definition.py')
    b = importlib.util.module_from_spec(spec)
    exec(compile(builder_raw, str(old / 'build_definition.py'), 'exec'), b.__dict__)
    runtime = w / 'source-namespace-compat-r3-20261008/delivery/runtime/hub'
    base_raw = raw(w / 'source-namespace-compat-r1-20261008/inputs/LIVE-SCOPE24.json', b.SCOPE24_SHA)
    base = json.loads(base_raw)
    if json.loads(live['base_migration']['utf8'])['scope'] != base:
        raise ValueError('live_scope24_changed')
    input_raws = [base_raw,
        raw(w / 'source-namespace-compat-r2-20261008/delivery/ACTUAL_REFERENCE_PINS.json', b.REFS40_SHA),
        raw(runtime / 'research_supply_migration.py', b.MIGRATION_SHA),
        raw(runtime / 'research_supply_versions.py', b.VERSIONS_SHA)]
    descriptor_info = json.loads(raw(old / 'INPUT_BINDINGS.json'))['original_descriptors']
    descriptors = {row['role']: raw(w / 'source24-pr4-offline' / row['git_path'], row['sha256']) for row in descriptor_info}
    root = Path(live['root']); dest = root / DEST_REL
    lock = {'schema': 'qf_namespace_custody_lock_v1', 'target': str(dest),
            'lock': str(dest.parent / '.cost-source-namespace-r3.lock'),
            'cas': 'ABSENT_TARGET_LINUX_RENAME_NOREPLACE',
            'protected_parent_required': True, 'activation': False,
            'journal_prefix': '.cost-ns-journal-', 'automatic_retry': False,
            'rollback': 'CAS_RETIRE_UNCHANGED_UNACTIVATED_TREE_NO_DELETE',
            'on_uncertainty': 'UNKNOWN_PRESERVE_NO_OVERWRITE'}
    lock_raw = b.encoded(lock)
    installer_raw = raw(here / 'namespace_installer.py')
    context = {'schema': 'qf_r3_integration_context_v1', 'root': str(root), 'source_root': str(dest / 'source'),
        **{key: {k: live[key][k] for k in ('path', 'sha256')} for key in ('base_migration', 'pointer', 'original_owner_scope')},
        'active_root': {k: live['active_root'][0][k] for k in ('path', 'sha256')},
        'installer': {'path': DEST_REL + '/namespace_installer.py', 'sha256': b.sha(installer_raw)},
        'readonly_entry': {'path': DEST_REL + '/readonly_entry.py', 'sha256': '0' * 64},
        'lock_contract': {'path': DEST_REL + '/lock-contract.json', 'sha256': b.sha(lock_raw)}}
    definition = b.build_definition(*input_raws, context_raw=b.encoded(context),
                owner_scope_raw=live['original_owner_scope']['utf8'].encode(), descriptor_raws=descriptors)
    binding = {'schema': 'qf_readonly_cost_binding_v1', 'root': str(root), 'source_root': str(dest / 'source'),
        'scope': definition['consumer_migration_scope'], 'base_migration': context['base_migration'],
        'policy': base['policy'], 'active_root': live['active_root']}
    binding_raw = b.encoded(binding)
    template = raw(here / 'readonly_entry_template.py')
    if template.count(b"BINDING_SHA = 'RENDER_REQUIRED'") != 1:
        raise ValueError('template_shape')
    entry = template.replace(b"BINDING_SHA = 'RENDER_REQUIRED'", ("BINDING_SHA = '" + b.sha(binding_raw) + "'").encode())
    compile(entry, 'readonly_entry.py', 'exec')
    context['readonly_entry']['sha256'] = b.sha(entry)
    final = b.build_definition(*input_raws, context_raw=b.encoded(context),
                owner_scope_raw=live['original_owner_scope']['utf8'].encode(), descriptor_raws=descriptors)
    if final['consumer_migration_scope'] != binding['scope']:
        raise ValueError('construction_cycle')
    owner_raw = b.encoded(final['new_owner_scope'])
    contract = {'schema': 'qf_readonly_cost_entry_contract_v1', 'entry': context['readonly_entry'],
        'binding': {'path': DEST_REL + '/readonly_binding.json', 'sha256': b.sha(binding_raw)},
        'owner_scope': final['new_owner_scope_reference'],
        'operation': 'native_cost_result_custody.history', 'effects': 'READONLY_NO_DISPATCH'}
    final.update(stage='CREATE_ONLY_CUSTODY_CANDIDATE_NOT_ACTIVATED',
        installer_adapter_status='LINUX_CREATE_ONLY_CAS_IMPLEMENTED_NOT_ONSITE_QUALIFIED',
        readonly_entry_contract=contract,
        accepted_manifest_required_fields={'consumer_migration_scope': binding['scope'], 'readonly_entry_contract': contract},
        production_execution=False, activation_performed=False)
    args.out.mkdir(parents=True, exist_ok=False)
    outputs = {'readonly_entry.py': entry, 'readonly_binding.json': binding_raw,
        'source-control/owner_scope.json': owner_raw, 'source-control/consumer_migration_scope.json': b.encoded(binding['scope']),
        'source-control/consumer_version.json': b.encoded(final['generated_descriptors']['consumer_version']),
        'lock-contract.json': lock_raw, 'INTEGRATION_DEFINITION.json': b.encoded(final)}
    for name, data in outputs.items():
        path = args.out / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(data)
    print(json.dumps({'status': final['stage'], 'sources': len(final['source_rows']),
        'outputs': {k: {'sha256': b.sha(v), 'size_bytes': len(v)} for k, v in outputs.items()},
        'construction_builder_sha256': b.sha(builder_raw), 'production_execution': False}, sort_keys=True))


if __name__ == '__main__':
    main()
