#!/usr/bin/env python3
"""Append Codex V5 BNB factory engineering closure records."""
import hashlib
import json
import os
from datetime import datetime, timezone

ROOT = "/opt/quant-fabric"
REPORT = f"{ROOT}/04_reports/Codex_V5_BNB_factory_engineering_20260623.md"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def append_jsonl(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")


def main():
    now = datetime.now(timezone.utc).isoformat()
    report_sha = sha256(REPORT) if os.path.exists(REPORT) else None
    files = {
        "/opt/quant-fabric/10_scripts/evidence_index_parameter_matrix_absorber.py": "85122fb3c5b86d0158fed7240988772b2dda871ae7bb068bc5174b7af2ee1a82",
        "/opt/quant-fabric/09_configs/hermes/skills/devops/quant-fabric/scripts/pool_health_clean.py": "62e41a8d34227ceabea30b1e8296541b988b2d55a245f8438f23e22db44ac557",
        "/opt/quant-fabric/10_scripts/ranking_post_gate_guard.py": "a072f5ed48bf34689d9fc1a06cdae0383093acbb06eac8809d602da711e0fd29",
        "/opt/quant-fabric/10_scripts/daily_report.sh": "082d7b3b76400f7c91fd2a74de75f85c977e98c8e48ee8424324a96ea6c1a13a",
        "/opt/quant-fabric/10_scripts/daily_report_v9_bnb_section.py": "fc28872f9b3552a008bb7139a23cbfde56a42dec7d34a368c2c97c8ff7ec4925",
    }
    common = {
        "timestamp": now,
        "source": "openai_codex",
        "event_id": "codex_v5_bnb_factory_engineering_20260623",
        "asset": "BNB/USDT:USDT",
        "live_forbidden": True,
        "authorization_scope_changed": False,
        "report_path": REPORT,
        "report_sha256": report_sha,
    }

    append_jsonl(
        f"{ROOT}/14_ledgers/engineering_manifest.jsonl",
        dict(
            common,
            event="engineering_patch",
            changed_files=files,
            rollback_path="/opt/quant-fabric/08_backups/codex_v5_one_shot_absorber_bridge_20260623T154554Z/",
            validation=[
                "safe_task_ingestion payload accepted",
                "evidence_index parameter matrix absorbed",
                "ranking_post_gate_version unified_v2_20260621",
                "strategy_scheduler verified_positive=0 forward_candidate=0 live_small=NOT_READY",
                "daily_report_v9 section exposes matrix absorption",
                "cloud-hub-api health ok",
            ],
        ),
    )

    append_jsonl(
        f"{ROOT}/14_ledgers/self_audit_actions.jsonl",
        dict(
            common,
            event="self_audit_action",
            action="replace_unreliable_one_shot_hot_path_with_recurring_pool_health_bridge",
            status="completed",
            evidence=[
                "/opt/quant-fabric/04_reports/pool_health_reliable_bridge_latest.json",
                "/opt/quant-fabric/04_reports/evidence_index_parameter_matrix_absorber_latest.json",
                "/opt/quant-fabric/04_reports/ranking_post_gate_guard_latest.json",
            ],
        ),
    )

    for pattern, summary in [
        (
            "hermes_one_shot_cron_last_run_null_not_reliable_for_hot_path",
            "One-shot Hermes jobs can stay last_run_at=null; HOT tasks need recurring safe ingestion bridge.",
        ),
        (
            "absorber_ignores_evidence_index_inbox",
            "EQ absorber reading only staging ledgers misses indexed L02 evidence already stored in evidence inbox.",
        ),
    ]:
        append_jsonl(
            f"{ROOT}/14_ledgers/failure_patterns.jsonl",
            dict(
                common,
                event="failure_pattern",
                pattern=pattern,
                severity="P1",
                status="absorbed",
                summary=summary,
                prevention="pool_health recurring bridge plus evidence_index_parameter_matrix_absorber",
            ),
        )

    for rule, status in [
        ("STAGING_CREATED_NOT_LEDGER_UPDATED", "guarded_by_safe_task_ingestion_bridge"),
        ("EVIDENCE_INDEX_NOT_EQ_CONSUMED", "guarded_by_evidence_index_parameter_matrix_absorber"),
        ("EQ_NOT_RANKING_NOT_SCHEDULER", "guarded_by_absorber_scheduler_ranking_update"),
        ("ONE_SHOT_NOT_HOT_PATH", "guarded_by_recurring_pool_health_bridge"),
    ]:
        append_jsonl(
            f"{ROOT}/14_ledgers/rule_self_audit.jsonl",
            dict(
                common,
                event="rule_self_audit",
                rule=rule,
                status=status,
                cadence="pool_health_10min_and_daily_report_prewrite",
            ),
        )

    print(json.dumps({"ok": True, "report": REPORT, "report_sha256": report_sha}, ensure_ascii=False))


if __name__ == "__main__":
    main()
