#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP=$ROOT/08_backups/v6_root_landing_20260702
HERMES_HOME=$ROOT/09_configs/hermes
HERMES=$ROOT/06_services/hermes/hermes-agent/venv/bin/hermes

"$ROOT/10_scripts/v6_root_transaction.py" rollback --backup-dir "$BACKUP"

install -m 0755 "$BACKUP/self_operating_daemon.py" "$ROOT/10_scripts/self_operating_daemon.py"
install -m 0755 "$BACKUP/daily_report.sh" "$ROOT/10_scripts/daily_report.sh"
install -m 0755 "$BACKUP/daily_evolution_organ.py" "$ROOT/10_scripts/daily_evolution_organ.py"
install -m 0755 "$BACKUP/hermes_daily_report.sh" "$HERMES_HOME/scripts/daily_report.sh"
install -m 0644 "$BACKUP/model_money_binding.json" "$ROOT/14_ledgers/model_money_binding.json"
crontab "$BACKUP/root.crontab.before"

HERMES_HOME="$HERMES_HOME" "$HERMES" cron edit fa3182fe5911 \
    --name daily-report-bj-1000 \
    --schedule "0 10 * * *" \
    --script daily_report.sh \
    --no-agent

HERMES_HOME="$HERMES_HOME" "$HERMES" cron edit b48d19a351e7 \
    --name model-routing-value-audit-hourly \
    --schedule "0 * * * *" \
    --script model_routing_value_audit.py \
    --no-agent

/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11 \
    -m py_compile "$ROOT/10_scripts/self_operating_daemon.py"
systemctl restart quant-fabric-self-operating-daemon.service
systemctl is-active --quiet quant-fabric-self-operating-daemon.service

echo "V6 rollback complete; V5 pointer and prior report/runtime paths restored."
