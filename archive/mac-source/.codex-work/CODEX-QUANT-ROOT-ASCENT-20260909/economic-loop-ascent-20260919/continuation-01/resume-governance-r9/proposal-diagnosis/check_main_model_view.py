"""Read-only audit of Main's pinned preview; no prepare.py or governance run."""
import importlib.util
import json
from pathlib import Path
import sys

from audit_history import HERE, C, sha, canonical, encoded, write
from proposal_guidance import typed_dsl_guidance_v4

sys.dont_write_bytecode = True
REVISION = '3e153e86116b059e'
MAIN = HERE.parent


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def main():
    checks = []
    def require(condition, name):
        if not condition:
            raise ValueError(name)
        checks.append(name)
    preview_path = MAIN / ('preview-request-' + REVISION + '.json')
    preflight_path = MAIN / ('preflight-' + REVISION + '.json')
    source = MAIN / ('candidate-' + REVISION) / 'research_material_projection.py'
    guide = MAIN / ('candidate-' + REVISION) / 'research_proposal_guidance.py'
    paths = [preview_path, preflight_path, source, guide]
    pins = [{'path': str(p), 'sha256': sha(p.read_bytes())} for p in paths]
    data = json.loads(preview_path.read_bytes())
    preflight = json.loads(preflight_path.read_bytes())
    projection = module(source, 'main_pinned_material_view')
    source_guide = module(guide, 'main_pinned_guidance')
    base = module(HERE / 'preimage/research_development_supply_contract.py', 'legacy_prefix_only')
    require(sha(source.read_bytes()) == preflight['code_hashes']['research_material_projection.py'], 'main_code_pin_matches')
    context, task = data['context'], data['task']
    full = context['material_projection']
    frozen = json.loads((HERE / 'fixtures/economic-loop-supply-c01-20260919-repair4-idea-02.json').read_bytes())
    require(full == frozen['request']['context']['material_projection'], 'unchanged_historical_241_projection')
    ref = context['governed_material']['projection_reference']
    require(sha(encoded(full)) == ref['sha256'] == preflight['source_projection_sha256'], 'projection_hash_matches_exact_source')
    artifact = task['params']['input_artifact']
    obs = next(x for x in artifact['observations'] if x['kind'] == 'frozen_material_projection')
    view = obs['projection']
    require(view['contract'] == 'development_model_material_view_v1'
            and view['source_projection_contract'] == full['contract'], 'new_view_not_mislabeled_full_projection')
    require(view['ohlcv']['rows'] == full['ohlcv']['rows'][-96:]
            and view['ohlcv']['first_ms'] == view['ohlcv']['rows'][0][0]
            and view['selector']['bars'] == 96, 'exact_fixed_last_96_no_outcome_selection')
    require(view['transport_view'] == {'mode': 'fixed_last_96_source_rows_v1',
            'source_projection_reference': ref, 'source_rows': 241, 'shown_rows': 96,
            'omitted_earlier_rows': 145, 'executor_unchanged': True, 'selection_uses_outcomes': False}, 'truthful_visible_source_counts')
    require(view['ohlcv']['rows_sha256'] == projection.digest(projection.normalized_numbers(view['ohlcv']['rows'])), 'visible_rows_hash_matches')
    require(view['ohlcv']['full_member_rows'] == 9984 and view['market'] == full['market']
            and view['parent']['cost_model'] == full['parent']['cost_model']
            and view['ohlcv']['member_sha256'] == full['ohlcv']['member_sha256'], 'executor_scope_and_cost_claims_unchanged')
    require(context['governed_material']['material_role'] == 'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION', 'reuse_not_new_material_claim')
    marker = 'Do not assert advantage from the slice; abstain if material is still insufficient. '
    text = task['params']['research_request']
    require(text.count(marker) == 1, 'unambiguous_feedback_suffix')
    visible = json.loads(text.split(marker, 1)[1])
    require(len(visible['previous_proposals']) == len(context['previous_proposals']) == 6, 'six_prior_decisions_visible')
    for index, (old, new) in enumerate(zip(context['previous_proposals'], visible['previous_proposals'])):
        expected = {k: v for k, v in old.items() if k not in {'decision_reference', 'request_reference'}}
        expected['custody_pointer'] = '/previous_proposals/' + str(index)
        require(new == expected, 'complete_scientific_fields_and_reasons_' + str(index))
    require(any(x['status'] == 'HONEST_ABSTAIN' for x in visible['previous_proposals']), 'abstain_preserved_visible')
    require(visible['material_feedback_projection']['full_context_sha256'] == projection.digest(context), 'custody_hash_binds_full_context')
    transport = projection.request_transport_proof(task)
    mismatches = {k: {'readback': v, 'recorded_preflight': preflight['transport'].get(k)}
                  for k, v in transport.items() if v != preflight['transport'].get(k)}
    require(set(mismatches) <= {'input_sha256', 'prompt_sha256'}, 'transport_dimensions_reproduce_exact_preview')
    require(typed_dsl_guidance_v4(base.typed_dsl_guidance_v2())
            == source_guide.typed_dsl_guidance_v4(base.typed_dsl_guidance_v2()), 'guide_text_same_despite_earlier_code_revision')
    require(all(sha(Path(x['path']).read_bytes()) == x['sha256'] for x in pins), 'main_inputs_unchanged')
    result = {'classification': 'LOCAL_PREVIEW_MODEL_VIEW_AUDIT_NOT_ACCEPTANCE', 'revision': REVISION,
              'passed_checks': checks, 'input_pins': pins, 'readback_transport': transport,
              'recorded_preflight_transport': preflight['transport'],
              'transport_byte_identity_matches': not mismatches, 'transport_mismatches': mismatches,
              'final_guide_sha256': sha((HERE / 'proposal_guidance.py').read_bytes()),
              'integrated_guide_sha256_at_audit': sha(guide.read_bytes()),
              'findings': ['Integrated guide is earlier revision without legacy-prefix SHA guard. Current emitted prefix equals final. Main must refresh source/code pins.',
                           'Frozen preview readback reproduces size bounds but not preflight input/prompt hashes. Main must recompute byte-identity proof after serialization; preserve old receipt.'],
              'scope_limits': ['No governance authority/allocation/state transition acceptance',
                               'No proof the 96 rows are scientifically sufficient for any hypothesis or its 240-bar history',
                               'No dispatched request/native runtime/economic result',
                               'No claim about subsequent children not present in this exact preview'],
              'main_files_modified': False}
    write('MAIN_MODEL_VIEW_CHECK.json', result)
    print(json.dumps({'passed_scope_checks': len(checks), 'readback_transport': transport,
                      'byte_identity_matches': not mismatches, 'findings': result['findings']}, indent=2))


if __name__ == '__main__':
    main()
