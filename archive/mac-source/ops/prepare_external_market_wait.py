#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path('/opt/quant-fabric')
BACKUP = ROOT / '08_backups' / 'CODEX-EXTERNAL-MARKET-METADATA-WAIT-20260817T052000Z'
FILES = [
    ROOT / '10_scripts' / 'strategy_family_candidate_engine.py',
    ROOT / '10_scripts' / 'strategy_family_proposer.py',
]


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    BACKUP.mkdir(parents=True, exist_ok=True)
    pre = BACKUP / 'preimage'
    rows = []
    for path in FILES:
        rel = path.relative_to(ROOT)
        target = pre / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        rows.append({'path': str(path), 'backup_path': str(target), 'relative_path': str(rel), 'sha256': digest(path), 'size': path.stat().st_size})
    stamp = datetime.now(timezone.utc).isoformat()
    dry = {
        'event': 'codex_dry_run',
        'created_at': stamp,
        'scope': 'classify external Binance market metadata failure as governed wait',
        'files': [str(x) for x in FILES],
        'no_actions': ['no append-only rewrite', 'no task/result/evidence mutation', 'no trading or authorization change', 'no retry while HTTP 451 persists'],
        'abort_if': ['py_compile failure', 'topology mismatch', 'changed file preimage hash', 'sealed OOS access'],
        'rollback': str(BACKUP / 'rollback.sh'),
    }
    (BACKUP / 'DRY_RUN.json').write_text(json.dumps(dry, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    (BACKUP / 'preimage.json').write_text(json.dumps({'created_at': stamp, 'append_only_untouched': True, 'files': rows}, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'backup': str(BACKUP), 'files': rows}, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
