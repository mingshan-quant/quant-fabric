"""Deterministically index this small onsite packet, excluding its own manifest."""
import hashlib
import json
from pathlib import Path
root = Path(__file__).resolve().parent
rows = []
for path in sorted(root.rglob('*')):
    if not path.is_file() or path.name == 'MANIFEST.json' or '__pycache__' in path.parts:
        continue
    raw = path.read_bytes()
    rows.append({'path': path.relative_to(root).as_posix(), 'size_bytes': len(raw),
                 'sha256': hashlib.sha256(raw).hexdigest()})
result = {'schema': 'quant-fabric/onsite-evidence-manifest/1', 'files': rows,
          'file_count': len(rows), 'total_bytes': sum(row['size_bytes'] for row in rows),
          'scope': 'BUILDER_ONSITE_EVIDENCE_NOT_CANONICAL_ACCEPTANCE'}
(root / 'MANIFEST.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'files': len(rows), 'bytes': result['total_bytes'],
                  'manifest_sha256': hashlib.sha256((root / 'MANIFEST.json').read_bytes()).hexdigest()}))
