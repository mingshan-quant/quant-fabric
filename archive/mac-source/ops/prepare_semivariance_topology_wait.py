#!/usr/bin/env python3
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil

ROOT = Path('/opt/quant-fabric')

def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()

stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
backup = ROOT / '08_backups' / f'CODEX-SEMIVARIANCE-TOPOLOGY-DATA-WAIT-{stamp}'
preimage = backup / 'preimage'
preimage.mkdir(parents=True, exist_ok=False)
paths = [
    ROOT / '10_scripts/strategy_family_candidate_engine.py',
    ROOT / '10_scripts/strategy_family_proposer.py',
    ROOT / '10_scripts/strategy_research_frontend.py',
    ROOT / '11_packages/strategy_family_candidates/bnb_semivariance_shock_reversal_v1.contract.json',
    ROOT / '11_packages/strategy_family_candidates/strategy_family_recipe_catalog.json',
    ROOT / '14_ledgers/strategy_family_candidate_state.json',
    ROOT / '14_ledgers/strategy_hypothesis_supply_state.json',
    ROOT / '14_ledgers/strategy_research_frontend_state.json',
]
items = []
for source in paths:
    destination = preimage / source.relative_to(ROOT)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    items.append({
        'path': str(source),
        'preimage': str(destination),
        'sha256_before': sha256(source),
        'size_before': source.stat().st_size,
    })

created_at = datetime.now(timezone.utc).isoformat()
dry_run = {
    'event': 'CODEX_DRY_RUN',
    'created_at': created_at,
    'operation': 'active_topology_worker_target_and_oos_data_wait_semantics',
    'scope': 'research_only_no_live_no_deploy',
    'targets': [str(path) for path in paths],
    'expected_effect': [
        'migrate only active non-terminal candidate resource owner from retired local-02 to active local-01',
        'preserve artifact, economic mechanism, semantic lineage, windows, cost model, and sealed OOS identity',
        'park missing OOS data as OOS_DATA_CONTINUITY_WAIT',
        'match superseded task contracts without replaying or rewriting append-only history',
    ],
    'failure_conditions': [
        'artifact hash drift',
        'contract missing or semantic drift',
        'active topology has no worker',
        'append-only ledger write failure',
    ],
    'rollback': 'rollback_topology_data_wait.sh restores code/contract/catalog; derived state restore is opt-in; append-only history is never rewritten',
    'preimage_items': items,
}
(backup / 'DRY_RUN.json').write_text(json.dumps(dry_run, ensure_ascii=False, indent=2) + '\n')
(backup / 'preimage.json').write_text(json.dumps({'event': 'preimage', 'created_at': created_at, 'items': items}, ensure_ascii=False, indent=2) + '\n')
(backup / 'SHA256SUMS.before').write_text(''.join(f"{item['sha256_before']}  {item['path']}\n" for item in items))

rollback = f'''#!/usr/bin/env bash
set -euo pipefail
ROOT=/opt/quant-fabric
BACKUP={backup}
RESTORE_DERIVED=0
if [[ "${{1:-}}" == "--restore-derived" ]]; then RESTORE_DERIVED=1; fi
python3.11 - "$ROOT" "$BACKUP" "$RESTORE_DERIVED" <<'PY'
from pathlib import Path
import shutil
import sys
root = Path(sys.argv[1])
backup = Path(sys.argv[2])
restore_derived = bool(int(sys.argv[3]))
for source in (backup / "preimage").rglob("*"):
    if not source.is_file():
        continue
    relative = source.relative_to(backup / "preimage")
    is_code = relative.parts[:2] == ("10_scripts",)
    is_contract = relative.parts[:2] == ("11_packages", "strategy_family_candidates") and relative.name in {{"bnb_semivariance_shock_reversal_v1.contract.json", "strategy_family_recipe_catalog.json"}}
    if not is_code and not is_contract and not restore_derived:
        continue
    destination = root / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
print("RESTORED_CODE_CONTRACT_CATALOG", "derived" if restore_derived else "code_only")
PY
'''
(backup / 'rollback_topology_data_wait.sh').write_text(rollback)
os.chmod(backup / 'rollback_topology_data_wait.sh', 0o750)
print(json.dumps({'backup': str(backup), 'items': items}, ensure_ascii=False, indent=2))
