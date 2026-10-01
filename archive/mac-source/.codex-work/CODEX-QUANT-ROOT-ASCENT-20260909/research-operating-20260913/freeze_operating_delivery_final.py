"""Freeze exact runtime snapshots and register custody, never sign acceptance."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import sys
import urllib.request

B = Path(__file__).resolve().parent
D, R, F = B.parent, Path('/opt/quant-fabric'), B / 'frozen'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def reference(p, role):
    assert p.is_file() and not p.is_symlink(), str(p)
    return {'path': str(p), 'sha256': sha(p), 'bytes': p.stat().st_size, 'role': role}


def save(p, value):
    with p.open('x') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write('\n')


def main():
    for k, v in {'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}.items():
        assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + k, timeout=3).read().decode().strip() == v
    assert sha(R / '00_root_seed/current_root_package.json') == 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
    previous = D / 'continuation-20260913/frozen/delivery-manifest.json'
    original = D / 'integrated-20260912/frozen/delivery-manifest.json'
    assert sha(previous) == '05e841fd4816a733159673d522dbdf12c2cd5c6ec2ee1e38bfb78f55126d9f1b'
    assert sha(original) == '7d06d9cc7150ea4d83405df7d3cea0a1efb0807a5d5c3c053df24853ed75664e'
    facts = json.loads((B / 'delivery-facts-final.json').read_bytes())
    assert not facts['independent_acceptance'] and not facts['whole_mission_complete']
    identity = json.loads((B / 'final-deployment-identity.json').read_bytes())
    evidence = []
    for row in facts['evidence']:
        p = Path(row['path'])
        assert p.is_relative_to(B) and sha(p) == row['sha256']
        evidence.append(reference(p, row['role']))
    latest_proposal = B / 'final-proposal/revisions/20260913T044409966412Z/manifest.json'
    assert sha(latest_proposal) == '247a6c47520828de4404efd66a426a247328d1690f8b7c0ec6120750d38d0005'
    evidence.append(reference(latest_proposal, 'LATEST_DISABLED_PROPOSAL_WITH_ACTUAL_PRIVATE_PUBLICATION_READBACK'))
    for name in ('api-gate-reload-receipt.json', 'api-private-reload-receipt.json'):
        native, normalized = B / name, B / 'transport-normalized' / name
        assert json.loads(native.read_bytes()) == json.loads(normalized.read_bytes())
        evidence.append(reference(native, 'NATIVE_HUB_RECEIPT_BYTES_NORMALIZED_COPY_SEMANTICALLY_EQUAL_ONLY'))
    F.mkdir(exist_ok=False)
    deployed = []
    for row in identity['deployed']:
        p = Path(row['path'])
        assert p.is_relative_to(R) and sha(p) == row['sha256']
        dest = F / 'sources' / p.relative_to(R)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dest)
        deployed.append({**reference(p, 'DEPLOYED_RUNTIME_SHA256'), 'frozen_path': str(dest)})
    for name in ('DELIVERY.md', 'ACCEPTANCE-DELTA.md', 'delivery-facts.json', 'runtime-final.json', 'remaining-conditions.json', 'final-deployment-identity.json'):
        source = 'delivery-facts-final.json' if name == 'delivery-facts.json' else name
        shutil.copyfile(B / source, F / name)
    manifest = {
        'manifest_id': 'QF-20260913-RESEARCH-OPERATING-CLOSURE-R1',
        'task_id': D.name, 'builder': 'OpenAI Codex',
        'registry_role': 'CURRENT_FROZEN_DELIVERY', 'immutable_delivery_manifest': True,
        'created_at': datetime.now(timezone.utc).isoformat(),
        'status': 'SCOPED_BUILDER_DELIVERY_FORMAL_ACCEPTANCE_AND_GOVERNANCE_OPEN',
        'active_root_sha256': facts['authority']['active_root_sha256'],
        'independent_acceptance': False,
        'parent_delivery': reference(previous, 'PRESERVED_OLD_FROZEN_DELIVERY'),
        'older_original': reference(original, 'PRESERVED_ORIGINAL_SCOPE'),
        'supersede_semantics': 'Implementation and truthful consumer successor only. Preserve old failures, economic results, sealed reports and valid independent sub-conclusions. No budget, research REOPEN or formal acceptance created.',
        'criteria_authority': 'Original Mission and accepted SOP/frozen standards; ACCEPTANCE-DELTA is navigation, not Builder-defined ratification',
        'files': [reference(p, 'FROZEN_BUILDER_ARTIFACT') for p in sorted(F.rglob('*')) if p.is_file()],
        'deployed_runtime': deployed, 'evidence_references': evidence,
    }
    save(F / 'delivery-manifest.json', manifest)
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
    matches = [x for x in state['deliveries'] if x.get('manifest_path') == str(F / 'delivery-manifest.json')]
    assert len(matches) == 1 and matches[0]['canonical_accepted'] is False
    receipt = {'at': datetime.now(timezone.utc).isoformat(),
               'manifest': reference(F / 'delivery-manifest.json', 'FROZEN_DELIVERY_MANIFEST'),
               'delivery': reference(F / 'delivery-facts.json', 'BUILDER_FACTS'),
               'registry_discovery': matches[0], 'qualified_review_claimed': False,
               'acceptance_consumed': False, 'acceptance_key_accessed': False,
               'previous_manifest_unchanged': sha(previous), 'original_manifest_unchanged': sha(original)}
    save(B / 'frozen-receipt.json', receipt)
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
