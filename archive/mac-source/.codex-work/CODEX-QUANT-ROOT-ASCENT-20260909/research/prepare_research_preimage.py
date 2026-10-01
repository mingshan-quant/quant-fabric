import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
MISSION = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
DEST = MISSION / 'preimage-research'
PATHS = ['10_scripts/observer_candidate_bridge.py', '10_scripts/hypothesis_execution_gate.py',
         '10_scripts/safe_task_ingestion.py', '10_scripts/research_program_controller.py',
         '09_configs/research_artifact_bindings_v1.json', '09_configs/research_programs_v1.json',
         '14_ledgers/research_artifact_publication_state.json',
         '11_packages/deterministic_validator_metadata_contract_registry_v1.json']


def main():
    DEST.mkdir(exist_ok=False)
    records = []
    for relative in PATHS:
        source = ROOT / relative
        record = {'path': relative, 'existed': source.exists()}
        if source.exists():
            target = DEST / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            record.update(sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                          bytes=target.stat().st_size, mode=source.stat().st_mode & 0o777)
        records.append(record)
    result = {'created_at': datetime.now(timezone.utc).isoformat(), 'files': records,
              'rollback_rule': 'Restore code after current tasks terminal; disable program registry; never erase new tasks, outcomes, immutable input revisions or canonical history. Shared publication registries must merge/reconcile rather than overwrite concurrent additions.'}
    path = DEST / 'manifest.json'
    with path.open('x') as handle:
        json.dump(result, handle, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    print(json.dumps({'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}))


if __name__ == '__main__':
    main()
