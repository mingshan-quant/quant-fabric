#!/usr/bin/env python3
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORT = ROOT / "04_reports" / "Codex_V5_BNB_factory_stage2_20260624.md"


def sha(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def append_jsonl(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")


def main():
    now = datetime.now(timezone.utc).isoformat()
    report_sha = sha(REPORT)
    common = {
        "timestamp": now,
        "event_id": "codex_v5_bnb_factory_stage2_20260624",
        "source": "openai_codex",
        "asset": "BNB/USDT:USDT",
        "report_path": str(REPORT),
        "report_sha256": report_sha,
        "live_forbidden": True,
        "authorization_scope_changed": False,
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
    }
    append_jsonl(ROOT / "14_ledgers" / "engineering_manifest.jsonl", dict(common, event="engineering_patch", changed_files=[
        "/opt/quant-fabric/10_scripts/bnb_factory_state_v2.py",
        "/opt/quant-fabric/10_scripts/daily_report.sh",
        "/opt/quant-fabric/10_scripts/daily_evolution_organ.py",
        "/opt/quant-fabric/09_configs/hermes/skills/devops/quant-fabric/scripts/pool_health_clean.py",
    ], added_files=[
        "/opt/quant-fabric/14_ledgers/bnb_factory_state.json",
        "/opt/quant-fabric/14_ledgers/bnb_canonical_evidence_graph.json",
        "/opt/quant-fabric/14_ledgers/level_gate_v2.json",
        "/opt/quant-fabric/09_configs/schemas/bnb_trade_summary_evidence_v1.schema.json",
        "/opt/quant-fabric/14_ledgers/bnb_trade_summary_task_template.json",
    ], rollback_path="/opt/quant-fabric/08_backups/codex_v5_bnb_factory_stage2_20260624T1230/"))
    append_jsonl(ROOT / "14_ledgers" / "self_audit_actions.jsonl", dict(common, event="self_audit_action", action="bnb_factory_state_v2_integrated", status="completed", state_path="/opt/quant-fabric/14_ledgers/bnb_factory_state.json"))
    for rule, status in [
        ("BNB_FACTORY_CANONICAL_STATE_REQUIRED_BEFORE_REPORT", "active"),
        ("NO_NAKED_QUESTION_MARK_IN_LIVE_SMALL_OR_RISK", "active"),
        ("NO_STRATEGY005_ZERO_TRADE_RESIDUAL_IN_REPORT", "active"),
        ("NO_AGENT_IS_DETERMINISTIC_ROUTE_NOT_MODEL", "active"),
    ]:
        append_jsonl(ROOT / "14_ledgers" / "rule_self_audit.jsonl", dict(common, event="rule_self_audit", rule=rule, status=status))
    append_jsonl(ROOT / "14_ledgers" / "failure_patterns.jsonl", dict(common, event="failure_pattern", pattern="daily_report_parallel_state_residuals", status="absorbed", summary="daily_report showed scope/verdict '?' and Strategy005 0t due parallel state reads; bnb_factory_state_v2 now provides canonical state."))
    print(json.dumps({"ok": True, "report_sha256": report_sha, "report": str(REPORT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

