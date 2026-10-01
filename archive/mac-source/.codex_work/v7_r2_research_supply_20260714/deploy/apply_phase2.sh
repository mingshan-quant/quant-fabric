#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/v7_r2_research_supply_20260714/phase2_root_activation"
INCOMING="$ROOT/08_backups/v7_r2_research_supply_20260714/incoming_phase2"
ROOT_FILE="$ROOT/00_root_seed/distributed_quant_self_operating_root_v7.txt"
POINTER="$ROOT/00_root_seed/current_root_package.json"
MIRROR="$ROOT/00_root_seed/distributed_quant_self_operating_root_v7.bilingual.zh-CN.txt"
SYNC="$ROOT/10_scripts/v7_root_bilingual_sync.py"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
EXPECTED_OLD_ROOT=a3a61237789e4b986e4fea010811ad4fae6d86f3508d0bdefd08ecc0b70d3197
EXPECTED_OLD_POINTER=35423dbe282814dee5876a764e921d5a5b47b62877279ac7756263be0bf62e5a
EXPECTED_NEW_ROOT=af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b
EXPECTED_PACKAGE=1d8a3b08f40d836cb91edc4e037531647450a1f8396a23a4d9cda91014e744c6

sha() { sha256sum "$1" | awk '{print $1}'; }
atomic_install() {
  local source=$1 target=$2 mode=${3:-0644}
  local temporary
  temporary=$(mktemp "$(dirname "$target")/.${target##*/}.XXXXXX")
  install -m "$mode" "$source" "$temporary"
  sync "$temporary"
  mv -f "$temporary" "$target"
}

[[ $(sha "$ROOT_FILE") == "$EXPECTED_OLD_ROOT" ]] || {
  echo "ABORT: active root pre-image drift" >&2
  exit 20
}
[[ $(sha "$POINTER") == "$EXPECTED_OLD_POINTER" ]] || {
  echo "ABORT: active pointer pre-image drift" >&2
  exit 21
}
[[ $(sha "$INCOMING/distributed_quant_self_operating_root_v7.txt") == "$EXPECTED_NEW_ROOT" ]] || {
  echo "ABORT: incoming root hash mismatch" >&2
  exit 22
}

for unit in cloud-hub-api.service quant-fabric-self-operating-daemon.service \
  hermes-gateway-cloud-hub.service hermes-dashboard-cloud-hub.service crond.service; do
  [[ $(systemctl is-active "$unit") == active ]] || {
    echo "ABORT: $unit is not active" >&2
    exit 23
  }
done

ROOT="$ROOT" EXPECTED_PACKAGE="$EXPECTED_PACKAGE" "$PY" - <<'PY'
import json
import os
from pathlib import Path

root = Path(os.environ["ROOT"])
expected_package = os.environ["EXPECTED_PACKAGE"]


def tail_rows(path, max_bytes=64 * 1024 * 1024):
    with path.open("rb") as handle:
        size = handle.seek(0, os.SEEK_END)
        start = max(0, size - max_bytes)
        handle.seek(start)
        payload = handle.read()
    lines = payload.splitlines()
    if start and lines:
        lines = lines[1:]
    for line in lines:
        try:
            row = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(row, dict):
            yield row


state = json.loads((root / "14_ledgers/latest_node_state.json").read_text())
for node_id in ("local-01", "local-02"):
    node = state.get("workers", {}).get(node_id, {})
    checks = {
        "version": node.get("worker_version") == "1.1.23.34",
        "package": node.get("package_hash") == expected_package,
        "capability": "informative_pair_data_bridge_v1123_34" in (node.get("capabilities") or []),
        "idle": not node.get("current_task"),
    }
    if not all(checks.values()):
        raise SystemExit(f"ABORT: worker activation precondition {node_id}: {checks}")

task_seen = False
result_seen = False
task_id = ""
for row in tail_rows(root / "14_ledgers/tasks.jsonl"):
    params = row.get("params") or {}
    if params.get("candidate_id") != "bnb_cross_asset_residual_momentum_v1":
        continue
    pairs = params.get("pairs") or []
    data_pairs = params.get("data_pairs") or []
    if (
        row.get("target_node") == "local-02"
        and pairs == ["BNB/USDT:USDT"]
        and set(data_pairs) == {"BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT"}
        and (row.get("research_only") is True or params.get("research_only") is True)
        and (row.get("live_forbidden") is True or params.get("live_forbidden") is True)
        and (row.get("deploy_forbidden") is True or params.get("deploy_forbidden") is True)
    ):
        task_seen = True
        task_id = str(row.get("task_id") or task_id)
if task_id:
    for row in tail_rows(root / "14_ledgers/results.jsonl"):
        if row.get("task_id") == task_id and row.get("status") in {"success", "completed", "partial", "failed"}:
            result_seen = True
if not task_seen:
    raise SystemExit("ABORT: no naturally generated cross-asset residual task proof")
if not result_seen:
    raise SystemExit("ABORT: task exists but no canonical result proof yet")
PY

mkdir -p "$BACKUP/preimage"
cp -a "$ROOT_FILE" "$BACKUP/preimage/distributed_quant_self_operating_root_v7.txt"
cp -a "$POINTER" "$BACKUP/preimage/current_root_package.json"
cp -a "$MIRROR" "$BACKUP/preimage/distributed_quant_self_operating_root_v7.bilingual.zh-CN.txt"
cp -a "$SYNC" "$BACKUP/preimage/v7_root_bilingual_sync.py"
sha256sum "$BACKUP"/preimage/* > "$BACKUP/SHA256SUMS.preimage"

"$PY" -m py_compile "$INCOMING/v7_root_bilingual_sync.py"
atomic_install "$INCOMING/distributed_quant_self_operating_root_v7.txt" "$ROOT_FILE" 0644
atomic_install "$INCOMING/v7_root_bilingual_sync.py" "$SYNC" 0755

ROOT="$ROOT" POINTER="$POINTER" EXPECTED_NEW_ROOT="$EXPECTED_NEW_ROOT" \
EXPECTED_OLD_ROOT="$EXPECTED_OLD_ROOT" EXPECTED_OLD_POINTER="$EXPECTED_OLD_POINTER" \
EXPECTED_PACKAGE="$EXPECTED_PACKAGE" BACKUP="$BACKUP" "$PY" - <<'PY'
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

pointer_path = Path(os.environ["POINTER"])
pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
now = datetime.now(timezone.utc).isoformat()
pointer.update({
    "version": "V7.0",
    "current_root_package_version": "V7.0",
    "status": "active_root_package",
    "review_revision": "V7.0-R2-20260714",
    "sha256": os.environ["EXPECTED_NEW_ROOT"],
    "landed_at": now,
    "updated_at": now,
    "reviewed_at": now,
    "previous_version": "V7.0-R1-20260713",
    "previous_root_path": str(Path(os.environ["BACKUP"]) / "preimage/distributed_quant_self_operating_root_v7.txt"),
    "previous_root_sha256": os.environ["EXPECTED_OLD_ROOT"],
    "previous_pointer_sha256": os.environ["EXPECTED_OLD_POINTER"],
    "rollback_path": str(Path(os.environ["BACKUP"]).parent / "rollback_phase2.sh"),
    "source_manifest": "/opt/quant-fabric/04_reports/v7_r2_research_supply_manifest_20260714.json",
    "migration_report": "/opt/quant-fabric/04_reports/v7_r2_research_supply_engineering_report_20260714.md",
    "review_report": "/opt/quant-fabric/04_reports/v7_r2_research_supply_engineering_report_20260714.md",
    "desktop_copy": "/Users/dengmingshan/Desktop/分布式量化协作组_自组织运营根包V7.0-R2正式落盘运行版_中英对照_20260714.txt",
})
pointer["activation_preconditions"]["workers"] = {
    "versions": ["1.1.23.34"],
    "package_hashes": [os.environ["EXPECTED_PACKAGE"]],
}
pointer["activation_preconditions"]["active_tasks"] = 0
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

"$PY" "$SYNC" --write > "$BACKUP/bilingual_sync_write.json"

ROOT="$ROOT" POINTER="$POINTER" MIRROR="$MIRROR" "$PY" - <<'PY'
import hashlib
import json
import os
import tempfile
from pathlib import Path

pointer_path = Path(os.environ["POINTER"])
mirror = Path(os.environ["MIRROR"])
pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
pointer["human_review_mirror_sha256"] = hashlib.sha256(mirror.read_bytes()).hexdigest()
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

"$PY" "$SYNC" --check > "$BACKUP/bilingual_sync_check.json"
sha256sum "$ROOT_FILE" "$POINTER" "$MIRROR" "$SYNC" > "$BACKUP/SHA256SUMS.after"
"$PY" - <<'PY' > "$BACKUP/phase2_applied.json"
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

paths = [
    Path("/opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v7.txt"),
    Path("/opt/quant-fabric/00_root_seed/current_root_package.json"),
    Path("/opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v7.bilingual.zh-CN.txt"),
    Path("/opt/quant-fabric/10_scripts/v7_root_bilingual_sync.py"),
]
print(json.dumps({
    "event": "v7_r2_root_activation",
    "status": "APPLIED",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "files": [{"path": str(p), "size": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in paths],
    "trading_boundary": "unchanged",
}, ensure_ascii=False, indent=2))
PY

echo "PHASE2_APPLIED"
cat "$BACKUP/phase2_applied.json"
