"""Sidecar-only arithmetic and proposed feedback projection; no production writes."""
from decimal import Decimal, localcontext


def number(value):
    if isinstance(value, bool) or value is None:
        raise ValueError('not_money')
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError('nonfinite_money')
    return result


def text(value):
    return format(value, 'f')


def reconcile(child):
    """Independent formula replay from native single-entry/single-exit trades."""
    cash = child['cashflow']
    if not (cash['status'] == 'VALID' and cash['valid'] and cash['complete']):
        raise ValueError('invalid_cashflow')
    contract = cash['contract']
    if contract['stake_currency'] != 'USDT' or contract['evidence_class'] != 'development':
        raise ValueError('scope')
    native = child['native_trades']
    if len(native) != cash['count']['emitted']:
        raise ValueError('trade_count')
    expected_keys = ('price_pnl', 'funding_pnl', 'fees', 'native_profit_abs',
                     'slippage_cost', 'net_after_slippage', 'stress_net')
    totals = {k: Decimal(0) for k in expected_keys}
    per_trade = []
    with localcontext() as ctx:
        ctx.prec = 60
        for i, row in enumerate(native):
            amount = number(row['amount'])
            open_value = amount * number(row['open_rate'])
            close_value = amount * number(row['close_rate'])
            price = (open_value-close_value) if row['is_short'] else (close_value-open_value)
            funding = number(row['funding_fees'])
            fees = open_value*number(row['fee_open']) + close_value*number(row['fee_close'])
            raw_net = number(row['profit_abs'])
            reconstructed = price + funding - fees
            if abs(reconstructed - raw_net) > Decimal('0.0000001'):
                raise ValueError('native_trade_reconciliation')
            slip = (open_value*number(contract['slippage']['open_rate']) +
                    close_value*number(contract['slippage']['close_rate']))
            s = contract['preregistered_stress']
            stress_cost = (open_value*number(s['open_slippage_rate']) +
                           close_value*number(s['close_slippage_rate']) +
                           (open_value+close_value)*number(s['additional_fee_rate']) +
                           open_value*number(s['adverse_funding_rate_once']))
            values = dict(price_pnl=price, funding_pnl=funding, fees=fees,
                          native_profit_abs=raw_net, slippage_cost=slip,
                          net_after_slippage=raw_net-slip, stress_net=raw_net-stress_cost)
            for k,v in values.items():
                totals[k] += v
            per_trade.append({'index':i, 'native_delta':text(reconstructed-raw_net)})
        for key in expected_keys:
            if totals[key] != number(cash['totals'][key]):
                raise ValueError('cashflow_total_mismatch:'+key)
        tx = cash['transactions']
        if len(tx) != cash['count']['transactions']:
            raise ValueError('transaction_count')
        tx_net = sum((number(t['cashflow']) for t in tx), Decimal(0))
        reconstructed = totals['price_pnl'] + totals['funding_pnl'] - totals['fees']
        if tx_net != reconstructed:
            raise ValueError('transaction_conservation')
        return {'task_id':child['task_id'], 'currency':'USDT', 'sample_class':'DEVELOPMENT_EXPOSED',
                'trades':len(native), 'transactions':len(tx),
                'totals':{k:text(v) for k,v in totals.items()},
                'pure_price_gross':text(totals['price_pnl']),
                'price_plus_signed_funding_before_fees':text(totals['price_pnl']+totals['funding_pnl']),
                'native_plus_fees_rounded':text(totals['native_profit_abs']+totals['fees']),
                'reconstructed_native':text(reconstructed),
                'native_rounding_delta':text(reconstructed-totals['native_profit_abs']),
                'transaction_sum':text(tx_net), 'per_trade_checks':per_trade,
                'cost_contract':contract, 'cashflow_sha256':cash['canonical_sha256'],
                'capsule_path':child['capsule_path'], 'capsule_sha256':child['capsule_sha256'],
                'source_files':child['source']['files'],
                'economic_execution_delta':0, 'independent_economic_evidence_delta':0,
                'claim_scope':'arithmetic_recomputation_not_data_completeness_or_independent_OOS'}


def feedback_economics(cash):
    """Candidate addition to compact_context; retain original scalar field meanings."""
    totals = cash.get('totals') or {}
    required = ('price_pnl','funding_pnl','fees','native_profit_abs',
                'slippage_cost','net_after_slippage','stress_net')
    if cash.get('status') != 'VALID' or any(k not in totals for k in required):
        return {'status':'UNAVAILABLE', 'sample_class':'DEVELOPMENT_EXPOSED',
                'reason':'missing_validated_complete_cost_vector', 'cashflow':{}}
    n = {k:number(totals[k]) for k in required}
    if n['native_profit_abs']-n['slippage_cost'] != n['net_after_slippage']:
        raise ValueError('baseline_slippage_identity')
    if abs(n['price_pnl']+n['funding_pnl']-n['fees']-n['native_profit_abs']) > Decimal('0.0000001'):
        raise ValueError('native_rounding_identity')
    contract = cash.get('contract') or {}
    cost_policy = {k:contract[k] for k in ('fee_rate_per_leg','slippage') if k in contract}
    if 'preregistered_stress' in contract:
        cost_policy['stress'] = {k:v for k,v in contract['preregistered_stress'].items()
                                 if k != 'registration_id'}
    return {'status':'VALID', 'sample_class':'DEVELOPMENT_EXPOSED',
            'currency':contract.get('stake_currency','UNKNOWN'),
            'cost_policy':cost_policy,
            'cashflow':{k:totals[k] for k in required},
            'cashflow_sha256':cash.get('canonical_sha256'),
            'cost_semantics':{
                'price_pnl':'pure_price_pnl_excludes_funding_fees_slippage',
                'funding_pnl':'signed_native_trade_aggregate_added_once',
                'native_profit_abs':'price_plus_funding_minus_fees_native_rounding',
                'net_after_slippage':'native_minus_task_baseline_slippage',
                'stress_net':'native_minus_alternative_registered_stress_not_baseline_plus_stress'},
            'inference_limits':['not_independent_OOS','not_live_profit',
                'negative_is_valid_evidence_not_fabrication',
                'does_not_prove_entire_family_or_all_parameterizations_impossible']}


def compare_value(a, a_key, b, b_key):
    if a.get('currency') not in {'USDT'} or a.get('currency') != b.get('currency') or a_key != b_key:
        raise ValueError('incomparable_units_or_cost_basis')
    if not a.get('cost_policy') or a.get('cost_policy') != b.get('cost_policy'):
        raise ValueError('different_or_unknown_cost_policy')
    if a.get('sample_class') != b.get('sample_class'):
        raise ValueError('incomparable_sample_scope')
    return number(a['cashflow'][a_key]) - number(b['cashflow'][b_key])
