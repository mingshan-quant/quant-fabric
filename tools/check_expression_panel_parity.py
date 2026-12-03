"""Compare recomputed closed-bar expression decisions with an original fine book.

This reads the receipt and checksummed native OHLCV export. It grants no economic,
SDK, lookahead-analysis, recursive-analysis or deployment qualification. The old
tape is an oracle for this check only; it is never an input to live evaluation.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
from pathlib import Path
import re
import sys

import pandas as pd

HOUR = 3_600_000


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def compare_points(actual, expected, pair_map=None):
    """Compare every original decision, including its explicit terminal close.

    The exact ordered lists are compared so a tie-order drift is observable.
    Extra non-rebalance input rows in actual are harmless. Missing points,
    duplicates and unknown symbols are never silently discarded.
    """
    if not expected:
        raise ValueError('parity_empty_reference')
    mapping = pair_map or {}
    indexed = {}
    for point in actual:
        stamp = point['decision_candle_open_ms']
        if stamp in indexed:
            raise ValueError('parity_duplicate_actual_point')
        indexed[stamp] = point
    mismatches = []
    seen = set()
    for old in expected:
        stamp = old['decision_candle_open_ms']
        if stamp in seen:
            raise ValueError('parity_duplicate_original_point')
        seen.add(stamp)
        got = indexed.get(stamp)
        want = {key: [mapping.get(x, x) for x in old[key]] for key in ('long', 'short')}
        want['executable_open_ms'] = old['executable_open_ms']
        want['rebalance'] = True
        if got is None:
            mismatches.append({'decision_candle_open_ms': stamp, 'reason': 'MISSING_POINT',
                               'expected': want})
            continue
        observed = {key: got[key] for key in ('long', 'short', 'executable_open_ms', 'rebalance')}
        if observed != want:
            mismatches.append({'decision_candle_open_ms': stamp, 'reason': 'DECISION_DIFF',
                               'expected': want, 'actual': observed})
    return {'status': 'PARITY_PASS' if not mismatches else 'PARITY_FAIL',
            'checked_points': len(expected), 'mismatch_count': len(mismatches),
            'mismatches': mismatches}


def _member(bundle, name, pin):
    if Path(name).name != name or not isinstance(pin, dict):
        raise ValueError('parity_member_path')
    path = bundle / 'futures' / name
    if path.is_symlink() or path.resolve().parent != (bundle / 'futures').resolve():
        raise ValueError('parity_member_path')
    raw = path.read_bytes()
    if len(raw) != pin['bytes'] or _digest(raw) != pin['sha256']:
        raise ValueError('parity_member_changed:' + name)
    return json.loads(raw)


def read_bundle(directory):
    """Use original PACKET/RECEIPT and exact OHLCV bytes, not reconstructed prices."""
    bundle = Path(directory).resolve()
    raw_packet = (bundle / 'PACKET.json').read_bytes()
    raw_receipt = (bundle / 'RECEIPT.json').read_bytes()
    packet, receipt = json.loads(raw_packet), json.loads(raw_receipt)
    if _digest(raw_receipt) != packet['coarse_original_receipt']:
        raise ValueError('parity_original_receipt_changed')
    selected = [row for row in receipt['output']['rows'] if row['id'] == packet['question_id']]
    if len(selected) != 1:
        raise ValueError('parity_original_coordinate')
    selected = selected[0]
    if (selected['expr'] != packet['expression'] or selected['rebalance'] != packet['period_hours']
            or receipt['spec']['pool'] != packet['pool']):
        raise ValueError('parity_original_coordinate_changed')
    pool = packet['pool']
    if (not isinstance(pool, list) or pool != sorted(set(pool))
            or not all(re.fullmatch(r'[A-Z0-9]{1,24}USDT', s) for s in pool)):
        raise ValueError('parity_original_pool')
    points = packet['rebalance_points']
    if len(points) < 2 or points[-1]['long'] or points[-1]['short']:
        raise ValueError('parity_original_terminal')
    previous = -1
    for point in points:
        stamp = point['decision_candle_open_ms']
        if (type(stamp) is not int or stamp % HOUR or stamp <= previous
                or point['executable_open_ms'] != stamp + HOUR
                or any(len(point[s]) != len(set(point[s]))
                       or not set(point[s]).issubset(pool) for s in ('long', 'short'))
                or set(point['long']) & set(point['short'])):
            raise ValueError('parity_original_point')
        previous = stamp
    if selected['periods'] != len(points) - 1:
        raise ValueError('parity_original_period_count')
    pair_map = {s: s[:-4] + '/USDT:USDT' for s in pool}
    frames = {}
    # Read every pinned member. Funding/mark bytes remain provenance evidence;
    # a field unavailable to the candidate engine must raise, not be fabricated.
    members = {name: _member(bundle, name, pin) for name, pin in packet['path_members'].items()}
    for symbol, pair in pair_map.items():
        name = symbol[:-4] + '_USDT_USDT-1h-futures.json'
        if name not in members:
            raise ValueError('parity_missing_native_ohlcv:' + symbol)
        frame = pd.DataFrame(members[name], columns=['date', 'open', 'high', 'low', 'close', 'volume'])
        frame['date'] = pd.to_datetime(frame['date'], unit='ms', utc=True)
        frames[pair] = frame
    return packet, receipt, selected, pair_map, frames, {
        'packet_sha256': _digest(raw_packet), 'receipt_sha256': _digest(raw_receipt),
        'verified_member_count': len(members)}


def check_bundle(directory, engine):
    packet, receipt, selected, mapping, frames, provenance = read_bundle(directory)
    expected = packet['rebalance_points']
    spec = engine.PanelSpec(expression=packet['expression'], pairs=tuple(mapping.values()),
        rebalance_hours=packet['period_hours'], quantile=selected['quantile'],
        min_n=receipt['spec']['min_n'], first_execution_ms=expected[0]['executable_open_ms'],
        last_execution_ms=expected[-1]['executable_open_ms'])
    actual = engine.evaluate_panel(spec, frames,
        decision_open_ms=[p['decision_candle_open_ms'] for p in expected])
    result = compare_points(actual, expected, mapping)
    result.update(scope='CLOSED_BAR_SIGNAL_PARITY_ONLY', qualification='NOT_GRANTED',
                  sdk_analysis='NOT_RUN', real_trading='NOT_RUN',
                  question_id=packet['question_id'], expression=packet['expression'],
                  pool_size=len(mapping), **provenance)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path, help='Original export_fine_book directory with PACKET.json')
    parser.add_argument('--source-root', type=Path, default=Path(__file__).resolve().parents[1],
                        help='Candidate checkout containing tools/expression_panel.py')
    parser.add_argument('--output', type=Path, help='Optional report destination; also writes JSON to stdout')
    args = parser.parse_args(argv)
    root = args.source_root.resolve()
    sys.path[:0] = [str(root / 'tools'), str(root)]
    try:
        engine = importlib.import_module('expression_panel')
        result = check_bundle(args.bundle, engine)
        result['candidate_source_sha256'] = {
            name: _digest((root / name).read_bytes()) for name in (
                'tools/expression_panel.py', 'tools/alpha_factory.py', 'tools/vec_panel_screen.py')}
        code = 0 if result['status'] == 'PARITY_PASS' else 1
    except (KeyError, TypeError, ValueError, OSError, ImportError) as error:
        result = {'status': 'PARITY_UNAVAILABLE', 'scope': 'CLOSED_BAR_SIGNAL_PARITY_ONLY',
                  'qualification': 'NOT_GRANTED', 'sdk_analysis': 'NOT_RUN',
                  'reason': type(error).__name__ + ':' + str(error)}
        code = 2
    rendered = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + '\n'
    if args.output:
        args.output.write_text(rendered)
    print(rendered, end='')
    return code


if __name__ == '__main__':
    raise SystemExit(main())
