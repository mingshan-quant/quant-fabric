"""Verified-loader inert probe. No proposal generation, signing or publication."""
import argparse
import builtins
import copy
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import types

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
EXPECTED = ROOT / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
    'r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/deployment')


def require(ok, reason):
    if not ok:
        raise ValueError('grammar_probe:' + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def raw(path, bound=16777216):
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= bound, 'physical_bound')
    value = path.read_bytes()
    require(len(value) <= bound, 'read_bound')
    return value


def checked(reference):
    require(set(reference) == {'path', 'sha256'}, 'reference_fields')
    rel = Path(reference['path'])
    require(not rel.is_absolute() and '..' not in rel.parts, 'reference_path')
    body = raw(ROOT / rel)
    require(sha(body) == reference['sha256'], 'reference_pin')
    return body


def ratio_fixture(scope):
    import research_proposal_interface as I
    value = I.fixture(scope)
    value['schema_version'] = 'deterministic_hypothesis_dsl_v3'
    value['features'] = [
        {'name': 'mark_lag', 'source': {'kind': 'informative', 'column': 'mark_close', 'lag_buckets': 1}, 'transforms': []},
        {'name': 'shape_only', 'source': {'kind': 'candle', 'column': 'close', 'lag_buckets': 1},
            'transforms': [{'op': 'divide', 'feature': 'mark_lag', 'zero_denominator_policy': 'propagate_missing_no_fill'},
                           {'op': 'subtract', 'value': 1}]}]
    return value


def dataframe_behavior(dsl, execution):
    import numpy as np
    import pandas as pd
    source = dsl.render_strategy_source('InertGrammarProof', execution)
    code = compile(source, 'inert-grammar-proof.py', 'exec', dont_inherit=True)
    # This scaffold runs only generated pure indicator arithmetic on already-
    # merged synthetic columns. It does not simulate a Worker/producer receipt,
    # replace modules, or change the authenticated loader or root identity.
    scaffold = types.SimpleNamespace(IStrategy=object, informative=lambda *a, **k: lambda f: f)
    def fixture_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == 'freqtrade.strategy':
            return scaffold
        return builtins.__import__(name, globals, locals, fromlist, level)
    namespace = {'__builtins__': dict(vars(builtins), __import__=fixture_import)}
    exec(code, namespace)
    cls = namespace['InertGrammarProof']
    def indicators(close, mark):
        frame = pd.DataFrame({'date': pd.date_range('2025-01-01', periods=len(close), freq='h', tz='UTC'),
            'close': close, 'mark_close': mark, 'volume': np.ones(len(close))})
        return cls().populate_indicators(frame, {})['shape_only']
    original = indicators([102., 105., 90., 88.], [100., 100., 100., 100.])
    np.testing.assert_allclose(original, [np.nan, .02, .05, -.1], equal_nan=True)
    changed = indicators([102., 105., 999., -99.], [100., 100., 777., 1.])
    np.testing.assert_allclose(original.iloc[:3], changed.iloc[:3], equal_nan=True)
    missing = indicators([2.] * 7, [1., 0., np.nan, np.inf, -0., -1., 1.])
    require(missing.iloc[2:6].isna().all() and missing.iloc[6] == -3., 'zero_nonfinite_no_fill')
    require(np.isnan(indicators([1e308, 1.], [1e-308, 1.]).iloc[1]), 'overflow_no_fill')
    return {'scope': 'INERT_MERGED_DATAFRAME_NOT_WORKER_OR_ECONOMIC_PROOF',
        'compiled_renderer_sha256': sha(source.encode()), 'causal_lag': True,
        'zero_missing_nonfinite_overflow_no_fill': True}


def main():
    require(sys.platform == 'linux' and HERE == EXPECTED, 'Main_actual_Hub_only')
    parser = argparse.ArgumentParser()
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    import research_development_supply as S
    import research_supply_migration as M
    import research_supply_versions as V
    import research_proposal_interface as I
    import research_proposal_abstention as A
    import research_development_material_reopen as Reopen
    from research_development_supply_contract import encoded
    mpath = HERE / 'review/manifest.json'
    manifest_raw = raw(mpath)
    manifest = json.loads(manifest_raw)
    scope = manifest['consumer_migration_scope']
    policy = json.loads(checked(scope['policy']))
    require(M.resolve(ROOT, policy) == scope, 'current_policy11_scope')
    registry = S.load(ROOT / '09_configs/research_programs_v1.json')
    pointer = registry['development_supply']
    require(pointer.get('material_reopen_admission_enabled') is False and 'material_reopen' not in pointer, 'reopen_still_held')
    migration = json.loads(checked(pointer['consumer_migration']))
    signature = M.signed_receipt(ROOT, migration['acceptance'], scope)
    require(Path(signature['manifest_path']) == mpath and sha(manifest_raw) == signature['manifest_sha256'], 'signed_runtime_inputs')
    V.verify_current(ROOT, policy)
    for name, pin in scope['replacement_source_pins'].items():
        module = importlib.import_module(name[:-3])
        require(getattr(module, '_QF_VERIFIED_SOURCE_SHA', None) == pin and
            Path(module.__file__) == ROOT / '10_scripts' / name and
            sha(raw(ROOT / '10_scripts' / name, 524288)) == pin, 'verified_loader:' + name)
    before = {rel: sha(raw(ROOT / rel)) for rel in manifest['history_unchanged']}
    require(before == manifest['history_unchanged'], 'history_preimage')
    basis = scope['reopen_basis']
    request_raw, decision_raw, evidence_raw = [checked(basis[k]) for k in ('prior_request', 'prior_decision', 'prior_evidence')]
    request, decision, envelope = [json.loads(x) for x in (request_raw, decision_raw, evidence_raw)]
    ev = envelope.get('evidence', envelope)
    evidence_snapshot = encoded(ev)
    # Canonical caller authentication is retained; the pure classifier is not producer authority.
    S.validate_request(request['task'], ROOT, for_admission=False, allow_resolved=True)
    require(decision['status'] == 'EXECUTION_FAILURE' and ev['model_response']['type'] == 'json_object', 'raw_failure_retained')
    binding = {'policy': scope['policy'], **{k: basis[k] for k in ('prior_request', 'prior_decision', 'prior_evidence')},
        'task_id': request['task']['task_id'], 'params_sha256': sha(A._json(request['task']['params'], sort_keys=True))}
    negative = A.verified_format_rejected_semantic_abstention_v2(ev, request['task']['params'], scope, binding=binding)
    require(isinstance(negative, dict) and negative['status'] == 'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION'
            and negative['original_format_valid'] is False, 'exact_raw_negative')
    require(encoded(ev) == evidence_snapshot and checked(basis['prior_evidence']) == evidence_raw, 'raw_evidence_unchanged')
    frozen_negative = json.loads(checked(basis['negative_interpretation_reference']))
    require(frozen_negative['status'] == negative['status'] and frozen_negative['prior_request'] == basis['prior_request']
        and frozen_negative['prior_decision'] == basis['prior_decision'], 'signed_negative_scope')
    scope_features = request['context']['material_projection']['feature_scope']
    require('request_grammar_projection' not in request['context'] and 'deterministic_hypothesis_dsl_v3' not in
        request['task']['params']['research_request'], 'old_request_prompt_preserved')
    # No reconstruction upgrade: archived request and its original proof params stay immutable.
    execution = ratio_fixture(scope_features)
    inputs = I.validator_inputs(ROOT, policy, request['context'])
    I.strict_validate(execution, *inputs)
    behavior = dataframe_behavior(inputs[0], execution)
    boundary = copy.deepcopy(execution)
    boundary['features'][0]['source']['lag_buckets'] = 239
    boundary['features'][1]['transforms'].append({'op': 'rolling_mean', 'window': 2})
    I.strict_validate(boundary, *inputs)
    boundary['features'][1]['transforms'][-1]['window'] = 3
    try:
        I.strict_validate(boundary, *inputs)
    except ValueError as error:
        require('composed_lookback' in str(error), 'lookback_specific_rejection')
    else:
        raise ValueError('grammar_probe:lookback_overflow_accepted')
    handoff_probe = json.loads(raw(HERE / 'review/probe-inputs.json'))
    require(handoff_probe['schema_version'] == 'grammar_transition_r4_offline_probe_inputs_v1', 'Pasteur_probe_schema')
    observations = json.loads(checked(policy['template']))['model_observations']
    interface = S._proposal_interface(policy, ROOT)
    require(interface.build_request(ROOT, policy, 1, request['context'], observations) == request['task'], 'complete_old_task_replay')
    descriptor = json.loads(raw(HERE / 'review/reopen-prototype.json'))
    require(descriptor['expression_migration_reference']['sha256'] is None, 'reviewed_null_not_fake_acceptance')
    descriptor['expression_migration_reference'] = copy.deepcopy(pointer['consumer_migration'])
    descriptor_path = HERE / 'runtime/reopen-descriptor.json'
    descriptor_body = encoded(descriptor)
    if args.verify_only or descriptor_path.exists():
        require(raw(descriptor_path) == descriptor_body, 'actual_reopen_readback')
    else:
        descriptor_path.parent.mkdir(parents=True, exist_ok=True)
        with descriptor_path.open('xb') as stream:
            stream.write(descriptor_body)
            stream.flush()
            os.fsync(stream.fileno())
    descriptor_ref = {'path': str(descriptor_path.relative_to(ROOT)), 'sha256': sha(descriptor_body)}
    selected = Reopen.resolve(ROOT, policy, descriptor_ref)
    require(selected['request_grammar_projection'] == handoff_probe['expected']['request_grammar_projection'], 'prospective_renderer_projection')
    context = copy.deepcopy(request['context'])
    context.pop('material_initial', None)
    context.update(material_reopen=selected['context'], material_projection=selected['projection'],
        expression_capability=selected['expression_capability'],
        expression_previous_abstention=selected['expression_previous_abstention'],
        request_grammar_projection=selected['request_grammar_projection'])
    I.strict_validate(execution, *I.validator_inputs(ROOT, policy, context))
    task = interface.build_request(ROOT, policy, 2, context, observations)
    require('deterministic_hypothesis_dsl_v3' in task['params']['research_request'], 'prospective_prompt_v3')
    require(all(sha(raw(ROOT / rel)) == pin for rel, pin in before.items()), 'history_postcheck')
    require(S.load(ROOT / '09_configs/research_programs_v1.json') == registry, 'registry_not_mutated')
    print(json.dumps({'status': 'POLICY11_HELD_AUTHENTICATED_GRAMMAR_PASS', 'dispatch': False,
        'model_calls': 0, 'economic_executions': 0, 'material_reopen_enabled': False,
        'raw_evidence_unchanged': True, 'negative_interpretation': negative,
        'verify_only': args.verify_only, 'prospective_reopen': descriptor_ref,
        'prospective_prompt_sha256': sha(task['params']['research_request'].encode()),
        'legacy_request_sha256': sha(request_raw), 'original_decision_status': decision['status'],
        'dataframe_behavior': behavior, 'lookback_boundary_passed': True, 'complete_old_task_replay': True,
        'full_package': 'NOT_EXECUTED_UNCHANGED_MATERIALIZER_REAL_PROPOSAL_PATH_RETAINED',
        'source_manifest': {'path': str(mpath.relative_to(ROOT)), 'sha256': sha(manifest_raw)},
        'receiver_source_factory_dependency': manifest['receiver_source_factory_dependency']}))


if __name__ == '__main__':
    main()
