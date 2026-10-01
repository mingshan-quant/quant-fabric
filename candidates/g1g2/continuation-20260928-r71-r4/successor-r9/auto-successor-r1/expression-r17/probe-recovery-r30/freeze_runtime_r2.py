"""Append-only runtime evidence correction; no live pointer or service writes."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent

def raw(path):
    if not path.is_file() or path.resolve() != path or path.stat().st_size > 2097152:
        raise ValueError('bounded_physical_file:' + str(path))
    return path.read_bytes()

def ref(path):
    data = raw(path)
    return dict(path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))

def main():
    old = HERE/'runtime-review/manifest.json'
    prior = ref(old)
    if prior['sha256'] != '0617d88d722d29c9286ae4225e49571edb1d4f2b53a54c003666e9429238762e':
        raise ValueError('exact_original_runtime')
    value = json.loads(raw(old))
    unique, duplicates = {}, []
    for row in value['files']:
        path = row['path']
        if path in unique:
            if row != unique[path]:
                raise ValueError('conflicting_duplicate:' + path)
            duplicates.append(path)
        else:
            actual = ref(ROOT/path)
            if actual != row:
                raise ValueError('immutable_source_identity:' + path)
            unique[path] = row
    if len(value['files']) != 87 or len(unique) != 86 or duplicates != [str((HERE/'deploy.py').relative_to(ROOT))]:
        raise ValueError('only_known_duplicate_allowed')
    for path in (old, Path(__file__).resolve(), HERE/'RUNTIME_INDEPENDENT_READBACK.md'):
        row = ref(path)
        if row['path'] in unique:
            raise ValueError('new_custody_reference_collision')
        unique[row['path']] = row
    value.update(manifest_id=value['manifest_id']+'-evidence-r2',
                 generated_at=datetime.now(timezone.utc).isoformat(),
                 supersedes_manifest=prior,
                 evidence_correction=dict(kind='IDENTICAL_DUPLICATE_FILE_REFERENCE_COLLAPSED',
                     original_rows=87, original_unique_paths=86, removed_duplicate_paths=duplicates,
                     production_redeployment=False, economic_reexecution=False,
                     live_authority_still_requires_pointer_and_pins=True),
                 files=list(unique.values()))
    destination = HERE/'runtime-review-r2/manifest.json'
    destination.parent.mkdir(exist_ok=True)
    body = (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False)+'\n').encode()
    with destination.open('xb') as f:
        f.write(body)
    print(json.dumps({'manifest':ref(destination), 'files':len(unique), 'old_preserved':ref(old)}))

if __name__ == '__main__':
    main()
