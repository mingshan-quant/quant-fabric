"""Exact-source native intake and capture submission; never grants resources."""
from pathlib import Path
import hashlib
import json
import socket
import subprocess

ROOT = Path('/opt/quant-fabric')
HB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
OLD = HB / 'material-contract-r9/semantic-closure'
OUT = HB / 'installed-finite-intake-r1'
HELPER = HB / 'allocation-integration-r1'
PY = ROOT / '06_services/cloud-hub-api/venv/bin/python'


def require(value, message):
    if not value:
        raise RuntimeError(message)


def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def reference(path, expected):
    require(path.resolve(strict=True) == path, 'nonphysical evidence')
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, 'evidence changed: ' + str(path))
    return {'path': str(path.relative_to(ROOT)), 'sha256': expected}


def main():
    require(socket.gethostname() == 'cloud-hub-01', 'wrong host')
    require(not OUT.exists(), 'existing intake: inspect, never resubmit blindly')
    index_path = HB / 'installed-finite-evidence-index-r1.json'
    evidence = {'governance_candidates': [
        reference(HB / 'material-contract-r9/finite-intake-r1/owner-mission.txt',
                  '24313cdf16735d026d874fb694dd4eb1b8116189160d07c6112507a2e32bb236'),
        reference(HB / 'governance/decision.json',
                  '3c17eb98e2ab8bdab32221a29096816092b7f9a0fa70ebc89dbbe29df68f7132'),
        reference(HB / 'successor06-settlement-governance/decision.json',
                  'cf07bcb5ad2315d3ef179bc683a043c1d35511f9bf12f6c2366682c834db99f2')],
        'jev_scope_only': [],
        'context_only': [reference(OLD / 'capture/d159df8880d254f23f94bb120caf2e4182c487f324da08c0e7849bb4e19f8603/0675942f4bdc30f48949b558bfa4010d91b2f4688aaaba4205e817a975b41106/result.jsonl',
                                  '0fa62a56656f84925bd21a1b93f2b91df4682dd788d7045602510f34f0fbe98c')]}
    save(index_path, evidence)
    prep = subprocess.run([str(PY), '-B', str(HELPER / 'prepare_native_intake.py'), 'prepare',
        '--root', str(ROOT), '--out', str(OUT), '--release', str(HELPER / 'intake-release.json'),
        '--release-sha256', 'f0fbe70567c8aa2806a577a6d6c0a4cd3e09cd47f9a3a558bbeebd46f8f70dfa',
        '--evidence-index', str(index_path)], capture_output=True, text=True, timeout=90)
    save(HB / 'installed-finite-preparation-r1.json', {
        'exit_code': prep.returncode, 'stdout': prep.stdout, 'stderr': prep.stderr})
    require(prep.returncode == 0, 'intake preparation failed; original outputs preserved')
    intake_sha = hashlib.sha256((OUT / 'intake.json').read_bytes()).hexdigest()
    args = json.loads((OLD / 'invocation.json').read_bytes())['args']
    unit = 'qf-installed-finite-r1-20260929'
    args = [x.replace(str(OLD), str(OUT)).replace('qf-semantic-closure-r9-20260929', unit)
            for x in args]
    changes = {'--run-id': 'installed-finite-r1-20260929', '--attempt-id': 'actual-governance-choice',
        '--authorization-ref': 'intake-sha256:' + intake_sha,
        '--query-file': str(OUT / 'request.draft.txt')}
    for name, value in changes.items():
        args[args.index(name) + 1] = value
    save(OUT / 'invocation.json', {'args': args, 'method': 'native final JSON only; no resource activation'})
    proc = subprocess.run(args, capture_output=True, text=True, timeout=20)
    result = {'returncode': proc.returncode, 'stdout': proc.stdout, 'stderr': proc.stderr,
              'intake_sha256': intake_sha, 'meaning': 'submission only, not native completion or acceptance'}
    save(OUT / 'submission.json', result)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
