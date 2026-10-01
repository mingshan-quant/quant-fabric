#!/bin/bash
set -euo pipefail

B=/opt/quant-fabric/08_backups/codex_full_system_uplift_20260710_20260710T053454Z
P="$B/preimage"

restore() {
  install -m "$1" "$P/$2" "$3"
}

restore 0755 opt__quant-fabric__10_scripts__self_operating_daemon.py /opt/quant-fabric/10_scripts/self_operating_daemon.py
restore 0755 opt__quant-fabric__10_scripts__observer_candidate_bridge.py /opt/quant-fabric/10_scripts/observer_candidate_bridge.py
restore 0755 opt__quant-fabric__10_scripts__evidence_index_parameter_matrix_absorber.py /opt/quant-fabric/10_scripts/evidence_index_parameter_matrix_absorber.py
restore 0755 opt__quant-fabric__10_scripts__hypothesis_execution_gate.py /opt/quant-fabric/10_scripts/hypothesis_execution_gate.py
restore 0755 opt__quant-fabric__10_scripts__v6_evolution_shadow.py /opt/quant-fabric/10_scripts/v6_evolution_shadow.py
restore 0600 opt__quant-fabric__09_configs__hermes__scripts__r20_grand_leap_observer.py /opt/quant-fabric/09_configs/hermes/scripts/r20_grand_leap_observer.py
restore 0600 opt__quant-fabric__09_configs__hermes__scripts__bnb_factory_state_refresh.sh /opt/quant-fabric/09_configs/hermes/scripts/bnb_factory_state_refresh.sh
restore 0600 opt__quant-fabric__09_configs__hermes__scripts__fee_sensitivity_r2_watchdog.sh /opt/quant-fabric/09_configs/hermes/scripts/fee_sensitivity_r2_watchdog.sh
restore 0600 opt__quant-fabric__09_configs__hermes__scripts__fee_sensitivity_r4_watchdog.sh /opt/quant-fabric/09_configs/hermes/scripts/fee_sensitivity_r4_watchdog.sh
restore 0600 opt__quant-fabric__09_configs__hermes__scripts__watch_hyp_fee_maker_01.py /opt/quant-fabric/09_configs/hermes/scripts/watch_hyp_fee_maker_01.py

# Merge only the two retired one-shot jobs. Replacing jobs.json wholesale could
# erase jobs added after this deployment.
python3 - <<'PY'
import json
import os
import tempfile
from pathlib import Path

backup = Path("/opt/quant-fabric/08_backups/codex_full_system_uplift_20260710_20260710T053454Z/preimage/opt__quant-fabric__09_configs__hermes__cron__jobs.json")
current = Path("/opt/quant-fabric/09_configs/hermes/cron/jobs.json")
restore_ids = {"635452f29b18", "b7cb01e27777"}

before = json.loads(backup.read_text(encoding="utf-8"))
live = json.loads(current.read_text(encoding="utf-8"))
source_jobs = before.get("jobs", [])
live_jobs = live.get("jobs", [])
by_id = {str(job.get("id")): job for job in live_jobs}
for job in source_jobs:
    job_id = str(job.get("id"))
    if job_id in restore_ids and job_id not in by_id:
        live_jobs.append(job)
live["jobs"] = live_jobs

fd, tmp_name = tempfile.mkstemp(prefix="jobs.rollback.", suffix=".json", dir=str(current.parent))
try:
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(live, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_name, current)
finally:
    if os.path.exists(tmp_name):
        os.unlink(tmp_name)
PY

rm -f \
  /opt/quant-fabric/04_reports/five_dimension_self_question_latest.json \
  /opt/quant-fabric/04_reports/worker_utilization_latest.json \
  /opt/quant-fabric/04_reports/self_audit_organs_compact_latest.json \
  /opt/quant-fabric/14_ledgers/self_operating_daemon/low_churn_event_state.json \
  /opt/quant-fabric/14_ledgers/parameter_matrix_absorption_manifest_state.json

/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -m py_compile \
  /opt/quant-fabric/10_scripts/self_operating_daemon.py \
  /opt/quant-fabric/10_scripts/observer_candidate_bridge.py \
  /opt/quant-fabric/10_scripts/evidence_index_parameter_matrix_absorber.py \
  /opt/quant-fabric/10_scripts/hypothesis_execution_gate.py \
  /opt/quant-fabric/10_scripts/v6_evolution_shadow.py

systemctl restart quant-fabric-self-operating-daemon.service
systemctl restart hermes-gateway-cloud-hub.service
systemctl is-active quant-fabric-self-operating-daemon.service hermes-gateway-cloud-hub.service
