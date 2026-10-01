"""Outcome-free count comparison on one immutable public-input snapshot."""
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX_FABRIC_EVIDENCE_ASCENT_20260909'
sys.path.insert(0, str(ROOT / '10_scripts'))
source = ROOT / '14_ledgers/usdm_microstructure_1h.jsonl'
content = source.read_bytes()
digest = hashlib.sha256(content).hexdigest()
assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
archive = BASE / 'public_input_snapshot.jsonl.gz'
with archive.open('xb') as stream:
    with gzip.GzipFile(filename='', mode='wb', fileobj=stream, mtime=0) as compressed:
        compressed.write(content)

state = json.loads((ROOT / '14_ledgers/v81_information_gain_state.json').read_text())
previous = state.get('metadata') or {}
result = {'comparison_scope': 'same immutable public dataset; no model-visible or historical outcome exposure',
          'snapshot_sha256': digest, 'snapshot_bytes': len(content),
          'snapshot_gzip': str(archive), 'snapshot_gzip_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
          'previous_state': {'updated_at': state.get('updated_at'), 'dataset_sha256': previous.get('dataset_sha256'),
                             'basis': previous.get('sample_count_basis', {}).get('history_scope'),
                             'counts': previous.get('sample_count_basis', {}).get('effective_observed_counts')},
          'same_snapshot': {}}
with tempfile.TemporaryDirectory(prefix='qf-public-replay-') as directory:
    frozen = Path(directory) / 'input.jsonl'
    frozen.write_bytes(content)
    for label, path in [('preimage', BASE / 'preimage/v81_information_gain_controller.py'),
                        ('candidate', BASE / 'candidate/v81_information_gain_controller.py')]:
        spec = importlib.util.spec_from_file_location('count_' + label, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.DATASET = frozen
        visible, _private_escrow, metadata = module.build_precommit()
        basis = metadata['sample_count_basis']
        result['same_snapshot'][label] = {
            'controller_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'counts': basis['effective_observed_counts'], 'history_scope': basis.get('history_scope'),
            'count_basis_schema': basis['schema_version'],
            'required_count': basis['required_count'],
            'data_time_policy': metadata.get('data_time_policy'),
            'excluded_hours': module.DATASET_READ_DIAGNOSTICS.get('excluded_hours', []),
            'completed_trial_outcomes_recomputed': False,
        }
with (BASE / 'count_basis_comparison.json').open('x') as stream:
    json.dump(result, stream, indent=2)
print(json.dumps({k: v['counts'] for k, v in result['same_snapshot'].items()}))
