import fcntl
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
REPORT = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research'
sys.path.insert(0, str(ROOT / '10_scripts'))
import research_artifact_revision_producer as producer

path = ROOT / '09_configs/research_artifact_bindings_v1.json'
additions = json.loads((REPORT / 'carry-cashflow-development-20260909-v4/source_binding_additions.json').read_text())
with producer.LOCK_PATH.open('a') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    before = path.read_bytes()
    document = json.loads(before)
    ids = {row['binding_id']: row for row in document['bindings']}
    for row in additions:
        if row['binding_id'] in ids and ids[row['binding_id']] != row:
            raise ValueError('existing_binding_conflict')
        if row['binding_id'] not in ids:
            document['bindings'].append(row)
    producer.atomic_json(path, document)
    receipt = {'timestamp': datetime.now(timezone.utc).isoformat(),
               'path': str(path), 'before_sha256': hashlib.sha256(before).hexdigest(),
               'after_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
               'added_bindings': [row['binding_id'] for row in additions],
               'existing_bindings_unchanged': all(row in document['bindings'] for row in ids.values())}
    output = REPORT / ('binding_registration_' + receipt['after_sha256'][:12] + '.json')
    if not output.exists():
        output.write_text(json.dumps(receipt, indent=2))
    print(json.dumps(receipt))
