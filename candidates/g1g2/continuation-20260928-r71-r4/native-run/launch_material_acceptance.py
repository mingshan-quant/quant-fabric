#!/usr/bin/env python3
"""Start one scoped native Acceptor; never infer acceptance from outer exit."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
OUT = BASE / 'material-acceptor-r4'
RUNTIME = ROOT / '06_services/hermes/hermes-agent-v0.21.5-f97608f178d1-20260927-staged'
UNIT = 'qf-material-acceptance-r4-20260928'


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    assert (ROOT / '06_services/hermes/hermes-agent').resolve() == RUNTIME
    capture = BASE / 'native-capture-r4/native_run.py'
    request = BASE / 'material-acceptance-r4/request.txt'
    manifest = BASE / 'frozen-material-r4-manifest.json'
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == '1766565290ee1e9871407de2192f3c0446f2cb1dd6153a5f1dc0a8204d750d64'
    assert OUT.is_dir() and not (OUT / 'invocation.json').exists(), 'existing attempt: collect, do not relaunch'
    assert capture.is_file() and request.is_file()
    args = [
        'systemd-run', '--unit=' + UNIT,
        '--property=CPUQuota=40%', '--property=MemoryMax=768M',
        '--property=RuntimeMaxSec=300', '--property=TimeoutStopSec=20',
        '--property=ProtectSystem=strict', '--property=ProtectHome=yes',
        '--property=ReadWritePaths=' + ' '.join(map(str, [ROOT / '09_configs/hermes', OUT,
            ROOT / '15_hub_acceptance', ROOT / '14_ledgers',
            ROOT / '04_reports/canonical_delivery_registry_latest.json'])),
        '--property=RuntimeDirectory=' + UNIT,
        '--property=WorkingDirectory=' + str(RUNTIME),
        '--property=EnvironmentFile=' + str(ROOT / '09_configs/hermes/.env'),
        '--property=StandardOutput=append:' + str(OUT / 'wrapper.stdout'),
        '--property=StandardError=append:' + str(OUT / 'wrapper.stderr'),
        '/usr/bin/env', '-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS',
        'HERMES_HOME=' + str(ROOT / '09_configs/hermes'),
        'PYTHONDONTWRITEBYTECODE=1', 'TMPDIR=/run/' + UNIT, 'SQLITE_TMPDIR=/run/' + UNIT,
        str(ROOT / '06_services/cloud-hub-api/venv/bin/python'), '-B', str(capture), 'run',
        '--state-dir', str(OUT / 'capture'), '--task-id', 'CODEX-QUANT-ROOT-ASCENT-20260909',
        '--source-id', 'existing-hermes-material-acceptor', '--run-id', 'material-r4-20260928',
        '--attempt-id', 'initial-scoped-native-run', '--authorization-ref', 'owner-g1g2-r71-material-continuation',
        '--timeout', '270', '--grace', '2', '--memory-mib', '4096',
        '--max-bytes', '8388608', '--max-line', '1048576', '--max-events', '10000', '--',
        str(RUNTIME / 'venv/bin/hermes'), 'chat', '-Q', '--format', 'stream-json',
        '--provider', 'deepseek', '--model', 'deepseek-flash', '--reasoning', 'high',
        '--toolsets', 'file,terminal', '--max-turns', '10', '--run-budget', '240',
        '--query-file', str(request),
    ]
    rec = {'at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'unit': UNIT,
           'args': args, 'request_sha256': hashlib.sha256(request.read_bytes()).hexdigest(),
           'capture_sha256': hashlib.sha256(capture.read_bytes()).hexdigest(),
           'permissions_changed': False, 'native_file_size_limit': 'inherited',
           'virtual_address_limit_mib': 4096, 'cgroup_memory_max_mib': 768,
           'scope': 'material-only independent acceptance; not allocation or economic evidence'}
    with (OUT / 'invocation.json').open('x') as f:
        json.dump(rec, f, indent=2); f.flush(); os.fsync(f.fileno())
    result = subprocess.run(args, capture_output=True, text=True, timeout=20)
    with (OUT / 'launch-receipt.json').open('x') as f:
        json.dump({'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr,
                   'meaning': 'unit submission only, not native completion or acceptance'}, f, indent=2)
        f.flush(); os.fsync(f.fileno())
    print(json.dumps({'unit': UNIT, 'submission_rc': result.returncode, 'stderr': result.stderr}))
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
