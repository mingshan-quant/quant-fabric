"""Create a successor bundle without changing the prior frozen manifests."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone

base = Path(__file__).resolve().parent
out = base/'final-label-correction'
out.mkdir(exist_ok=False)
names = ['reporting_snapshot.py', 'operating_report.py', 'daily_control_plane.py']
for name in names + ['test_scope_candidate.py', 'INTEGRATION.md', 'freeze_final.py']:
    shutil.copy2(base/name, out/name)
shutil.copytree(base/'preimage', out/'preimage')
env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(out))
results = []
for args in [['test_scope_candidate', '-v'], ['discover', '-s',
        str(base.parents[2]/'monitor-daily-20260911/tests'), '-p', 'test_reporting.py', '-q']]:
    result = subprocess.run([sys.executable, '-B', '-m', 'unittest', *args],
                            cwd=out, env=env, text=True, capture_output=True, timeout=60)
    results.append(dict(args=args, exit_code=result.returncode,
                        stdout=result.stdout, stderr=result.stderr))
(out/'tests.json').write_text(json.dumps(results, indent=2))
base_commit = '3d7b805'
(out/'candidate.patch').write_bytes(subprocess.check_output(
    ['git', 'diff', base_commit, '--', *names], cwd=base))
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
manifest = dict(created_at=datetime.now(timezone.utc).isoformat(),
    status='FROZEN_LOCAL_BUILDER_CANDIDATE_NO_DEPLOY',
    branch='codex/bounded-report-scope',
    supersedes_candidate_manifest_sha256=sha(base/'manifest.json'),
    base_commit=subprocess.check_output(['git','rev-parse',base_commit], cwd=base,text=True).strip(),
    delta='Human table uses history-source comparison label; JSON delta_1d unchanged.',
    tests_ok=all(r['exit_code'] == 0 for r in results),
    cas_files=[dict(path='/opt/quant-fabric/10_scripts/'+name,
        preimage_sha256=sha(out/'preimage'/name), candidate_sha256=sha(out/name)) for name in names],
    files=[dict(path=str(path.relative_to(out)), bytes=path.stat().st_size, sha256=sha(path))
        for path in sorted(out.rglob('*')) if path.is_file()])
(out/'manifest.json').write_text(json.dumps(manifest, indent=2))
print(json.dumps(dict(manifest_sha256=sha(out/'manifest.json'), tests_ok=manifest['tests_ok'],
                     cas_files=manifest['cas_files']), indent=2))
if not manifest['tests_ok']:
    raise SystemExit(1)
