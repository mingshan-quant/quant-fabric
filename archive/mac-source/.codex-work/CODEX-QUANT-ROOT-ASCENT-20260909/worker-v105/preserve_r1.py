"""Preserve the unpublished R1 seal once; never overwrite a prior snapshot."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent
PACKAGE = 'dd0e15b80ee640235151ec7f84b45ed22cc991d69cb50a64b65246ba41961858'
NAMES = (
    'local-worker-client_windows_v1_v105.zip',
    'local-worker-client_windows_v1_v105_manifest.json', 'CAS_RECEIPT.json',
    'HANDOFF.md', 'RECOVERY_API.md', 'local_worker_client.py',
    'qf_research_cashflow.py', 'qf_original_export_recovery.py',
    'qf_original_export_audit.py', 'build_v105.py', 'test_v105.py',
    'verify_v105.py', 'test_results.txt', 'verification.json',
    'v104_source_contract_verification.json',
)


def main():
    receipt = json.loads((ROOT / 'CAS_RECEIPT.json').read_bytes())
    assert receipt['package_sha256'] == PACKAGE
    assert hashlib.sha256((ROOT / NAMES[0]).read_bytes()).hexdigest() == PACKAGE
    destination = ROOT / 'superseded' / ('r1-' + PACKAGE)
    destination.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for name in NAMES:
        raw = (ROOT / name).read_bytes()
        with (destination / name).open('xb') as target:
            target.write(raw)
        hashes[name] = hashlib.sha256(raw).hexdigest()
        assert (destination / name).read_bytes() == raw
    with (destination / 'PRESERVATION.json').open('x') as target:
        json.dump(dict(status='SUPERSEDED_UNPUBLISHED_DO_NOT_DEPLOY',
                       reason='R2 independent handler and local dedup findings',
                       package_sha256=PACKAGE, files=hashes), target, indent=2)
        target.write('\n')
    print(destination)


if __name__ == '__main__':
    main()
