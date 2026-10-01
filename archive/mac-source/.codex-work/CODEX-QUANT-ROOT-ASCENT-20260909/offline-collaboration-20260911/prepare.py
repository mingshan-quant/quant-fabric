"""Preserve inputs and exact local preimages before the offline delta."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
MISSION = HERE.parent.name

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def frozen(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('EXISTING_FROZEN_IDENTITY_CONFLICT: ' + str(path))
    else:
        with path.open('xb') as stream:
            stream.write(raw)

def main():
    rows = []
    for name in ('mac_handoff_pull.py', 'remote_handoff_reader.py', 'publication_contract.py'):
        p = HERE.parent / 'knowledge' / name
        raw = p.read_bytes()
        preimage = HERE / 'preimage' / name
        if not preimage.exists():
            frozen(preimage, raw)
        rows.append({'path': str(p), 'sha256': sha(preimage.read_bytes())})
    receipt = HERE / 'reception-receipt.json'
    if not receipt.exists():
        data = {'mission': MISSION, 'received_at': datetime.now(timezone.utc).isoformat(),
                'continuation_not_new_root': True, 'content_representation': 'connector_text_utf8_with_terminal_newline',
                'source': 'https://drive.google.com/file/d/1QI_QxUxEheKggz8If7dCxBtvuH32K038/view',
                'source_modified_at': '2026-09-11T03:57:27.114Z',
                'files': [{'path': n, 'sha256': sha((HERE/n).read_bytes())} for n in
                          ('received-contract.txt', 'owner-source-excerpt.md', 'received-sop.md')],
                'preimages': rows, 'approval': 'STOPPED_OWNER_NOT_AVAILABLE',
                'new_economic_attempts': 0, 'independent_acceptance': 'NOT_PERFORMED_BY_BUILDER'}
        frozen(receipt, (json.dumps(data, ensure_ascii=False, indent=2)+'\n').encode())
    print(json.dumps({'receipt': str(receipt), 'sha256': sha(receipt.read_bytes())}))

if __name__ == '__main__':
    main()
