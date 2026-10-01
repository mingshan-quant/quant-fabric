#!/usr/bin/env bash
set -euo pipefail

backup=/opt/quant-fabric/08_backups/CODEX-V9-VALUE-GATE-20260824T144719Z
active=/opt/quant-fabric/10_scripts
python=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python

test "$(sha256sum "$backup/v7_market_opportunity_engine.py" | awk '{print $1}')" = "a415fd24f1011e48edb74df345c1d14fc594428169ab574027d1a8fad46f0207"
test "$(sha256sum "$backup/self_operating_daemon.py" | awk '{print $1}')" = "8f6326a9233b58b018fe8ea5e857d4de13b21058e6a689ccef070019c4d1497c"

install -m 0755 "$backup/v7_market_opportunity_engine.py" "$active/.v7_market_opportunity_engine.py.rollback"
install -m 0755 "$backup/self_operating_daemon.py" "$active/.self_operating_daemon.py.rollback"
PYTHONPATH="$active" "$python" -m py_compile \
  "$active/.v7_market_opportunity_engine.py.rollback" \
  "$active/.self_operating_daemon.py.rollback"
mv -f "$active/.v7_market_opportunity_engine.py.rollback" "$active/v7_market_opportunity_engine.py"
mv -f "$active/.self_operating_daemon.py.rollback" "$active/self_operating_daemon.py"
systemctl restart quant-fabric-self-operating-daemon.service
test "$(systemctl is-active quant-fabric-self-operating-daemon.service)" = "active"

test "$(sha256sum "$active/v7_market_opportunity_engine.py" | awk '{print $1}')" = "a415fd24f1011e48edb74df345c1d14fc594428169ab574027d1a8fad46f0207"
test "$(sha256sum "$active/self_operating_daemon.py" | awk '{print $1}')" = "8f6326a9233b58b018fe8ea5e857d4de13b21058e6a689ccef070019c4d1497c"

printf '%s\n' 'ROLLBACK_V9_RUNTIME_PATCH_TO_V81=PASS'
