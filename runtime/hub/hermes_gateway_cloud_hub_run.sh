#!/usr/bin/env bash
set -euo pipefail
ROOT="/opt/quant-fabric"
INSTALL_DIR="$ROOT/06_services/hermes/hermes-agent"
HERMES="$INSTALL_DIR/venv/bin/hermes"
LOG_DIR="$ROOT/05_logs/hermes"
mkdir -p "$LOG_DIR"
cd "$INSTALL_DIR"
exec > >(tee -a "$LOG_DIR/gateway.log") 2> >(tee -a "$LOG_DIR/gateway.err" >&2)
exec "$HERMES" gateway run --accept-hooks --replace
