#!/usr/bin/env python3
"""Preserve bounded, finished read-only observations; never rerun a probe."""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--session', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    expected = {'25476': 'next-custody-live-readback-command.json',
                '52577': 'engineering-config-resource-command.json',
                '84074': 'governance-parent-reference-command.json',
                '72464': 'governance-parent-limits-command.json'}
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
    for key, name in expected.items():
        if len(found[key]) != 1 or found[key][0]['payload']['item'].get('exit_code') != 0:
            raise ValueError('exact_finished_readback:' + key)
        row = found[key][0]
        body = (json.dumps(row, ensure_ascii=False, indent=2) + '\n').encode()
        target = args.destination / name
        if target.exists() and target.read_bytes() != body:
            raise ValueError('evidence_conflict')
        if not target.exists():
            target.write_bytes(body)
        records.append(dict(path=name, bytes=len(body), sha256=hashlib.sha256(body).hexdigest(),
                            completed_at_utc=row['timestamp']))
    result = dict(schema='source24-finished-bounded-readback-custody/1', files=records,
                  new_execution=False, new_grant=False, paid_calls=0, Worker_runs=0,
                  formal_acceptance=False, request002_release=False)
    body = (json.dumps(result, sort_keys=True, indent=2) + '\n').encode()
    target = args.destination / 'finished-readbacks-index.json'
    if target.exists() and target.read_bytes() != body:
        raise ValueError('index_conflict')
    if not target.exists():
        target.write_bytes(body)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
