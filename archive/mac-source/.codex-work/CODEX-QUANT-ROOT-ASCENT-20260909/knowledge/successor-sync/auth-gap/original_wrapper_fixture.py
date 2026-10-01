"""One existing Hermes CLI invocation, no new scheduler or acceptance signer."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time

D = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
QUERY = D/'research/HERMES_REVIEW_QUERY_MAIN.txt'
RUNTIME = Path('/opt/quant-fabric/06_services/hermes/hermes-agent')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    identity = sha(QUERY)
    destination = D/'research'/('hermes-component-review-' + identity[:16])
    destination.mkdir(exist_ok=False)
    env = os.environ.copy()
    env['HERMES_HOME'] = '/opt/quant-fabric/09_configs/hermes'
    args = [str(RUNTIME/'venv/bin/hermes'), 'chat', '--query-file', str(QUERY),
            '--oneshot', '--quiet', '--max-turns', '8', '--run-budget', '240']
    report = destination/'native_stdout.txt'
    start = datetime.now(timezone.utc).isoformat()
    status = 'UNKNOWN'
    with report.open('xb') as output:
        report.chmod(0o600)
        proc = subprocess.Popen(args, stdout=output, stderr=subprocess.DEVNULL,
                                env=env, cwd='/opt/quant-fabric', start_new_session=True)
        (destination/'started.json').write_text(json.dumps({'mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
            'started_at':start, 'pid':proc.pid, 'request_sha256':identity,
            'runtime':str(RUNTIME.resolve()), 'argv':args, 'scope':'NATIVE_COMPONENT_REVIEW_NOT_ACCEPTANCE'}))
        deadline = time.monotonic() + 270
        while proc.poll() is None and time.monotonic() < deadline and report.stat().st_size < 2*1024*1024:
            time.sleep(2)
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=5)
            status = 'TIME_OR_OUTPUT_BOUND_REACHED'
        else:
            status = 'NATIVE_CLI_RETURNED' if proc.returncode == 0 else 'NATIVE_CLI_FAILED'
    receipt = {'mission':'CODEX-QUANT-ROOT-ASCENT-20260909', 'status':status,
        'started_at':start, 'finished_at':datetime.now(timezone.utc).isoformat(),
        'returncode':proc.returncode, 'request_sha256':identity,
        'response_path':str(report), 'response_sha256':sha(report),
        'response_bytes':report.stat().st_size, 'canonical_acceptance':False,
        'actual_content_review_required':True}
    path = destination/'execution_receipt.json'
    path.write_text(json.dumps(receipt, indent=2)+'\n')
    print(json.dumps({'status':status, 'receipt':str(path), 'sha256':sha(path)}))


if __name__ == '__main__':
    main()
