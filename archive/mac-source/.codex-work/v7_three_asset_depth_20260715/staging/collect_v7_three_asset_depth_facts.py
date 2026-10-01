#!/usr/bin/env python3
"""Collect bounded, projected facts for the V7 three-asset depth handoff."""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.request import urlopen


BASE = Path("/opt/quant-fabric")
LEDGERS = BASE / "14_ledgers"
REPORTS = BASE / "04_reports"
PACKAGES = BASE / "11_packages"

PACKAGE_SHA = "98ca461ad40fe319d27ce7b8f2047ebc39be6d922db0946e03667884aae8a8f7"
SOURCE_SHA = "b85b2c115d6b05c6c22b160c2f015893a9e1157530bce0e49f2b17c2df39b6fc"
ARTIFACT_SHA = "c0d8e479a751b1aed81edda560ac37f97ddda4b74fc1da6418ed732fbe643690"
CONTRACT_SHA = "4a5432f7638b0bb12844dfe426294f30660102a2ca273ca45fbb2e27785f0431"
CONTINUITY_TASK = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260715-140808"
DISCOVERY_TASK = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260715-141140"


def load_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tail_jsonl(path: Path, limit: int = 5000) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in deque(handle, maxlen=limit):
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                rows.append(value)
    return rows


def find_latest(rows: Iterable[dict[str, Any]], **matches: str) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for row in rows:
        if all(str(row.get(key) or "") == value for key, value in matches.items()):
            found = row
    return found


def nested(value: Any, *keys: str, default: Any = None) -> Any:
    current = value
    for key in keys:
        if not isinstance(current, dict):
            return default
        current = current.get(key)
    return default if current is None else current


def service_state(unit: str) -> str:
    result = subprocess.run(
        ["systemctl", "is-active", unit],
        text=True,
        capture_output=True,
        check=False,
        timeout=10,
    )
    return result.stdout.strip() or f"exit_{result.returncode}"


def api_health() -> dict[str, Any]:
    for endpoint in ("http://127.0.0.1:18080/health",):
        try:
            with urlopen(endpoint, timeout=5) as response:
                body = response.read(4096).decode("utf-8", errors="replace")
            parsed = json.loads(body)
            return {"endpoint": endpoint, "status": response.status, "body": parsed}
        except Exception:
            continue
    return {"endpoint": "", "status": 0, "body": {}}


def project_heartbeat(node: str, state: dict[str, Any]) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    for container_key in ("nodes", "workers", "node_states"):
        container = state.get(container_key)
        if isinstance(container, dict) and isinstance(container.get(node), dict):
            candidates.append(container[node])
    if isinstance(state.get(node), dict):
        candidates.append(state[node])
    raw = candidates[-1] if candidates else {}
    capabilities = raw.get("capabilities") or raw.get("capability_ids") or []
    if isinstance(capabilities, dict):
        capabilities = list(capabilities)
    return {
        "node_id": node,
        "timestamp": raw.get("timestamp") or raw.get("last_seen") or raw.get("heartbeat_at"),
        "worker_version": raw.get("worker_version") or raw.get("version"),
        "package_hash": raw.get("package_hash") or raw.get("worker_package_hash"),
        "freqtrade_version": raw.get("freqtrade_version"),
        "current_task": raw.get("current_task") or raw.get("current_task_id") or "",
        "capability_count": len(capabilities) if isinstance(capabilities, list) else 0,
        "has_mark_api_gap_repair": "futures_mark_price_api_gap_repair_v1123_36" in capabilities,
    }


def main() -> None:
    package_path = PACKAGES / "local-worker-client_windows_v1.zip"
    package_manifest_path = PACKAGES / "local-worker-client_windows_v1_manifest.json"
    source_path = PACKAGES / "local-worker-client_windows_v1" / "local_worker_client.py"
    package_manifest = load_json(package_manifest_path, {})
    node_state = load_json(LEDGERS / "latest_node_state.json", {})
    continuity_state = load_json(LEDGERS / "futures_data_continuity_state.json", {})
    factory = load_json(LEDGERS / "bnb_factory_state.json", {})
    candidate_state = load_json(LEDGERS / "strategy_family_candidate_state.json", {})
    frontend_state = load_json(LEDGERS / "strategy_research_frontend_state.json", {})
    multi_asset_state = load_json(LEDGERS / "multi_asset_factory_state_v7.json", {})
    trial_state = load_json(LEDGERS / "research_trial_ledger_state.json", {})
    jsonl_integrity = load_json(REPORTS / "jsonl_incremental_integrity_latest.json", {})
    append_only_snapshot = load_json(
        BASE / "08_backups" / "ledger_integrity_snapshots" / "append_only_integrity_snapshot.json",
        {},
    )

    task_rows = tail_jsonl(LEDGERS / "tasks.jsonl", 1500)
    result_rows = tail_jsonl(LEDGERS / "results.jsonl", 1200)
    structured_rows = tail_jsonl(LEDGERS / "structured_backtest_results.jsonl", 800)
    eq_rows = tail_jsonl(LEDGERS / "execution_quality_ledger.jsonl", 1200)
    evidence_rows = tail_jsonl(LEDGERS / "evidence_index.jsonl", 1200)
    continuity_rows = tail_jsonl(LEDGERS / "futures_data_continuity_ledger.jsonl", 400)

    continuity_result = find_latest(result_rows, task_id=CONTINUITY_TASK)
    continuity_proof_state = find_latest(continuity_rows, task_id=CONTINUITY_TASK)
    if not continuity_proof_state and continuity_state.get("task_id") == CONTINUITY_TASK:
        continuity_proof_state = continuity_state
    discovery_result = find_latest(result_rows, task_id=DISCOVERY_TASK)
    structured = find_latest(structured_rows, source_task_id=DISCOVERY_TASK)
    if not structured:
        structured = find_latest(structured_rows, task_id=DISCOVERY_TASK)
    eq = find_latest(eq_rows, source_task_id=DISCOVERY_TASK)
    if not eq:
        eq = find_latest(eq_rows, task_id=DISCOVERY_TASK)

    continuity_evidence = find_latest(evidence_rows, task_id=CONTINUITY_TASK)
    discovery_evidence = find_latest(evidence_rows, task_id=DISCOVERY_TASK)
    report_path = REPORTS / "daily_report_20260715.md"
    report_text = report_path.read_text(encoding="utf-8", errors="replace") if report_path.exists() else ""
    report_has_semivariance = all(
        marker in report_text
        for marker in (
            "bnb_semivariance_shock_reversal_v1",
            "OOS_SEALED_WAIT_FOR_WINDOW",
            "79 | 11.9912 | 1.2066 | 4.0912",
        )
    )
    report_proof_semantics_ok = (
        "待当前候选标准任务产证" in report_text
        or (
            report_has_semivariance
            and '\"data_continuity\": true' in report_text
            and '\"funding_history\": true' in report_text
            and '\"mark_history\": true' in report_text
        )
    )

    package_capabilities = package_manifest.get("capabilities") or []
    package_task_types = package_manifest.get("supported_task_types") or package_manifest.get("task_types") or []
    workers = {
        node: project_heartbeat(node, node_state)
        for node in ("local-01", "local-02")
    }

    continuity_payload = nested(continuity_result, "details", default={})
    discovery_payload = nested(discovery_result, "details", default={})
    if isinstance(discovery_payload, dict):
        structured_payload = discovery_payload.get("structured_result") or discovery_payload.get("result") or {}
    else:
        structured_payload = {}

    validation = {
        "event": "codex_v7_three_asset_depth_validation",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "cloud-hub-01 standard worker package and canonical evidence chain",
        "package": {
            "path": str(package_path),
            "manifest_path": str(package_manifest_path),
            "version": package_manifest.get("version") or package_manifest.get("worker_version"),
            "zip_sha256": sha256(package_path) if package_path.exists() else "",
            "source_sha256": sha256(source_path) if source_path.exists() else "",
            "capability_count": len(package_capabilities),
            "task_type_count": len(package_task_types),
            "zip_sha_matches": package_path.exists() and sha256(package_path) == PACKAGE_SHA,
            "source_sha_matches": source_path.exists() and sha256(source_path) == SOURCE_SHA,
        },
        "workers": workers,
        "continuity": {
            "task_id": CONTINUITY_TASK,
            "task_present": bool(find_latest(task_rows, task_id=CONTINUITY_TASK)),
            "result_status": continuity_result.get("status"),
            "evidence_indexed": bool(continuity_evidence),
            "gate_passed": continuity_proof_state.get("continuity_gate_passed"),
            "candidate_id": continuity_proof_state.get("candidate_id"),
            "artifact_sha256": continuity_proof_state.get("strategy_artifact_sha256"),
            "contract_sha256": continuity_proof_state.get("strategy_contract_sha256"),
            "proof": {
                "ohlcv": nested(continuity_proof_state, "components", "ohlcv", default={}),
                "mark": nested(continuity_proof_state, "components", "mark", default={}),
                "funding": nested(continuity_proof_state, "components", "funding", default={}),
            },
        },
        "same_sha_discovery": {
            "task_id": DISCOVERY_TASK,
            "task_present": bool(find_latest(task_rows, task_id=DISCOVERY_TASK)),
            "result_status": discovery_result.get("status"),
            "evidence_indexed": bool(discovery_evidence),
            "artifact_sha256": nested(discovery_payload, "strategy_precheck", "custom_strategy_deploy", "sha256", default=nested(structured_payload, "artifact_sha256", default="")),
            "expected_artifact_sha256": ARTIFACT_SHA,
            "expected_contract_sha256": CONTRACT_SHA,
            "timerange": discovery_payload.get("timerange") if isinstance(discovery_payload, dict) else "",
            "trades": structured.get("total_trades") or nested(structured, "metrics", "total_trades"),
            "net_pnl": structured.get("net_profit") or structured.get("net_pnl") or nested(structured, "metrics", "net_after_fee"),
            "profit_factor": structured.get("profit_factor") or nested(structured, "metrics", "profit_factor"),
            "slippage_stress_net": structured.get("slippage_stress_net") or nested(structured, "metrics", "slippage_stress_net"),
            "structured_absorbed": bool(structured),
            "execution_quality_absorbed": bool(eq),
        },
        "factory_and_report": {
            "candidate_stage": nested(factory, "strategy_family_candidates", "active_candidate", "stage"),
            "current_level": nested(factory, "level_gate", "current_level", default=factory.get("current_level")),
            "verified_positive": nested(factory, "hard_gates", "verified_positive", default=factory.get("verified_positive")),
            "forward_candidate": nested(factory, "hard_gates", "forward_candidate", default=factory.get("forward_candidate")),
            "live_small": factory.get("live_small_readiness"),
            "daily_report_path": str(report_path),
            "daily_report_has_latest_discovery_pass": report_has_semivariance,
            "daily_report_has_proof_match_guard": report_proof_semantics_ok,
        },
        "research_runtime": {
            "gate_candidate_id": nested(candidate_state, "active_candidate", "candidate_id"),
            "gate_candidate_stage": nested(candidate_state, "active_candidate", "stage"),
            "candidate_engine_status": candidate_state.get("status"),
            "frontend_candidate_id": frontend_state.get("active_candidate_id"),
            "frontend_candidate_stage": frontend_state.get("active_candidate_stage"),
            "frontend_status": frontend_state.get("status"),
            "global_trial_count": trial_state.get("source_record_count") or trial_state.get("global_trial_count"),
            "global_unique_experiment_count": trial_state.get("unique_experiment_count") or trial_state.get("global_unique_experiment_count"),
            "multi_asset_hot": multi_asset_state.get("hot_asset") or multi_asset_state.get("hot_lease"),
            "multi_asset_candidate_count": len(multi_asset_state.get("candidates") or []),
        },
        "services": {
            "api": service_state("cloud-hub-api.service"),
            "daemon": service_state("quant-fabric-self-operating-daemon.service"),
            "gateway": service_state("hermes-gateway-cloud-hub.service"),
            "crond": service_state("crond.service"),
            "api_health": api_health(),
        },
        "ledger_integrity": {
            "append_only_guard_version": append_only_snapshot.get("guard_version"),
            "append_only_snapshot_at": append_only_snapshot.get("generated_at"),
            "append_only_ledger_count": len(append_only_snapshot.get("ledgers") or {}),
            "jsonl_integrity_status": jsonl_integrity.get("status"),
            "jsonl_integrity_timestamp": jsonl_integrity.get("timestamp"),
            "jsonl_unquarantined_errors": jsonl_integrity.get("unquarantined_error_count"),
            "jsonl_validated_lines_this_run": jsonl_integrity.get("validated_line_count_this_run"),
        },
        "boundaries": {
            "direct_worker_host_access": False,
            "trading_started": False,
            "forward_dry_run_started": False,
            "live_small_started": False,
        },
    }

    validation["acceptance"] = {
        "package_v112336": str(validation["package"]["version"]).upper() == "V1.1.23.36",
        "package_hashes": validation["package"]["zip_sha_matches"] and validation["package"]["source_sha_matches"],
        "workers_v112336": all(item["worker_version"] == "1.1.23.36" for item in workers.values()),
        "workers_package_aligned": all(item["package_hash"] == PACKAGE_SHA for item in workers.values()),
        "workers_capability_loaded": all(item["has_mark_api_gap_repair"] for item in workers.values()),
        "continuity_passed": validation["continuity"]["gate_passed"] is True,
        "continuity_identity_pinned": (
            validation["continuity"]["artifact_sha256"] == ARTIFACT_SHA
            and validation["continuity"]["contract_sha256"] == CONTRACT_SHA
        ),
        "continuity_components_complete": all(
            nested(validation, "continuity", "proof", name, "passed", default=False) is True
            for name in ("ohlcv", "mark", "funding")
        ),
        "same_sha_rerun_absorbed": bool(structured) and bool(eq),
        "daily_report_visible": validation["factory_and_report"]["daily_report_has_latest_discovery_pass"],
        "services_active": (
            all(validation["services"][key] == "active" for key in ("api", "daemon", "gateway", "crond"))
            and validation["services"]["api_health"]["status"] == 200
        ),
        "ledger_integrity": (
            validation["ledger_integrity"]["append_only_ledger_count"] >= 50
            and validation["ledger_integrity"]["jsonl_integrity_status"] == "pass"
            and validation["ledger_integrity"]["jsonl_unquarantined_errors"] == 0
        ),
        "hard_gates_unchanged": (
            validation["factory_and_report"]["verified_positive"] in (0, None)
            and validation["factory_and_report"]["forward_candidate"] in (0, None)
            and validation["factory_and_report"]["live_small"] in ("NOT_READY", None)
        ),
    }
    validation["acceptance"]["all_pass"] = all(validation["acceptance"].values())
    print(json.dumps(validation, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
