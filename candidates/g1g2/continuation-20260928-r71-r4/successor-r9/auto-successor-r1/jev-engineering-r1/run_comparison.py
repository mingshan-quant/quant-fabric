"""One bounded request on the existing shared paid ledger; no retry."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ORIGINAL = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/jev-adoption-20260929/runtime-v1')
CLIENT = ORIGINAL / 'jev_transport.py'
STATE = ORIGINAL / 'paid-state-v1'
KEY = Path('/opt/quant-fabric/09_configs/typesafe/api.key')
PIN = '7686fb939597b2f981e1cd39a04317268ac929b45b262bd400713cb66c7f4dc2'

def digest(path):
    if path.stat().st_size > 1048576:
        raise ValueError('bounded_input')
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    result_file = HERE / 'actual-result.json'
    if result_file.exists():
        print(json.dumps({'status':'EXISTING_RESULT_NOT_NEW_CALL', 'sha256':digest(result_file)}))
        return
    if digest(CLIENT) != PIN or KEY.stat().st_mode & 0o077:
        raise ValueError('original_client_or_credential_identity')
    ledger_before = digest(STATE / 'ledger.jsonl')
    start = time.monotonic()
    at = datetime.now(timezone.utc).isoformat()
    command = [sys.executable, '-B', str(CLIENT), '--request', str(HERE/'request.json'),
        '--state-dir', str(STATE), '--key-file', str(KEY), '--budget-usd', '0.10']
    result = subprocess.run(command, capture_output=True, timeout=55)
    receipt = json.loads(result.stdout)
    record = {'at_utc':at,'ended_at_utc':datetime.now(timezone.utc).isoformat(),
        'latency_ms':round((time.monotonic()-start)*1000,3), 'exit_code':result.returncode,
        'transport_receipt':receipt,'request_sha256':digest(HERE/'request.json'),
        'spec_sha256':digest(HERE/'comparison-spec.json'),'client_sha256':PIN,
        'ledger_before':ledger_before,'ledger_after':digest(STATE/'ledger.jsonl'),
        'new_budget_or_credential':False,'paid_retry':False,'acceptance':False}
    if receipt.get('status') in ('success', 'cached'):
        filename = receipt['response_file']
        if Path(filename).name != filename:
            raise ValueError('response_path_scope')
        cache = json.loads((STATE / filename).read_bytes())
        record['answer_cache'] = cache
    with result_file.open('x') as stream:
        json.dump(record,stream,ensure_ascii=False,sort_keys=True,indent=2)
    print(json.dumps({'record':str(result_file),'sha256':digest(result_file),
        'exit_code':result.returncode,'status':receipt.get('status'),'latency_ms':record['latency_ms']}))

if __name__ == '__main__':
    main()
