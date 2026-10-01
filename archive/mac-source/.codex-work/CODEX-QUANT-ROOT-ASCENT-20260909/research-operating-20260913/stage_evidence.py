"""Bounded custody batches, excluding regenerable environments and test workspaces."""
from datetime import datetime, timezone
import json
import sys
from context import B, save, stage_files

EXCLUDED = {'.venv', 'node_modules', '__pycache__', '.pytest_cache', '.git'}


def main():
    tag = sys.argv[1]
    scopes = sys.argv[2:]
    assert scopes and tag.replace('-', '').isalnum()
    paths = set()
    for name in scopes:
        root = B / name
        assert root.is_relative_to(B) and '..' not in root.parts
        for p in ([root] if root.is_file() else root.rglob('*')):
            if not p.is_file() or p.is_symlink() or EXCLUDED.intersection(p.parts):
                continue
            if any(x.startswith(('.offline-', 'quality-only-', 'tmp-')) for x in p.parts):
                continue
            paths.add(p)
    rows, batch, size = [], [], 0
    for p in sorted(paths):
        if batch and size + p.stat().st_size > 2 * 1024 * 1024:
            rows.extend(stage_files(batch)['files']); batch, size = [], 0
        batch.append(p); size += p.stat().st_size
    if batch:
        rows.extend(stage_files(batch)['files'])
    result = {'at':datetime.now(timezone.utc).isoformat(),'files':rows,
              'excluded_regenerable_environments':sorted(EXCLUDED)}
    p = save('custody-' + tag + '.json', result)
    stage_files([p])
    print(json.dumps({'files':len(rows),'bytes':sum(r['bytes'] for r in rows),'receipt':str(p)}))


if __name__ == '__main__':
    main()
