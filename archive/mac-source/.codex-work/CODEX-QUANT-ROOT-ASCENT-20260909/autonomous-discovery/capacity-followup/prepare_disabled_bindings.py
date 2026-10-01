#!/usr/bin/env python3
"""Hash a final combined tree twice; stage two DISABLED policies, no imports of Main."""
import argparse
import copy
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent / 'candidate'))
sys.path.insert(0, str(BASE / 'candidate'))
import research_governance_consumer as g
from autonomous_development_capacity import ENVELOPE


def snapshot(root, expected_program_sha256):
    root = Path(root).resolve()
    names = {p.name for p in (BASE.parent / 'candidate').glob('*.py')}
    names.update(p.name for p in (BASE / 'candidate').glob('*.py'))
    names.add('capacity_guard.py')
    code = {name: g.sha(g.scoped(root, '10_scripts/' + name, ['10_scripts'])) for name in sorted(names)}
    graph = g.controller_pin_snapshot(root)
    path = root / '09_configs/research_programs_v1.json'
    registry_sha = g.sha(path)
    registry = g.read_json(path)
    if registry.get('schema_version') != 'governed_research_program_registry_v1':
        raise ValueError('registry_schema')
    refs = [r for r in registry['programs'] if r.get('enabled')]
    if len(refs) != 1 or refs[0]['sha256'] != expected_program_sha256:
        raise ValueError('exact_current_program_required')
    ref = refs[0]
    path = g.scoped(root, ref['path'], ['09_configs', '04_reports', '11_packages'])
    program = g.read_json(path)
    if g.sha(path) != ref['sha256'] or program.get('sample_class') != g.SAMPLE:
        raise ValueError('current_program_pin_or_scope_invalid')
    return {'code_sha256': code, 'main_controller_pins': graph,
            'program_registry_sha256': registry_sha,
            'program_binding': {'program_id': program['program_id'], 'program_sha256': ref['sha256'],
                                'proposal_scope': 'FROZEN_TRIAL_REFERENCES_ONLY'}}


def prepare(root, template, expected_program_sha256):
    before = snapshot(root, expected_program_sha256)
    policy = copy.deepcopy(template)
    policy.update(enabled=False, capacity_envelope=copy.deepcopy(ENVELOPE),
                  code_sha256=before['code_sha256'], main_controller_pins=before['main_controller_pins'])
    pending = []
    for key in ('authority_receipt', 'data_scopes', 'seed_tasks'):
        if not policy.get(key):
            pending.append(key + '_unbound')
    # Read only explicit development references; never discover/derive a seed.
    import autonomous_development as owner
    if policy.get('authority_receipt'):
        authority = owner.frozen(Path(root), policy['authority_receipt'])
        if authority.get('capacity_envelope_sha256') != g.digest(ENVELOPE):
            raise ValueError('standing_authority_capacity_hash_not_reviewed')
    for ref in policy.get('data_scopes', []):
        scope = owner.frozen(Path(root), ref)
        if scope.get('capacity_envelope_sha256') != g.digest(ENVELOPE):
            raise ValueError('data_scope_capacity_hash_not_reviewed')
    for ref in policy.get('seed_tasks', []):
        seed = owner.frozen(Path(root), ref)
        if seed.get('task_type') != 'freqtrade_min_backtest':
            raise ValueError('ordinary_development_seed_only_no_recovery_adapter')
        params = seed.get('params') or {}
        if (params.get('candidate_stage') != 'discovery' or params.get('oos_timerange') or
                params.get('forward_timerange') or params.get('research_only') is not True):
            raise ValueError('seed_development_scope_required')
    policy['integration_status'] = 'DISABLED_FINAL_COMBINED_PINS_FOR_MAIN_REVIEW'
    policy['integration_observation'] = {
        'program_registry_sha256': before['program_registry_sha256'],
        'program_binding': before['program_binding'], 'unbound_inputs': pending,
        'seed_result_verified': False, 'no_automatic_enable': True}
    governance = {'schema_version': g.SCHEMA, 'enabled': False,
        **before['main_controller_pins'], 'program_bindings': [before['program_binding']],
        'typed_compiler_sha256': before['code_sha256']['research_opportunity_compiler.py'],
        'proposal_receiver': 'observer_candidate_bridge',
        'proposal_owner_sources': {name: before['code_sha256'][name] for name in
                                  ('research_opportunity_compiler.py', 'strategy_family_proposer.py')},
        'staging_status': 'DISABLED_FINAL_COMBINED_PINS_FOR_MAIN_REVIEW'}
    if snapshot(root, expected_program_sha256) != before:
        raise ValueError('combined_tree_changed_during_binding')
    return policy, governance, before


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--template', type=Path, default=BASE.parent / 'policy.template.json')
    parser.add_argument('--expected-program-sha256', required=True)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    output.relative_to(BASE)
    if output.is_relative_to(args.root.resolve()):
        raise ValueError('output_must_be_outside_inspected_tree')
    policy, governance, observed = prepare(args.root.resolve(), g.read_json(args.template), args.expected_program_sha256)
    for name, value in [('autonomous_development_v1.disabled.json', policy),
                        ('research_governance_consumer_v1.disabled.json', governance),
                        ('combined-source-observation.json', observed)]:
        g.atomic(output / name, value)
    print(json.dumps({'status': 'DISABLED_BINDINGS_ONLY', 'output': str(output),
                      'unbound_inputs': policy['integration_observation']['unbound_inputs'],
                      'controller_sha256': observed['main_controller_pins']['controller_sha256']}))


if __name__ == '__main__':
    main()
