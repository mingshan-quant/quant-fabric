from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
own = Path(__file__).resolve().parent
pins = json.loads((own / 'READ_PINS.json').read_bytes())
sha = lambda raw: hashlib.sha256(raw).hexdigest()
checks = {name: {'expected': expected, 'current': sha((Path(pins['source_base']) / name).read_bytes()),
                 'snapshot': sha((own / 'snapshot' / name).read_bytes())} for name, expected in pins['sha256'].items()}
stable = all(row['expected'] == row['current'] == row['snapshot'] for row in checks.values())
results = json.loads((own / 'attempt2/RESULTS.json').read_bytes())
assert results['met'] == results['total'] == 11
assert not any('harness_or_unexpected_error' in row for row in results['cases'])
artifacts = {str(p.relative_to(own)): sha(p.read_bytes()) for p in sorted(own.rglob('*'))
             if p.is_file() and p != own / 'FINAL_RECEIPT.json'}
receipt = {'sealed_at': datetime.now(timezone.utc).isoformat(), 'source_unchanged': stable,
    'source_checks': checks, 'met': 11, 'total': 11, 'new_P1_reproduced': False,
    'initial_harness_failure_preserved': True, 'authoritative_test_result': 'attempt2/RESULTS.json',
    'Hub_access': False, 'production_writes': False, 'formal_acceptance': False,
    'scope': 'declared task runtime identity: entry, last atomic check, legacy compatibility',
    'artifacts_sha256': artifacts}
with (own / 'FINAL_RECEIPT.json').open('x') as handle: json.dump(receipt, handle, indent=2)
print(json.dumps({'source_unchanged': stable, 'receipt_sha256': sha((own / 'FINAL_RECEIPT.json').read_bytes()),
                  'report_sha256': artifacts['REPORT.md'], 'met': 11, 'total': 11}))
