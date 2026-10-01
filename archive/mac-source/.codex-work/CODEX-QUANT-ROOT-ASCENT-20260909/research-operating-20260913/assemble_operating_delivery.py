"""Bind actual component receipts into one same-Mission Builder handoff."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from context import B, REMOTE, save


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(name):
    return json.loads((B / name).read_bytes())


def ref(name, role):
    p = B / name
    assert p.is_file() and not p.is_symlink(), name
    return {"path": REMOTE + "/" + name, "sha256": sha(p),
            "bytes": p.stat().st_size, "role": role}


def main():
    runtime = read("runtime-final.json")
    baseline = read("initial-p0.json")
    production = read("final-deployment-identity.json")
    issues = read("remaining-conditions.json")
    report = read("report-evolution-live-smoke.json")
    assert not runtime["new_economic_task_events"]
    assert production["all_deployed_pins_match"]
    assert production["old_frozen_packages_unchanged"]
    assert runtime["root_pointer"]["sha256"] == "ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d"
    evidence = []
    for name, role in read("selected-evidence.json").items():
        evidence.append(ref(name, role))
    facts = {
        "mission": B.parent.name,
        "continuation": "QF-20260913-RESEARCH-OPERATING-CLOSURE-R1",
        "fact_cutoff": runtime["at"], "assembled_at": datetime.now(timezone.utc).isoformat(),
        "status": "SCOPED_BUILDER_DELIVERY_WITH_EXPLICIT_OPEN_OBLIGATIONS",
        "whole_mission_complete": False, "independent_acceptance": False,
        "canonical_acceptance_created": False,
        "authority": {"root_pointer_sha256": runtime["root_pointer"]["sha256"],
                      "active_root_sha256": "30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619",
                      "new_economic_grant": False, "stopped_native_sessions_restarted": False,
                      "trading_capital_credential_promotion_changed": False},
        "paired_capability": {
            "engine": ref("paired/qf_paired_calibration.py", "ENGINE_SOURCE_SHA256"),
            "real_input_quality": ref("paired/prepared/quality-successor-v3.json", "ACTUAL_73_EVENT_QUALITY_ONLY"),
            "events": 73, "adjacent_events": 25, "research_identity_preserved": True,
            "exact_close_reopen": True, "native_freqtrade_equivalence_claimed": False,
            "cost": "0.0005 fee each side; 0.0005 base slippage / 0.001 stress; real mark/funding input",
            "funding_ownership": "Explicit (entry,exit] closing-position convention; lawful REOPEN required before real execution",
            "quantity_semantics": "theoretical fractional quantity, not broker lot fills; unobserved metadata stays UNKNOWN",
            "economic_authority_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
            "new_program_registered": False, "real_paired_engine_run": False,
            "dedup_recovery": "allocation-once; authenticated claim/runtime; original completion digest; no reexecute on custody recovery",
            "consumption": "Same existing program controller, intake, Worker task route and Hub exact recomputation; synthetic behavior proof only",
        },
        "worker": runtime["worker"],
        "routing": issues["routing"],
        "report": {
            "schema": "seven sourced dimensions; one JSON/Markdown truth",
            "window": "BJT [previous 06:00,current 06:00)",
            "schedule": "Existing 06:00 seal and 06:05 delivery unchanged",
            "preview_only_not_historical_rewrite": report["no_report_sealed"],
            "sealed_20260913_preserved": report["sealed_report_unchanged"],
            "coverage": "1d covered; 7d/30d/earliest incomplete identities explicitly UNKNOWN; no invented weighted score",
            "no_denominator_no_rate": True,
            "current_fault": "Today's retained seal contains canonical read failure; fresh bounded collector succeeds, historical timeout cause unproven",
        },
        "evolution": {
            "fresh_root_cause": "Old producer exists, no longer current daily path; active sentinel and third-eye still consumed its old ledgers",
            "false_retirement_claim_retracted": True,
            "changed": "Current report duty/coverage source, stable issue lifecycle and persisted consumer receipt; no empty ledger writes",
            "natural_consumption": runtime["new_operating_consumer_records"],
            "next_existing_consumers": runtime["jobs"],
            "next_natural_seal": "2026-09-14T06:00:00+08:00",
            "old_ledgers_preserved": True, "new_scheduler": False,
            "future_cycles_already_passed": False,
        },
        "version": read("version-revalidation.json"),
        "api_transitions": [read("api-gate-reload-receipt.json"), read("api-private-reload-receipt.json")],
        "capacity": {
            "before": baseline["capacity"], "after": runtime["capacity"],
            "available_byte_delta": runtime["capacity"]["available_bytes"] - baseline["capacity"]["available"],
            "delta_scope": "whole mount samples include concurrent writes; not cleanup attribution",
            "new_purged_bytes": 0, "prior_cleanup_recredited": False,
            "long_term_growth_known": False, "new_resource_purchase": False,
        },
        "economics": {"new_development_results": 0, "new_independent_positive": 0,
                      "new_independent_negative": 0, "new_boundary_evidence": 0,
                      "new_real_executions": 0, "new_research_model_calls": 0,
                      "synthetic_tests_counted_as_economics": False,
                      "old_settled_trials_rerun": False},
        "night_Hermes_review": {
            "path": "/opt/quant-fabric/04_reports/continuation_accept_20260913_R1.json",
            "sha256": "8d8a7db354e50b708847b6623b71e12a61632c9570b5615f4fc5e569398b1dc0",
            "preserved_scope": "8/8 frozen hashes, 4/4 deployed identities and partial source checks",
            "not_demonstrated": "full independent behavior/recovery, signed scoped decision and canonical acceptance receipt",
        },
        "remaining_conditions": issues,
        "publication": {"source": ref("intake-receipt.json", "MAC_HUB_SOURCE_CUSTODY"),
                        "session_Google_and_Mac": "post-freeze final-publication-receipt.json, separate destination readbacks",
                        "Hub_unattended_Google": runtime["google_offline_grant"]},
        "tests_scope": "Component suites overlap; see raw results, not additive economic or independent acceptance counts",
        "evidence": evidence,
    }
    save("delivery-facts.json", facts)
    lines = ["# 原 Mission：研究接口、七维经营与告警接续交付", "",
             "本包是 Builder 差异交付，不是整项 Mission 完成或正式 Acceptance。", "",
             "## 实际增量", "",
             "- 精确成对开发对照已具备工蜂与Hub消费实现，保留73事件、相邻平仓重开、费用、资金费和一次分配身份；未运行真实经济样本。",
             "- 七维报告由真实事件生成；缺分母、身份或账单的项目保持未知。旧已封口报告不改写。",
             "- 旧进化生产者并未退役。告警及第三眼改读当前报告职责，实际自然消费记录与重复/恢复测试分列。",
             "- 正式发布工蜂，真实启动/治理/路由诊断和API加载身份见原件；不以版本字符串替代行为证据。", "",
             "## 经济与未闭合条件", "", "本轮开发、独立正、独立负及边界经济 Evidence 净增均为0。未重跑旧已结算试验。",
             "", json.dumps(issues, ensure_ascii=False, indent=2), "",
             "## 验收与恢复", "",
             "保留夜间Hermes的有效哈希/部署检查。新差异需合格Acceptor按原标准独立复验、范围裁决和正式消费；Registry接收/通知不等于验收。",
             "工蜂反向发布、Hub源码前像及已发新版报告后的兼容恢复各有程序/隔离行为证据。没有在生产Windows执行实际降级。",
             "不重启停止的审批会话，不申请或制造新预算，不要求Owner逐项传话。", "",
             "## 完整证据", "",
             "同目录 delivery-manifest.json 绑定部署、前像、原始测试、真实机器回证及范围限制。知识四段最终回证在父目录 final-publication-receipt.json。",
             "所有外部研究资料、测试与工程改进均不构成经济晋级。", ""]
    p = B / "DELIVERY.md"
    with p.open("x") as f:
        f.write("\n".join(lines))
    print(json.dumps({"facts": sha(B / "delivery-facts.json"), "delivery": sha(p)}))


if __name__ == "__main__":
    main()
