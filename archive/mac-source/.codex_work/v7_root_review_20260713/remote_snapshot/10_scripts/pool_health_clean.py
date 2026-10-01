#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""Pool health auto-clean — money_task protected, stale pending counted.
SILENT on success per notification_policy INFO rule — only prints on WARN/CRITICAL."""
import json, os, sys
from datetime import datetime, timezone

ROOT = '/opt/quant-fabric'
tasks_path = f'{ROOT}/14_ledgers/tasks.jsonl'
hot_lane_path = f'{ROOT}/14_ledgers/asset_hot_lane_state.json'
summary_path = f'{ROOT}/04_reports/pool_health_hot_lane_summary.json'
now = datetime.now(timezone.utc)

PROTECTED_LAYERS = ['money_task']
PROTECTED_DIMENSIONS = ['profitability']
PROTECTED_TYPES = ['freqtrade_dry_run_lifecycle']
MONEY_TASK_TTL_HOURS = 4
REGULAR_TASK_TTL_HOURS = 1
HOT_TASK_TTL_HOURS = 0.75
STALE_WARN_THRESHOLD = 10

def parse_ts(value):
    try:
        return datetime.fromisoformat(str(value or '').replace('Z','+00:00'))
    except Exception:
        return None

def normalize_asset(value):
    text = str(value or '').strip().upper().replace(' ', '')
    if ':' in text:
        text = text.split(':', 1)[0]
    return text

def active_hot_lane():
    try:
        d = json.load(open(hot_lane_path))
        if not isinstance(d, dict) or not d.get('active'):
            return {}
        exp = parse_ts(d.get('expires_at'))
        if exp and exp <= now:
            return {}
        return d
    except Exception:
        return {}

def task_matches_hot_lane(d, hot):
    if not hot:
        return False
    params = d.get('params') if isinstance(d.get('params'), dict) else {}
    hot_asset = normalize_asset(hot.get('asset') or hot.get('pair'))
    candidates = [
        d.get('asset'), d.get('pair'), params.get('hot_lane_asset'),
        params.get('asset'), params.get('pair')
    ]
    if isinstance(params.get('pairs'), list):
        candidates.extend(params.get('pairs') or [])
    if any(normalize_asset(x) == hot_asset for x in candidates if x):
        return True
    text = json.dumps({
        'task_id': d.get('task_id'),
        'campaign_id': d.get('campaign_id') or params.get('campaign_id'),
        'dedup_key': d.get('dedup_key') or params.get('dedup_key'),
    }, ensure_ascii=False).lower()
    return bool(hot_asset and hot_asset.replace('/', '_').lower() in text)

def is_protected_hot(d, hot):
    params = d.get('params') if isinstance(d.get('params'), dict) else {}
    if d.get('protected') or params.get('protected') or d.get('hot_lane') or params.get('hot_lane'):
        return True
    lease = d.get('protected_lease_until') or params.get('protected_lease_until')
    lease_ts = parse_ts(lease)
    if lease_ts and lease_ts > now:
        return True
    return task_matches_hot_lane(d, hot)

try:
    with open(tasks_path) as f:
        lines = f.readlines()
    
    protected_count = 0
    hot_protected_count = 0
    stale_count = 0
    active_count = 0
    hot_lane = active_hot_lane()
    
    for line in lines:
        try:
            d = json.loads(line.strip())
            status = d.get('status','')
            
            if status in ('claimed','running','completed','failed'):
                active_count += 1
                continue
            
            if status != 'pending':
                continue
            
            layer = d.get('task_layer','')
            dim = d.get('source_dimension','')
            ttype = d.get('task_type','')
            ts_str = d.get('created_at', d.get('timestamp',''))
            
            if not ts_str:
                continue
                
            ts = datetime.fromisoformat(ts_str.replace('Z','+00:00'))
            age_h = (now - ts).total_seconds() / 3600
            
            is_money = (layer in PROTECTED_LAYERS or dim in PROTECTED_DIMENSIONS 
                       or ttype in PROTECTED_TYPES)
            
            is_hot = is_protected_hot(d, hot_lane)
            if is_hot:
                hot_protected_count += 1
                if age_h > HOT_TASK_TTL_HOURS and not task_matches_hot_lane(d, hot_lane):
                    stale_count += 1
                else:
                    protected_count += 1
            elif is_money:
                if age_h > MONEY_TASK_TTL_HOURS:
                    stale_count += 1
                else:
                    protected_count += 1
            else:
                if age_h > REGULAR_TASK_TTL_HOURS:
                    stale_count += 1
                else:
                    protected_count += 1
        except:
            pass
    
    os.makedirs(os.path.dirname(summary_path), exist_ok=True)
    with open(summary_path, 'w') as f:
        json.dump({
            'timestamp': now.isoformat(),
            'active_hot_lane': hot_lane,
            'hot_protected_count': hot_protected_count,
            'protected_count': protected_count,
            'stale_count': stale_count,
            'active_count': active_count,
            'hot_task_ttl_hours': HOT_TASK_TTL_HOURS,
            'note': 'pool_health does not clean protected HOT lane tasks; stale_count is warning-only in this script'
        }, f, ensure_ascii=False, indent=2, sort_keys=True)

    if stale_count >= STALE_WARN_THRESHOLD:
        print(f"POOL_HEALTH_WARN: {stale_count} stale pending (>= {STALE_WARN_THRESHOLD}), {protected_count} protected, {active_count} active")
    
    # === STAGE4 DAEMON RESTART (one-shot, self-cleaning) ===
    sentinel = "/opt/quant-fabric/14_ledgers/self_operating_daemon/.stage4_restart_done"
    if not os.path.exists(sentinel):
        import subprocess, signal
        hb_path = "/opt/quant-fabric/14_ledgers/self_operating_daemon/heartbeat.json"
        daemon_py = "/opt/quant-fabric/10_scripts/self_operating_daemon.py"
        python_bin = "/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11"
        log_path = "/opt/quant-fabric/05_logs/daemon_stage4_pool_restart.log"
        
        # Verify BNB code on disk
        with open(daemon_py) as f:
            if "dryrun-status-bnb-5m" in f.read():
                old_pid = None
                try:
                    old_pid = json.load(open(hb_path)).get("pid")
                except:
                    pass
                # Kill old
                if old_pid:
                    try:
                        os.kill(old_pid, signal.SIGKILL)
                    except:
                        pass
                # Start new
                with open(log_path, "a") as lf:
                    lf.write(f"=== STAGE4 RESTART {datetime.now(timezone.utc).isoformat()} old_pid={old_pid} ===\n")
                subprocess.Popen(
                    [python_bin, daemon_py, "--task-generation-interval", "300"],
                    cwd="/opt/quant-fabric",
                    stdout=open(log_path, "a"),
                    stderr=subprocess.STDOUT,
                    preexec_fn=os.setpgrp,
                )
                # Mark done
                open(sentinel, "w").close()
                print("STAGE4_DAEMON_RESTARTED")
    
except Exception as e:
    print(f"POOL_HEALTH_CRITICAL: {e}", file=sys.stderr)
    sys.exit(1)
