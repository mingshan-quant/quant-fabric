"""Offline regression of actual controller functions against the retained package.

No controller loop, admission write, network, dispatch, or economic execution.
Only canonical history is isolated as empty; all task/hash/metadata checks run.
"""
import argparse
import ast
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import types
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
N = HERE.parent
C = N.parent
CORRECTION = N / 'version-binding-correction'
PRE = CORRECTION / 'preimage'
ROUND = PRE / '11_packages/research_supply/economic-loop-c01-governed-r9-child-01/requests/001'
PACKAGE = ROUND / 'materialized'
REL = Path('11_packages/research_programs/economic-loop-c01-governed-r9-child-01-run-01')
SAFE = C / 'source/10_scripts/safe_task_ingestion.py'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def body(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2) + '\n').encode()


def extract(path, functions, assignments, scope):
    tree = ast.parse(path.read_bytes())
    selected = [n for n in tree.body if
        isinstance(n, ast.FunctionDef) and n.name in functions or
        isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in assignments for t in n.targets)]
    if {n.name for n in selected if isinstance(n, ast.FunctionDef)} != set(functions):
        raise ValueError('missing_source_function')
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), 'exec'), scope)
    return scope


def controller(path, root):
    scope = {'ROOT': root, 'Path': Path, 'datetime': datetime, 'timezone': timezone,
             'hashlib': hashlib, 'json': json, 're': re}
    extract(path, {'digest', 'file_sha', 'load', 'timestamp', 'resolve', 'validate_program',
                  'select_trial', 'build_task', 'validate_registered_task'},
            {'SCHEMA', 'KINDS', 'TERMINAL'}, scope)
    # The unit fixture has no admitted tasks or outcomes. Use real selection logic.
    scope['program_runtime'] = lambda p, r: (scope['select_trial'](p, [], {}, datetime.now(timezone.utc)), {})
    return scope


def metadata(root):
    mod = types.ModuleType('safe_task_ingestion')
    mod.__dict__.update(ROOT=root, Path=Path, re=re, json=json, hashlib=hashlib)
    extract(SAFE, {'canonical_contract_sha256', '_is_sha256',
                  'lookup_deterministic_validator_metadata_contract',
                  'deterministic_validator_metadata_bundle_path',
                  'validate_deterministic_validator_metadata_contract'},
            {'VALIDATOR_METADATA_BUNDLE', 'VALIDATOR_METADATA_REGISTRY',
             'VALIDATOR_METADATA_REGISTRY_SCHEMA', 'VALIDATOR_METADATA_CONTRACT_SCHEMA',
             'VALIDATOR_METADATA_CONTRACT_HASH_ALGORITHM', 'VALIDATOR_METADATA_CONTENT_ADDRESSED_NAME'}, mod.__dict__)
    return mod


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--candidate', type=Path, default=CORRECTION / 'candidate/research_program_controller.py')
    args = parser.parse_args()
    candidate = args.candidate.resolve()
    inputs = [p for p in PRE.rglob('*') if p.is_file()]
    inputs += [candidate, SAFE, CORRECTION / 'source-inventory.json', Path(__file__).resolve()]
    pins = {str(p): sha(p.read_bytes()) for p in inputs}
    inventory = json.loads((CORRECTION / 'source-inventory.json').read_bytes())
    for relative, ref in inventory.items():
        if pins[str(PRE / relative)] != ref['sha256']:
            raise ValueError('fresh_inventory_mismatch:' + relative)
    frozen_task = json.loads((PACKAGE / REL / 'trial.task.json').read_bytes())
    frozen_program = json.loads((PACKAGE / REL / 'program.json').read_bytes())
    entry = json.loads((PACKAGE / REL / 'metadata-registry-entries.json').read_bytes())
    records = []
    with tempfile.TemporaryDirectory(prefix='isolated-', dir=HERE) as temporary:
        root = Path(temporary)
        local_program = root / REL / 'program.json'
        local_task = root / REL / 'trial.task.json'
        local_program.parent.mkdir(parents=True)
        (root / '09_configs').mkdir()
        bundle = frozen_task['params']['deterministic_validator_metadata']['bundle_filename']
        (root / '11_packages' / bundle).write_bytes((PACKAGE / '11_packages' / bundle).read_bytes())
        (root / '11_packages/deterministic_validator_metadata_contract_registry_v1.json').write_bytes(body(entry))
        current = controller(candidate, root)
        old = controller(PRE / '10_scripts/research_program_controller.py', root)
        meta = metadata(root)

        def prepare(task=None, program_change=None):
            payload = copy.deepcopy(frozen_task if task is None else task)
            local_task.write_bytes(body(payload))
            program = copy.deepcopy(frozen_program)
            program['trials'][0]['task_payload_sha256'] = sha(local_task.read_bytes())
            if program_change:
                program_change(program)
            local_program.write_bytes(body(program))
            registry = {'programs': [{'enabled': True, 'path': str(REL / 'program.json'),
                                     'sha256': sha(local_program.read_bytes())}]}
            (root / '09_configs/research_programs_v1.json').write_bytes(body(registry))
            selection = current['select_trial'](program, [], {}, datetime.now(timezone.utc))
            return current['build_task'](program, selection, root)

        def case(name, operation, expected=None):
            try:
                operation()
            except ValueError as exc:
                error = str(exc)
                if expected is None or not error.startswith(expected):
                    raise AssertionError(name + ': unexpected ' + error) from exc
            else:
                error = None
                if expected is not None:
                    raise AssertionError(name + ': unexpected PASS')
            records.append({'case': name, 'expected_error_prefix': expected, 'actual_error': error, 'passed': True})

        with patch.dict(sys.modules, {'safe_task_ingestion': meta}):
            task = prepare()
            case('actual_frozen_bare_preimage_reproduces_blocker', lambda: old['validate_registered_task'](task, root), 'program_cashflow_worker_required')
            case('actual_frozen_bare_candidate_passes', lambda: current['validate_registered_task'](task, root))
            historical = copy.deepcopy(frozen_task)
            historical['require_worker_version'] = 'V1.1.23.130'
            historical_task = prepare(historical)
            case('rollback_1_preimage_frozen_V_accepts', lambda: old['validate_registered_task'](historical_task, root))
            original_bare = prepare()
            case('rollback_2_candidate_original_bare_accepts', lambda: current['validate_registered_task'](original_bare, root))
            reloaded_preimage = controller(PRE / '10_scripts/research_program_controller.py', root)
            historical_task = prepare(historical)
            case('rollback_3_reloaded_preimage_frozen_V_accepts', lambda: reloaded_preimage['validate_registered_task'](historical_task, root))
            original_bare = prepare()
            case('rollback_4_reloaded_preimage_original_bare_rejects', lambda: reloaded_preimage['validate_registered_task'](original_bare, root), 'program_cashflow_worker_required')
            for prefix in ('', 'V', 'v'):
                payload = copy.deepcopy(frozen_task)
                payload['require_worker_version'] = prefix + '1.1.23.130'
                matched = prepare(payload)
                case('matching_frozen_envelope_alias_' + repr(prefix), lambda: current['validate_registered_task'](matched, root))
            for prefix in ('V', 'v'):
                mutated = prepare()
                mutated['require_worker_version'] = prefix + '1.1.23.130'
                case('alias_cannot_bypass_frozen_envelope_' + prefix, lambda: current['validate_registered_task'](mutated, root), 'program_task_envelope_mutation:require_worker_version')
            for envelope in ('VV1.1.23.130', 'vv1.1.23.130', 'Vv1.1.23.130', '1.1.23.131',
                             '1.1.23.102', ' 1.1.23.130', '1.1.23.130 ', None, 130):
                payload = copy.deepcopy(frozen_task)
                payload['require_worker_version'] = envelope
                matched = prepare(payload)
                case('matched_bad_envelope_' + repr(envelope), lambda: current['validate_registered_task'](matched, root), 'program_cashflow_worker_required')
            for version in ('1.1.23.102', '1.1.23', '1.1.23.130.1', 'V1.1.23.130', 'v1.1.23.130',
                            '1.1.-23.130', '1.1.23.+130', '1.1.23.130x', '1.1.23.130\n',
                            '1.1.23.\u0661\u0663\u0660', '', None, 130):
                payload = copy.deepcopy(frozen_task)
                payload['require_worker_version'] = version
                payload['params']['require_cashflow_worker_identity']['version'] = version
                matched = prepare(payload)
                case('matched_bad_identity_version_' + repr(version), lambda: current['validate_registered_task'](matched, root), 'program_cashflow_worker_required')
            for version in ('1.1.23.103', '1.1.23.130'):
                payload = copy.deepcopy(frozen_task)
                payload['require_worker_version'] = version
                payload['params']['require_cashflow_worker_identity']['version'] = version
                payload['params']['require_worker_version'] = version
                matched = prepare(payload)
                case('matched_minimum_or_current_' + version, lambda: current['validate_registered_task'](matched, root))
            for field in ('version', 'source_hash', 'package_hash', 'manifest_identity_hash'):
                mutated = prepare()
                mutated['params']['require_cashflow_worker_identity'][field] = 'different'
                case('cashflow_identity_mutation_' + field, lambda: current['validate_registered_task'](mutated, root), 'program_task_parameter_mutation:require_cashflow_worker_identity')
            for field, value in [('require_worker_version', 'V1.1.23.130'), ('research_only', False),
                                 ('live_forbidden', False), ('dry_run_forbidden', False),
                                 ('require_trade_cashflows', False), ('strategy_file_sha256', '0' * 64),
                                 ('research_semantic_sha256', '0' * 64), ('experiment_kind', 'REPLICATION'),
                                 ('oos_timerange', '20300101-20300201'), ('fee', 0),
                                 ('deterministic_validator_metadata', {})]:
                mutated = prepare()
                expected_error = ('program_task_parameter_mutation:' + field if field in mutated['params']
                                  else 'unfrozen_program_execution_parameters')
                mutated['params'][field] = value
                case('full_params_mutation_' + field, lambda: current['validate_registered_task'](mutated, root), expected_error)
            mutated = prepare()
            mutated['params']['unfrozen_extra'] = True
            case('unknown_param', lambda: current['validate_registered_task'](mutated, root), 'unfrozen_program_execution_parameters')
            mutated = prepare()
            mutated['required_capabilities'].remove('freqtrade_trade_cashflow_evidence_v1')
            case('capability_changed_after_freeze', lambda: current['validate_registered_task'](mutated, root), 'program_task_envelope_mutation:required_capabilities')
            payload = copy.deepcopy(frozen_task)
            payload['required_capabilities'].remove('freqtrade_trade_cashflow_evidence_v1')
            matched = prepare(payload)
            case('missing_capability_even_when_frozen', lambda: current['validate_registered_task'](matched, root), 'program_cashflow_capability_required')
            for field in ('research_only', 'live_forbidden', 'dry_run_forbidden', 'require_trade_cashflows'):
                payload = copy.deepcopy(frozen_task)
                payload['params'][field] = False
                case('frozen_unsafe_intent_' + field, lambda: prepare(payload), 'execution_')
            for field, value in [('candidate_stage', 'validation'), ('oos_timerange', '20300101-20300201')]:
                payload = copy.deepcopy(frozen_task)
                payload['params'][field] = value
                case('frozen_protected_intent_' + field, lambda: prepare(payload), 'protected_outcomes_forbidden')
            payload = copy.deepcopy(frozen_task)
            payload['params']['deterministic_validator_metadata']['bundle_sha256'] = '0' * 64
            matched = prepare(payload)
            case('real_metadata_validator_rejects_corrupt_frozen_hash', lambda: current['validate_registered_task'](matched, root), 'program_metadata_contract:')
            matched = prepare()
            local_task.write_bytes(local_task.read_bytes() + b' ')
            case('task_payload_hash_binding', lambda: current['validate_registered_task'](matched, root), 'task_payload_hash_mismatch')
            matched = prepare()
            local_program.write_bytes(local_program.read_bytes() + b' ')
            case('program_registry_hash_binding', lambda: current['validate_registered_task'](matched, root), 'program_admission_hash')
    if any(sha(Path(p).read_bytes()) != h for p, h in pins.items()):
        raise AssertionError('retained_input_mutated')
    report = {'classification': 'BUILDER_LOCAL_REGRESSION_NOT_ACCEPTANCE', 'passed': True,
              'test_count': len(records), 'testresults': records, 'candidate_sha256': pins[str(candidate)],
              'source_reference': {'path': str(candidate), 'sha256': pins[str(candidate)]},
              'preimage_reference': {'path': str(PRE / '10_scripts/research_program_controller.py'),
                  'sha256': pins[str(PRE / '10_scripts/research_program_controller.py')]},
              'input_pins': [{'path': p, 'sha256': h} for p, h in sorted(pins.items())],
              'actual_fields': {'envelope': frozen_task['require_worker_version'],
                  'params_version': frozen_task['params']['require_worker_version'],
                  'cashflow_identity': frozen_task['params']['require_cashflow_worker_identity']},
              'scope': ['Actual complete validate_registered_task, build_task, validate_program and select_trial AST bodies.',
                        'Actual archived metadata validation and lookup bodies with retained bundle/registry.',
                        'Only history isolated as empty. No canonical DB/gateway/dispatch/Worker execution.',
                        'Synthetic alias cases hash-bind their own local fixture; original package is never changed.',
                        'Main current-metadata prospective integration evidence is separate qualification.json.'],
              'frozen_inputs_unchanged': True, 'production_writes': False,
              'rollback_proof': {'functional': True, 'production_rollback': False,
                  'sequence': ['preimage:V:PASS', 'candidate:bare:PASS',
                               'reloaded_preimage:V:PASS', 'reloaded_preimage:bare:program_cashflow_worker_required'],
                  'historical_V_fixture': 'Synthetic hash-bound local alias of retained task; not changed historical intent.'},
              'assertion_mode': 'No assert statements; explicit conditions and raised exceptions remain active under -O.',
              'model_calls': 0, 'economic_dispatch': False, 'acceptance': False}
    out = HERE / 'results.json'
    if out.is_symlink():
        raise ValueError('output_symlink')
    out.write_bytes(body(report))
    print(json.dumps({'passed': len(records), 'candidate_sha256': report['candidate_sha256'],
                      'results_sha256': sha(out.read_bytes())}, indent=2))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        path = Path(sys.argv[sys.argv.index('--candidate') + 1]).resolve() if '--candidate' in sys.argv else CORRECTION / 'candidate/research_program_controller.py'
        failure = {'passed': False, 'candidate_sha256': sha(path.read_bytes()) if path.is_file() else None,
                   'source_reference': str(path), 'testresults': [{'passed': False, 'error': str(exc)}],
                   'classification': 'BUILDER_LOCAL_REGRESSION_NOT_ACCEPTANCE', 'acceptance': False}
        output = HERE / 'results.json'
        if not output.is_symlink():
            output.write_bytes(body(failure))
        raise
