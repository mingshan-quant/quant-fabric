"""Produce/verify this local candidate manifest; no network or deployment."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def ignored(path):
    return any(part in ('__pycache__', 'native-runs') for part in path.parts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--expected-manifest-sha256')
    args = parser.parse_args()
    manifest = B / 'MANIFEST.json'
    if args.verify:
        raw = manifest.read_bytes()
        if args.expected_manifest_sha256 and sha(raw) != args.expected_manifest_sha256:
            raise ValueError('manifest_identity')
        data = json.loads(raw)
        for row in data['files']:
            if sha((B / row['path']).read_bytes()) != row['sha256']:
                raise ValueError('bundle_file_identity:' + row['path'])
        print(json.dumps({'status': 'VERIFIED', 'manifest_sha256': sha(raw), 'files': len(data['files'])}))
    else:
        if manifest.exists():
            raise ValueError('already_frozen')
        changes = []
        for p in sorted((B / 'candidate').glob('*.py')):
            old = B / 'preimage' / p.name
            changes.append({'target': '10_scripts/' + p.name, 'candidate': str(p.relative_to(B)),
                            'preimage': str(old.relative_to(B)), 'candidate_sha256': sha(p.read_bytes()),
                            'preimage_sha256': sha(old.read_bytes())})
            diff = ''.join(difflib.unified_diff(old.read_text().splitlines(keepends=True),
                                              p.read_text().splitlines(keepends=True),
                                              fromfile='preimage/' + p.name, tofile='candidate/' + p.name))
            target = B / 'diffs' / (p.name + '.diff')
            target.parent.mkdir(exist_ok=True)
            with target.open('x') as stream:
                stream.write(diff)
        files = [{'path': str(p.relative_to(B)), 'bytes': p.stat().st_size, 'sha256': sha(p.read_bytes())}
                 for p in sorted(B.rglob('*')) if p.is_file() and not ignored(p.relative_to(B))]
        data = {'schema': 'supply_repair_r3_delivery_v1', 'changed_files': changes, 'files': files,
                'deployment_owner': 'Main', 'formal_acceptance': False, 'production_writes': 0,
                'qualification': 'qualify.py --variant candidate; fresh process --variant preimage',
                'rollback_scope': 'Code only, guarded and drained; never restore the old registry'}
        raw = (json.dumps(data, sort_keys=True, indent=2) + '\n').encode()
        with manifest.open('xb') as stream:
            stream.write(raw)
        print(json.dumps({'manifest_sha256': sha(raw), 'changed_files': changes, 'files': len(files)}))
