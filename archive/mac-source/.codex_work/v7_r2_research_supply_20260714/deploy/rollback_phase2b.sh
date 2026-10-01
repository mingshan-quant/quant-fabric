#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/v7_r2_research_supply_20260714/phase2b_canonical_finalization"
POINTER="$ROOT/00_root_seed/current_root_package.json"

sha256sum -c "$BACKUP/SHA256SUMS.preimage"
temporary=$(mktemp "$(dirname "$POINTER")/.current_root_package.rollback.XXXXXX")
install -m 0644 "$BACKUP/preimage/current_root_package.json" "$temporary"
sync "$temporary"
mv -f "$temporary" "$POINTER"
echo "PHASE2B_POINTER_ROLLED_BACK_APPEND_ONLY_EVIDENCE_RETAINED"
