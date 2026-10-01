#!/usr/bin/env python3
"""Bounded original Hermes intake; original native approval policy is unchanged."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--manifest-sha256', required=True)
    args = p.parse_args()
    root = Path('/opt/quant-fabric')
    base = root / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
    out = base / 'governance-acceptor-r4'
    manifest = base / 'frozen-governance-r4-manifest.json'
    runtime = root / '06_services/hermes/hermes-agent-v0.21.5-f97608f178d1-20260927-staged'
    assert socket.gethostname() == 'cloud-hub-01'
    assert (root / '06_services/hermes/hermes-agent').resolve() == runtime
    assert sha(manifest) == args.manifest_sha256
    capture = base / 'native-capture-r4/native_run.py'
    assert sha(capture) == '7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975'
    out.mkdir(exist_ok=True)
    request = out / 'request.txt'
    template = Path(__file__).with_name('governance-review-and-receiving.txt')
    content = template.read_text().replace('{{MANIFEST}}', str(manifest)).replace(
        '{{MANIFEST_SHA256}}', args.manifest_sha256).replace('{{OUTPUT}}', str(out))
    with request.open('x') as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    unit = 'qf-governance-review-r4-20260928'
    # Atomic existing-registry replacement needs its parent directory. This does
    # not alter the Hermes approval policy or expose credentials to another actor.
    writable = [root / '09_configs', out, root / '15_hub_acceptance',
                root / '14_ledgers', root / '11_packages/research_supply',
                root / '04_reports/canonical_delivery_registry_latest.json']
    command = ['systemd-run', '--unit=' + unit,
        '--property=CPUQuota=40%', '--property=MemoryMax=768M',
        '--property=RuntimeMaxSec=480', '--property=TimeoutStopSec=20',
        '--property=ProtectSystem=strict', '--property=ProtectHome=yes',
        '--property=ReadWritePaths=' + ' '.join(map(str, writable)),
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
        '--source-id', 'existing-hermes-governance-acceptor', '--run-id', 'governance-r4-20260928',
        '--attempt-id', 'affected-scope-and-original-decision',
        '--authorization-ref', 'owner-g1g2-r71-governance-continuation',
        '--timeout', '450', '--grace', '2', '--memory-mib', '4096',
        '--max-bytes', '8388608', '--max-line', '1048576', '--max-events', '10000', '--',
        str(runtime / 'venv/bin/hermes'), 'chat', '-Q', '--format', 'stream-json',
        '--provider', 'deepseek', '--model', 'deepseek-flash', '--reasoning', 'high',
        '--toolsets', 'file,terminal', '--max-turns', '24', '--run-budget', '420',
        '--query-file', str(request)]
    record = {'at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'unit': unit, 'args': command, 'request_sha256': sha(request),
        'template_sha256': sha(template), 'manifest_sha256': args.manifest_sha256,
        'native_approval_policy_changed': False, 'new_resource_decision': False}
    with (out / 'invocation.json').open('x') as f:
        json.dump(record, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    result = subprocess.run(command, capture_output=True, text=True, timeout=20)
    receipt = {'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr,
               'meaning': 'submission only, not acceptance or registration'}
    with (out / 'launch-receipt.json').open('x') as f:
        json.dump(receipt, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    print(json.dumps(receipt))
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
