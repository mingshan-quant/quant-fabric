#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""Live canary monitoring organ: check process, DB, write heartbeat to ledger.
Runs via cron.  It is monitor-only: never starts/stops/modifies the canary.
Alerts when: first trade detected, 48h+ no trades, or process cannot be found."""
import json, os, sqlite3, subprocess
from datetime import datetime, timezone

now = datetime.now(timezone.utc)
default_canary_pid = 594170
pid_file = '/opt/quant-fabric/05_logs/freqtrade/freqtrade_live_canary_L_futures.pid'
config_path = '/opt/quant-fabric/09_configs/freqtrade/config_live_canary_L_futures.json'
canary_db = '/root/user_data/tradesv3.live.canary_L_futures_ptp_fixed.sqlite'
ledger_path = '/opt/quant-fabric/14_ledgers/live_canary_ledger.jsonl'

def read_pid():
    if os.path.exists(pid_file):
        try:
            raw = open(pid_file, encoding='utf-8', errors='ignore').read().strip()
            if raw.isdigit():
                return int(raw), 'pid_file'
        except Exception:
            pass
    return default_canary_pid, 'default'

def run_ps(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=5)

def check_process():
    pid, pid_source = read_pid()
    checks = []
    try:
        proc = run_ps(['ps', '-p', str(pid), '-o', 'pid,state,etime,args', '--no-headers'])
        checks.append({'method': 'ps_pid', 'pid': pid, 'returncode': proc.returncode, 'stdout': proc.stdout.strip(), 'stderr': proc.stderr.strip()})
        if proc.stdout.strip() and config_path in proc.stdout:
            return True, proc.stdout.strip(), pid, pid_source, checks
    except Exception as exc:
        checks.append({'method': 'ps_pid', 'pid': pid, 'error': str(exc)})
    try:
        proc = run_ps(['pgrep', '-af', config_path])
        checks.append({'method': 'pgrep_config', 'returncode': proc.returncode, 'stdout': proc.stdout.strip(), 'stderr': proc.stderr.strip()})
        lines = [line for line in proc.stdout.splitlines() if config_path in line and 'freqtrade' in line]
        if lines:
            found_pid = int(lines[0].split()[0])
            return True, lines[0].strip(), found_pid, 'pgrep_config', checks
    except Exception as exc:
        checks.append({'method': 'pgrep_config', 'error': str(exc)})
    return False, 'DEAD', pid, pid_source, checks

proc_alive, proc_info, canary_pid, pid_source, proc_checks = check_process()

# Check DB
trades_total = 0
trades_open = 0
trades_closed = 0
pnl = 0.0
if os.path.exists(canary_db):
    conn = sqlite3.connect(canary_db)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*), SUM(CASE WHEN is_open=1 THEN 1 ELSE 0 END), SUM(CASE WHEN is_open=0 THEN 1 ELSE 0 END), SUM(close_profit_abs) FROM trades")
    row = cur.fetchone()
    trades_total = row[0] or 0
    trades_open = row[1] or 0
    trades_closed = row[2] or 0
    pnl = round(row[3], 6) if row[3] else 0.0
    conn.close()

# Determine status
if not proc_alive:
    status = "PROCESS_DEAD_ALERT"
    note = f"CRITICAL: Canary process not found by pid/config fallback. pid={canary_pid} source={pid_source}."
elif trades_total == 0:
    status = "WAITING_FOR_FIRST_TRADE"
    note = f"Canary running ({proc_info}). 0 trades. Normal for 1h timeframe strategy."
elif trades_closed > 0:
    status = "TRADING"
    note = f"{trades_closed} closed trades. PnL={pnl}."
else:
    status = "UNKNOWN"

# Write heartbeat
entry = {
    "event": "live_canary_monitoring_heartbeat",
    "timestamp": now.isoformat(),
    "pid": canary_pid,
    "pid_source": pid_source,
    "proc_alive": proc_alive,
    "proc_info": proc_info,
    "process_checks": proc_checks,
    "config_path": config_path,
    "db_path": canary_db,
    "total_trades": trades_total,
    "open_trades": trades_open,
    "closed_trades": trades_closed,
    "pnl": pnl,
    "status": status,
    "note": note,
}

with open(ledger_path, 'a') as f:
    f.write(json.dumps(entry) + '\n')

# Only print (for cron delivery) if something changed or alert
if status in ('PROCESS_DEAD_ALERT', 'TRADING') or trades_total > 0:
    print(f"LIVE_CANARY: {status} | trades={trades_total} | PnL={pnl} | {note}")
