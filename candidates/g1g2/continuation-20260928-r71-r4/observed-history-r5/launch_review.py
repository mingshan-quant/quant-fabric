"""Submit only the new history-consumption delta through the existing acceptor."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--manifest-sha256', required=True)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    hub = here.parent
    manifest = here / 'frozen-manifest.json'
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == args.manifest_sha256
    prior = json.loads((hub / 'governance-acceptor-r4/invocation.json').read_bytes())
    out = here / 'acceptor'
    out.mkdir(exist_ok=False)
    request = out / 'request.txt'
    text = (here / 'review-request.txt').read_text().replace('{{HERE}}', str(here)).replace(
        '{{MANIFEST_SHA256}}', args.manifest_sha256)
    with request.open('x') as stream:
        stream.write(text)
    command = list(prior['args'])
    unit = 'qf-observed-history-review-r5b-20260928'
    root = Path('/opt/quant-fabric')
    for index, value in enumerate(command):
        if value == '--unit=' + prior['unit']:
            command[index] = '--unit=' + unit
        elif value.startswith('--property=RuntimeDirectory='):
            command[index] = '--property=RuntimeDirectory=' + unit
        elif value.startswith('--property=RuntimeMaxSec='):
            command[index] = '--property=RuntimeMaxSec=420'
        elif value.startswith('--property=ReadWritePaths='):
            command[index] = '--property=ReadWritePaths=' + ' '.join(map(str, [
                out, root / '15_hub_acceptance', root / '14_ledgers',
                root / '04_reports/canonical_delivery_registry_latest.json']))
        elif value.startswith('--property=StandardOutput='):
            command[index] = '--property=StandardOutput=append:' + str(out / 'wrapper.stdout')
        elif value.startswith('--property=StandardError='):
            command[index] = '--property=StandardError=append:' + str(out / 'wrapper.stderr')
        elif value.startswith('TMPDIR='):
            command[index] = 'TMPDIR=/run/' + unit
        elif value.startswith('SQLITE_TMPDIR='):
            command[index] = 'SQLITE_TMPDIR=/run/' + unit
    for key, value in {'--state-dir': str(out / 'capture'), '--run-id': 'observed-history-r5b-20260928',
                       '--attempt-id': 'independent-affected-scope',
                       '--authorization-ref': 'owner-g1g2-same-contract-returned-proposal-consumption',
                       '--timeout': '390', '--max-turns': '24', '--run-budget': '360',
                       '--query-file': str(request)}.items():
        command[command.index(key) + 1] = value
    save(out / 'invocation.json', {'args': command, 'unit': unit,
         'manifest_sha256': args.manifest_sha256,
         'request_sha256': hashlib.sha256(request.read_bytes()).hexdigest(),
         'native_approval_policy_changed': False, 'allocation_registration': False})
    result = subprocess.run(command, capture_output=True, text=True, timeout=20)
    receipt = {'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr,
               'meaning': 'submission only, not independent acceptance'}
    save(out / 'launch-receipt.json', receipt)
    print(json.dumps(receipt))
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
