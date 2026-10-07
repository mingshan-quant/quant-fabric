"""Pin existing context sources; do not invent events, arrival or grants."""
import hashlib
import json
from pathlib import Path
import shutil

here = Path(__file__).resolve().parent
source = Path('/Users/dengmingshan/Documents/Codex/2026-10-03/task/daily-r11-integration-20261007/original-sources')
out = here / 'source-context'
out.mkdir(exist_ok=False)
relative = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/integration-20261007/report-source-context'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

for name in ('runtime825a.json', 'owner-fee-source.json'):
    shutil.copyfile(source / name, out / name)

originals = here / 'current-originals'
receipt_path = '04_reports/github_delivery_receiver_install/receipt.json'
receipt = originals / receipt_path
transaction = json.loads(receipt.read_bytes())['transaction']
witness_path = '04_reports/github_delivery_receiver_install/transaction-' + transaction + '.json'
index = {'schema': 'quant-fabric/report-source-bindings/1', 'records': [
    {'id': 'runtime825a', 'kind': 'runtime_state_return',
     'source': {'path': relative + '/runtime825a.json', 'sha256': sha(out / 'runtime825a.json')}},
    {'id': 'receiver-current', 'kind': 'receiver_install',
     'source': {'path': receipt_path, 'sha256': sha(receipt)},
     'witness': {'path': witness_path, 'sha256': sha(originals / witness_path)}},
    {'id': 'owner-specific-source24', 'kind': 'owner_fee_source',
     'source': {'path': relative + '/owner-fee-source.json', 'sha256': sha(out / 'owner-fee-source.json')}},
]}
(out / 'source-bindings.json').write_text(json.dumps(index, sort_keys=True, indent=2) + '\n')
pointer = {'schema': 'quant-fabric/report-input-refs/1', 'evidence_index': None,
           'source_bindings': {'path': relative + '/source-bindings.json',
                               'sha256': sha(out / 'source-bindings.json')}}
(here / 'operating_report_inputs.json').write_text(json.dumps(pointer, sort_keys=True, indent=2) + '\n')
print(json.dumps({'source_directory': relative, 'pointer': pointer,
                  'source_pins': {p.name: sha(p) for p in sorted(out.iterdir())},
                  'no_arrival_or_event_time_created': True, 'production_pointer_written': False}))
