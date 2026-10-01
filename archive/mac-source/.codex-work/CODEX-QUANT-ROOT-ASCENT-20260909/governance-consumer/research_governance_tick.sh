#!/usr/bin/env bash
set -euo pipefail
umask 077
export QF_ROOT=/opt/quant-fabric
export HERMES_HOME=/opt/quant-fabric/09_configs/hermes
export PYTHONDONTWRITEBYTECODE=1
exec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python \
  /opt/quant-fabric/10_scripts/research_governance_consumer.py --run
