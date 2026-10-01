#!/usr/bin/env bash
set -euo pipefail

BASE=/opt/quant-fabric/08_backups/v8_root_implementation_20260820T052733Z
PRE="$BASE/preimage"
FILES=(
  /opt/quant-fabric/06_services/cloud-hub-api/main.py
  /opt/quant-fabric/10_scripts/worker_dispatch_gate.py
  /opt/quant-fabric/10_scripts/autonomy_sleep_wake.py
  /opt/quant-fabric/10_scripts/self_operating_daemon.py
  /opt/quant-fabric/10_scripts/safe_task_ingestion.py
  /opt/quant-fabric/10_scripts/hub_cognitive_observer.py
  /opt/quant-fabric/10_scripts/observer_candidate_bridge.py
  /opt/quant-fabric/10_scripts/engineering_value_gate.py
  /opt/quant-fabric/10_scripts/canonical_delivery_registry.py
  /opt/quant-fabric/10_scripts/hub_canonical_accept.py
  /opt/quant-fabric/10_scripts/ica_guard.sh
  /opt/quant-fabric/00_root_seed/current_root_package.json
  /opt/quant-fabric/00_root_seed/current_root_package.txt
  /opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v7.txt
)

install -d -m 700 "$PRE"
sha256sum "${FILES[@]}" > "$BASE/PREIMAGE_SHA256SUMS"
(
  cd /
  cp --parents -a "${FILES[@]}" "$PRE"
)
crontab -l > "$PRE/root.crontab"
systemctl cat \
  cloud-hub-api.service \
  cloud-hub-api-tls.service \
  quant-fabric-self-operating-daemon.service \
  quant-fabric-autonomy-sleep-wake.service \
  quant-fabric-autonomy-sleep-wake.timer \
  > "$PRE/systemd_units.txt"
systemctl show \
  cloud-hub-api.service \
  cloud-hub-api-tls.service \
  quant-fabric-self-operating-daemon.service \
  --property=Id,ActiveState,SubState,MainPID,NRestarts,ExecMainStartTimestamp \
  > "$PRE/systemd_state_before.txt"
df -B1 /opt/quant-fabric > "$PRE/df_before.txt"
free -b > "$PRE/free_before.txt"
find /opt/quant-fabric -xdev -type f | wc -l > "$PRE/file_count_before.txt"
find /opt/quant-fabric -xdev -type d | wc -l > "$PRE/directory_count_before.txt"
sha256sum "$BASE/DRY_RUN.json" > "$BASE/DRY_RUN.sha256"
chmod -R go-rwx "$BASE"
printf 'PREIMAGE_READY=%s\n' "$BASE"
printf 'PREIMAGE_FILES=%s\n' "${#FILES[@]}"
