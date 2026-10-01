#!/bin/bash
cd /opt/quant-fabric/15_strategy_lab
exec /opt/quant-fabric/06_services/freqtrade/venv/bin/freqtrade trade \
  --config config_dryrun_cloudhub.json \
  --dry-run \
  >> /opt/quant-fabric/05_logs/freqtrade/freqtrade_spot.log \
  2>&1
