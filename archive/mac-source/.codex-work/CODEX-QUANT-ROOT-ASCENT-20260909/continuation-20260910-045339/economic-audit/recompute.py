"""Deterministic v7/v9 DEVELOPMENT accounting; never execute a strategy."""
import ast
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
RESEARCH = BASE/'research'
helper_path = RESEARCH/'v7-economic-recompute/recompute.py'
if hashlib.sha256(helper_path.read_bytes()).hexdigest() != '7370162cb0cad8d3ea8a473db7c90a71cfde2c5919ecc6d8a7fab5c594132020':
    raise ValueError('retained_helper_identity')
spec = importlib.util.spec_from_file_location('retained_v7_audit_helpers', helper_path)
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
D = Decimal
EPS = D('0.000000005')
require = old.require
parse = old.parse
sha = old.sha
PINS = {
    'v7': ('1d5ea8291c3248107a34900bc40219abf8b9b89435f468a6e8e03f7106a83b0c',
           '0f11f202340f5022befa78f4da88c77ed3b5a0264425c26bde71cb3170157001'),
    'v9': ('b4095b7cf605748d9155fddbbbde9e51752d81e660201d2388dcf1ac94bba7a5',
           '0d9a750fd840946d7334d4400489cec7e3eae213bda299e8fbfcce30207c22a9'),
}


def encode(value):
    return (json.dumps(value, default=str, sort_keys=True, indent=2, ensure_ascii=True)+'\n').encode()


def identity(trade):
    amount = trade.get('amount', trade.get('amount_base'))
    direction = trade.get('direction') or ('short' if trade['is_short'] else 'long')
    return (trade['pair'], direction, int(trade['open_timestamp']),
            int(trade['close_timestamp']), D(str(amount)))


def unique_by(rows, key):
    out = {}
    for row in rows:
        ident = key(row)
        require(ident not in out, 'duplicate_trade_identity')
        out[ident] = row
    return out


def accounting(trade, funding_rows, marks, contract):
    q, opened, closed = trade['amount'], trade['open_rate'], trade['close_rate']
    require(q > 0 and opened > 0 and closed > 0, 'positive_legs')
    require(trade['pair'] == 'BNB/USDT:USDT' and trade['leverage'] == 1
            and trade['is_open'] is False and type(trade['is_short']) is bool, 'trade_scope')
    require(trade['close_timestamp'] > trade['open_timestamp'], 'trade_times')
    sign = D(-1) if trade['is_short'] else D(1)
    n_open, n_close = q*opened, q*closed
    require(abs(n_open-trade['stake_amount']) <= EPS, 'stake_reconciliation')
    require(trade['fee_open'] == trade['fee_close'] == D(contract['fee_rate_per_leg']), 'fee_schedule')
    fee_open, fee_close = n_open*trade['fee_open'], n_close*trade['fee_close']
    orders = unique_by(trade['orders'], lambda o: o['ft_is_entry'])
    require(set(orders) == {True, False}, 'exact_two_legs')
    for entry, side, stamp, rate, notional, fee in [
        (True, 'sell' if trade['is_short'] else 'buy', trade['open_timestamp'], opened, n_open, fee_open),
        (False, 'buy' if trade['is_short'] else 'sell', trade['close_timestamp'], closed, n_close, fee_close),
    ]:
        order = orders[entry]
        require(order['ft_order_side'] == side and order['order_filled_timestamp'] == stamp
                and order['amount'] == q and order['safe_price'] == rate, 'order_identity')
        require(abs(order['cost']-notional-fee) < D('1e-10'), 'order_cost')
    events = []
    for event in funding_rows:
        stamp, rate = event[:2]
        require(stamp not in (trade['open_timestamp'], trade['close_timestamp']), 'ambiguous_funding_boundary')
        if trade['open_timestamp'] < stamp < trade['close_timestamp']:
            require(stamp in marks, 'missing_funding_mark')
            mark = marks[stamp][1]
            events.append({'timestamp_ms': stamp, 'rate': rate, 'mark_open': mark,
                           'amount_base': q, 'signed_cashflow': -sign*q*mark*rate})
    funding = sum((e['signed_cashflow'] for e in events), D(0))
    require(abs(funding-trade['funding_fees']) < D('1e-15'), 'funding_reconciliation')
    price = sign*(n_close-n_open)
    net = price-fee_open-fee_close+funding
    native = trade['profit_abs']
    require(net.quantize(D('0.00000001'), rounding=ROUND_HALF_EVEN) == native, 'native_round8')
    slip = contract['slippage']
    stress = contract['preregistered_stress']
    base_slip = n_open*D(slip['open_rate']) + n_close*D(slip['close_rate'])
    stress_slip = n_open*D(stress['open_slippage_rate']) + n_close*D(stress['close_slippage_rate'])
    extra_fee = (n_open+n_close)*D(stress['additional_fee_rate'])
    adverse = n_open*D(stress['adverse_funding_rate_once'])
    return {
        'pair': trade['pair'], 'direction': 'short' if sign == -1 else 'long',
        'native_trade_id': trade.get('trade_id', trade.get('id')),
        'open_timestamp': trade['open_timestamp'], 'close_timestamp': trade['close_timestamp'],
        'open_utc': datetime.fromtimestamp(trade['open_timestamp']/1000, timezone.utc).isoformat(),
        'close_utc': datetime.fromtimestamp(trade['close_timestamp']/1000, timezone.utc).isoformat(),
        'amount_base': q, 'open_rate': opened, 'close_rate': closed,
        'entry_tag': trade['enter_tag'], 'exit_reason': trade['exit_reason'],
        'hold_hours': D(trade['close_timestamp']-trade['open_timestamp'])/3600000,
        'open_notional': n_open, 'close_notional': n_close, 'price_pnl': price,
        'fee_open': fee_open, 'fee_close': fee_close, 'fees': fee_open+fee_close,
        'funding_pnl': funding, 'native_funding_pnl': trade['funding_fees'],
        'funding_events': events, 'funding_event_count': len(events),
        'reconstructed_net': net, 'native_net': native, 'rounding_delta': net-native,
        'slippage_cost': base_slip, 'net_after_slippage': native-base_slip,
        'stress_slippage_cost': stress_slip, 'stress_additional_fee': extra_fee,
        'stress_adverse_funding': adverse, 'stress_net': native-stress_slip-extra_fee-adverse,
        'economic_price_legs': [-sign*n_open, sign*n_close],
    }


def load_run(version):
    summary_raw = old.checked_file(RESEARCH/(version+'-result.json'), PINS[version][0])
    capsule_raw = old.checked_file(RESEARCH/(version+'-native.zip'), PINS[version][1])
    members, source = old.validate_capsule(capsule_raw)
    summary = parse(summary_raw)
    document = parse(members['stats.json'])
    require(len(document['strategy']) == 1, 'one_strategy')
    strategy, native = next(iter(document['strategy'].items()))
    metadata = parse(members['export_metadata.json'])[strategy]
    structured = summary['structured_backtest_result']
    cash = structured['trade_cashflow_evidence']
    hash_cash = dict(parse(summary_raw, decimals=False)['structured_backtest_result']['trade_cashflow_evidence'])
    expected = hash_cash.pop('canonical_sha256')
    require(sha(old.canonical(hash_cash)) == expected, 'cashflow_canonical_hash')
    require(sha(old.canonical(cash['contract'])) == cash['contract_sha256'], 'cashflow_contract_hash')
    require(structured['native_execution_conformance']['report']['source'] == source, 'capsule_result_identity')
    require(structured['native_execution_conformance']['report']['capsule_sha256'] == PINS[version][1], 'capsule_pin')
    require(source['worker_observed_native_zip_sha256'] == structured['export_file_hash'], 'reported_full_zip_hash')
    manifest = summary['research_input_artifact']['manifest']
    require(sha(members['strategy.py']) == manifest['research_identity']['strategy_artifact_sha256'], 'strategy_pin')
    require(metadata['backtest_start_ts']*1000 == native['backtest_start_ts'] == 1775001600000
            and metadata['backtest_end_ts']*1000 == native['backtest_end_ts'] == 1782860400000, 'window_units')
    lo, hi = source['execution_window_seconds']
    require(lo <= native['backtest_run_start_ts'] <= native['backtest_run_end_ts'] <= hi, 'run_window')
    require(native['total_trades'] == structured['total_trades'] == len(native['trades']) == 7, 'seven_trades')
    require(native['starting_balance'] == 1000, 'native1000')
    return {'summary': summary, 'native': native, 'source': source, 'members': members,
            'metadata': metadata, 'cash': cash, 'strategy': strategy, 'manifest': manifest}


def audit_run(version, run, input_raw):
    data_members = old.read_members(input_raw, {c['artifact_path'] for c in run['manifest']['components']})
    data, data_pins = {}, []
    for component in run['manifest']['components']:
        raw = data_members[component['artifact_path']]
        require(sha(raw) == component['sha256'] and len(raw) == component['byte_size'], 'exact_approved_data_member')
        rows = parse(raw)
        old.validate_rows(rows, component)
        data[component['component']] = rows
        data_pins.append({'path': component['artifact_path'], 'sha256': sha(raw), 'rows': len(rows)})
    marks = unique_by(data['mark'], lambda r: r[0])
    ohlcv = unique_by(data['ohlcv'], lambda r: r[0])
    native_rows = unique_by(run['native']['trades'], identity)
    reported_rows = unique_by(run['cash']['trades'], identity)
    require(set(native_rows) == set(reported_rows), 'cashflow_trade_identity_set')
    rows = []
    for key, trade in sorted(native_rows.items()):
        reported = reported_rows[key]
        row = accounting(trade, data['funding'], marks, run['cash']['contract'])
        require(row['direction'] == ('short' if version == 'v7' else 'long'), 'run_direction')
        require(trade['open_rate'] == ohlcv[trade['open_timestamp']][1], 'entry_bar_open')
        closing_bar = ohlcv[trade['close_timestamp']]
        if trade['exit_reason'] == 'stop_loss':
            require(closing_bar[3] <= trade['close_rate'] <= closing_bar[2], 'stop_fill_inside_candle')
            require(trade['close_rate'] == trade['open_rate']*D('.9'), 'preregistered_ten_percent_stop')
            row['close_price_rule'] = 'native_stop_loss_price_inside_same_hour_OHLC_not_bar_open'
        else:
            require(trade['close_rate'] == closing_bar[1], 'exit_bar_open')
            row['close_price_rule'] = 'same_hour_OHLC_open'
        for actual, report in {'open_notional':'open_notional', 'close_notional':'close_notional',
                'price_pnl':'gross_price_pnl', 'fee_open':'fee_open', 'fee_close':'fee_close',
                'native_net':'native_profit_abs', 'net_after_slippage':'net_after_slippage', 'stress_net':'stress_net'}.items():
            require(row[actual] == D(reported[report]), 'summary_trade_'+report)
        tx = unique_by([t for t in run['cash']['transactions'] if t['trade_index'] == reported['trade_index']], lambda t:t['kind'])
        expected = {'open_price':(row['economic_price_legs'][0],trade['open_timestamp']),
                    'open_fee':(-row['fee_open'],trade['open_timestamp']),
                    'close_price':(row['economic_price_legs'][1],trade['close_timestamp']),
                    'close_fee':(-row['fee_close'],trade['close_timestamp']),
                    'funding_aggregate':(trade['funding_fees'],None)}
        require(set(tx) == set(expected), 'transaction_kind_set')
        for kind, (value, stamp) in expected.items():
            require(D(tx[kind]['cashflow']) == value and tx[kind]['timestamp'] == stamp
                    and tx[kind]['currency'] == 'USDT', 'transaction_value_'+kind)
        row['summary_trade_index_reference_only'] = reported['trade_index']
        row['identity'] = {'task_id': run['summary']['task_id'], 'run_id': run['metadata']['run_id'],
                           'strategy':run['strategy'], 'trade_key': list(key)}
        row['derived_audit_key_not_native_id'] = sha(encode(row['identity']))
        rows.append(row)
    totals = {key:sum((r[key] for r in rows),D(0)) for key in (
        'open_notional','close_notional','price_pnl','fee_open','fee_close','fees','funding_pnl',
        'native_funding_pnl','reconstructed_net','native_net','rounding_delta','slippage_cost',
        'net_after_slippage','stress_slippage_cost','stress_additional_fee','stress_adverse_funding','stress_net')}
    for key in ('open_notional','close_notional','price_pnl','fee_open','fee_close','fees','slippage_cost','net_after_slippage','stress_net'):
        require(totals[key] == D(run['cash']['totals'][key]), 'summary_total_'+key)
    require(abs(totals['funding_pnl']-D(run['cash']['totals']['funding_pnl'])) < D('1e-15'), 'funding_total')
    require(abs(totals['native_net']-run['native']['profit_total_abs']) < D('1e-12'), 'native_total_float_tolerance')
    require(abs(1000+totals['native_net']-run['native']['final_balance']) < D('1e-10'), 'native_final_balance')
    totals['funding_only_after_fees_and_base_slippage'] = totals['funding_pnl']-totals['fees']-totals['slippage_cost']
    totals['price_only_after_fees_and_base_slippage'] = totals['price_pnl']-totals['fees']-totals['slippage_cost']
    tree = ast.parse(run['members']['strategy.py'])
    settings = {}
    for cls in (x for x in tree.body if isinstance(x,ast.ClassDef)):
        for node in cls.body:
            if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name):
                try: settings[node.targets[0].id] = ast.literal_eval(node.value)
                except (ValueError,TypeError): pass
    return {'version':version,'task_id':run['summary']['task_id'],'run_id':run['metadata']['run_id'],
            'strategy':run['strategy'],'strategy_settings':settings,'rows':rows,'totals':totals,
            'data_members':data_pins,'capsule_members':{name:{'sha256':sha(raw),'bytes':len(raw)} for name,raw in run['members'].items()},
            'original_full_zip':{'reported_sha256':run['source']['worker_observed_native_zip_sha256'],
                                 'hash_scope':run['source']['native_zip_hash_scope'],'independently_read':False},
            'funding_events':sum(r['funding_event_count'] for r in rows),
            'funding_zero_events':sum(e['rate']==0 for r in rows for e in r['funding_events']),
            'funding_boundary':'strict interior; no native fill at a retained settlement timestamp',
            'native_trade_ids_present':any(r['native_trade_id'] is not None for r in rows)}


def compare(left, right):
    entry = lambda r:(r['pair'],r['open_timestamp'],r['amount_base'],r['open_rate'])
    a,b = unique_by(left,entry),unique_by(right,entry)
    result = {'exact_intervals':[], 'same_entry_different_exit':[], 'v7_unmatched':[], 'v9_unmatched':[]}
    for key in sorted(set(a)|set(b)):
        if key not in b:
            result['v7_unmatched'].append(a[key]);continue
        if key not in a:
            result['v9_unmatched'].append(b[key]);continue
        x,y=a[key],b[key]
        full = x['close_timestamp']==y['close_timestamp'] and x['close_rate']==y['close_rate']
        result['exact_intervals' if full else 'same_entry_different_exit'].append({
            'entry_key':list(key), 'v7':x, 'v9':y,
            'net_spread_v7_minus_v9':x['net_after_slippage']-y['net_after_slippage'],
            'price_spread':x['price_pnl']-y['price_pnl'],
            'funding_spread':x['funding_pnl']-y['funding_pnl'],
            'fee_spread':x['fees']-y['fees'], 'slippage_spread':x['slippage_cost']-y['slippage_cost'],
        })
    return result


def synthetic_f3():
    native = D('20')-D('.38')+D('.2')
    return {'classification':'SYNTHETIC_COUNTEREXAMPLE_NOT_ACCOUNT_RESULT',
            'native_net':native,'legacy_requested_margin_slippage':2*D(50)*D('.001'),
            'old_gate':native-2*D(50)*D('.001'),
            'actual_notional_base_slippage':(D(200)+D(180))*D('.001'),
            'correct_same_schedule_gate':native-(D(200)+D(180))*D('.001'),
            'separate_alternative_stress':native-D(380)*D('.002')-D(380)*D('.0005')-D(200)*D('.0001'),
            'threshold':D('19.5'), 'stress_is_not_baseline_gate':True}


def audit():
    inputs = {}
    hub = json.loads((HERE/'hub_snapshot.json').read_bytes())
    authority = json.loads((HERE/'hub_authority.json').read_bytes())
    for version in PINS:
        for suffix,pin in zip(('-result.json','-native.zip'),PINS[version]):
            path=RESEARCH/(version+suffix)
            inputs[str(path)]={'sha256':sha(old.checked_file(path,pin)), 'bytes':path.stat().st_size}
            remote='/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/'+version+suffix
            require(hub['files'][remote]['sha256']==pin,'local_hub_raw_pin_match')
    data_raw=old.checked_file(old.INPUT_ARCHIVE,old.PINS['input_container'])
    inputs[str(old.INPUT_ARCHIVE)]={'sha256':sha(data_raw),'scope':'only three manifest-bound public DEVELOPMENT JSON members; no original source paths followed'}
    versions={}
    for version in PINS:
        run=load_run(version)
        task=next(t for t in authority['tasks'] if t['task_id']==run['summary']['task_id'])
        params=task['params']
        require(params['cashflow_evidence_contract']==run['cash']['contract'],'registered_task_cashflow_contract')
        require(params['strategy_artifact_sha256']==sha(run['members']['strategy.py']),'registered_task_strategy_hash')
        require(str(params['slippage_assumption'])==run['cash']['contract']['slippage']['open_rate']
                ==run['cash']['contract']['slippage']['close_rate'],'unchanged_task_slippage_schedule')
        versions[version]=audit_run(version,run,data_raw)
        versions[version]['registered_task']={'path':task['path'],**authority['files'][task['path']]}
    pairing=compare(versions['v7']['rows'],versions['v9']['rows'])
    compact = copy_pairing(pairing)
    for path, pin in inputs.items():
        require(sha(Path(path).read_bytes())==pin['sha256'],'input_changed_during_audit')
    return {'schema':'same_mission_raw_economic_audit_v1','observed_at':datetime.now(timezone.utc).isoformat(),
            'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','inputs':inputs,
            'reused_helper':{'path':str(helper_path),'sha256':sha(helper_path.read_bytes()),'scope':'strict parsers, bounded ZIP validators, input identity only; old budget statement not reused'},
            'versions':versions,'pairing':compact,'synthetic_F3':synthetic_f3(),
            'formal_acceptance':False,'new_experiments':0,'new_independent_positive_evidence':0,
            'production_writes':False,'protected_oos_reads':False,'data_network_fetches':0,
            'limits':['retained development rows; exchange funding provenance reused from the prior bounded official archive comparison, not newly fetched',
                      'filtered capsules are not complete original ZIP custody',
                      'all-seven direction comparison has exit/reentry confounding; no causal beta claim']}


def copy_pairing(pairing):
    result={}
    for key, rows in pairing.items():
        result[key]=[]
        for row in rows:
            item=dict(row)
            if 'v7' in item:
                for side in ('v7','v9'):
                    item[side]={k:v for k,v in item[side].items() if k!='funding_events'}
            else:
                item.pop('funding_events',None)
            result[key].append(item)
    return result


if __name__=='__main__':
    result=audit()
    (HERE/'raw_recompute.json').write_bytes(encode(result))
    print(json.dumps({'status':'PASS','totals':{v:result['versions'][v]['totals'] for v in PINS},
                      'pair_counts':{key:len(rows) for key,rows in result['pairing'].items()}},default=str,indent=2))
