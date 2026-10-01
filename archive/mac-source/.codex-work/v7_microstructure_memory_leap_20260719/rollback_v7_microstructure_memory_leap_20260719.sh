#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/codex_v7_microstructure_memory_leap_20260719_preimage"
SCRIPTS="$ROOT/10_scripts"
COLD="$ROOT/13_cold_archives/v7_microstructure_memory_leap_20260719"
PYTHON="$ROOT/06_services/cloud-hub-api/venv/bin/python"
API_MAIN="$ROOT/06_services/cloud-hub-api/main.py"

"$PYTHON" - <<'PY'
import json
from pathlib import Path

latest = {}
for raw in Path("/opt/quant-fabric/14_ledgers/tasks.jsonl").open(
    encoding="utf-8", errors="replace"
):
    try:
        row = json.loads(raw)
    except Exception:
        continue
    task_id = str(row.get("task_id") or "")
    if task_id:
        latest[task_id] = row
active = [
    {"task_id": task_id, "status": row.get("status")}
    for task_id, row in latest.items()
    if row.get("status") in {"claimed", "running"}
]
if active:
    raise SystemExit(f"rollback_refused_active_tasks={json.dumps(active)}")
PY

install -m 0644 "$BACKUP/v7_market_opportunity_engine.py" \
  "$SCRIPTS/v7_market_opportunity_engine.py"
install -m 0755 "$BACKUP/strategy_family_proposer.py" \
  "$SCRIPTS/strategy_family_proposer.py"
install -m 0755 "$BACKUP/strategy_research_frontend.py" \
  "$SCRIPTS/strategy_research_frontend.py"
install -m 0755 "$BACKUP/self_operating_daemon.py" \
  "$SCRIPTS/self_operating_daemon.py"
install -m 0755 "$BACKUP/daily_report_v6.py" \
  "$SCRIPTS/daily_report_v6.py"
install -m 0644 "$BACKUP/evidence_index_bnb_min_backtest_absorber.py" \
  "$SCRIPTS/evidence_index_bnb_min_backtest_absorber.py"
install -m 0644 "$BACKUP/cloud_hub_api_main.py" "$API_MAIN"

if [[ ! -e "$ROOT/14_ledgers/microstructure_research_funnel.json" ]]; then
  install -m 0644 "$COLD/legacy_microstructure_research_funnel.json" \
    "$ROOT/14_ledgers/microstructure_research_funnel.json"
fi

"$PYTHON" -m py_compile \
  "$SCRIPTS/v7_market_opportunity_engine.py" \
  "$SCRIPTS/strategy_family_proposer.py" \
  "$SCRIPTS/strategy_research_frontend.py" \
  "$SCRIPTS/self_operating_daemon.py" \
  "$SCRIPTS/daily_report_v6.py" \
  "$SCRIPTS/evidence_index_bnb_min_backtest_absorber.py" \
  "$API_MAIN"

systemctl restart cloud-hub-api.service
systemctl restart quant-fabric-self-operating-daemon.service
systemctl is-active --quiet cloud-hub-api.service
systemctl is-active --quiet quant-fabric-self-operating-daemon.service
curl -fsS --max-time 5 http://127.0.0.1:18080/health >/dev/null

sha256sum \
  "$SCRIPTS/v7_market_opportunity_engine.py" \
  "$SCRIPTS/strategy_family_proposer.py" \
  "$SCRIPTS/strategy_research_frontend.py" \
  "$SCRIPTS/self_operating_daemon.py" \
  "$SCRIPTS/daily_report_v6.py" \
  "$SCRIPTS/evidence_index_bnb_min_backtest_absorber.py" \
  "$API_MAIN" \
  > "$ROOT/04_reports/v7_microstructure_memory_leap_rollback_applied.sha256"

printf '%s\n' "rollback_applied=true"
