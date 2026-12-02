#!/usr/bin/env python3
"""Recompute public real-data feasibility; deliberately does not estimate PnL.

Usage: python run_public_feasibility.py --root /path/to/saved/raw/files
The fee rates are sensitivity scenarios, NOT observed account commission.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING
import hashlib
import json
from pathlib import Path

def read(root, name):
    return json.loads((root / name).read_text())

def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path(__file__).parent)
    parser.add_argument('--maker-bps', type=float, default=2.)
    parser.add_argument('--taker-bps', type=float, default=5.)
    args = parser.parse_args()
    root = args.root
    quotes = read(root, 'usdsm_book_ticker_raw.json')['result']
    info = read(root, 'usdsm_exchange_info_raw.json')
    symbols = {s['symbol']: s for s in info['symbols']}
    newest = max(q.get('time', 0) for q in quotes)
    rows = []
    unknown = []
    for q in quotes:
        if not q['symbol'].endswith('USDT'):
            continue
        s = symbols.get(q['symbol'])
        if s is None:
            unknown.append(q['symbol'])
            continue
        bid, ask = float(q['bidPrice']), float(q['askPrice'])
        if s['status'] != 'TRADING' or bid <= 0 or ask <= bid:
            continue
        r = {'symbol': q['symbol'], 'contract_type': s['contractType'],
             'spread_bps': (ask-bid)/((ask+bid)/2)*1e4,
             'quote_age_relative_to_latest_ms': newest-q.get('time', 0),
             'min_top_notional_usdt': min(bid*float(q['bidQty']), ask*float(q['askQty']))}
        rows.append(r)
    rows.sort(key=lambda x: (-x['spread_bps'], x['symbol']))
    perps = [r for r in rows if r['contract_type'] == 'PERPETUAL']
    fresh = [r for r in perps if r['quote_age_relative_to_latest_ms'] <= 5000 and r['min_top_notional_usdt'] >= 100]
    maker_maker_floor = 2 * (args.maker_bps + args.maker_bps)
    maker_taker_floor = 2 * (args.maker_bps + args.taker_bps)
    wide = [r for r in fresh if r['spread_bps'] > maker_taker_floor]
    depth = read(root, 'tlm_depth_raw.json')
    b, bq = map(Decimal, depth['bids'][0])
    a, aq = map(Decimal, depth['asks'][0])
    minimum = (Decimal(5)/b).to_integral_value(rounding=ROUND_CEILING)
    trades = read(root, 'tlm_aggtrades_raw.json')['result']
    total_notional = sum(float(t['p'])*float(t['q']) for t in trades)
    total_ms = max(t['T'] for t in trades)-min(t['T'] for t in trades)
    coin_info = read(root, 'coinm_exchange_info_raw.json')
    coin_map = {s['symbol']: s for s in coin_info['symbols']}
    future_quotes = read(root, 'coinm_btc_syncread_raw.json')['result']
    spot = read(root, 'spot_btc_syncread_raw.json')['result']
    term = []
    for q in future_quotes:
        s = coin_map[q['symbol']]
        if s['contractType'] == 'PERPETUAL':
            continue
        days = (s['deliveryDate']-q['time'])/86400000
        gross = float(q['bidPrice'])/float(spot['askPrice'])-1
        # 10bp spot each side and 5bp futures entry/settlement, all doubled.
        # This approximation is only a price-cost diagnostic. It is not an
        # inverse-contract cashflow or terminal TWAP execution simulation.
        residual = gross-0.006
        term.append({'symbol': q['symbol'], 'days_to_delivery': days,
                     'gross_bid_vs_spot_ask_bps': gross*1e4,
                     'residual_after_60bps_scenario_bps': residual*1e4,
                     'simple_annualized_residual_before_finance': residual*365/days,
                     'contract_size_usd': s['contractSize'],
                     'bid_contracts_at_top': q['bidQty'],
                     'spot_exchange_timestamp_available': False,
                     'state': 'NON_ATOMIC_PRICE_DIAGNOSTIC_NOT_ARBITRAGE_PROOF'})
    result = {
        'state': 'PUBLIC_ACTUAL_DATA_FEASIBILITY_ONLY_NO_PROFIT_RESULT',
        'baseline': 'f95c7c9070a2bc4f42f91b2775f2e844a043fb14',
        'newest_quote_utc': iso(newest),
        'counts': {'all_returned_quotes': len(quotes),
                   'valid_trading_usdt_by_contract_type': dict(Counter(r['contract_type'] for r in rows)),
                   'unmatched_exchangeinfo': unknown,
                   'perpetual_spread_over_8bps_before_freshness': sum(r['spread_bps']>8 for r in perps),
                   'fresh_top100_perpetuals': len(fresh),
                   'fresh_top100_above_doubled_maker_maker_fees': sum(r['spread_bps']>maker_maker_floor for r in fresh),
                   'fresh_top100_above_doubled_maker_taker_fees': len(wide)},
        'fee_scenario': {'account_actual_fee': 'UNKNOWN', 'maker_bps': args.maker_bps,
                         'taker_bps': args.taker_bps, 'commission_multiplier': 2,
                         'maker_maker_roundtrip_floor_bps': maker_maker_floor,
                         'maker_taker_roundtrip_floor_bps': maker_taker_floor,
                         'exclusions': ['ADVERSE_SELECTION','SLIPPAGE','FUNDING','UNFILLED','INVENTORY_RISK']},
        'fresh_wide_examples': wide,
        'major_coin_quotes': [r for r in rows if r['symbol'] in {'BTCUSDT','ETHUSDT','BNBUSDT','SOLUSDT','DOGEUSDT'}],
        'tlm_probe': {'depth_exchange_time': iso(depth['T']), 'spread_bps': float((a-b)/((a+b)/2)*10000),
                      'minimum_5usdt_buy_quantity': str(minimum),
                      'displayed_bid_ahead_divided_by_min_order': float(bq/minimum),
                      'aggtrade_rows':len(trades),'trade_duration_seconds':total_ms/1000,
                      'trade_notional_usdt':total_notional,
                      'aggtrade_json_bytes_per_observed_day_linear_estimate': (root/'tlm_aggtrades_raw.json').stat().st_size*86400000/total_ms,
                      'l2_update_volume': 'UNKNOWN_REQUIRES_L2_SAMPLE',
                      'fill_probability':'UNKNOWN_NO_CONTINUOUS_DEPTH_OR_ACTUAL_ORDER_RECEIPTS'},
        'dated_contract_probe': term,
        'limitations': ['ASYNCHRONOUS_QUOTES','SNAPSHOT_NOT_PERSISTENCE','POSTHOC_EXPLORATORY_CAPACITY_FILTER',
                        'NOT_FULL_RESEARCH_LEDGER_DUPLICATE_CHECK','NO_LIVE_QUALIFICATION'],
        'input_sha256': {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.glob('*_raw.json'))}
    }
    output = root/'PUBLIC_FEASIBILITY_RESULT.json'
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__ == '__main__':
    main()
