"""Finite Source/disposition checks; no operator invocation or Root metadata IO."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path

FORWARD = 'evidence/daemon-R11-source-forward.json'
FORWARD_SHA = '3698cbcb6bb10963cbbb9d2f9c66b9ac79e5c177a03de314eb89bf677b1f5c0a'
OPERATOR_SHA = '3be5d19d02fed1ee6b9efa9fc362f715977213802fd15695f36a2f57270a7359'


def need(ok, reason):
    if not ok:
        raise ValueError('R11_Source:' + reason)


def declarations(raw):
    return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(raw).body
            if isinstance(n, (ast.FunctionDef, ast.ClassDef))}


def validate(root):
    root = Path(root).resolve(strict=True)
    spec = importlib.util.spec_from_file_location('_current_source_reader', root/'tools/validate_combined341_source.py')
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    raw = reader.checked(root, FORWARD)
    need(hashlib.sha256(raw).hexdigest() == FORWARD_SHA, 'FROZEN_FORWARD')
    value = json.loads(raw)
    need(value['schema'] == 'R19_fixed_R11_operator_Source_forward_v1' and
         value['Source_only'] is True and value['runtime_GO'] is False and
         value['Root_or_Worker_or_02_writes'] is False and
         value['old_831b_source_and_reports_unchanged'] is True and
         value['old_831b_disposition'] ==
         'HISTORICAL_HOLD_NOT_CURRENT_ADOPTER_RUNTIME_EXECSTART_HASH_FALSE_POSITIVE' and
         value['R10_hook_disposition'] == 'HISTORICAL_UNADOPTED_MISSED_PRESIGN_NO_GRANT' and
         value['new_operator_disposition'] ==
         'FINITE_SOURCE_CANDIDATE_ONLY_FINAL_J_HOOK_AND_MAIN_FRESH_BINDINGS_PENDING' and
         value['no_research_or_service_adoption_proven'] is True, 'EXPLICIT_SOURCE_NOT_ADOPTION')
    prior = value['old_combined341_forward']
    reader.checked(root, prior['path'], {k: prior[k] for k in ('bytes', 'sha256')})
    reader.checked(root, 'tools/root_ops/original_daemon/Root_original_daemon_controlled_adoption.Source.py',
                   dict(bytes=22336, sha256='831b9d20aa187eefb90f22d0bda4e8facb4c6a2ba3bc7d23dcd603d6cfd6edb0'))
    refs = value['refs']
    need(len(refs) == 10 and len({r['path'] for r in refs.values()}) == 10, 'CLOSED_REFS')
    bodies = {name: reader.checked(root, ref['path'], {k: ref[k] for k in ('bytes', 'sha256')})
              for name, ref in refs.items()}
    manifest = json.loads(bodies['manifest.original.json'])
    manifest_files = {r['file']: r for r in manifest['files']}
    operator = refs['operator']
    need(operator['path'] == 'tools/root_ops/original_daemon/Root_R11_forward_unstarted_candidate.Source.py' and
         operator['bytes'] == 30747 and operator['sha256'] == OPERATOR_SHA and
         manifest['Root_actions'] is False and manifest['old_R1'] == 'PRESERVED_HOLD_NO_RESTART' and
         manifest_files['Root_R11_forward_unstarted_candidate.Source.py']['sha256'] == OPERATOR_SHA,
         'ORIGINAL_OPERATOR_AND_HISTORY')
    p1 = json.loads(bodies['independent-P1.original.json'])
    need(p1['decision'] == 'PASS_FINITE_FIXED_R11_SOURCE_ONLY_NOT_ROOT_PREFLIGHT_RUNTIME_OR_RESEARCH_GO' and
         p1['Root_or_network_or_business_actions'] is False and p1['operator']['sha256'] == OPERATOR_SHA and
         p1['reviewed_manifest']['sha256'] == refs['manifest.original.json']['sha256'] and
         p1['actual_checks']['author_21_method_suite_independently_executed'] ==
         {'errors': 0, 'exit_code': 0, 'failures': 0, 'methods': 21}, 'P1_SCOPE')
    need(declarations(bodies['original_test']) == declarations(bodies['CI_test_adapter']),
         'ALL_TEST_FUNCTION_CLASS_AST_IDENTICAL')
    need(sum(isinstance(n, ast.FunctionDef) and n.name.startswith('test_') for n in
         next(n for n in ast.parse(bodies['CI_test_adapter']).body if isinstance(n, ast.ClassDef) and n.name == 'Tests').body) == 21,
         'EXACT21_TEST_METHODS')
    fixture = json.loads(bodies['historical_unit_example'])
    need(fixture['schema'] == 'EXPLICIT_TEST_INPUT_HISTORICAL_PUBLIC_BASELINE_NOT_LIVE_ROOT_PROOF' and
         fixture['Root_ownership_systemd_actions_private_journal_are_synthetic_in_test'] is True and
         fixture['not_fresh_Root_authority_or_adoption'] is True, 'FIXTURE_NOT_ROOT_PROOF')
    for name in ('operator', 'original_test', 'CI_test_adapter'):
        compile(bodies[name], '<R11 frozen Source only>', 'exec', dont_inherit=True)
    return dict(target=operator['path'], bytes=operator['bytes'], sha256=operator['sha256'],
                Source_only=True, runtime_GO=False, old_831b='HISTORICAL_HOLD', fixture_methods=21)


if __name__ == '__main__':
    print(json.dumps(validate(Path(__file__).resolve().parents[1]), sort_keys=True))
