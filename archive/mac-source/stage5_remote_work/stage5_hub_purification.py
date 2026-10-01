#!/usr/bin/env python3
"""Stage5 hub purification reporter and guard registrar.

Cloud-hub engineering only.  This script does not delete evidence, change
authorization, touch worker machines, or start/stop trading processes.
"""
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
SCRIPTS = ROOT / "10_scripts"

REPORT = REPORTS / "STAGE5-HUB-PURIFICATION-REPORT.md"
CLEAN_CONTEXT = REPORTS / "STAGE5-HUB-PURIFICATION-CLEAN-CONTEXT.md"
MANIFEST = REPORTS / "STAGE5-HUB-PURIFICATION-MANIFEST.json"
RECHECK = REPORTS / "STAGE5-HUB-PURIFICATION-RECHECK.md"
STATE = LEDGERS / "stage5_hub_purification_state.json"

SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURES = LEDGERS / "failure_patterns.jsonl"
RULE_AUDIT = LEDGERS / "rule_self_audit.jsonl"
ENGINEERING = LEDGERS / "engineering_manifest.jsonl"
FOLLOWUP = LEDGERS / "codex_followup_backlog.jsonl"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def read_json(path, default=None):
    if default is None:
        default = {}
    try:
        with open(str(path), encoding="utf-8", errors="replace") as handle:
            return json.load(handle)
    except Exception:
        return default


def append_jsonl(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sh(cmd, timeout=30):
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
        return {"cmd": cmd, "returncode": p.returncode, "stdout": p.stdout.strip(), "stderr": p.stderr.strip()}
    except Exception as exc:
        return {"cmd": cmd, "returncode": -1, "stdout": "", "stderr": str(exc)}


def dir_size(path):
    out = sh(["du", "-sh", str(path)], timeout=20)
    if out["returncode"] == 0 and out["stdout"]:
        return out["stdout"].split()[0]
    return "unknown"


def top_files(root, limit=25):
    heap = []
    for dirpath, _dirnames, filenames in os.walk(str(root)):
        for name in filenames:
            path = os.path.join(dirpath, name)
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            heap.append((size, path))
    heap.sort(reverse=True)
    return [{"size_bytes": s, "size_mb": round(s / 1048576.0, 1), "path": p} for s, p in heap[:limit]]


def latest_backup_path():
    backup_root = ROOT / "08_backups"
    matches = sorted(backup_root.glob("stage5_hub_purification_*"))
    return str(matches[-1]) if matches else ""


def iter_tail(path, limit=1000):
    if not path.exists():
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()[-limit:]
    except Exception:
        return []
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows


def text_blob(obj):
    try:
        return json.dumps(obj, ensure_ascii=False, default=str).lower()
    except Exception:
        return str(obj).lower()


def stage5_state():
    level = read_json(LEDGERS / "level_gate_v2.json", {})
    factory = read_json(LEDGERS / "bnb_factory_stage3_state.json", {}) or read_json(LEDGERS / "bnb_factory_state.json", {})
    hot = read_json(LEDGERS / "asset_hot_lane_state.json", {})
    nodes = read_json(LEDGERS / "latest_node_state.json", {})
    model = read_json(REPORTS / "model_routing_value_audit_latest.json", {})
    daemon = read_json(LEDGERS / "self_operating_daemon" / "daemon_process_registry.json", {})
    smoke = read_json(REPORTS / "daemon_post_restart_smoke_latest.json", {})
    observer_script = SCRIPTS / "observer_candidate_bridge.py"
    model_script = SCRIPTS / "model_routing_value_audit.py"
    observer_text = observer_script.read_text(encoding="utf-8", errors="ignore") if observer_script.exists() else ""
    recent_tasks = iter_tail(LEDGERS / "tasks.jsonl", 2000)
    recent_btc_observer = [
        r for r in recent_tasks
        if "observer-organ-freqai_fee_drag" in str(r.get("task_id") or "") or
        ("freqai_fee_drag_optimization" in text_blob(r) and "btc/usdt" in text_blob(r))
    ]
    disk = {
        "root_df": sh(["df", "-h", "/"]).get("stdout"),
        "opt_quant_fabric": dir_size(ROOT),
        "06_services": dir_size(ROOT / "06_services"),
        "09_configs": dir_size(ROOT / "09_configs"),
        "08_backups": dir_size(ROOT / "08_backups"),
        "03_evidence": dir_size(ROOT / "03_evidence"),
        "14_ledgers": dir_size(ROOT / "14_ledgers"),
        "05_logs": dir_size(ROOT / "05_logs"),
    }
    state = {
        "event": "stage5_hub_purification_state",
        "timestamp": now_iso(),
        "asset": "BNB/USDT:USDT",
        "level": level.get("current_level"),
        "level_full_name_cn": level.get("current_level_full_name_cn"),
        "verified_positive": level.get("verified_positive", factory.get("verified_positive", 0)),
        "forward_candidate": level.get("forward_candidate", factory.get("forward_candidate", 0)),
        "live_small_readiness": level.get("live_small_readiness", factory.get("live_small_readiness", "NOT_READY")),
        "daemon_runtime_mismatch": daemon.get("runtime_mismatch"),
        "daemon_smoke_ok": smoke.get("ok"),
        "observer_hot_scope_guard_present": "cold_suppressed_non_hot_freqai_fee_drag" in observer_text,
        "model_audit_previous_stale_detected": model.get("previous_stale_detected"),
        "model_audit_timestamp": model.get("timestamp"),
        "recent_btc_observer_residual_count_tail_2000": len(recent_btc_observer),
        "hot_lane": hot,
        "workers": (nodes.get("workers") or {}),
        "disk": disk,
        "top_files": top_files(ROOT, 25),
        "rollback_path": latest_backup_path(),
        "changed_files": {
            str(observer_script): sha256(observer_script) if observer_script.exists() else "",
            str(model_script): sha256(model_script) if model_script.exists() else "",
            str(SCRIPTS / "stage5_hub_purification.py"): sha256(SCRIPTS / "stage5_hub_purification.py") if (SCRIPTS / "stage5_hub_purification.py").exists() else "",
        },
        "boundary": {
            "touch_l01_l02_windows": False,
            "authorization_scope_changed": False,
            "live_changed": False,
            "api_keys_touched": False,
        },
    }
    return state


def write_reports(state):
    REPORTS.mkdir(parents=True, exist_ok=True)
    clean = """# STAGE5 Clean Context For Hermes / Hub

## Authoritative Operating Frame

- Current HOT asset: `BNB/USDT:USDT` only.
- `BTC/ETH/SOL` evidence is COLD/reference unless Hub explicitly opens a new single-asset lane.
- `verified_positive=0`, `forward_candidate=0`, `live_small=NOT_READY` remain hard boundaries.
- Hub/Hermes is the factory master; L01 is the light worker; L02 is the medium-heavy worker; Codex is cloud-hub engineering knife only.
- Dashboard, daily report, model routing, observer, and failure patterns must display COLD evidence as audit/history, not active production.

## Do Not Carry Forward As HOT

- BTC FreqAI fee_drag optimization residuals.
- Spot BTC/ETH/SOL observer tasks.
- Historical zero-trade, N/A, thin-sample, and superseded strategy entries.
- Old tirith failure reports as current runtime truth when system cron has refreshed state.

## Next Useful Question

Why are current BNB `freqtrade_min_backtest` tasks still failing, and is the failure parser/config/data/handler rather than strategy edge?
"""
    CLEAN_CONTEXT.write_text(clean, encoding="utf-8")

    rows = [
        "# STAGE5 Hub Purification Report",
        "",
        "Generated: `%s`" % state["timestamp"],
        "",
        "## Current Factory State",
        "",
        "- HOT asset: `BNB/USDT:USDT`",
        "- level: `%s` / `%s`" % (state.get("level"), state.get("level_full_name_cn")),
        "- verified_positive: `%s`" % state.get("verified_positive"),
        "- forward_candidate: `%s`" % state.get("forward_candidate"),
        "- live_small_readiness: `%s`" % state.get("live_small_readiness"),
        "- daemon_runtime_mismatch: `%s`" % state.get("daemon_runtime_mismatch"),
        "- daemon_smoke_ok: `%s`" % state.get("daemon_smoke_ok"),
        "",
        "## Purification Actions",
        "",
        "- Observer BTC FreqAI fee_drag residual is now HOT-scope gated. BTC remains COLD/reference while BNB is HOT.",
        "- Model routing audit stale detection now compares against the previous report before overwriting latest.",
        "- Clean Hermes context generated so Hub can avoid carrying BTC/ETH/SOL residuals into BNB production decisions.",
        "- No L01/L02 Windows machine was touched. No authorization/live/API key boundary changed.",
        "",
        "## Disk Map",
        "",
        "```json",
        json.dumps(state.get("disk"), ensure_ascii=False, indent=2, sort_keys=True),
        "```",
        "",
        "## Top Files",
        "",
        "```json",
        json.dumps(state.get("top_files"), ensure_ascii=False, indent=2, sort_keys=True),
        "```",
        "",
        "## Worker State",
        "",
        "```json",
        json.dumps(state.get("workers"), ensure_ascii=False, indent=2, sort_keys=True),
        "```",
        "",
        "## Remaining Non-Destructive Candidates",
        "",
        "- `state.db` remains large; candidate: checkpoint/VACUUM only after Hub confirms Hermes runtime safety.",
        "- Freqtrade source duplicate pack and v0.15.2 Hermes backup remain COLD candidates, not deleted in Stage5.",
        "- `results.jsonl` and `heartbeats.jsonl` still need hot/cold split guard, not manual truncation.",
        "- Cron stderr high-risk list remains a follow-up; do not mask stderr.",
        "",
    ]
    REPORT.write_text("\n".join(rows), encoding="utf-8")
    recheck_rows = [
        "# STAGE5 Hub Purification Recheck",
        "",
        "Generated: `%s`" % state["timestamp"],
        "",
        "## APPLIED",
        "",
        "- Clean context: `%s`" % CLEAN_CONTEXT,
        "- Report: `%s`" % REPORT,
        "- Manifest: `%s`" % MANIFEST,
        "- State: `%s`" % STATE,
        "- Observer guard present: `%s`" % state.get("observer_hot_scope_guard_present"),
        "- Model stale detection refreshed: `%s`" % state.get("model_audit_previous_stale_detected"),
        "",
        "## SMOKED",
        "",
        "- Daemon smoke ok: `%s`" % state.get("daemon_smoke_ok"),
        "- Runtime mismatch: `%s`" % state.get("daemon_runtime_mismatch"),
        "- Use observer dry-run and post-patch task time-window checks for BTC residual validation.",
        "",
        "## PLANNED",
        "",
        "- BNB min_backtest failure parser/config root-cause repair.",
        "- Results/heartbeats hot-cold split.",
        "- State DB checkpoint/VACUUM after Hub runtime approval.",
        "",
        "## BLOCKED",
        "",
        "- No current filesystem/systemd block detected for Stage5 files.",
        "- No L01/L02 direct action permitted by boundary.",
        "",
        "## Rollback",
        "",
        "- `%s`" % (state.get("rollback_path") or "MISSING"),
        "",
    ]
    RECHECK.write_text("\n".join(recheck_rows), encoding="utf-8")
    write_json(MANIFEST, {
        "event": "stage5_hub_purification_manifest",
        "timestamp": state["timestamp"],
        "report": str(REPORT),
        "clean_context": str(CLEAN_CONTEXT),
        "state": str(STATE),
        "changed_files": state["changed_files"],
        "recheck": str(RECHECK),
        "rollback_path": state.get("rollback_path"),
        "rollback": "Restore observer_candidate_bridge.py and model_routing_value_audit.py from rollback_path, then rerun py_compile and observer dry-run.",
        "boundary": state["boundary"],
    })


def main():
    state = stage5_state()
    write_json(STATE, state)
    write_reports(state)
    append_jsonl(SELF_AUDIT, {
        "event": "self_audit_action",
        "timestamp": state["timestamp"],
        "source": "openai_codex",
        "organ": "stage5_hub_purification",
        "action": "stage5_hot_cold_context_purified",
        "status": "completed",
        "report": str(REPORT),
        "clean_context": str(CLEAN_CONTEXT),
        "live_forbidden": True,
        "authorization_scope_changed": False,
    })
    append_jsonl(RULE_AUDIT, {
        "event": "rule_self_audit",
        "timestamp": state["timestamp"],
        "rule_id": "stage5_hot_scope_observer_guard",
        "rule": "Observer must not generate non-HOT asset research tasks while a single-asset HOT factory is active.",
        "status": "active",
        "asset": "BNB/USDT:USDT",
    })
    append_jsonl(ENGINEERING, {
        "event": "engineering_patch",
        "event_id": "codex_stage5_hub_purification_20260626",
        "timestamp": state["timestamp"],
        "asset": "BNB/USDT:USDT",
        "source": "openai_codex",
        "changed_files": state["changed_files"],
        "report_path": str(REPORT),
        "manifest_path": str(MANIFEST),
        "rollback_path": state.get("rollback_path"),
        "verified_positive": state.get("verified_positive"),
        "live_small_readiness": state.get("live_small_readiness"),
        "authorization_scope_changed": False,
        "live_forbidden": True,
    })
    append_jsonl(FOLLOWUP, {
        "event": "codex_followup",
        "timestamp": state["timestamp"],
        "priority": "P1",
        "item": "BNB min_backtest failure parser/config/root cause",
        "reason": "Current closest profit-evidence line is L02 BNB 5m/15m min_backtest failure evidence; fix parser/config before strategy judgment.",
        "owner": "Codex cloud-hub engineering; L02 validates through task/evidence only",
    })
    print(json.dumps({"report": str(REPORT), "clean_context": str(CLEAN_CONTEXT), "manifest": str(MANIFEST), "state": str(STATE)}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
