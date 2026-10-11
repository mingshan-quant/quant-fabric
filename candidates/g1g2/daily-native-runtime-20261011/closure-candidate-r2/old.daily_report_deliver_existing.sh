#!/bin/bash
# Reserved no_agent job fa3182fe5911: same sealed artifact, one durable send intent.
# Empty stdout is intentional: Hermes must not deliver a second copy of this script's output.
# 2026-10-10: interpreter resolution updated after the v0.21.6 runtime cutover
# removed the old in-tree venv path (see incident-20261010-hermes-v0216-cutover-consumer-paths.md).
set -eu
export TZ=Asia/Shanghai
export HERMES_HOME=/opt/quant-fabric/09_configs/hermes
ROOT=/opt/quant-fabric
PYTHON=""
for cand in \
  "$ROOT/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11" \
  "$ROOT/06_services/hermes/hermes-agent/venv/bin/python" \
  "$ROOT"/06_services/hermes/hermes-agent-v0.21.5-*/venv/bin/python; do
  if [ -x "$cand" ]; then PYTHON="$cand"; break; fi
done
if [ -z "$PYTHON" ]; then
  echo "daily_report_deliver_existing: no usable python interpreter found" >&2
  exit 1
fi
exec "$PYTHON" -B "$ROOT/10_scripts/operating_report.py" deliver
