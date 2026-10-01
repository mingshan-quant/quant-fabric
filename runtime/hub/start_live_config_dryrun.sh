#!/bin/bash
set -e
cd /opt/quant-fabric/09_configs/freqtrade

# Source API keys
source .env.freqtrade
export BINANCE_API_KEY BINANCE_API_SECRET FREQTRADE__EXCHANGE__KEY FREQTRADE__EXCHANGE__SECRET

# Start live-config dry-run
exec /opt/quant-fabric/06_services/freqtrade/venv/bin/freqtrade trade \
  --config /opt/quant-fabric/09_configs/freqtrade/config_live_small.json \
  --dry-run \
  --strategy-path /opt/quant-fabric/15_strategy_lab/user_data/strategies \
  >> /opt/quant-fabric/05_logs/freqtrade/freqtrade_live_small_stdout.log \
  2>> /opt/quant-fabric/05_logs/freqtrade/freqtrade_live_small_stderr.log
