#!/bin/bash
# COLD resolver shim: Hermes no-agent scripts are resolved from this directory.
set -euo pipefail
exec /opt/quant-fabric/10_scripts/ledger_compactor.sh
