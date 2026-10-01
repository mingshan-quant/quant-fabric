"""Append-only R2 inputs: quality validation and old-result arithmetic only."""
import copy
import datetime
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import sys
import time
import types

R = Path(__file__).resolve().parent
H = R.parent
HOUR = 3600000
PARENT = 'ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131'
OLD_DELIVERY = '2fec63e2d61569a46648720c9642b3501f2dc068ae73dfde7d39079d31aa9eef'


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def artifact(value):
    raw = canonical(value)
    return {'content': raw.decode(), 'sha256': sha(raw)}


def load_capture(prefix):
    paths = list(H.glob(prefix+'-20*.json'))
    assert len(paths) == 1
    return json.loads(paths[0].read_bytes())


def exact(value):
    return Fraction(int(value['numerator']), int(value['denominator']))


def rational(value):
    return {'numerator': str(value.numerator), 'denominator': str(value.denominator)}


def main():
    assert sha((H/'DELIVERY.json').read_bytes()) == OLD_DELIVERY
    old_manifest = json.loads((H/'DELIVERY.json').read_bytes())['manifest_files']
    for ref in old_manifest:
        assert sha(Path(ref['path']).read_bytes()) == ref['sha256']
    source = load_capture('sources')['files']
    for name in ('qf_research_cashflow', 'qf_paired_calibration'):
        record = source['/opt/quant-fabric/10_scripts/'+name+'.py']
        assert sha(record['text'].encode()) == record['sha256']
        module = types.ModuleType(name)
        sys.modules[name] = module
        exec(compile(record['text'], '<captured-'+name+'>', 'exec'), module.__dict__)
    core = sys.modules['qf_paired_calibration']
    def forbidden(*args, **kwargs):
        raise AssertionError('new economic execution forbidden')
    for name in ('calculate', 'verify_report', '_leg', '_cli'):
        setattr(core, name, forbidden)
    original_path = H.parents[1]/('research-operating-20260913/paired/prepared/qf_research_artifact_'+PARENT+'.json')
    original_raw = original_path.read_bytes()
    assert sha(original_raw) == PARENT
    parent = json.loads(original_raw)
    old = next(r for r in load_capture('detail')['selected_results'] if r['task_id'].endswith('-118-001'))
    old_report = old['details']['paired_result']['result']
    schedule = json.loads(parent['schedule']['content'])['events']
    by_id = {sha(canonical(e)): e for e in schedule}
    assert set(by_id) == set(old_report['quality']['event_ids'])
    source_end = parent['window']['end_ms']
    eligible = [e for e in schedule if e['event_timestamp_ms']+14*HOUR < source_end]
    selected = []
    last_exit = -1
    for e in eligible:
        if e['entry_ms'] >= last_exit:
            selected.append(e)
            last_exit = e['event_timestamp_ms']+14*HOUR
    assert len(eligible) == 69 and len(selected) == 14
    ids = [sha(canonical(e)) for e in selected]
    listing = [{'parent_event_id': event_id, 'event_timestamp_ms': e['event_timestamp_ms'],
                'entry_ms': e['entry_ms'], 'legacy_sign': e['legacy_sign'],
                'semantic_sign': e['corrected_sign']} for event_id, e in zip(ids, selected)]
    cohort_hash = sha(canonical(listing))
    outputs = {}
    def add(name, value):
        raw = canonical(value)+b'\n'
        outputs[name] = raw
        return {'path': str(R/name), 'sha256': sha(raw), 'bytes': len(raw)}
    cohort_ref = add('cohort-14.json', {'schema': 'data_only_common_nonoverlap_cohort_v1',
        'parent_bundle_sha256': PARENT, 'eligible_count': 69, 'selected_count': 14,
        'selection': 'chronological earliest eligible; next entry >= previous 12h exit; original event+14h < source end',
        'selection_uses_outcomes': False, 'cohort_sha256': cohort_hash, 'events': listing})
    controls = {}
    for case_name, case in old_report['cases'].items():
        controls[case_name] = {}
        for arm, totals in case['arm_totals'].items():
            sums = {k: Fraction(0) for k in totals}
            refs = []
            for e in case['events']:
                if e['event_id'] not in ids:
                    continue
                refs.append({'parent_event_id': e['event_id'], 'existing_event_sha256': sha(canonical(e))})
                for leg in e['arms'][arm]['legs']:
                    for key in sums:
                        sums[key] += exact(leg['amounts'][key])
            assert len(refs) == 14
            assert sums['net'] == sums['gross_reference']-sums['fees']-sums['slippage_cost']+sums['funding']
            controls[case_name][arm] = {'totals': {k: rational(v) for k,v in sums.items()}, 'events': refs}
    control_ref = add('existing-1h-control-14.json', {'schema': 'existing_cashflow_subset_arithmetic_v1',
        'parent_result_sha256': old['details']['result_sha256'], 'cohort_sha256': cohort_hash,
        'new_execution': False, 'new_economic_evidence': False, 'cases': controls})
    generated_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    generated_ms = int(datetime.datetime.fromisoformat(generated_at).timestamp()*1000)
    tests = []
    trials = []
    for horizon in (4, 12):
        bundle = copy.deepcopy(parent)
        events = copy.deepcopy(selected)
        for e in events:
            e['exit_ms'] = e['entry_ms']+horizon*HOUR
        start, end = events[0]['event_timestamp_ms'], events[-1]['exit_ms']+HOUR
        semantic = {'parent_research_id': parent['research']['research_id'],
                    'kind': 'MECHANISM_IMPROVEMENT', 'intervention': 'holding-scale-cost-coverage',
                    'holding_hours': horizon, 'cohort_sha256': cohort_hash,
                    'sign_arms': {'legacy': 'original precedence sign', 'corrected': 'original semantic basis sign'},
                    'primary': 'semantic full-cost result versus SAME 14-event existing 1h semantic control',
                    'sample_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS'}
        semantic_hash = sha(canonical(semantic))
        research_id = 'QF-DEV-HOLDING-SCALE-'+str(horizon)+'H-'+semantic_hash[:16]
        lineage = {'parent_lineage_sha256': parent['research']['lineage_sha256'],
                   'parent_result_sha256': old['details']['result_sha256'], 'semantic_sha256': semantic_hash,
                   'cohort_sha256': cohort_hash, 'independent_increment': 0}
        lineage_ref = add('lineage-'+str(horizon)+'h.json', lineage)
        bundle['research'] = {'research_id': research_id, 'semantic_sha256': semantic_hash,
                              'lineage_sha256': sha(canonical(lineage))}
        bundle['producer_node'] = 'codex-macbook-staged'
        bundle['window'] = {'start_ms': start, 'end_ms': end, 'cadence_ms': HOUR}
        bundle['execution']['exit_lag_bars'] = horizon+2
        bundle['schedule'] = artifact({'scope': 'feature_only_no_returns', 'events': events})
        spec = {'schema_version': 'qf_research_readiness_spec_v1', 'spec_id': research_id,
                'semantic_sha256': semantic_hash, 'semantic_identity': semantic,
                'arms': copy.deepcopy(json.loads(parent['spec']['content'])['arms']),
                'costs': copy.deepcopy(json.loads(parent['spec']['content'])['costs']),
                'data': {'precommitted_events': 14, 'cohort_sha256': cohort_hash, 'parent_bundle_sha256': PARENT,
                         'window_start_ms': start, 'window_end_ms': end, 'sample_strength': 'THIN_DEVELOPMENT_NOT_VALIDATION'},
                'execution_protocol': {'entry_lag_bars': 2, 'exit_lag_bars': horizon+2,
                                       'holding_hours': horizon, 'one_basket_at_a_time': True},
                'decision': {'primary': semantic['primary'], 'secondary': 'legacy-versus-semantic at same new horizon; retain actual differing signs',
                             'promotion': 'forbidden', 'small_sample': '14 events cannot meet parent 60-event validation criterion; different development question only'},
                'dispatch_allowed': False, 'allocation_active': False}
        bundle['spec'] = artifact(spec)
        cost = json.loads(parent['cost_spec']['content'])
        cost['native_cashflow_evidence_contract']['preregistered_stress']['registration_id'] = research_id
        # Cost rates/formulas remain byte-value equivalent; only the new identity is bound.
        bundle['cost_spec'] = artifact(cost)
        derivations = []
        for component in bundle['inputs']:
            original_component = next(c for c in parent['inputs'] if c['kind']==component['kind'] and c['pair']==component['pair'])
            original_content = original_component['artifact']['content'].encode()
            assert sha(original_content) == original_component['artifact']['sha256']
            rows = json.loads(original_content)
            get_time = (lambda r:r['fundingTime']) if component['kind']=='funding' else (lambda r:r[0])
            subset = [r for r in rows if start <= get_time(r) < end]
            derived = artifact(subset)
            record = {'schema': 'frozen_source_window_projection_v1', 'parent_bundle_sha256': PARENT,
                'parent_component_sha256': sha(original_content), 'parent_source': original_component['source'],
                'parent_coverage': original_component['coverage'], 'kind': component['kind'], 'pair': component['pair'],
                'derived_component_sha256': derived['sha256'], 'start_inclusive_ms': start, 'end_exclusive_ms': end,
                'transformation': 'timestamp filter only; row values unchanged; deterministic JSON serialization',
                'row_values_unchanged': True, 'rows_before': len(rows), 'rows_after': len(subset),
                'producing_actor': 'codex-macbook-staged', 'generated_at': generated_at,
                'no_new_upstream_request': True,
                'decoder_semantics': 'raw_json_identity_v1 decodes this declared derived snapshot, NOT a claimed original Binance HTTP response'}
            record_raw = canonical(record)
            record_hash = sha(record_raw)
            record_name = str(horizon)+'h-'+component['kind']+'-'+component['symbol']+'-derivation.json'
            outputs[record_name] = record_raw
            derivations.append({'path': str(R/record_name), 'sha256': record_hash, 'bytes': len(record_raw)})
            component['artifact'] = derived
            component['source'] = {'identity': 'qf-local-derived-snapshot:'+record_hash,
                'provenance_sha256': record_hash, 'acquired_at_ms': generated_ms,
                'producing_node': 'codex-macbook-staged', 'transform': 'raw_json_identity_v1'}
            component['coverage'] = {'start_ms': start, 'end_ms': end, 'time_zone': 'UTC',
                'missing': 'FAIL_CLOSED', 'duplicate': 'FAIL_CLOSED', 'complete': True,
                'receipt_sha256': record_hash,
                'funding_times_ms': [get_time(r) for r in subset] if component['kind']=='funding' else None}
        raw = canonical(bundle)
        pins = {'bundle_sha256': sha(raw), 'spec_sha256': bundle['spec']['sha256'],
                'schedule_sha256': bundle['schedule']['sha256'], 'cost_spec_sha256': bundle['cost_spec']['sha256'],
                **bundle['research'], 'consumer_node': bundle['consumer_node']}
        begun = time.monotonic()
        quality = core.validate_bundle(raw, pins, deadline_monotonic=time.monotonic()+30)
        assert quality['events'] == 14 and quality['no_economic_results_computed'] is True
        tests.append({'test': str(horizon)+'h_actual_core_quality', 'status': 'PASS', 'elapsed_seconds': time.monotonic()-begun})
        for suffix, bad_raw, bad_pins, expected in [('mutation', raw+b' ', pins, 'hash_mismatch'),
                ('wrong_research', raw, {**pins,'research_id':'wrong-research'}, 'research_identity_mismatch')]:
            try:
                core.validate_bundle(bad_raw, bad_pins, deadline_monotonic=time.monotonic()+30)
                raise AssertionError('invalid fixture passed')
            except sys.modules['qf_research_cashflow'].CashflowError as exc:
                assert exc.code == expected, (suffix, exc.code)
                tests.append({'test': str(horizon)+'h_'+suffix, 'status':'PASS', 'actual_error':exc.code})
        assert len({e['legacy_sign'] != e['corrected_sign'] for e in events}) >= 1
        name = 'input-'+str(horizon)+'h-'+sha(raw)+'.json'
        outputs[name] = raw
        pins_ref = add('pins-'+str(horizon)+'h.json', pins)
        quality_ref = add('quality-'+str(horizon)+'h.json', quality)
        trials.append({'holding_hours': horizon, 'research_id': research_id,
            'input': {'path': str(R/name), 'sha256': sha(raw), 'bytes':len(raw)},
            'pins': pins_ref, 'lineage': lineage_ref, 'quality': quality_ref, 'derivations':derivations,
            'window':bundle['window'], 'event_count':14,
            'new_event_to_parent': [{'new_event_id':sha(canonical(e)), 'parent_event_id':old_id} for e,old_id in zip(events,ids)],
            'actual_sign_disagreements':sum(e['legacy_sign']!=e['corrected_sign'] for e in events)})
    proposal = {'schema':'successor_proposal_r2_v1', 'status':'QUALITY_VALIDATED_LOCAL_PROPOSAL_NOT_GRANTED_NOT_PUBLISHED',
        'parent_delivery_sha256':OLD_DELIVERY, 'supersedes_proposal_only':{'path':str(H/'proposed-cap.json'),'sha256':sha((H/'proposed-cap.json').read_bytes()),'reason':'69-window-compatible cohort overlaps; do not request activation of v1'},
        'cohort':cohort_ref,'existing_1h_control':control_ref, 'hypothesis':'Holding scale 4h then 12h may improve unchanged full-cost coverage of the semantic basis relation; not another one-hour sign replay',
        'selection_uses_new_outcomes':False,'primary_arm':'corrected','secondary_arm':'legacy',
        'arm_semantics':'Both original meaningful sign definitions and actual signed notionals preserved; no duplicated arm to satisfy schema',
        'sample_strength':'14 dependent exposed development events; no independent mechanism increment or promotion',
        'trials':trials,'second_trial_condition':'Only after valid 4h result with positive reference gross in primary semantic arm; otherwise close unused remainder; predicate is frozen before new outcomes',
        'cap':{'actual_executions_at_most':2,'seconds_per_execution':120,'total_seconds_at_most':240,
               'worker_concurrency':1,'evaluator_processes':1,'evaluator_parallelism':'serial pure-Python current core; no worker protocol change',
               'cpu_time_separate_hard_limit_claimed':False,'wall_timeout_required_seconds':120,
               'event_count_per_trial':14,'arms':2,'legs_per_arm_per_event':3,'cost_cases':2,
               'max_input_bytes':8388608,'max_output_bytes':33554432,
               'retries':0,'model_calls':0,'paid_calls':0,'new_external_source_requests':0,'real_funds':0,
               'valid_for_seconds_after_actual_approval':86400},
        'resource_basis':{'W118_wall_seconds':3.015,'W118_cpu_seconds':.625,'W118_input_bytes':268972,
                          'new_leg_cases_per_trial':168,'old_leg_cases':876,
                          'rss_measured':None,'rss_hardcap_claimed':False,
                          'input_output_limits':'existing core MAX_BYTES/MAX_OUTPUT_BYTES; event limit further reduced to14',
                          'runtime_timeout':'Existing Worker/CLI deadline mechanism; actual120 must be bound in new authorized task, not old1800 reused'},
        'authority':'Owner decides missing research allocation; Hermes/legitimate governance registers exact approved identities. Aquinas prepares/audits only.',
        'publication':'Main stages the fully bound derived snapshots through existing private-artifact admission. Local source identity explicitly describes derived data, not a forged upstream response. No publication/grant implied by quality PASS.',
        'cost_rates':{'fee_each_side':'0.0005','slippage_each_side':'0.0005','stress_slippage_each_side':'0.001','funding':'(entry,exit], actual frozen settlements'},
        'new_worker_protocol_required':False,'new_economic_executions':0,'independent_evidence_increment':0,
        'allocation_active':False,'technical_core_quality_pass':True,'formal_acceptance':False}
    add('SUCCESSOR-PROPOSAL-R2.json',proposal)
    add('tests.json',{'quality_and_negative_tests':tests,'passed':len(tests),'failed':0,
        'old_delivery_unchanged':True,'new_economic_calculation_calls':0,'new_network_calls':0,
        'scope':'Actual captured current validate_bundle only; old-result arithmetic; no new PnL'})
    for name,raw in outputs.items():
        assert not (R/name).exists(), 'Never overwrite staged R2 artifacts'
    for name,raw in outputs.items():
        with (R/name).open('xb') as stream:stream.write(raw)
    for ref in old_manifest:
        assert sha(Path(ref['path']).read_bytes()) == ref['sha256']
    manifest = {'schema':'local_successor_proposal_manifest_v1','parent_delivery_sha256':OLD_DELIVERY,
        'main':'SUCCESSOR-PROPOSAL-R2.json','created_at':generated_at,'status':proposal['status'],
        'files':[{'path':str(R/name),'sha256':sha(raw),'bytes':len(raw)} for name,raw in sorted(outputs.items())],
        'builder_script':{'path':str(Path(__file__)),'sha256':sha(Path(__file__).read_bytes())}}
    manifest_raw=canonical(manifest)+b'\n'
    with (R/'MANIFEST.json').open('xb') as stream:stream.write(manifest_raw)
    print(json.dumps({'manifest':str(R/'MANIFEST.json'),'sha256':sha(manifest_raw),'tests':len(tests),
        'trials':[{'h':t['holding_hours'],'sha':t['input']['sha256'],'bytes':t['input']['bytes'],'sign_disagreements':t['actual_sign_disagreements']} for t in trials]}))


if __name__=='__main__':
    main()
