"""Research-only, closed-candle targets using the original alpha grammar.

This is not a Freqtrade strategy, a receipt, or an order authorization.
"""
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
