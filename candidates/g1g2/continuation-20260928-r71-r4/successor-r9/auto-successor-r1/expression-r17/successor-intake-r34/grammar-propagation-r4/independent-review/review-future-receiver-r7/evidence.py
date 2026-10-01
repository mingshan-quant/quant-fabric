"""Hash inventory only, with retained artifacts explicitly not live evidence."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import review_driver as D


def verify_inventory(path, relative_to):
    rows = []
    for line in path.read_text().splitlines():
        expected, relative = line.split('  ', 1)
        source = Path(relative) if Path(relative).is_absolute() else relative_to / relative
        actual = hashlib.sha256(source.read_bytes()).hexdigest()
        rows.append(dict(path=str(source), expected=expected, actual=actual, match=expected == actual))
    assert all(r['match'] for r in rows), rows
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest(), count=len(rows), files=rows)


def main():
    base = D.TARGET.parent
    r34 = base.parent
    retained_path = r34 / 'receiver-freeze-r2/manifest.json'
    retained = json.loads(retained_path.read_bytes())
    deadline = retained['receiver_operating_config']['expires_at']
    upper = retained['receiver_operating_resource']['upper_config']
    assert datetime.fromisoformat(deadline) == datetime.fromisoformat('2026-10-02T07:27:28.466267Z'), deadline
    assert upper['sha256'] == 'a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e'
    report = dict(at=datetime.now(timezone.utc).isoformat(), r7=D.hashes(),
        referenced_inputs=verify_inventory(D.TARGET / 'SOURCE_INPUT_SHA256SUMS', D.TARGET),
        r6=verify_inventory(base / 'future-receiver-r6/SHA256SUMS', base / 'future-receiver-r6'),
        r5=verify_inventory(base / 'future-receiver-r5/SHA256SUMS', base / 'future-receiver-r5'),
        retained_original_manifest=dict(path=str(retained_path), sha256=hashlib.sha256(retained_path.read_bytes()).hexdigest(),
            deadline=deadline, upper=upper,
            original_upper_backup_present_in_local_mirror=(r34 / 'receiver-freeze-r2/active-config.preimage.json').exists(),
            live_evidence=False),
        live_hub_checked=False, current_main_source_n_and_receipts_checked=False,
        scope='R7 delta and directly referenced retained inputs; no full repository audit')
    (D.HERE / 'hashes.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(r7_inventory_sha=report['r7']['inventory_sha256'], r7_files=len(report['r7']['files']),
        referenced_inputs=report['referenced_inputs']['count'], r6_files=report['r6']['count'],
        r5_files=report['r5']['count'], all_hashes_match=True, deadline=deadline,
        retained_manifest_sha=report['retained_original_manifest']['sha256'],
        original_upper_backup_present_in_local_mirror=report['retained_original_manifest']['original_upper_backup_present_in_local_mirror']), indent=2))


if __name__ == '__main__':
    main()
