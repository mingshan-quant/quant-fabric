"""Required-range qualification of the exact held, full-hash D JSON originals."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from . import contract, native


def _strict(pairs):
    value = {}
    for key,item in pairs:
        contract.need(key not in value, 'INPUT_DUPLICATE_JSON_KEY')
        value[key] = item
    return value


def qualify(boundary):
    """Inputs already held against write/delete; this creates no data or result."""
    boundary._gate()
    spec = native._spec(native.INPUT_SPECS, boundary.leaf, 'input_manifest')
    coverage = spec['coverage']
    contract.need(coverage['timeframe'] == '1h' and
        coverage['timerange'] == '20250601-20260712' and
        type(coverage['warmup_candles']) is int and coverage['warmup_candles'] == 240,
        'MAIN_FIXED_INPUT_RANGE')
    begin,end = [int(datetime.strptime(v,'%Y%m%d').replace(tzinfo=timezone.utc).timestamp()*1000)
                 for v in coverage['timerange'].split('-')]
    warm = begin-coverage['warmup_candles']*3600000
    records = []
    roles = set()
    for handle,item,identity in boundary.inputs:
        boundary._gate()
        # All ancestor and file handles are still held native shareREAD only.
        # Path IO is a second complete read, never a substitute for that custody.
        path = Path(item['path'])
        with path.open('rb') as stream:
            raw = stream.read(item['bytes']+1)
        contract.need(len(raw) == item['bytes'] and
            hashlib.sha256(raw).hexdigest() == item['sha256'] and
            boundary.backend.info(handle) == identity, 'HELD_INPUT_QUALIFICATION_CHANGED')
        rows = json.loads(raw,object_pairs_hook=_strict,
            parse_constant=lambda _:contract.need(False,'INPUT_NONFINITE_JSON'))
        contract.need(type(rows) is list and 0 < len(rows) <= 2*1024*1024,
                      'CLOSED_JSON_CANDLE_ARRAY')
        previous, selected = None, []
        for row in rows:
            contract.need(type(row) is list and len(row) == 6 and
                type(row[0]) is int and row[0] > 0 and
                all(type(v) in (int,float) and math.isfinite(v) for v in row[1:])
                and (previous is None or row[0] > previous), 'REAL_FINITE_SORTED_CANDLE_ROWS')
            previous = row[0]
            if warm-8*3600000 <= row[0] < end:
                selected.append(row[0])
        role = item['role']
        contract.need(role in ('ohlcv','mark','funding') and role not in roles,
                      'THREE_EXACT_REQUIRED_COMPONENTS')
        roles.add(role)
        if role in ('ohlcv','mark'):
            actual = [value for value in selected if warm <= value < end]
            expected_count = (end-warm)//3600000
            contract.need(len(actual) == expected_count and actual[0] == warm and
                actual[-1] == end-3600000 and all(b-a == 3600000
                    for a,b in zip(actual,actual[1:])), 'COMPLETE_REQUIRED_HOURLY_RANGE')
        else:
            contract.need(selected and selected[0] <= warm and selected[-1] >= end-8*3600000
                and all(0 < b-a <= 8*3600000 for a,b in zip(selected,selected[1:])),
                'COMPLETE_REQUIRED_FUNDING_RANGE_NO_ZERO_FILL')
        records.append(dict(role=role,path=item['path'],bytes=len(raw),sha256=item['sha256'],
            actual_rows=len(rows),required_start_ms=warm,exclusive_end_ms=end,
            first_ms=rows[0][0],last_ms=rows[-1][0],native_identity={
                'volume_serial':identity['volume_serial'],'file_id':identity['file_id']}))
    contract.need(roles == {'ohlcv','mark','funding'}, 'REQUIRED_ALL_THREE_DATA_ROLES')
    for handle,item,identity in boundary.inputs:
        contract.need(boundary.backend.info(handle) == identity and
            boundary.backend.file_hash(handle,item['bytes']) == item['sha256'],
            'HELD_RANGE_QUALIFICATION_FINAL_IDENTITY')
    return dict(schema='owned_leaf_held_input_range_qualification_v2',
        pair=boundary.leaf['pair'],timeframe='1h',timerange=coverage['timerange'],
        warmup_candles=240,records=records,missing_values_filled=False,
        historical_report_is_current_native_proof=False)
