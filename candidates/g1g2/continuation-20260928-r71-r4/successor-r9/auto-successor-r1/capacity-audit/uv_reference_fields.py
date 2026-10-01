"""Exact old-upgrade cache field typing for the original consumer proof.

No IO, policy issuance, mutation, scheduler, or safe flag. Diagnostic literal
typing needs no review. Filtering is called only after SemanticTrust validation.
"""
import copy
import json
from pathlib import PurePosixPath
import re

MODE = 'READ_AUDIT_FIELDS'
CONTRACT = 'ALL_USES_OF_EXACT_FIELDS_ARE_METADATA_ONLY'
OLD_CACHE_ROOTS = (
    '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade/cache',
    '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912/hermes-upgrade/cache',
)
MAX_FIELDS = 64
MAX_NODES = 200000


def cache_root(value):
    if not isinstance(value, str) or str(PurePosixPath(value)) != value or '..' in PurePosixPath(value).parts:
        return None
    return next((root for root in OLD_CACHE_ROOTS if value == root or value.startswith(root + '/')), None)


def inspect_literals(value):
    """PATH_LITERAL_ONLY is an observation, never proof of no dereference."""
    pending, result, count = [('', value)], [], 0
    while pending:
        pointer, item = pending.pop()
        count += 1
        if count > MAX_NODES:
            raise ValueError('field_json_node_budget')
        if isinstance(item, dict):
            pending.extend((pointer + '/' + k.replace('~', '~0').replace('/', '~1'), v) for k, v in item.items())
        elif isinstance(item, list):
            pending.extend((pointer + '/' + str(i), v) for i, v in enumerate(item))
        elif cache_root(item):
            result.append({'pointer': pointer, 'value': item, 'target': cache_root(item),
                           'dependency_class': 'PATH_LITERAL_ONLY', 'dereference_proven': False})
            if len(result) > MAX_FIELDS:
                raise ValueError('field_literal_budget')
    return sorted(result, key=lambda x: x['pointer'])


def field_view(value, fields, mutations):
    """Return a graph-only view; keep full data bytes pinned and read-required."""
    targets = {m['target'] for m in mutations}
    if not targets or not targets <= set(OLD_CACHE_ROOTS):
        raise ValueError('field_mode_requires_exact_old_cache_scope')
    if not isinstance(fields, list) or not 1 <= len(fields) <= MAX_FIELDS:
        raise ValueError('bounded_exact_fields_required')
    observations = {x['pointer']: x['value'] for x in inspect_literals(value)}
    view, seen = copy.deepcopy(value), set()
    for field in fields:
        if not isinstance(field, dict) or set(field) != {'pointer', 'value'}:
            raise ValueError('exact_field_identity_required')
        pointer, expected = field['pointer'], field['value']
        if (not isinstance(pointer, str) or not pointer.startswith('/') or pointer in seen
                or re.search(r'~(?![01])', pointer) or observations.get(pointer) != expected
                or cache_root(expected) not in targets):
            raise ValueError('field_pointer_or_value_mismatch')
        seen.add(pointer)
        parts = [s.replace('~1', '/').replace('~0', '~') for s in pointer[1:].split('/')]
        parent = view
        for part in parts[:-1]:
            parent = parent[int(part)] if isinstance(parent, list) else parent[part]
        leaf = int(parts[-1]) if isinstance(parent, list) else parts[-1]
        parent[leaf] = None
    return json.dumps(view, ensure_ascii=False, sort_keys=True)


def maintenance_options(target, trust):
    if trust is None:
        return {}
    if (str(target.get('path')) not in OLD_CACHE_ROOTS or target.get('classification') != 'CACHE'
            or target.get('kind') != 'remove_tree'):
        raise ValueError('semantic_maintenance_requires_exact_old_cache_scope')
    return {'semantic_trust': trust}


def validate_behavior(entry, evidence):
    modes = entry.get('reviewed_modes')
    if (not isinstance(modes, list) or not 1 <= len(modes) <= 16
            or any(not isinstance(m, str) or not m.strip() for m in modes)
            or len(set(modes)) != len(modes)):
        raise ValueError('explicit_reader_modes_required')
    if (not isinstance(evidence, dict) or evidence.get('schema_version') != 'cache_field_behavior_v1'
            or evidence.get('application_reader') != entry['application_reader']
            or evidence.get('data') != entry['data'] or evidence.get('reader') != entry['reader']
            or evidence.get('status') != 'PASS' or evidence.get('modes') != modes):
        raise ValueError('field_behavior_binding_required')
    uses = evidence.get('observations')
    if not isinstance(uses, list) or len(uses) != len(entry['fields']):
        raise ValueError('field_behavior_coverage_required')
    expected = {(f['pointer'], f['value']) for f in entry['fields']}
    found = set()
    for row in uses:
        key = (row['pointer'], row['value'])
        kinds = row.get('uses')
        if (key in found or key not in expected or not isinstance(kinds, list) or not kinds
                or any(k not in ('PATH_LITERAL_ONLY', 'READ_MANIFEST_METADATA_OR_HASH') for k in kinds)
                or row.get('modes') != modes):
            raise ValueError('runtime_restore_inflight_or_unresolved_field_use')
        found.add(key)
    if found != expected:
        raise ValueError('field_behavior_coverage_required')
