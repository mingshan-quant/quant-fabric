"""Freeze/verify this local candidate only; never target deployment."""
import argparse
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def inventory():
    return [{'path': str(p.relative_to(B)), 'sha256': sha(p.read_bytes()), 'bytes': p.stat().st_size}
            for p in sorted(B.rglob('*')) if p.is_file() and p.name != 'MANIFEST.json'
            and '__pycache__' not in p.parts and 'qualification' not in p.parts]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--verify', action='store_true')
    ap.add_argument('--expected-manifest-sha256')
    a = ap.parse_args()
    path = B/'MANIFEST.json'
    if a.verify:
        raw = path.read_bytes()
        if a.expected_manifest_sha256 != sha(raw):
            raise ValueError('manifest_pin_mismatch')
        value = json.loads(raw)
        if value['files'] != inventory():
            raise ValueError('candidate_inventory_changed')
        for ref in value['qualification_files']:
            if sha((B/ref['path']).read_bytes()) != ref['sha256']:
                raise ValueError('qualification_changed')
    else:
        if path.exists():
            raise ValueError('frozen_manifest_exists')
        qualifications = sorted((B/'qualification').glob('*/result.json'))
        if not qualifications or json.loads(qualifications[-1].read_bytes())['status'] != 'PASS':
            raise ValueError('qualification_not_passed')
        q = qualifications[-1].parent
        value = {'schema_version': 'repair2_preparation_frozen_v1',
            'status': 'CANDIDATE_ONLY_AWAITING_MAIN_FRESH_TARGET_PROOF',
            'files': inventory(),
            'qualification_files': [{'path': str(p.relative_to(B)), 'sha256': sha(p.read_bytes())}
                                    for p in sorted(q.iterdir()) if p.is_file()],
            'production_actions': 0, 'model_calls': 0, 'independent_acceptance': False}
        raw = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
        path.write_bytes(raw)
    print(json.dumps({'status': 'VERIFIED' if a.verify else 'FROZEN',
                      'manifest_sha256': sha(raw), 'files': len(value['files'])}))


if __name__ == '__main__':
    main()
