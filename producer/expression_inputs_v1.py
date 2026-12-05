"""Validate isolated expression-panel inputs; no registration or qualification.

The embedded fingerprint and these checks do not authenticate PIT provenance.
The original archive-to-derived-input lineage must be verified separately.
"""
import gzip
import hashlib
import io
import json
import math
import re


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(raw):
    def bad(value):
        raise ValueError('expression_input_nonfinite_json:' + value)
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError('expression_input_duplicate_json_key')
            out[key] = value
        return out
    return json.loads(raw, parse_constant=bad, object_pairs_hook=unique)


def _number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def validate(packet_bytes, futures_bytes, pit_gzip, strategy_bytes, *, packet_sha256,
             pit_sha256, strategy_sha256):
    """Check actual bytes against a packet and return an explicitly unqualified identity."""
    for value in (packet_sha256, pit_sha256, strategy_sha256):
        if type(value) is not str or re.fullmatch(r'[a-f0-9]{64}', value) is None:
            raise ValueError('expression_input_pin_invalid')
    if (type(packet_bytes) is not bytes or not 0 < len(packet_bytes) <= 500000
            or type(pit_gzip) is not bytes or not 0 < len(pit_gzip) <= 8000000
            or type(strategy_bytes) is not bytes or not 0 < len(strategy_bytes) <= 50000
            or type(futures_bytes) is not dict):
        raise ValueError('expression_input_bounds')
    if (_sha(packet_bytes) != packet_sha256 or _sha(pit_gzip) != pit_sha256
            or _sha(strategy_bytes) != strategy_sha256):
        raise ValueError('expression_input_pin_changed')
    packet = _json(packet_bytes)
    with gzip.GzipFile(fileobj=io.BytesIO(pit_gzip)) as stream:
        raw = stream.read(32000001)
    if len(raw) > 32000000:
        raise ValueError('expression_input_pit_expanded_bound')
    pit = _json(raw)
    if (type(packet) is not dict or type(pit) is not dict
            or type(packet.get('pool')) is not list or len(packet['pool']) != 30
            or len(set(packet['pool'])) != 30 or pit.get('packet_sha256') != packet_sha256
            or pit.get('fingerprint') != packet.get('input_source')
            or type(packet.get('input_source')) is not str
            or re.fullmatch(r'[a-f0-9]{64}', packet['input_source']) is None):
        raise ValueError('expression_input_identity')
    lo, hi = packet.get('data_start_ms'), packet.get('data_end_ms')
    if (type(lo) is not int or type(hi) is not int or lo < 0 or hi <= lo
            or lo % 3600000 or hi % 3600000 or (hi - lo) // 3600000 > 200000):
        raise ValueError('expression_input_window_invalid')
    expected_rows = (hi - lo) // 3600000
    pairs = {}
    for symbol in packet['pool']:
        if type(symbol) is not str or not re.fullmatch(r'[A-Z0-9]+USDT', symbol) or len(symbol) <= 4:
            raise ValueError('expression_input_symbol')
        pair = symbol[:-4]+'/USDT:USDT'
        filename = pair.replace('/', '_').replace(':', '_')+'-1h-futures.json'
        pairs[pair] = filename
    if (len(pairs) != 30 or type(pit.get('pairs')) is not dict
            or set(pit['pairs']) != set(pairs) or set(futures_bytes) != set(pairs.values())):
        raise ValueError('expression_input_pool_mismatch')
    pins = packet.get('path_members')
    if type(pins) is not dict:
        raise ValueError('expression_input_price_manifest')
    counts = {}
    for pair, filename in pairs.items():
        data, pin = futures_bytes[filename], pins.get(filename)
        if (type(data) is not bytes or len(data) > 8000000 or type(pin) is not dict
                or len(data) != pin.get('bytes') or _sha(data) != pin.get('sha256')):
            raise ValueError('expression_input_price_pin:' + pair)
        prices, rows = _json(data), pit['pairs'][pair]
        if type(prices) is not list or type(rows) is not list or not rows or len(prices) != len(rows) or len(rows) != expected_rows:
            raise ValueError('expression_input_rows:' + pair)
        prior = None
        for index, (price, row) in enumerate(zip(prices, rows)):
            if (type(row) is not list or len(row) != 8 or type(price) is not list or len(price) != 6
                    or type(row[0]) is not int or row[0] != lo + index * 3600000 or row[:6] != price
                    or any(not _number(x) for x in row[1:])
                    or row[6] < 0 or row[7] < 0 or not float(row[7]).is_integer()
                    or (prior is not None and row[0] - prior != 3600000)):
                raise ValueError('expression_input_bar:' + pair)
            prior = row[0]
        counts[pair] = len(rows)
    body = dict(schema='qf.expression-input-identity.v1', packet_sha256=packet_sha256,
                pit_sha256=pit_sha256, strategy_sha256=strategy_sha256,
                input_fingerprint=packet['input_source'], rows_by_pair=counts,
                pit_provenance='UNVERIFIED', strategy_lineage='UNVERIFIED',
                economic_qualification='NOT_GRANTED')
    encoded = json.dumps(body, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    return dict(identity_sha256=_sha(encoded), **body)
