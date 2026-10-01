"""Extract and verify the Owner's byte-scoped continuation components once."""
import datetime
import hashlib
import json
from pathlib import Path

SOURCE = Path('/Users/dengmingshan/Downloads/Codex_原Mission与SOP_离线补交_只发送这一份.txt')
DEST = Path(__file__).resolve().parent.parent / 'knowledge-closure-20260912-received'


def immutable(path, content):
    if path.exists():
        assert path.read_bytes() == content, str(path)
    else:
        with path.open('xb') as stream:
            stream.write(content)


def main():
    raw = SOURCE.read_bytes()
    manifest = json.loads(raw.split(b'=== COMPONENT MANIFEST ===\n', 1)[1].split(b'\n=== BEGIN ORIGINAL MISSION R1 ===', 1)[0])
    delimiters = [('ORIGINAL MISSION R1', 'MISSION_R1.md'), ('SOP 2.11 SNAPSHOT', 'SOP_2.11.md')]
    components = []
    for declared, (label, name) in zip(manifest['originals'], delimiters):
        section = raw.split(('=== BEGIN ' + label + ' ===\n').encode(), 1)[1]
        section = section.split(('=== END ' + label + ' ===').encode(), 1)[0]
        content = section[:declared['bytes']]
        assert not section[declared['bytes']:].strip(), 'Unbound component trailing bytes'
        assert hashlib.sha256(content).hexdigest() == declared['sha256'], name
        components.append((name, content, declared))
    DEST.mkdir(parents=True, exist_ok=True)
    for name, content, _ in components:
        immutable(DEST / name, content)
    immutable(DEST / 'owner-offline-source.txt', raw)
    receipt_path = DEST / 'receipt.json'
    if not receipt_path.exists():
        receipt = {'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
                   'record_id': manifest['record_id'],
                   'received_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                   'source_path': str(SOURCE), 'source_sha256': hashlib.sha256(raw).hexdigest(),
                   'status': 'FULL_COMPONENTS_READ_AND_BYTE_VERIFIED',
                   'components': [dict(d, path=n) for n, _, d in components],
                   'supersedes_read_gap': 'knowledge-closure-20260912/receipt.json',
                   'new_economic_authority': False, 'canonical_acceptance': False,
                   'google_publication': 'PENDING_EXISTING_AUTHORIZED_PUBLISHER',
                   'owner_action_for_source_delivery': 'NONE'}
        immutable(receipt_path, (json.dumps(receipt, ensure_ascii=False, indent=2) + '\n').encode())
    print(receipt_path.read_text())


if __name__ == '__main__':
    main()
