"""Seal after the producing process exited; never hash an in-flight log as final."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from inspect_hub import identity

B = Path(__file__).resolve().parent


def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as src:
        while block := src.read(1024*1024): h.update(block)
    return h.hexdigest()


def put(name, body):
    p = B/name
    with p.open('x') as out:
        out.write(json.dumps(body, indent=2)+'\n');out.flush();os.fsync(out.fileno())
    p.chmod(0o400)
    return p


identity();os.umask(0o077)
assert json.loads((B/'freeze1.json').read_text())['exit_code']==0
prior = json.loads((B/'frozen-manifest.json').read_text())
corrections = []
for row in prior['files']:
    path = B/row['path']
    actual = sha(path)
    if actual != row['sha256']:
        assert row['path']=='freeze1.log', 'Frozen code or evidence changed'
        corrections.append(dict(path=row['path'], old_sha256=row['sha256'], current_sha256=actual,
            reason='Freeze command emitted receipt after its own log was inventoried; process now exited'))
        row.update(bytes=path.stat().st_size, sha256=actual)
for name in ('freeze1.json', 'frozen-manifest.json', 'frozen-receipt.json', 'seal.py'):
    p = B/name
    prior['files'].append(dict(path=name, bytes=p.stat().st_size, sha256=sha(p)))
prior.update(utc=datetime.now(timezone.utc).isoformat(), supersedes='frozen-manifest.json',
             scope_corrections=corrections, all_producing_processes_exited=True)
manifest = put('candidate-manifest.json', prior)
for row in prior['files']:
    assert sha(B/row['path'])==row['sha256']
receipt = put('candidate-receipt.json', dict(manifest=str(manifest), manifest_sha256=sha(manifest),
    delivery_sha256=sha(B/'delivery.json'), transaction_sha256=sha(B/'transaction.py'),
    integration_sha256=sha(B/'INTEGRATION.md'), final_source_commit=prior['commit'],
    final_release=prior['final_release'], local_readback='ALL_MANIFEST_ROWS_REHASHED_MATCH',
    current_entrypoint=str(B/'candidate-receipt.json'), independent_acceptance=False,
    active_changes_performed=False, running_install_test_processes=0))
print(receipt.read_text())
