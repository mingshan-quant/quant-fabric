#!/usr/bin/env python3
"""Capture finished resolution diagnostics without executing them again."""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--session', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    expected = {'69551': ('resolve-failure-command.json', 1),
                '38433': ('policy-pointer-command.json', 0),
                '93232': ('migration-shape-command.json', 0),
                '11846': ('next-custody-command.json', 0),
                '71917': ('live-resolver-condition-command.json', 0)}
    found = {key: [] for key in expected}
    with args.session.open('rb') as stream:
        stream.seek(0, 2)
        start = max(0, stream.tell() - 4000000)
        stream.seek(start)
        raw = stream.read(4000000)
    if start:
        raw = raw.partition(b'\n')[2]
    for line in raw.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        payload = row.get('payload', {})
        item = payload.get('item', {})
        key = str(item.get('process_id'))
        if (row.get('type') == 'event_msg' and payload.get('type') == 'item_completed'
                and item.get('type') == 'CommandExecution' and key in expected):
            found[key].append(row)
    records = []
    args.destination.mkdir(parents=True, exist_ok=True)
    for key, (name, exit_code) in expected.items():
        if not found[key] and (args.destination / name).is_file():
            prior = json.loads((args.destination / name).read_bytes())
            if str(prior.get('payload', {}).get('item', {}).get('process_id')) == key:
                found[key].append(prior)
        if len(found[key]) != 1 or found[key][0]['payload']['item'].get('exit_code') != exit_code:
            raise ValueError('finished_command_identity_or_exit:' + key)
        row = found[key][0]
        if key == '69551' and 'consumer_migration:policy_and_effects' not in row['payload']['item'].get('stdout', ''):
            raise ValueError('expected_failure_missing')
        if key == '11846':
            rows = [json.loads(line) for line in row['payload']['item'].get('stdout', '').splitlines()
                    if line.startswith('{')]
            if (len(rows) != 1 or rows[0].get('trigger') != 'Mac_original_integration'
                    or rows[0].get('deliveries', [{}])[0].get('delivery_identity') !=
                    'a69d9dcc8b6e16a69ff7514538fcfab0e62ad2cceb64431ba225a3f8cc491b41'):
                raise ValueError('actual_custody_command_binding')
        body = (json.dumps(row, ensure_ascii=False, indent=2) + '\n').encode()
        target = args.destination / name
        if target.exists() and target.read_bytes() != body:
            raise ValueError('evidence_conflict:' + name)
        if not target.exists():
            target.write_bytes(body)
        records.append(dict(path=name, bytes=len(body), sha256=hashlib.sha256(body).hexdigest(),
                            original_exit_code=exit_code, completed_at_utc=row['timestamp']))
    index = dict(schema='source24-existing-resolution-failure-custody/1', files=records,
                 new_execution=False, formal_acceptance=False, paid_calls=0, Worker_runs=0,
                 request002_release=False, status='SOURCE_CLOSURE_PASS_RESOLVE_FAIL')
    body = (json.dumps(index, sort_keys=True, indent=2) + '\n').encode()
    target = args.destination / 'resolve-failure-index.json'
    if target.exists() and target.read_bytes() != body:
        old = json.loads(target.read_bytes())
        if old.get('files') != records[:3] or any(old.get(k) != v for k, v in index.items() if k != 'files'):
            raise ValueError('index_conflict')
        target.write_bytes(body)
    elif not target.exists():
        target.write_bytes(body)
    print(json.dumps(index, sort_keys=True))


if __name__ == '__main__':
    main()
