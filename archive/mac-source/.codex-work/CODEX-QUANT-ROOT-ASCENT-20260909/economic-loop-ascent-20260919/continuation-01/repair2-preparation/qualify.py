"""Offline tests with append-only local evidence. No Hub/Worker/model access."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B = Path(__file__).resolve().parent


def main():
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out = B/'qualification'/stamp
    out.mkdir(parents=True)
    runs = []
    for name, flags in [('normal', []), ('optimized', ['-O'])]:
        cmd = [sys.executable, '-B'] + flags + ['-m', 'unittest', '-v', 'test_repair2']
        proc = subprocess.run(cmd, cwd=B, capture_output=True, timeout=60)
        for stream in ('stdout', 'stderr'):
            (out/(name + '.' + stream + '.txt')).write_bytes(getattr(proc, stream))
        runs.append({'name': name, 'command': cmd, 'returncode': proc.returncode,
                     'stderr_sha256': hashlib.sha256(proc.stderr).hexdigest()})
    result = {'schema_version': 'repair2_offline_qualification_v1', 'runs': runs,
        'status': 'PASS' if all(r['returncode'] == 0 for r in runs) else 'FAIL',
        'test_input_class': 'Actual immutable repair1 captures plus explicitly SYNTHETIC129 preflight',
        'production_actions': 0, 'model_calls': 0, 'formal_acceptance': False,
        'candidate_sha256': hashlib.sha256((B/'repair2.py').read_bytes()).hexdigest()}
    (out/'result.json').write_text(json.dumps(result, sort_keys=True, indent=2) + '\n')
    print(json.dumps({'path': str(out/'result.json'), **result}))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
