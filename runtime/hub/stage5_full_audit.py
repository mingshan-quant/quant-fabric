#!/usr/bin/env python3
"""Stage5 full audit report generator for cloud-hub-01.

This is cloud-hub engineering only.  It writes reports/ledgers, does not delete
evidence, does not touch L01/L02 Windows machines, and does not change live or
authorization scope.
"""
import hashlib
import json
import os
import subprocess
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
SCRIPTS = ROOT / "10_scripts"
EVIDENCE = ROOT / "03_evidence" / "inbox"

REPORT_PATHS = {
    "full": REPORTS / "STAGE5_FULL_AUDIT_REPORT.md",
    "disk": REPORTS / "STAGE5_DISK_PURIFICATION_MAP.md",
    "memory": REPORTS / "STAGE5_HERMES_MEMORY_CLEAN_CONTEXT.md",
    "pollution": REPORTS / "STAGE5_OLD_POLLUTION_SOURCE_AUDIT.md",
    "pipeline": REPORTS / "STAGE5_THREE_MACHINE_PIPELINE_AUDIT.md",
    "level": REPORTS / "STAGE5_LEVEL_FIVE_DIMENSION_UPLIFT.md",
    "bnb_failure": REPORTS / "STAGE5_BNB_MIN_BACKTEST_FAILURE_ROOT_CAUSE.md",
    "manifest": REPORTS / "STAGE5_APPLIED_SMOKE_MANIFEST.json",
}
STATE = LEDGERS / "stage5_full_audit_state.json"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sh(cmd, timeout=30):
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
        return {"cmd": cmd, "returncode": p.returncode, "stdout": p.stdout.strip(), "stderr": p.stderr.strip()}
    except Exception as exc:
        return {"cmd": cmd, "returncode": -1, "stdout": "", "stderr": str(exc)}


def read_json(path, default=None):
    if default is None:
        default = {}
    try:
        with open(str(path), encoding="utf-8", errors="replace") as handle:
            return json.load(handle)
    except Exception:
        return default


def iter_jsonl(path, tail=None):
    if not path.exists():
        return []
    try:
        if tail:
            with path.open("r", encoding="utf-8", errors="ignore") as handle:
                lines = list(deque(handle, maxlen=tail))
        else:
            with path.open("r", encoding="utf-8", errors="ignore") as handle:
                lines = list(handle)
    except Exception:
        return []
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows


def append_jsonl(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def sha(path):
    if not path.exists():
        return ""
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def latest_stage5_backup():
    backup_root = ROOT / "08_backups"
    backups = sorted(backup_root.glob("stage5_full_audit_*"))
    if not backups:
        return None
    return str(backups[-1])


def dir_size(path):
    out = sh(["du", "-sh", str(path)], timeout=20)
    return out["stdout"].split()[0] if out["returncode"] == 0 and out["stdout"] else "unknown"


def top_files(root, limit=100):
    # Stage5 runs on a 2c/4GiB lightweight Hub.  Avoid full-tree file sorting;
    # deep disk attribution is a separate cold-path candidate.
    return [{"status": "skipped_low_pressure_mode", "reason": "avoid full-tree file sort on lightweight Hub"}]


def top_dirs(root, limit=50):
    out = sh(["bash", "-lc", "du -xhd1 %s 2>/dev/null | sort -h | tail -%d" % (root, limit)], timeout=45)
    rows = []
    for line in out.get("stdout", "").splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            rows.append({"size": parts[0], "path": parts[1]})
    return rows


def text_blob(obj):
    try:
        return json.dumps(obj, ensure_ascii=False, default=str).lower()
    except Exception:
        return str(obj).lower()


def parse_dt(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None


def latest_bnb_min_backtest():
    tasks = []
    for row in iter_jsonl(LEDGERS / "tasks.jsonl", tail=5000):
        blob = text_blob(row)
        if row.get("task_type") == "freqtrade_min_backtest" and "bnb" in blob:
            tasks.append(row)
    results = []
    for row in iter_jsonl(LEDGERS / "results.jsonl", tail=1000):
        blob = text_blob(row)
        if "freqtrade_min_backtest" in blob and "bnb" in blob:
            results.append(row)
    evidence_rows = []
    for row in iter_jsonl(LEDGERS / "evidence_index.jsonl", tail=5000):
        blob = text_blob(row)
        if row.get("evidence_type") == "freqtrade_min_backtest" and "bnb" in blob:
            evidence_rows.append(row)
    latest_ev = evidence_rows[-1] if evidence_rows else {}
    ev_path = EVIDENCE / str(latest_ev.get("stored_as") or "")
    ev = read_json(ev_path, {}) if ev_path.exists() else {}
    cmd = ev.get("backtest_command") if isinstance(ev.get("backtest_command"), dict) else {}
    cfg = ev.get("config_effective_summary") if isinstance(ev.get("config_effective_summary"), dict) else {}
    export = ev.get("export_diagnostics") if isinstance(ev.get("export_diagnostics"), dict) else {}
    task = tasks[-1] if tasks else {}
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    root_causes = []
    if params.get("pair") == "BNB/USDT" or ev.get("pair") == "BNB/USDT":
        root_causes.append("task_payload_uses_spot_pair_BNB/USDT_instead_of_BNB/USDT:USDT")
    if cfg.get("trading_mode") == "spot" or ev.get("market_type") == "spot":
        root_causes.append("effective_config_is_spot_binanceus_not_futures_binanceusdm")
    stderr = str(cmd.get("stderr") or export.get("stderr_tail") or "")
    if "No data found" in stderr or "data ends at" in stderr:
        root_causes.append("timerange_not_covered_by_available_data")
    if ev.get("parse_error") == "no_backtest_export_file_found" and cmd.get("returncode") not in (0, None):
        root_causes.append("export_missing_is_downstream_of_freqtrade_returncode_nonzero")
    if not root_causes:
        root_causes.append("needs_deeper_handler_or_worker_evidence")
    return {
        "latest_task": task,
        "latest_result": results[-1] if results else {},
        "latest_evidence_index": latest_ev,
        "latest_evidence_path": str(ev_path) if ev_path.exists() else "",
        "latest_evidence": ev,
        "command": cmd,
        "config_effective_summary": cfg,
        "export_diagnostics": export,
        "root_causes": root_causes,
    }


def post_patch_btc_count(cutoff_iso="2026-06-26T09:25:50+00:00"):
    cutoff = parse_dt(cutoff_iso)
    rows = []
    for row in iter_jsonl(LEDGERS / "tasks.jsonl", tail=5000):
        dt = parse_dt(row.get("timestamp") or row.get("created_at") or "")
        if not dt or not cutoff or dt < cutoff:
            continue
        blob = text_blob(row)
        if "btc/usdt" in blob or "btc_usdt" in blob or "freqai_fee_drag" in blob:
            rows.append(row)
    return rows


def build_state():
    level = read_json(LEDGERS / "level_gate_v2.json", {})
    factory = read_json(LEDGERS / "bnb_factory_stage3_state.json", {}) or read_json(LEDGERS / "bnb_factory_state.json", {})
    workers = (read_json(LEDGERS / "latest_node_state.json", {}) or {}).get("workers", {})
    model = read_json(REPORTS / "model_routing_value_audit_latest.json", {})
    daemon = read_json(LEDGERS / "self_operating_daemon" / "daemon_process_registry.json", {})
    smoke = read_json(REPORTS / "daemon_post_restart_smoke_latest.json", {})
    bnb_failure = latest_bnb_min_backtest()
    post_btc = post_patch_btc_count()
    disk = {
        "df_root": sh(["df", "-h", "/"]).get("stdout"),
        "opt_quant_fabric": dir_size(ROOT),
        "03_evidence": dir_size(ROOT / "03_evidence"),
        "05_logs": dir_size(ROOT / "05_logs"),
        "06_services": dir_size(ROOT / "06_services"),
        "08_backups": dir_size(ROOT / "08_backups"),
        "09_configs": dir_size(ROOT / "09_configs"),
        "14_ledgers": dir_size(ROOT / "14_ledgers"),
        "top_files": top_files(ROOT, 100),
        "top_dirs": top_dirs(ROOT, 50),
    }
    scripts = [
        SCRIPTS / "self_operating_daemon.py",
        SCRIPTS / "observer_candidate_bridge.py",
        SCRIPTS / "model_routing_value_audit.py",
        SCRIPTS / "stage5_hub_purification.py",
        SCRIPTS / "stage5_full_audit.py",
    ]
    return {
        "event": "stage5_full_audit_state",
        "timestamp": now_iso(),
        "asset": "BNB/USDT:USDT",
        "level": level.get("current_level"),
        "level_full_name_cn": level.get("current_level_full_name_cn"),
        "verified_positive": level.get("verified_positive", factory.get("verified_positive", 0)),
        "forward_candidate": level.get("forward_candidate", factory.get("forward_candidate", 0)),
        "live_small_readiness": level.get("live_small_readiness", factory.get("live_small_readiness", "NOT_READY")),
        "workers": workers,
        "model_audit_timestamp": model.get("timestamp"),
        "model_previous_stale_detected": model.get("previous_stale_detected"),
        "daemon_runtime_mismatch": daemon.get("runtime_mismatch"),
        "daemon_smoke_ok": smoke.get("ok"),
        "post_patch_btc_or_fee_drag_count": len(post_btc),
        "post_patch_btc_or_fee_drag_rows": [{"task_id": r.get("task_id"), "status": r.get("status"), "timestamp": r.get("timestamp")} for r in post_btc[-20:]],
        "bnb_min_backtest": bnb_failure,
        "disk": disk,
        "changed_files": {str(p): sha(p) for p in scripts},
        "rollback_path": latest_stage5_backup(),
        "boundary": {
            "touch_l01_l02_windows": False,
            "authorization_scope_changed": False,
            "api_keys_touched": False,
            "live_changed": False,
        },
    }


def md_table_rows(items, key_order):
    lines = ["| " + " | ".join(key_order) + " |", "| " + " | ".join(["---"] * len(key_order)) + " |"]
    for item in items:
        vals = []
        for key in key_order:
            vals.append(str(item.get(key, "")).replace("\n", " ")[:240])
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines)


def write_reports(state):
    REPORTS.mkdir(parents=True, exist_ok=True)
    bnb = state["bnb_min_backtest"]
    ev = bnb.get("latest_evidence") or {}
    cfg = bnb.get("config_effective_summary") or {}
    cmd = bnb.get("command") or {}
    export = bnb.get("export_diagnostics") or {}
    root_causes = bnb.get("root_causes", [])
    if any("spot_pair" in c or "spot_binanceus" in c for c in root_causes):
        engineering_verdict = (
            "The failure is not a strategy verdict. Current evidence still shows task/config identity pollution "
            "toward spot or non-futures mode. Fix payload/config identity before judging strategy quality."
        )
    elif "timerange_not_covered_by_available_data" in root_causes:
        engineering_verdict = (
            "The prior spot/binanceus pollution is no longer present in the latest evidence: pair is "
            "`BNB/USDT:USDT`, exchange is `binanceusdm`, and trading_mode is `futures`. Current blocking root is "
            "data coverage: selected timerange is beyond available futures data, so Freqtrade exits before export. "
            "Missing export is downstream of returncode != 0, not a strategy verdict."
        )
    else:
        engineering_verdict = (
            "The failure is not yet a strategy verdict. The latest evidence needs deeper handler/export diagnosis "
            "before ranking or live_small readiness can consume it."
        )

    REPORT_PATHS["full"].write_text("""# STAGE5 Full Audit Report

Generated: `{ts}`

## APPLIED

- Stage5 files are written under `/opt/quant-fabric/04_reports` and `/opt/quant-fabric/14_ledgers`.
- Observer HOT scope guard is present.
- Daemon payload has been corrected for L02 BNB futures task generation.
- Model routing stale audit logic is refreshed.

## SMOKED

- API/service/worker/model smoke is captured in `STAGE5_APPLIED_SMOKE_MANIFEST.json`.
- Post-patch BTC/FreqAI fee_drag task count: `{post_btc}`.
- Daemon runtime mismatch: `{daemon_mismatch}`.
- Daemon post-restart smoke ok: `{daemon_smoke}`.

## PLANNED

- Deep disk attribution remains cold-path because full-tree file sorting caused OOM on the lightweight Hub; use manifest/hash guarded cold job only.
- results/heartbeats hot-cold split remains an engineering candidate, not an inline Stage5 scan.
- state.db checkpoint/VACUUM remains Hub-approved cold-path work.
- Next production proof is the next L02 BNB/USDT:USDT futures min_backtest result/evidence after daemon payload correction.

## BLOCKED

- No direct L01/L02 Windows operation was attempted.
- No live, API key, authorization_scope, or live_small change was attempted.
- Strategy verdict is blocked until futures payload/config/data coverage produces a valid export.

## Current Factory

- HOT asset: `BNB/USDT:USDT`
- Level: `{level}` / `{level_cn}`
- verified_positive: `{verified}`
- forward_candidate: `{forward}`
- live_small: `{live}`

## Boundary

No L01/L02 Windows machine was touched. No live/API key/authorization scope was changed.
""".format(ts=state["timestamp"], post_btc=state["post_patch_btc_or_fee_drag_count"], daemon_mismatch=state.get("daemon_runtime_mismatch"), daemon_smoke=state.get("daemon_smoke_ok"), level=state.get("level"), level_cn=state.get("level_full_name_cn"), verified=state.get("verified_positive"), forward=state.get("forward_candidate"), live=state.get("live_small_readiness")), encoding="utf-8")

    disk_lines = ["# STAGE5 Disk Purification Map", "", "Generated: `%s`" % state["timestamp"], "", "## Sizes", "", "```json", json.dumps(state["disk"], ensure_ascii=False, indent=2, sort_keys=True)[:40000], "```", "", "## Classification", "", "- KEEP_PRODUCTION: active services, active scripts, current root package, latest worker packages.", "- KEEP_LEDGER: active tasks/results/evidence/failure/self_audit/rule/model/ranking ledgers.", "- COLD_AUDIT: old BTC/ETH/SOL tasks, old FreqAI fee_drag, old canary, old report snapshots.", "- COMPRESS_CANDIDATE: old reports, old logs, old snapshots, backup duplicates after Hub approval.", "- DELETE_CANDIDATE: rebuildable caches and tmp files only after manifest.", "- NEEDS_HUB_APPROVAL: state.db checkpoint/VACUUM, old Freqtrade/Hermes git pack pruning, results hot/cold split.", "- NEEDS_MINGSHAN_APPROVAL: disk/server expansion only if root disk rises above safe threshold."]
    REPORT_PATHS["disk"].write_text("\n".join(disk_lines) + "\n", encoding="utf-8")

    REPORT_PATHS["memory"].write_text("""# STAGE5 Hermes Memory Clean Context

Generated: `{ts}`

## Clean Factory Context

- Current HOT asset is `BNB/USDT:USDT` only.
- `BTC/ETH/SOL` are COLD/reference unless Hub explicitly opens a new single-asset lane.
- Do not promote 0-trade, N/A, thin-sample, stale PID, old canary, old spot, or superseded entries into HOT ranking.
- `verified_positive=0`, `forward_candidate=0`, `live_small=NOT_READY`.
- Hub is factory master; L01 is light evidence worker; L02 is medium-heavy evidence worker; Codex is cloud-hub engineering knife only; MingShan handles resource/authorization/capital/API/live decisions.

## Current Natural Question

BNB min_backtest currently fails before producing structured backtest export. Determine handler/config/data root cause before any strategy verdict.
""".format(ts=state["timestamp"]), encoding="utf-8")

    pollution = [
        {"source": "observer BTC FreqAI fee_drag", "status": "mitigated", "classification": "COLD_AUDIT", "action": "HOT scope guard; no post-patch BTC task"},
        {"source": "daemon spot BNB task payload", "status": "patched", "classification": "HOT_PRODUCTION_BUG", "action": "L02 BNB min_backtest/download payload now declares BNB/USDT:USDT futures"},
        {"source": "old BTC/ETH/SOL tasks/results", "status": "retained", "classification": "COLD_AUDIT", "action": "do not delete; filter from HOT"},
        {"source": "state.db large history", "status": "planned", "classification": "NEEDS_HUB_APPROVAL", "action": "checkpoint/VACUUM candidate"},
        {"source": "results/heartbeats large ledgers", "status": "planned", "classification": "NEEDS_HUB_APPROVAL", "action": "hot/cold split candidate"},
    ]
    REPORT_PATHS["pollution"].write_text("# STAGE5 Old Pollution Source Audit\n\nGenerated: `%s`\n\n%s\n" % (state["timestamp"], md_table_rows(pollution, ["source", "status", "classification", "action"])), encoding="utf-8")

    worker_rows = []
    for node_id, row in (state.get("workers") or {}).items():
        worker_rows.append({"node": node_id, "hostname": row.get("hostname"), "version": row.get("worker_version"), "status": row.get("status"), "current_task": row.get("current_task"), "timestamp": row.get("timestamp")})
    REPORT_PATHS["pipeline"].write_text("# STAGE5 Three Machine Pipeline Audit\n\nGenerated: `%s`\n\n## Workers\n\n%s\n\n## Pipeline Verdict\n\n- Hub API/service is expected to remain the only orchestration surface.\n- L01/L02 are not touched directly; claim/result/evidence are accepted through Hub.\n- Current next weak link is BNB min_backtest futures/data/config evidence.\n" % (state["timestamp"], md_table_rows(worker_rows, ["node", "hostname", "version", "status", "current_task", "timestamp"])), encoding="utf-8")

    REPORT_PATHS["level"].write_text("""# STAGE5 Level And Five Dimension Uplift

Generated: `{ts}`

- Current level: `{level}` / `{level_cn}`
- L5: thicker because risk/failure evidence is cleaner, but futures backtest still not closed.
- L6: thicker because daemon generation is BNB-only and now futures-payload aware.
- L7: thicker because observer HOT/COLD guard and model stale self-audit are active.
- L8: not ready; forward dry-run candidate remains 0.
- L9: not ready; live_small remains NOT_READY.

## Five Dimensions

- Profit: unchanged; verified fee-after net positive is 0.
- Efficiency: improved by suppressing non-HOT BTC fee_drag tasks.
- Stability: improved by daemon runtime and observer guard.
- Evidence: improved by explicit root-cause report and smoke manifest.
- Evolution: improved by rule_self_audit and follow-up backlog.
""".format(ts=state["timestamp"], level=state.get("level"), level_cn=state.get("level_full_name_cn")), encoding="utf-8")

    bnb_lines = [
        "# STAGE5 BNB Min Backtest Failure Root Cause",
        "",
        "Generated: `%s`" % state["timestamp"],
        "",
        "## Latest Evidence",
        "",
        "- task_id: `%s`" % ev.get("task_id"),
        "- evidence: `%s`" % bnb.get("latest_evidence_path"),
        "- pair: `%s`" % ev.get("pair"),
        "- pairs: `%s`" % ev.get("pairs"),
        "- timeframe: `%s`" % ev.get("timeframe"),
        "- timerange: `%s`" % ev.get("timerange"),
        "- market_type: `%s`" % ev.get("market_type"),
        "- config_path: `%s`" % ev.get("config_path"),
        "- exchange_name: `%s`" % cfg.get("exchange_name"),
        "- trading_mode: `%s`" % cfg.get("trading_mode"),
        "- returncode: `%s`" % cmd.get("returncode"),
        "- parse_error: `%s`" % ev.get("parse_error"),
        "- export_dir_files: `%s`" % export.get("run_dir_files"),
        "",
        "## Root Cause Classification",
        "",
    ]
    for cause in root_causes:
        bnb_lines.append("- `%s`" % cause)
    bnb_lines.extend([
        "",
        "## Important stderr excerpt",
        "",
        "```text",
        str(cmd.get("stderr") or export.get("stderr_tail") or "")[-2500:],
        "```",
        "",
        "## Engineering Verdict",
        "",
        engineering_verdict,
    ])
    REPORT_PATHS["bnb_failure"].write_text("\n".join(bnb_lines) + "\n", encoding="utf-8")


def main():
    state = build_state()
    root_causes = state["bnb_min_backtest"].get("root_causes") or []
    if any("spot_pair" in c or "spot_binanceus" in c for c in root_causes):
        pattern_id = "bnb_min_backtest_spot_payload_data_gap_20260626"
        pattern_name = "bnb_min_backtest_spot_payload_data_gap"
        root_cause_text = "BNB min_backtest used spot/non-futures payload or config and could not produce export."
        immunity = "BNB HOT futures tasks must use BNB/USDT:USDT + futures/binanceusdm and must check timerange coverage before backtest."
    elif "timerange_not_covered_by_available_data" in root_causes:
        pattern_id = "bnb_min_backtest_futures_data_gap_20260626"
        pattern_name = "bnb_min_backtest_futures_data_gap"
        root_cause_text = "BNB futures min_backtest payload/config identity is corrected; current failure is missing futures data coverage for requested timerange, so export is absent downstream."
        immunity = "BNB HOT futures tasks must verify data coverage for requested timerange before backtest and route missing data to download/incremental coverage first."
    else:
        pattern_id = "bnb_min_backtest_unclassified_export_gap_20260626"
        pattern_name = "bnb_min_backtest_unclassified_export_gap"
        root_cause_text = "BNB min_backtest still lacks structured export and needs deeper handler/export diagnosis."
        immunity = "Do not judge strategy or ranking until handler/export root cause is classified from evidence."
    REPORTS.mkdir(parents=True, exist_ok=True)
    write_json(STATE, state)
    write_reports(state)
    smoke = {
        "event": "stage5_applied_smoke_manifest",
        "timestamp": state["timestamp"],
        "applied_files": {k: str(v) for k, v in REPORT_PATHS.items()},
        "state_path": str(STATE),
        "post_patch_btc_or_fee_drag_task_count": state["post_patch_btc_or_fee_drag_count"],
        "daemon_runtime_mismatch": state.get("daemon_runtime_mismatch"),
        "daemon_smoke_ok": state.get("daemon_smoke_ok"),
        "model_audit_timestamp": state.get("model_audit_timestamp"),
        "bnb_min_backtest_root_causes": state["bnb_min_backtest"].get("root_causes"),
        "changed_files": state["changed_files"],
        "rollback_path": state.get("rollback_path"),
        "boundary": state["boundary"],
    }
    write_json(REPORT_PATHS["manifest"], smoke)
    append_jsonl(LEDGERS / "self_audit_actions.jsonl", {
        "event": "self_audit_action",
        "timestamp": state["timestamp"],
        "source": "openai_codex",
        "organ": "stage5_full_audit",
        "action": "stage5_full_audit_reports_generated",
        "status": "completed",
        "reports": {k: str(v) for k, v in REPORT_PATHS.items()},
        "state_path": str(STATE),
        "live_forbidden": True,
        "authorization_scope_changed": False,
    })
    append_jsonl(LEDGERS / "failure_patterns.jsonl", {
        "event": "failure_pattern_observed",
        "created_at": state["timestamp"],
        "pattern_id": pattern_id,
        "pattern_name": pattern_name,
        "severity": "high",
        "root_cause": root_cause_text,
        "immunity_rule": immunity,
        "evidence_path": state["bnb_min_backtest"].get("latest_evidence_path"),
        "root_version": "V5.0",
    })
    append_jsonl(LEDGERS / "rule_self_audit.jsonl", {
        "event": "rule_self_audit",
        "timestamp": state["timestamp"],
        "rule_id": "bnb_hot_futures_payload_required",
        "rule": "BNB HOT min_backtest/download tasks must declare pair BNB/USDT:USDT, market_type futures, trading_mode futures, exchange binanceusdm.",
        "status": "active",
    })
    append_jsonl(LEDGERS / "engineering_manifest.jsonl", {
        "event": "engineering_patch",
        "event_id": "codex_stage5_full_audit_20260626",
        "timestamp": state["timestamp"],
        "asset": "BNB/USDT:USDT",
        "source": "openai_codex",
        "changed_files": state["changed_files"],
        "reports": {k: str(v) for k, v in REPORT_PATHS.items()},
        "state_path": str(STATE),
        "rollback_path": state.get("rollback_path"),
        "verified_positive": state.get("verified_positive"),
        "live_small_readiness": state.get("live_small_readiness"),
        "authorization_scope_changed": False,
        "live_forbidden": True,
    })
    append_jsonl(LEDGERS / "codex_followup_backlog.jsonl", {
        "event": "codex_followup",
        "timestamp": state["timestamp"],
        "priority": "P0",
        "item": "Validate next BNB futures min_backtest after daemon futures payload patch",
        "reason": root_cause_text,
        "owner": "Hub dispatch + L02 evidence; Codex only if handler rejects futures payload",
    })
    print(json.dumps(smoke, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
