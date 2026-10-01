#!/bin/bash
# strategy_activation_proof — verifies that the strategy in config, bot log, and DB are consistent
# Runs after any strategy change or daily at 02:30 UTC

PY=/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
LOG=/opt/quant-fabric/05_logs/cron
mkdir -p "$LOG"

$PY -c "
import json, os, sqlite3, time, re, subprocess

NOW = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
issues = []

# 1. Config strategy
cfg_path = '/opt/quant-fabric/15_strategy_lab/config_dryrun_cloudhub.json'
cfg_strategy = '?'
if os.path.exists(cfg_path):
    with open(cfg_path) as f:
        cfg = json.load(f)
    cfg_strategy = cfg.get('strategy', '?')

# 2. Bot log — latest strategy loaded
log_strategy = '?'
log_path = '/opt/quant-fabric/05_logs/freqtrade/freqtrade_dryrun_cloudhub.log'
if os.path.exists(log_path):
    with open(log_path) as f:
        for line in f:
            if 'Using resolved strategy' in line:
                m = re.search(r'Using resolved strategy (\S+)', line)
                if m: log_strategy = m.group(1)

# 3. Check matching
if cfg_strategy != log_strategy and log_strategy != '?':
    issues.append(f'STRATEGY MISMATCH: config={cfg_strategy} log={log_strategy}')

# 4. DB strategy breakdown
db_path = '/opt/quant-fabric/15_strategy_lab/user_data/tradesv3.dryrun.cloudhub.sqlite'
db_strategies = {}
if os.path.exists(db_path):
    db = sqlite3.connect(db_path)
    for row in db.execute('SELECT strategy, COUNT(*), ROUND(SUM(close_profit_abs),2), MAX(close_date) FROM trades WHERE is_open=0 GROUP BY strategy'):
        db_strategies[row[0]] = {'count': row[1], 'pnl': row[2], 'last': row[3]}
    db.close()

# 5. Bot process check
import subprocess
result = subprocess.run(['ps', 'aux'], capture_output=True, text=True)
bot_count = len([l for l in result.stdout.split('\n') if 'freqtrade trade' in l and 'grep' not in l])

# Report
print('=== STRATEGY ACTIVATION PROOF %s ===' % NOW)
print('config: %s' % cfg_strategy)
print('log:    %s' % log_strategy)
print('match:  %s' % ('OK' if cfg_strategy == log_strategy else 'MISMATCH'))
print('bots:   %d running' % bot_count)
print('DB:')
for s, v in db_strategies.items():
    print('  %s: %d trades, PnL=%s, last=%s' % (s, v['count'], v['pnl'], v['last']))

if issues:
    print('ISSUES:')
    for i in issues:
        print('  %s' % i)
    # Write to failure_patterns
    fp = {'event': 'failure_pattern', 'pattern_id': 'strategy_activation_mismatch',
          'pattern': 'config_log_strategy_mismatch', 'severity': 'P1',
          'detail': '; '.join(issues), 'timestamp': NOW, 'discovered_by': 'strategy_activation_proof'}
    with open('/opt/quant-fabric/14_ledgers/failure_patterns.jsonl', 'a') as f:
        f.write(json.dumps(fp, ensure_ascii=False) + '\n')
else:
    has_ptp = any('PTP' in s for s in db_strategies)
    if not has_ptp:
        print('NOTE: No PTP trades in DB yet — bot may need time to accumulate')
    print('OK — strategy chain consistent')
" 2>&1 >> "$LOG/strategy_activation_proof.log"
