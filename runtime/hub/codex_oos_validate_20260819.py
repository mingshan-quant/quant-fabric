#!/usr/bin/env python3
import hashlib
import json
from pathlib import Path

import pandas as pd


DATA = Path('/opt/quant-fabric/15_strategy_lab/oos_semivariance_20260819/data/binanceusdm/futures')
OUT = Path('/opt/quant-fabric/04_reports/codex_semivariance_oos_data_validation_20260819.json')
FILES = {
    'futures': DATA / 'BNB_USDT_USDT-1h-futures.feather',
    'mark': DATA / 'BNB_USDT_USDT-1h-mark.feather',
    'funding_rate': DATA / 'BNB_USDT_USDT-1h-funding_rate.feather',
}


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def validate(path, expected_frequency=None):
    frame = pd.read_feather(path)
    if 'date' not in frame:
        raise ValueError(f'missing_date:{path}')
    dates = pd.to_datetime(frame['date'], utc=True)
    delta = dates.sort_values().diff().dropna()
    duplicates = int(dates.duplicated().sum())
    out = {
        'path': str(path),
        'sha256': sha256(path),
        'rows': int(len(frame)),
        'columns': [str(value) for value in frame.columns],
        'timestamp_min': dates.min().isoformat(),
        'timestamp_max': dates.max().isoformat(),
        'duplicate_timestamps': duplicates,
        'monotonic_increasing': bool(dates.is_monotonic_increasing),
        'null_date_rows': int(dates.isna().sum()),
    }
    if expected_frequency:
        expected = pd.Timedelta(expected_frequency)
        out['expected_frequency'] = expected_frequency
        out['unexpected_interval_rows'] = int((delta != expected).sum())
        out['max_interval_seconds'] = float(delta.dt.total_seconds().max() or 0)
    return out


def main():
    results = {
        'schema_version': 'semivariance_oos_data_validation_v1',
        'candidate_id': 'bnb_semivariance_shock_reversal_v1',
        'strategy_sha256': 'c0d8e479a751b1aed81edda560ac37f97ddda4b74fc1da6418ed732fbe643690',
        'contract_sha256': 'bb96b1034aaf7de4cf376e3794bc6760b9d0e280eaed4d00e2f4e0913df213f9',
        'sealed_oos_window': '20260712-20260812',
        'knowledge_cutoff': '20260711',
        'not_before': '20260812',
        'download_timerange': '20250515-20260813',
        'pair': 'BNB/USDT:USDT',
        'exchange': 'binanceusdm',
        'source_method': 'Freqtrade 2026.7 official binanceusdm download-data',
        'files': {},
    }
    results['files']['futures'] = validate(FILES['futures'], '1h')
    results['files']['mark'] = validate(FILES['mark'], '1h')
    results['files']['funding_rate'] = validate(FILES['funding_rate'])
    start = pd.Timestamp('2026-07-12T00:00:00Z')
    end = pd.Timestamp('2026-08-12T00:00:00Z')
    results['oos_slice'] = {}
    for name, path in FILES.items():
        frame = pd.read_feather(path)
        dates = pd.to_datetime(frame['date'], utc=True)
        selected = frame[(dates >= start) & (dates < end)]
        results['oos_slice'][name] = {
            'rows': int(len(selected)),
            'timestamp_min': pd.to_datetime(selected['date'], utc=True).min().isoformat() if len(selected) else None,
            'timestamp_max': pd.to_datetime(selected['date'], utc=True).max().isoformat() if len(selected) else None,
        }
    results['oos_slice']['expected_hourly_rows'] = 744
    results['oos_slice']['hourly_rows_match'] = all(
        results['oos_slice'][name]['rows'] == 744 for name in ('futures', 'mark')
    )
    results['status_ok'] = bool(
        results['files']['futures']['rows']
        and results['files']['mark']['rows']
        and results['files']['funding_rate']['rows']
        and results['files']['futures']['duplicate_timestamps'] == 0
        and results['files']['mark']['duplicate_timestamps'] == 0
        and results['files']['futures']['unexpected_interval_rows'] == 0
        and results['files']['mark']['unexpected_interval_rows'] == 0
        and results['oos_slice']['hourly_rows_match']
    )
    results['validated_at'] = pd.Timestamp.now(tz='UTC').isoformat()
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps(results, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
