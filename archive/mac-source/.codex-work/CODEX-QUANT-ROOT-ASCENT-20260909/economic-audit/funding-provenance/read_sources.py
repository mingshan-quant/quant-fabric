"""Read-only acquisition lineage and exact BNB development inputs, no outcomes."""
from pathlib import Path
import base64
import gzip
import hashlib
import json
import socket

import pandas as pd

ROOT = Path('/opt/quant-fabric')
START, END = 1773532800000, 1782864000000


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    refs = {}

    def read(rel, maximum=100_000):
        p = ROOT / rel
        assert p.stat().st_size <= maximum
        raw = p.read_bytes()
        refs[rel] = {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
        return raw

    validation_path = '04_reports/codex_semivariance_oos_data_validation_20260819.json'
    validation = json.loads(read(validation_path))
    projection = {k: validation[k] for k in ('source_method', 'download_timerange', 'validated_at', 'exchange', 'pair')}
    projection['funding_file'] = validation['files']['funding_rate']
    log_path = '05_logs/oos/semivariance_download_20260819.log.gz'
    log_raw = read(log_path)
    with gzip.GzipFile(fileobj=__import__('io').BytesIO(log_raw)) as zipped:
        log = zipped.read(30_001)
    assert len(log) <= 30_000
    prefix = '15_strategy_lab/oos_semivariance_20260819/data/binanceusdm/'
    series = {}
    for kind, directory in [('retained', 'futures'), ('acquired_backup', 'futures_backup_20260831')]:
        rel = prefix + directory + '/BNB_USDT_USDT-1h-funding_rate.feather'
        raw = read(rel)
        if kind == 'retained':
            assert refs[rel]['sha256'] == 'a05c89a4dd96caad6ef3084bf7a8e631750e1102df755fc6e7db8f80aa7649b5'
        else:
            assert refs[rel]['sha256'] == projection['funding_file']['sha256']
        frame = pd.read_feather(__import__('io').BytesIO(raw), columns=['date', 'open', 'high', 'low', 'close', 'volume'])
        dates = pd.to_datetime(frame.date, utc=True)
        frame = frame[(dates >= pd.Timestamp(START, unit='ms', tz='UTC')) & (dates < pd.Timestamp(END, unit='ms', tz='UTC'))]
        assert len(frame) == 324
        series[kind] = {'path': rel, 'rows': [[int(pd.Timestamp(r.date).value // 1000000), *[float(getattr(r, k)) for k in ('open', 'high', 'low', 'close', 'volume')]] for r in frame.itertuples()]}
    publisher_path = '10_scripts/research_artifact_revision_producer.py'
    publisher = read(publisher_path).decode()
    manifest_path = '11_packages/research_artifacts/qf_research_artifact_carry-cashflow-development-20260909-v6-carry_v1.json'
    manifest = json.loads(read(manifest_path))
    print(json.dumps({'schema': 'funding_acquisition_lineage_readonly_v1', 'references': refs,
                      'validation_projection_not_outcomes': projection, 'download_log_text': log.decode(),
                      'download_log_gzip_base64': base64.b64encode(log_raw).decode(),
                      'series': series, 'publisher_source': publisher, 'manifest': manifest,
                      'protected_outcomes_read': False, 'hub_writes': False}, sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
