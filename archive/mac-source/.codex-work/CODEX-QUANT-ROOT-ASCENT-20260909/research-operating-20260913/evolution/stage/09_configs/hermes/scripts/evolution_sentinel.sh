#!/bin/bash
# Existing Hermes no-agent job, same working directory and delivery owner.
set -euo pipefail
export TZ=Asia/Shanghai
ROOT=${QF_ROOT:-/opt/quant-fabric}
PYTHON="$ROOT/06_services/hermes/hermes-agent/venv/bin/python"
exec "$PYTHON" -B "$ROOT/10_scripts/evolution_sentinel.py" --root "$ROOT"
