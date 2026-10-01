"""Freeze this scoped successor and register discovery, never acceptance."""
import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import sys
import urllib.request

B = Path(__file__).resolve().parent
R = Path('/opt/quant-fabric')
D = B.parent
F = B / 'frozen'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def ref(p, role):
    assert p.is_file() and not p.is_symlink(), str(p)
    return {'path': str(p), 'sha256': sha(p), 'bytes': p.stat().st_size, 'role': role}


def write(p, body):
    with p.open('x') as out:
        json.dump(body, out, ensure_ascii=False, indent=2)
        out.write('\n')


def main():
    assert B == R / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/paired-readiness-20260913'
    for k, v in {'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}.items():
        assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + k, timeout=3).read().decode().strip() == v
    assert sha(R / '00_root_seed/current_root_package.json') == 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
    parent = D / 'research-operating-20260913/frozen/delivery-manifest.json'
    assert sha(parent) == 'bc5f1a19560fc5fe4fc6ae6d3aff561bca9aafb8d720ccb2bd52ce433d16efc7'
    facts = json.loads((B / 'delivery-facts.json').read_bytes())
    identity = json.loads((B / facts['runtime_receipt']).read_bytes())
    assert identity['stored_original_cross_claim_recovery'] == 'VERIFIED_SAME_ORIGINAL_NO_RECALCULATION'
    assert identity['new_economic_tasks'] == [] and identity['research_dispatch_gate']['blockers'] == []
    evidence = []
    for row in facts['evidence']:
        p = B / row['relative_path']
        assert p.resolve().is_relative_to(B) and sha(p) == row['sha256'], str(p)
        evidence.append(ref(p, row['role']))
    recovery = B / 'worker/post-activation-recovery/README.md'
    assert recovery.is_file(), 'Recovery procedure must be complete before freeze'
    F.mkdir(exist_ok=False)
    deployed = []
    for row in identity['deployed']:
        p = Path(row['path'])
        assert p.is_relative_to(R) and sha(p) == row['sha256'], str(p)
        dest = F / 'sources' / p.relative_to(R)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dest)
        deployed.append({**ref(p, 'DEPLOYED_RUNTIME_SHA256'), 'frozen_path': str(dest)})
    for row in (identity['worker_manifest'], identity['worker_archive']):
        assert sha(Path(row['path'])) == row['sha256']
    for name in ('DELIVERY.md', 'ACCEPTANCE-DELTA.md', 'delivery-facts.json'):
        shutil.copyfile(B / name, F / name)
    manifest = {
        'manifest_id': 'QF-20260913-PAIRED-ENGINE-READINESS-CLOSURE-R1', 'task_id': D.name,
        'builder': 'OpenAI Codex', 'registry_role': 'CURRENT_FROZEN_DELIVERY',
        'immutable_delivery_manifest': True, 'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'status': 'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE', 'engineering_status': 'READY_FOR_GOVERNANCE',
        'independent_acceptance': False, 'whole_mission_complete': False,
        'active_root_sha256': identity['root']['sha256'], 'parent_delivery': ref(parent, 'PRESERVED_OLD_FROZEN_DELIVERY'),
        'criteria_authority': 'Original Mission, SOP-2.12 and received continuation; navigation does not replace frozen acceptance criteria',
        'supersede_semantics': 'Scoped implementation successor; original artifacts, failed update097 and Hermes diagnosis preserved. No economic allocation, REOPEN, acceptance or historical rewrite.',
        'files': [ref(p, 'FROZEN_BUILDER_ARTIFACT') for p in sorted(F.rglob('*')) if p.is_file()],
        'deployed_runtime': deployed, 'worker_manifest': identity['worker_manifest'], 'worker_archive': identity['worker_archive'],
        'evidence_references': evidence,
    }
    write(F / 'delivery-manifest.json', manifest)
    for p in F.rglob('*'):
        if p.is_file():
            p.chmod(0o444)
    sys.path.insert(0, str(R / '10_scripts'))
    import canonical_delivery_registry as registry
    with registry.LOCK.open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = registry.read_jsonl(registry.LEDGER)
        changes = registry.discover_new({str(x.get('event_id') or '') for x in rows}, rows)
        state = registry.project(registry.read_jsonl(registry.LEDGER), changes)
        registry.atomic_json(registry.STATE, state)
        registry.atomic_json(registry.REPORT, state)
    matches = [r for r in state['deliveries'] if r.get('manifest_path') == str(F / 'delivery-manifest.json')]
    assert len(matches) == 1 and matches[0]['canonical_accepted'] is False
    receipt = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'manifest': ref(F / 'delivery-manifest.json', 'FROZEN_DELIVERY_MANIFEST'),
        'delivery': ref(F / 'delivery-facts.json', 'BUILDER_FACTS'),
        'registry_discovery': matches[0], 'qualified_review_claimed': False,
        'acceptance_consumed': False, 'acceptance_key_accessed': False,
        'previous_manifest_unchanged': sha(parent)}
    write(B / 'frozen-receipt.json', receipt)
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
