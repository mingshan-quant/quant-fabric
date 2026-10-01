#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP=$ROOT/08_backups/v6_root_landing_20260702
FREEZE=$ROOT/00_root_seed/archive/v5_freeze_20260702

mkdir -p "$BACKUP" "$FREEZE"

cp -a "$ROOT/00_root_seed/current_root_package.json" "$BACKUP/"
cp -a "$ROOT/00_root_seed/current_root_package.txt" "$BACKUP/"
cp -a "$ROOT/00_root_seed/distributed_quant_self_operating_root_v5.txt" "$BACKUP/"
cp -a "$ROOT/10_scripts/self_operating_daemon.py" "$BACKUP/"
cp -a "$ROOT/10_scripts/daily_report.sh" "$BACKUP/"
cp -a "$ROOT/10_scripts/daily_evolution_organ.py" "$BACKUP/"
cp -a "$ROOT/09_configs/hermes/scripts/daily_report.sh" "$BACKUP/hermes_daily_report.sh"
cp -a "$ROOT/09_configs/hermes/cron/jobs.json" "$BACKUP/hermes_jobs.json"
cp -a "$ROOT/14_ledgers/model_money_binding.json" "$BACKUP/"
cp -a "$ROOT/04_reports/dashboard_public_snapshot.json" "$BACKUP/"
cp -a "$ROOT/04_reports/current_status.md" "$BACKUP/"
cp -a "$ROOT/04_reports/next_actions.md" "$BACKUP/"
cp -a "$ROOT/04_reports/next_actions.json" "$BACKUP/" 2>/dev/null || true
cp -a "$ROOT/00_root_seed/project_continuity_pack_v1.md" "$BACKUP/"
cp -a "$ROOT/04_reports/project_continuity_pack_for_chat_latest.txt" "$BACKUP/"
crontab -l > "$BACKUP/root.crontab.before"

cp -a "$ROOT/00_root_seed/distributed_quant_self_operating_root_v5.txt" "$FREEZE/"
cp -a "$ROOT/00_root_seed/current_root_package.json" "$FREEZE/current_root_package_v5.json"

find "$BACKUP" -maxdepth 1 -type f -print0 \
    | sort -z \
    | xargs -0 sha256sum > "$BACKUP/SHA256SUMS.before"
find "$FREEZE" -maxdepth 1 -type f -print0 \
    | sort -z \
    | xargs -0 sha256sum > "$FREEZE/SHA256SUMS"

echo "$BACKUP"
echo "$FREEZE"
