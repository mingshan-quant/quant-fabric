"""Small same-directory provenance closure; excludes self-referential manifests."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
rows = []
for path in sorted(HERE.iterdir()):
    if not path.is_file() or path.is_symlink() or path.name.startswith('CLOSEOUT_R5_MANIFEST'):
        continue
    assert path.stat().st_size <= 262144
    body = path.read_bytes()
    rows.append({'path': path.name, 'bytes': len(body),
                 'sha256': hashlib.sha256(body).hexdigest()})
assert sum(row['bytes'] for row in rows) <= 1048576
value = {'schema': 'quant-fabric/bounded-closeout-manifest/1',
         'cutoff_utc': datetime.now(timezone.utc).isoformat(),
         'original_mission': 'CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926',
         'engineering_evidence_parent_commit': '3c5ceb2d59478f2634ffe70b73971dce567314c2',
         'cloud_payload': '63f43da68a2eaa545d7c6a0e84fc2946a63b9994',
         'cloud_metadata_history': ['4336df3d25d8e50f09c3240fb95c05d0e537e8b7',
                                    '6752f0c4d93a3f04466fd6832adc5eeea61d0629'],
         'entry': 'R5_CLOSEOUT.md', 'files': rows,
         'total_bytes': sum(row['bytes'] for row in rows),
         'no_credentials_or_native_reasoning_messages': True,
         'hermes_formal_acceptance': False, 'financial_allocation': False,
         'production_adoption': False, 'new_economic_results': 0}
with (HERE / 'CLOSEOUT_R5_MANIFEST.json').open('x') as handle:
    json.dump(value, handle, ensure_ascii=False, indent=2)
    handle.write('\n')
print(json.dumps({'files': len(rows), 'bytes': value['total_bytes']}))
