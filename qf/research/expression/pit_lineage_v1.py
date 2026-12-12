"""Read-only cross-section archive lineage checks; never schedules or qualifies."""
import csv
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import io
import json
import re
from pathlib import Path
import zipfile

from producer import expression_inputs_v1 as Inputs, pit_history as P


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _read_manifest(path):
    path = Path(path)
    if not path.is_absolute() or path.is_symlink() or path.resolve() != path or not path.is_file():
        raise ValueError('expression_pit_manifest_path')
    raw = path.read_bytes()
    if not 0 < len(raw) <= 32000000:
        raise ValueError('expression_pit_manifest_bound')
    return raw


def _archive_bars(state, symbol, pair, lo, hi, archive_hashes):
    tasks = [t for t in state['tasks'].values() if t.get('symbol') == symbol
             and t.get('kind') == 'klines' and t.get('start_ms', hi) < hi
             and t.get('end_ms', lo) > lo and t.get('state') == 'ACQUIRED']
    if not tasks:
        raise ValueError('expression_pit_archive_missing:' + pair)
    observed = {}
    original_quotes = {}
    for task in tasks:
        pin = task['originals']['archive']
        archive_bytes = P.pinned(pin)
        archive_hashes.add(pin['sha256'])
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            members = archive.namelist()
            if len(members) != 1:
                raise ValueError('expression_pit_archive_members:' + pair)
            body = archive.read(members[0]).decode('utf-8-sig')
        for col in csv.reader(io.StringIO(body)):
            if not col or col[0] == 'open_time':
                continue
            stamp = int(col[0])
            if not (task['start_ms'] <= stamp < task['end_ms'] and lo <= stamp < hi):
                continue
            try:
                high, low, quote, count = [Decimal(col[i]) for i in (2, 3, 7, 8)]
                valid = (all(x.is_finite() and x >= 0 for x in (high, low, quote, count))
                         and high > 0 and low > 0 and low <= high
                         and count == count.to_integral_value() and not (count == 0 and quote > 0))
                record = [stamp, *[float(v) for v in col[1:6]], float(quote), float(count)]
            except (InvalidOperation, IndexError, ValueError, OverflowError) as error:
                raise ValueError('expression_pit_archive_bar:' + pair) from error
            if (not valid or (stamp in observed and observed[stamp] != record)
                    or (stamp in original_quotes and original_quotes[stamp] != quote)):
                raise ValueError('expression_pit_archive_conflict:' + pair)
            observed[stamp] = record
            original_quotes[stamp] = quote
    return observed, original_quotes


def project_activity(manifest_path, packet_bytes):
    """Build an activity tape directly from pinned exchange archives for one packet."""
    packet = Inputs._json(packet_bytes)
    lo, hi = packet['data_start_ms'], packet['data_end_ms']
    pool = packet['pool']
    if (type(lo) is not int or type(hi) is not int or lo < 0 or hi <= lo
            or lo % 3600000 or hi % 3600000 or (hi-lo)//3600000 > 200000
            or type(pool) is not list or len(pool) != 30 or any(type(s) is not str for s in pool)
            or len(set(pool)) != 30):
        raise ValueError('expression_pit_packet_scope')
    state = Inputs._json(_read_manifest(manifest_path))
    if type(state) is not dict or type(state.get('tasks')) is not dict:
        raise ValueError('expression_pit_tasks_missing')
    pairs = {}
    for symbol in pool:
        if not re.fullmatch(r'[A-Z0-9]+USDT', symbol):
            raise ValueError('expression_pit_symbol')
        pair = symbol[:-4]+'/USDT:USDT'
        observed, _ = _archive_bars(state, symbol, pair, lo, hi, set())
        if sorted(observed) != list(range(lo, hi, 3600000)):
            raise ValueError('expression_pit_archive_gap:' + pair)
        pairs[pair] = [observed[t] for t in sorted(observed)]
    payload = dict(pairs=pairs, fingerprint=packet['input_source'], packet_sha256=_sha(packet_bytes))
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    if len(raw) > 32000000:
        raise ValueError('expression_input_pit_expanded_bound')
    return gzip.compress(raw, mtime=0)


def validate(manifest_path, packet_bytes, futures_bytes, pit_gzip, strategy_bytes, *,
             manifest_sha256, packet_sha256, pit_sha256, strategy_sha256):
    base = Inputs.validate(packet_bytes, futures_bytes, pit_gzip, strategy_bytes,
        packet_sha256=packet_sha256, pit_sha256=pit_sha256, strategy_sha256=strategy_sha256)
    before = _read_manifest(manifest_path)
    if _sha(before) != manifest_sha256:
        raise ValueError('expression_pit_manifest_changed')
    state = Inputs._json(before)
    packet = Inputs._json(packet_bytes)
    with gzip.GzipFile(fileobj=io.BytesIO(pit_gzip)) as stream:
        pit = Inputs._json(stream.read(32000001))
    if type(state) is not dict or type(state.get('tasks')) is not dict:
        raise ValueError('expression_pit_tasks_missing')
    lo, hi = packet.get('data_start_ms'), packet.get('data_end_ms')
    if type(lo) is not int or type(hi) is not int or lo >= hi:
        raise ValueError('expression_pit_window')
    checked, quote_rounding_rows, archive_hashes = 0, 0, set()
    for symbol in packet['pool']:
        pair = symbol[:-4]+'/USDT:USDT'
        rows = pit['pairs'][pair]
        expected = {row[0]: row for row in rows}
        if len(expected) != len(rows) or any(not lo <= t < hi for t in expected):
            raise ValueError('expression_pit_export_window:' + pair)
        observed, original_quotes = _archive_bars(state, symbol, pair, lo, hi, archive_hashes)
        if observed != expected:
            raise ValueError('expression_pit_export_mismatch:' + pair)
        quote_rounding_rows += sum(original_quotes[t] != Decimal(str(expected[t][6])) for t in expected)
        checked += len(rows)
    if _sha(_read_manifest(manifest_path)) != manifest_sha256:
        raise ValueError('expression_pit_manifest_changed_during_read')
    body = dict(schema='qf.expression-pit-lineage.v1', input_identity_sha256=base['identity_sha256'],
                manifest_sha256=manifest_sha256, archive_sha256=sorted(archive_hashes),
                checked_rows=checked, archive_row_binding='VERIFIED_FLOAT64_PROJECTION',
                quote_decimal_rounding_rows=quote_rounding_rows,
                manifest_input_fingerprint='UNVERIFIED', strategy_lineage='UNVERIFIED',
                economic_qualification='NOT_GRANTED')
    return dict(lineage_sha256=_sha(json.dumps(body,sort_keys=True,separators=(',',':')).encode()), **body)


def bind_variant(original, variant, *, original_sha256, suffix_sha256, variant_sha256):
    """Bind exact source prefix and exact appended bytes; do not infer semantic equivalence."""
    if (type(original) is not bytes or type(variant) is not bytes or not original
            or _sha(original) != original_sha256 or _sha(variant) != variant_sha256
            or not variant.startswith(original) or len(variant) <= len(original)
            or _sha(variant[len(original):]) != suffix_sha256):
        raise ValueError('expression_variant_source_changed')
    return dict(original_sha256=original_sha256, variant_sha256=variant_sha256,
                suffix_sha256=suffix_sha256, semantic_equivalence='UNVERIFIED',
                economic_qualification='NOT_GRANTED')
