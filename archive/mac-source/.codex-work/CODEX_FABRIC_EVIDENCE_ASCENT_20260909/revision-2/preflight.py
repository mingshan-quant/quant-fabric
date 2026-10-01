import importlib.util
import hashlib
import json
from pathlib import Path
import sys
from datetime import datetime, timezone

base = Path(__file__).resolve().parent
sys.path.insert(0, '/opt/quant-fabric/10_scripts')
path = base / 'candidate/v81_information_gain_controller.py'
spec = importlib.util.spec_from_file_location('r2_preflight', path)
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)
visible, private_escrow, metadata = c.build_precommit()
report = {'time': datetime.now(timezone.utc).isoformat(), 'readonly_no_dispatch': True,
          'source_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
          'counts': metadata['sample_count_basis']['effective_observed_counts'],
          'dataset_sha256': metadata.get('dataset_sha256'),
          'data_policy': c.DATA_TIME_POLICY,
          'excluded_hours': c.DATASET_READ_DIAGNOSTICS['excluded_hours'],
          'no_protected_outcome_exposed': True}
with (base / 'preflight_fresh.json').open('x') as out:
    json.dump(report, out, indent=2)
print(json.dumps({k: report[k] for k in ('time', 'readonly_no_dispatch', 'counts', 'dataset_sha256')}))
