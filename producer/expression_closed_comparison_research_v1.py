"""Isolated research comparator, not an authenticated receipt or a grant."""
import math,hashlib,json
from pathlib import Path
import pandas as pd

HOUR_MS=3600000

def compare(spec,frames,clock,evaluator):
    pairs=tuple(spec.pairs)
    if len(pairs)!=30 or len(set(pairs))!=30 or set(frames)!=set(pairs) or type(clock) is not int or clock%HOUR_MS:
        raise ValueError('POOL_OR_CLOCK')
    cutoff=pd.Timestamp(clock+HOUR_MS,unit='ms',tz='UTC')
    bounded={}
    for pair in pairs:
        frame=frames[pair]
        if frame.empty or 'date' not in frame:raise ValueError('MISSING_FRAME')
        dates=pd.to_datetime(frame['date'],utc=True)
        if dates.isna().any() or dates.duplicated().any() or not dates.is_monotonic_increasing:raise ValueError('INVALID_TIMES')
        part=frame.loc[dates<cutoff].copy(deep=True)
        if part.empty or pd.Timestamp(part['date'].iloc[-1]).value//1000000!=clock:raise ValueError('CLOSED_BAR_MISSING')
        bounded[pair]=part
    full=evaluator(spec,frames,[clock]);slice_=evaluator(spec,bounded,[clock])
    if len(full)!=1 or len(slice_)!=1:raise ValueError('POINT_COUNT')
    return compare_points(spec,full[0],slice_[0],clock)


def compare_points(spec,a,b,clock):
    pairs=tuple(spec.pairs)
    if len(pairs)!=30 or len(set(pairs))!=30 or type(clock) is not int or clock%HOUR_MS:raise ValueError('POOL_OR_CLOCK')
    fields=('decision_candle_open_ms','executable_open_ms','rebalance','long','short','scores','eligible','unavailable','status')
    for point in (a,b):
        if not isinstance(point,dict) or any(field not in point for field in fields):raise ValueError('POINT_FIELD_MISSING')
        if not isinstance(point['long'],list) or not isinstance(point['short'],list) or not isinstance(point['eligible'],list) or not isinstance(point['unavailable'],dict) or not isinstance(point['status'],str) or type(point['rebalance']) is not bool:raise ValueError('POINT_FIELD_TYPE')
        if point.get('decision_candle_open_ms')!=clock or point.get('executable_open_ms')!=clock+HOUR_MS:raise ValueError('POINT_CLOCK')
        scores=point.get('scores')
        if not isinstance(scores,dict) or set(scores)!=set(pairs) or any(not isinstance(x,(int,float)) or not math.isfinite(x) for x in scores.values()):raise ValueError('SCORE_UNAVAILABLE')
    different=[field for field in fields if a.get(field)!=b.get(field)]
    return {'decision_ms':clock,'pairs':len(pairs),'mismatch_fields':different,'observed_equal':not different,'scope':'ISOLATED_UNAUTHENTICATED_COMPARATOR','qualification':'NOT_GRANTED'}


def funding_verify(packet,index_path):
    raw=Path(index_path).read_bytes();actual=hashlib.sha256(raw).hexdigest()
    if actual!=packet.get('exact_funding_index_sha256'):raise ValueError('FUNDING_INDEX_HASH')
    index=json.loads(raw);pairs=packet.get('pool')
    if not isinstance(pairs,list) or len(pairs)!=30 or len(set(pairs))!=30 or not isinstance(index,dict) or set(index)!=set(pairs):raise ValueError('FUNDING_POOL')
    start,end=packet.get('data_start_ms'),packet.get('data_end_ms')
    if type(start)is not int or type(end)is not int or start>=end:raise ValueError('FUNDING_WINDOW')
    count=0;window_count=0;pages=0
    for symbol in pairs:
        entries=index[symbol]
        if not isinstance(entries,list) or not entries:raise ValueError('FUNDING_PAGE_MISSING')
        previous=-1
        for entry in entries:
            path=Path(entry['path']);data=path.read_bytes()
            if len(data)!=entry['bytes'] or hashlib.sha256(data).hexdigest()!=entry['sha256']:raise ValueError('FUNDING_PAGE_HASH')
            rows=json.loads(data)
            if not isinstance(rows,list):raise ValueError('FUNDING_PAGE_FORMAT')
            for row in rows:
                if row.get('symbol')!=symbol or type(row.get('fundingTime')) is not int or row['fundingTime']<=previous:raise ValueError('FUNDING_EVENT_IDENTITY')
                previous=row['fundingTime'];count+=1
                if start<=row['fundingTime']<end:window_count+=1
            pages+=1
    return {'index_sha256':actual,'symbols':len(pairs),'pages':pages,'events':count,'window_events':window_count,'authority':'UNVERIFIED_EXTERNAL'}
