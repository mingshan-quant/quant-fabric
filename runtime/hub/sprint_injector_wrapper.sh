#!/bin/bash
# V5.0 Sprint Injector v3 — includes capability audit injection
ROOT=/opt/quant-fabric
PY=/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
NOW=$(date -Iseconds)
echo "=== SPRINT INJECTOR v3 $NOW ==="

# Inject capability audit tasks if payload exists (one-time)
CAP_PAYLOAD="$ROOT/04_reports/ENG-BNB-CAPABILITY-AUDIT-TASKS-20260621.json"
CAP_DONE="$ROOT/04_reports/.capability_audit_injected"
if [ -f "$CAP_PAYLOAD" ] && [ ! -f "$CAP_DONE" ]; then
    echo "[CAP] Injecting capability audit tasks..."
    $PY $ROOT/10_scripts/safe_task_ingestion.py --payload "$CAP_PAYLOAD" --protect-hot --source "capability_audit" 2>&1
    touch "$CAP_DONE"
fi

# Phase detection: check if scout already completed
SCOUT_DONE=$($PY -c "
import json, os
path='$ROOT/14_ledgers/futures_risk_ledger.jsonl'
if not os.path.exists(path): print('NO'); exit()
with open(path) as f:
    lines=[json.loads(l) for l in f.readlines()[-50:] if l.strip()]
scout_count=sum(1 for l in lines if 'scout' in str(l.get('task_id','')))
print('YES' if scout_count>=10 else 'NO')
" 2>/dev/null)

if [ "$SCOUT_DONE" = "NO" ]; then
    echo "[PHASE 1] Quick Scout mode"
    $PY $ROOT/10_scripts/quick_scout_generator.py 2>&1
    PAYLOAD="$ROOT/04_reports/ENG-BNB-QUICK-SCOUT-20260621.json"
else
    echo "[PHASE 2] Full sweep mode"
    $PY $ROOT/10_scripts/sprint_campaign_generator.py 2>&1
    PAYLOAD="$ROOT/04_reports/ENG-BNB-72H-SPRINT-FULL-SWEEP-20260621.json"
fi

# Check HOT lane
HOT_ACTIVE=$($PY -c "import json; d=json.load(open('$ROOT/14_ledgers/asset_hot_lane_state.json')); print('YES' if d.get('active') else 'NO')" 2>/dev/null)
if [ "$HOT_ACTIVE" != "YES" ]; then echo "ERROR: HOT lane not active"; exit 2; fi

# Inject
$PY $ROOT/10_scripts/safe_task_ingestion.py --payload "$PAYLOAD" --protect-hot --source "sprint_v3" 2>&1

# Gate
$PY $ROOT/10_scripts/ranking_post_gate.py 2>&1

# Report
PENDING=$($PY -c "import json; c=0
with open('$ROOT/14_ledgers/tasks.jsonl') as f:
    for l in f:
        try:
            if json.loads(l.strip()).get('status')=='pending': c+=1
        except: pass
print(c)")
echo "Pending: $PENDING | $( [ "$SCOUT_DONE" = "NO" ] && echo 'SCOUT' || echo 'FULL' )"
