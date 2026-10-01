#!/usr/bin/env bash
set -euo pipefail

export HERMES_HOME=/opt/quant-fabric/09_configs/hermes
set -a
. /opt/quant-fabric/09_configs/hermes/.env
set +a

exec /opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/hermes \
  --in /opt/quant-fabric \
  --reasoning high \
  --toolsets terminal,file,web \
  --usage-file /opt/quant-fabric/04_reports/v81_r2_hermes_review_usage_20260823.json \
  --oneshot "$(cat /opt/quant-fabric/04_reports/hermes_v81_r2_independent_review_prompt.md)"
