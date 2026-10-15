#!/bin/bash
# Reserved no_agent job fa3182fe5911: same sealed artifact, one durable send intent.
# Empty stdout is intentional: Hermes must not deliver a second copy of this script's output.
# 2026-10-10: interpreter resolution updated after the v0.21.6 runtime cutover
# removed the old in-tree venv path (see incident-20261010-hermes-v0216-cutover-consumer-paths.md).
set -eu
export TZ=Asia/Shanghai
export HERMES_HOME=/opt/quant-fabric/09_configs/hermes
ROOT=/opt/quant-fabric
# Fixed actual 0.21.6 store runtime; dependencies boot in the native report entry.
PYTHON="/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/tools/python-3.14.7+20260901-linux-x64/bin/python3"
if [ ! -x "$PYTHON" ]; then
  echo "daily_report_deliver_existing: bound runtime unavailable" >&2
  exit 1
fi
exec "$PYTHON" -I -B "$ROOT/10_scripts/operating_report.py" deliver
