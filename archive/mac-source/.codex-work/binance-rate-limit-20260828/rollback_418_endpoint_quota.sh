#!/usr/bin/env bash
set -euo pipefail

ROOT="${QF_ROOT:-/opt/quant-fabric}"
BACKUP_DIR="$ROOT/08_backups/CODEX-BINANCE-FUTURES-418-ENDPOINT-QUOTA-AND-ATTRIBUTION-CLOSURE-20260828T024738Z"
SCRIPT_DIR="$ROOT/10_scripts"
LEDGER_DIR="$ROOT/14_ledgers"

install -m 0755 "$BACKUP_DIR/binance_rate_limit_guard.py" "$SCRIPT_DIR/binance_rate_limit_guard.py"
install -m 0755 "$BACKUP_DIR/v7_market_opportunity_engine.py" "$SCRIPT_DIR/v7_market_opportunity_engine.py"
install -m 0755 "$BACKUP_DIR/bnb_factory_stage3.py" "$SCRIPT_DIR/bnb_factory_stage3.py"
install -m 0644 "$BACKUP_DIR/binance_futures_rate_limit_state.json" "$LEDGER_DIR/binance_futures_rate_limit_state.json"
install -m 0644 "$BACKUP_DIR/usdm_microstructure_1h_state.json" "$LEDGER_DIR/usdm_microstructure_1h_state.json"

"$ROOT/06_services/cloud-hub-api/venv/bin/python" -m py_compile \
  "$SCRIPT_DIR/binance_rate_limit_guard.py" \
  "$SCRIPT_DIR/v7_market_opportunity_engine.py" \
  "$SCRIPT_DIR/bnb_factory_stage3.py"
printf '%s\n' 'rollback verification: py_compile PASS'
