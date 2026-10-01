#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-SYSTEM-BASELINE-20260801T170712Z/preimage"
MODE="${1:---check}"

declare -A FILES=(
  ["$ROOT/06_services/cloud-hub-api/main.py"]="cloud_hub_api_main.py.before"
  ["$ROOT/10_scripts/self_operating_daemon.py"]="self_operating_daemon.py.before"
  ["$ROOT/10_scripts/observer_candidate_bridge.py"]="observer_candidate_bridge.py.before"
  ["$ROOT/10_scripts/safe_task_ingestion.py"]="safe_task_ingestion.py.before"
  ["$ROOT/10_scripts/worker_identity_selfupdate_immunity.py"]="worker_identity_selfupdate_immunity.py.before"
  ["$ROOT/10_scripts/v7_market_opportunity_engine.py"]="v7_market_opportunity_engine.py.before"
  ["$ROOT/10_scripts/research_opportunity_compiler.py"]="research_opportunity_compiler.py.before"
  ["$ROOT/10_scripts/worker_security_cutover.py"]="worker_security_cutover.py.before"
  ["$ROOT/10_scripts/daily_report_v6.py"]="daily_report_v6.py.before"
)

for source in "${FILES[@]}"; do
  test -f "$BACKUP/$source" || {
    echo "CONTROL_PLANE_ROLLBACK_MISSING $BACKUP/$source" >&2
    exit 2
  }
done

if [[ "$MODE" == "--check" ]]; then
  echo "CONTROL_PLANE_ROLLBACK_CHECK_PASS files=${#FILES[@]}"
  exit 0
fi
if [[ "$MODE" != "--apply" ]]; then
  echo "usage: $0 [--check|--apply]" >&2
  exit 2
fi

for target in "${!FILES[@]}"; do
  mode=0755
  [[ "$target" == */cloud-hub-api/main.py ]] && mode=0644
  install -m "$mode" "$BACKUP/${FILES[$target]}" "$target"
done
rm -f "$ROOT/10_scripts/worker_dispatch_gate.py"
systemctl restart cloud-hub-api.service cloud-hub-api-tls.service
systemctl restart quant-fabric-self-operating-daemon.service
systemctl is-active --quiet cloud-hub-api.service
systemctl is-active --quiet cloud-hub-api-tls.service
systemctl is-active --quiet quant-fabric-self-operating-daemon.service
echo "CONTROL_PLANE_ROLLBACK_APPLY_PASS"
