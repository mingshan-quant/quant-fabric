#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/codex_system_semantic_closure_20260712T163600Z"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"

active_counts=$(
    "$PY" - <<'PY'
import sys
sys.path.insert(0, "/opt/quant-fabric/10_scripts")
import self_operating_daemon as daemon
summary = daemon.collect_status()["task_summary"]
print("%s,%s,%s" % (summary["pending"], summary["claimed"], summary["running"]))
PY
)
if [ "$active_counts" != "0,0,0" ]; then
    echo "rollback aborted: pending,claimed,running=$active_counts" >&2
    exit 2
fi

for name in \
    strategy_family_proposer.py \
    bnb_factory_state_v2.py \
    bnb_factory_stage3.py \
    daily_report_v6.py \
    self_operating_daemon.py \
    daemon_runtime_hash_audit.py \
    evidence_index_bnb_min_backtest_absorber.py
do
    install -m 0755 "$BACKUP/10_scripts/$name" "$ROOT/10_scripts/.$name.rollback"
    mv -f "$ROOT/10_scripts/.$name.rollback" "$ROOT/10_scripts/$name"
done

install -m 0644 \
    "$BACKUP/04_reports/codex_batch_backlog.json" \
    "$ROOT/04_reports/.codex_batch_backlog.json.rollback"
mv -f \
    "$ROOT/04_reports/.codex_batch_backlog.json.rollback" \
    "$ROOT/04_reports/codex_batch_backlog.json"

"$PY" -m py_compile \
    "$ROOT/10_scripts/strategy_family_proposer.py" \
    "$ROOT/10_scripts/bnb_factory_state_v2.py" \
    "$ROOT/10_scripts/bnb_factory_stage3.py" \
    "$ROOT/10_scripts/daily_report_v6.py" \
    "$ROOT/10_scripts/self_operating_daemon.py" \
    "$ROOT/10_scripts/daemon_runtime_hash_audit.py" \
    "$ROOT/10_scripts/evidence_index_bnb_min_backtest_absorber.py"

systemctl restart quant-fabric-self-operating-daemon.service
"$PY" "$ROOT/10_scripts/bnb_factory_state_v2.py" >/dev/null
"$PY" "$ROOT/10_scripts/bnb_factory_stage3.py" --no-network >/dev/null
"$PY" "$ROOT/10_scripts/daemon_runtime_hash_audit.py" >/dev/null
systemctl is-active --quiet quant-fabric-self-operating-daemon.service
echo "rollback complete: pre-image restored and daemon smoke passed"
