#!/usr/bin/env python3
"""Finish only the original independent Acceptor's uncompleted disposition."""
import datetime
import hashlib
import json
import os
import socket
import subprocess
from pathlib import Path


def main():
    base = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration')
    root = Path('/opt/quant-fabric')
    out = base / 'material-acceptor-r4-disposition'
    unit = 'qf-material-disposition-r4-20260928'
    runtime = root / '06_services/hermes/hermes-agent-v0.21.5-f97608f178d1-20260927-staged'
    assert socket.gethostname() == 'cloud-hub-01'
    assert (root / '06_services/hermes/hermes-agent').resolve() == runtime
    capture = base / 'native-capture-r4/native_run.py'
    request = base / 'native-disposition-r4/material-disposition.txt'
    manifest = base / 'frozen-material-r4-manifest.json'
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == '1766565290ee1e9871407de2192f3c0446f2cb1dd6153a5f1dc0a8204d750d64'
    out.mkdir(exist_ok=True)
    assert not (out / 'invocation.json').exists(), 'existing attempt: collect, do not relaunch'
    args = [
        'systemd-run', '--unit=' + unit,
        '--property=CPUQuota=40%', '--property=MemoryMax=768M',
        '--property=RuntimeMaxSec=360', '--property=TimeoutStopSec=20',
        '--property=ProtectSystem=strict', '--property=ProtectHome=yes',
        '--property=ReadWritePaths=' + ' '.join(map(str, [root / '09_configs/hermes', out,
            root / '15_hub_acceptance', root / '14_ledgers',
            root / '04_reports/canonical_delivery_registry_latest.json'])),
        '--property=RuntimeDirectory=' + unit,
        '--property=WorkingDirectory=' + str(runtime),
        '--property=EnvironmentFile=' + str(root / '09_configs/hermes/.env'),
        '--property=StandardOutput=append:' + str(out / 'wrapper.stdout'),
        '--property=StandardError=append:' + str(out / 'wrapper.stderr'),
        '/usr/bin/env', '-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS',
        'HERMES_HOME=' + str(root / '09_configs/hermes'), 'PYTHONDONTWRITEBYTECODE=1',
        'TMPDIR=/run/' + unit, 'SQLITE_TMPDIR=/run/' + unit,
        str(root / '06_services/cloud-hub-api/venv/bin/python'), '-B', str(capture), 'run',
        '--state-dir', str(out / 'capture'), '--task-id', 'CODEX-QUANT-ROOT-ASCENT-20260909',
        '--source-id', 'existing-hermes-material-acceptor', '--run-id', 'material-r4-disposition-20260928',
        '--attempt-id', 'remaining-disposition-bounded-direct-paths', '--authorization-ref', 'owner-g1g2-r71-material-continuation',
        '--timeout', '330', '--grace', '2', '--memory-mib', '4096',
        '--max-bytes', '8388608', '--max-line', '1048576', '--max-events', '10000', '--',
        str(runtime / 'venv/bin/hermes'), 'chat', '-Q', '--format', 'stream-json',
        '--provider', 'deepseek', '--model', 'deepseek-flash', '--reasoning', 'high',
        '--toolsets', 'file,terminal', '--max-turns', '16', '--run-budget', '300',
        '--query-file', str(request),
    ]
    rec = {'at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'unit': unit,
           'args': args, 'request_sha256': hashlib.sha256(request.read_bytes()).hexdigest(),
           'capture_sha256': hashlib.sha256(capture.read_bytes()).hexdigest(),
           'permissions_changed': False, 'scope': 'remaining material acceptance disposition only'}
    with (out / 'invocation.json').open('x') as f:
        json.dump(rec, f, indent=2); f.flush(); os.fsync(f.fileno())
    result = subprocess.run(args, capture_output=True, text=True, timeout=20)
    with (out / 'launch-receipt.json').open('x') as f:
        json.dump({'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr,
                   'meaning': 'submission only, not native success or formal acceptance'}, f, indent=2)
        f.flush(); os.fsync(f.fileno())
    print(json.dumps({'unit': unit, 'submission_rc': result.returncode, 'stderr': result.stderr}))
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
