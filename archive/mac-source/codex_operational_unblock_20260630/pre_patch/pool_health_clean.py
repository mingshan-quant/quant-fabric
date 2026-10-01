#!/usr/bin/env python3
"""pool_health_probe auto-clean organ — runs as cron no_agent watchdog.
Threshold: pending > 10 AND (state_reset > 0 OR retry > 2) → auto-clean.
POLICY:
  - Normal clean: SILENT (writes ledger only, no QQ push)
  - Exception: PRINTS to stdout → cron delivers to QQ as alert
Exception triggers:
  - Clean executed but pending still >15 after clean
  - state_reset persists >=2 consecutive rounds
  - Clean failed (file error)
  - Pending >30 (emergency)
"""
import json, shutil, os, subprocess, sys
from datetime import datetime, timezone

TASKS_PATH = "/opt/quant-fabric/14_ledgers/tasks.jsonl"
LEGACY_TASKS_PATH = "/opt/quant-fabric/02_tasks/tasks.jsonl"
ACTIONS_PATH = "/opt/quant-fabric/14_ledgers/self_audit_actions.jsonl"
BACKUP_PATH = "/opt/quant-fabric/14_ledgers/tasks.jsonl.bak.auto"
LEGACY_BACKUP_PATH = "/opt/quant-fabric/02_tasks/tasks.jsonl.bak.pool_health"
STATE_PATH = "/opt/quant-fabric/14_ledgers/pool_health_state.json"
REPORT_PATH = "/opt/quant-fabric/04_reports/pool_health_02_tasks_latest_shadow.json"
BRIDGE_REPORT_PATH = "/opt/quant-fabric/04_reports/pool_health_reliable_bridge_latest.json"
SAFE_INGESTION_SCRIPT = "/opt/quant-fabric/10_scripts/safe_task_ingestion.py"
SAFE_INGESTION_PAYLOADS = [
    ("/opt/quant-fabric/14_ledgers/hub_72h_ingestion_payload.json", "pool_health_reliable_bridge_hub_72h"),
]
PARAM_MATRIX_ABSORBER = "/opt/quant-fabric/10_scripts/evidence_index_parameter_matrix_absorber.py"
BNB_FACTORY_STATE = "/opt/quant-fabric/10_scripts/bnb_factory_state_v2.py"
BNB_FACTORY_STAGE3 = "/opt/quant-fabric/10_scripts/bnb_factory_stage3.py"
TERMINAL_STATUSES = {"completed", "accepted", "success", "failed", "partial", "archived", "superseded", "stale", "stale_claim", "need_worker_upgrade"}

def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH) as f:
            return json.load(f)
    return {"consecutive_state_reset_rounds": 0, "last_clean_pending": 0}

def save_state(s):
    with open(STATE_PATH, "w") as f:
        json.dump(s, f)

def read_jsonl(path):
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if isinstance(obj, dict):
                rows.append(obj)
    return rows

def payload_task_ids(path):
    if not os.path.exists(path):
        return []
    try:
        payload = json.load(open(path))
    except Exception:
        return []
    if isinstance(payload, dict) and isinstance(payload.get("tasks"), list):
        rows = payload["tasks"]
    elif isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = [payload]
    else:
        rows = []
    return [str(row.get("task_id")) for row in rows if isinstance(row, dict) and row.get("task_id")]

def task_id_seen(task_id):
    for path in (TASKS_PATH, LEGACY_TASKS_PATH):
        if not os.path.exists(path):
            continue
        try:
            with open(path, errors="ignore") as handle:
                for line in handle:
                    if task_id and task_id in line:
                        try:
                            if json.loads(line).get("task_id") == task_id:
                                return True
                        except Exception:
                            continue
        except Exception:
            continue
    return False

def append_action(obj):
    with open(ACTIONS_PATH, "a") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")

def run_cmd(cmd, timeout=120):
    proc = subprocess.run(cmd, universal_newlines=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    return {
        "cmd": cmd,
        "returncode": proc.returncode,
        "stdout_tail": proc.stdout[-1600:],
        "stderr_tail": proc.stderr[-1600:],
        "ok": proc.returncode == 0,
    }

def run_reliable_bridges(now):
    """Run low-cost bridges from reliable pool-health cron.

    This replaces Hermes one-shot dependency for critical task ingestion and
    evidence-index absorption.  It stays silent unless work is done or an error
    occurs.
    """
    bridge = {
        "event": "pool_health_reliable_bridge",
        "timestamp": now.isoformat(),
        "safe_ingestion": [],
        "parameter_matrix_absorber": None,
        "bnb_factory_state": None,
        "bnb_factory_stage3": None,
        "alerts": [],
    }
    for payload, source in SAFE_INGESTION_PAYLOADS:
        ids = payload_task_ids(payload)
        missing = [tid for tid in ids if not task_id_seen(tid)]
        item = {"payload": payload, "source": source, "task_ids": ids, "missing_task_ids": missing}
        if missing and os.path.exists(SAFE_INGESTION_SCRIPT):
            result = run_cmd([sys.executable, SAFE_INGESTION_SCRIPT, "--payload", payload, "--source", source, "--protect-hot"])
            item["run"] = result
            if not result.get("ok"):
                bridge["alerts"].append(f"SAFE_INGESTION_FAILED:{payload}:{result.get('returncode')}")
        bridge["safe_ingestion"].append(item)

    if os.path.exists(PARAM_MATRIX_ABSORBER):
        result = run_cmd([sys.executable, PARAM_MATRIX_ABSORBER], timeout=180)
        bridge["parameter_matrix_absorber"] = result
        if not result.get("ok"):
            bridge["alerts"].append(f"PARAM_MATRIX_ABSORBER_FAILED:{result.get('returncode')}")

    if os.path.exists(BNB_FACTORY_STATE):
        result = run_cmd([sys.executable, BNB_FACTORY_STATE], timeout=120)
        bridge["bnb_factory_state"] = result
        if not result.get("ok"):
            bridge["alerts"].append(f"BNB_FACTORY_STATE_FAILED:{result.get('returncode')}")

    if os.path.exists(BNB_FACTORY_STAGE3):
        result = run_cmd([sys.executable, BNB_FACTORY_STAGE3], timeout=120)
        bridge["bnb_factory_stage3"] = result
        if not result.get("ok"):
            bridge["alerts"].append(f"BNB_FACTORY_STAGE3_FAILED:{result.get('returncode')}")

    try:
        with open(BRIDGE_REPORT_PATH, "w") as f:
            json.dump(bridge, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    did_work = any(x.get("run") for x in bridge["safe_ingestion"]) or bool(
        bridge.get("parameter_matrix_absorber", {}).get("stdout_tail", "").find('"new_entries": 0') == -1
    )
    if bridge["alerts"] or did_work:
        append_action({
            "event": "self_audit_action",
            "organ": "pool_health_probe",
            "action": "reliable_bridge_tick",
            "timestamp": now.isoformat(),
            "status": "failed" if bridge["alerts"] else "completed",
            "alerts": bridge["alerts"],
            "report_path": BRIDGE_REPORT_PATH,
            "silent": not bool(bridge["alerts"]),
        })
    return bridge

def latest_by_task(rows):
    latest = {}
    for row in rows:
        tid = row.get("task_id")
        if tid:
            latest[tid] = row
    return latest

def archive_legacy_02_tasks(now):
    """Append-only archive legacy 02_tasks rows already terminal in canonical ledger.

    The API reads legacy first and canonical second, so canonical normally wins.
    This guard keeps old legacy pending rows from being misread by tools or future
    regressions.  It only archives latest legacy states that are still pending.
    """
    if not os.path.exists(LEGACY_TASKS_PATH):
        return {"enabled": False, "archived": 0, "reason": "legacy_missing"}
    canonical = latest_by_task(read_jsonl(TASKS_PATH))
    legacy_rows = read_jsonl(LEGACY_TASKS_PATH)
    legacy = latest_by_task(legacy_rows)
    safe = []
    genuine = []
    for tid, row in legacy.items():
        if row.get("status") != "pending":
            continue
        c = canonical.get(tid, {})
        c_status = c.get("status")
        if c_status in TERMINAL_STATUSES:
            safe.append((tid, row, c_status))
        else:
            genuine.append((tid, row, c_status or "missing"))
    report = {
        "generated_at": now.isoformat(),
        "type": "LATEST_STATE_SHADOW_AND_ARCHIVE",
        "legacy_latest_pending": len(safe) + len(genuine),
        "safe_to_archive": len(safe),
        "genuine_active_pending": len(genuine),
        "safe_task_ids": [tid for tid, _, _ in safe],
        "genuine_sample": [
            {"task_id": tid, "task_type": row.get("task_type"), "target_node": row.get("target_node"), "canonical_status": c_status}
            for tid, row, c_status in genuine[:20]
        ],
    }
    try:
        with open(REPORT_PATH, "w") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    if not safe:
        return {**report, "archived": 0}
    try:
        shutil.copy(LEGACY_TASKS_PATH, LEGACY_BACKUP_PATH)
    except Exception as exc:
        return {**report, "archived": 0, "backup_error": str(exc)}
    with open(LEGACY_TASKS_PATH, "a") as f:
        for tid, row, c_status in safe:
            archive = dict(row)
            archive.update({
                "event": "task_lifecycle",
                "timestamp": now.isoformat(),
                "status": "archived",
                "previous_status": "pending",
                "archived_by": "pool_health_legacy_02_tasks_latest_state_guard",
                "archive_reason": "canonical_14_ledgers_terminal",
                "canonical_status": c_status,
            })
            f.write(json.dumps(archive, ensure_ascii=False) + "\n")
    action = {
        "event": "self_audit_action",
        "organ": "pool_health_probe",
        "action": "legacy_02_tasks_safe_archive",
        "timestamp": now.isoformat(),
        "archived": len(safe),
        "backup_path": LEGACY_BACKUP_PATH,
        "report_path": REPORT_PATH,
        "status": "completed",
        "silent": True,
    }
    with open(ACTIONS_PATH, "a") as f:
        f.write(json.dumps(action, ensure_ascii=False) + "\n")
    return {**report, "archived": len(safe), "backup_path": LEGACY_BACKUP_PATH}

def main():
    now = datetime.now(timezone.utc)
    state = load_state()
    alert = []
    bridge_result = run_reliable_bridges(now)
    alert.extend(bridge_result.get("alerts") or [])
    legacy_result = archive_legacy_02_tasks(now)
    
    if not os.path.exists(TASKS_PATH):
        return
    
    with open(TASKS_PATH) as f:
        all_lines = [l for l in f if l.strip()]
    
    pending_tasks = []
    for line in all_lines:
        if '"pending"' in line:
            try:
                pending_tasks.append(json.loads(line))
            except:
                pass
    
    state_reset_count = sum(1 for t in pending_tasks if 'state_reset' in t.get('task_type',''))
    retry_count = sum(1 for t in pending_tasks if 'retry' in t.get('task_id','').lower())
    total = len(pending_tasks)
    
    if total > 30:
        alert.append(f"POOL_EMERGENCY: {total} pending tasks!")
    
    if state_reset_count > 0:
        state["consecutive_state_reset_rounds"] += 1
    else:
        state["consecutive_state_reset_rounds"] = 0
    
    if state["consecutive_state_reset_rounds"] >= 2:
        alert.append(f"STATE_RESET_PERSISTENT: {state['consecutive_state_reset_rounds']} consecutive rounds")
    
    if total <= 10 and state_reset_count == 0 and retry_count <= 2:
        state["last_clean_pending"] = total
        save_state(state)
        return  # Silent — pool healthy
    
    try:
        shutil.copy(TASKS_PATH, BACKUP_PATH)
    except Exception as e:
        alert.append(f"CLEAN_BACKUP_FAILED: {e}")
        print("\n".join(alert))
        return
    
    keep_tasks = []
    for t in pending_tasks:
        tid = t.get('task_id','')
        ttype = t.get('task_type','')
        
        if 'state_reset' in ttype:
            continue
        if 'retry' in tid.lower():
            continue
        if tid.startswith('organ-') or tid.startswith('regime-'):
            keep_tasks.append(t)
            continue
        
        created = t.get('created_at','') or t.get('timestamp','')
        if 'freshness' in ttype and created:
            try:
                ct = datetime.fromisoformat(created.replace('Z','+00:00'))
                if (now - ct).total_seconds() < 1800:
                    keep_tasks.append(t)
                    continue
            except:
                pass
        if created:
            try:
                ct = datetime.fromisoformat(created.replace('Z','+00:00'))
                if (now - ct).total_seconds() < 600:
                    keep_tasks.append(t)
                    continue
            except:
                pass
    
    lines = [json.dumps({
        "event": "task_pool_auto_clean",
        "timestamp": now.isoformat(),
        "organ": "pool_health_probe",
        "action": "auto_clean_executed",
        "previous_pending": total,
        "removed_state_reset": state_reset_count,
        "removed_retry": retry_count,
        "kept": len(keep_tasks),
        "silent": True
    })]
    
    for t in keep_tasks:
        lines.append(json.dumps(t))
    
    with open(TASKS_PATH, "w") as f:
        f.write("\n".join(lines) + "\n")
    
    action = json.dumps({
        "event": "self_audit_action",
        "organ": "pool_health_probe",
        "action": "auto_clean_executed",
        "timestamp": now.isoformat(),
        "detail": f"Clean: {total}→{len(keep_tasks)} pending. state_reset={state_reset_count} retry={retry_count} removed.",
        "status": "completed",
        "silent": True
    })
    with open(ACTIONS_PATH, "a") as f:
        f.write(action + "\n")
    
    state["last_clean_pending"] = len(keep_tasks)
    state["consecutive_state_reset_rounds"] = 0
    
    if len(keep_tasks) > 15:
        alert.append(f"POOL_STILL_HIGH: {len(keep_tasks)} pending after clean")
    if state_reset_count >= 5:
        alert.append(f"LARGE_STATE_RESET_REMOVED: {state_reset_count} tasks")
    
    save_state(state)
    
    if alert:
        print("pool_health_alert: " + " | ".join(alert))

def compact_ledgers():
    """A1 auto-compaction: check ledger sizes, compact if bloated."""
    LEDGER_DIR = "/opt/quant-fabric/14_ledgers"
    BACKUP_DIR = "/opt/quant-fabric/08_backups/ledgers"
    THRESHOLDS = {
        "self_audit_organs.jsonl": 5000,
        "worker_utilization.jsonl": 10000,
        "five_dimension_self_question.jsonl": 2000,
    }
    KEEP_LINES = 500
    compacted = []
    for fname, threshold in THRESHOLDS.items():
        fpath = os.path.join(LEDGER_DIR, fname)
        if not os.path.exists(fpath): continue
        lines = sum(1 for _ in open(fpath))
        if lines <= threshold: continue
        os.makedirs(BACKUP_DIR, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup = os.path.join(BACKUP_DIR, f"{fname.replace('.jsonl','')}_archive_{ts}.jsonl")
        all_lines = open(fpath).readlines()
        with open(backup, "w") as bf:
            for l in all_lines[:-KEEP_LINES]: bf.write(l)
        with open(fpath, "w") as f:
            for l in all_lines[-KEEP_LINES:]: f.write(l)
        compacted.append(f"{fname}: {lines}→{KEEP_LINES}")
    if compacted:
        # Silent log — A1 self-maintenance, no QQ alert
        log = {"event": "ledger_auto_compact", "timestamp": datetime.now(timezone.utc).isoformat(),
               "compacted": compacted}
        with open(os.path.join(LEDGER_DIR, "self_audit_actions.jsonl"), "a") as f:
            f.write(json.dumps(log) + "\n")

if __name__ == "__main__":
    main()
    compact_ledgers()
