"""Pure R3 integration construction, never installation, acceptance or a grant.

Only fixed source metadata and caller-supplied bounded original binding bytes
are consumed. The R3 runtime files are neither imported nor changed. Output is
review material; actual files/locks/CAS/Root/signatures remain Main's boundary.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys

SCOPE24_SHA = 'f4e029c922dccd9ecda4c3bdf95d4ceef31d98ce07be7c77326fa9611f6b42d3'
REFS40_SHA = '945cc99f0c1b6d0ebffd3188f8a22295e4ffd75208a674cbd16a5f88ad850786'
MIGRATION_SHA = '92e730c5e987ed7067de3154c818f4ba92419ce7738b5c90e34dd1083965fa00'
VERSIONS_SHA = '5fc33ee322dd2020b53537718121cfea6bc1be5e565a46f6015bc88f17987caf'
PAYLOAD = '45cd6b4ab47c58f1d70b7a6f7b610e08569a4124'
REFS_COMMIT = 'a904c23e4cb799fdd406c58e6ae5108b99f89065'
MAX_INPUT = 1048576


def require(ok, reason):
    if not ok:
        raise ValueError('r3_integration:' + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2,
                       allow_nan=False) + '\n').encode('utf-8')


def decode(raw):
    require(type(raw) is bytes and len(raw) <= MAX_INPUT, 'input_bound')
    def pairs(rows):
        result = {}
        for key, value in rows:
            require(key not in result, 'duplicate_json_key')
            result[key] = value
        return result
    def constant(_):
        raise ValueError('r3_integration:nonfinite_json')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_constant=constant)


def pin(value):
    return type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def relative(value):
    require(type(value) is str and '\\' not in value, 'relative_path')
    path = PurePosixPath(value)
    require(path.parts and not path.is_absolute() and str(path) == value
            and all(part not in {'.', '..'} for part in path.parts), 'relative_path')
    return path


def reference(value):
    require(type(value) is dict and set(value) == {'path', 'sha256'} and pin(value['sha256']),
            'reference_shape')
    relative(value['path'])
    return value


def absolute(value):
    require(type(value) is str and '\\' not in value, 'absolute_path')
    path = PurePosixPath(value)
    require(path.is_absolute() and str(path) == value and '..' not in path.parts
            and '.' not in path.parts, 'absolute_path')
    return path


def constants(raw, names):
    """Read only declarative values from pinned source; never exec/import it."""
    values = {}
    def value(node):
        if isinstance(node, ast.Name):
            return values[node.id]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = value(node.left), value(node.right)
            require(type(left) is tuple and type(right) is tuple, 'constant_expression')
            return left + right
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) == 1 and not node.keywords:
            require(node.func.id in {'frozenset', 'tuple', 'sorted'}, 'constant_expression')
            item = value(node.args[0])
            return {'frozenset': frozenset, 'tuple': tuple, 'sorted': sorted}[node.func.id](item)
        return ast.literal_eval(node)
    for node in ast.parse(raw).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in names:
                values[name] = value(node.value)
    require(set(values) == set(names), 'missing_pinned_constant')
    return values


def fixed_sources(scope24_raw, refs40_raw, migration_raw, versions_raw):
    for raw, expected in ((scope24_raw, SCOPE24_SHA), (refs40_raw, REFS40_SHA),
                          (migration_raw, MIGRATION_SHA), (versions_raw, VERSIONS_SHA)):
        require(type(raw) is bytes and len(raw) <= MAX_INPUT and sha(raw) == expected, 'fixed_input_pin')
    base, catalog = decode(scope24_raw), decode(refs40_raw)
    m = constants(migration_raw, {'INITIAL_TRANSPORT_SCHEMA', 'SOURCE_NAMESPACE_SCHEMA',
        'NAMESPACE_ADDITIONS', 'NAMESPACE_CHANGED', 'NAMESPACE_EXECUTION_DEPENDENCIES',
        'NAMESPACE_DESCRIPTOR_SOURCES', 'NAMESPACE_SHARED', 'NAMESPACE_EFFECTS', 'DESCRIPTORS'})
    v = constants(versions_raw, {'OLD_SOURCES', 'CURRENT_SOURCES'})
    require(len(m['NAMESPACE_DESCRIPTOR_SOURCES']) == len(v['CURRENT_SOURCES']) == 20
            and set(m['NAMESPACE_DESCRIPTOR_SOURCES']) == set(v['CURRENT_SOURCES']), 'descriptor20_drift')
    require(base['schema_version'] == m['INITIAL_TRANSPORT_SCHEMA']
            and len(base['replacement_source_pins']) == 24, 'base24')
    rows = json.loads(json.dumps(catalog['files'], allow_nan=False))
    require(len(rows) == 40 and len({r['name'] for r in rows}) == 40, 'reference40')
    for row in rows:
        if row['name'] in {'research_supply_migration.py', 'research_supply_versions.py'}:
            body = migration_raw if row['name'] == 'research_supply_migration.py' else versions_raw
            row.update(size_bytes=len(body), sha256=sha(body),
                       original_source={'commit': PAYLOAD, 'path': 'runtime/hub/' + row['name']})
    primary = {r['name']: r['sha256'] for r in rows if r['role'] == 'PRIMARY36'}
    support = {r['name']: r['sha256'] for r in rows if r['role'] == 'EAGER_EXECUTION_SUPPORT'}
    require(len(primary) == 36 and set(primary) == set(base['replacement_source_pins']) | m['NAMESPACE_ADDITIONS']
            and set(support) == m['NAMESPACE_EXECUTION_DEPENDENCIES'], 'exact_execution_closure')
    changed = {n for n, old in base['replacement_source_pins'].items() if primary[n] != old}
    require(changed == m['NAMESPACE_CHANGED'], 'affected_set')
    for name, digest in m['NAMESPACE_SHARED'].items():
        rows.append({'name': name, 'role': 'SHARED_MATH', 'sha256': digest,
                     'original_source': {'commit': '0f3473fd8298f89b07673d53e430206b3dc18280',
                         'path': 'evidence/freqtrade-cashflow-v2-r1-20261007/runtime/worker/' + PurePosixPath(name).name}})
    return base, m, primary, support, sorted(changed), rows


def rebind_descriptors(base, contract, primary, descriptor_raws):
    require(type(descriptor_raws) is dict and set(descriptor_raws) == set(contract['DESCRIPTORS']), 'descriptor_inputs')
    result = {}
    for key in contract['DESCRIPTORS']:
        raw = descriptor_raws[key]
        require(sha(raw) == base['replacement_descriptors'][key]['sha256'], 'original_descriptor_pin:' + key)
        original = decode(raw)
        require(type(original) is dict and type(original.get('sources')) is list, 'original_descriptor')
        names = []
        for row in original['sources']:
            require(type(row) is dict and set(row) == {'path', 'sha256'}
                    and row['path'] == '10_scripts/' + PurePosixPath(row['path']).name
                    and base['replacement_source_pins'].get(PurePosixPath(row['path']).name) == row['sha256'], 'original_descriptor_source')
            names.append(PurePosixPath(row['path']).name)
        require(len(names) == len(set(names)), 'descriptor_duplicates')
        if key == 'consumer_version':
            require(set(names) == set(contract['NAMESPACE_DESCRIPTOR_SOURCES']), 'consumer_exact20')
        rebound = json.loads(json.dumps(original, allow_nan=False))
        rebound['sources'] = [dict(row, sha256=primary[PurePosixPath(row['path']).name]) for row in original['sources']]
        result[key] = rebound
    return result


def build_definition(scope24_raw, refs40_raw, migration_raw, versions_raw, *,
                     context_raw=None, owner_scope_raw=None, descriptor_raws=None):
    base, m, primary, support, changed, rows = fixed_sources(scope24_raw, refs40_raw, migration_raw, versions_raw)
    definition = {'schema': 'qf_r3_namespace_integration_definition_v1',
        'stage': 'SOURCE_GRAPH_READY_LIVE_BINDINGS_REQUIRED', 'source_payload': PAYLOAD,
        'source_refs_commit': REFS_COMMIT, 'source_scope24_sha256': SCOPE24_SHA,
        'canonical24': base['replacement_source_pins'], 'primary36': primary,
        'execution_support4': support, 'shared_math': m['NAMESPACE_SHARED'],
        'exact_affected_canonical_names': changed, 'source_rows': rows,
        'consumer_migration_scope': None, 'new_owner_scope': None,
        'cas_preconditions': None, 'generated_descriptors': None,
        'runtime_trust_qualified': False, 'production_execution': False,
        'future_acceptance_required_for_construction': False, 'new_grant': False,
        'financial_status': 'HELD', 'historical_fees': 'UNKNOWN',
        'required_live_inputs': ['context', 'original_owner_scope_bytes', 'three_original_descriptor_bytes']}
    if descriptor_raws is not None:
        definition['generated_descriptors'] = rebind_descriptors(base, m, primary, descriptor_raws)
        definition['descriptor_delta'] = {
            key: {'old_reference': base['replacement_descriptors'][key],
                  'new_sha256': sha(encoded(value)),
                  'byte_changed': sha(encoded(value)) != base['replacement_descriptors'][key]['sha256']}
            for key, value in definition['generated_descriptors'].items()}
        definition['required_live_inputs'].remove('three_original_descriptor_bytes')
        definition['stage'] = 'SOURCE_AND_DESCRIPTOR_GRAPH_READY_LIVE_BINDINGS_REQUIRED'
    if context_raw is None:
        require(owner_scope_raw is None, 'partial_context')
        return definition
    context = decode(context_raw)
    require(type(context) is dict and set(context) == {'schema', 'root', 'source_root',
        'base_migration', 'pointer', 'original_owner_scope', 'active_root', 'installer',
        'readonly_entry', 'lock_contract'} and context['schema'] == 'qf_r3_integration_context_v1', 'context_shape')
    root, source = absolute(context['root']), absolute(context['source_root'])
    require(root / '04_reports' in source.parents, 'same_root_namespace')
    for key in ('base_migration', 'pointer', 'original_owner_scope', 'active_root', 'installer', 'lock_contract'):
        reference(context[key])
    require(context['pointer']['path'] == '09_configs/research_programs_v1.json', 'original_pointer')
    entry = reference(context['readonly_entry'])
    require(root / '04_reports' in (root / entry['path']).parents, 'isolated_entry')
    # Runtime requires EXACT directory membership; entry/scope/descriptor files
    # therefore live beside source_root, never inside the flat40 namespace.
    raise_if_inside = source in (root / entry['path']).parents
    require(not raise_if_inside, 'entry_must_be_outside_exact_source_directory')
    owners = decode(owner_scope_raw)
    require(sha(owner_scope_raw) == context['original_owner_scope']['sha256'], 'owner_scope_pin')
    require(type(owners) is dict and set(owners) == {'schema_version', 'entrypoints', 'import_modules'}
            and owners['schema_version'] == 'research_consumer_owner_scope_v1'
            and type(owners['entrypoints']) is dict and type(owners['import_modules']) is dict, 'owner_scope_shape')
    for path, digest in owners['entrypoints'].items():
        require(root in absolute(path).parents and pin(digest), 'owner_entry')
    require(set(owners['import_modules']) <= {'main', 'uvicorn'}, 'owner_imports')
    for ref in owners['import_modules'].values():
        require(type(ref) is dict and set(ref) == {'path', 'sha256'}
                and root in absolute(ref['path']).parents and pin(ref['sha256']), 'owner_import')
    require(descriptor_raws is not None, 'descriptor_inputs')
    descriptors, references = definition['generated_descriptors'], {}
    control_root = source.parent / (source.name + '-control')
    for key in m['DESCRIPTORS']:
        new_sha = sha(encoded(descriptors[key]))
        references[key] = (base['replacement_descriptors'][key] if
            new_sha == base['replacement_descriptors'][key]['sha256'] else
            {'path': str((control_root / (key + '.json')).relative_to(root)), 'sha256': new_sha})
    scope = {'schema_version': m['SOURCE_NAMESPACE_SCHEMA'], 'policy': base['policy'],
        'policy_id': base['policy_id'], 'base_migration': context['base_migration'],
        'base_scope_sha256': sha(encoded(base)), 'source_root': str(source),
        'loader': {'path': str((source / 'research_supply_migration.py').relative_to(root)), 'sha256': MIGRATION_SHA},
        'replacement_source_pins': primary, 'execution_source_pins': support,
        'shared_source_pins': m['NAMESPACE_SHARED'], 'replacement_descriptors': references,
        'effects': m['NAMESPACE_EFFECTS']}
    new_owner = {'schema_version': 'research_consumer_owner_scope_v1',
                 'entrypoints': {str(root / entry['path']): entry['sha256']}, 'import_modules': {}}
    # Separate readonly route. R3's stdlib/exact40 guard does not authenticate
    # main/uvicorn/external dependencies from the old owner loader.
    required_before = {'canonical24': base['replacement_source_pins'],
        'pointer': context['pointer'], 'original_owner_scope': context['original_owner_scope'],
        'active_root': context['active_root'], 'installer': context['installer'],
        'lock_contract': context['lock_contract'], 'base_migration': context['base_migration']}
    for row in rows:
        row['target'] = str(source / row['name'])
    definition.update(stage='REVIEW_CONSTRUCTION_READY_NOT_INSTALLABLE',
        consumer_migration_scope=scope, generated_descriptors=descriptors,
        new_owner_scope=new_owner, original_owner_scope_preserved=context['original_owner_scope'],
        new_owner_scope_reference={'path': str((control_root / 'owner_scope.json').relative_to(root)), 'sha256': sha(encoded(new_owner))},
        manifest_scope_key='consumer_migration_scope',
        scope_sha256=sha(encoded(scope)), control_root=str(control_root),
        cas_preconditions=required_before, current_root=str(root),
        installer_adapter_status='PENDING_REAL_INSTALLER_INTERFACE_VERIFICATION',
        pointer_change={'parent': 'development_supply', 'add_only': 'consumer_source_namespace',
                        'runtime_wrapper_reference': None, 'old_consumer_migration_unchanged': True},
        execution_protocol=['Pinned stdlib-only Main entry validates its ownerScope and installed source/physical pins',
            'Load exact R3 migration file under construction-only alias; call prepare_namespace_loader',
            'Import mapped research_supply_migration and call resolve with unchanged current policy',
            'Resolve consumes original v4 and distinct new namespace genuine receipts before actors',
            'Use only the independently reviewed readonly cost-history consumer; no dispatch or research admission'],
        activation_required=['Genuine new namespace signature over manifest.consumer_migration_scope EXACT scope',
            'Same actual current Root + canonical Registry acceptance and original v4/Source60 revalidation',
            'Owner entry and ownerScope hash included in the actual installation/review manifest',
            'Original installer/lock journal/CAS/recovery adapter verified; original pointer byte/state preimage unchanged',
            'Protected physical42 closure + original canonical24 checks and genuine loader runtime qualification',
            'Original Hermes applicable finite review/deployment resources, issuer/decision and actual unspent records'],
        required_live_inputs=[])
    return definition


def check_preimage(definition, observation):
    expected = definition.get('cas_preconditions')
    require(type(expected) is dict and type(observation) is dict
            and set(observation) == set(expected), 'cas_observation_shape')
    require(observation == expected, 'cas_preimage_changed')
    return {'result': 'EXPECTED_PREIMAGE_ONLY', 'installation_authorized': False,
            'state_and_lock_adapter_verified': False, 'production_execution': False}


def read_input(name):
    path = Path(name)
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'input_physical_file')
    require(path.stat().st_size <= MAX_INPUT, 'input_bound')
    raw = path.read_bytes()
    require(len(raw) <= MAX_INPUT, 'input_bound')
    return raw


def main():
    parser = argparse.ArgumentParser()
    for name in ('scope24', 'refs40', 'migration', 'versions'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--context')
    parser.add_argument('--context-sha256')
    parser.add_argument('--owner-scope')
    parser.add_argument('--descriptors')
    parser.add_argument('--descriptors-sha256')
    args = parser.parse_args()
    keyword = {}
    if args.descriptors:
        require(args.descriptors_sha256, 'descriptor_arguments')
        descriptors = read_input(args.descriptors)
        require(sha(descriptors) == args.descriptors_sha256, 'context_input_pin')
        texts = decode(descriptors)
        require(type(texts) is dict and all(type(v) is str for v in texts.values()), 'descriptor_text_capsule')
        keyword['descriptor_raws'] = {k: v.encode('utf-8') for k, v in texts.items()}
    else:
        require(not args.descriptors_sha256, 'partial_context')
    if args.context:
        require(args.context_sha256 and args.owner_scope and args.descriptors, 'context_arguments')
        context = read_input(args.context)
        require(sha(context) == args.context_sha256, 'context_input_pin')
        keyword.update(context_raw=context, owner_scope_raw=read_input(args.owner_scope))
    else:
        require(not any((args.context_sha256, args.owner_scope)), 'partial_context')
    result = build_definition(*(read_input(getattr(args, key)) for key in ('scope24', 'refs40', 'migration', 'versions')), **keyword)
    sys.stdout.buffer.write(encoded(result))


if __name__ == '__main__':
    main()
