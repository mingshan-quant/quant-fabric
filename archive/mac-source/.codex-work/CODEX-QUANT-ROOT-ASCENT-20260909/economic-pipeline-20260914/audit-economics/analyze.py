"""Arithmetic and scope audit of already exposed development receipts only."""
from collections import Counter
from decimal import Decimal, localcontext
from fractions import Fraction
import hashlib
import json
from pathlib import Path

H = Path(__file__).resolve().parent


def load(prefix):
    paths = list(H.glob(prefix + '-20*.json'))
    assert len(paths) == 1, (prefix, paths)
    return json.loads(paths[0].read_bytes())


def rational(value):
    return Fraction(int(value['numerator']), int(value['denominator']))


def decimal(value):
    with localcontext() as context:
        context.prec = 36
        return str(Decimal(value.numerator) / Decimal(value.denominator))


def analyze():
    detail, funnel, final = load('detail'), load('funnel'), load('final-scope')
    source = load('sources')
    state = detail['files']['/opt/quant-fabric/14_ledgers/profit_evidence_orchestration_state.json']['value']
    rows = state['lineages']
    paired = next(r for r in detail['selected_results'] if r['task_id'].endswith('-118-001'))
    report = paired['details']['paired_result']['result']
    audit = {'schema': 'readonly_economic_scope_audit_v1', 'fact_cutoff': final['at'],
             'canonical_head_at_final_metadata_read': final['canonical_head'],
             'new_experiment_count': 0, 'new_model_calls': 0, 'production_writes': 0,
             'independent_acceptance': False, 'protected_oos_read': False,
             'lineage_projection': {'rows': len(rows),
                'decision': dict(Counter(r.get('decision', '') for r in rows)),
                'stage_state': dict(Counter(r.get('candidate_stage_state', '') for r in rows)),
                'latest_status': dict(Counter(r.get('latest_status', '') for r in rows)),
                'decision_reason': dict(Counter(r.get('reason', '') for r in rows)),
                'unique_candidate_ids': len({r.get('candidate_id') for r in rows if r.get('candidate_id')}),
                'warning': 'Projection rows, stages and decisions are different axes, not independent economic experiments.'},
             'paired': {'task_id': paired['task_id'], 'result_commit': paired['commit_seq'],
                'result_sha256': paired['details']['result_sha256'], 'cases': {},
                'metering': paired['details'].get('metering'),
                'authority_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
                'economic_execution_count': 1, 'case_arm_outputs': 4,
                'equations_checked': 0, 'event_to_arm_total_checks': 0},
             'freqtrade_development': [], 'programs': [], 'model_supply': {}, 'source_identity': {}}
    for name, case in report['cases'].items():
        audit['paired']['cases'][name] = {}
        for arm, totals in case['arm_totals'].items():
            sums = {k: Fraction(0) for k in totals}
            for event in case['events']:
                for leg in event['arms'][arm]['legs']:
                    a = {k: rational(v) for k, v in leg['amounts'].items()}
                    assert a['net'] == a['gross_reference'] - a['slippage_cost'] - a['fees'] + a['funding']
                    assert a['net'] == a['gross_filled'] - a['fees'] + a['funding']
                    assert a['fees'] == a['entry_fee'] + a['exit_fee']
                    for k in sums:
                        sums[k] += a[k]
                    audit['paired']['equations_checked'] += 3
            t = {k: rational(v) for k, v in totals.items()}
            assert t == sums
            audit['paired']['event_to_arm_total_checks'] += len(t)
            audit['paired']['cases'][name][arm] = {k: decimal(v) for k, v in t.items()}
    audit['paired']['cost_interpretation'] = {
        'fee': '0.0005 each entry and exit filled notional, per leg',
        'slippage': '0.0005 adverse price each side; stress 0.001, already in gross_filled',
        'reference_notional_per_event': '200 gross, not 100; BNB +100 BTC -50 ETH -50',
        'funding': '(entry_ms, exit_ms], signed actual settlements from input',
        'quantity': 'fractional theoretical reference quantity; not native rounded executable orders',
        'double_charge_found_in_paired_arithmetic': False,
        'hermes_negative_gross_reference_claim': 'REFUTED: negative gross_filled is post-slippage; reference gross is positive',
        'limitation': 'Accounting reconciliation of permitted returned detail, not rerun, not statistical advantage or protected OOS.'}
    for r in detail['selected_results']:
        b = r['details'].get('structured_backtest_result') or {}
        if r['status'] != 'success' or 'trade_cashflow_evidence' not in b:
            continue
        cf = b['trade_cashflow_evidence']; t = cf['totals']
        price, fees, funding = (Decimal(t[k]) for k in ('price_pnl', 'fees', 'funding_pnl'))
        reconstructed = price - fees + funding
        assert reconstructed == Decimal(t['reconstructed_net_profit'])
        delta = Decimal(t['native_profit_abs']) - reconstructed
        assert abs(delta) < Decimal('0.000001')
        audit['freqtrade_development'].append({'task_id': r['task_id'], 'commit_seq': r['commit_seq'],
            'status': cf['status'], 'trade_count': b['total_trades'], 'totals': t,
            'runtime_observed': b['native_execution_conformance']['report']['observed'].get('runtime_version'),
            'source_hash': b['input_dataset_sha256'], 'cashflow_hash': cf['canonical_sha256'],
            'formal_acceptance': cf.get('independent_acceptance'),
            'authority_class': r['task_scope']['evidence_authority_class'],
            'reconciled_native_difference': str(delta),
            'warning': 'Native summary fee/slippage estimates are not the exact cashflow totals; do not charge both.'})
    for p in funnel['programs']:
        v = p['value']
        audit['programs'].append({'path': p['path'], 'sha256': p['sha256'],
            'program_id': v['program_id'], 'expires_at': v['expires_at'], 'budget': v['budget']})
    registry = funnel['files']['/opt/quant-fabric/09_configs/research_programs_v1.json']
    audit['registry'] = registry
    receipt = detail['files']['/opt/quant-fabric/04_reports/paired_w118_consumption_receipt.json']
    audit['w118_consumption'] = receipt
    blind = final['blind_results']
    audit['model_supply'] = {'blind_tasks_with_result': len(blind),
        'task_statuses': dict(Counter(r['status'] for r in blind)),
        'tasks_with_observed_usage': sum(bool(r['usage'].get('usage_records')) for r in blind),
        'reported_usage_records_total': sum(r['usage'].get('usage_records', 0) for r in blind),
        'reported_tokens_total': sum(r['usage'].get('total_tokens', 0) for r in blind),
        'usage_scope': 'Worker session-persistence telemetry, not provider billing; usage records do not uniquely prove billable requests',
        'latest_model_task_with_usage': next(r for r in reversed(blind) if r['usage'].get('usage_records')),
        'last_three': blind[-3:],
        'actual_model_provider': 'UNVERIFIED: selected structured probe/result metadata does not name model or provider; no secret/profile read',
        'current_controller_phase': final['v81_state']['value']['phase'],
        'hub_loadavg': final['hub_resources']['loadavg'],
        'worker_resource_probe': 'NO_ROWS_IN_QUERIED_HEARTBEAT_LEDGER; not evidence Worker offline; telemetry coverage gap'}
    latest_tasks = {}
    for t in funnel['tasks']:
        latest_tasks[t['task_id']] = t
    engineering_ids = {r['task_id'] for r in detail['selected_results']
                       if r['details'].get('economic_execution_performed') is False}
    audit['research_program_task_counts'] = dict(Counter(t.get('status') for t in latest_tasks.values()
        if t.get('params', {}).get('research_program_id') and t['task_id'] not in engineering_ids))
    audit['research_program_engineering_only_excluded'] = sorted(engineering_ids)
    audit['counter_correction'] = 'Initial analysis.json omitted marker from task metadata and counted three completed preflights; join explicit non-economic result semantics instead. Preserve initial local capture.'
    audit['model_supply']['last_created_task_by_type'] = {
        typ: max((t.get('created_at') or '' for t in latest_tasks.values() if t.get('task_type') == typ), default='')
        for typ in ('deepseek_harness_blind_hypothesis', 'deepseek_harness_real_research')}
    for capture in (source, detail, final):
        for path, r in capture['files'].items():
            if 'text' in r:
                assert hashlib.sha256(r['text'].encode()).hexdigest() == r['sha256']
                audit['source_identity'][path] = {k: r[k] for k in ('sha256', 'bytes')}
    return audit


if __name__ == '__main__':
    raw = (json.dumps(analyze(), ensure_ascii=False, indent=2) + '\n').encode()
    with (H / 'analysis-r2.json').open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'file': str(H / 'analysis-r2.json'), 'sha256': hashlib.sha256(raw).hexdigest()}))
