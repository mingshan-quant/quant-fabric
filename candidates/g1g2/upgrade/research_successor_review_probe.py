"""Successor independent probes, local-only and mandatory OS isolation.

Does not alter candidate sources, prior findings, registrations or authority.
AST snippets exercise the two real normalization call sites without running the
production observer, filesystem publication, cron, model or Worker.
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
CANDIDATE = B.parent / 'research/candidate'
WATCHED = sorted(CANDIDATE.glob('*.py')) + [
    B.parent / 'research/test_feature_scope.py', B / 'research-review.md',
    B / 'research_review_probe.py',
    B.parent / 'fresh-dependencies/10_scripts/research_development_materializer.py',
    B.parent / 'fresh-dependencies/10_scripts/deterministic_hypothesis_dsl.py']


def hashes(paths):
    result = []
    for path in paths:
        if path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError('review_file_bound')
        result.append({'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    return result


BEFORE = hashes(WATCHED)
spec = importlib.util.spec_from_file_location('prior_review_helpers', B / 'research_review_probe.py')
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)
# Importing the prior helper enforces OS network denial, installs the audit hook,
# reads bounded fixtures, and verifies their exact fresh descriptor references.
P, C = R.P, R.C


def constants(path, names):
    result = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in names:
                    result[target.id] = ast.literal_eval(node.value)
    assert set(result) == set(names)
    return result


def governed(version):
    value = R.spec(120 if version == 2 else 48)
    value['authority_reference'] = R.GOV_POLICY['mission_source']
    if version == 1:
        value['contract'] = P.CONTRACT
        value.pop('feature_bindings')
    projection = R.build(value)
    gov = constants(R.T.FRESH / 'research_development_governance.py', ('CONTEXT', 'PROMPT'))
    assert R.GOV_POLICY['prompt_contract'] == gov['PROMPT']
    binding = {'schema_version': gov['CONTEXT'], 'request_contract': gov['PROMPT'],
        'envelope_reference': R.GOV_POLICY['delegated_allocation']['envelope'],
        'projection_reference': {'path': 'review/projection.json', 'sha256': P.sha(P.encoded(projection))},
        'authority_reference': projection['authority_reference'],
        'material_fingerprint': projection['material_fingerprint'],
        'material_role': 'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION'}
    guidance = R.module('successor_actual_guidance', R.GUIDANCE_PATH)
    calls = []
    def call_v4(value):
        calls.append(P.sha(value.encode()))
        return guidance.typed_dsl_guidance_v4(value)
    with patch.dict(sys.modules, {
            'research_development_governance': types.SimpleNamespace(**gov),
            'research_proposal_guidance': types.SimpleNamespace(typed_dsl_guidance_v4=call_v4)}):
        task = C.model_request(R.GOV_POLICY, 1,
            {'governed_material': binding, 'material_projection': projection}, [])
    visible = task['params']['input_artifact']['observations'][-1]['projection']
    result = {'version': version, 'full_request_constructed': True, 'v4_calls': len(calls),
        'v4_input_hashes': calls, 'transport': P.request_transport_proof(task),
        'ohlcv_rows': len(visible['ohlcv']['rows'])}
    if version == 2:
        feature = visible['feature_materials'][0]
        assert [row[0] for row in feature['rows']] == [row[0] for row in visible['ohlcv']['rows']]
        assert feature['rows_sha256'] == P.digest(P.normalized_numbers(feature['rows']))
        assert len(calls) == 0 and 'typed_material_guidance_v3' in task['params']['research_request']
        result.update(feature_rows=len(feature['rows']), timestamp_parity=True, feature_digest_valid=True)
    else:
        assert calls == [guidance.LEGACY_PREFIX_SHA256]
    return result


def column_order_novelty():
    first_spec = R.spec()
    first_spec['feature_bindings'][0]['columns'] = ['open', 'close']
    second_spec = copy.deepcopy(first_spec)
    second_spec['feature_bindings'][0]['columns'].reverse()
    one, two = R.build(first_spec), R.build(second_spec)
    P.verify_material_projection(one, *R.RAW, first_spec)
    P.verify_material_projection(two, *R.RAW, second_spec)
    def physical_rows(projection):
        material = projection['feature_materials'][0]
        names = ['timestamp_ms'] + material['binding']['columns']
        return [dict(zip(names, row)) for row in material['rows']]
    # Execute the same mark_close expression against both verified declarations.
    a = R.accepted(R.execution(one['feature_scope']))
    b = R.accepted(R.execution(two['feature_scope']))
    C.validate_proposal_feature_scope(a, one['feature_scope'])
    C.validate_proposal_feature_scope(b, two['feature_scope'])
    assert a == b
    return {'same_raw_custody': one['custody'] == two['custody'],
        'same_physical_column_value_rows': physical_rows(one) == physical_rows(two),
        'same_ohlcv': one['ohlcv']['rows'] == two['ohlcv']['rows'],
        'same_consumer_execution_contract': a == b, 'both_recomputed_and_consumer_accepted': True,
        'same_fingerprint': one['material_fingerprint'] == two['material_fingerprint'],
        'first_fingerprint': one['material_fingerprint'], 'permuted_fingerprint': two['material_fingerprint']}


def model(contract):
    return {'abstain': False, 'mechanism_class': 'isolated successor review',
        'hypothesis': 'Inert boundary check, no economic evidence', 'uncertainty': 'Not executed',
        'falsifiers': ['No backtest or model run'], 'freqtrade_followup': {
            'execution_contract': contract, 'experiment_kind': 'MECHANISM',
            'fresh_reason': 'Verify the frozen request boundary independently', 'information_source': 'fixture'}}


def normalization_sites():
    tree = ast.parse((CANDIDATE / 'research_development_supply.py').read_text())
    blocks = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        for index, statement in enumerate(node.body):
            if (isinstance(statement, ast.Assign) and isinstance(statement.value, ast.Call)
                    and isinstance(statement.value.func, ast.Name) and statement.value.func.id == 'normalize_proposal'):
                assert index == 2
                blocks.append((statement.lineno, compile(ast.fix_missing_locations(
                    ast.Module(body=copy.deepcopy(node.body[:3]), type_ignores=[])), '<actual-normalization-site>', 'exec')))
    assert len(blocks) == 2
    projection = R.build()
    scope = projection['feature_scope']
    good = R.execution(scope)
    variants = {'declared_mark_close': good, 'undeclared_mark_open': R.execution(scope, 'mark_open')}
    bad_pair = copy.deepcopy(good)
    bad_pair['runtime_inputs']['informative_pairs'][0]['pair'] = 'ETH/USDT:USDT'
    variants['undeclared_pair'] = bad_pair
    bad_method = copy.deepcopy(good)
    bad_method['runtime_inputs']['informative_pairs'][0]['method_name'] = 'populate_informative_unbound'
    variants['unbound_renderer'] = bad_method
    out = []
    for line, code in sorted(blocks):
        for visible in (False, True):
            for name, contract in variants.items():
                env = {'request': {'context': {'material_projection': projection}},
                    'received': {'model': model(contract)}, 'keys': set(), 'visible': visible,
                    'normalize_proposal': C.normalize_proposal,
                    'validate_execution_contract': R.T.DSL.validate_execution_contract}
                try:
                    exec(code, env)
                    status = 'accepted'
                    R.accepted(env['proposal']['execution_contract'])
                except ValueError as exc:
                    status = str(exc)
                if name == 'declared_mark_close':
                    assert status == 'accepted', status
                else:
                    assert status.startswith('proposal_feature_scope_'), status
                out.append({'line': line, 'publication_visible': visible, 'variant': name, 'result': status})
    return out


def integrity_and_negative_controls():
    original = R.build()
    renamed = R.spec()
    renamed['feature_bindings'][0]['method_name'] = 'populate_informative_renamed'
    other = R.build(renamed)
    assert original['material_fingerprint'] == other['material_fingerprint']
    changed = copy.deepcopy(original)
    changed['feature_materials'][0]['rows'][0][1] += 1
    assert P.material_fingerprint(changed) != original['material_fingerprint']
    relabeled = copy.deepcopy(original)
    relabeled['feature_materials'][0]['member_path'] = 'review/custody-only.json'
    assert P.material_fingerprint(relabeled) == original['material_fingerprint']
    try:
        P.verify_material_projection(relabeled, *R.RAW, R.spec())
    except ValueError as exc:
        assert str(exc) == 'material_projection:projection_recompute_mismatch'
    else:
        raise AssertionError('Custody mismatch accepted')
    invalid = R.execution(original['feature_scope'])
    invalid['features'][0]['source']['lag_buckets'] = 0
    try:
        R.accepted(invalid)
    except ValueError:
        pass
    else:
        raise AssertionError('Zero lag accepted')
    return {'renderer_rename_fingerprint_fixed': True, 'numeric_data_change_distinguished': True,
            'custody_ignored_semantically_but_recompute_rejects_mutation': True, 'zero_lag_rejected': True}


def main():
    stream = io.StringIO()
    existing = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(R.T))
    results = [R.describe(name, fn) for name, fn in (
        ('current_initial_exact_refs', R.current_initial_path),
        ('governed_v1_unchanged_pin', lambda: governed(1)), ('governed_v2_scope_and_aligned_view', lambda: governed(2)),
        ('false_novelty_under_column_permutation', column_order_novelty),
        ('actual_normal_and_recovery_scope_calls', normalization_sites),
        ('semantic_and_temporal_negative_controls', integrity_and_negative_controls))]
    after = hashes(WATCHED)
    print(json.dumps({'review': 'successor-01-independent-not-formal-acceptance',
        'original_suite': {'tests': existing.testsRun, 'failures': len(existing.failures), 'errors': len(existing.errors),
                           'output': stream.getvalue()},
        'probes': results, 'identities': BEFORE, 'reference_identities': R.identities(),
        'unchanged_during_review': BEFORE == after, 'old_review_preserved': True,
        'os_network_denial': True, 'os_file_write_denial': True,
        'production_observer_executed': False, 'production_writes': False,
        'model_qq_hermes_calls': 0}, indent=2))
    if BEFORE != after or not existing.wasSuccessful() or any('unexpected_error' in row for row in results):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
