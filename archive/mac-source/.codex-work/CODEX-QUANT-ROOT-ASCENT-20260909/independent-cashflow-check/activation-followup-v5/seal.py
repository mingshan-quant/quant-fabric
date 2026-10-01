from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
own = Path(__file__).resolve().parent
pins = json.loads((own / 'READ_PINS.json').read_bytes())
sha = lambda raw: hashlib.sha256(raw).hexdigest()
checks = {name: {'expected': expected, 'current': sha((Path(pins['source_base']) / name).read_bytes()),
                 'snapshot': sha((own / 'snapshot' / name).read_bytes())} for name, expected in pins['sha256'].items()}
inputs = {name: {'expected': expected, 'current': sha((own.parents[1] / name).read_bytes())}
          for name, expected in pins['release_inputs_verified'].items()}
stable = all(row['expected'] == row['current'] == row['snapshot'] for row in checks.values())
stable_inputs = all(row['expected'] == row['current'] for row in inputs.values())
prior = sha((own.parent / 'task-execution-pin-guard/FINAL_RECEIPT.json').read_bytes())
assert prior == 'f9007010f799582d2f292be927e3ea5957d436eac7266d9b5a53e475d0ed45e7'
results = json.loads((own / 'RESULTS.json').read_bytes())
assert results['met'] == results['total'] == 9
artifacts = {str(p.relative_to(own)): sha(p.read_bytes()) for p in sorted(own.rglob('*'))
             if p.is_file() and p != own / 'FINAL_RECEIPT.json'}
receipt = {'sealed_at': datetime.now(timezone.utc).isoformat(), 'source_unchanged': stable,
    'release_inputs_unchanged': stable_inputs, 'source_checks': checks, 'input_checks': inputs,
    'prior_independent_guard_receipt_sha256': prior, 'prior_11_cases_rerun': False,
    'met': 9, 'total': 9, 'new_P1_P2_reproduced': False,
    'Hub_access': False, 'production_writes': False, 'formal_acceptance': False,
    'scope': 'v4-to-v5 native guard verifier integration only; deployment identity external to helper',
    'artifacts_sha256': artifacts}
with (own / 'FINAL_RECEIPT.json').open('x') as handle: json.dump(receipt, handle, indent=2)
print(json.dumps({'source_unchanged': stable, 'release_inputs_unchanged': stable_inputs,
    'receipt_sha256': sha((own / 'FINAL_RECEIPT.json').read_bytes()), 'report_sha256': artifacts['REPORT.md'], 'met': 9, 'total': 9}))
