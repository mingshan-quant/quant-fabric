"""Freeze the tested nonactive release and preserve exact bounded delivery proofs."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from inspect_hub import identity
from paths import BASE as B, FINAL, OLD, COMMIT, allocated_bytes


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        while block := stream.read(1024*1024):
            h.update(block)
    return h.hexdigest()


def write(name, data):
    p = B/name
    assert not p.exists()
    with p.open('x') as out:
        out.write(json.dumps(data, indent=2)+'\n');out.flush();os.fsync(out.fileno())
    p.chmod(0o400)
    return p


identity();os.umask(0o077)
assert (FINAL.parent/'hermes-agent').resolve()==OLD
assert not (B/'frozen-manifest.json').exists()
for name in ('finalstage1', 'finalfunctional1', 'finalupstream1', 'coldstore1'):
    row = json.loads((B/(name+'.json')).read_text())
    assert row['exit_code']==0 and row['stop_reason'] is None
before = json.loads((B/'before.json').read_text())
after = json.loads(subprocess.check_output([str(OLD/'venv/bin/python'), '-B', str(B/'inspect_hub.py')], text=True))
write('after.json', after)
assert before['link']==after['link'] and before['service']['MainPID']==after['service']['MainPID']
assert before['critical_hashes']==after['critical_hashes'], 'Concurrent production changes require reconciliation before freeze'
source = json.loads((B/'provenance.json').read_text())
assert source['commit']==COMMIT
assert subprocess.check_output(['git', '-C', str(FINAL), 'rev-parse', 'HEAD'], text=True).strip()==COMMIT
assert not subprocess.check_output(['git', '-C', str(FINAL), 'status', '--porcelain=v1', '--untracked-files=no'], text=True).strip()
for name, value in source['source_files'].items():
    assert sha(FINAL/name)==value, name

# This environment was never active. Exact pre-delete identities remain auditable.
saved = B/'staging-venv'
assert saved.is_dir() and not saved.is_symlink()
retired = []
for path in sorted(saved.rglob('*')):
    if path.is_symlink():
        retired.append(dict(path=str(path.relative_to(B)), symlink=os.readlink(path)))
    elif path.is_file():
        retired.append(dict(path=str(path.relative_to(B)), bytes=path.stat().st_size, sha256=sha(path)))
retirement = write('staging-venv-retirement.json', dict(reason='Final-path venv rebuilt from identical pins and behavior-tested; never active',
    active_pointer=str((FINAL.parent/'hermes-agent').resolve()), replacement=str(FINAL/'venv'),
    consumer_checks=['final-stage.json editable and shebang identity', 'native functional and upstream tests on final release',
                     'transaction.py target is final release', 'staging source no longer exists'], files=retired))
free_before = os.statvfs(B).f_bavail*os.statvfs(B).f_frsize
shutil.rmtree(saved)
free_after = os.statvfs(B).f_bavail*os.statvfs(B).f_frsize
write('retirement-receipt.json', dict(retirement_manifest_sha256=sha(retirement), path=str(saved), removed=True,
    filesystem_available_before=free_before, filesystem_available_after=free_after,
    caveat='Filesystem delta includes concurrent host writes; hardlinked dependency bytes remain in final venv/cache'))

venv = []
for path in sorted((FINAL/'venv').rglob('*')):
    if path.is_symlink():
        venv.append(dict(path=str(path.relative_to(FINAL)), symlink=os.readlink(path)))
    elif path.is_file():
        venv.append(dict(path=str(path.relative_to(FINAL)), bytes=path.stat().st_size, sha256=sha(path)))
write('final-environment-manifest.json', dict(final_release=str(FINAL), files=venv,
    base_python=str((FINAL/'venv/bin/python').resolve()), base_python_sha256=sha((FINAL/'venv/bin/python').resolve())))
upstream = json.loads((B/'final-upstream-tests1/results.json').read_text())
counts = {k:sum(r['counts'][k] for r in upstream) for k in ('tests','failures','errors','skipped')}
functional = json.loads((B/'final-functional-tests1/results.json').read_text())
cold = json.loads((B/'cold-store-tests1/results.json').read_text())
write('delivery.json', dict(mission='QF-20260912-INTEGRATED-ASCENT-R1', scope='BOUNDED_HERMES_STABLE_CANDIDATE',
    status='CANDIDATE_READY_FOR_MAIN_INTEGRATION_NOT_ACCEPTED', utc=datetime.now(timezone.utc).isoformat(),
    final_release=str(FINAL), commit=COMMIT, version='0.21.2', tag='v2026.9.11',
    active_runtime_unchanged=True, active_pid=after['service']['MainPID'],
    final_environment_identity='final-stage.json', source_provenance='provenance.json',
    tests=dict(upstream=counts, functional_checks=len(functional), cold_store_checks=len(cold),
               additional_test_expansion='STOPPED_AT_MAIN_REQUEST_AFTER_OBJECTIVE_PROOF'),
    scoped_resource_allocated_bytes=allocated_bytes(), resource_budget_bytes=1500000000, concurrency=1,
    commands=dict(transaction=str(B/'transaction.py'), integration=str(B/'INTEGRATION.md')),
    integration_order=['main drain/interlock/stop only Hermes', 'main Flash commit with separate preimage',
        'prepare post-Flash cold snapshot and native init/code CAS', 'main held start and live smoke', 'main controlled release'],
    rollback='Pre-business-release quiesced rollback only; refuses later writes; upgrade-only retains post-Flash config',
    preimage='Production preimage not taken by sidecar; main prepare takes exact current private cold snapshot; accepted baseline retained',
    exclusions='Archives/cache/runtime controls/transient pending approvals excluded, not deleted; pending messages block prepare',
    unresolved=['8 native permission tests skipped as root', 'Main actual held startup/live QQ/cron/production-state migration still required',
                'Post-start writes require reconciled recovery, not snapshot rewind', 'Qualified independent acceptance not performed'],
    live_provider_calls=0, live_qq_test_messages=0, independent_acceptance=False, economic_evidence_delta=0))
files = []
for p in sorted(B.rglob('*')):
    if not p.is_file() or p.is_symlink():continue
    rel = p.relative_to(B)
    # Include test raw commands/logs/receipts; private fixture snapshots stay directly locatable.
    if rel.parts[0] in ('cache', 'tmp', 'build-home', 'migration-home') or p.name.endswith('.lock'):
        continue
    if len(rel.parts)>1 and rel.parts[0] not in ('final-functional-tests1', 'final-upstream-tests1', 'cold-store-tests1', 'maintenance-tests1'):
        continue
    if 'private' in p.name or 'preimage' in rel.parts or 'failed-generation' in rel.parts or 'home' in rel.parts or 'hermes' in rel.parts:
        continue
    if p.suffix not in ('.py','.sh','.md','.json','.log','.xml','.txt'):
        continue
    files.append(dict(path=str(rel), bytes=p.stat().st_size, sha256=sha(p)))
manifest = write('frozen-manifest.json', dict(utc=datetime.now(timezone.utc).isoformat(), final_release=str(FINAL),
    commit=COMMIT, source_manifest='provenance.json', environment_manifest='final-environment-manifest.json', files=files,
    mutation_rule='Successor only; do not overwrite the frozen candidate to manufacture acceptance'))
receipt = write('frozen-receipt.json', dict(manifest=str(manifest), sha256=sha(manifest),
    delivery_sha256=sha(B/'delivery.json'), verification='All listed files and pinned source rehashed before freeze',
    active_changes_performed=False, acceptance='NOT_PERFORMED'))
print(receipt.read_text())
