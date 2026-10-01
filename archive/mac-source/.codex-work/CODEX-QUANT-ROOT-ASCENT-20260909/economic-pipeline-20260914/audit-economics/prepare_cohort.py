"""Quality-only input verification and sums of already returned 1h cashflows."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import time
import types
from fractions import Fraction
from analyze import H, load, rational, decimal


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def output(name, value):
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()
    with (H/name).open('xb') as stream:
        stream.write(raw)
    return {'path': str(H/name), 'sha256': sha(raw), 'bytes': len(raw)}


def main():
    source = load('sources')['files']
    for name in ('qf_research_cashflow', 'qf_paired_calibration'):
        rec = source['/opt/quant-fabric/10_scripts/' + name + '.py']
        assert sha(rec['text'].encode()) == rec['sha256']
        mod = types.ModuleType(name)
        sys.modules[name] = mod
        exec(compile(rec['text'], '<hash-bound-captured-source:' + name + '>', 'exec'), mod.__dict__)
    engine = sys.modules['qf_paired_calibration']
    # Guard against accidentally expanding this prep into an economic execution.
    def forbidden(*args, **kwargs):
        raise AssertionError('Economic engine execution is forbidden in preparation')
    for name in ('calculate', 'run', 'execute', 'main'):
        if hasattr(engine, name):
            setattr(engine, name, forbidden)
    path = H.parents[1]/'research-operating-20260913/paired/prepared/qf_research_artifact_ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131.json'
    raw = path.read_bytes()
    assert len(raw) == 268972
    assert sha(raw) == 'ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131'
    bundle = json.loads(raw)
    returned = next(r for r in load('detail')['selected_results'] if r['task_id'].endswith('-118-001'))
    report = returned['details']['paired_result']['result']
    pins = report['quality']['pins']
    quality = engine.validate_bundle(raw, pins, deadline_monotonic=time.monotonic()+30)
    assert quality['no_economic_results_computed'] is True
    assert quality['events'] == 73
    components = []
    for rec in bundle['inputs']:
        content = rec['artifact']['content'].encode()
        assert sha(content) == rec['artifact']['sha256']
        rows = json.loads(content)
        components.append({'pair': rec['pair'], 'kind': rec['kind'],
                           'sha256': sha(content), 'bytes': len(content), 'rows': len(rows),
                           'coverage': rec['coverage']})
    schedule = json.loads(bundle['schedule']['content'])['events']
    schedule_by_id = {sha(canonical(e)): e for e in schedule}
    original_events = report['cases']['base']['events']
    assert set(schedule_by_id) == {e['event_id'] for e in original_events}
    cutoff = bundle['window']['end_ms']
    eligible = [{'event_id': e['event_id'], 'event_timestamp_ms': e['event_timestamp_ms']}
                for e in original_events if e['event_timestamp_ms']+14*3600000 < cutoff]
    ids = {e['event_id'] for e in eligible}
    assert len(ids) == 69
    cohort_hash = sha(canonical(eligible))
    assert cohort_hash == 'e8516fe8ecc654dfb8d2720bfd021f80c706c0357b9d94116e9c0ddd5b6c72d0'
    cohort = {'schema': 'development_data_only_cohort_v1', 'execution_authorized': False,
              'raw_bundle': {'path': str(path), 'sha256': sha(raw), 'bytes': len(raw)},
              'parent_result_sha256': returned['details']['result_sha256'],
              'selection': 'event_ms + 14*3600000 < frozen_source_end_ms; no outcome predicates',
              'cohort_sha256': cohort_hash, 'selected_count': len(eligible), 'events': eligible,
              'excluded': [e['event_id'] for e in original_events if e['event_id'] not in ids],
              'scope': 'Coverage-only list, not overlap-admissible 4h/12h execution contract'}
    control = {'schema': 'existing_cashflow_subset_arithmetic_v1', 'new_economic_execution': False,
               'economic_evidence_increment': 0, 'independent_evidence_increment': 0,
               'cohort_sha256': cohort_hash, 'parent_result_sha256': returned['details']['result_sha256'],
               'source': 'Previously returned W118 1h per-leg cashflows, no calculate() or new market returns',
               'cases': {}}
    for case_name, case in report['cases'].items():
        control['cases'][case_name] = {}
        for arm, totals in case['arm_totals'].items():
            sums = {k: Fraction(0) for k in totals}
            event_refs = []
            for e in case['events']:
                if e['event_id'] not in ids:
                    continue
                event_refs.append({'event_id': e['event_id'], 'original_case_event_sha256': sha(canonical(e))})
                for leg in e['arms'][arm]['legs']:
                    for k in sums:
                        sums[k] += rational(leg['amounts'][k])
            assert sums['net'] == sums['gross_reference']-sums['slippage_cost']-sums['fees']+sums['funding']
            control['cases'][case_name][arm] = {'events': event_refs, 'totals': {
                k: {'numerator': str(v.numerator), 'denominator': str(v.denominator),
                    'display_decimal_36_digits': decimal(v)} for k, v in sums.items()}}
    failures = []
    for holding_hours in (4, 12):
        test = copy.deepcopy(bundle)
        es = [copy.deepcopy(e) for e in schedule if sha(canonical(e)) in ids]
        for event in es:
            event['exit_ms'] = event['entry_ms']+holding_hours*3600000
        test['execution']['exit_lag_bars'] = holding_hours+2
        test['schedule']['content'] = canonical({'scope': 'feature_only_no_returns', 'events': es}).decode()
        test['schedule']['sha256'] = sha(test['schedule']['content'].encode())
        spec = json.loads(test['spec']['content']);spec['data']['precommitted_events'] = 69
        test['spec']['content'] = canonical(spec).decode();test['spec']['sha256'] = sha(test['spec']['content'].encode())
        fixture_raw = canonical(test); fixture_pins = dict(pins)
        fixture_pins.update(bundle_sha256=sha(fixture_raw), spec_sha256=test['spec']['sha256'], schedule_sha256=test['schedule']['sha256'])
        try:
            engine.validate_bundle(fixture_raw, fixture_pins, deadline_monotonic=time.monotonic()+30)
            raise AssertionError('Overlapping synthetic successor must not pass')
        except sys.modules['qf_research_cashflow'].CashflowError as exc:
            assert exc.code == 'duplicate_unordered_or_overlapping_event', exc.code
            failures.append({'holding_hours': holding_hours, 'actual_core_error': exc.code,
                             'fixture_hash': sha(fixture_raw), 'scope': 'In-memory negative fixture, not published input'})
    thinned = []
    prior_exit = -1
    for e in eligible:
        t = e['event_timestamp_ms']
        if t+2*3600000 >= prior_exit:
            thinned.append(e);prior_exit=t+14*3600000
    behavior = {'schema': 'quality_only_coverage_capability_proof_v1',
                'bundle_sha256': sha(raw), 'source_window': bundle['window'],
                'component_integrity': components, 'original_quality_events': quality['events'],
                'original_quality_only': quality['no_economic_results_computed'],
                'funding_scope': 'Pinned provider acquisition/coverage receipt; no proof of missing exchange events from empty rows alone',
                'quality_source_hashes': {n: source['/opt/quant-fabric/10_scripts/'+n+'.py']['sha256'] for n in ('qf_paired_calibration', 'qf_research_cashflow')},
                'lag_capability': 'Core lines214-217 accepts ordered positive integer lags; not hardcoded one hour',
                'constraints': ['two distinct legacy/corrected sign arms lines198-213',
                               'no overlapping exposure lines276-277',
                               'exact required window lines295-296; input row/coverage bounds must match derived contract'],
                'negative_quality_fixtures': failures,
                'minimal_reuse_route': 'No Worker protocol is proven necessary. Reuse variable lags plus two compatibility sign arms, derive approved nonoverlap schedule and exact raw-source window/provenance. Do not weaken old guard or mutate old bundle.',
                'optional_nonoverlap_12h_greedy_example': {'count': len(thinned), 'events': thinned,
                    'cohort_sha256': sha(canonical(thinned)), 'status': 'ENGINEERING_CANDIDATE_ONLY_NOT_APPROVED_PLAN_NOT_TESTED_OUTCOMES'},
                'rss_bound_enforcement': 'UNVERIFIED; do not claim active 512MiB limit',
                'execution_ready': False, 'allocation_active': False, 'model_calls': 0,
                'new_economic_calculation_calls': 0, 'raw_source_fetches': 0}
    refs = [output('cohort-69.json', cohort), output('matched-1h-control-69.json', control),
            output('coverage-and-capability.json', behavior)]
    print(json.dumps({'files': refs, 'quality_only_passed': True, 'negative_fixture_count': 2,
                      'nonoverlap_candidate_count': len(thinned)}))


if __name__ == '__main__':
    main()
