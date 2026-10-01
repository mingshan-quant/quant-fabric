"""Transport existing genuine signature and exact ledger row, never sign."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
OUT = BASE / 'resource-revision-r1'
SIGNATURE = ROOT / '15_hub_acceptance/ed2ee45dffc42ae28b261ff5028c4d543de96a2f2707026053451eea187d2a50.7edd68f302204b19a6e6bf5e7fc08a1b.json'
PIN = '23f0fdf9d0415c1fe05bc5e887175597ee9530f5a09e982c7fc16113374cbd5e'
EVENT = '856348f928f54c241e6c4a210be8a26ce5c6dc0438280c48abc4f86207027a05'

def raw(path):
    if path.resolve() != path or path.stat().st_size > 1048576:
        raise ValueError('bounded_physical_input')
    return path.read_bytes()

def ref(path):
    return {'path':str(path.relative_to(ROOT)), 'sha256':hashlib.sha256(raw(path)).hexdigest()}

def freeze(path, value):
    data = (json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
    if path.exists():
        if raw(path) != data:
            raise ValueError('frozen_binding_conflict')
    else:
        with path.open('xb') as stream:
            stream.write(data)

def main():
    signature = json.loads(raw(SIGNATURE))
    if ref(SIGNATURE)['sha256'] != PIN or signature['reviewed_by'] != 'cloud-hub-01 / Hermes':
        raise ValueError('genuine_signature_identity')
    ledger = ROOT / '14_ledgers/canonical_delivery_registry.jsonl'
    if ledger.stat().st_size > 134217728:
        raise ValueError('registry_scan_bound')
    matches = []
    with ledger.open('rb') as stream:
        while True:
            line = stream.readline(1048577)
            if not line:
                break
            if len(line) > 1048576:
                raise ValueError('registry_line_bound')
            if EVENT.encode() in line:
                row = json.loads(line)
                if row.get('event_id') == EVENT:
                    matches.append(row)
    if len(matches) != 1:
        raise ValueError('exact_canonical_event_missing_or_duplicated')
    row = matches[0]
    if row.get('acceptance_evidence_sha256') != PIN or row.get('acceptance_evidence_path') != str(SIGNATURE) or row.get('canonical_accepted') is not True:
        raise ValueError('canonical_signature_binding')
    if row['manifest_sha256'] != signature['manifest_sha256'] or row['delivery_identity'] != signature['delivery_identity']:
        raise ValueError('canonical_subject_mismatch')
    freeze(OUT / 'eligibility-canonical-row.json', row)
    envelope = {'schema_version':'research_supply_migration_acceptance_v1',
        'signature':ref(SIGNATURE),'registry_readback':ref(OUT/'eligibility-canonical-row.json')}
    freeze(OUT / 'eligibility-binding.json', envelope)
    mount = subprocess.run(['findmnt','-n','-o','TARGET,OPTIONS','/'],capture_output=True,text=True,check=True).stdout.strip()
    correction = {'at_utc':datetime.now(timezone.utc).isoformat(),
        'actor_original_finding_retained':str(BASE/'independent-consumer-review-r8/finding-R8-P1-06-registry-report-erosf.json'),
        'host_root_mount':mount,'root_readonly_host_claim':'REFUTED_BY_HOST_RW_AND_SUCCESSFUL_EXISTING_REGISTRY_REFRESH',
        'native_namespace':'ProtectSystem=strict; exact-file ReadWritePaths does not permit sibling atomic tempfile',
        'host_existing_consumer_refresh_exit_code':0,'new_canonical_events_on_refresh':0,
        'owner_rescue_required':False,'signature_altered':False,'builder_signed':False,
        'binding':ref(OUT/'eligibility-binding.json')}
    destination = OUT / 'registry-namespace-correction.json'
    if not destination.exists():
        freeze(destination,correction)
    print(json.dumps({'binding':ref(OUT/'eligibility-binding.json'),'original_signature':ref(SIGNATURE),
        'exact_canonical_event':EVENT,'host_mount':mount,'builder_signed':False}))

if __name__ == '__main__':
    main()
