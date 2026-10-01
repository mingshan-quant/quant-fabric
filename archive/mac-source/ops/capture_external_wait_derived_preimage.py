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
    ROOT / '14_ledgers' / 'strategy_family_candidate_state.json',
    ROOT / '14_ledgers' / 'strategy_hypothesis_supply_state.json',
    ROOT / '14_ledgers' / 'strategy_research_frontend_state.json',
    ROOT / '14_ledgers' / 'research_opportunity_compiler_state.json',
]

def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def main() -> None:
    target = BACKUP / 'derived_preimage'
    rows = []
    for path in FILES:
        rel = path.relative_to(ROOT)
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, out)
        rows.append({'path': str(path), 'backup_path': str(out), 'relative_path': str(rel), 'sha256': sha(path), 'size': path.stat().st_size})
    payload = {'created_at': datetime.now(timezone.utc).isoformat(), 'append_only_untouched': True, 'files': rows}
    (BACKUP / 'derived_preimage.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))

if __name__ == '__main__':
    main()
