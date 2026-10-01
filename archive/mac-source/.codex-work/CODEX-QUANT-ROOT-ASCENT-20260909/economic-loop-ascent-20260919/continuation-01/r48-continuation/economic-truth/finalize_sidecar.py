"""Freeze only the delegated report folder through the existing guarded transport."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0, str(BASE))
from context import REMOTE, save, stage_files

PREFIX = str(HERE.relative_to(BASE))


def record(name, value):
    return save(PREFIX + '/' + name, value)


if __name__ == '__main__':
    runs = []
    for flags in (['-B'], ['-B', '-O']):
        cmd = [sys.executable] + flags + [
            '-m', 'unittest', 'discover', '-s', str(HERE), '-p', 'test*.py', '-v']
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        runs.append({'command': cmd, 'returncode': result.returncode,
                     'stdout': result.stdout, 'stderr': result.stderr})
        if result.returncode:
            raise SystemExit(result.stderr)
    record('test-results.json', {
        'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'scope': 'Builder deterministic arithmetic and future feedback candidate',
        'independent_acceptance': False, 'runs': runs})
    correction = json.loads((HERE/'append-only-correction.json').read_bytes())
    record('governance-correction-binding.json', {
        'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'role': 'SOURCE_ONLY_NO_AUTHORITY_OR_BUDGET',
        'source': {'path': REMOTE+'/'+PREFIX+'/append-only-correction.json',
                   'sha256': hashlib.sha256((HERE/'append-only-correction.json').read_bytes()).hexdigest()},
        'child_results': {k: {'task_id': v['task_id'], 'currency': v['currency'],
                             'sample_class': v['sample_class'], 'trades': v['trades'],
                             'totals': v['totals'], 'cashflow_sha256': v['cashflow_sha256']}
                          for k, v in correction['comparison_matrix'].items()},
        'c2_stress': 'Present in original Worker evidence; recomputation confirms, not new outcome.',
        'counts': {'economic_executions': 3, 'new_sidecar_executions': 0,
                   'proposal_actual_vs_reservation': 'Main must bind its wider fresh accounting; not inferred from economic run count.'},
        'inference': 'Valid losses do not prove family impossibility or fabricated evidence.',
        'native_governance_correction': 'Main must preserve original decision and bind corrected successor; this record is not that decision.'})
    files = sorted(p for p in HERE.iterdir()
                   if p.is_file() and p.name not in ('delivery-manifest.json', 'delivery-stage-receipt.json'))
    manifest = record('delivery-manifest.json', {
        'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'scope': 'C01/R48 bounded economic-truth sidecar',
        'status': 'SOURCE_CORRECTION_AND_UNDEPLOYED_CANDIDATE_FOR_MAIN',
        'production_mutations': [], 'new_economic_executions': 0,
        'files': [{'path': p.name, 'bytes': p.stat().st_size,
                   'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in files]})
    receipt = stage_files(files + [manifest])
    receipt['manifest_sha256'] = hashlib.sha256(manifest.read_bytes()).hexdigest()
    receipt['independent_acceptance'] = False
    receipt_path = record('delivery-stage-receipt.json', receipt)
    receipt_readback = stage_files([receipt_path])
    print(json.dumps({'files': len(files), 'bytes': sum(p.stat().st_size for p in files),
                      'manifest_sha256': receipt['manifest_sha256'],
                      'receipt_readback': receipt_readback}, ensure_ascii=False))
