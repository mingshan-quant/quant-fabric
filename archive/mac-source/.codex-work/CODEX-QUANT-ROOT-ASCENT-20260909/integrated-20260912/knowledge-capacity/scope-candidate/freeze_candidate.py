import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

base = Path(__file__).resolve().parent
env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(base))
results = []
for args in [ ['test_scope_candidate', '-v'],
              ['discover', '-s', str(base.parents[2]/'monitor-daily-20260911/tests'), '-p', 'test_reporting.py', '-q'] ]:
    p = subprocess.run([sys.executable, '-B', '-m', 'unittest', *args], cwd=base, env=env, text=True, capture_output=True)
    results.append(dict(args=args, exit_code=p.returncode, stdout=p.stdout, stderr=p.stderr))
with (base/'tests.json').open('x') as out:
    json.dump(results, out, indent=2)
diff = subprocess.check_output(['git', 'diff', '--', '*.py'], cwd=base)
with (base/'candidate.patch').open('xb') as out:
    out.write(diff)
files = [base/name for name in ['reporting_snapshot.py', 'operating_report.py', 'daily_control_plane.py',
    'test_scope_candidate.py', 'INTEGRATION.md', 'tests.json', 'candidate.patch', 'freeze_candidate.py']]
files += sorted((base/'preimage').glob('*.py'))
manifest = dict(created_at=datetime.now(timezone.utc).isoformat(), status='LOCAL_CANDIDATE_NO_DEPLOY',
    mission='CODEX-QUANT-ROOT-ASCENT-20260909', branch='codex/bounded-report-scope',
    base_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=base,text=True).strip(),
    tests_ok=all(r['exit_code']==0 for r in results),
    files=[dict(path=str(p.relative_to(base)), bytes=p.stat().st_size, sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in files])
with (base/'manifest.json').open('x') as out:
    json.dump(manifest, out, indent=2)
print(json.dumps({'tests_ok': manifest['tests_ok'], 'manifest_sha256': hashlib.sha256((base/'manifest.json').read_bytes()).hexdigest()}))
if not manifest['tests_ok']:
    raise SystemExit(1)
