"""Staged adapter only. New balance class needs verified caller context and a result gate."""
import hashlib
import json
from pathlib import Path
import re

import legacy_runtime_compatibility as legacy
from future_initial_balance_binding import CHANGE_CLASS, apply_future_binding, require

RELATIVE, FIELDS, digest = legacy.RELATIVE, legacy.FIELDS, legacy.digest
valid_identity = legacy.valid_identity


def load_bounded(path):
    require(path.is_file() and not path.is_symlink() and path.resolve() == path.absolute() and
            path.stat().st_size <= 65536, 'runtime_binding_regular_bounded_file_required')
    raw = path.read_bytes()
    require(len(raw) <= 65536, 'runtime_binding_regular_bounded_file_required')
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'runtime_binding_duplicate_json_key')
            result[key] = value
        return result
    def constant(_):
        raise ValueError('runtime_binding_nonfinite_json')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant), hashlib.sha256(raw).hexdigest()


def apply_runtime_successor(task, program, root, *, context=None,
                            trusted_context_sha256=None, now=None):
    path = Path(root) / RELATIVE
    if not path.exists():
        return task
    registry, registry_sha = load_bounded(path)
    require(isinstance(registry, dict) and set(registry) == {'schema', 'bindings'} and
        registry['schema'] == 'research_runtime_compatibility_v1' and
        isinstance(registry['bindings'], list) and len(registry['bindings']) <= 8 and
        all(isinstance(item, dict) for item in registry['bindings']), 'runtime_compatibility_registry_invalid')
    matches = [item for item in registry['bindings'] if item.get('program_id') == program['program_id']]
    if not matches:
        return task
    require(len(matches) == 1, 'runtime_compatibility_ambiguous')
    binding = matches[0]
    if binding.get('change_class') != CHANGE_CLASS:
        target = binding.get('to_worker') or {}
        if valid_identity(target) and int(target['version'].split('.')[-1]) >= 107 and 'initial_balance' in task.get('params', {}):
            raise ValueError('initial_balance_requires_explicit_execution_correction_class')
        result = legacy.apply_runtime_successor(task, program, root)
        actual = result.get('params', {}).get('require_cashflow_worker_identity') or {}
        require(not (valid_identity(actual) and int(actual['version'].split('.')[-1]) >= 107 and
            'initial_balance' in result.get('params', {})),
            'initial_balance_requires_explicit_execution_correction_class')
        return result
    require(set(binding) == {'program_id', 'program_semantic_sha256', 'from_worker', 'to_worker',
        'revision', 'change_class', 'engineering_evidence'}, 'runtime_compatibility_fields')
    require(isinstance(binding['revision'], str) and re.fullmatch('[a-z0-9_-]{1,80}', binding['revision']),
            'runtime_compatibility_revision')
    reference = binding['engineering_evidence']
    require(isinstance(reference, dict) and set(reference) == {'path', 'sha256'} and
        isinstance(reference['path'], str) and reference['path'].startswith('04_reports/') and
        '..' not in Path(reference['path']).parts, 'runtime_compatibility_evidence_scope')
    proof, proof_sha = load_bounded(Path(root) / reference['path'])
    require(isinstance(proof, dict) and proof_sha == reference['sha256'], 'runtime_compatibility_evidence_mismatch')
    return apply_future_binding(task, program, binding, proof, registry_sha,
                                context, trusted_context_sha256, now)
