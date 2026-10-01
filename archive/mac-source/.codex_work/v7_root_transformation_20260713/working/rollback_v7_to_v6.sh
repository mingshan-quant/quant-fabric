#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${1:-/opt/quant-fabric/08_backups/v7_root_transformation_20260713T111232Z}"

systemctl stop cloud-hub-api.service quant-fabric-self-operating-daemon.service || true

if [[ -d "$BACKUP_DIR/preimage/opt" ]]; then
  cp -a "$BACKUP_DIR/preimage/opt/." /opt/
fi
if [[ -d "$BACKUP_DIR/preimage/etc" ]]; then
  cp -a "$BACKUP_DIR/preimage/etc/." /etc/
fi

while IFS= read -r path; do
  [[ -n "$path" ]] && rm -f -- "$path"
done < "$BACKUP_DIR/preimage_absent_paths.txt"

rm -f \
  /opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v7.txt \
  /etc/systemd/system/quant-fabric-worker-immunity-monitor.service.d/v7-hardening.conf \
  /etc/systemd/system/quant-fabric-worker-immunity-monitor.timer.d/v7-schedule.conf

systemctl daemon-reload
systemctl reset-failed quant-fabric-worker-immunity-monitor.service || true
systemctl restart cloud-hub-api.service quant-fabric-self-operating-daemon.service
systemctl restart hermes-gateway-cloud-hub.service hermes-dashboard-cloud-hub.service

echo "ROLLBACK_TO_V6_COMPLETE backup=$BACKUP_DIR"
