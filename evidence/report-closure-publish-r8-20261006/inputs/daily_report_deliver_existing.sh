#!/bin/bash
# Reserved no_agent job fa3182fe5911: same sealed artifact, one durable send intent.
# Empty stdout is intentional: Hermes must not deliver a second copy of this script's output.
set -eu
export TZ=Asia/Shanghai
export HERMES_HOME=/opt/quant-fabric/09_configs/hermes
exec /opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python \
    /opt/quant-fabric/10_scripts/operating_report.py deliver
