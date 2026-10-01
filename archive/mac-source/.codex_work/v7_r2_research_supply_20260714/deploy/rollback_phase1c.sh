#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BUNDLE=$ROOT/08_backups/v7_r2_research_supply_20260714
SOURCE=$BUNDLE/phase1c_preimage/v7_market_opportunity_engine.py
TARGET=$ROOT/10_scripts/v7_market_opportunity_engine.py
LOCK=/run/lock/quant-fabric-v7-r2-deploy.lock
PY=$ROOT/06_services/cloud-hub-api/venv/bin/python
BEFORE=94fc3fe5d6599ee278b9dce8578f42d95c58f2520542e00ba4c01d285f32d559
AFTER=871edb990a62f69f9526060ccdd0d6899a991443884935e6a315869f9f674c1a

exec 9>"$LOCK"
flock -n 9 || { echo "DEPLOY_LOCK_BUSY" >&2; exit 20; }
test -f "$BUNDLE/phase1c_applied.json"
test "$(sha256sum "$TARGET" | awk '{print $1}')" = "$AFTER"
test "$(sha256sum "$SOURCE" | awk '{print $1}')" = "$BEFORE"
cp -a "$SOURCE" "$TARGET"
test "$(sha256sum "$TARGET" | awk '{print $1}')" = "$BEFORE"
"$PY" -m py_compile "$TARGET"
printf '%s\n' 'ROLLBACK_PHASE1C_PASS'
