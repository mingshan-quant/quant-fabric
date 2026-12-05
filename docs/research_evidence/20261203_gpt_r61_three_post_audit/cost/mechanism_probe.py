#!/usr/bin/env python3
"""Input/feature probe only: no PnL, fitted thresholds, or live actions."""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOUR = 3600000


def payload(name):
    obj = json.loads((ROOT / 'data' / (name + '.response.json')).read_text())
    return obj['result']


def sign(x):
    return (x > 0) - (x < 0)


def valid_bar(row):
    if len(row) != 12 or int(row[6]) != int(row[0]) + HOUR - 1:
        raise ValueError('malformed_or_nonhour_bar')
    p = [float(row[i]) for i in (1, 2, 3, 4)]
    vol, buy = float(row[7]), float(row[10])
    if min(p) <= 0 or not all(map(math.isfinite, p + [vol, buy])) or vol <= 0 or not 0 <= buy <= vol:
        raise ValueError('invalid_price_or_taker_volume')
    return row


def feature_rows(oi, fut, spot, funding, end_ms):
    # All source clocks are explicitly in milliseconds. REST spot API here uses
    # ms; downloaded SPOT archives after 2025 may use microseconds and need a
    # separately documented conversion, never silent clock guessing.
    o = {int(r['timestamp']): r for r in oi}
    f = {int(r[0]): valid_bar(r) for r in fut if int(r[6]) <= end_ms}
    s = {int(r[0]): valid_bar(r) for r in spot if int(r[6]) <= end_ms}
    if len(o) != len(oi) or len(f) != len([r for r in fut if int(r[6]) <= end_ms]) or len(s) != len([r for r in spot if int(r[6]) <= end_ms]):
        raise ValueError('duplicate_timestamp')
    result = []
    for bar_open in sorted(f):
        # Wait a full hour after the common spot/perp bar has closed.
        decision = bar_open + 2 * HOUR
        if decision > end_ms + 1:
            continue
        previous = bar_open - HOUR
        if any(t not in mapping for mapping, t in ((f, previous), (s, previous), (s, bar_open))):
            continue
        fr, sr = f[bar_open], s[bar_open]
        future_return = math.log(float(fr[4]) / float(f[previous][4]))
        spot_return = math.log(float(sr[4]) / float(s[previous][4]))
        future_imbalance = 2 * float(fr[10]) / float(fr[7]) - 1
        spot_imbalance = 2 * float(sr[10]) / float(sr[7]) - 1
        lead_return = spot_return - future_return
        flow_gap = spot_imbalance - future_imbalance
        # Fixed prospective hypothesis: spot confirms a price move that the
        # perpetual has not fully matched; follow the cash-price direction.
        cash_lead_signal = sign(lead_return) if sign(lead_return) == sign(flow_gap) else 0
        row = {'decision_time_ms': decision, 'bar_open_time_ms': bar_open,
               'bar_close_time_ms': int(fr[6]), 'source_lag_ms': decision - (int(fr[6]) + 1),
               'futures_return_1h': future_return, 'spot_return_1h': spot_return,
               'futures_taker_imbalance': future_imbalance, 'spot_taker_imbalance': spot_imbalance,
               'spot_minus_perpetual_return': lead_return, 'spot_minus_perpetual_flow': flow_gap,
               'trade_close_basis_log': math.log(float(fr[4]) / float(sr[4])),
               'cash_lead_signal': cash_lead_signal, 'oi_transition_signal': None}
        oi_end = decision - HOUR
        # Statistics end time is distinct from kline start time. Require each
        # exact endpoint; absent records are not forward-filled.
        if all(t in o for t in (oi_end, oi_end-HOUR, oi_end-5*HOUR)):
            oi_values = [float(o[t]['sumOpenInterest']) for t in (oi_end, oi_end-HOUR, oi_end-5*HOUR)]
            if min(oi_values) <= 0 or not all(map(math.isfinite, oi_values)):
                raise ValueError('invalid_oi_quantity')
            delta_oi = math.log(oi_values[0] / oi_values[1])
            expansion_oi = math.log(oi_values[1] / oi_values[2])
            # Expansion -> contraction plus contemporaneous aggressive-flow
            # pressure; test exhaustion/reversal, not simple OI level ranking.
            active = expansion_oi > 0 and delta_oi < 0 and sign(future_return) == sign(future_imbalance)
            row.update(oi_end_ms=oi_end, oi_log_change_1h=delta_oi,
                       oi_log_change_prior_4h=expansion_oi,
                       oi_transition_signal=-sign(future_return) if active else 0)
        known_funding = [r for r in funding if int(r['fundingTime']) < decision]
        last = max(known_funding, key=lambda r: int(r['fundingTime'])) if known_funding else None
        row['last_settled_funding'] = last
        result.append(row)
    return result


def main():
    receipt = json.loads((ROOT / 'sample_receipt.json').read_text())
    for source in receipt['records']:
        b = (ROOT / source['path']).read_bytes()
        if hashlib.sha256(b).hexdigest() != source['stored_sha256']:
            raise ValueError('raw_source_hash_mismatch:' + source['name'])
    oi, futures, spot, funding = [payload(n) for n in ('oi_BTC', 'klines_BTC', 'spot_BTC', 'funding_BTC')]
    end = receipt['sample_end_ms']
    rows = feature_rows(oi, futures, spot, funding, end)
    # Recompute at every eligible decision using only then-available assumed
    # clocks. This is a causal implementation check, not proof of historical
    # vendor publication time and not the full Freqtrade qualification checks.
    truncation_pass = 0
    for row in rows:
        d = row['decision_time_ms']
        replay = feature_rows([r for r in oi if int(r['timestamp']) <= d-HOUR],
                              [r for r in futures if int(r[6]) < d-HOUR],
                              [r for r in spot if int(r[6]) < d-HOUR],
                              [r for r in funding if int(r['fundingTime']) < d], d-1)
        assert replay[-1] == row
        truncation_pass += 1
    oi_rows = [r for r in rows if r['oi_transition_signal'] is not None]
    oi_signals = [r for r in oi_rows if r['oi_transition_signal'] != 0]
    spot_signals = [r for r in rows if r['cash_lead_signal'] != 0]
    book = payload('book_BTC')
    mid = (float(book['askPrice']) + float(book['bidPrice'])) / 2
    full_spread = (float(book['askPrice']) - float(book['bidPrice'])) / mid * 10000
    output = {'schema': 'mechanism_input_probe/v1', 'symbol': 'BTCUSDT',
              'sample_end_ms': end, 'aligned_spot_perp_rows': len(rows),
              'oi_transition_eligible_rows': len(oi_rows), 'oi_transition_signal_rows': len(oi_signals),
              'cash_lead_signal_rows': len(spot_signals), 'truncation_checks_passed': truncation_pass,
              'source_clock_unit': 'milliseconds', 'signal_lag_ms': HOUR,
              'historical_publication_time': 'UNKNOWN', 'profitability': 'NOT_EVALUATED',
              'trial_count': 'feature probe; not registered economic hypotheses or independent wins',
              'current_snapshot_diagnostic_only': {'time_ms': book['time'], 'full_spread_bps': full_spread,
                                                   'historical_repricing_use': False},
              'features_sha256': None}
    feature_path = ROOT / 'mechanism_features.json'
    feature_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + '\n')
    output['features_sha256'] = hashlib.sha256(feature_path.read_bytes()).hexdigest()
    output['script_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    (ROOT / 'mechanism_probe_results.json').write_text(json.dumps(output, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps(output, ensure_ascii=False))


if __name__ == '__main__':
    main()
