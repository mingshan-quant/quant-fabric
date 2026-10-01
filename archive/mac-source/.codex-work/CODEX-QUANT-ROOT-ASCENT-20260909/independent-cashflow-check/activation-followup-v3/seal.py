"""Append-only independent receipt, no target execution or remote access."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

own = Path(__file__).resolve().parent
pins = json.loads((own / 'READ_PINS.json').read_bytes())
base = Path(pins['source_base'])
sha = lambda raw: hashlib.sha256(raw).hexdigest()
checks = {name: {'expected': expected, 'current': sha((base / name).read_bytes()),
                 'snapshot': sha((own / 'snapshot' / name).read_bytes())}
          for name, expected in pins['sha256'].items()}
stable = all(row['expected'] == row['current'] == row['snapshot'] for row in checks.values())
results = json.loads((own / 'RESULTS.json').read_bytes())
assert results['total'] == 15 and results['met'] == 15
assert not any('harness_or_unexpected_error' in row for row in results['cases'])
artifacts = {str(path.relative_to(own)): sha(path.read_bytes()) for path in sorted(own.rglob('*'))
             if path.is_file() and path.name != 'FINAL_RECEIPT.json'}
receipt = {'sealed_at': datetime.now(timezone.utc).isoformat(), 'source_unchanged': stable,
    'source_checks': checks, 'cases': [{'name': row['name'], 'met': row['met']} for row in results['cases']],
    'met': 15, 'total': 15, 'prior_P1_affected_cases_closed': True,
    'new_P1_P2_reproduced': False, 'strict_activation_scope': 'no blocker found under documented sole-writer fresh-CLI and native exact108 preconditions',
    'live_activation_proved': False, 'activation_authorized': False, 'formal_acceptance': False,
    'Hub_access': False, 'production_writes': False, 'new_economic_access': False,
    'artifacts_sha256': artifacts}
with (own / 'FINAL_RECEIPT.json').open('x') as handle:
    json.dump(receipt, handle, indent=2)
print(json.dumps({'source_unchanged': stable, 'met': 15, 'total': 15,
    'report_sha256': artifacts['REPORT.md'],
    'receipt_sha256': sha((own / 'FINAL_RECEIPT.json').read_bytes())}, indent=2))
