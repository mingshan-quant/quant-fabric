"""Record final immutable input checks and seal only disjoint reviewer outputs."""
from datetime import datetime, timezone
import hashlib
import json

import review_driver as D

def main():
    current = D.hashes()
    initial = json.loads((D.HERE / 'rerun.json').read_bytes())
    assert current == initial['before'] == initial['after'], 'FROZEN_R7_R8_DRIFT'
    (D.HERE / 'hashes.json').write_text(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(),
        frozen_inputs=current, same_as_before_tests=True, live_main_refs_verified=False), indent=2, sort_keys=True) + '\n')
    files = sorted(p for p in D.HERE.iterdir() if p.is_file() and p.name != 'REVIEW_SHA256SUMS')
    rows = [hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.name for p in files]
    (D.HERE / 'REVIEW_SHA256SUMS').write_text('\n'.join(rows) + '\n')
    print(json.dumps(dict(r8_inventory_sha=current['r8']['inventory_sha256'],
        r8_files=len(current['r8']['files']), r8_input_files=len(current['r8_inputs']['files']),
        r7_files=len(current['r7']['files']), review_files=len(files), all_hashes_match=True,
        review_sha256=hashlib.sha256((D.HERE / 'REVIEW_SHA256SUMS').read_bytes()).hexdigest()), indent=2))

if __name__ == '__main__':
    main()
