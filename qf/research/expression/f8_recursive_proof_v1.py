"""Validate fixed-F8 decision coverage; alone this is never a receipt or grant."""
import hashlib
import json
import math

PACKET_SHA256 = '66d36077c79cdea13864ba904b5f1a5362d26b531bab190da7aa61b59cacc67b'
F8_SHA256 = 'f8a158c66d9df67d4a7613b4eb3d22f431807ff1854dd27893ae7fb6a349d597'
STARTUPS = (192, 199, 256, 288, 312)
SCHEMA = 'qf.f8-recursive-decision.v1'


def _pairs_and_clocks(packet_bytes):
    if type(packet_bytes) is not bytes or hashlib.sha256(packet_bytes).hexdigest()!=PACKET_SHA256:
        raise ValueError('f8_recursive_packet_changed')
    try:
        packet=json.loads(packet_bytes)
        pairs=[symbol[:-4]+'/USDT:USDT' for symbol in packet['pool']]
        clocks=[point['decision_candle_open_ms'] for point in packet['rebalance_points']]
    except (ValueError,KeyError,TypeError) as exc:raise ValueError('f8_recursive_packet_invalid') from exc
    if (len(pairs)!=30 or len(set(pairs))!=30 or len(clocks)!=7 or
            any(type(c) is not int or c%3600000 for c in clocks) or clocks!=sorted(set(clocks))):
        raise ValueError('f8_recursive_packet_invalid')
    return pairs,clocks


def validate_coverage(packet_bytes, traces):
    """Validate observations only. Receipt provenance must be checked separately."""
    pairs,clocks=_pairs_and_clocks(packet_bytes)
    if type(traces) is not list or len(traces)!=len(clocks):raise ValueError('f8_recursive_clock_coverage')
    for clock,trace in zip(clocks,traces):
        if (type(trace) is not dict or set(trace)!={'schema','source_sha256','clock_ms','samples'}
                or trace['schema']!=SCHEMA or trace['source_sha256']!=F8_SHA256 or trace['clock_ms']!=clock
                or type(trace['samples']) is not list or len(trace['samples'])!=len(pairs)*len(STARTUPS)):
            raise ValueError('f8_recursive_trace_identity')
        expected=[(pair,startup) for pair in pairs for startup in STARTUPS]
        for sample,key in zip(trace['samples'],expected):
            if (type(sample) is not dict or set(sample)!={'pair','startup','base_rows','part_rows','base','part','official_diff'}
                    or (sample['pair'],sample['startup'])!=key or type(sample['base_rows']) is not int
                    or type(sample['part_rows']) is not int or sample['base_rows']<312 or sample['part_rows']<key[1]
                    or sample['official_diff']!={}):
                raise ValueError('f8_recursive_sample_invalid')
            for side in ('base','part'):
                value=sample[side]
                if (type(value) is not dict or set(value)!={'clock_ms','score','eligible','rebalance','long','short'}
                        or value['clock_ms']!=clock or type(value['score']) not in (int,float)
                        or not math.isfinite(value['score']) or type(value['eligible']) is not int or value['eligible']!=30
                        or value['rebalance'] is not True or type(value['long']) is not bool or type(value['short']) is not bool):
                    raise ValueError('f8_recursive_nonfinite_or_clock')
            if sample['base']!=sample['part']:raise ValueError('f8_recursive_variance')
    return {'state':'COVERAGE_ONLY_NOT_A_RECEIPT','qualification':'NOT_GRANTED','clocks':len(clocks),
            'pairs':len(pairs),'startups':len(STARTUPS),'samples':len(clocks)*len(pairs)*len(STARTUPS)}
