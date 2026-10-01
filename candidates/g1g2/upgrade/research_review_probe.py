"""Independent adversarial review probes; no production, provider or model run.

Must run under OS network and file-write denial. Retained fixtures/dependencies
are not an assertion about current Hub consumer identity. No implementation edit.
"""
import ast
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

B = Path(__file__).resolve().parent


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


module('review_isolation', B / 'offline_contracts.py').enforce_isolation()
T = module('retained_fixture_helpers', B.parent / 'research/test_feature_scope.py')
T.FeatureScopeTests.setUpClass()
P, C = T.P, T.C
RAW = T.FeatureScopeTests.raw
MANIFEST, TASK = [json.loads(raw) for raw in RAW[1:]]
FRESH_DEP = B.parent / 'fresh-dependencies'


def bounded_json(path):
    if path.stat().st_size > 262144:
        raise ValueError('review_config_byte_cap')
    return json.loads(path.read_bytes())


REGISTRY_PATH = B.parent / 'fresh-source/09_configs/research_programs_v1.json'
POINTER = bounded_json(REGISTRY_PATH)['development_supply']
POLICY_PATH = FRESH_DEP / POINTER['path']
assert P.sha(POLICY_PATH.read_bytes()) == POINTER['sha256']
POLICY = bounded_json(POLICY_PATH)
DESCRIPTOR_PATH = FRESH_DEP / POINTER['initial_material']['path']
assert P.sha(DESCRIPTOR_PATH.read_bytes()) == POINTER['initial_material']['sha256']
DESCRIPTOR = bounded_json(DESCRIPTOR_PATH)
assert DESCRIPTOR['policy_reference'] == {k: POINTER[k] for k in ('path', 'sha256')}
assert C.digest(POLICY) == DESCRIPTOR['policy_sha256']
TEMPLATE_PATH = FRESH_DEP / POLICY['template']['path']
assert P.sha(TEMPLATE_PATH.read_bytes()) == POLICY['template']['sha256']
TEMPLATE = bounded_json(TEMPLATE_PATH)
assert TEMPLATE['market_input'] == DESCRIPTOR['source_inputs']['bundle']
assert all(P.sha(raw) == DESCRIPTOR['source_inputs'][name]['sha256']
           for name, raw in zip(('bundle', 'manifest', 'task'), RAW))
GOV_POLICY_PATH = FRESH_DEP / '11_packages/research_supply/economic-loop-c01-governed-r9-child-03/policy.json'
GOV_POLICY = bounded_json(GOV_POLICY_PATH)
GOV_ENVELOPE_REF = GOV_POLICY['delegated_allocation']['envelope']
GOV_ENVELOPE_PATH = FRESH_DEP / GOV_ENVELOPE_REF['path']
assert P.sha(GOV_ENVELOPE_PATH.read_bytes()) == GOV_ENVELOPE_REF['sha256']
GOV_ENVELOPE = bounded_json(GOV_ENVELOPE_PATH)
PARENT_ENVELOPE_PATH = FRESH_DEP / ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/'
    'economic-loop-ascent-20260919/continuation-01/r48-continuation/parent-allocation/envelope.json')
PARENT_ENVELOPE = bounded_json(PARENT_ENVELOPE_PATH)
assert PARENT_ENVELOPE['predecessor_envelope'] == GOV_ENVELOPE_REF
assert PARENT_ENVELOPE['predecessor_policy']['sha256'] == P.sha(GOV_POLICY_PATH.read_bytes())
T.M = module('fresh_review_materializer', FRESH_DEP / '10_scripts/research_development_materializer.py')
T.DSL = module('fresh_review_dsl', FRESH_DEP / '10_scripts/deterministic_hypothesis_dsl.py')
T.POLICY = POLICY
GUIDANCE_PATH = FRESH_DEP / '10_scripts/research_proposal_guidance.py'
GUIDANCE_IS_FRESH = GUIDANCE_PATH.exists()
if not GUIDANCE_IS_FRESH:
    GUIDANCE_PATH = T.PRIOR / 'build-r9/candidate/research_proposal_guidance.py'


def spec(bars=48):
    value = copy.deepcopy(T.FeatureScopeTests.v1)
    value['contract'] = P.FEATURE_CONTRACT
    value['authority_reference'] = copy.deepcopy(POLICY['mission_source'])
    value['selector']['bars'] = bars
    value['feature_bindings'] = [{'kind': 'informative', 'component': 'mark',
        'pair': 'BTC/USDT:USDT', 'timeframe': '1h', 'candle_type': 'mark',
        'fmt': 'mark_{column}', 'method_name': 'populate_informative_0', 'columns': ['close']}]
    return value


def build(value=None):
    return P.build_material_projection(*RAW, value or spec())


def execution(scope, column='mark_close'):
    return {
        'schema_version': 'deterministic_hypothesis_dsl_v2', 'research_only': True,
        'live_forbidden': True, 'deploy_forbidden': True, 'dry_run_forbidden': True,
        'timeframe': '1h', 'startup_candle_count': 240, 'can_short': True,
        'runtime_inputs': {'informative_columns': [column],
            'informative_pairs': copy.deepcopy(scope['informative_pairs']), 'sidecar_fields': [],
            'data_quality': {'schema_version': 'feature_sidecar_data_quality_v2',
                'missing_value_policy': 'propagate_missing_no_fill',
                'sidecar_payload_schema': 'quant_fabric_feature_sidecar_v2'}},
        'features': [{'name': 'mark_change', 'source': {'kind': 'informative',
            'column': column, 'lag_buckets': 1}, 'transforms': [{'op': 'difference', 'periods': 1}]}],
        'signals': {'enter_long': {'op': 'gt', 'feature': 'mark_change', 'value': 0},
            'enter_short': None, 'exit_long': {'op': 'lt', 'feature': 'mark_change', 'value': 0},
            'exit_short': None},
        'risk': {'stoploss': -0.05, 'minimal_roi': {'0': 0.05}},
    }


def accepted(value):
    return T.M._validate_dsl(value, T.DSL, TASK['params'], MANIFEST, POLICY['risk_limits'])


def describe(name, callback):
    try:
        result = callback()
        return {'probe': name, 'result': result}
    except Exception as exc:
        return {'probe': name, 'unexpected_error': type(exc).__name__ + ':' + str(exc)}


def governed_guidance():
    guidance = module('review_guidance', GUIDANCE_PATH)
    projection = build()
    legacy = C.typed_dsl_guidance_v2()
    feature = C.typed_dsl_guidance_v2(projection['feature_scope'])
    old_ok = bool(guidance.typed_dsl_guidance_v4(legacy))
    policy = GOV_POLICY
    with patch.dict(sys.modules, {'research_proposal_guidance': guidance}):
        try:
            C.model_request(policy, 1, {'governed_material': {}, 'material_projection': projection}, [])
        except ValueError as exc:
            error = str(exc)
        else:
            error = None
    return {'v1_guidance_accepted': old_ok, 'governed_v2_error_before_binding_or_io': error,
        'v1_sha256': P.sha(legacy.encode()), 'v2_sha256': P.sha(feature.encode()),
        'dependency_pin': guidance.LEGACY_PREFIX_SHA256,
        'dependency_sha256': P.sha(Path(guidance.__file__).read_bytes()),
        'dependency_fresh': GUIDANCE_IS_FRESH,
        'tested_governed_policy': GOV_POLICY['policy_id'],
        'active_policy_uses_this_branch': 'delegated_allocation' in POLICY}


def current_initial_path():
    projection = build()
    pref = {'path': 'review/projection.json', 'sha256': P.sha(P.encoded(projection))}
    source = ast.parse((T.FRESH / 'research_development_material_reopen.py').read_text())
    schema = next(ast.literal_eval(node.value) for node in source.body
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'INITIAL_SCHEMA' for t in node.targets))
    binding = {'schema_version': schema, 'descriptor_reference': POINTER['initial_material'],
        'projection_reference': pref, 'authority_reference': POLICY['mission_source'],
        'material_fingerprint': projection['material_fingerprint'],
        'material_role': 'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION'}
    with patch.dict(sys.modules, {'research_development_material_reopen': types.SimpleNamespace(INITIAL_SCHEMA=schema)}):
        task = C.model_request(POLICY, 1, {'material_initial': binding, 'material_projection': projection}, [])
    return {'active_policy_id': POLICY['policy_id'], 'prompt_contract': POLICY['prompt_contract'],
        'delegated_allocation_present': 'delegated_allocation' in POLICY,
        'bound_policy_sha256': POINTER['sha256'], 'source_mode': MANIFEST['source_mode'],
        'reviewed_parent_envelope_sha256': P.sha(PARENT_ENVELOPE_PATH.read_bytes()),
        'reviewed_predecessor_envelope_sha256': GOV_ENVELOPE_REF['sha256'],
        'envelopes_no_refill_or_refund': all(row.get('no_refill') is True and row.get('no_refund') is True
                                            for row in (PARENT_ENVELOPE, GOV_ENVELOPE)),
        'raw_inputs_match_fresh_descriptor': True, 'fresh_consumer_and_dsl': True,
        'transport_proof': P.request_transport_proof(task),
        'scope': 'pure request construction with current policy, no admission/registration/model call'}


def label_only_fingerprint():
    first = build()
    other_spec = spec()
    other_spec['feature_bindings'][0]['method_name'] = 'populate_informative_renamed'
    other = build(other_spec)
    P.verify_material_projection(other, *RAW, other_spec)
    one = accepted(execution(first['feature_scope']))
    two = accepted(execution(other['feature_scope']))
    def unlabeled_source(value):
        tree = ast.parse(T.DSL.render_strategy_source('ReviewOnly', value))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith('populate_informative_'):
                node.name = 'populate_informative_0'
        # Embedded CONTRACT also contains the inert renderer method label.
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                node.value = node.value.replace('populate_informative_renamed', 'populate_informative_0')
        return ast.dump(tree, include_attributes=False)
    return {'same_frozen_inputs': first['custody'] == other['custody'],
        'same_ohlcv_rows': first['ohlcv']['rows'] == other['ohlcv']['rows'],
        'same_mark_rows': first['feature_materials'][0]['rows'] == other['feature_materials'][0]['rows'],
        'same_generated_ast_except_method_label': unlabeled_source(one) == unlabeled_source(two),
        'both_consumer_accepted': True,
        'same_fingerprint': first['material_fingerprint'] == other['material_fingerprint'],
        'first_fingerprint': first['material_fingerprint'], 'renamed_fingerprint': other['material_fingerprint']}


def governed_window():
    projection = build(spec(120))
    pref = {'path': 'review/projection.json', 'sha256': P.sha(P.encoded(projection))}
    context = {'material_projection': projection, 'governed_material': {}}
    task = P.compose_material_request(POLICY, 1, context, [],
        C.typed_dsl_guidance_v2(projection['feature_scope']), projection, pref, 'governed_material')
    visible = task['params']['input_artifact']['observations'][-1]['projection']
    candle, mark = visible['ohlcv']['rows'], visible['feature_materials'][0]['rows']
    return {'projection_bytes': len(P.canonical(projection)),
        'transport_proof': P.request_transport_proof(task),
        'selector_bars': visible['selector']['bars'], 'transport_shown_rows': visible['transport_view']['shown_rows'],
        'ohlcv_rows': len(candle), 'mark_rows': len(mark),
        'ohlcv_first_ms': candle[0][0], 'mark_first_ms': mark[0][0],
        'mark_rows_before_visible_ohlcv': sum(row[0] < candle[0][0] for row in mark)}


def escaped_scope():
    projection = build()
    bad = execution(projection['feature_scope'], 'mark_open')
    value = accepted(bad)
    model = {'abstain': False, 'mechanism_class': 'isolated review fixture',
        'hypothesis': 'Inert scope escape check, not research evidence',
        'uncertainty': 'Not executed', 'falsifiers': ['No economic evaluation'],
        'freqtrade_followup': {'execution_contract': bad, 'experiment_kind': 'MECHANISM',
            'fresh_reason': 'Test the untrusted response boundary independently', 'information_source': 'fixture'}}
    normalized = C.normalize_proposal(model, prior_keys=set(),
        validate_dsl=T.DSL.validate_execution_contract, entry_feasibility=False)
    return {'projected_columns': projection['feature_scope']['informative'],
        'proposal_column': value['features'][0]['source']['column'],
        'consumer_accepted_outside_projected_scope': True,
        'normalizer_accepted': normalized['abstain'] is False,
        'baseline_had_no_scope_parameter_either': 'feature_scope' not in T.OLD_C.normalize_proposal.__code__.co_varnames,
        'consumer_source': str(FRESH_DEP / '10_scripts/research_development_materializer.py'),
        'classification': 'integration gap, not claimed as a newly introduced consumer regression'}


def size_boundaries():
    rows = []
    for count in (48, 96, 120, 160, 200, 241):
        try:
            projection = build(spec(count))
        except ValueError as exc:
            rows.append({'bars': count, 'projection_error': str(exc)})
            continue
        pref = {'path': 'review/projection.json', 'sha256': P.sha(P.encoded(projection))}
        for control in ('material_initial', 'governed_material'):
            try:
                task = P.compose_material_request(POLICY, 1, {'material_projection': projection, control: {}}, [],
                    C.typed_dsl_guidance_v2(projection['feature_scope']), projection, pref, control)
                proof = P.request_transport_proof(task)
                rows.append({'bars': count, 'control': control, 'projection_bytes': len(P.canonical(projection)),
                             'prompt_bytes': proof['prompt_utf8_bytes'], 'argv_units': proof['conservative_argv_utf16_units']})
            except ValueError as exc:
                rows.append({'bars': count, 'control': control, 'request_error': str(exc)})
    return rows


def identities():
    paths = [T.FRESH / name for name in ('research_material_projection.py', 'research_development_supply_contract.py')]
    paths += [T.HERE / 'candidate' / path.name for path in paths[:]]
    paths += [FRESH_DEP / '10_scripts' / name for name in
              ('research_development_materializer.py', 'deterministic_hypothesis_dsl.py')]
    paths += [GUIDANCE_PATH, REGISTRY_PATH, POLICY_PATH, DESCRIPTOR_PATH, TEMPLATE_PATH,
              GOV_POLICY_PATH, GOV_ENVELOPE_PATH, PARENT_ENVELOPE_PATH]
    return [{'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
             'bytes': path.stat().st_size} for path in paths]


def main():
    before = identities()
    stream = io.StringIO()
    existing = unittest.TextTestRunner(stream=stream, verbosity=1).run(unittest.defaultTestLoader.loadTestsFromModule(T))
    probes = [describe(name, fn) for name, fn in (
        ('current_initial_path', current_initial_path), ('governed_guidance_pin', governed_guidance),
        ('method_label_changes_semantic_fingerprint', label_only_fingerprint),
        ('governed_time_window_parity', governed_window), ('unbound_response_scope', escaped_scope),
        ('bounded_transport_matrix', size_boundaries))]
    after = identities()
    print(json.dumps({'scope': 'independent_local_review_not_formal_acceptance',
        'existing_tests': {'tests': existing.testsRun, 'failures': len(existing.failures), 'errors': len(existing.errors),
                           'output': stream.getvalue()},
        'probes': probes, 'identities': before, 'source_unchanged_during_probe': before == after,
        'os_network_denial': True, 'os_file_write_denial': True,
        'production_writes': False, 'model_qq_or_hermes_calls': 0}, indent=2))
    if before != after or not existing.wasSuccessful() or any('unexpected_error' in row for row in probes):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
