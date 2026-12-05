"""Bind frozen exact settlement pages to a coarse packet, without qualification."""
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import re
from producer import expression_inputs_v1 as Inputs, pit_history as P


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _decimal(value, label):
    if type(value) not in (str, int, float):
        raise ValueError('expression_settlement_numeric:' + label)
    try:
        out = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise ValueError('expression_settlement_numeric:' + label) from error
    if not out.is_finite():
        raise ValueError('expression_settlement_numeric:' + label)
    return out


def validate(packet_bytes, index_bytes, funding_files, *, packet_sha256, index_sha256):
    if (type(packet_bytes) is not bytes or not 0 < len(packet_bytes) <= 500000
            or type(index_bytes) is not bytes or not 0 < len(index_bytes) <= 1000000
            or type(funding_files) is not dict or _sha(packet_bytes) != packet_sha256
            or _sha(index_bytes) != index_sha256):
        raise ValueError('expression_settlement_input_pin')
    packet, index = Inputs._json(packet_bytes), Inputs._json(index_bytes)
    pool = packet.get('pool')
    lo, hi = packet.get('data_start_ms'), packet.get('data_end_ms')
    if (type(pool) is not list or len(pool) != 30 or len(set(pool)) != 30
            or type(index) is not dict or set(index) != set(pool)
            or packet.get('exact_funding_index_sha256') != index_sha256
            or type(lo) is not int or type(hi) is not int or lo >= hi):
        raise ValueError('expression_settlement_identity')
    names = {s: s[:-4]+'_USDT_USDT-1h-funding_rate.json' for s in pool
             if type(s) is str and s.endswith('USDT') and len(s) > 4}
    if len(names) != 30 or set(funding_files) != set(names.values()):
        raise ValueError('expression_settlement_pool')
    totals, pins, events = {}, [], {}
    for symbol in pool:
        name = names[symbol]; raw = funding_files[name]; pin = packet.get('path_members', {}).get(name)
        if (type(raw) is not bytes or type(pin) is not dict or len(raw) != pin.get('bytes')
                or _sha(raw) != pin.get('sha256')):
            raise ValueError('expression_settlement_funding_pin:' + symbol)
        recorded = Inputs._json(raw)
        if type(recorded) is not list:
            raise ValueError('expression_settlement_funding_shape:' + symbol)
        archive = {}
        for row in recorded:
            if type(row) is not list or len(row) < 2 or type(row[0]) is not int:
                raise ValueError('expression_settlement_funding_shape:' + symbol)
            if not lo <= row[0] < hi:
                continue
            if row[0] in archive:
                raise ValueError('expression_settlement_funding_duplicate:' + symbol)
            archive[row[0]] = _decimal(row[1], symbol)
        pages = index[symbol]
        if type(pages) is not list or not pages:
            raise ValueError('expression_settlement_pages_missing:' + symbol)
        selected = {}
        for page in pages:
            if (type(page) is not dict or set(page) != {'path','bytes','sha256'}
                    or type(page['sha256']) is not str or re.fullmatch(r'[a-f0-9]{64}',page['sha256']) is None
                    or type(page['path']) is not str or type(page['bytes']) is not int
                    or not 0 < page['bytes'] <= 8000000):
                raise ValueError('expression_settlement_page_pin:' + symbol)
            raw_page = P.pinned(page);pins.append(page['sha256']);rows = Inputs._json(raw_page)
            if type(rows) is not list:
                raise ValueError('expression_settlement_page_shape:' + symbol)
            for row in rows:
                if (type(row) is not dict or row.get('symbol') != symbol
                        or type(row.get('fundingTime')) is not int
                        or row.get('rateType', 'Regular') != 'Regular'):
                    raise ValueError('expression_settlement_event_identity:' + symbol)
                stamp = row['fundingTime']
                if not lo <= stamp < hi:
                    continue
                if stamp in selected:
                    raise ValueError('expression_settlement_event_duplicate:' + symbol)
                rate = _decimal(row.get('fundingRate'), symbol)
                mark = _decimal(row.get('markPrice'), symbol)
                if mark <= 0 or not math.isfinite(float(mark)):
                    raise ValueError('expression_settlement_mark:' + symbol)
                selected[stamp] = (rate, mark)
        if set(selected) != set(archive) or any(selected[t][0] != archive[t] for t in archive):
            raise ValueError('expression_settlement_archive_mismatch:' + symbol)
        totals[symbol] = len(selected)
        events[symbol] = [[t, str(selected[t][0]), str(selected[t][1])] for t in sorted(selected)]
    event_bytes=json.dumps(events,sort_keys=True,separators=(',',':')).encode()
    return dict(schema='qf.expression-settlement-binding.v1',packet_sha256=packet_sha256,
                index_sha256=index_sha256,page_sha256=sorted(pins),events_by_symbol=totals,
                event_values_sha256=_sha(event_bytes),total_events=sum(totals.values()),
                page_authority='UNVERIFIED',trade_funding='UNVERIFIED',economic_qualification='NOT_GRANTED')
