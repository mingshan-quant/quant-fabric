"""Main-only append registration; no program activation or canonical task writes."""
import argparse
import copy
import fcntl
import json
from pathlib import Path
import sys
from strategy_compatibility import V6, sha


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected-registry-sha256", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    root = Path('/opt/quant-fabric')
    sys.path.insert(0, str(root / '10_scripts'))
    import research_artifact_revision_producer as producer
    output = root / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/strategy-compat' / V6
    additions = json.loads((output / 'source_binding_additions.json').read_text())
    registry = root / '09_configs/research_artifact_bindings_v1.json'
    with producer.LOCK_PATH.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        before = registry.read_bytes()
        if sha(before) != args.expected_registry_sha256:
            raise ValueError('source_binding_registry_cas')
        document = json.loads(before)
        old = copy.deepcopy(document['bindings'])
        existing = {b['binding_id']: b for b in old}
        for row in additions:
            if not row['binding_id'].startswith(V6 + '-'):
                raise ValueError('v6_binding_scope')
            if row['binding_id'] in existing and existing[row['binding_id']] != row:
                raise ValueError('existing_binding_conflict')
            if row['binding_id'] not in existing:
                document['bindings'].append(row)
        assert document['bindings'][:len(old)] == old
        if args.apply:
            producer.atomic_json(registry, document)
        print(json.dumps({'applied': args.apply, 'before_sha256': sha(before),
            'after_sha256': sha(registry.read_bytes()), 'activation': 'NOT_ACTIVATED'}))


if __name__ == '__main__':
    main()
