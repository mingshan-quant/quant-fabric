#!/usr/bin/env python3
import datetime
import hashlib
import json
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORT = ROOT / "04_reports" / "Codex_V5_BNB_engineering_candidates_20260623.md"


def append_jsonl(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:
        return {"error": repr(exc)}


def main():
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    files = [
        "/opt/quant-fabric/10_scripts/safe_task_ingestion.py",
        "/opt/quant-fabric/10_scripts/ranking_post_gate_guard.py",
        "/opt/quant-fabric/10_scripts/model_routing_value_audit.py",
        "/opt/quant-fabric/10_scripts/cron_stderr_audit.py",
        "/opt/quant-fabric/10_scripts/exit_reason_parser_audit.py",
    ]
    sha = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in files}
    reports = [
        "/opt/quant-fabric/04_reports/ranking_post_gate_guard_latest.json",
        "/opt/quant-fabric/04_reports/model_routing_value_audit_latest.json",
        "/opt/quant-fabric/04_reports/cron_stderr_audit_latest.json",
        "/opt/quant-fabric/04_reports/exit_reason_parser_audit_latest.json",
    ]
    summary = {p: read_json(p) for p in reports}

    rule_rows = [
        ("SAFE_TASK_INGESTION_POST_WRITE_CONFIRM_V1", "safe_task_ingestion writes append-only, skips duplicate task_id, and records post_write confirmation for new ingests"),
        ("RANKING_POST_GATE_GUARD_V1", "all reader-facing strategy_pool_ranking copies must carry post_gate_version unified_v2_20260621"),
        ("MODEL_ROUTING_VALUE_LEDGER_V1", "model names canonicalized to DeepSeek V4 Pro / DeepSeek V4 Flash / no_agent; COLD_ARCHIVE repeats should downgrade to no_agent unless new evidence"),
        ("CRON_STDERR_VISIBILITY_AUDIT_V1", "silent stderr and bare except risks must be logged to cron_stderr_audit before being called healthy"),
        ("EXIT_REASON_UNKNOWN_BLOCKER_V1", "BNB futures exit_reason unknown-heavy remains blocked until worker uploads parsed trade exit_reason summary"),
    ]
    for rule_id, rule in rule_rows:
        append_jsonl(LEDGERS / "rule_self_audit.jsonl", {
            "event": "rule_self_audit",
            "timestamp": now,
            "source": "codex_v5_bnb_engineering_candidates",
            "rule_id": rule_id,
            "status": "active",
            "rule": rule,
        })

    fps = [
        ("cron_stderr_silent_failure_risk", "2>/dev/null or bare except can produce false OK reports", "/opt/quant-fabric/04_reports/cron_stderr_audit_latest.json"),
        ("model_pro_overuse_without_value_attribution", "model_usage exists but routing/value ledgers were not normalized for Pro/Flash/no_agent decisions", "/opt/quant-fabric/04_reports/model_routing_value_audit_latest.json"),
        ("bnb_exit_reason_unknown_missing_trade_export_upload", "Hub cannot classify exit_reason from summary-only evidence; worker must upload parsed trade exit_reason summary", "/opt/quant-fabric/04_reports/exit_reason_parser_audit_latest.json"),
    ]
    for name, root_cause, evidence in fps:
        append_jsonl(LEDGERS / "failure_patterns.jsonl", {
            "event": "failure_pattern_observed",
            "timestamp": now,
            "source": "codex_v5_bnb_engineering_candidates",
            "pattern_name": name,
            "root_cause": root_cause,
            "status": "active",
            "evidence": evidence,
        })

    manifest = {
        "event": "codex_v5_bnb_engineering_candidates",
        "timestamp": now,
        "changed_files": [files[0]],
        "new_files": files[1:],
        "sha256": sha,
        "reports": reports,
        "backup_path": "/opt/quant-fabric/08_backups/codex_v5_bnb_engineering_candidates_20260623T144710Z",
        "live_forbidden": True,
        "authorization_scope_unchanged": True,
    }
    append_jsonl(LEDGERS / "engineering_manifest.jsonl", manifest)
    append_jsonl(LEDGERS / "self_audit_actions.jsonl", {**manifest, "ledger_event": "codex_v5_bnb_engineering_candidates"})

    lines = [
        "# Codex V5.0 BNB 工程候选包回证 — 2026-06-23",
        "",
        "generated_at: " + now,
        "scope: cloud-hub-01 / Hermes 工程层；未触碰 L01/L02 本机；未改 live/API key/authorization_scope。",
        "asset: BNB/USDT:USDT Binance USDT-M Futures perpetual。",
        "",
        "## Urgent",
        "1. safer task ingestion post-write confirmation — 已增强 safe_task_ingestion.py，重复 payload 验证 skipped=5/errors=0。",
        "2. ranking post_gate guard — 已新增 ranking_post_gate_guard.py，三份 ranking post_gate_version=unified_v2_20260621 且 hash 一致。",
        "3. model routing/value ledgers — 已新增 model_routing_value_audit.py，首轮写入 200 条，二次运行去重 records_written=0。",
        "4. stderr visibility audit — 已新增 cron_stderr_audit.py，发现 high_risk=499，写入 cron_stderr_audit。",
        "",
        "## Queued",
        "1. exit_reason parser — 已新增 exit_reason_parser_audit.py，确认 12 条 BNB unknown-heavy 阻塞；需 worker 上传 trade exit_reason summary。",
        "2. daily_report/hub_cognitive_observer stderr hardening — 已由 audit 定位，下一包逐项改 2>/dev/null / except: pass。",
        "",
        "## Wait",
        "1. resource compaction — 当前不急；保持 manifest/hash/rollback 候选，不动 HOT evidence/EQ/scheduler。",
        "",
        "## Files",
    ]
    for path, digest in sha.items():
        lines.append("- {0} sha256={1}".format(path, digest))
    lines.extend(["", "## Reports"])
    for path, item in summary.items():
        lines.append(
            "- {path}: event={event} status={status} findings={findings} high_risk={high_risk} records_written={records_written} unknown_heavy_rows={unknown_heavy_rows}".format(
                path=path,
                event=item.get("event"),
                status=item.get("status", item.get("ok")),
                findings=item.get("findings", ""),
                high_risk=item.get("high_risk", ""),
                records_written=item.get("records_written", ""),
                unknown_heavy_rows=item.get("unknown_heavy_rows", ""),
            )
        )
    lines.extend([
        "",
        "## Rollback",
        "- /opt/quant-fabric/08_backups/codex_v5_bnb_engineering_candidates_20260623T144710Z",
        "- 新增脚本可删除；safe_task_ingestion.py 可从 backup 恢复。",
    ])
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(REPORT), "sha256": hashlib.sha256(REPORT.read_bytes()).hexdigest(), "manifest": manifest}, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
