"""Assemble released sidecars without replacing their source evidence."""
import hashlib
import json
from pathlib import Path

D = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / 'stage'
capacity = D / 'storage/capacity-integration'
files = []
for row in json.loads((capacity / 'PATCH_MANIFEST.json').read_text())['patches']:
    name = Path(row['path']).name
    source = (D / 'candidate' / name if name in ('safe_task_ingestion.py', 'observer_candidate_bridge.py')
              else capacity / name if name == 'capacity_guard.py' else capacity / 'proposed' / name)
    files.append((row['path'].removeprefix('/opt/quant-fabric/'), source, row['old_sha256'], 0o644))
bundle = D / 'knowledge/hub_stage'
for row in json.loads((bundle / 'bundle_manifest.json').read_text())['files']:
    source = bundle / row['target']
    assert hashlib.sha256(source.read_bytes()).hexdigest() == row['sha256']
    files.append((row['target'], source, None, int(row['mode'], 8)))
manifest = {'schema': 'ascent_support_release_v1', 'files': [],
            'owner': 'existing_observer_and_canonical_ingestion', 'restart_daemon': False}
for relative, source, old, mode in files:
    raw = source.read_bytes()
    compile(raw, relative, 'exec')
    target = OUT / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    target.chmod(mode)
    manifest['files'].append({'path': relative, 'sha256': hashlib.sha256(raw).hexdigest(),
                              'old_sha256': old, 'mode': mode})
(OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
(OUT / 'knowledge-pair').mkdir(exist_ok=True)
for name in ('latest_handoff.md', 'publication.json'):
    (OUT / 'knowledge-pair' / name).write_bytes((D / 'knowledge' / name).read_bytes())
(OUT / 'knowledge_preimage.json').write_text(json.dumps({
    'latest_handoff.md': '2e62fefdba93bcc106328c7d2360e2b4bd2bdbb0554f0579ff2529ca154b898f',
    'publication.json': None}, indent=2) + '\n')
print(json.dumps({'stage': str(OUT), 'files': len(files),
                  'manifest_sha256': hashlib.sha256((OUT/'manifest.json').read_bytes()).hexdigest()}))
