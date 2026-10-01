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
import fcntl
import json, shutil, os, subprocess, sys
from datetime import datetime, timezone

TASKS_PATH = "/opt/quant-fabric/14_ledgers/tasks.jsonl"
RESULTS_PATH = "/opt/quant-fabric/14_ledgers/results.jsonl"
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

def tail_jsonl(path, max_bytes=64 * 1024 * 1024):
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, "rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        start = max(0, size - max_bytes)
        handle.seek(start)
        raw = handle.read()
    if start:
        raw = raw.split(b"\n", 1)[-1]
    for line in raw.splitlines():
        try:
            row = json.loads(line.decode("utf-8", "replace"))
        except Exception:
            continue
        if isinstance(row, dict):
            rows.append(row)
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

def append_task_lifecycle(obj):
    """Durably append a canonical task lifecycle row."""
    lock_path = TASKS_PATH + ".lock"
    line = json.dumps(obj, ensure_ascii=False) + "\n"
    with open(lock_path, "a+") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        with open(TASKS_PATH, "a") as task_file:
            task_file.write(line)
            task_file.flush()
            os.fsync(task_file.fileno())
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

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

def is_protected_pending(task, now):
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    priority = task.get("priority", params.get("priority", 0))
    try:
        if int(priority or 0) >= 90:
            return True
    except (TypeError, ValueError):
        pass
    if (
        task.get("protected")
        or params.get("protected")
        or task.get("hot_lane")
        or params.get("hot_lane")
    ):
        return True
    lease = task.get("protected_lease_until") or params.get("protected_lease_until")
    if lease:
        try:
            return datetime.fromisoformat(str(lease).replace("Z", "+00:00")) > now
        except (TypeError, ValueError):
            pass
    return False

def reconcile_truth_backed_active(now):
    """Append terminal lifecycle for active rows that already have a result."""
    states = latest_by_task(read_jsonl(TASKS_PATH))
    active_ids = {
        task_id
        for task_id, row in states.items()
        if row.get("status") in {"claimed", "running"}
    }
    if not active_ids:
        return []
    result_by_task = {}
    for row in tail_jsonl(RESULTS_PATH):
        task_id = row.get("task_id")
        if task_id in active_ids:
            result_by_task[task_id] = row
    repaired = []
    for task_id in sorted(active_ids & result_by_task.keys()):
        task = states[task_id]
        result = result_by_task[task_id]
        result_status = str(result.get("status") or "").lower()
        lifecycle_status = "completed" if result_status == "success" else (
            result_status or "partial"
        )
        append_task_lifecycle({
            "event": "task_lifecycle",
            "task_id": task_id,
            "task_type": task.get("task_type"),
            "target_node": task.get("target_node"),
            "status": lifecycle_status,
            "previous_status": task.get("status"),
            "result_status": result_status,
            "timestamp": now.isoformat(),
            "completed_at": (
                result.get("completed_at")
                or result.get("timestamp")
                or now.isoformat()
            ),
            "completed_by": result.get("node_id"),
            "reconciled_by": "pool_health_results_first_v2",
            "reconcile_reason": "terminal_result_exists_for_active_task",
        })
        repaired.append(task_id)
    return repaired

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
    repaired_active = reconcile_truth_backed_active(now)
    if repaired_active:
        append_action({
            "event": "self_audit_action",
            "organ": "pool_health_probe",
            "action": "results_first_lifecycle_reconcile",
            "timestamp": now.isoformat(),
            "status": "completed",
            "repaired_task_ids": repaired_active,
            "repair_count": len(repaired_active),
            "silent": True,
        })
    
    if not os.path.exists(TASKS_PATH):
        return
    
    # Canonical task truth is latest-state by task_id. Looking at every
    # historical pending row revives terminal tasks and corrupts pool health.
    pending_tasks = [
        row for row in latest_by_task(read_jsonl(TASKS_PATH)).values()
        if row.get("status") == "pending"
    ]
    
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
    
    archive_tasks = []
    for t in pending_tasks:
        tid = t.get('task_id','')
        ttype = t.get('task_type','')

        if is_protected_pending(t, now):
            continue
        
        if 'state_reset' in ttype:
            archive_tasks.append((t, "state_reset_cleanup"))
            continue
        if 'retry' in tid.lower():
            archive_tasks.append((t, "retry_cleanup"))
            continue
        if tid.startswith('organ-') or tid.startswith('regime-'):
            continue
        
        created = t.get('created_at','') or t.get('timestamp','')
        if 'freshness' in ttype and created:
            try:
                ct = datetime.fromisoformat(created.replace('Z','+00:00'))
                if (now - ct).total_seconds() < 1800:
                    continue
            except:
                pass
        if created:
            try:
                ct = datetime.fromisoformat(created.replace('Z','+00:00'))
                if (now - ct).total_seconds() < 600:
                    continue
            except:
                pass

        archive_tasks.append((t, "stale_low_value_pending"))

    for task, reason in archive_tasks:
        append_task_lifecycle({
            "event": "task_lifecycle",
            "task_id": task.get("task_id"),
            "task_type": task.get("task_type"),
            "target_node": task.get("target_node"),
            "status": "archived",
            "previous_status": "pending",
            "timestamp": now.isoformat(),
            "archived_by": "pool_health_latest_state_append_only_v2",
            "archive_reason": reason,
            "priority": task.get("priority", (task.get("params") or {}).get("priority")),
        })
    
    action = json.dumps({
        "event": "self_audit_action",
        "organ": "pool_health_probe",
        "action": "auto_clean_executed",
        "timestamp": now.isoformat(),
        "detail": f"Append-only archive: pending={total} archived={len(archive_tasks)} state_reset={state_reset_count} retry={retry_count}.",
        "status": "completed",
        "silent": True
    })
    with open(ACTIONS_PATH, "a") as f:
        f.write(action + "\n")
    
    remaining_pending = total - len(archive_tasks)
    state["last_clean_pending"] = remaining_pending
    state["consecutive_state_reset_rounds"] = 0
    
    if remaining_pending > 15:
        alert.append(f"POOL_STILL_HIGH: {remaining_pending} pending after clean")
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
    # Destructive ledger rotation belongs to the dedicated compactor, whose
    # reader and rollback gates are still check-only. Pool health must not
    # rewrite audit ledgers as a side effect of task cleanup.
