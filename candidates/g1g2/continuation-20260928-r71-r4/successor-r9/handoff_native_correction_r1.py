"""Submit one narrow correction through the unchanged native capture path."""
from pathlib import Path
import hashlib
import json
import socket
import subprocess

ROOT = Path('/opt/quant-fabric')
HB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
OLD = HB / 'installed-finite-intake-r1'
OUT = HB / 'installed-finite-correction-r1'
FIX = HB / 'allocation-integration-r1/native-identity-repair-r1'
PY = ROOT / '06_services/cloud-hub-api/venv/bin/python'


def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def main():
    if socket.gethostname() != 'cloud-hub-01' or OUT.exists():
        raise RuntimeError('Wrong host or existing attempt; inspect, do not resubmit')
    source = FIX / 'repair_native_identity.py'
    if hashlib.sha256(source.read_bytes()).hexdigest() != 'ccf14487f9476b0712eb87fbdc8195b52fc59a387d51f430d55f42b4291fa65a':
        raise RuntimeError('correction helper changed')
    OUT.mkdir()
    checked = subprocess.run([str(PY), '-B', str(source), '--intake', str(OLD / 'intake.json'),
        '--original-choices', str(OLD / 'choices.native.json')], capture_output=True, text=True, timeout=60)
    save(OUT / 'preflight.json', {'exit_code': checked.returncode,
        'stdout': checked.stdout, 'stderr': checked.stderr})
    if checked.returncode or json.loads(checked.stdout)['status'] != 'READY_FOR_NATIVE_CORRECTION':
        raise RuntimeError('preflight failed; no native call')
    args = json.loads((OLD / 'invocation.json').read_bytes())['args']
    unit = 'qf-installed-finite-correction-r1-20260929'
    args = [x.replace(str(OLD), str(OUT)).replace('qf-installed-finite-r1-20260929', unit) for x in args]
    for flag, value in {'--run-id': 'installed-finite-correction-r1-20260929',
                        '--attempt-id': 'same-reservation-contract-correction',
                        '--query-file': str(FIX / 'request.txt')}.items():
        args[args.index(flag) + 1] = value
    save(OUT / 'invocation.json', {'args': args,
        'request_sha256': hashlib.sha256((FIX / 'request.txt').read_bytes()).hexdigest(),
        'meaning': 'narrow native correction only; not allocation activation or acceptance'})
    submitted = subprocess.run(args, capture_output=True, text=True, timeout=20)
    result = {'exit_code': submitted.returncode, 'stdout': submitted.stdout, 'stderr': submitted.stderr,
              'meaning': 'submission only; original attempt remains immutable'}
    save(OUT / 'submission.json', result)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
