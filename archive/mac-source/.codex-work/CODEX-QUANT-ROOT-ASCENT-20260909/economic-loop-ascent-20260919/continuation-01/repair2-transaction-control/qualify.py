"""Offline qualification and optional append-only freeze. No remote access."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B = Path(__file__).resolve().parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--freeze', action='store_true')
    p.add_argument('--verify')
    args = p.parse_args()
    if args.verify:
        raw = (B/'MANIFEST.json').read_bytes()
        if sha(raw) != args.verify: raise ValueError('MANIFEST_PIN_MISMATCH')
        for row in json.loads(raw)['files']:
            if sha((B/row['path']).read_bytes()) != row['sha256']:
                raise ValueError('FILE_CHANGED:' + row['path'])
        print(json.dumps({'status': 'VERIFIED', 'manifest_sha256': sha(raw)}))
        return
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out = B/'qualification'/stamp
    out.mkdir(parents=True)
    runs = []
    for name, flags in [('normal', []), ('optimized', ['-O'])]:
        command = [sys.executable, '-B'] + flags + ['-m', 'unittest', '-v', 'test_transaction']
        proc = subprocess.run(command, cwd=B, capture_output=True, timeout=60)
        for stream in ('stdout', 'stderr'): (out/(name+'.'+stream+'.txt')).write_bytes(getattr(proc, stream))
        runs.append({'name': name, 'returncode': proc.returncode, 'command': command})
    result = {'status': 'PASS' if all(x['returncode'] == 0 for x in runs) else 'FAIL',
              'runs': runs, 'helper_sha256': sha((B/'transaction.py').read_bytes()),
              'production_mutations': 0, 'model_calls': 0, 'independent_acceptance': False}
    (out/'result.json').write_text(json.dumps(result, indent=2, sort_keys=True)+'\n')
    if result['status'] != 'PASS': raise SystemExit(1)
    if args.freeze:
        manifest_path = B/'MANIFEST.json'
        if manifest_path.exists(): raise ValueError('ALREADY_FROZEN')
        paths = [p for p in B.iterdir() if p.is_file() and p.name != 'MANIFEST.json']
        paths.extend(p for p in out.iterdir() if p.is_file())
        manifest = {'schema_version': 'repair2_transaction_control_frozen_v1',
            'status': 'CANDIDATE_ONLY_MAIN_OWNS_DEPLOYMENT',
            'files': [{'path': str(p.relative_to(B)), 'sha256': sha(p.read_bytes()), 'bytes': p.stat().st_size}
                      for p in sorted(paths)], 'production_mutations': 0}
        raw = (json.dumps(manifest, indent=2, sort_keys=True)+'\n').encode()
        manifest_path.write_bytes(raw)
        result['manifest_sha256'] = sha(raw)
    print(json.dumps({'result_path': str(out/'result.json'), **result}))


if __name__ == '__main__':
    main()
