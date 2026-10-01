#!/usr/bin/env bash
set -euo pipefail
export HERMES_HOME=/opt/quant-fabric/09_configs/hermes
set -a
. /opt/quant-fabric/09_configs/hermes/.env
set +a
BASE=/opt/quant-fabric/04_reports/CODEX_FABRIC_EVIDENCE_ASCENT_20260909/revision-3
exec /opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/hermes \
 --in /opt/quant-fabric --reasoning high --toolsets terminal,file \
 --usage-file "$BASE/hermes_acceptance_usage.json" \
 --oneshot "$(< "$BASE/hermes_acceptance_prompt.md")"
