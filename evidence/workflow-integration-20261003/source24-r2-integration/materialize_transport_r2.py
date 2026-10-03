#!/usr/bin/env python3
"""Install review-custody files only; preserve any nonidentical existing bytes."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile
import os


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--review', required=True)
    args = parser.parse_args()
    review = Path(args.review)
    manifest = json.loads((review/'manifest.json').read_bytes())
    rows = {r['path']: r for r in manifest['files'] if not r.get('existing_shared_dependency')}
    assert len(rows) == 19 and manifest['scope'] == 'SOURCE24_R2_MAPPING_REVIEW_ONLY'
    root = Path('/opt/quant-fabric')
    verified = []
    with tarfile.open(review/'runtime-candidate.tar', 'r') as archive:
        members = archive.getmembers()
        assert len(members) == 19 and {m.name for m in members} == set(rows)
        for member in members:
            assert member.isfile() and member.name.startswith('04_reports/')
            assert '..' not in Path(member.name).parts
            raw = archive.extractfile(member).read(2097153)
            row = rows[member.name]
            assert len(raw) == row['bytes'] and hashlib.sha256(raw).hexdigest() == row['sha256']
            path = root/member.name
            assert path.resolve() == path
            if path.exists():
                assert path.read_bytes() == raw, 'EXISTING_CANDIDATE_CONFLICT:' + member.name
                created = False
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                created = True
            verified.append(dict(path=member.name, created=created, sha256=row['sha256']))
    output = dict(status='CANDIDATE_MATERIALIZED_NOT_DEPLOYED', count=19,
        newly_created=sum(v['created'] for v in verified), rows=verified,
        production_writes=False, candidate_executed=False, independent_acceptance=False)
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
