#!/usr/bin/env python3
"""Explain a preserved real failure; not a repaired resolver or acceptance."""
import argparse
import hashlib
import json
from pathlib import Path


def observation(path):
    raw = path.read_bytes()
    event = json.loads(raw)
    rows = [json.loads(line) for line in event['payload']['item']['stdout'].splitlines()
            if line.startswith('{')]
    if len(rows) != 1:
        raise ValueError('unique_observation')
    return rows[0], hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    value, source_sha = observation(args.directory / 'migration-shape-command.json')
    fields = {'schema_version', 'policy', 'policy_id', 'original_descriptors',
              'replacement_descriptors', 'original_source_pins', 'replacement_source_pins',
              'effects', 'source_authority', 'prior_rejection'}
    conditions = dict(exact_scope_fields=set(value['scope_keys']) == fields,
                      same_schema=value['scope_schema'] == value['wrapper_schema'],
                      same_policy_reference=value['policy'] == value['actual_policy'],
                      same_policy_id=value['policy_id'] == value['actual_policy_id'],
                      transport_effects_branch=value['wrapper_schema'] ==
                      'research_supply_consumer_migration_v4_initial_transport')
    if conditions != dict(exact_scope_fields=True, same_schema=True,
                          same_policy_reference=False, same_policy_id=True,
                          transport_effects_branch=True):
        raise ValueError('counterexample_changed')
    failure = json.loads((args.directory / 'resolve-failure-command.json').read_bytes())
    if failure['payload']['item']['exit_code'] != 1:
        raise ValueError('actual_failure_exit')
    print(json.dumps(dict(schema='source24-preserved-policy-reference-counterexample/1',
        observation_sha256=source_sha, actual_resolution_exit_code=1, conditions=conditions,
        same_common_values=all(value['policy'][k] == v for k, v in value['actual_policy'].items()),
        extra_scope_policy_fields=sorted(set(value['policy']) - set(value['actual_policy'])),
        extra_values={'bytes': value['policy']['bytes']}, live_migration_reference=value['pointer_reference'],
        interpretation='Exact reference shape rejects matching path/hash with bytes metadata.',
        next_layers_not_proven='Later descriptors, source binding and signature still need applicable review.',
        production_change=False, candidate_fix_tested=False, formal_acceptance=False,
        Worker_runs=0, paid_calls=0, request002_release=False), sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
