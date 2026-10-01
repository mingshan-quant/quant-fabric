#!/usr/bin/env python3
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
REPORT = ROOT / "04_reports" / "Codex_V5_BNB_factory_stage3_20260624.md"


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
        "event_id": "codex_v5_bnb_factory_stage3_20260624",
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
    append_jsonl(ROOT / "14_ledgers" / "engineering_manifest.jsonl", dict(
        common,
        event="engineering_patch",
        stage="V5_BNB_FACTORY_STAGE3",
        changed_files=[
            "/opt/quant-fabric/10_scripts/bnb_factory_state_v2.py",
            "/opt/quant-fabric/10_scripts/daily_report.sh",
            "/opt/quant-fabric/09_configs/hermes/skills/devops/quant-fabric/scripts/pool_health_clean.py",
        ],
        added_files=[
            "/opt/quant-fabric/10_scripts/bnb_factory_stage3.py",
            "/opt/quant-fabric/14_ledgers/bnb_factory_stage3_state.json",
            "/opt/quant-fabric/14_ledgers/bnb_dedup_cooldown_state.json",
            "/opt/quant-fabric/14_ledgers/bnb_continuous_evidence_gates.json",
        ],
        rollback_path="/opt/quant-fabric/08_backups/codex_v5_bnb_factory_stage3_20260624/",
    ))
    append_jsonl(ROOT / "14_ledgers" / "self_audit_actions.jsonl", dict(
        common,
        event="self_audit_action",
        action="bnb_factory_stage3_integrated",
        status="completed",
        state_path="/opt/quant-fabric/14_ledgers/bnb_factory_stage3_state.json",
        continuous_gates_path="/opt/quant-fabric/14_ledgers/bnb_continuous_evidence_gates.json",
    ))
    for rule in [
        "BNB_STAGE3_MARK_OI_SOURCE_STATUS_REQUIRED",
        "BNB_STAGE3_DEDUP_COOLDOWN_CONSUMED_BEFORE_HEAVY_SWEEP",
        "BNB_CONTINUOUS_EVIDENCE_GATES_MACHINE_READABLE",
        "BNB_REPORT_24H_AND_SINCE_LAST_REQUIRED",
        "NO_FORWARD_OR_LIVE_SMALL_WHILE_VERIFIED_POSITIVE_ZERO",
    ]:
        append_jsonl(ROOT / "14_ledgers" / "rule_self_audit.jsonl", dict(
            common,
            event="rule_self_audit",
            rule=rule,
            status="active",
        ))
    append_jsonl(ROOT / "14_ledgers" / "failure_patterns.jsonl", dict(
        common,
        event="failure_pattern",
        pattern="bnb_factory_stage3_static_report_without_machine_gates",
        status="absorbed",
        summary="Stage3 adds machine-readable risk, dedup, affected-slice policy, and 6h/24h/72h/7d/30d gates for BNB HOT lane.",
    ))
    print(json.dumps({"ok": True, "report_sha256": report_sha, "report": str(REPORT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
