"""One durable invocation of the existing Acceptor, never an acceptance signer."""
import hashlib
import json
from pathlib import Path
import subprocess
from datetime import datetime, timezone

base = Path(__file__).resolve().parent
receipt = base / 'acceptance_handoff_receipt.json'
if receipt.exists():
    raise SystemExit('Existing handoff: inspect it, do not duplicate')
log = Path('/opt/quant-fabric/05_logs/hermes/ascent_acceptance_r3_20260909.log')
with log.open('xb') as stream:
    process = subprocess.Popen(['flock', '-n', str(base / 'acceptance_process.lock'),
                                'bash', str(base / 'run_acceptance.sh')],
                               stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                               close_fds=True, start_new_session=True)
record = {'sent_at': datetime.now(timezone.utc).isoformat(), 'pid': process.pid,
          'receiver': 'cloud-hub-01 / Hermes independent official CLI',
          'script_sha256': hashlib.sha256((base / 'run_acceptance.sh').read_bytes()).hexdigest(),
          'prompt_sha256': hashlib.sha256((base / 'hermes_acceptance_prompt.md').read_bytes()).hexdigest(),
          'manifest_sha256': hashlib.sha256((base / 'frozen_delivery_manifest.json').read_bytes()).hexdigest(),
          'status': 'PROCESS_DISPATCHED_NOT_ACCEPTED', 'log': str(log)}
with receipt.open('x') as stream:
    json.dump(record, stream, indent=2)
print(json.dumps(record))
