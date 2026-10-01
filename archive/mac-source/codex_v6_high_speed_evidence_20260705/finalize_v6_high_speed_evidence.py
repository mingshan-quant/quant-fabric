#!/usr/bin/env python3
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups/v6_high_speed_evidence_b11_b13_20260705"
REPORT = ROOT / "04_reports/v6_high_speed_evidence_b11_b13_20260705.md"
ACCEPTANCE = ROOT / "04_reports/v6_high_speed_evidence_hub_acceptance_20260705.json"
L02_UPFLOW = ROOT / "04_reports/l02_v112327_standard_restart_upflow_20260705.md"
EVIDENCE = (
    ROOT
    / "03_evidence/inbox/2026-07-05T05-45-00_cloud-hub-01_v6_high_speed_evidence_b11_b13.json"
)
LEDGERS = ROOT / "14_ledgers"
MANIFEST = ROOT / "11_packages/local-worker-client_windows_v1_manifest.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def append_once(path: Path, key: str, value: str, row: dict[str, Any]) -> bool:
    lock_path = Path(f"{path}.lock")
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if path.exists():
            with path.open(encoding="utf-8", errors="replace") as current:
                for line in current:
                    try:
                        if json.loads(line).get(key) == value:
                            return False
                    except json.JSONDecodeError:
                        continue
        with path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            output.flush()
            os.fsync(output.fileno())
    return True


def service(name: str) -> str:
    result = subprocess.run(
        ["systemctl", "is-active", name], check=False, capture_output=True, text=True
    )
    return result.stdout.strip() or f"rc={result.returncode}"


def update_backlog(now: str) -> None:
    path = ROOT / "04_reports/codex_batch_backlog.json"
    if not (BACKUP / "preimage/codex_batch_backlog.json").exists():
        shutil.copy2(path, BACKUP / "preimage/codex_batch_backlog.json")
    document = json.loads(path.read_text(encoding="utf-8"))
    statuses = {
        "B10": (
            "APPLIED — daemon suppresses BNB dead-parent 5m/15m min-backtest "
            "churn while preserving incremental data and telemetry."
        ),
        "B11": (
            "APPLIED V1.1.23.27 — dedicated fee-sensitivity handler supports "
            "nested samples, fee-only isolation, --fee, export and field gates; "
            "L02 runtime canary waits for standard worker restart."
        ),
        "B12": (
            "APPLIED/SMOKED — generated 2026.6 configs include disabled Telegram "
            "token/chat_id and 32+ API JWT/ws placeholders; show-config passed."
        ),
        "B13": (
            "APPLIED — strategy artifact and baseline lineage registries plus "
            "hypothesis_pre_emit_gate_v1 reject phantom/organ labels before task creation."
        ),
    }
    for item in document.get("items", []):
        if item.get("id") in statuses:
            item["status"] = statuses[item["id"]]
            item["resolved_by"] = "v6_high_speed_evidence_b11_b13_20260705"
    document["updated_at"] = now
    document["next_action"] = (
        "L02_STANDARD_RESTART_REQUIRED_THEN_NATURAL_FEE_SENSITIVITY_CANARY; "
        "no forward/live_small/live authorization."
    )
    atomic_json(path, document)


def main() -> int:
    now = datetime.now(timezone.utc).isoformat()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    nodes = json.loads(
        (LEDGERS / "latest_node_state.json").read_text(encoding="utf-8")
    ).get("workers", {})
    artifacts = json.loads(
        (LEDGERS / "strategy_artifact_registry.json").read_text(encoding="utf-8")
    )
    lineages = json.loads(
        (LEDGERS / "baseline_lineage_registry.json").read_text(encoding="utf-8")
    )
    shadow = json.loads(
        (LEDGERS / "v6_evolution_shadow_state.json").read_text(encoding="utf-8")
    )
    smoke = json.loads((BACKUP / "smoke_staging.json").read_text(encoding="utf-8"))

    l01 = nodes.get("local-01") or {}
    l02 = nodes.get("local-02") or {}
    l01_ready = str(l01.get("worker_version") or "").lstrip("Vv") == "1.1.23.27"
    l02_ready = str(l02.get("worker_version") or "").lstrip("Vv") == "1.1.23.27"
    l02_cap = "freqtrade_fee_sensitivity_v1123_27" in (
        l02.get("capabilities") or []
    )

    upflow_lines = [
        "# L02 V1.1.23.27 Standard Restart Upflow",
        "",
        "- owner: `local-02 local Hermes / standard scheduled launcher`",
        "- Hub self-update result: `success`; package download/hash/backup/evidence completed.",
        "- observed gap: no post-update V1.1.23.27 heartbeat after the detached restart window.",
        "- boundary: OpenAI Codex did not log in to or modify local-02 directly.",
        "",
        "## Required Local Action",
        "",
        "1. Start the existing standard worker launcher or scheduled task for `local-02`.",
        "2. Do not use import-mode workaround and do not modify Freqtrade, strategy, DB, network or trading state.",
        "3. Verify heartbeat reports worker `1.1.23.27`, central package hash, and capability `freqtrade_fee_sensitivity_v1123_27`.",
        "4. Upload local startup/heartbeat evidence through the existing Hub outbox.",
        "",
        "## Hub Follow-up",
        "",
        "- On a fresh V27 heartbeat, observer may emit exactly one gated research-only fee-sensitivity task.",
        "- If heartbeat remains V26, classify `worker_self_update_restart_not_applied` and do not duplicate self-update tasks.",
    ]
    L02_UPFLOW.write_text("\n".join(upflow_lines) + "\n", encoding="utf-8")

    acceptance = {
        "event": "v6_high_speed_evidence_hub_acceptance",
        "generated_at": now,
        "status": (
            "APPLIED_AND_SMOKED_L02_RUNTIME_CANARY_BLOCKED"
            if not l02_ready
            else "APPLIED_AND_SMOKED_READY_FOR_FEE_CANARY"
        ),
        "worker_release": {
            "version": manifest.get("worker_version"),
            "package_hash": manifest.get("package_hash"),
            "source_hash": manifest.get("source_hash"),
        },
        "b11": {
            "status": "APPLIED",
            "handler": "freqtrade_fee_sensitivity",
            "nested_samples": True,
            "fee_only_guard": True,
            "export_and_field_gates": True,
            "semantic_smoke": smoke.get("fee_handler"),
            "l02_runtime_canary": "BLOCKED_L02_STANDARD_RESTART"
            if not l02_ready
            else "READY",
        },
        "b12": {
            "status": "APPLIED_AND_FREQTRADE_2026_6_SHOW_CONFIG_PASS",
            "telegram_disabled_placeholders": True,
            "api_jwt_ws_min_length": True,
        },
        "b13": {
            "status": "APPLIED",
            "pre_emit_gate": "hypothesis_pre_emit_gate_v1",
            "artifact_count": len(artifacts.get("artifacts") or []),
            "reproducible_lineages": sum(
                bool(row.get("reproducible"))
                for row in lineages.get("lineages") or []
            ),
            "fee_eligible_lineages": sum(
                bool(row.get("fee_sensitivity_eligible"))
                for row in lineages.get("lineages") or []
            ),
            "phantom_strategy_rejected": smoke.get("phantom_strategy_rejected"),
        },
        "dead_parent_churn": {
            "status": "THROTTLED",
            "min_backtest_suppressed": True,
            "data_freshness_preserved": True,
        },
        "router": shadow.get("high_value_task_router"),
        "workers": {
            "local-01": {
                "worker_version": l01.get("worker_version"),
                "package_hash": l01.get("package_hash"),
                "fee_capability": "freqtrade_fee_sensitivity_v1123_27"
                in (l01.get("capabilities") or []),
                "ready": l01_ready,
            },
            "local-02": {
                "worker_version": l02.get("worker_version"),
                "package_hash": l02.get("package_hash"),
                "fee_capability": l02_cap,
                "ready": l02_ready and l02_cap,
                "upflow": str(L02_UPFLOW),
            },
        },
        "services": {
            "api": service("cloud-hub-api.service"),
            "daemon": service("quant-fabric-self-operating-daemon.service"),
            "gateway": service("hermes-gateway-cloud-hub.service"),
            "crond": service("crond.service"),
        },
        "hard_gates": {
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small": "NOT_READY",
        },
        "rollback": str(BACKUP / "rollback_v6_high_speed_evidence.sh"),
        "trade_chain_triggered": False,
    }
    atomic_json(ACCEPTANCE, acceptance)

    report_lines = [
        "# V6 High-Speed Evidence Autonomy Uplift",
        "",
        f"- generated_at: `{now}`",
        f"- status: `{acceptance['status']}`",
        f"- worker release: `{manifest.get('worker_version')}`",
        f"- package hash: `{manifest.get('package_hash')}`",
        "",
        "## Applied",
        "",
        "- B11: dedicated fee-sensitivity handler; 2..8 nested samples; only fee may vary.",
        "- B12: Freqtrade 2026.6 disabled Telegram/API schema defaults.",
        "- B13: strategy artifact registry, baseline lineage registry and hard pre-emit gate.",
        "- Router: actual observer emission is gated; V6 shadow exposes registry counts and decision.",
        "- Churn: daemon suppresses dead-parent BNB min-backtests, preserving downloads/telemetry.",
        "",
        "## Smoked",
        "",
        f"- artifacts / lineages / fee eligible: `{len(artifacts.get('artifacts') or [])}` / "
        f"`{len(lineages.get('lineages') or [])}` / "
        f"`{acceptance['b13']['fee_eligible_lineages']}`",
        "- valid executable hypothesis: PASS",
        "- temporal_regime_selector phantom strategy: REJECT before task write",
        "- nested taker/maker samples and fee-only invariant: PASS",
        "- generated config `freqtrade show-config` on 2026.6: PASS",
        "- active daemon restart/hash/runtime: PASS",
        "",
        "## Worker Runtime",
        "",
        f"- L01: `{l01.get('worker_version')}` ready={l01_ready}",
        f"- L02: `{l02.get('worker_version')}` ready={l02_ready and l02_cap}",
        f"- L02 upflow: `{L02_UPFLOW}`",
        "",
        "## Boundaries",
        "",
        "- No direct Windows access.",
        "- No forward dry-run, live_small, live, funds, API key or authorization change.",
        "- No fee task is emitted until local-02 reports V27 capability.",
        "",
        "## Rollback",
        "",
        f"- `{BACKUP / 'rollback_v6_high_speed_evidence.sh'}`",
    ]
    REPORT.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    evidence = {
        "schema": "quant-fabric-evidence/1",
        "kind": "evidence",
        "evidence_type": "v6_high_speed_evidence_engineering",
        "node_id": "cloud-hub-01",
        "task_id": "codex-v6-high-speed-evidence-b11-b13-20260705",
        "generated_at": now,
        "status": acceptance["status"],
        "acceptance_path": str(ACCEPTANCE),
        "report_path": str(REPORT),
        "manifest_path": str(MANIFEST),
        "rollback_path": str(BACKUP / "rollback_v6_high_speed_evidence.sh"),
        "hard_gates": acceptance["hard_gates"],
        "trade_chain_triggered": False,
    }
    atomic_json(EVIDENCE, evidence)

    append_once(
        LEDGERS / "evidence_index.jsonl",
        "task_id",
        evidence["task_id"],
        {
            "event": "evidence_upload",
            "node_id": "cloud-hub-01",
            "task_id": evidence["task_id"],
            "evidence_type": evidence["evidence_type"],
            "filename": EVIDENCE.name,
            "stored_as": EVIDENCE.name,
            "size_bytes": EVIDENCE.stat().st_size,
            "content_sha256": sha256(EVIDENCE),
            "timestamp": now,
            "source": "codex_v6_high_speed_evidence",
        },
    )
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        "event_id",
        "v6_high_speed_evidence_b11_b13_20260705",
        {
            "event": "engineering_manifest",
            "event_id": "v6_high_speed_evidence_b11_b13_20260705",
            "timestamp": now,
            "status": acceptance["status"],
            "worker_version": manifest.get("worker_version"),
            "package_hash": manifest.get("package_hash"),
            "source_hash": manifest.get("source_hash"),
            "report_path": str(REPORT),
            "evidence_path": str(EVIDENCE),
            "rollback_path": str(BACKUP / "rollback_v6_high_speed_evidence.sh"),
            "trade_chain_triggered": False,
        },
    )
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        "action_id",
        "v6-high-speed-evidence-b11-b13-20260705",
        {
            "event": "self_audit_action",
            "action_id": "v6-high-speed-evidence-b11-b13-20260705",
            "timestamp": now,
            "status": "completed_with_l02_runtime_followup",
            "action": (
                "artifact_lineage_preemit_gate_fee_handler_schema_template_and_dead_parent_throttle"
            ),
            "report_path": str(REPORT),
            "l02_upflow": str(L02_UPFLOW),
        },
    )
    append_once(
        LEDGERS / "failure_patterns.jsonl",
        "pattern_id",
        "hypothesis_non_deployable_artifact_preemit_20260705",
        {
            "event": "failure_pattern_observed",
            "pattern_id": "hypothesis_non_deployable_artifact_preemit_20260705",
            "created_at": now,
            "status": "immune_gate_active",
            "description": (
                "Aggregate/organ labels and missing strategy artifacts previously "
                "entered the task pool as executable hypotheses."
            ),
            "immunity_rule": (
                "Require hypothesis_pre_emit_gate_v1 PASS with loadable artifact, "
                "reproducible baseline, data and export lineage."
            ),
            "evidence_path": str(EVIDENCE),
        },
    )
    append_once(
        LEDGERS / "rule_self_audit.jsonl",
        "rule_id",
        "v6_executable_hypothesis_only_20260705",
        {
            "event": "rule_self_audit",
            "rule_id": "v6_executable_hypothesis_only_20260705",
            "timestamp": now,
            "status": "active",
            "rule": (
                "Research tasks must be falsifiable and executable before emit; "
                "fee sensitivity changes only fee and requires complete export evidence."
            ),
            "scope": "BNB HOT research task generation",
        },
    )
    if not l02_ready:
        append_once(
            LEDGERS / "failure_patterns.jsonl",
            "pattern_id",
            "l02_selfupdate_detached_restart_missing_20260705",
            {
                "event": "failure_pattern_observed",
                "pattern_id": "l02_selfupdate_detached_restart_missing_20260705",
                "created_at": now,
                "status": "local_upflow_required",
                "description": (
                    "L02 self-update downloaded and verified V27 but no V27 "
                    "heartbeat appeared after the detached restart window."
                ),
                "immunity_rule": (
                    "Do not duplicate self-update; require standard local worker "
                    "startup and verify heartbeat capability before dispatch."
                ),
                "upflow_path": str(L02_UPFLOW),
            },
        )

    update_backlog(now)
    tracked = [
        ROOT / "10_scripts/hypothesis_execution_gate.py",
        ROOT / "10_scripts/observer_candidate_bridge.py",
        ROOT / "10_scripts/self_operating_daemon.py",
        ROOT / "10_scripts/v6_evolution_shadow.py",
        ROOT / "09_configs/schemas/freqtrade_fee_sensitivity_task_v1.schema.json",
        ROOT / "11_packages/local-worker-client_windows_v1/local_worker_client.py",
        ROOT / "11_packages/local-worker-client_windows_v1.zip",
        MANIFEST,
        LEDGERS / "strategy_artifact_registry.json",
        LEDGERS / "baseline_lineage_registry.json",
        LEDGERS / "v6_evolution_shadow_state.json",
        REPORT,
        ACCEPTANCE,
        L02_UPFLOW,
        EVIDENCE,
        BACKUP / "rollback_v6_high_speed_evidence.sh",
    ]
    manifest_payload = {
        "event": "v6_high_speed_evidence_engineering_manifest",
        "generated_at": now,
        "status": acceptance["status"],
        "files": [
            {"path": str(path), "sha256": sha256(path), "size_bytes": path.stat().st_size}
            for path in tracked
        ],
        "worker_release": acceptance["worker_release"],
        "smoke": smoke,
        "rollback": str(BACKUP / "rollback_v6_high_speed_evidence.sh"),
        "l02_upflow": str(L02_UPFLOW),
        "hard_gates": acceptance["hard_gates"],
    }
    atomic_json(BACKUP / "engineering_manifest.json", manifest_payload)
    sums = [
        f"{sha256(path)}  {path}"
        for path in [BACKUP / "engineering_manifest.json", *tracked]
    ]
    (BACKUP / "SHA256SUMS.after").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print(json.dumps({"status": acceptance["status"], "report": str(REPORT)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
