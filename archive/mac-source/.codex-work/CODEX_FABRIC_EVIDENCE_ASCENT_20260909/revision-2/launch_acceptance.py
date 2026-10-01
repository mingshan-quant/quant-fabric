import hashlib
import json
from pathlib import Path
import subprocess
from datetime import datetime, timezone

base = Path(__file__).resolve().parent
receipt = base / 'acceptance_handoff_receipt.json'
if receipt.exists():
    raise SystemExit('Existing handoff: inspect, do not duplicate')
source = Path('/opt/quant-fabric/14_ledgers/failure_patterns.jsonl')
records = [json.loads(line) for line in source.open() if '2026-09-09T01:34:46.894782+00:00' in line]
assert len(records) == 1 and records[0]['error'] == 'RuntimeError:dataset_unclosed_or_future_hour'
with (base / 'reference_correction.json').open('x') as stream:
    json.dump({'correction_of': str(base / 'builder_delivery.json'),
               'correction_of_sha256': hashlib.sha256((base / 'builder_delivery.json').read_bytes()).hexdigest(),
               'kind': 'APPEND_ONLY_PATH_REFERENCE_CORRECTION', 'correct_ledger_path': str(source),
               'raw_event': records[0], 'runtime_or_frozen_bytes_changed': False}, stream, indent=2)
log = Path('/opt/quant-fabric/05_logs/hermes/ascent_acceptance_r2_20260909.log')
with log.open('xb') as stream:
    process = subprocess.Popen(['flock', '-n', str(base / 'acceptance_process.lock'), 'bash', str(base / 'run_acceptance.sh')],
                stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                close_fds=True, start_new_session=True)
record = {'sent_at': datetime.now(timezone.utc).isoformat(), 'pid': process.pid,
          'receiver': 'cloud-hub-01 / Hermes independent official CLI',
          'script_sha256': hashlib.sha256((base / 'run_acceptance.sh').read_bytes()).hexdigest(),
          'prompt_sha256': hashlib.sha256((base / 'hermes_acceptance_prompt.md').read_bytes()).hexdigest(),
          'manifest_sha256': hashlib.sha256((base / 'frozen_delivery_manifest.json').read_bytes()).hexdigest(),
          'status': 'PROCESS_DISPATCHED_NOT_YET_ACCEPTED', 'log': str(log)}
with receipt.open('x') as out:
    json.dump(record, out, indent=2)
print(json.dumps(record))
