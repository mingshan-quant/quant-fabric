#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/v7_r2_research_supply_20260714/phase2_root_activation"
ROOT_FILE="$ROOT/00_root_seed/distributed_quant_self_operating_root_v7.txt"
POINTER="$ROOT/00_root_seed/current_root_package.json"
MIRROR="$ROOT/00_root_seed/distributed_quant_self_operating_root_v7.bilingual.zh-CN.txt"
SYNC="$ROOT/10_scripts/v7_root_bilingual_sync.py"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"

atomic_restore() {
  local source=$1 target=$2 mode=${3:-0644}
  local temporary
  temporary=$(mktemp "$(dirname "$target")/.${target##*/}.rollback.XXXXXX")
  install -m "$mode" "$source" "$temporary"
  sync "$temporary"
  mv -f "$temporary" "$target"
}

sha256sum -c "$BACKUP/SHA256SUMS.preimage"
atomic_restore "$BACKUP/preimage/distributed_quant_self_operating_root_v7.txt" "$ROOT_FILE" 0644
atomic_restore "$BACKUP/preimage/current_root_package.json" "$POINTER" 0644
atomic_restore "$BACKUP/preimage/distributed_quant_self_operating_root_v7.bilingual.zh-CN.txt" "$MIRROR" 0644
atomic_restore "$BACKUP/preimage/v7_root_bilingual_sync.py" "$SYNC" 0755
"$PY" -m py_compile "$SYNC"
"$PY" "$SYNC" --check
echo "PHASE2_ROLLED_BACK_TO_V7_R1"
