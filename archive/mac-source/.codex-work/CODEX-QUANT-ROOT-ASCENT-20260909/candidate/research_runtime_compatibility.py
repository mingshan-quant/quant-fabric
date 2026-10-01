"""Explicit execution-envelope compatibility, never an economic-program rewrite."""
import copy
import hashlib
import json
from pathlib import Path
import re

RELATIVE = '09_configs/research_program_runtime_bindings_v1.json'
FIELDS = {'version', 'package_hash', 'source_hash', 'manifest_identity_hash'}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def load_bounded(path):
    if path.is_symlink() or path.stat().st_size > 65536:
        raise ValueError('runtime_binding_regular_bounded_file_required')
    raw = path.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def valid_identity(identity):
    return (isinstance(identity, dict) and set(identity) == FIELDS
            and isinstance(identity['version'], str)
            and re.fullmatch(r'1\.1\.23\.[0-9]{1,5}', identity['version'])
            and all(isinstance(identity[k], str) and re.fullmatch('[0-9a-f]{64}', identity[k])
                    for k in FIELDS - {'version'}))


def apply_runtime_successor(task, program, root):
    path = Path(root)/RELATIVE
    if not path.exists():
        return task
    registry, registry_sha = load_bounded(path)
    if (not isinstance(registry, dict) or set(registry) != {'schema', 'bindings'}
            or registry['schema'] != 'research_runtime_compatibility_v1'
            or not isinstance(registry['bindings'], list) or len(registry['bindings']) > 8):
        raise ValueError('runtime_compatibility_registry_invalid')
    matches = [b for b in registry['bindings'] if b.get('program_id') == program['program_id']]
    if not matches:
        return task
    if len(matches) != 1:
        raise ValueError('runtime_compatibility_ambiguous')
    binding = matches[0]
    if set(binding) != {'program_id', 'program_semantic_sha256', 'from_worker', 'to_worker',
                        'revision', 'change_class', 'engineering_evidence'}:
        raise ValueError('runtime_compatibility_fields')
    if (binding['program_semantic_sha256'] != digest(program)
            or not valid_identity(binding['from_worker']) or not valid_identity(binding['to_worker'])
            or binding['change_class'] != 'RESULT_SERIALIZATION_ONLY_WITH_SEPARATE_ACCOUNTING_CORRECTION'
            or not isinstance(binding['revision'], str) or not re.fullmatch('[a-z0-9_-]{1,80}', binding['revision'])
            or program.get('research_only') is not True or program.get('no_automatic_promotion') is not True
            or program.get('sample_class') != 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS'):
        raise ValueError('runtime_compatibility_scope')
    reference = binding['engineering_evidence']
    if (not isinstance(reference, dict) or set(reference) != {'path', 'sha256'}
            or not isinstance(reference['path'], str) or not reference['path'].startswith('04_reports/')
            or '..' in Path(reference['path']).parts):
        raise ValueError('runtime_compatibility_evidence_scope')
    proof_path = Path(root)/reference['path']
    if proof_path.is_symlink() or proof_path.resolve() != proof_path.absolute():
        raise ValueError('runtime_compatibility_evidence_path')
    proof, proof_sha = load_bounded(proof_path)
    if (proof_sha != reference['sha256'] or proof.get('builder_checks') != 'PASS'
            or proof.get('original_execution_rerun') is not False
            or proof.get('from_worker') != binding['from_worker']
            or proof.get('to_worker') != binding['to_worker']):
        raise ValueError('runtime_compatibility_evidence_mismatch')
    if task.get('params', {}).get('require_cashflow_worker_identity') != binding['from_worker']:
        raise ValueError('runtime_compatibility_source_mismatch')
    result = copy.deepcopy(task)
    result['require_worker_version'] = 'V'+binding['to_worker']['version']
    result['params']['require_cashflow_worker_identity'] = binding['to_worker']
    result['params']['execution_runtime_revision'] = {
        'schema': 'research_runtime_compatibility_v1', 'revision': binding['revision'],
        'registry_sha256': registry_sha, 'engineering_evidence': reference,
        'original_required_worker': binding['from_worker'],
        'economic_program_unchanged': True}
    return result
