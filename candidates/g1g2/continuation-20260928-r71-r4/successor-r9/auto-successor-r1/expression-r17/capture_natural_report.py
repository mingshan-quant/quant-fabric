"""Read one existing report and its original transport custody; never send."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
FOLDER = ROOT / '04_reports/operating_daily/qf-daily-20261001-bj0600'

def read(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2097152:
        raise ValueError('bounded_physical_report')
    data = path.read_bytes()
    return data, dict(path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))

current_raw, current_ref = read(FOLDER / 'current.json')
current = json.loads(current_raw)
refs = [current_ref]
for key in ('json', 'md'):
    data, ref = read(FOLDER / current[key]['path'])
    if ref['sha256'] != current[key]['sha256']:
        raise ValueError('current_report_identity')
    refs.append(ref)
delivery_path = FOLDER / 'delivery.json'
delivery = None
if delivery_path.exists():
    data, ref = read(delivery_path)
    refs.append(ref)
    delivery = json.loads(data)
    for name in ('delivery_message.md', 'provider_receipt.json'):
        path = FOLDER / name
        if path.exists():
            _, ref = read(path)
            refs.append(ref)
record = dict(schema_version='natural_report_original_custody_readback_v1',
              at=datetime.now(timezone.utc).isoformat(), report_id=current['report_id'],
              report_source_identity=current['source_identity'], references=refs,
              natural_delivery_status=delivery.get('status') if delivery else 'NO_DELIVERY_RECORD',
              delivery=delivery, manually_sent=False, report_or_delivery_modified=False)
out = HERE / 'report-natural-readback'
out.mkdir(exist_ok=True)
path = out / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
with path.open('x') as stream:
    json.dump(record, stream, ensure_ascii=False, indent=2)
    stream.write('\n')
print(json.dumps(dict(receipt=str(path), sha256=read(path)[1]['sha256'],
                     natural_delivery_status=record['natural_delivery_status']), ensure_ascii=False))
