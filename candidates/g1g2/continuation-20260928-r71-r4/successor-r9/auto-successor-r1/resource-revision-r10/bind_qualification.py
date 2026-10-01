"""Transport a genuine consumed qualification, never create a signature."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE = BASE / 'resource-revision-r10'
MANIFEST = BASE / 'finite-migration-r10/review-r10/manifest.json'
MANIFEST_PIN = '343eba8a119a2a6f15170cf684834171716f157c2f04956ba69305e1899dd66e'


def raw(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('bounded_physical_reference')
    return path.read_bytes()


def ref(path):
    return dict(path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(raw(path)).hexdigest())


def freeze(path, value):
    data = (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + '\n').encode()
    if path.exists():
        if raw(path) != data:
            raise ValueError('immutable_qualification_binding_conflict')
    else:
        with path.open('xb') as stream:
            stream.write(data)


def main():
    if ref(MANIFEST)['sha256'] != MANIFEST_PIN:
        raise ValueError('frozen_manifest_changed')
    ledger = ROOT / '14_ledgers/canonical_delivery_registry.jsonl'
    if ledger.stat().st_size > 134217728:
        raise ValueError('bounded_registry_scan')
    matches = []
    with ledger.open('rb') as stream:
        while True:
            line = stream.readline(1048577)
            if not line:
                break
            if len(line) > 1048576:
                raise ValueError('registry_line_bound')
            if MANIFEST_PIN.encode() not in line:
                continue
            row = json.loads(line)
            if row.get('manifest_sha256') == MANIFEST_PIN and row.get('canonical_accepted') is True:
                matches.append(row)
    if len(matches) != 1:
        raise ValueError('exact_consumed_qualification_missing_or_ambiguous')
    row = matches[0]
    signature = Path(row['acceptance_evidence_path'])
    if not signature.is_relative_to(ROOT / '15_hub_acceptance'):
        raise ValueError('signature_custody_path')
    value = json.loads(raw(signature))
    if (ref(signature)['sha256'] != row['acceptance_evidence_sha256']
            or value.get('reviewed_by') != 'cloud-hub-01 / Hermes'
            or value.get('manifest_sha256') != MANIFEST_PIN
            or value.get('delivery_identity') != row['delivery_identity']):
        raise ValueError('actual_signature_subject_binding')
    row_path = HERE / 'eligibility-canonical-row.json'
    freeze(row_path, row)
    envelope = dict(schema_version='research_supply_migration_acceptance_v1',
        signature=ref(signature), registry_readback=ref(row_path))
    binding = HERE / 'eligibility-binding.json'
    freeze(binding, envelope)
    sys.path.insert(0, str(MANIFEST.parent.parent))
    spec = importlib.util.spec_from_file_location('qualified_original_deployer', MANIFEST.parent.parent / 'deploy_accepted.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scope = json.loads(raw(MANIFEST.parent / 'consumer_migration_scope.json'))
    module.trusted_acceptance(binding, ref(binding)['sha256'], scope)
    print(json.dumps(dict(binding=ref(binding), signature=ref(signature),
        canonical_event=row['event_id'], builder_signed=False)))


if __name__ == '__main__':
    main()
