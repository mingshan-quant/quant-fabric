"""One bounded final research audit; prior records and candidates are read-only."""
import copy
import importlib.util
import io
import itertools
import json
from pathlib import Path
import unittest

B = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('successor_review_helpers', B / 'research_successor_review_probe.py')
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
# The helper import requires real OS network denial before candidate imports.
R, P, C = S.R, S.P, S.C
WATCHED = S.WATCHED + [B / 'research-review-successor-01.md', B / 'research_successor_review_probe.py']
BEFORE = S.hashes(WATCHED)


def original_column_counterexample_closed():
    result = S.column_order_novelty()
    assert result['same_fingerprint'], 'Original column permutation still changes material identity'
    return result


def permutation_and_distinction_controls():
    cases = []
    first_projection = None
    first_contract = None
    for columns in itertools.permutations(('open', 'high', 'close')):
        value = R.spec()
        value['feature_bindings'][0]['columns'] = list(columns)
        projection = R.build(value)
        P.verify_material_projection(projection, *R.RAW, value)
        contract = R.accepted(R.execution(projection['feature_scope']))
        C.validate_proposal_feature_scope(contract, projection['feature_scope'])
        if first_projection is None:
            first_projection, first_contract = projection, contract
        assert projection['material_fingerprint'] == first_projection['material_fingerprint']
        assert contract == first_contract
        cases.append({'columns': list(columns), 'fingerprint': projection['material_fingerprint']})

    before = first_projection['material_fingerprint']
    def distinguished_and_source_rejected(value):
        assert P.material_fingerprint(value) != before
        source_spec = R.spec()
        source_spec['feature_bindings'][0]['columns'] = ['open', 'high', 'close']
        try:
            P.verify_material_projection(value, *R.RAW, source_spec)
        except ValueError as exc:
            assert str(exc) == 'material_projection:projection_recompute_mismatch'
        else:
            raise AssertionError('Source mismatch accepted')

    number = copy.deepcopy(first_projection)
    number['feature_materials'][0]['rows'][0][1] += 1
    distinguished_and_source_rejected(number)
    time_order = copy.deepcopy(first_projection)
    time_order['feature_materials'][0]['rows'].reverse()
    distinguished_and_source_rejected(time_order)
    availability = copy.deepcopy(first_projection)
    availability['feature_materials'][0]['time_semantics']['availability'] = 'before_candle_close'
    distinguished_and_source_rejected(availability)
    names_only = copy.deepcopy(first_projection)
    names_only['feature_materials'][0]['binding']['columns'].reverse()
    distinguished_and_source_rejected(names_only)

    fewer_spec = R.spec()
    fewer_spec['feature_bindings'][0]['columns'] = ['open', 'close']
    fewer = R.build(fewer_spec)
    assert fewer['material_fingerprint'] != before
    return {'permutations': cases, 'same_consumer_contract_all_six': True,
        'genuine_column_addition_distinguished': True, 'numeric_change_distinguished': True,
        'timestamp_row_order_change_distinguished': True, 'availability_change_distinguished': True,
        'renaming_columns_without_reindexing_values_distinguished': True,
        'all_four_unbacked_mutations_fail_exact_source_recompute': True}


def main():
    stream = io.StringIO()
    tests = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(R.T))
    results = [R.describe(name, callback) for name, callback in (
        ('current_initial_exact_sources', R.current_initial_path),
        ('governed_v1_pin_preserved', lambda: S.governed(1)),
        ('governed_v2_complete_flow_and_alignment', lambda: S.governed(2)),
        ('original_R4_counterexample_closed', original_column_counterexample_closed),
        ('all_six_column_orders_and_real_change_controls', permutation_and_distinction_controls),
        ('normal_and_recovery_scope_paths', S.normalization_sites),
        ('renderer_custody_numeric_zero_lag_controls', S.integrity_and_negative_controls))]
    stable = BEFORE == S.hashes(WATCHED) and S.BEFORE == S.hashes(S.WATCHED)
    print(json.dumps({'review': 'successor-02-bounded-final-research-audit',
        'not_formal_hermes_acceptance': True, 'not_deployed': True,
        'tests': {'count': tests.testsRun, 'failures': len(tests.failures), 'errors': len(tests.errors),
                  'output': stream.getvalue()},
        'probes': results, 'identities': BEFORE, 'reference_identities': R.identities(),
        'sources_and_prior_reports_unchanged_during_run': stable,
        'os_network_denial': True, 'os_file_write_denial': True,
        'production_observer_or_worker_run': False, 'production_writes': False,
        'model_qq_hermes_calls': 0}, indent=2))
    if not stable or not tests.wasSuccessful() or any('unexpected_error' in value for value in results):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
