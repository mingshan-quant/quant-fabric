#!/usr/bin/env bash
set -euo pipefail

export HERMES_HOME=/opt/quant-fabric/09_configs/hermes
set -a
. /opt/quant-fabric/09_configs/hermes/.env
set +a

exec /opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/hermes \
  --in /opt/quant-fabric \
  --reasoning high \
  --toolsets terminal,file \
  --usage-file /opt/quant-fabric/04_reports/v9_hermes_post_activation_runtime_integrity_review_usage_20260825.json \
  --oneshot "$(cat /opt/quant-fabric/04_reports/hermes_v9_post_activation_runtime_integrity_review_prompt.md)"
