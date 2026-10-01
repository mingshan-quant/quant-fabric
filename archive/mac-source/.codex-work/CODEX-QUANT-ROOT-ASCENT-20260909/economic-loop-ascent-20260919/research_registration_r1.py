"""Register frozen metadata and preview the existing ingestion path, not enqueue."""
import argparse
import copy
import json
import sys
import tempfile
from pathlib import Path

from program_activation import ROOT, BASE, REGISTRY, candidate, checked, encoded, frozen, lock, replace_checked, sha


def merge(current, incoming, producer):
    if (current.get('schema_version') != producer.CONTRACT_REGISTRY_SCHEMA
            or incoming.get('schema_version') != producer.CONTRACT_REGISTRY_SCHEMA
            or current.get('contract_hash_algorithm') != producer.CONTRACT_HASH_ALGORITHM
            or incoming.get('contract_hash_algorithm') != producer.CONTRACT_HASH_ALGORITHM):
        raise ValueError('metadata_registry_schema')
    result = copy.deepcopy(current)
    additions = []
    for row in incoming['entries']:
        contract = row['execution_contract']
        if not producer.contract_matches(row, contract):
            raise ValueError('metadata_contract_identity')
        key = (row['candidate_id'], row['strategy_contract_sha256'])
        matches = [r for r in result['entries'] if (r.get('candidate_id'), r.get('strategy_contract_sha256')) == key]
        if matches and matches != [row]:
            raise ValueError('metadata_registration_conflict')
        if not matches:
            result['entries'].append(row)
            additions.append(key[0])
    return result, additions


def preview(plan, merged, controller, ingestion, gate, observer):
    program = json.loads(checked(ROOT, plan['program']).read_bytes())
    before = (ROOT / REGISTRY).read_bytes()
    proposed = json.loads(candidate(before, plan))
    old_load = controller.load
    old_metadata_path = ingestion.VALIDATOR_METADATA_REGISTRY
    old_refresh = gate.load_or_refresh
    controller.load = lambda path: proposed if Path(path) == ROOT / REGISTRY else old_load(path)
    try:
        with tempfile.TemporaryDirectory(prefix='qf-research-preflight-') as directory:
            path = Path(directory) / 'metadata.json'
            path.write_bytes(encoded(merged))
            ingestion.VALIDATOR_METADATA_REGISTRY = path
            registries = gate.build_registries(write=False)
            gate.load_or_refresh = lambda: registries
            selection, _ = controller.program_runtime(program, ROOT)
            if selection['status'] != 'READY':
                raise ValueError('program_not_ready:' + selection['status'])
            task = controller.build_task(program, selection, ROOT)
            hypothesis = gate.annotate_task(task)
            result = ingestion.ingest_tasks([task], source='observer_candidate_bridge_v2',
                protect_hot=True, dry_run=True, write_evidence=False,
                payload_label='economic-loop-20260919-registration-preview',
                capacity_budget=observer.trusted_program_capacity_budget([task]))
            return {'hypothesis_gate': hypothesis, 'ingestion': result,
                    'task_id': task['task_id'], 'task_sha256': sha(encoded(task)),
                    'canonical_write': False, 'task_enqueued': False}
    finally:
        controller.load = old_load
        ingestion.VALIDATOR_METADATA_REGISTRY = old_metadata_path
        gate.load_or_refresh = old_refresh


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply-metadata', action='store_true')
    parser.add_argument('--plan', type=Path, required=True)
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / '10_scripts'))
    import deterministic_validator_metadata_artifact_producer as producer
    import research_program_controller as controller
    import safe_task_ingestion as ingestion
    import hypothesis_execution_gate as gate
    import observer_candidate_bridge as observer
    plan = json.loads(args.plan.read_bytes())
    incoming_path = BASE / 'research-input/metadata-registry-entries.json'
    incoming = json.loads(incoming_path.read_bytes())
    with lock(Path('/run/lock/quant-fabric-research-observer.lock')), lock(producer.LOCK_PATH):
        before = producer.CONTRACT_REGISTRY.read_bytes()
        current = json.loads(before)
        merged, additions = merge(current, incoming, producer)
        for row in incoming['entries']:
            checked(ROOT, {'path': row['raw_artifact_path'], 'sha256': row['raw_artifact_sha256']})
            checked(ROOT, {'path': '11_packages/' + row['execution_contract']['bundle_filename'],
                           'sha256': row['execution_contract']['bundle_sha256']})
        result = preview(plan, merged, controller, ingestion, gate, observer)
        result.update(metadata_additions=additions, metadata_before_sha256=sha(before),
                      incoming_sha256=sha(incoming_path.read_bytes()), metadata_write=False)
        manifest = result['ingestion']['manifest']
        if manifest['errors'] or manifest['skipped'] or len(manifest['ingested']) != 1:
            print(json.dumps(result, ensure_ascii=False))
            raise SystemExit(2)
        if args.apply_metadata:
            directory = BASE / 'metadata-registration'
            frozen(directory / 'registry.preimage.json', before)
            after = encoded(merged)
            frozen(directory / 'registry.successor.json', after)
            replace_checked(producer.CONTRACT_REGISTRY, before, after)
            for row in incoming['entries']:
                actual = ingestion.lookup_deterministic_validator_metadata_contract(row['candidate_id'], row['strategy_contract_sha256'])
                if actual != row['execution_contract']:
                    replace_checked(producer.CONTRACT_REGISTRY, after, before)
                    raise ValueError('registered_metadata_readback_failed')
            result.update(metadata_write=True, metadata_after_sha256=sha(after))
            frozen(directory / 'receipt.json', encoded(result))
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
