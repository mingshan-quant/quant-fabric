#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-SYSTEM-BASELINE-20260801T170712Z"
HERMES_LINK="$ROOT/06_services/hermes/hermes-agent"
OLD_HERMES="$ROOT/06_services/hermes/hermes-agent-v0.19.0-20260726T025500Z"
FT_ROOT="$ROOT/06_services/freqtrade"
OLD_FT_REPO="$FT_ROOT/freqtrade-2026.6-pre20260801T170712Z"
OLD_FT_VENV="$FT_ROOT/venv-2026.6-pre20260801T170712Z"
STATE="$ROOT/09_configs/hermes/state.db"
ROLLBACK_GUARD="$BACKUP/hermes_qq_patch_guard.py.rollback-runtime"
DAEMON="$ROOT/10_scripts/self_operating_daemon.py"
OBSERVER="$ROOT/10_scripts/observer_candidate_bridge.py"
SAFE_INGESTION="$ROOT/10_scripts/safe_task_ingestion.py"
WORKER_IMMUNITY="$ROOT/10_scripts/worker_identity_selfupdate_immunity.py"
CLOUD_HUB_API="$ROOT/06_services/cloud-hub-api/main.py"
WORKER_DISPATCH_GATE="$ROOT/10_scripts/worker_dispatch_gate.py"
V7_MARKET_ENGINE="$ROOT/10_scripts/v7_market_opportunity_engine.py"
RESEARCH_COMPILER="$ROOT/10_scripts/research_opportunity_compiler.py"
WORKER_SECURITY_CUTOVER="$ROOT/10_scripts/worker_security_cutover.py"
DAILY_REPORT="$ROOT/10_scripts/daily_report_v6.py"
SLEEP_WAKE_ROLLBACK="$BACKUP/rollback_sleep_wake_owner_convergence.sh"
FAILURE_PATTERN_DEDUP_ROLLBACK="$BACKUP/rollback_failure_pattern_transition_dedup.sh"
LEGACY_CREDENTIAL_ROLLBACK="$BACKUP/rollback_legacy_shared_credential_path_retirement.sh"
MODE="${1:---check}"

required=(
  "$OLD_HERMES/venv/bin/hermes"
  "$OLD_FT_REPO/.git"
  "$OLD_FT_VENV/bin/freqtrade"
  "$BACKUP/preimage/state.db.before"
  "$BACKUP/preimage/config.yaml.before"
  "$BACKUP/preimage/jobs.json.before"
  "$BACKUP/preimage/hermes_qq_patch_guard.py.before"
  "$ROLLBACK_GUARD"
  "$BACKUP/preimage/self_operating_daemon.py.before"
  "$BACKUP/preimage/observer_candidate_bridge.py.before"
  "$BACKUP/preimage/safe_task_ingestion.py.before"
  "$BACKUP/preimage/worker_identity_selfupdate_immunity.py.before"
  "$BACKUP/preimage/cloud_hub_api_main.py.before"
  "$BACKUP/preimage/v7_market_opportunity_engine.py.before"
  "$BACKUP/preimage/research_opportunity_compiler.py.before"
  "$BACKUP/preimage/worker_security_cutover.py.before"
  "$BACKUP/preimage/daily_report_v6.py.before"
  "$SLEEP_WAKE_ROLLBACK"
  "$FAILURE_PATTERN_DEDUP_ROLLBACK"
  "$LEGACY_CREDENTIAL_ROLLBACK"
)
for path in "${required[@]}"; do
  if [[ ! -e "$path" ]]; then
    echo "ROLLBACK_PREREQUISITE_MISSING $path" >&2
    exit 2
  fi
done

if [[ "$MODE" == "--check" ]]; then
  "$SLEEP_WAKE_ROLLBACK" --check
  "$FAILURE_PATTERN_DEDUP_ROLLBACK" --check
  "$LEGACY_CREDENTIAL_ROLLBACK" --check
  echo "ROLLBACK_CHECK_PASS"
  echo "current_hermes=$(readlink -f "$HERMES_LINK")"
  echo "target_hermes=$OLD_HERMES"
  echo "target_freqtrade_repo=$OLD_FT_REPO"
  echo "target_freqtrade_venv=$OLD_FT_VENV"
  exit 0
fi

if [[ "$MODE" != "--apply-runtime" && "$MODE" != "--apply-full" && "$MODE" != "--apply" ]]; then
  echo "usage: $0 [--check|--apply-runtime|--apply-full]" >&2
  exit 2
fi

"$LEGACY_CREDENTIAL_ROLLBACK" --apply
"$SLEEP_WAKE_ROLLBACK"
systemctl stop hermes-dashboard-cloud-hub.service hermes-gateway-cloud-hub.service

failed_state="NOT_CREATED_RUNTIME_ONLY"
if [[ "$MODE" == "--apply-full" || "$MODE" == "--apply" ]]; then
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  failed_state="$BACKUP/failed_runtime_${stamp}"
  install -d -m 0700 "$failed_state"
  cp --reflink=auto --sparse=always "$STATE" "$failed_state/state.db.after_failed_upgrade"
  cp --reflink=auto --sparse=always "$BACKUP/preimage/state.db.before" "$STATE.restore"
  chmod 0600 "$STATE.restore"
  mv -f "$STATE.restore" "$STATE"
fi
cp -p "$BACKUP/preimage/config.yaml.before" "$ROOT/09_configs/hermes/config.yaml"
cp -p "$BACKUP/preimage/jobs.json.before" "$ROOT/09_configs/hermes/cron/jobs.json"
install -m 0755 "$ROLLBACK_GUARD" "$ROOT/10_scripts/hermes_qq_patch_guard.py"
install -m 0755 "$BACKUP/preimage/self_operating_daemon.py.before" "$DAEMON"
install -m 0755 "$BACKUP/preimage/observer_candidate_bridge.py.before" "$OBSERVER"
install -m 0755 "$BACKUP/preimage/safe_task_ingestion.py.before" "$SAFE_INGESTION"
install -m 0755 "$BACKUP/preimage/worker_identity_selfupdate_immunity.py.before" "$WORKER_IMMUNITY"
install -m 0644 "$BACKUP/preimage/cloud_hub_api_main.py.before" "$CLOUD_HUB_API"
install -m 0755 "$BACKUP/preimage/v7_market_opportunity_engine.py.before" "$V7_MARKET_ENGINE"
install -m 0755 "$BACKUP/preimage/research_opportunity_compiler.py.before" "$RESEARCH_COMPILER"
install -m 0755 "$BACKUP/preimage/worker_security_cutover.py.before" "$WORKER_SECURITY_CUTOVER"
install -m 0755 "$BACKUP/preimage/daily_report_v6.py.before" "$DAILY_REPORT"
rm -f "$WORKER_DISPATCH_GATE"

ln -s "$OLD_HERMES" "$HERMES_LINK.rollback-new"
mv -Tf "$HERMES_LINK.rollback-new" "$HERMES_LINK"
ln -s "$OLD_FT_REPO" "$FT_ROOT/freqtrade.rollback-new"
mv -Tf "$FT_ROOT/freqtrade.rollback-new" "$FT_ROOT/freqtrade"
ln -s "$OLD_FT_VENV" "$FT_ROOT/venv.rollback-new"
mv -Tf "$FT_ROOT/venv.rollback-new" "$FT_ROOT/venv"

systemctl start hermes-gateway-cloud-hub.service hermes-dashboard-cloud-hub.service
systemctl restart quant-fabric-self-operating-daemon.service
systemctl restart cloud-hub-api.service cloud-hub-api-tls.service
systemctl is-active --quiet hermes-gateway-cloud-hub.service
systemctl is-active --quiet hermes-dashboard-cloud-hub.service
systemctl is-active --quiet quant-fabric-self-operating-daemon.service
systemctl is-active --quiet cloud-hub-api.service
systemctl is-active --quiet cloud-hub-api-tls.service
"$HERMES_LINK/venv/bin/hermes" version
"$FT_ROOT/venv/bin/freqtrade" --version
echo "ROLLBACK_APPLY_PASS mode=$MODE failed_runtime_preserved=$failed_state"
