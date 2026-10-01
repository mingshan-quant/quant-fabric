#!/bin/bash
# disk_monitor — checks worker disk space from heartbeat, alerts if <20GB
PY=/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
LOG=/opt/quant-fabric/05_logs/cron
mkdir -p "$LOG"

$PY -c "
import json, sys, time
NOW = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime())
path='/opt/quant-fabric/14_ledgers/latest_node_state.json'
try:
    workers=(json.load(open(path)).get('workers') or {})
except Exception as exc:
    print('DISK_MONITOR_PARSE_ERROR: %s' % type(exc).__name__, file=sys.stderr)
    raise SystemExit(2)

for node in ['local-01', 'local-02']:
    disk = (workers.get(node) or {}).get('disk_free_gb')
    if disk is None:
        print('DISK_MONITOR: %s — no current snapshot data' % node)
        raise SystemExit(3)
    elif disk < 10:
        print('DISK_MONITOR: %s — CRITICAL disk=%sGB <10GB! Immediate cleanup needed.' % (node, disk))
    elif disk < 20:
        print('DISK_MONITOR: %s — WARNING disk=%sGB <20GB. Schedule cleanup.' % (node, disk))
    else:
        print('DISK_MONITOR: %s — OK disk=%sGB' % (node, disk))
" >> "$LOG/disk_monitor.log" 2>> "$LOG/disk_monitor.err"
