#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BASE="$ROOT/08_backups/v7_r2_research_supply_20260714"
BACKUP="$BASE/phase2b_canonical_finalization"
POINTER="$ROOT/00_root_seed/current_root_package.json"
ROOT_FILE="$ROOT/00_root_seed/distributed_quant_self_operating_root_v7.txt"
FINALIZER="$BASE/finalize_v7_r2.py"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
EXPECTED_POINTER=ffc17afaf16a1290f8ded0231f18f2a841c3fa7a877a924e0c92a142c467a7f0
EXPECTED_ROOT=af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b
EXPECTED_FINALIZER=bc44695e92d71d8e70d2eea7ae1e2485b9405dfdb6568fcce27b42b24b0753f3
BACKUP_READY=0

sha() { sha256sum "$1" | awk '{print $1}'; }
atomic_install() {
  local source=$1 target=$2 mode=${3:-0644}
  local temporary
  temporary=$(mktemp "$(dirname "$target")/.${target##*/}.XXXXXX")
  install -m "$mode" "$source" "$temporary"
  sync "$temporary"
  mv -f "$temporary" "$target"
}
restore_on_error() {
  local rc=$?
  if [[ $BACKUP_READY == 1 ]]; then
    atomic_install "$BACKUP/preimage/current_root_package.json" "$POINTER" 0644
  fi
  exit "$rc"
}
trap restore_on_error ERR

[[ $(sha "$POINTER") == "$EXPECTED_POINTER" ]] || {
  echo "ABORT: phase2 pointer drift" >&2
  exit 20
}
[[ $(sha "$ROOT_FILE") == "$EXPECTED_ROOT" ]] || {
  echo "ABORT: phase2 root drift" >&2
  exit 21
}
[[ $(sha "$FINALIZER") == "$EXPECTED_FINALIZER" ]] || {
  echo "ABORT: finalizer hash mismatch" >&2
  exit 22
}

mkdir -p "$BACKUP/preimage"
cp -a "$POINTER" "$BACKUP/preimage/current_root_package.json"
sha256sum "$BACKUP"/preimage/* > "$BACKUP/SHA256SUMS.preimage"
BACKUP_READY=1

ROOT="$ROOT" POINTER="$POINTER" EXPECTED_POINTER="$EXPECTED_POINTER" "$PY" - <<'PY'
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

pointer_path = Path(os.environ["POINTER"])
pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
now = datetime.now(timezone.utc).isoformat()
pointer.update({
    "source_manifest": "/opt/quant-fabric/04_reports/v7_r2_research_supply_final_manifest_20260714.json",
    "migration_report": "/opt/quant-fabric/04_reports/v7_r2_research_supply_final_report_20260714.md",
    "review_report": "/opt/quant-fabric/04_reports/v7_r2_research_supply_final_report_20260714.md",
    "canonical_smoke": "/opt/quant-fabric/04_reports/v7_r2_research_supply_final_smoke_20260714.json",
    "canonical_finalization_status": "FINAL",
    "finalization_preimage_pointer_sha256": os.environ["EXPECTED_POINTER"],
    "superseded_engineering_evidence_task_id": "codex-v7-r2-research-supply-canonical-20260714",
    "reviewed_at": now,
    "updated_at": now,
})
payload = (json.dumps(pointer, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
fd, temporary = tempfile.mkstemp(prefix=".current_root_package.", suffix=".tmp", dir=pointer_path.parent)
try:
    with os.fdopen(fd, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, pointer_path)
finally:
    try:
        os.unlink(temporary)
    except FileNotFoundError:
        pass
PY

"$PY" "$FINALIZER" > "$BACKUP/finalizer_output.json"

ROOT="$ROOT" POINTER="$POINTER" "$PY" - <<'PY'
import json
import os
from pathlib import Path

root = Path(os.environ["ROOT"])
pointer_path = Path(os.environ["POINTER"])
smoke_path = root / "04_reports/v7_r2_research_supply_final_smoke_20260714.json"
manifest_path = root / "04_reports/v7_r2_research_supply_final_manifest_20260714.json"
evidence_path = root / "03_evidence/inbox/2026-07-14_cloud-hub-01_v7_r2_research_supply_final_activation.json"
smoke = json.loads(smoke_path.read_text(encoding="utf-8"))
checks = smoke.get("checks") or {}
if not checks or not all(value is True for value in checks.values()):
    raise SystemExit(f"ABORT: canonical smoke failed: {checks}")
if not manifest_path.is_file() or not evidence_path.is_file():
    raise SystemExit("ABORT: canonical manifest or evidence missing")
index_seen = False
for line in (root / "14_ledgers/evidence_index.jsonl").open(encoding="utf-8", errors="replace"):
    if "codex-v7-r2-research-supply-final-20260714" in line:
        index_seen = True
if not index_seen:
    raise SystemExit("ABORT: canonical engineering evidence is not indexed")
pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
if pointer.get("canonical_finalization_status") != "FINAL":
    raise SystemExit("ABORT: pointer finalization state is not FINAL")
PY

sha256sum "$POINTER" "$ROOT_FILE" > "$BACKUP/SHA256SUMS.after"
"$PY" - <<'PY' > "$BACKUP/phase2b_applied.json"
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

pointer = Path("/opt/quant-fabric/00_root_seed/current_root_package.json")
print(json.dumps({
    "event": "v7_r2_canonical_finalization",
    "status": "APPLIED_AND_SMOKED",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "pointer_sha256": hashlib.sha256(pointer.read_bytes()).hexdigest(),
    "canonical_manifest": "/opt/quant-fabric/04_reports/v7_r2_research_supply_final_manifest_20260714.json",
    "canonical_smoke": "/opt/quant-fabric/04_reports/v7_r2_research_supply_final_smoke_20260714.json",
    "trading_boundary": "unchanged",
}, indent=2, sort_keys=True))
PY

trap - ERR
echo "PHASE2B_CANONICAL_FINALIZED"
