#!/bin/bash
F=/opt/quant-fabric/06_services/freqtrade/venv/bin/freqtrade
H=/opt/quant-fabric/15_strategy_lab/config_dryrun_cloudhub_hbs.json
P=/opt/quant-fabric/15_strategy_lab/config_dryrun_cloudhub_ptp_fixed.json
S=/opt/quant-fabric/15_strategy_lab/user_data/strategies
pkill -f "freqtrade trade.*hbs" 2>/dev/null
pkill -f "freqtrade trade.*ptp" 2>/dev/null
sleep 2
cd /root
nohup $F trade --config $H --dry-run --strategy-path $S > /dev/null 2>&1 &
echo "HBS: PID $!"
nohup $F trade --config $P --dry-run --strategy-path $S > /dev/null 2>&1 &
echo "PTP: PID $!"
echo "Bots restarted"
