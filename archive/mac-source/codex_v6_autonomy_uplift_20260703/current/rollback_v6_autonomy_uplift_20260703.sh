#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP=$ROOT/08_backups/codex_v6_autonomy_uplift_20260703/pre_patch

for file in \
  append_only_guard.py \
  bnb_factory_state_v2.py \
  daily_control_plane.py \
  daemon_runtime_hash_audit.py \
  daemon_status_watch.sh \
  data_backfill_absorber.py \
  evidence_index_parameter_matrix_absorber.py \
  finalize_bnb_exploration_radar.py \
  finalize_data_backfill_release.py \
  finalize_v5_retrospective_leap.py \
  hub_cognitive_observer.py \
  observer_candidate_bridge.py \
  record_natural_tick_smoke.py \
  v6_landing_finalize.py
do
  cp -a "$BACKUP/$file" "$ROOT/10_scripts/$file"
done

cp -a "$BACKUP/hermes_MEMORY.md" \
  "$ROOT/09_configs/hermes/memories/MEMORY.md"
cp -a "$BACKUP/v018_capability_absorption_20260703.md" \
  "$ROOT/04_reports/v018_capability_absorption_20260703.md"
cp -a "$BACKUP/capability-adoption-and-highvalue-audit.md" \
  "$ROOT/09_configs/hermes/skills/devops/quant-fabric-self-operating/references/capability-adoption-and-highvalue-audit.md"
cp -a "$BACKUP/HERMES.md.redundant" "$ROOT/HERMES.md"

rm -f \
  "$ROOT/10_scripts/jsonl_safe_reader.py" \
  "$ROOT/10_scripts/jsonl_incremental_integrity_guard.py" \
  /etc/cron.d/quant-fabric-jsonl-integrity

/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11 \
  -m py_compile \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/hub_cognitive_observer.py" \
  "$ROOT/10_scripts/bnb_factory_state_v2.py" \
  "$ROOT/10_scripts/daily_control_plane.py"

echo "rollback complete; append-only audit/evidence rows intentionally retained"
