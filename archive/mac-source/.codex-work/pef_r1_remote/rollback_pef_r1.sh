#!/bin/sh
set -eu

BACKUP="/opt/quant-fabric/08_backups/PEF-R1-DISCOVERY-IIGR-20260827T151000Z"
ROOT="/opt/quant-fabric"
PYTHON="$ROOT/06_services/cloud-hub-api/venv/bin/python"

install -m 0755 "$BACKUP/research_opportunity_compiler.py.preimage" \
  "$ROOT/10_scripts/research_opportunity_compiler.py"
install -m 0755 "$BACKUP/strategy_family_proposer.py.preimage" \
  "$ROOT/10_scripts/strategy_family_proposer.py"
install -m 0755 "$BACKUP/model_actual_usage_reconciler.py.preimage" \
  "$ROOT/10_scripts/model_actual_usage_reconciler.py"

"$PYTHON" -m py_compile \
  "$ROOT/10_scripts/research_opportunity_compiler.py" \
  "$ROOT/10_scripts/strategy_family_proposer.py" \
  "$ROOT/10_scripts/model_actual_usage_reconciler.py"
sha256sum \
  "$ROOT/10_scripts/research_opportunity_compiler.py" \
  "$ROOT/10_scripts/strategy_family_proposer.py" \
  "$ROOT/10_scripts/model_actual_usage_reconciler.py"
