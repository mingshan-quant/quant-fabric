#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
SERVICE=quant-fabric-self-operating-daemon.service
PY=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
AUDIT=$ROOT/10_scripts/daemon_runtime_hash_audit.py
SMOKE=$ROOT/10_scripts/daemon_post_restart_smoke.py
LOG=$ROOT/05_logs/self_operating_daemon/restart_$(date -u +%Y%m%dT%H%M%SZ).log

mkdir -p "$ROOT/05_logs/self_operating_daemon"

echo "[restart] boundary: daemon only; no worker/live/API-key changes" | tee -a "$LOG"
PREV_PID=$(systemctl show "$SERVICE" --property=MainPID --value || true)
echo "[restart] previous_pid=$PREV_PID" | tee -a "$LOG"

"$PY" "$AUDIT" | tee -a "$LOG"

systemctl restart "$SERVICE"
sleep 15
systemctl status "$SERVICE" --no-pager -l | sed -n '1,80p' | tee -a "$LOG"

"$PY" "$SMOKE" --wait-seconds 90 --previous-pid "${PREV_PID:-0}" | tee -a "$LOG"

echo "[restart] completed log=$LOG" | tee -a "$LOG"
