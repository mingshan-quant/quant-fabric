#!/bin/bash
# worker_sleep_sentinel.sh — Worker heartbeat age monitor
# no_agent cron: every 30m, deliver=local (silent)
# Alerts via stdout only when heartbeat_age >2h (empty stdout = silent)
PY=/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
$PY -c "
import json, os
from datetime import datetime, timezone, timedelta

HB_PATH = '/opt/quant-fabric/14_ledgers/heartbeats.jsonl'
ALERT_HOURS = 2

if not os.path.exists(HB_PATH):
    exit(0)

lines = open(HB_PATH).readlines()
latest = {}
for l in lines:
    try:
        d = json.loads(l.strip())
        nid = d.get('node_id','')
        ts = d.get('timestamp','')
        if nid and ts:
            if nid not in latest or ts > latest[nid]['timestamp']:
                latest[nid] = d
    except:
        pass

now = datetime.now(timezone.utc)
alerts = []
for nid in sorted(latest.keys()):
    w = latest[nid]
    ts_str = w.get('timestamp','')
    try:
        hb_ts = datetime.fromisoformat(ts_str.replace('Z','+00:00'))
        age_h = (now - hb_ts).total_seconds() / 3600
        if age_h > ALERT_HOURS:
            v = w.get('worker_version','?')
            cpu = w.get('cpu_percent','?')
            alerts.append(f'🔴 {nid} OFFLINE {age_h:.1f}h v={v} cpu_last={cpu}%')
    except:
        pass

if alerts:
    for a in alerts:
        print(a)

# No alerts = silent stdout = cron scheduler skips delivery
"
