"""Deterministic receipt checks and timing attribution; no acceptance claims."""
from collections import Counter
from pathlib import Path
import hashlib
import json

BASE = Path(__file__).resolve().parent
PACKAGE = BASE / 'handoff-material-r9-20260929'


def main():
    snapshot = json.loads((PACKAGE / 'snapshot.json').read_bytes())
    for row in snapshot['sources']:
        data = (PACKAGE / row['member']).read_bytes()
        assert len(data) == row['bytes']
        assert hashlib.sha256(data).hexdigest() == row['sha256']
    stdout = list(PACKAGE.rglob('stdout.raw'))
    assert len(stdout) == 1
    rows = [json.loads(line) for line in stdout[0].read_bytes().splitlines()]
    start = rows[0]['timestamp']
    searches = [row for row in rows if row['type'] == 'tool_result' and row.get('name') == 'search_files']
    first_calls = [row for row in rows if row['type'] == 'tool_use' and row.get('name') == 'search_files']
    intervals = sorted((row['timestamp'] - row['duration_ms'], row['timestamp']) for row in searches)
    merged = []
    for lo, hi in intervals:
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    correction = next(PACKAGE.rglob('correction.json'))
    value = json.loads(correction.read_bytes())
    result = rows[-1]
    assert result['type'] == 'result'
    out = {
        'schema': 'builder_native_custody_diagnostic_v1',
        'source_manifest_count': len(snapshot['sources']),
        'source_mismatches': 0,
        'session_id': result['session_id'],
        'native_event_exit_code': result['exit_code'],
        'observed_execution': snapshot['native_execution'],
        'native_event_error': result.get('error'),
        'event_counts': dict(Counter(row['type'] for row in rows)),
        'search_call_count': len(searches),
        'search_nonoverlap_ms': sum(hi - lo for lo, hi in merged),
        'first_three_search_end_ms': searches[2]['timestamp'] - start,
        'first_search_inputs': [row['input'] for row in first_calls[:3]],
        'correction_sha256': hashlib.sha256(correction.read_bytes()).hexdigest(),
        'correction_timestamp_valid': value['at_utc'] != '@AT_UTC@',
        'qualification_independently_reexecuted_by_hermes': False,
        'not_acceptance': True,
        'not_allocation': True,
        'no_new_economic_result': True,
        'next_invocation_requirement': 'Exact absolute source paths and bounded deterministic indexes; do not repeat global source discovery',
        'token_usage': 'UNKNOWN; Interrupted event reports zero, not proof of zero spend',
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
