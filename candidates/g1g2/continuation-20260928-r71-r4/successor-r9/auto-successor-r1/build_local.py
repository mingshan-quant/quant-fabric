"""Freeze bounded candidate bytes and actual offline test output for transport."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

base = Path(__file__).resolve().parent
names = ['settlement_relay.py', 'settlement_runner.py', 'qualification_adapter.py',
         'observer_candidate_bridge.py', 'deploy.py', 'test_settlement_relay.py',
         'test_settlement_runner.py', 'test_qualification_adapter.py', 'test_deploy_recovery.py', 'host_smoke.py',
         'RECEIVED.md', 'RESEARCH_FEEDBACK.md', 'SSH_PATH_EVIDENCE.md',
         'independent-review.md', 'independent-review.json',
         'independent-review-r2.md', 'independent-review-r2.json',
         'independent-review-r3.md', 'independent-review-r3.json',
         'independent-review-r4.md', 'independent-review-r4.json']
for name in names:
    if not (base / name).is_file():
        raise SystemExit('Missing frozen input: ' + name)
run = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v',
                      'test_settlement_relay', 'test_settlement_runner', 'test_qualification_adapter',
                      'test_deploy_recovery'],
                     cwd=base, capture_output=True, timeout=90)
test = run.stdout + run.stderr
identity = hashlib.sha256(test).hexdigest()
path = base / ('builder-tests-' + identity[:16] + '.txt')
if not path.exists():
    path.write_bytes(test)
print(test[-1200:].decode(), flush=True)
if run.returncode:
    raise SystemExit(run.returncode)
names.append(path.name)
files = {name: (base / name).read_bytes() for name in names}
manifest = {'schema_version': 'settlement_receiver_candidate_v1',
            'at_utc': datetime.now(timezone.utc).isoformat(),
            'builder': 'OpenAI Codex', 'canonical_acceptance': False,
            'model': 'gpt-6-astra', 'reasoning': 'ultra',
            'files': {n: hashlib.sha256(b).hexdigest() for n, b in files.items()},
            'test_exit': run.returncode, 'test_result': path.name,
            'bytes': sum(map(len, files.values())), 'no_live_model_or_economic_calls_in_tests': True}
data = (json.dumps(manifest, sort_keys=True, indent=2) + '\n').encode()
pin = hashlib.sha256(data).hexdigest()
files['package-manifest.json'] = data
archive = base / ('settlement-candidate-' + pin[:16] + '.tar.gz')
with tarfile.open(archive, 'w:gz') as tar:
    for name, body in sorted(files.items()):
        info = tarfile.TarInfo(name)
        info.size = len(body)
        info.mode = 0o644
        info.mtime = 0
        tar.addfile(info, io.BytesIO(body))
print(json.dumps({'archive': str(archive), 'bytes': archive.stat().st_size,
                  'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(), 'manifest_sha256': pin}, indent=2))
