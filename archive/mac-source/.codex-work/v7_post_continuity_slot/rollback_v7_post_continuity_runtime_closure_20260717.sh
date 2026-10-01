#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP=$ROOT/08_backups/v7_post_continuity_causal_retry_20260717T055500Z
PY=$ROOT/06_services/cloud-hub-api/venv/bin/python
LOCK=/run/lock/v7-post-continuity-runtime-closure.rollback.lock

exec 9>"$LOCK"
flock -n 9 || {
    echo "ROLLBACK_ALREADY_RUNNING"
    exit 2
}

"$PY" - <<'PY'
import json
from pathlib import Path

states = {}
with Path("/opt/quant-fabric/14_ledgers/tasks.jsonl").open("rb") as handle:
    for raw in handle:
        try:
            row = json.loads(raw)
        except Exception:
            continue
        task_id = row.get("task_id")
        if task_id:
            states[task_id] = row
active = [
    (task_id, row.get("status"), row.get("target"))
    for task_id, row in states.items()
    if str(row.get("status") or "").lower() in {"claimed", "running"}
]
if active:
    raise SystemExit("ROLLBACK_ABORT_ACTIVE_TASKS=" + repr(active[:20]))
PY

sha256sum -c "$BACKUP/SHA256SUMS.before"
sha256sum -c "$BACKUP/pre_capability_owner/SHA256SUMS.before"
sha256sum -c "$BACKUP/pre_research_slot_semantics/SHA256SUMS.before"
sha256sum -c "$BACKUP/pre_capability_gap_identity/SHA256SUMS.before"
sha256sum -c "$BACKUP/pre_runtime_hash_grace/SHA256SUMS.before"

stamp=$(date -u +%Y%m%dT%H%M%SZ)
invocation="$BACKUP/rollback_invocation_$stamp"
install -d -m 0750 "$invocation"

for path in \
    "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
    "$ROOT/10_scripts/strategy_family_proposer.py" \
    "$ROOT/10_scripts/observer_candidate_bridge.py" \
    "$ROOT/10_scripts/strategy_research_frontend.py" \
    "$ROOT/10_scripts/worker_capability_reconciler.py" \
    "$ROOT/10_scripts/daily_report.sh" \
    "$ROOT/10_scripts/daily_control_plane.py" \
    "$ROOT/10_scripts/daily_report_v6.py" \
    "$ROOT/10_scripts/self_operating_daemon.py" \
    "$ROOT/10_scripts/daemon_runtime_hash_audit.py" \
    "$ROOT/14_ledgers/worker_capability_ledger.json" \
    "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json" \
    "$ROOT/04_reports/daily_control_plane_latest.json"; do
    if [ -e "$path" ]; then
        cp -a "$path" "$invocation/$(basename "$path")"
    fi
done

restore_file() {
    local source=$1
    local target=$2
    local mode=$3
    install -o root -g root -m "$mode" "$source" "$target.rollback-new"
    mv -f "$target.rollback-new" "$target"
}

restore_file \
    "$BACKUP/preimage/10_scripts/strategy_family_candidate_engine.py" \
    "$ROOT/10_scripts/strategy_family_candidate_engine.py" 0755
restore_file \
    "$BACKUP/pre_research_slot_semantics/strategy_family_proposer.py" \
    "$ROOT/10_scripts/strategy_family_proposer.py" 0755
restore_file \
    "$BACKUP/preimage/10_scripts/observer_candidate_bridge.py" \
    "$ROOT/10_scripts/observer_candidate_bridge.py" 0755
restore_file \
    "$BACKUP/preimage/10_scripts/strategy_research_frontend.py" \
    "$ROOT/10_scripts/strategy_research_frontend.py" 0755
restore_file \
    "$BACKUP/pre_capability_owner/worker_capability_reconciler.py" \
    "$ROOT/10_scripts/worker_capability_reconciler.py" 0755
restore_file \
    "$BACKUP/pre_capability_owner/daily_report.sh" \
    "$ROOT/10_scripts/daily_report.sh" 0755
restore_file \
    "$BACKUP/pre_capability_owner/daily_control_plane.py" \
    "$ROOT/10_scripts/daily_control_plane.py" 0755
restore_file \
    "$BACKUP/pre_capability_owner/daily_report_v6.py" \
    "$ROOT/10_scripts/daily_report_v6.py" 0755
restore_file \
    "$BACKUP/pre_capability_gap_identity/self_operating_daemon.py" \
    "$ROOT/10_scripts/self_operating_daemon.py" 0755
restore_file \
    "$BACKUP/pre_runtime_hash_grace/daemon_runtime_hash_audit.py" \
    "$ROOT/10_scripts/daemon_runtime_hash_audit.py" 0755
restore_file \
    "$BACKUP/pre_capability_owner/worker_capability_ledger.json" \
    "$ROOT/14_ledgers/worker_capability_ledger.json" 0644
restore_file \
    "$BACKUP/pre_capability_owner/local-worker-client_windows_v1_manifest.json" \
    "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json" 0644
restore_file \
    "$BACKUP/pre_capability_owner/daily_control_plane_latest.json" \
    "$ROOT/04_reports/daily_control_plane_latest.json" 0644

for generated in \
    "$ROOT/04_reports/worker_capability_contract_latest.json" \
    "$ROOT/04_reports/active_root_rollback_audit_latest.json"; do
    if [ -e "$generated" ]; then
        mv "$generated" "$invocation/$(basename "$generated").generated"
    fi
done

"$PY" -m py_compile \
    "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
    "$ROOT/10_scripts/strategy_family_proposer.py" \
    "$ROOT/10_scripts/observer_candidate_bridge.py" \
    "$ROOT/10_scripts/strategy_research_frontend.py" \
    "$ROOT/10_scripts/worker_capability_reconciler.py" \
    "$ROOT/10_scripts/daily_control_plane.py" \
    "$ROOT/10_scripts/daily_report_v6.py" \
    "$ROOT/10_scripts/self_operating_daemon.py" \
    "$ROOT/10_scripts/daemon_runtime_hash_audit.py"
bash -n "$ROOT/10_scripts/daily_report.sh"

"$PY" "$ROOT/10_scripts/strategy_family_candidate_engine.py" >/dev/null
"$PY" "$ROOT/10_scripts/strategy_research_frontend.py" >/dev/null

previous_daemon_pid=$(systemctl show -p MainPID --value quant-fabric-self-operating-daemon.service)
systemctl restart quant-fabric-self-operating-daemon.service
sleep 5
"$PY" "$ROOT/10_scripts/daemon_post_restart_smoke.py" \
    --previous-pid "$previous_daemon_pid" \
    --wait-seconds 10 >/dev/null

sha256sum "$invocation"/* > "$invocation/SHA256SUMS.current_before_rollback"
echo "ROLLBACK_COMPLETE code_and_derived_state_only append_only_evidence_preserved"
echo "rollback_invocation=$invocation"
