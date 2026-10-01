import hashlib
import json
from pathlib import Path
import subprocess
from datetime import datetime, timezone

base = Path('/opt/quant-fabric/04_reports/CODEX_FABRIC_EVIDENCE_ASCENT_20260909')
receipt = base / 'acceptance_handoff_receipt.json'
if receipt.exists():
    raise SystemExit('Existing handoff receipt: inspect it; do not duplicate the Actor')
log = Path('/opt/quant-fabric/05_logs/hermes/ascent_acceptance_20260909.log')
with log.open('xb') as stream:
    process = subprocess.Popen(['flock', '-n', str(base / 'acceptance_process.lock'),
                                'bash', str(base / 'run_hermes_acceptance.sh')],
                               stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                               start_new_session=True, close_fds=True)
record = {'sent_at': datetime.now(timezone.utc).isoformat(), 'pid': process.pid,
          'receiver': 'cloud-hub-01 / Hermes official installed CLI',
          'prompt_sha256': hashlib.sha256((base / 'hermes_acceptance_prompt.md').read_bytes()).hexdigest(),
          'manifest_sha256': hashlib.sha256((base / 'frozen_delivery_manifest.json').read_bytes()).hexdigest(),
          'status': 'PROCESS_DISPATCHED_NOT_YET_ACCEPTED', 'stdout_log': str(log),
          'result': str(base / 'hermes_independent_acceptance.json')}
with receipt.open('x') as out:
    json.dump(record, out, indent=2)
print(json.dumps(record))
