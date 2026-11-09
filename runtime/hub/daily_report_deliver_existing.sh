#!/bin/bash
# Reserved no_agent job fa3182fe5911; the original durable report intent owns send.
# Empty stdout prevents Hermes from sending a second copy of the script output.
set -eu
export TZ=Asia/Shanghai
export HERMES_HOME=/opt/quant-fabric/09_configs/hermes
ROOT=/opt/quant-fabric
PYTHON="$ROOT/06_services/hermes/hermes0230-native-2bd378ed-r1/tools/python-3.14.9+20261021-linux-x64/bin/python3.14"
exec "$PYTHON" -I -B "$ROOT/10_scripts/operating_report.py" deliver
