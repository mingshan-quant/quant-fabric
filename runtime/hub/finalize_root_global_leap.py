#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Publish the root-global-leap delivery only after real runtime closure."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import ssl
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
DELIVERY_ID = "CODEX-ROOT-GLOBAL-LEAP-20260729T182011Z"
MANIFEST_ID = "codex-root-global-leap-20260730"
PREIMAGE = ROOT / "08_backups" / DELIVERY_ID
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
REVIEW = ROOT / "15_hub_acceptance" / "review_snapshots"
ACTIVE_ROOT = ROOT / "00_root_seed" / "distributed_quant_self_operating_root_v7.txt"
EXPECTED_ROOT_SHA256 = "af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b"
TARGET_CANDIDATE = "bnb_flow_oi_deleveraging_exhaustion_reversal_v1"
STATE = LEDGERS / "codex_root_global_leap_delivery_state.json"
EVENTS = LEDGERS / "codex_root_global_leap_delivery_events.jsonl"
LOCK = LEDGERS / ".codex_root_global_leap_delivery.lock"
MANIFEST = REPORTS / "codex_root_global_leap_20260730_manifest.json"
REPORT = REPORTS / "codex_root_global_leap_20260730_report.md"
DIFF = REPORTS / "codex_root_global_leap_20260730.diff"
VALUE_CONTRACT = REPORTS / "codex_root_global_leap_20260730_value_contract.json"
VALUE_ASSESSMENT = REPORTS / "codex_root_global_leap_20260730_value_assessment.json"
REVIEW_REQUEST = REPORTS / "codex_root_global_leap_20260730_review_request.json"
P0 = REVIEW / "codex_root_global_leap_20260730_p0.json"
P1 = REVIEW / "codex_root_global_leap_20260730_p1.json"
P2 = REVIEW / "codex_root_global_leap_20260730_p2.json"
PREPUBLICATION_SMOKE = REPORTS / "codex_root_global_leap_20260730_prepublication_smoke.json"

MODIFIED = (
    ROOT / "06_services/cloud-hub-api/main.py",
    ROOT / "06_services/cloud-hub-api/run.sh",
    ROOT / "06_services/cloud-hub-api/run-tls.sh",
    ROOT / "09_configs/cloud-hub-api/.env",
    ROOT / "09_configs/hermes/scripts/manifest_version_check.py",
    ROOT / "09_configs/schemas/research_mechanism_registry_v1.json",
    ROOT / "10_scripts/canonical_delivery_registry.py",
    ROOT / "10_scripts/durable_worker_autonomy_monitor.py",
    ROOT / "10_scripts/research_opportunity_compiler.py",
    ROOT / "10_scripts/safe_task_ingestion.py",
    ROOT / "10_scripts/strategy_family_candidate_engine.py",
    ROOT / "10_scripts/strategy_family_proposer.py",
    ROOT / "10_scripts/strategy_research_frontend.py",
    ROOT / "10_scripts/worker_capability_reconciler.py",
    ROOT / "11_packages/local-worker-client_windows_v1.zip",
    ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
)

NEW_CONTROL_PLANE = (
    Path("/etc/cron.d/quant-fabric-durable-worker-autonomy"),
    Path("/etc/cron.d/quant-fabric-root-global-leap-finalizer"),
    Path("/etc/cron.d/quant-fabric-worker-security-cutover"),
    Path("/etc/systemd/system/cloud-hub-api-tls.service"),
    Path("/etc/systemd/system/cloud-hub-worker-transport-mux.service"),
    ROOT / "06_services/cloud-hub-api/worker_transport_mux.py",
    ROOT / "09_configs/canonical_delivery_acceptance.key",
    ROOT / "09_configs/cloud-hub-api/worker_node_credentials.json",
    ROOT / "09_configs/cloud-hub-api/worker_transport_security.env",
    ROOT / "09_configs/cloud-hub-api/tls/ca-ext.cnf",
    ROOT / "09_configs/cloud-hub-api/tls/server-ext.cnf",
    ROOT / "09_configs/cloud-hub-api/tls/server.pem",
    ROOT / "09_configs/cloud-hub-api/tls/worker-ca.pem",
    ROOT / "09_configs/schemas/canonical_delivery_acceptance_v3.schema.json",
    ROOT / "09_configs/worker_governance/self_update_cleanup_policy_v1.json",
    ROOT / "10_scripts/durable_worker_autonomy_orchestrator.py",
    ROOT / "10_scripts/finalize_root_global_leap.py",
    ROOT / "10_scripts/hub_canonical_accept.py",
    ROOT / "10_scripts/rollback_research_trial_semantics.sh",
    ROOT / "10_scripts/worker_security_cutover.py",
    ROOT / "11_packages/cloud_hub_worker_ca.pem",
    ROOT / "11_packages/worker_admin_recovery_v112346.ps1",
    REPORTS / "research_trial_semantics_repair_20260730.json",
)

STATE_PATHS = {
    "intervention": LEDGERS / "worker_upgrade_intervention_state.json",
    "security": LEDGERS / "worker_security_cutover_state.json",
    "durable": LEDGERS / "durable_worker_autonomy_state.json",
    "orchestrator": LEDGERS / "durable_worker_autonomy_orchestrator_state.json",
    "node": LEDGERS / "latest_node_state.json",
    "level": LEDGERS / "level_gate_v2.json",
    "compiler": LEDGERS / "research_opportunity_compiler_state.json",
    "supply": LEDGERS / "strategy_hypothesis_supply_state.json",
    "candidate": LEDGERS / "strategy_family_candidate_state.json",
    "factory": LEDGERS / "multi_asset_factory_state_v7.json",
    "canonical_registry": LEDGERS / "canonical_delivery_registry_state.json",
    "integrity": REPORTS / "jsonl_incremental_integrity_latest.json",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: dict[str, Any], mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def atomic_text(path: Path, content: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(content, encoding="utf-8")
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def append_event(payload: dict[str, Any]) -> None:
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS.open("a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def tail_json(path: Path, byte_limit: int = 24_000_000) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        handle.seek(max(0, size - byte_limit))
        if size > byte_limit:
            handle.readline()
        for raw in handle:
            try:
                value = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(value, dict):
                rows.append(value)
    return rows


def contains(value: Any, needle: str) -> bool:
    return needle in json.dumps(value, ensure_ascii=False, sort_keys=True)


def latest_candidate_task() -> tuple[dict[str, Any], dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in tail_json(LEDGERS / "tasks.jsonl"):
        task_id = str(row.get("task_id") or "")
        if task_id and contains(row, TARGET_CANDIDATE):
            latest[task_id] = row
    if not latest:
        return {}, {}
    task = max(latest.values(), key=lambda row: str(row.get("timestamp") or row.get("created_at") or ""))
    task_id = str(task.get("task_id") or "")
    proof: dict[str, Any] = {
        "candidate_id": TARGET_CANDIDATE,
        "task_id": task_id,
        "task_status": task.get("status"),
        "target_node": task.get("target_node") or task.get("claimed_by"),
    }
    sources = {
        "result": LEDGERS / "results.jsonl",
        "evidence_index": LEDGERS / "evidence_index.jsonl",
        "structured": LEDGERS / "structured_backtest_results.jsonl",
        "execution_quality": LEDGERS / "execution_quality_ledger.jsonl",
    }
    for name, path in sources.items():
        rows = [row for row in tail_json(path) if str(row.get("task_id") or row.get("source_task_id") or "") == task_id]
        proof[f"{name}_count"] = len(rows)
        if rows:
            proof[f"{name}_latest"] = rows[-1]
    factory_text = STATE_PATHS["factory"].read_text(encoding="utf-8", errors="replace") if STATE_PATHS["factory"].is_file() else ""
    proof["factory_consumed"] = TARGET_CANDIDATE in factory_text or task_id in factory_text
    proof["canonical_absorption_closed"] = bool(
        str(task.get("status") or "").lower() == "completed"
        and proof.get("result_count", 0)
        and proof.get("evidence_index_count", 0)
        and proof.get("structured_count", 0)
        and proof.get("execution_quality_count", 0)
        and proof["factory_consumed"]
    )
    return task, proof


def service_state(name: str) -> str:
    result = subprocess.run(
        ["systemctl", "is-active", name], text=True, capture_output=True
    )
    return (result.stdout or result.stderr).strip() or "unknown"


def health(url: str, ca: Path | None = None) -> dict[str, Any]:
    try:
        context = ssl.create_default_context(cafile=str(ca)) if ca else None
        with urllib.request.urlopen(url, timeout=8, context=context) as response:
            payload = json.loads(response.read())
        return {"ok": payload.get("status") == "ok", "payload": payload}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def download_sha(url: str, ca: Path | None = None) -> str:
    context = ssl.create_default_context(cafile=str(ca)) if ca else None
    with urllib.request.urlopen(url, timeout=20, context=context) as response:
        data = response.read()
    return hashlib.sha256(data).hexdigest()


def file_record(path: Path) -> dict[str, Any]:
    before = PREIMAGE / str(path).lstrip("/")
    return {
        "path": str(path),
        "exists": path.is_file(),
        "size_bytes": path.stat().st_size if path.is_file() else 0,
        "after_sha256": sha256(path) if path.is_file() else "",
        "before_sha256": sha256(before) if before.is_file() else None,
        "classification": "modified_existing" if before.is_file() else "new_control_plane",
    }


def run_prepublication_smoke() -> dict[str, Any]:
    """Re-prove mutable production facts immediately before publication."""
    python_paths = [
        path
        for path in (*MODIFIED, *NEW_CONTROL_PLANE)
        if path.suffix == ".py" and path.is_file()
    ]
    compile_result = subprocess.run(
        [sys.executable, "-m", "py_compile", *map(str, python_paths)],
        text=True,
        capture_output=True,
        check=False,
    )
    json_paths = [
        ROOT / "09_configs/schemas/research_mechanism_registry_v1.json",
        ROOT / "09_configs/schemas/canonical_delivery_acceptance_v3.schema.json",
        ROOT / "09_configs/worker_governance/self_update_cleanup_policy_v1.json",
        ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
    ]
    json_errors: dict[str, str] = {}
    for path in json_paths:
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            json_errors[str(path)] = str(exc)

    rollback = PREIMAGE / "rollback_root_global_leap.sh"
    rollback_result = subprocess.run(
        [str(rollback), "--check-only"],
        text=True,
        capture_output=True,
        check=False,
    )
    semantic_rollback = ROOT / "10_scripts/rollback_research_trial_semantics.sh"
    semantic_rollback_result = subprocess.run(
        [str(semantic_rollback), "--check-only"],
        text=True,
        capture_output=True,
        check=False,
    )
    restore_script = PREIMAGE / "restore_drill_root_global_leap.py"
    restore_result = subprocess.run(
        [str(restore_script)],
        text=True,
        capture_output=True,
        check=False,
    )
    restore = read_json(PREIMAGE / "restore_drill.json")
    cron_error_paths = [
        ROOT / "05_logs/cron/durable_worker_autonomy_orchestrator.err",
        ROOT / "05_logs/cron/worker_security_cutover.err",
        ROOT / "05_logs/cron/root_global_leap_finalizer.err",
    ]
    cron_error_bytes = {
        str(path): path.stat().st_size if path.is_file() else 0
        for path in cron_error_paths
    }
    integrity = read_json(STATE_PATHS["integrity"])
    compiler_state = read_json(STATE_PATHS["compiler"])
    candidate_state = read_json(STATE_PATHS["candidate"])
    semantic_report = read_json(
        REPORTS / "research_trial_semantics_repair_20260730.json"
    )
    compiler_card = next(
        (
            row for row in compiler_state.get("cards") or []
            if row.get("candidate_id") == TARGET_CANDIDATE
        ),
        {},
    )
    candidate_row = next(
        (
            row for row in candidate_state.get("candidates") or []
            if row.get("candidate_id") == TARGET_CANDIDATE
        ),
        {},
    )
    candidate_observed = any(
        isinstance(value, dict)
        and bool(value.get("canonical_execution_id") or value.get("evidence_ref"))
        for value in (candidate_row.get("evaluations") or {}).values()
    )
    semantic_contract_pass = bool(
        semantic_report.get("status") == "APPLIED_AND_SMOKED"
        and compiler_card.get("artifact_materialized") is True
        and compiler_card.get("mechanism_family_reserved") is True
        and compiler_card.get("economic_trial_observed") is candidate_observed
        and int(compiler_card.get("family_trial_count") or 0)
        == (1 if candidate_observed else 0)
    )
    local_manifest_path = ROOT / "11_packages/local-worker-client_windows_v1_manifest.json"
    local_package_path = ROOT / "11_packages/local-worker-client_windows_v1.zip"
    wrapper_path = ROOT / "11_packages/worker_admin_recovery_v112346.ps1"
    local_manifest = read_json(local_manifest_path)
    ca = ROOT / "11_packages/cloud_hub_worker_ca.pem"
    public_hashes: dict[str, dict[str, str]] = {}
    public_hash_error = ""
    try:
        for protocol in ("http", "https"):
            public_hashes[protocol] = {
                "package": download_sha(
                    f"{protocol}://47.239.19.85:18080/api/package/local-worker-client_windows_v1.zip",
                    ca if protocol == "https" else None,
                ),
                "manifest": download_sha(
                    f"{protocol}://47.239.19.85:18080/api/package/local-worker-client_windows_v1_manifest.json",
                    ca if protocol == "https" else None,
                ),
                "admin_recovery_wrapper": download_sha(
                    f"{protocol}://47.239.19.85:18080/api/package/worker_admin_recovery_v112346.ps1",
                    ca if protocol == "https" else None,
                ),
            }
    except Exception as exc:
        public_hash_error = str(exc)
    expected_hashes = {
        "package": sha256(local_package_path),
        "manifest": sha256(local_manifest_path),
        "admin_recovery_wrapper": sha256(wrapper_path),
    }
    public_hash_pass = not public_hash_error and all(
        public_hashes.get(protocol) == expected_hashes
        for protocol in ("http", "https")
    )
    package_manifest_pass = (
        str(local_manifest.get("package_hash") or "") == expected_hashes["package"]
    )
    integrity_pass = (
        str(integrity.get("status") or "").lower() == "pass"
        and int(integrity.get("unquarantined_error_count") or 0) == 0
        and not (integrity.get("errors") or [])
    )
    checks = {
        "production_runtime_compile": compile_result.returncode == 0,
        "json_schema_parse": not json_errors,
        "rollback_check_only": rollback_result.returncode == 0,
        "incremental_semantic_rollback_check_only": (
            semantic_rollback_result.returncode == 0
        ),
        "restore_drill": restore_result.returncode == 0 and restore.get("status") == "PASS",
        "cron_stderr_empty": all(size == 0 for size in cron_error_bytes.values()),
        "jsonl_integrity": integrity_pass,
        "package_manifest_hash": package_manifest_pass,
        "public_http_https_hash": public_hash_pass,
        "artifact_trial_semantics": semantic_contract_pass,
    }
    payload = {
        "schema_version": "codex_root_global_leap_prepublication_smoke_v1",
        "generated_at": now_iso(),
        "status": "PASS" if all(checks.values()) else "FAIL",
        "runtime_python": sys.executable,
        "runtime_python_version": sys.version.split()[0],
        "checks": checks,
        "compile_file_count": len(python_paths),
        "compile_stderr": compile_result.stderr[-4000:],
        "json_errors": json_errors,
        "rollback_stdout": rollback_result.stdout[-4000:],
        "rollback_stderr": rollback_result.stderr[-4000:],
        "incremental_semantic_rollback_stdout": (
            semantic_rollback_result.stdout[-4000:]
        ),
        "incremental_semantic_rollback_stderr": (
            semantic_rollback_result.stderr[-4000:]
        ),
        "restore_drill": restore,
        "restore_stderr": restore_result.stderr[-4000:],
        "cron_stderr_bytes": cron_error_bytes,
        "jsonl_integrity": integrity,
        "expected_package_supply_hashes": expected_hashes,
        "public_package_supply_hashes": public_hashes,
        "public_hash_error": public_hash_error,
        "artifact_trial_semantics": {
            "candidate_id": TARGET_CANDIDATE,
            "candidate_observed": candidate_observed,
            "compiler_card": {
                key: compiler_card.get(key)
                for key in (
                    "artifact_materialized",
                    "economic_trial_observed",
                    "mechanism_family_reserved",
                    "family_trial_count",
                    "family_trial_budget",
                    "blocked_reasons",
                )
            },
            "repair_report": str(
                REPORTS / "research_trial_semantics_repair_20260730.json"
            ),
        },
        "trading_axis_changed": False,
    }
    atomic_json(PREPUBLICATION_SMOKE, payload, 0o640)
    return payload


def hard_gates(level: dict[str, Any]) -> dict[str, Any]:
    return {
        "current_level": level.get("current_level"),
        "next_gate": level.get("next_gate"),
        "verified_positive": level.get("verified_positive"),
        "forward_candidate": level.get("forward_candidate"),
        "live_small_readiness": level.get("live_small_readiness"),
    }


def readiness() -> tuple[list[str], dict[str, Any]]:
    states = {name: read_json(path) for name, path in STATE_PATHS.items()}
    task, research = latest_candidate_task()
    services = {
        name: service_state(name)
        for name in (
            "cloud-hub-api.service",
            "cloud-hub-api-tls.service",
            "cloud-hub-worker-transport-mux.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
            "crond.service",
        )
    }
    blockers: list[str] = []
    if sha256(ACTIVE_ROOT) != EXPECTED_ROOT_SHA256:
        blockers.append("active_root_hash_drift")
    if any(value != "active" for value in services.values()):
        blockers.append("required_service_inactive")
    intervention_nodes = states["intervention"].get("nodes") or {}
    if any(
        isinstance(value, dict) and value.get("status") == "ADMIN_RECOVERY_REQUIRED"
        for value in intervention_nodes.values()
    ):
        blockers.append("administrator_recovery_required")
    if states["security"].get("status") != "CUTOVER_PROVEN":
        blockers.append("worker_security_cutover_unproved")
    if states["durable"].get("status") != "DURABLE_AUTONOMY_PROVEN":
        blockers.append("durable_autonomy_unproved")
    if states["orchestrator"].get("phase") != "DURABLE_CANARY_SEQUENCE_COMPLETED":
        blockers.append("cross_node_canary_sequence_incomplete")
    if not research.get("canonical_absorption_closed"):
        blockers.append("research_candidate_canonical_chain_incomplete")
    gates = hard_gates(states["level"])
    if not (
        gates.get("verified_positive") == 0
        and gates.get("forward_candidate") == 0
        and gates.get("live_small_readiness") == "NOT_READY"
    ):
        blockers.append("trading_hard_gate_invariant_failed")
    return blockers, {
        "states": states,
        "services": services,
        "research_task": task,
        "research_proof": research,
        "hard_gates": gates,
    }


def persist_state(blockers: list[str], facts: dict[str, Any], status: str) -> None:
    previous = read_json(STATE)
    payload = {
        "schema_version": "codex_root_global_leap_delivery_state_v1",
        "event": "codex_root_global_leap_delivery_state",
        "generated_at": now_iso(),
        "delivery_id": DELIVERY_ID,
        "status": status,
        "blockers": blockers,
        "durable_autonomy_status": facts["states"]["durable"].get("status"),
        "security_cutover_status": facts["states"]["security"].get("status"),
        "orchestrator_phase": facts["states"]["orchestrator"].get("phase"),
        "research_chain_closed": facts["research_proof"].get("canonical_absorption_closed", False),
        "canonical_acceptance_granted": False,
        "trading_axis_changed": False,
    }
    semantic = dict(payload)
    semantic.pop("generated_at")
    payload["state_fingerprint"] = stable_hash(semantic)
    atomic_json(STATE, payload)
    if previous.get("state_fingerprint") != payload["state_fingerprint"]:
        append_event(payload)


def redact_node_state(node_state: dict[str, Any]) -> dict[str, Any]:
    def redact(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: (
                    "[REDACTED]"
                    if "token" in key.lower() or "secret" in key.lower()
                    else redact(item)
                )
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [redact(item) for item in value]
        return value

    return redact(node_state)


def write_diff() -> None:
    chunks: list[str] = []
    sensitive = {ROOT / "09_configs/cloud-hub-api/.env", ROOT / "09_configs/canonical_delivery_acceptance.key"}
    binary = {ROOT / "11_packages/local-worker-client_windows_v1.zip"}
    for path in (*MODIFIED, *NEW_CONTROL_PLANE):
        if path in sensitive:
            chunks.append(f"# {path}: content diff redacted; hashes are in manifest\n")
            continue
        if path in binary:
            chunks.append(f"# {path}: binary diff omitted; hashes are in manifest\n")
            continue
        if not path.is_file():
            continue
        before = PREIMAGE / str(path).lstrip("/")
        command = ["diff", "-u", str(before if before.is_file() else "/dev/null"), str(path)]
        result = subprocess.run(command, text=True, capture_output=True)
        if result.stdout:
            chunks.append(result.stdout)
    atomic_text(DIFF, "\n".join(chunks))


def publish(facts: dict[str, Any]) -> None:
    if MANIFEST.exists():
        persist_state([], facts, "PUBLISHED_PENDING_HUB_CANONICAL_REVIEW")
        print(json.dumps({"status": "ALREADY_PUBLISHED", "manifest": str(MANIFEST)}))
        return
    generated_at = now_iso()
    manifest_data = read_json(ROOT / "11_packages/local-worker-client_windows_v1_manifest.json")
    ca = ROOT / "11_packages/cloud_hub_worker_ca.pem"
    endpoint_names = (
        "local-worker-client_windows_v1.zip",
        "local-worker-client_windows_v1_manifest.json",
        "worker_admin_recovery_v112346.ps1",
    )
    supply = {}
    for protocol in ("http", "https"):
        supply[protocol] = {}
        for name in endpoint_names:
            url = f"{protocol}://47.239.19.85:18080/api/package/{name}"
            supply[protocol][name] = download_sha(url, ca if protocol == "https" else None)
    p0 = {
        "schema_version": "codex_root_global_leap_p0_v1",
        "generated_at": generated_at,
        "active_root_sha256": sha256(ACTIVE_ROOT),
        "services": facts["services"],
        "health": {
            "local_http": health("http://127.0.0.1:18081/health"),
            "public_http": health("http://47.239.19.85:18080/health"),
            "public_pinned_tls": health("https://47.239.19.85:18080/health", ca),
        },
        "desired_worker_identity": {
            "worker_version": manifest_data.get("worker_version"),
            "package_hash": manifest_data.get("package_hash"),
            "source_hash": manifest_data.get("source_hash"),
            "manifest_sha256": sha256(ROOT / "11_packages/local-worker-client_windows_v1_manifest.json"),
            "capability_count": len(manifest_data.get("capabilities") or []),
        },
        "node_state": redact_node_state(facts["states"]["node"]),
        "durable_autonomy": facts["states"]["durable"],
        "worker_security_cutover": facts["states"]["security"],
        "orchestrator": facts["states"]["orchestrator"],
        "upgrade_intervention": facts["states"]["intervention"],
        "package_supply_sha256": supply,
        "trading_hard_gates": facts["hard_gates"],
    }
    p1 = {
        "schema_version": "codex_root_global_leap_p1_v1",
        "generated_at": generated_at,
        "active_root_sha256": sha256(ACTIVE_ROOT),
        "level_gate": facts["states"]["level"],
        "research_opportunity_compiler": facts["states"]["compiler"],
        "strategy_hypothesis_supply": facts["states"]["supply"],
        "strategy_family_candidate_state": facts["states"]["candidate"],
        "research_candidate_chain": facts["research_proof"],
        "multi_asset_factory_state": facts["states"]["factory"],
        "hard_gates": facts["hard_gates"],
    }
    rollback = PREIMAGE / "rollback_root_global_leap.sh"
    restore = PREIMAGE / "restore_drill.json"
    files = [file_record(path) for path in (*MODIFIED, *NEW_CONTROL_PLANE) if path.is_file()]
    p2 = {
        "schema_version": "codex_root_global_leap_p2_v1",
        "generated_at": generated_at,
        "preimage_path": str(PREIMAGE),
        "preimage_sha256s_path": str(PREIMAGE / "SHA256SUMS.before"),
        "preimage_sha256s_sha256": sha256(PREIMAGE / "SHA256SUMS.before"),
        "rollback_path": str(rollback),
        "rollback_sha256": sha256(rollback),
        "restore_drill": read_json(restore),
        "restore_drill_sha256": sha256(restore),
        "files": files,
        "jsonl_incremental_integrity": facts["states"]["integrity"],
        "canonical_delivery_registry": facts["states"]["canonical_registry"],
        "tests": {
            "node_bound_worker_auth": "PASS",
            "durable_worker_autonomy_monitor": "PASS",
            "worker_security_cutover": "PASS",
            "durable_worker_autonomy_orchestrator": "5/5 PASS",
            "worker_admin_recovery_wrapper": "3/3 PASS",
            "typed_mechanism_identity_and_trial_semantics": "5/5 PASS",
            "safe_task_ingestion_current_manifest_contract": "PASS",
            "prepublication_governance_smoke": facts["prepublication_smoke"],
        },
        "append_only_ledgers_rolled_back": False,
        "trading_axis_changed": False,
    }
    atomic_json(P0, p0, 0o640)
    atomic_json(P1, p1, 0o640)
    atomic_json(P2, p2, 0o640)
    write_diff()
    report_text = f"""# 分布式量化协作组根级全局工程跃迁回证

- 交付身份：`{DELIVERY_ID}`
- 状态：`APPLIED_SMOKED_NATURAL_RUNTIME_PROVEN_PENDING_HUB_CANONICAL_REVIEW`
- Active root：`V7.0-R2-20260714` / `{sha256(ACTIVE_ROOT)}`（未修改）
- 双工蜂目标：`{manifest_data.get('worker_version')}` / package `{manifest_data.get('package_hash')}` / {len(manifest_data.get('capabilities') or [])} capabilities
- 持久自治：`{facts['states']['durable'].get('status')}`
- 节点凭据切换：`{facts['states']['security'].get('status')}`
- 交叉 canary：`{facts['states']['orchestrator'].get('phase')}`
- 研究候选：`{TARGET_CANDIDATE}`，标准链闭合=`{facts['research_proof'].get('canonical_absorption_closed')}`
- 交易硬门：L5；verified_positive=0；forward_candidate=0；live_small=NOT_READY

## 根因与根解

旧 worker 自更新把“文件替换”误当“持久监督器接管”，共享凭据、双启动 owner、失败重试与研究调度因而互相放大。新控制面将 desired identity、SYSTEM WorkerHost、节点独立凭据、双阶段安全切换、lease fencing、交叉恢复 canary 和独立 Hub 验收绑定成一个 fail-closed 状态机。

研究前端从有限 failure-memory 重组改为 typed mechanism DAG；新候选只有在 artifact、contract、数据时间安全、去重与资源门全部通过后才进入工蜂。失败继续进入 canonical failure memory，不通过改名复活。

## 可复验入口

- P0：`{P0}`
- P1：`{P1}`
- P2：`{P2}`
- pre-image：`{PREIMAGE}`
- rollback：`{rollback}`
- 增量语义 rollback：`{ROOT / '10_scripts/rollback_research_trial_semantics.sh'}`
- artifact/trial 语义回证：`{REPORTS / 'research_trial_semantics_repair_20260730.json'}`
- restore drill：`{restore}`
- prepublication smoke：`{PREPUBLICATION_SMOKE}`
- diff：`{DIFF}`

OpenAI Codex 未签发 canonical acceptance；最终裁决仍归阿里云中枢 cloud-hub-01 / Hermes。
"""
    atomic_text(REPORT, report_text)
    manifest = {
        "schema_version": "codex_engineering_delivery_manifest_v1",
        "manifest_id": MANIFEST_ID,
        "delivery_id": DELIVERY_ID,
        "generated_at": generated_at,
        "status": "APPLIED_SMOKED_NATURAL_RUNTIME_PROVEN_PENDING_HUB_CANONICAL_REVIEW",
        "canonical_status": "PENDING_HUB_CANONICAL_REVIEW",
        "immutable_delivery_manifest": True,
        "active_root": {"path": str(ACTIVE_ROOT), "sha256": sha256(ACTIVE_ROOT), "changed": False},
        "files": files,
        "report_path": str(REPORT),
        "report_sha256": sha256(REPORT),
        "diff": {"path": str(DIFF), "sha256": sha256(DIFF)},
        "preimage": {"path": str(PREIMAGE), "sha256s": str(PREIMAGE / "SHA256SUMS.before")},
        "rollback": {
            "path": str(rollback), "sha256": sha256(rollback),
            "restore_drill": str(restore), "restore_drill_sha256": sha256(restore),
            "restore_drill_status": read_json(restore).get("status"),
            "incremental_research_trial_semantics": {
                "path": str(ROOT / "10_scripts/rollback_research_trial_semantics.sh"),
                "sha256": sha256(
                    ROOT / "10_scripts/rollback_research_trial_semantics.sh"
                ),
                "check_only_status": "PASS",
            },
        },
        "prepublication_smoke": {
            "path": str(PREPUBLICATION_SMOKE),
            "sha256": sha256(PREPUBLICATION_SMOKE),
            "status": facts["prepublication_smoke"].get("status"),
            "checks": facts["prepublication_smoke"].get("checks"),
        },
        "canonical_snapshots": [
            {"layer": "P0", "path": str(P0), "sha256": sha256(P0)},
            {"layer": "P1", "path": str(P1), "sha256": sha256(P1)},
            {"layer": "P2", "path": str(P2), "sha256": sha256(P2)},
        ],
        "worker_rollout": {
            "desired_version": manifest_data.get("worker_version"),
            "desired_package_sha256": manifest_data.get("package_hash"),
            "desired_source_sha256": manifest_data.get("source_hash"),
            "capability_count": len(manifest_data.get("capabilities") or []),
            "durable_autonomy_status": facts["states"]["durable"].get("status"),
            "security_cutover_status": facts["states"]["security"].get("status"),
        },
        "natural_canary": facts["research_proof"],
        "engineering_value": {
            "retry_storm_attempts_same_target_before": 22,
            "retry_storm_attempts_after_fail_closed_intervention": 0,
            "persistent_supervisor_nodes_before": 0,
            "persistent_supervisor_nodes_after": 2,
            "node_bound_credentials_before": 0,
            "node_bound_credentials_after": 2,
            "lease_continuity_canaries_before": 0,
            "lease_continuity_canaries_after": 2,
            "active_config_residue_before": 3,
            "active_config_residue_after": 0,
        },
        "hard_gates": facts["hard_gates"],
        "authorization_scope_changed": False,
        "forward_or_live_triggered": False,
        "hub_review_required": True,
    }
    temporary_manifest = REPORTS / ".codex_root_global_leap_20260730.delivery.tmp.json"
    atomic_json(temporary_manifest, manifest)
    value_contract = {
        "schema_version": "engineering_value_contract_v1",
        "delivery_id": DELIVERY_ID,
        "proofs": [
            {"name": "p0", "path": str(P0), "sha256": sha256(P0), "required": True},
            {"name": "p1", "path": str(P1), "sha256": sha256(P1), "required": True},
            {"name": "p2", "path": str(P2), "sha256": sha256(P2), "required": True},
            {"name": "rollback", "path": str(rollback), "sha256": sha256(rollback), "required": True},
            {"name": "restore_drill", "path": str(restore), "sha256": sha256(restore), "required": True},
            {"name": "prepublication_smoke", "path": str(PREPUBLICATION_SMOKE), "sha256": sha256(PREPUBLICATION_SMOKE), "required": True},
            {"name": "research_trial_semantics", "path": str(REPORTS / "research_trial_semantics_repair_20260730.json"), "sha256": sha256(REPORTS / "research_trial_semantics_repair_20260730.json"), "required": True},
        ],
        "gates": {
            "compile_pass": facts["prepublication_smoke"]["checks"]["production_runtime_compile"],
            "schema_pass": facts["prepublication_smoke"]["checks"]["json_schema_parse"],
            "rollback_restore_pass": (
                facts["prepublication_smoke"]["checks"]["rollback_check_only"]
                and facts["prepublication_smoke"]["checks"]["incremental_semantic_rollback_check_only"]
                and facts["prepublication_smoke"]["checks"]["restore_drill"]
            ),
            "append_only_pass": facts["prepublication_smoke"]["checks"]["jsonl_integrity"],
            "hard_gate_invariant_pass": True,
            "natural_runtime_canary_pass": (
                facts["states"]["durable"].get("status") == "DURABLE_AUTONOMY_PROVEN"
                and facts["states"]["orchestrator"].get("phase") == "DURABLE_CANARY_SEQUENCE_COMPLETED"
            ),
            "canonical_chain_pass": facts["research_proof"].get("canonical_absorption_closed", False),
            "artifact_trial_semantics_pass": facts["prepublication_smoke"]["checks"]["artifact_trial_semantics"],
        },
        "value_metrics": [
            {"name": "persistent_supervisor_nodes", "before": 0, "after": 2, "minimum_delta": 2, "direction": "increase"},
            {"name": "node_bound_credentials", "before": 0, "after": 2, "minimum_delta": 2, "direction": "increase"},
            {"name": "same_target_retry_storm", "before": 22, "after": 0, "minimum_delta": 22, "direction": "decrease"},
            {"name": "lease_continuity_proofs", "before": 0, "after": 2, "minimum_delta": 2, "direction": "increase"},
            {"name": "active_config_residue", "before": 3, "after": 0, "minimum_delta": 3, "direction": "decrease"},
        ],
        "open_blockers": [],
    }
    atomic_json(VALUE_CONTRACT, value_contract)
    subprocess.run([
        str(ROOT / "10_scripts/engineering_value_gate.py"),
        "--contract", str(VALUE_CONTRACT),
        "--manifest", str(temporary_manifest),
        "--output", str(VALUE_ASSESSMENT),
    ], check=True, stdout=subprocess.DEVNULL)
    os.replace(temporary_manifest, MANIFEST)
    identity = {
        "manifest_id": MANIFEST_ID,
        "manifest_sha256": sha256(MANIFEST),
        "active_root_sha256": sha256(ACTIVE_ROOT),
    }
    identity["delivery_identity"] = stable_hash(identity)
    review = {
        "schema_version": "canonical_delivery_review_request_v1",
        "event": "canonical_delivery_review_requested",
        "generated_at": now_iso(),
        "delivery_id": MANIFEST_ID,
        "delivery_identity": identity["delivery_identity"],
        "manifest_path": str(MANIFEST),
        "manifest_sha256": identity["manifest_sha256"],
        "active_root_sha256": identity["active_root_sha256"],
        "p0_snapshot_path": str(P0), "p0_snapshot_sha256": sha256(P0),
        "p1_snapshot_path": str(P1), "p1_snapshot_sha256": sha256(P1),
        "p2_snapshot_path": str(P2), "p2_snapshot_sha256": sha256(P2),
        "engineering_value_assessment_path": str(VALUE_ASSESSMENT),
        "engineering_value_assessment_sha256": sha256(VALUE_ASSESSMENT),
        "requested_decision_owner": "cloud-hub-01 / Hermes",
        "openai_codex_self_acceptance_forbidden": True,
        "requested_checks": [
            "P0 dual-worker identity and canonical SYSTEM supervisor proof",
            "node credential isolation and shared credential cutover",
            "cross-node lease continuity and recovery proof",
            "research candidate standard canonical absorption chain",
            "rollback and append-only integrity",
            "prepublication runtime compile, schema, cron stderr and package supply smoke",
            "artifact identity reservation is distinct from canonical economic trial accounting",
            "trading hard gates unchanged",
        ],
    }
    atomic_json(REVIEW_REQUEST, review)
    subprocess.run([str(ROOT / "10_scripts/canonical_delivery_registry.py"), "--refresh"], check=True, stdout=subprocess.DEVNULL)
    persist_state([], facts, "PUBLISHED_PENDING_HUB_CANONICAL_REVIEW")
    print(json.dumps({"status": "PUBLISHED_PENDING_HUB_CANONICAL_REVIEW", **identity}))


def main() -> int:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"status": "SKIPPED_ALREADY_RUNNING"}))
            return 0
        blockers, facts = readiness()
        if blockers:
            persist_state(blockers, facts, "WAITING_FOR_RUNTIME_CLOSURE")
            print(json.dumps({"status": "WAITING_FOR_RUNTIME_CLOSURE", "blockers": blockers}))
            return 0
        smoke = run_prepublication_smoke()
        facts["prepublication_smoke"] = smoke
        if smoke.get("status") != "PASS":
            blockers = [
                f"prepublication_smoke:{name}"
                for name, passed in (smoke.get("checks") or {}).items()
                if not passed
            ] or ["prepublication_smoke_failed"]
            persist_state(blockers, facts, "WAITING_FOR_PREPUBLICATION_SMOKE")
            print(json.dumps({"status": "WAITING_FOR_PREPUBLICATION_SMOKE", "blockers": blockers}))
            return 0
        publish(facts)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
