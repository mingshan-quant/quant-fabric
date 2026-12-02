#!/usr/bin/env python3
"""Offline five-slot public quote analysis; never simulates fills or PnL."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path


def iso(ms):
    return datetime.fromtimestamp(ms/1000, timezone.utc).isoformat()


def payload(record):
    response = record.get('raw_response')
    if not isinstance(response, dict) or response.get('isError'):
        raise ValueError('Missing or failed public response')
    data = response.get('structuredContent')
    if data is None:
        data = json.loads(next(x['text'] for x in response['content'] if x.get('type') == 'text'))
    return data.get('result', data)


def analyze(root):
    protocol = json.loads((root/'PROTOCOL.json').read_text())
    index = json.loads((root/'CAPTURE_INDEX.json').read_text())
    quotes, depths, failures = [], [], []
    hashes = {}
    for path in index['raw_files']:
        raw = (root/path).read_bytes()
        hashes[path] = hashlib.sha256(raw).hexdigest()
        record = json.loads(raw)
        row = {'slot':record['slot'], 'symbol':record['symbol'],
               'received_utc':iso(record['received_ms']),
               'request_started_utc':iso(record['request_started_ms']),
               'tool_roundtrip_ms':record['received_ms']-record['request_started_ms'],
               'source_path':path}
        try:
            data = payload(record)
            if record['kind'] == 'bookticker':
                if data.get('symbol') != record['symbol']:
                    raise ValueError('Symbol mismatch')
                b,a,bq,aq = map(float,(data['bidPrice'],data['askPrice'],data['bidQty'],data['askQty']))
                if not all(math.isfinite(x) and x>0 for x in (b,a,bq,aq)) or a<=b:
                    raise ValueError('Invalid/crossed quote')
                age = record['received_ms']-data['time']
                row.update({'exchange_time_utc':iso(data['time']), 'exchange_time_ms':data['time'],
                            'update_id':data.get('lastUpdateId'),
                            'bid':b, 'ask':a, 'bid_quantity':bq, 'ask_quantity':aq,
                            'event_age_ms':age, 'fresh_under_frozen_5s_rule':0<=age<=protocol['freshness_max_ms'],
                            'clock_status':'UNKNOWN_NEGATIVE_AGE' if age<0 else 'NONNEGATIVE_AGE',
                            'spread_bps':(a-b)/((a+b)/2)*10000,
                            'bid_top_notional_usdt':b*bq, 'ask_top_notional_usdt':a*aq,
                            'min_top_notional_usdt':min(b*bq,a*aq)})
                quotes.append(row)
            elif record['kind'] == 'depth20':
                b,bq = map(float,data['bids'][0]); a,aq = map(float,data['asks'][0])
                row.update({'exchange_time_utc':iso(data['T']), 'exchange_time_ms':data['T'],
                            'event_age_ms':record['received_ms']-data['T'],
                            'update_id':data.get('lastUpdateId'),
                            'bid':b, 'ask':a, 'bid_quantity':bq, 'ask_quantity':aq,
                            'min_top_notional_usdt':min(b*bq,a*aq),
                            'bid_levels':len(data['bids']), 'ask_levels':len(data['asks'])})
                depths.append(row)
            else:
                raise ValueError('Unexpected response kind')
        except (ValueError, KeyError, TypeError, StopIteration) as error:
            failures.append({**row,'reason':str(error)})
    quotes.sort(key=lambda x:(x['slot'],x['symbol']))
    depths.sort(key=lambda x:(x['slot'],x['symbol']))
    summaries = []
    for symbol in protocol['symbols']:
        rows = [x for x in quotes if x['symbol']==symbol]
        fresh = [x for x in rows if x['fresh_under_frozen_5s_rule']]
        price_regression = [rows[i]['slot'] for i in range(1,len(rows)) if rows[i]['exchange_time_ms']<rows[i-1]['exchange_time_ms']]
        unknown = len(rows)!=protocol['slot_count'] or any(x['event_age_ms']<0 for x in rows)
        all_fresh = len(fresh)==protocol['slot_count']
        full_property = all_fresh and all(x['spread_bps']>8 and x['min_top_notional_usdt']>=100 for x in rows)
        summaries.append({'symbol':symbol,'valid_quote_slots':len(rows),'fresh_quote_slots':len(fresh),
            'raw_sample_spread_min_bps':min((x['spread_bps'] for x in rows),default=None),
            'raw_sample_spread_max_bps':max((x['spread_bps'] for x in rows),default=None),
            'fresh_sample_spread_over_8bps':sum(x['spread_bps']>8 for x in fresh),
            'fresh_sample_spread_over_14bps':sum(x['spread_bps']>14 for x in fresh),
            'fresh_sample_top100_count':sum(x['min_top_notional_usdt']>=100 for x in fresh),
            'all_valid_sample_top100_count':sum(x['min_top_notional_usdt']>=100 for x in rows),
            'stale_event_slots':[x['slot'] for x in rows if x['event_age_ms']>protocol['freshness_max_ms']],
            'fresh_slots_top_notional_below100':[x['slot'] for x in fresh if x['min_top_notional_usdt']<100],
            'fresh_slots_spread_not_over8':[x['slot'] for x in fresh if x['spread_bps']<=8],
            'exchange_timestamp_regression_slots':price_regression,
            'min_top_notional_series_usdt':[x['min_top_notional_usdt'] for x in rows],
            'event_age_series_ms':[x['event_age_ms'] for x in rows],
            'first_to_last_min_top_notional_change_pct':(rows[-1]['min_top_notional_usdt']/rows[0]['min_top_notional_usdt']-1)*100 if rows else None,
            'finite_sampled_conjunction':'UNKNOWN' if unknown else ('SUPPORTED_FOR_THESE_FIVE_SAMPLES_ONLY' if full_property else 'REFUTED_FOR_THESE_FIVE_SAMPLES_ONLY')})
    slots = index['slots']
    return {'schema':'future_five_public_quote_result/v1','experiment_id':protocol['experiment_id'],
        'scope':'FALSIFIABLE_FINITE_OBSERVATION_ONLY_NOT_CHANNEL_LIVENESS_OR_ECONOMIC_ELIGIBILITY',
        'hundred_usdt_is_only_frozen_observation_comparison_not_live_entry_gate':True,
        'event_age_is_not_a_channel_liveness_gate':True,
        'execution_policy_or_authorization_changed':False,
        'protocol_sha256':hashlib.sha256((root/'PROTOCOL.json').read_bytes()).hexdigest(),
        'frozen_at_utc':protocol['frozen_at_utc'], 'symbols':protocol['symbols'],
        'market_requests':index['market_requests'], 'valid_quotes':len(quotes),'valid_depths':len(depths),
        'first_request_utc':iso(slots[0]['started_ms']), 'last_slot_start_utc':iso(slots[-1]['started_ms']),
        'observed_slot_start_span_seconds':(slots[-1]['started_ms']-slots[0]['started_ms'])/1000,
        'slot_start_lateness_ms':[x['started_ms']-x['target_ms'] for x in slots],
        'adjacent_slot_start_intervals_seconds':[(slots[i]['started_ms']-slots[i-1]['started_ms'])/1000 for i in range(1,len(slots))],
        'deviation':'First slot started 8.488s late; next slot followed the unchanged absolute schedule. No replacement samples or retries.',
        'summaries':summaries,'quotes':quotes,'depths':depths,'failures':failures,
        'interpretation':{'event_age_is_not_transport_latency':True,
          'event_age_caveat':'Ticker.time is an exchange-reported event/transaction timestamp. An old unchanged top-of-book may coexist with a fresh REST response; this metric alone does not prove delayed provider delivery.',
          'depth_vs_ticker':'First/final depth is a separate asynchronous snapshot and may have a newer transaction timestamp without a different BBO.',
          'finite_sample_only':True,'continuous_persistence_unobserved':True,
          'quote_and_depth_exclude_rpi_orders':True,'maker_fill_probability':'UNKNOWN','real_fill_count':0,
          'account_actual_fee':'UNKNOWN','profit_result':None,'economic_or_live_qualification':False,
          'full_30minute_collection_completed':False,'continuous_l2_completed':False},
        'input_sha256':hashes}


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--check',action='store_true'); args=parser.parse_args()
    root=Path(__file__).resolve().parent
    result=analyze(root)
    target=root/'RESULT.json'
    if args.check:
        if json.loads(target.read_text())!=result: raise SystemExit('Five-slot replay mismatch')
    else:
        target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'status':'PASS','experiment_id':result['experiment_id'],'market_requests':result['market_requests'],
        'valid_quotes':result['valid_quotes'],'valid_depths':result['valid_depths'],
        'adjacent_intervals_seconds':result['adjacent_slot_start_intervals_seconds'],'summaries':result['summaries'],
        'real_fill_count':0,'profit_proven':False},ensure_ascii=False,indent=2))


if __name__=='__main__': main()
