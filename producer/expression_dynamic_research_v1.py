"""Research-only, closed-candle targets using the original alpha grammar.

This is not a Freqtrade strategy, a receipt, or an order authorization.
"""
import gzip
import hashlib
import json
import math
import numpy as np


def target_at(*, ms, opn, close, qvol, funding, known, symbols, expression,
              execution_ms, quantile, min_n, extras=None):
    """Return original-grammar cross-sectional targets at one executable open."""
    import alpha_factory as A
    import vec_panel_screen as V
    stamps=np.asarray(ms)
    if (stamps.ndim!=1 or not len(stamps) or np.any(np.diff(stamps)!=3600000)
            or type(execution_ms) is not int or execution_ms%3600000
            or type(symbols) is not list or symbols!=sorted(set(symbols))
            or type(expression) is not str or not expression
            or type(min_n) is not int or min_n<2 or type(quantile) not in (int,float)
            or not math.isfinite(quantile) or not 0<quantile<=0.5):
        raise ValueError('dynamic_expression_input')
    idx=np.flatnonzero(stamps==execution_ms)
    if len(idx)!=1:raise ValueError('dynamic_expression_clock_missing')
    index=int(idx[0]);shape=(len(stamps),len(symbols))
    arrays=[np.asarray(x) for x in (opn,close,qvol,known)]
    if any(x.shape!=shape for x in arrays) or len(funding)!=len(symbols):
        raise ValueError('dynamic_expression_panel_shape')
    if index<max(24,A.lookback(A.parse(expression))):raise ValueError('dynamic_expression_history_short')
    def before(values):
        result=np.asarray(values)[:index+1].copy();result[index]=np.nan;return result
    past_funding=[]
    for times,rates,marks in funding:
        times=np.asarray(times);rates=np.asarray(rates);marks=np.asarray(marks)
        if times.ndim!=1 or len(times)!=len(rates) or len(times)!=len(marks) or np.any(np.diff(times)<=0):
            raise ValueError('dynamic_expression_funding_shape')
        past_funding.append(tuple(x[times<execution_ms] for x in (times,rates,marks)))
    past_known=arrays[3][:index+1].copy();past_known[index]=False
    extra={}
    for key,value in (extras or {}).items():
        if np.asarray(value).shape!=shape:raise ValueError('dynamic_expression_extra_shape')
        extra[key]=before(value)
    past_open,past_close,past_qvol=(before(x) for x in arrays[:3])
    score=A.Panel(stamps[:index+1],past_open,past_close,past_qvol,past_funding,
                  cost_known=past_known,extras=extra).eval(expression)[-1]
    available=V.eligible(np.ones_like(past_open),past_qvol)[-1]
    result=V.book(score,available,quantile,min_n)
    if result is None:return {'status':'NO_TARGET','long':[],'short':[]}
    long,short=result
    return {'status':'TARGET','long':[symbols[j] for j in long],
            'short':[symbols[j] for j in short],'scores':score.tolist()}


def archived_terminal_target(*, packet_bytes, receipt_bytes, futures_bytes, pit_gzip,
                             finite_source_bytes, packet_sha256, pit_sha256,
                             finite_source_sha256, funding_events=None):
    """Recompute the finite packet's empty close marker as a forward decision."""
    from producer import expression_inputs_v1 as Inputs

    inputs = Inputs.validate(packet_bytes, futures_bytes, pit_gzip, finite_source_bytes,
                             packet_sha256=packet_sha256, pit_sha256=pit_sha256,
                             strategy_sha256=finite_source_sha256)
    packet = Inputs._json(packet_bytes)
    if hashlib.sha256(receipt_bytes).hexdigest() != packet['coarse_original_receipt']:
        raise ValueError('forward_terminal_receipt_changed')
    receipt = Inputs._json(receipt_bytes)
    selected = [row for row in receipt['output']['rows'] if row.get('id') == packet['question_id']]
    if (len(selected) != 1 or packet['question_id'] not in receipt['effective_ids']
            or selected[0].get('expr') != packet['expression']
            or selected[0].get('rebalance') != packet['period_hours']
            or selected[0].get('quantile') != receipt['spec']['params']['quantile']):
        raise ValueError('forward_terminal_receipt_selection')
    terminal = packet['rebalance_points'][-1]
    hour = 3_600_000
    at = terminal['executable_open_ms']
    lo = packet['data_start_ms']
    if (type(at) is not int or not lo < at <= packet['data_end_ms'] or at % hour
            or terminal['decision_candle_open_ms'] != at - hour
            or terminal['long'] != [] or terminal['short'] != []):
        raise ValueError('forward_terminal_clock')
    symbols = packet['pool']
    pairs = [symbol[:-4] + '/USDT:USDT' for symbol in symbols]
    panel = Inputs._json(gzip.decompress(pit_gzip))['pairs']
    hours = (at - lo) // hour
    closed = np.asarray([panel[pair][:hours] for pair in pairs], dtype=np.float64)
    # Only the pre-decision prefix and an empty execution slot reach the scorer.
    def column(index):
        return np.vstack((closed[:, :, index].T, np.full((1, len(pairs)), np.nan)))

    shape = (hours + 1, len(pairs))
    known = np.ones(shape, dtype=bool)
    if 'funding_rate_last' in packet['expression'] and (
            type(funding_events) is not dict or set(funding_events) != set(pairs)):
        raise ValueError('forward_terminal_funding_missing')
    funding = []
    for pair in pairs:
        events = (funding_events or {}).get(pair, ())
        if not events and 'funding_rate_last' in packet['expression']:
            raise ValueError('forward_terminal_funding_missing')
        columns = tuple(zip(*events)) if events else ((), (), ())
        funding.append(tuple(np.asarray(values, dtype=dtype)
                             for values, dtype in zip(columns, (np.int64, float, float))))
    result = target_at(ms=np.arange(lo, at + hour, hour, dtype=np.int64), opn=column(1),
                       close=column(4), qvol=column(6), funding=funding, known=known,
                       symbols=symbols, expression=packet['expression'], execution_ms=at,
                       quantile=selected[0]['quantile'], min_n=receipt['spec']['min_n'],
                       extras={'high': column(2), 'low': column(3), 'count': column(7)})
    if result['status'] != 'TARGET':
        raise ValueError('forward_terminal_target_unavailable')
    evidence = {
        'schema': 'qf.expression-forward-terminal-target-research.v1',
        'packet_sha256': packet_sha256,
        'receipt_sha256': packet['coarse_original_receipt'],
        'input_identity_sha256': inputs['identity_sha256'],
        'decision_candle_open_ms': at - hour,
        'executable_open_ms': at,
        'long': result['long'],
        'short': result['short'],
    }
    encoded = json.dumps(evidence, sort_keys=True, separators=(',', ':')).encode()
    return {**evidence, 'identity_sha256': hashlib.sha256(encoded).hexdigest()}
