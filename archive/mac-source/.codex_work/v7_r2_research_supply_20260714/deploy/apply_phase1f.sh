#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/v7_r2_research_supply_20260714/phase1f_bounded_reader_audit"
SOURCE_DIR=${1:?source directory required}
PYTHON="$ROOT/06_services/cloud-hub-api/venv/bin/python"

install -d -m 0750 "$BACKUP/preimage" "$BACKUP/postimage"

for name in daily_report_v6.py v7_market_opportunity_engine.py; do
  cp -a "$ROOT/10_scripts/$name" "$BACKUP/preimage/$name"
  install -m 0755 "$SOURCE_DIR/$name" "$ROOT/10_scripts/$name"
  cp -a "$ROOT/10_scripts/$name" "$BACKUP/postimage/$name"
done

sha256sum "$BACKUP"/preimage/* > "$BACKUP/SHA256SUMS.preimage"
sha256sum "$BACKUP"/postimage/* > "$BACKUP/SHA256SUMS.postimage"

"$PYTHON" -m py_compile \
  "$ROOT/10_scripts/daily_report_v6.py" \
  "$ROOT/10_scripts/v7_market_opportunity_engine.py"
"$PYTHON" "$ROOT/10_scripts/ledger_reader_audit.py" > "$BACKUP/ledger_reader_audit.stdout.json"

"$PYTHON" - "$BACKUP" <<'PY'
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

backup = Path(sys.argv[1])
report = json.loads(Path("/opt/quant-fabric/04_reports/ledger_reader_audit_latest.json").read_text(encoding="utf-8"))
if report.get("blocking_reader_count") != 0:
    raise SystemExit("ledger reader blockers remain")
receipt = {
    "event": "v7_r2_phase1f_bounded_reader_audit_applied",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "business_logic_changed": False,
    "audit_false_positives_closed": [
        "/opt/quant-fabric/10_scripts/daily_report_v6.py",
        "/opt/quant-fabric/10_scripts/v7_market_opportunity_engine.py",
    ],
    "blocking_reader_count": report.get("blocking_reader_count"),
    "reader_apply_ready": report.get("reader_apply_ready"),
    "compactor_decision": report.get("compactor_decision"),
    "rollback": "/opt/quant-fabric/08_backups/v7_r2_research_supply_20260714/rollback_phase1f.sh",
}
(backup / "phase1f_applied.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY
