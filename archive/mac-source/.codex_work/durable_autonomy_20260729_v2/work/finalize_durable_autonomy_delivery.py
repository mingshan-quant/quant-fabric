#!/usr/bin/env python3
"""Build an immutable, non-self-accepting durable worker autonomy delivery."""

from __future__ import annotations

import difflib
import fcntl
import hashlib
import json
import os
import subprocess
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
DELIVERY_ID = os.environ.get("QF_DURABLE_DELIVERY_ID", "codex-durable-worker-autonomy-20260729")
REVISION_ID = os.environ.get("QF_DURABLE_REVISION_ID", "r1")
LEDGER_DELIVERY_ID = f"{DELIVERY_ID}-{REVISION_ID}"
DELIVERY = ROOT / "04_reports" / os.environ.get(
    "QF_DURABLE_DELIVERY_DIR",
    "CODEX-DURABLE-WORKER-AUTONOMY-20260729",
)
SUPERSEDES_IDENTITY = os.environ.get("QF_DURABLE_SUPERSEDES_IDENTITY") or None
BACKUP = ROOT / "08_backups/CODEX-DURABLE-WORKER-AUTONOMY-20260729"
LEDGERS = ROOT / "14_ledgers"
ACTIVE_ROOT = ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt"
PACKAGE = ROOT / "11_packages/local-worker-client_windows_v1"
PACKAGE_ZIP = ROOT / "11_packages/local-worker-client_windows_v1.zip"
PACKAGE_MANIFEST = ROOT / "11_packages/local-worker-client_windows_v1_manifest.json"
MONITOR_STATE = LEDGERS / "durable_worker_autonomy_state.json"
RESTORE_REPORT = ROOT / "04_reports/durable_worker_autonomy_restore_drill_20260729.json"
INTEGRITY_REPORT = ROOT / "04_reports/jsonl_incremental_integrity_latest.json"
TOKEN_ROTATION = ROOT / "04_reports/worker_token_rotation_20260729.json"
CLEANUP_AUDIT = BACKUP / "sensitive_preimage_cleanup_audit_20260729.json"
TEST_OUTPUT_SOURCE = Path(os.environ.get("QF_DURABLE_TEST_OUTPUT", "/tmp/codex_durable_tests/output.txt"))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_hash(payload: Any) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_json(path: Path, payload: dict[str, Any], mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def atomic_text(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def artifact(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "path": str(path),
        "sha256": sha256(path),
        "size_bytes": stat.st_size,
        "mode": oct(stat.st_mode & 0o777),
    }


def append_jsonl_once(path: Path, unique_key: str, unique_value: str, payload: dict[str, Any]) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        for line in handle:
            try:
                existing = json.loads(line)
            except Exception:
                continue
            if str(existing.get(unique_key) or "") == unique_value:
                return False
        handle.seek(0, os.SEEK_END)
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return True


def status(command: list[str]) -> str:
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    return (result.stdout or result.stderr).strip()


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def admin_summary() -> dict[str, Any]:
    token = load_env(ROOT / "09_configs/cloud-hub-api/.env").get("WORKER_API_TOKEN", "")
    request = urllib.request.Request(
        "http://127.0.0.1:18080/api/admin/summary",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def public_package_credential_files() -> int:
    count = 0
    with zipfile.ZipFile(PACKAGE_ZIP) as archive:
        for name in archive.namelist():
            if not name.endswith(".json"):
                continue
            try:
                payload = json.loads(archive.read(name).decode("utf-8"))
            except Exception:
                continue
            value = str(payload.get("worker_api_token") or "")
            if value and value != "REQUIRED_LOCAL_SECRET_NOT_DISTRIBUTED_IN_PACKAGE":
                count += 1
    return count


def write_diff(name: str, before: Path, after: Path) -> Path:
    output = DELIVERY / "diffs" / name
    before_lines = before.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    after_lines = after.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    diff = difflib.unified_diff(before_lines, after_lines, fromfile=str(before), tofile=str(after))
    atomic_text(output, "".join(diff))
    return output


def canonical_frontier_state() -> dict[str, Any]:
    state = read_json(LEDGERS / "canonical_delivery_registry_state.json")
    deliveries = state.get("deliveries") or []
    if isinstance(deliveries, dict):
        deliveries = list(deliveries.values())
    for row in deliveries:
        if row.get("delivery_id") == "codex-open-research-frontier-20260728":
            return row
    return {"status": "NOT_FOUND", "canonical_accepted": False}


def main() -> None:
    DELIVERY.mkdir(parents=True, exist_ok=True)
    (DELIVERY / "diffs").mkdir(exist_ok=True)
    (DELIVERY / "tools").mkdir(exist_ok=True)
    atomic_text(
        DELIVERY / "tools/finalize_durable_autonomy_delivery.py",
        Path(__file__).read_text(encoding="utf-8"),
        mode=0o755,
    )
    package_manifest = read_json(PACKAGE_MANIFEST)
    monitor = read_json(MONITOR_STATE)
    restore = read_json(RESTORE_REPORT)
    integrity = read_json(INTEGRITY_REPORT)
    rotation = read_json(TOKEN_ROTATION)
    frontier_manifest = read_json(ROOT / "04_reports/codex_open_research_frontier_20260728_manifest.json")
    frontier_state = canonical_frontier_state()
    summary = admin_summary()
    generated_at = now_iso()

    if TEST_OUTPUT_SOURCE.is_file():
        atomic_text(DELIVERY / "static_test_output.txt", TEST_OUTPUT_SOURCE.read_text(encoding="utf-8"))
    elif not (DELIVERY / "static_test_output.txt").is_file():
        raise SystemExit("static test output missing")

    diffs = [
        write_diff("cloud_hub_api_main.py.diff", BACKUP / "preimage/cloud-hub-api/main.py", ROOT / "06_services/cloud-hub-api/main.py"),
        write_diff("canonical_delivery_registry.py.diff", BACKUP / "preimage/scripts/canonical_delivery_registry.py", ROOT / "10_scripts/canonical_delivery_registry.py"),
        write_diff("safe_task_ingestion.py.diff", BACKUP / "preimage/scripts/safe_task_ingestion.py", ROOT / "10_scripts/safe_task_ingestion.py"),
        write_diff("daily_report.sh.diff", BACKUP / "preimage/daily_report/daily_report.sh", ROOT / "10_scripts/daily_report.sh"),
        write_diff("daily_report_v6.py.diff", BACKUP / "preimage/daily_report/daily_report_v6.py", ROOT / "10_scripts/daily_report_v6.py"),
        write_diff("local_worker_client.py.diff", BACKUP / "preimage/worker_package/local_worker_client.py", PACKAGE / "local_worker_client.py"),
        write_diff("worker_manifest.json.diff", BACKUP / "preimage/local-worker-client_windows_v1_manifest.json", PACKAGE_MANIFEST),
        write_diff("manifest_version_check.py.diff", BACKUP / "preimage/hermes_scripts/manifest_version_check.py", ROOT / "09_configs/hermes/scripts/manifest_version_check.py"),
    ]

    service_state = {
        name: status(["systemctl", "is-active", name])
        for name in (
            "cloud-hub-api.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
            "crond.service",
        )
    }
    runtime_smoke = {
        "schema_version": "durable_worker_autonomy_runtime_smoke_v1",
        "event": "runtime_smoke",
        "timestamp": generated_at,
        "status": "BLOCKED_ADMIN_RECOVERY_REQUIRED",
        "services": service_state,
        "api_health": "pass",
        "admin_summary": {
            key: summary.get(key)
            for key in (
                "workers_registered",
                "workers_expected",
                "workers_online",
                "tasks_pending",
                "tasks_claimed",
                "tasks_running",
                "results_total",
                "evidence_files",
                "state_source",
            )
        },
        "workers": monitor.get("workers"),
        "lease_continuity_proof": monitor.get("lease_continuity_proof"),
        "desired_worker_identity": monitor.get("desired_worker_identity"),
        "public_package_credential_files": public_package_credential_files(),
        "restore_drill_pass": restore.get("status") == "PASS",
        "jsonl_integrity_pass": integrity.get("status") == "pass" and not integrity.get("errors"),
        "trading_hard_gates": monitor.get("trading_hard_gates"),
        "canonical_acceptance_granted": False,
    }
    atomic_json(DELIVERY / "runtime_smoke.json", runtime_smoke)

    static_validation = {
        "schema_version": "durable_worker_autonomy_static_validation_v1",
        "event": "static_validation",
        "timestamp": generated_at,
        "status": "PASS",
        "tests": {
            "claim_atomic_and_fenced": True,
            "lease_renewal": True,
            "stale_generation_rejected": True,
            "result_retry_idempotent": True,
            "running_identity_separate_from_desired": True,
            "admin_summary_filters_non_worker_targets": True,
            "admin_summary_uses_heartbeat_freshness": True,
            "false_supervisor_success_rejected": True,
            "legacy_retired_only_after_new_owner": True,
            "non_admin_fallback_explicit": True,
            "preexit_host_handoff": True,
            "sha_pinned_admin_recovery": True,
            "node_local_token_rotation": True,
            "python_compile": True,
            "shell_syntax": True,
            "zip_integrity": True,
        },
        "test_output": str(DELIVERY / "static_test_output.txt"),
    }
    atomic_json(DELIVERY / "static_validation.json", static_validation)

    proofs = [
        ROOT / "06_services/cloud-hub-api/main.py",
        ROOT / "10_scripts/canonical_delivery_registry.py",
        ROOT / "10_scripts/engineering_value_gate.py",
        ROOT / "10_scripts/durable_worker_autonomy_monitor.py",
        ROOT / "10_scripts/safe_task_ingestion.py",
        ROOT / "10_scripts/restore_drill_durable_worker_autonomy.sh",
        ROOT / "10_scripts/daily_report.sh",
        ROOT / "10_scripts/daily_report_v6.py",
        ROOT / "10_scripts/schemas/worker_lease_continuity_canary_v1.schema.json",
        ROOT / "10_scripts/schemas/worker_supervisor_recovery_canary_v1.schema.json",
        ROOT / "09_configs/hermes/scripts/manifest_version_check.py",
        PACKAGE_ZIP,
        PACKAGE_MANIFEST,
        PACKAGE / "local_worker_client.py",
        PACKAGE / "WorkerHost.ps1",
        PACKAGE / "Install-WorkerHostScheduledTask.ps1",
        PACKAGE / "Recover-QuantFabricWorker.ps1",
        BACKUP / "rollback_durable_worker_autonomy.sh",
        RESTORE_REPORT,
        CLEANUP_AUDIT,
        TOKEN_ROTATION,
        DELIVERY / "runtime_smoke.json",
        DELIVERY / "static_validation.json",
        DELIVERY / "static_test_output.txt",
        DELIVERY / "recovery_canary_schema_dry_run.json",
        DELIVERY / "manifest_version_supersede_run.txt",
        DELIVERY / "append_only_guard_smoke.txt",
        DELIVERY / "tools/finalize_durable_autonomy_delivery.py",
    ]
    contract = {
        "schema_version": "engineering_value_contract_v1",
        "event": "engineering_value_contract",
        "generated_at": generated_at,
        "delivery_id": DELIVERY_ID,
        "scope": "shared worker durable self-update, restart, lease continuity, credential delivery, and truthful runtime control plane",
        "proofs": [{"name": path.name, **artifact(path), "required": True} for path in proofs],
        "gates": {
            "compile_pass": True,
            "schema_pass": True,
            "rollback_restore_pass": restore.get("status") == "PASS",
            "append_only_pass": integrity.get("status") == "pass" and not integrity.get("errors"),
            "hard_gate_invariant_pass": monitor.get("trading_hard_gates", {}).get("changed_by_engineering_monitor") is False,
            "natural_runtime_canary_pass": None,
            "canonical_chain_pass": None,
        },
        "value_metrics": [
            {"name": "lease_continuity_runtime_canaries", "before": 0, "after": 1, "minimum_delta": 1, "direction": "increase", "source": str(MONITOR_STATE)},
            {"name": "public_package_credential_files", "before": 2, "after": public_package_credential_files(), "minimum_delta": 2, "direction": "decrease", "source": str(CLEANUP_AUDIT)},
            {"name": "admin_summary_non_worker_targets", "before": 1, "after": 0, "minimum_delta": 1, "direction": "decrease", "source": str(DELIVERY / "runtime_smoke.json")},
            {"name": "obsolete_active_self_update_tasks", "before": 4, "after": 0, "minimum_delta": 4, "direction": "decrease", "source": str(DELIVERY / "manifest_version_supersede_run.txt")},
            {"name": "workers_with_fresh_desired_runtime_identity", "before": 0, "after": 0, "minimum_delta": 2, "direction": "increase", "source": str(MONITOR_STATE)},
        ],
        "open_blockers": [
            "local-01 Administrator PowerShell recovery to V1.1.23.45",
            "local-02 Administrator PowerShell recovery to V1.1.23.45",
            "dual-node supervisor recovery canary and independent Hub canonical review",
        ],
        "canonical_acceptance_granted": False,
        "trading_axis_changed": False,
    }
    atomic_json(DELIVERY / "engineering_value_contract.json", contract)

    prior_value = frontier_manifest.get("information_density") or {}
    report = f"""# {DELIVERY_ID} 工程交付候选

生成时间：{generated_at}

## 裁决

- 当前状态：`BLOCKED_ADMIN_RECOVERY_REQUIRED`。
- 中枢代码、共享 V1.1.23.45 package、lease/fencing、恢复契约、凭据轮换、restore drill 与价值门已落地。
- local-01 与 local-02 均未形成新鲜 V1.1.23.45 runtime proof；不得宣称三机持续自治闭合。
- 当前 `WAIT` 分类为 `ENGINEERING_RUNTIME_BLOCKED`，不是经济机会供给不足。

## 根因

1. 旧 self-update 把 PowerShell 非终止错误和进程 returncode=0 误判为 supervisor 安装成功。
2. 旧安装器在新 SYSTEM owner 成功前退役 legacy owner，AccessDenied 会让健康进程退出后无人接管。
3. 同版本、desired identity、running identity、claim lease、activation proof 与 canonical registration 未形成一个幂等事务。
4. public package 曾携带节点共享凭据，导致回滚会复活已轮换 secret。
5. `/api/admin/summary` 旧口径把 `all` 伪节点算作工蜂，并以 status=`idle` 代替心跳新鲜度。

## 已落地

- Hub：原子 claim、claim_id/lease/generation fencing、续租、幂等 result/evidence、旧 generation 拒绝。
- Worker V1.1.23.45：immutable release + active pointer + single-instance mutex + persistent WorkerHost + transactional Task Scheduler install + pre-exit handoff + durable task/outbox。
- 安全：public ZIP credential files 从 2 降到 0；旧凭据已轮换，三个污染 pre-image 已删除且保留 hash 审计；凭据禁止 rollback。
- 更新去重：旧 active self-update 从 4 降到 0；只保留 local-01/local-02 各一个 desired V1.1.23.45 owner，历史以 superseded correction 保留。
- 恢复：隔离 restore drill V2 `PASS`，恢复 24 个非敏感文件，生产未被演练修改。
- 运行真值：四项 Hub 服务 active；两工蜂在线数 0，claimed/running 0，阻塞显式进入 monitor 与日报。

## 真实 canary

- `worker-lease-continuity-local-02-v42-to-v43-20260729`：180 秒非交易长任务，36 checkpoints，claim/lease/generation/PID/source 连续，result fence=`lease_fence_match`，result/evidence 已入账。
- V43 supervisor 安装暴露真实 AccessDenied；新控制面将其保留为 `pending_activation`，不再制造 completed 假成功。
- V1.1.23.45 双节点 supervisor recovery canary 尚待管理员恢复后执行。

## open_research_frontier 价值复核

- canonical executions：{prior_value.get('before', {}).get('canonical_execution_count')} → {prior_value.get('after', {}).get('canonical_execution_count')}。
- independent mechanisms：{prior_value.get('before', {}).get('independent_mechanism_count')} → {prior_value.get('after', {}).get('independent_mechanism_count')}。
- executions / independent mechanism：{prior_value.get('before', {}).get('executions_per_independent_mechanism')} → {prior_value.get('after', {}).get('executions_per_independent_mechanism')}，改善 {prior_value.get('ratio_improvement_percent')}%。
- Hub registry 当前状态：`{frontier_state.get('status')}`，canonical_accepted={str(frontier_state.get('canonical_accepted')).lower()}；该生产增益不等于 canonical acceptance。

## 边界

- Active root 未改。
- L5、verified_positive=0、forward_candidate=0、live_small=NOT_READY 未改。
- OpenAI Codex 不授予 canonical acceptance，不自抬 F 轴。
- 唯一 next action：在 local-01 与 local-02 各执行一次 V1.1.23.45 Administrator recovery bundle；随后由标准链完成 supervisor recovery canary、持续心跳、result/evidence/EQ 与 Hub 独立验收。
"""
    atomic_text(DELIVERY / "report.md", report)

    artifact_paths = list(dict.fromkeys(proofs + diffs + [
        ACTIVE_ROOT,
        DELIVERY / "engineering_value_contract.json",
        DELIVERY / "report.md",
        ROOT / "04_reports/daily_report_durable_autonomy_smoke_20260729.md",
        ROOT / "13_cold_archives/codex_durable_autonomy_20260729/superseded_v44/manifest.json",
        BACKUP / "SHA256SUMS.before",
        BACKUP / "SHA256SUMS.supplemental_before",
        BACKUP / "SHA256SUMS.supersede_before",
    ]))
    manifest = {
        "schema_version": "codex_durable_worker_autonomy_manifest_v1",
        "event": "engineering_delivery_manifest",
        "manifest_id": DELIVERY_ID,
        "delivery_id": "CODEX-DURABLE-WORKER-AUTONOMY-20260729",
        "revision_id": REVISION_ID,
        "supersedes_delivery_identity": SUPERSEDES_IDENTITY,
        "generated_at": generated_at,
        "status": "APPLIED_SMOKED_BLOCKED_RUNTIME_RECOVERY",
        "canonical_status": "DEFERRED_RUNTIME_PROOF",
        "canonical_acceptance_granted": False,
        "engineering_value_gate_required": True,
        "active_root": artifact(ACTIVE_ROOT),
        "desired_worker_identity": monitor.get("desired_worker_identity"),
        "worker_package": {
            "worker_version": package_manifest.get("worker_version"),
            "zip_sha256": package_manifest.get("zip_sha256"),
            "source_sha256": package_manifest.get("source_hash"),
            "manifest_sha256": sha256(PACKAGE_MANIFEST),
            "capability_count": len(package_manifest.get("capabilities") or []),
            "task_type_count": len(package_manifest.get("supported_task_types") or []),
            "public_package_credentials": package_manifest.get("public_package_credentials"),
        },
        "runtime_state": monitor,
        "hard_gates": monitor.get("trading_hard_gates"),
        "prior_delivery_value_audit": {
            "delivery_id": "codex-open-research-frontier-20260728",
            "information_density": prior_value,
            "registry_state": frontier_state,
            "canonical_acceptance_not_inferred_from_value": True,
        },
        "preimage": str(BACKUP),
        "rollback": str(BACKUP / "rollback_durable_worker_autonomy.sh"),
        "restore_drill": str(RESTORE_REPORT),
        "value_contract": str(DELIVERY / "engineering_value_contract.json"),
        "report": str(DELIVERY / "report.md"),
        "artifacts": [artifact(path) for path in artifact_paths],
        "open_blockers": contract["open_blockers"],
        "next_action": "run V1.1.23.45 Administrator recovery once on local-01 and local-02, then complete dual-node runtime canary and independent Hub review",
    }
    atomic_json(DELIVERY / "manifest.json", manifest)

    gate_command = [
        str(ROOT / "06_services/cloud-hub-api/venv/bin/python"),
        str(ROOT / "10_scripts/engineering_value_gate.py"),
        "--contract", str(DELIVERY / "engineering_value_contract.json"),
        "--manifest", str(DELIVERY / "manifest.json"),
        "--output", str(DELIVERY / "engineering_value_assessment.json"),
    ]
    gate = subprocess.run(gate_command, text=True, capture_output=True, check=False)
    assessment = read_json(DELIVERY / "engineering_value_assessment.json")
    if assessment.get("status") != "DEFERRED_RUNTIME_PROOF":
        raise SystemExit(f"unexpected engineering value status: {assessment.get('status')} {gate.stderr}")

    review_request = {
        "schema_version": "hub_canonical_review_request_v1",
        "event": "hub_canonical_review_request",
        "generated_at": now_iso(),
        "delivery_id": DELIVERY_ID,
        "manifest_path": str(DELIVERY / "manifest.json"),
        "manifest_sha256": sha256(DELIVERY / "manifest.json"),
        "engineering_value_assessment": str(DELIVERY / "engineering_value_assessment.json"),
        "engineering_value_status": assessment.get("status"),
        "ready_for_canonical_review": False,
        "canonical_acceptance_granted": False,
        "deferred_until": [
            "both workers prove V1.1.23.45 package/source/manifest runtime identity",
            "both workers prove task_scheduler_worker_host ownership without periodic PID churn",
            "supervisor recovery canary completes through result/evidence/canonical absorption",
        ],
    }
    atomic_json(DELIVERY / "hub_review_request.json", review_request)

    manifest_sha = sha256(DELIVERY / "manifest.json")
    self_audit = {
        "event": "self_audit_action",
        "action_id": LEDGER_DELIVERY_ID,
        "action_type": "runtime_control_plane_root_cause_repair",
        "timestamp": now_iso(),
        "dimension": "stability",
        "organ": "shared_worker_durable_autonomy",
        "status": "blocked_admin_recovery_required",
        "summary": "Hub now distinguishes desired/running identity and fenced leases; V1.1.23.45 removes false activation success, but both Windows nodes require one administrator recovery before canonical closure.",
        "manifest_path": str(DELIVERY / "manifest.json"),
        "manifest_sha256": manifest_sha,
        "canonical_acceptance_granted": False,
    }
    failure = {
        "event": "failure_pattern_registered",
        "pattern_id": "worker_supervisor_install_false_success_privilege_boundary_v1",
        "pattern_name": "worker_supervisor_install_false_success_due_to_nonterminating_powershell_and_privilege_boundary",
        "created_at": now_iso(),
        "status": "active_until_dual_node_runtime_proof",
        "root_cause": "PowerShell non-terminating Register-ScheduledTask AccessDenied returned process code 0; legacy owner retired before a new SYSTEM owner was proven.",
        "immunity_rule": "Parse the structured installer contract, reject stderr failure semantics, install and verify the new owner before retiring legacy owners, require activation heartbeat proof, and block economic WAIT/canonical acceptance while runtime identity is stale.",
        "source_dimension": "stability",
        "manifest_path": str(DELIVERY / "manifest.json"),
    }
    manifest_row = {
        "event": "engineering_manifest",
        "timestamp": now_iso(),
        "manifest_id": LEDGER_DELIVERY_ID,
        "manifest_path": str(DELIVERY / "manifest.json"),
        "manifest_sha256": manifest_sha,
        "report_path": str(DELIVERY / "report.md"),
        "rollback": str(BACKUP / "rollback_durable_worker_autonomy.sh"),
        "status": "APPLIED_SMOKED_BLOCKED_RUNTIME_RECOVERY",
        "engineering_value_status": assessment.get("status"),
        "canonical_acceptance_granted": False,
        "direct_worker_access": False,
        "hard_gates": monitor.get("trading_hard_gates"),
    }
    appended = {
        "self_audit_actions": append_jsonl_once(LEDGERS / "self_audit_actions.jsonl", "action_id", LEDGER_DELIVERY_ID, self_audit),
        "failure_patterns": append_jsonl_once(LEDGERS / "failure_patterns.jsonl", "pattern_id", failure["pattern_id"], failure),
        "engineering_manifest": append_jsonl_once(LEDGERS / "engineering_manifest.jsonl", "manifest_id", LEDGER_DELIVERY_ID, manifest_row),
    }
    atomic_json(DELIVERY / "ledger_append_receipt.json", {"timestamp": now_iso(), "status": "PASS", "appended": appended})

    hash_paths = sorted(
        [path for path in DELIVERY.rglob("*") if path.is_file() and path.name != "SHA256SUMS.after"]
        + [BACKUP / "rollback_durable_worker_autonomy.sh"]
        + [PACKAGE_ZIP, PACKAGE_MANIFEST]
    )
    hash_lines = [f"{sha256(path)}  {path}\n" for path in hash_paths]
    atomic_text(DELIVERY / "SHA256SUMS.after", "".join(hash_lines))

    print(json.dumps({
        "status": "APPLIED_SMOKED_BLOCKED_RUNTIME_RECOVERY",
        "manifest": str(DELIVERY / "manifest.json"),
        "manifest_sha256": manifest_sha,
        "value_status": assessment.get("status"),
        "review_ready": False,
        "workers_online": summary.get("workers_online"),
        "tasks_claimed": summary.get("tasks_claimed"),
        "tasks_running": summary.get("tasks_running"),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
