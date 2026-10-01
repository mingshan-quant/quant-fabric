#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/v7_r2_research_supply_20260714/phase1f_bounded_reader_audit"
PYTHON="$ROOT/06_services/cloud-hub-api/venv/bin/python"

sha256sum -c "$BACKUP/SHA256SUMS.preimage"
for name in daily_report_v6.py v7_market_opportunity_engine.py; do
  install -m 0755 "$BACKUP/preimage/$name" "$ROOT/10_scripts/$name"
done
"$PYTHON" -m py_compile \
  "$ROOT/10_scripts/daily_report_v6.py" \
  "$ROOT/10_scripts/v7_market_opportunity_engine.py"
"$PYTHON" "$ROOT/10_scripts/ledger_reader_audit.py" > "$BACKUP/ledger_reader_audit.rollback.stdout.json"
