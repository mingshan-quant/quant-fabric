"""One existing Hermes CLI invocation, no new scheduler or acceptance signer."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import contextlib
import io
import sys

D = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
QUERY = D/'research/HERMES_REVIEW_QUERY_MAIN.txt'
RUNTIME = Path('/opt/quant-fabric/06_services/hermes/hermes-agent')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def existing_native_route():
    os.environ['HERMES_HOME'] = '/opt/quant-fabric/09_configs/hermes'
    sys.path.insert(0, str(RUNTIME.resolve()))
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            from hermes_cli.env_loader import load_hermes_dotenv
            load_hermes_dotenv(project_env=RUNTIME.resolve()/'.env')
            from hermes_cli.runtime_provider import resolve_requested_provider
            provider = resolve_requested_provider()
    except Exception:
        raise RuntimeError('EXISTING_NATIVE_ROUTE_INIT_FAILED') from None
    if not isinstance(provider, str) or not provider.strip() or provider.strip().lower() == 'auto':
        raise RuntimeError('EXISTING_EXPLICIT_PROVIDER_REQUIRED')
    return os.environ.copy(), provider


def main():
    env, provider = existing_native_route()
    identity = sha(QUERY)
    destination = D/'research'/('hermes-component-review-' + identity[:16] + '-native-route-r1')
    destination.mkdir(exist_ok=False)
    args = [str(RUNTIME/'venv/bin/hermes'), 'chat', '--query-file', str(QUERY),
            '--oneshot', '--quiet', '--max-turns', '8', '--run-budget', '240',
            '--provider', provider]
    receipt_args = args[:-1] + ['<existing-native-config-provider>']
    report = destination/'native_stdout.txt'
    start = datetime.now(timezone.utc).isoformat()
    status = 'UNKNOWN'
    with report.open('xb') as output:
        report.chmod(0o600)
        proc = subprocess.Popen(args, stdout=output, stderr=subprocess.DEVNULL,
                                env=env, cwd='/opt/quant-fabric', start_new_session=True)
        (destination/'started.json').write_text(json.dumps({'mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
            'started_at':start, 'pid':proc.pid, 'request_sha256':identity,
            'runtime':str(RUNTIME.resolve()), 'argv':receipt_args, 'scope':'NATIVE_COMPONENT_REVIEW_NOT_ACCEPTANCE'}))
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
        'route':'existing_native_gateway_provider_explicit_cli_argument',
        'supersedes_attempt':'hermes-component-review-' + identity[:16],
        'actual_content_review_required':True}
    path = destination/'execution_receipt.json'
    path.write_text(json.dumps(receipt, indent=2)+'\n')
    print(json.dumps({'status':status, 'receipt':str(path), 'sha256':sha(path)}))


if __name__ == '__main__':
    main()
