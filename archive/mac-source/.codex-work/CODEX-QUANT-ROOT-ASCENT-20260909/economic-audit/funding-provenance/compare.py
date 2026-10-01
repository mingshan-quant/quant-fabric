"""Archive provenance comparison only. No strategy, signals, or economics imported."""
import ast
import base64
import csv
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import sys
from typing import Any
import zipfile

START, END = 1773532800000, 1782864000000
RESEARCH_START = 1775001600000
STEP = 28800000
MONTHS = ('2026-03', '2026-04', '2026-05', '2026-06')
BASE = 'https://data.binance.vision/data/futures/um/monthly/fundingRate/BNBUSDT/'
HEADERS = ['calc_time', 'funding_interval_hours', 'last_funding_rate']


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def publisher_helpers(lineage):
    source = lineage['publisher_source']
    expected = lineage['references']['10_scripts/research_artifact_revision_producer.py']['sha256']
    assert sha(source.encode()) == expected
    tree = ast.parse(source)
    selected = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ('parse_ms', 'align_rows', 'validate_rows')]
    assert len(selected) == 3
    namespace = {'Any': Any}
    exec(compile(ast.Module(body=selected, type_ignores=[]), '<existing-publisher-pure-helpers>', 'exec'), namespace)
    return namespace


def parse_archive(entry):
    month = entry['month']
    assert month in MONTHS and entry['status'] == 'PASS' and entry['http_status'] == 200
    name = 'BNBUSDT-fundingRate-' + month + '.zip'
    assert entry['filename'] == name and entry['url'] == BASE + name
    raw = base64.b64decode(entry['zip_base64'], validate=True)
    assert 0 < len(raw) == entry['bytes'] <= 65536 and sha(raw) == entry['sha256']
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos = z.infolist()
        assert len(infos) == 1
        info = infos[0]
        assert info.filename == name[:-4] + '.csv' and not info.flag_bits & 1
        assert 0 < info.file_size <= 131072
        body = z.read(info)
        assert sha(body) == entry['csv']['sha256']
    csv_reader = csv.DictReader(io.StringIO(body.decode('utf-8-sig')))
    assert csv_reader.fieldnames == HEADERS
    rows = []
    for index, row in enumerate(csv_reader, 2):
        assert set(row) == set(HEADERS) and None not in row.values()
        timestamp = int(row['calc_time'])
        assert len(row['calc_time']) == 13
        assert datetime.fromtimestamp(timestamp / 1000, timezone.utc).strftime('%Y-%m') == month
        assert row['funding_interval_hours'] == '8'
        rate = Decimal(row['last_funding_rate'])
        assert rate.is_finite()
        rows.append({'raw_timestamp_ms': timestamp, 'rate': str(rate),
                     'raw_rate_literal': row['last_funding_rate'], 'csv_line': index,
                     'archive_sha256': entry['sha256'], 'month': month})
    assert len(rows) <= 100
    timestamps = [r['raw_timestamp_ms'] for r in rows]
    assert timestamps == sorted(set(timestamps)), 'raw_duplicate_or_unordered'
    return rows


def compare(fetch, lineage, previous):
    assert fetch['complete'] and [a['month'] for a in fetch['archives']] == list(MONTHS)
    assert fetch['rest_requests'] == 0 and len(fetch['archives']) == 4
    manifest = lineage['manifest']
    assert manifest == previous['manifest']
    component = next(c for c in manifest['components'] if c['component'] == 'funding')
    assert component['expected_cadence_ms'] == STEP and component['timestamp_tolerance_ms'] == 1000
    helpers = publisher_helpers(lineage)
    all_records = [row for entry in fetch['archives'] for row in parse_archive(entry)]
    assert len(all_records) == 366
    selected = [r for r in all_records if START <= r['raw_timestamp_ms'] < END]
    raw_rows = [[r['raw_timestamp_ms'], Decimal(r['rate']), 0, 0, 0, 0] for r in selected]
    aligned = helpers['align_rows'](raw_rows, component, START, END)
    quality = helpers['validate_rows'](aligned, component, START, END)
    assert quality['passed'] and len(aligned) == 324, quality
    expected = list(range(START, END, STEP))
    assert [r[0] for r in aligned] == expected
    for kind in ('retained', 'acquired_backup'):
        assert [r[0] for r in lineage['series'][kind]['rows']] == expected
    old = {r[0]: Decimal(str(r[1])) for r in previous['rows']['funding']}
    retained = {r[0]: Decimal(str(r[1])) for r in lineage['series']['retained']['rows']}
    backup = {r[0]: Decimal(str(r[1])) for r in lineage['series']['acquired_backup']['rows']}
    comparisons = []
    for raw, aligned_row in zip(selected, aligned):
        t, value = aligned_row[:2]
        comparisons.append({**raw, 'timestamp_ms': t,
                            'timestamp_offset_ms': raw['raw_timestamp_ms'] - t,
                            'in_research_window': t >= RESEARCH_START,
                            'bundle_rate': str(old[t]), 'retained_rate': str(retained[t]),
                            'acquired_backup_rate': str(backup[t]),
                            'all_equal': old[t] == retained[t] == backup[t] == value,
                            'official_explicit_zero': value == 0})
    mismatches = [r for r in comparisons if not r['all_equal']]
    buckets = []
    for month in MONTHS:
        scoped = [r for r in comparisons if r['month'] == month]
        buckets.append({'month': month, 'official_month_rows': sum(r['month'] == month for r in all_records),
                        'scoped_rows': len(scoped), 'explicit_zeros': sum(r['official_explicit_zero'] for r in scoped),
                        'equal_rows': sum(r['all_equal'] for r in scoped)})
    return {'schema': 'official_funding_provenance_comparison_v1',
            'classification': 'OFFICIAL_EXPLICIT_ZERO_RECORDS_MATCH_FROZEN_INPUTS' if not mismatches else 'SOURCE_DATA_MISMATCH_REQUIRES_CANDIDATE',
            'scope': 'DEVELOPMENT_INPUT_DATA_NOT_ECONOMIC_ACCEPTANCE',
            'source_window': '2026-03-15T00:00:00Z/2026-07-01T00:00:00Z',
            'research_window': '20260401-20260701',
            'requests': 4, 'rest_requests': 0, 'zip_bytes': sum(a['bytes'] for a in fetch['archives']),
            'official_month_rows': len(all_records), 'scoped_rows': len(comparisons),
            'excluded_before_source_start': len(all_records) - len(comparisons),
            'explicit_zeros': sum(r['official_explicit_zero'] for r in comparisons),
            'research_rows': sum(r['in_research_window'] for r in comparisons),
            'research_explicit_zeros': sum(r['in_research_window'] and r['official_explicit_zero'] for r in comparisons),
            'mismatch_count': len(mismatches), 'mismatches': mismatches,
            'timestamp_jitter_rows': sum(r['timestamp_offset_ms'] != 0 for r in comparisons),
            'maximum_abs_timestamp_jitter_ms': max(abs(r['timestamp_offset_ms']) for r in comparisons),
            'alignment': 'existing_source_publisher_align_rows_with_frozen_1000ms_tolerance',
            'publisher_sha256': lineage['references']['10_scripts/research_artifact_revision_producer.py']['sha256'],
            'quality': quality, 'months': buckets, 'comparisons': comparisons,
            'strategy_run': False, 'strategy_or_cost_change': False,
            'candidate_required': bool(mismatches), 'published': False, 'canonical': False,
            'checksum_sidecars_requested': False,
            'integrity_scope': 'TLS validated exact official host, full Content-Length, local SHA256, ZIP CRC; not Binance CHECKSUM sidecar validation',
            'provenance_limit': 'Historical HTTP bodies from original Freqtrade acquisition were not retained in inspected references; current official archives corroborate all scoped rates.'}


def main():
    here = Path(__file__).resolve().parent
    fetch = json.loads((here / 'fetch-receipt.json').read_text())
    lineage = json.loads((here / 'source-lineage.json').read_text())
    previous = json.loads((here.parent / 'zero-signal/inputs.json').read_text())
    result = compare(fetch, lineage, previous)
    for entry in fetch['archives']:
        path = here / entry['filename']
        raw = base64.b64decode(entry['zip_base64'], validate=True)
        if path.exists():
            assert path.read_bytes() == raw
        else:
            with path.open('xb') as stream:
                stream.write(raw)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
