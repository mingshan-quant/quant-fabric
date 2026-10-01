"""
cloud-hub-api V1 — 分布式量化协作组 云端中枢 API
=================================================
提供 worker 注册、心跳、任务领取、结果提交、证据上传 等基础能力。

数据层: JSONL 文件落盘（14_ledgers/）
证据层: 文件上传至 03_evidence/inbox/
"""

import hashlib
import json
import logging
import os
import secrets
import time
import traceback
import uuid
import fcntl
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, Header, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel, Field

# ── Config ──────────────────────────────────────────────

PROJECT_ROOT = Path(os.environ.get("QUANT_FABRIC_ROOT", "/opt/quant-fabric"))
LEDGERS_DIR = PROJECT_ROOT / "14_ledgers"
EVIDENCE_INBOX = PROJECT_ROOT / "03_evidence" / "inbox"
PACKAGE_DIR = PROJECT_ROOT / "11_packages"
REGISTRY_DIR = PROJECT_ROOT / "01_registry"
TASKS_LEDGER = LEDGERS_DIR / "tasks.jsonl"
LEGACY_TASKS_LEDGER = PROJECT_ROOT / "02_tasks" / "tasks.jsonl"
RESULTS_LEDGER = LEDGERS_DIR / "results.jsonl"
EVIDENCE_INDEX = LEDGERS_DIR / "evidence_index.jsonl"
WORKER_STATE_LEDGER = LEDGERS_DIR / "worker_state.jsonl"
API_ERRORS_LEDGER = LEDGERS_DIR / "api_errors.jsonl"
TASK_GENERATION_LEDGER = LEDGERS_DIR / "task_generation.jsonl"
FAILURE_PATTERNS_LEDGER = LEDGERS_DIR / "failure_patterns.jsonl"
STALE_CLAIM_SECONDS = int(os.environ.get("CLOUD_HUB_STALE_CLAIM_SECONDS", "900"))
STALE_CURRENT_TASK_SECONDS = int(os.environ.get("CLOUD_HUB_STALE_CURRENT_TASK_SECONDS", "600"))
TERMINAL_TASK_STATUSES = {"completed", "accepted", "failed", "superseded", "stale", "stale_claim", "need_worker_upgrade"}
STATE_STALE_TASK_STATUSES = {"completed", "accepted", "failed", "superseded", "stale", "stale_claim", "need_worker_upgrade", "partial"}
MAINTENANCE_TASK_TYPES = {"worker_self_update", "self_update", "worker_update", "upgrade_worker", "worker_state_reset", "state_reset", "clear_stale_task"}
INSTALL_TASK_TYPES = {"install_freqtrade_native_windows", "install_freqtrade", "install-freqtrade", "freqtrade_install"}
API_PORT = int(os.environ.get("CLOUD_HUB_API_PORT", "18080"))
API_HOST = os.environ.get("CLOUD_HUB_API_HOST", "0.0.0.0")
WORKER_API_TOKEN = os.environ.get("WORKER_API_TOKEN", "")
VERSION = "1.0.0"

LEDGERS_DIR.mkdir(parents=True, exist_ok=True)
EVIDENCE_INBOX.mkdir(parents=True, exist_ok=True)
api_logger = logging.getLogger("cloud-hub-api")


def current_worker_version() -> str:
    manifest = current_worker_manifest()
    version = str(manifest.get("worker_version") or manifest.get("current_worker_version") or "").strip()
    if version:
        return normalize_worker_version(version)
    return os.environ.get("CURRENT_WORKER_VERSION", "1.1.13")


def normalize_worker_version(value: str) -> str:
    text = str(value or "").strip()
    return text[1:] if text[:1].lower() == "v" else text


def current_worker_manifest() -> dict:
    manifest_path = PACKAGE_DIR / "local-worker-client_windows_v1_manifest.json"
    try:
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def current_worker_package_hash() -> str:
    manifest = current_worker_manifest()
    return str(manifest.get("package_hash") or "").strip()

# ── FastAPI App ─────────────────────────────────────────

app = FastAPI(
    title="cloud-hub-api",
    description="分布式量化协作组 — 云端中枢 API V1",
    version=VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Models ───────────────────────────────────────────────

class NodeRegisterRequest(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64)
    hostname: str = Field(..., max_length=128)
    os: str = Field(default="unknown")
    cpu_cores: int = Field(default=0)
    memory_gb: float = Field(default=0.0)
    worker_version: str = Field(default="v1")
    package_hash: str = Field(default="")
    capabilities: list[str] = Field(default_factory=list)
    supported_task_types: list[str] = Field(default_factory=list)


class HeartbeatRequest(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64)
    status: str = Field(default="idle")
    cpu_percent: float = Field(default=0.0)
    memory_used_gb: float = Field(default=0.0)
    disk_free_gb: float = Field(default=0.0)
    worker_version: str = Field(default="")
    package_hash: str = Field(default="")
    capabilities: list[str] = Field(default_factory=list)
    supported_task_types: list[str] = Field(default_factory=list)
    current_mode: str = Field(default="")
    current_task: str = Field(default="")
    last_seen: str = Field(default="")


class TaskClaimRequest(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64)


class TaskResultRequest(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64)
    task_id: str = Field(..., min_length=3)
    status: str = Field(..., pattern="^(success|failed|partial)$")
    summary: str = Field(default="")
    details: dict = Field(default_factory=dict)


class EvidenceUploadRequest(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64)
    task_id: str = Field(default="")
    evidence_type: str = Field(default="generic")
    tags: list[str] = Field(default_factory=list)


# ── Auth ─────────────────────────────────────────────────

def verify_token(authorization: Optional[str] = Header(None)) -> str:
    """验证 Bearer token。若无 token 返回空字符串，由各端点自行决定是否放行。"""
    if not WORKER_API_TOKEN:
        return "anonymous"
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or token != WORKER_API_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid token")
    return "authenticated"


def auth_required(auth: str = Depends(verify_token)):
    """需要有效 token 的依赖注入。"""
    if auth != "authenticated":
        raise HTTPException(status_code=401, detail="Authentication required")


# ── Helpers ──────────────────────────────────────────────

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def append_jsonl(filepath: Path, record: dict):
    """Append a JSONL row with an inter-process file lock and fsync.

    The Hub has multiple workers posting heartbeat/evidence/result at the same
    time. Locked append keeps the append-only ledgers durable and avoids partial
    writes during concurrent requests.
    """
    filepath.parent.mkdir(parents=True, exist_ok=True)
    lock_path = filepath.with_name(filepath.name + ".lock")
    line = json.dumps(record, ensure_ascii=False) + "\n"
    last_error = None
    for _ in range(3):
        try:
            with open(lock_path, "a+", encoding="utf-8") as lock_file:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                with open(filepath, "a", encoding="utf-8") as f:
                    f.write(line)
                    f.flush()
                    os.fsync(f.fileno())
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            return
        except Exception as exc:
            last_error = exc
            time.sleep(0.1)
    raise RuntimeError(f"jsonl_append_failed path={filepath}: {last_error}")


def read_jsonl(filepath: Path, limit: int = 500) -> list[dict]:
    if not filepath.exists():
        return []
    records = []
    with open(filepath, encoding="utf-8", errors="replace") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
                if isinstance(record, str):
                    record = json.loads(record)
                if not isinstance(record, dict):
                    api_logger.warning("Skipping non-object JSONL row %s:%s", filepath, line_no)
                    continue
                records.append(record)
            except json.JSONDecodeError as exc:
                api_logger.warning("Skipping malformed JSONL row %s:%s: %s", filepath, line_no, exc)
                continue
            if limit and limit > 0 and len(records) >= limit:
                break
    return records


def record_api_error(endpoint: str, exc: Exception, context: dict | None = None):
    safe_context = context or {}
    try:
        append_jsonl(API_ERRORS_LEDGER, {
            "event": "api_error",
            "endpoint": endpoint,
            "error_type": type(exc).__name__,
            "error": str(exc)[:500],
            "context": safe_context,
            "traceback": traceback.format_exc(limit=6),
            "timestamp": now_iso(),
        })
    except Exception:
        api_logger.exception("failed to write api error ledger")


def find_existing_evidence(node_id: str, task_id: str, filename: str, content_sha256: str) -> dict:
    for record in read_jsonl(EVIDENCE_INDEX, limit=0):
        if (record.get("node_id") == node_id and record.get("task_id") == task_id
                and record.get("filename") == filename and record.get("content_sha256") == content_sha256):
            return record
    return {}


def result_details_hash(details: dict) -> str:
    try:
        raw = json.dumps(details or {}, ensure_ascii=False, sort_keys=True).encode("utf-8")
    except TypeError:
        raw = json.dumps(str(details), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def find_existing_result(node_id: str, task_id: str, status: str, summary: str, details_hash: str) -> dict:
    for record in read_jsonl(RESULTS_LEDGER, limit=0):
        if (record.get("node_id") == node_id and record.get("task_id") == task_id
                and record.get("status") == status and record.get("summary") == summary
                and record.get("details_hash") == details_hash):
            return record
    return {}


def atomic_write_bytes(path: Path, content: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{uuid.uuid4().hex}")
    with open(tmp, "wb") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)

def task_ledger_records(include_legacy: bool = True) -> list[dict]:
    """Read task records in compatibility order.

    Historical tooling wrote tasks to 02_tasks/tasks.jsonl, while the API
    claims from 14_ledgers/tasks.jsonl. Read legacy first and canonical second
    so canonical lifecycle records override older pending rows.
    """
    records: list[dict] = []
    paths = [LEGACY_TASKS_LEDGER, TASKS_LEDGER] if include_legacy else [TASKS_LEDGER]
    for path in paths:
        for record in read_jsonl(path, limit=0):
            records.append(record)
    return records


def latest_task_states() -> dict[str, dict]:
    """Rebuild latest task state from append-only task ledgers."""
    states: dict[str, dict] = {}
    for record in task_ledger_records(include_legacy=True):
        task_id = record.get("task_id")
        if task_id:
            states[task_id] = record
    return states


def task_matches_worker(task: dict, node_id: str) -> bool:
    target = task.get("target_node") or task.get("params", {}).get("target_node")
    return not target or target == node_id


def parse_worker_version(version: str) -> tuple[int, int, int]:
    parts = []
    for raw in str(version or "0.0.0").replace("v", "").split("."):
        try:
            parts.append(int(raw))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def latest_node_record(node_id: str) -> dict:
    """Return latest register + latest heartbeat state for a worker.

    Empty heartbeat fields are meaningful for state-machine fields such as
    current_task.  Older code skipped empty strings during merge, which could
    resurrect a stale current_task after the worker had already cleared it.
    """
    latest_register = {}
    latest_heartbeat = {}
    latest_hb_ts = None
    for record in read_jsonl(LEDGERS_DIR / "nodes.jsonl", limit=0):
        if record.get("node_id") == node_id:
            latest_register = record
    for record in read_jsonl(LEDGERS_DIR / "heartbeats.jsonl", limit=0):
        if record.get("node_id") != node_id:
            continue
        ts = parse_iso(record.get("timestamp") or record.get("last_seen") or "")
        if latest_hb_ts is None or (ts is not None and ts >= latest_hb_ts):
            latest_hb_ts = ts
            latest_heartbeat = record
    merged = dict(latest_register)
    merged.update(latest_heartbeat)
    return merged


def worker_governance_record(node_id: str) -> dict:
    """Load the hub-side governance binding for a local worker."""
    path = REGISTRY_DIR / f"{node_id}_governance.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        api_logger.warning("Failed to read governance record %s: %s", path, exc)
        return {}


def worker_identity_status(node_id: str) -> dict:
    """Evaluate node_id to hostname binding before task claim."""
    governance = worker_governance_record(node_id)
    node = latest_node_record(node_id)
    bound = str(
        governance.get("bound_hostname")
        or governance.get("real_hostname")
        or governance.get("hostname")
        or ""
    ).strip()
    current = str(node.get("hostname") or "").strip()
    mode = str(governance.get("governance_mode") or "unknown").strip()
    can_claim = governance.get("can_claim_task")
    if can_claim is None:
        can_claim = True
    if not governance:
        status = "governance_missing"
        ok = False
    elif mode not in {"enabled", "active"}:
        status = f"governance_{mode or 'disabled'}"
        ok = False
    elif bound and current and bound != current:
        status = "hostname_mismatch"
        ok = False
    elif not current:
        status = "current_hostname_unknown"
        ok = False
    elif not can_claim:
        status = "governance_claim_disabled"
        ok = False
    else:
        status = "matched"
        ok = True
    return {
        "ok": ok,
        "identity_status": status,
        "node_id": node_id,
        "bound_hostname": bound,
        "current_hostname": current,
        "governance_mode": mode,
        "can_claim_task": bool(can_claim),
    }


def worker_supports_self_update(node_id: str) -> bool:
    node = latest_node_record(node_id)
    supported = set(node.get("supported_task_types") or [])
    caps = set(node.get("capabilities") or [])
    return "worker_self_update" in supported or "worker_self_update" in caps


def worker_at_target_package(node_id: str, target_version: str, target_hash: str) -> tuple[bool, str]:
    node = latest_node_record(node_id)
    current_version = normalize_worker_version(node.get("worker_version", ""))
    current_hash = str(node.get("package_hash") or "").strip()
    version_ok = bool(target_version) and current_version == normalize_worker_version(target_version)
    hash_ok = bool(target_hash) and current_hash == target_hash
    if version_ok and (hash_ok or not target_hash):
        return True, f"worker already at target version={current_version} package_hash_match={hash_ok}"
    return False, f"worker version/hash mismatch current={current_version}/{current_hash[:12]} target={target_version}/{target_hash[:12]}"


def self_update_task_target(task: dict) -> tuple[str, str]:
    params = task.get("params", {}) or {}
    version = normalize_worker_version(params.get("target_worker_version") or task.get("target_worker_version") or "")
    package_hash = str(params.get("package_hash") or task.get("package_hash") or "").strip()
    return version, package_hash


def append_task_generation(record: dict):
    base = {
        "event": "task_generation_event",
        "timestamp": now_iso(),
        "cycle_id": "worker-self-update-governance",
        "source_dimension": "efficiency",
        "source_metric": "worker_package_version",
        "task_layer": "repair_task",
    }
    base.update(record)
    append_jsonl(TASK_GENERATION_LEDGER, base)


def ensure_failure_pattern_worker_self_update_cascade():
    pattern_id = "worker_self_update_cascade_loop"
    exists = False
    for record in read_jsonl(FAILURE_PATTERNS_LEDGER, limit=0):
        if record.get("pattern_name") == pattern_id or record.get("pattern_id") == pattern_id:
            exists = True
            break
    if exists:
        return
    append_jsonl(FAILURE_PATTERNS_LEDGER, {
        "event": "failure_pattern_registered",
        "pattern_id": pattern_id,
        "pattern_name": pattern_id,
        "root_version": "V2.0",
        "created_at": now_iso(),
        "root_cause": "Hub continuously dispatched different worker_self_update tasks while Windows PS1 restart failed after each update.",
        "immunity_rule": "Compare target_version/package_hash before dispatch, dedupe active same-target updates, supersede old update tasks, and use detached Python restart path after update.",
        "task_layer": "repair_task",
        "source_dimension": "stability",
        "source_metric": "worker_self_update_governance",
    })


def supersede_self_update_task(task: dict, reason: str, superseded_by: str = ""):
    if task.get("status") not in {"pending", "claimed", "running"}:
        return
    update = dict(task)
    update.update({
        "event": "task_lifecycle",
        "timestamp": now_iso(),
        "status": "superseded",
        "result_status": "superseded",
        "superseded_reason": reason,
        "superseded_by": superseded_by,
    })
    append_jsonl(TASKS_LEDGER, update)


def supersede_other_self_update_tasks(node_id: str, completed_task_id: str, reason: str):
    states = latest_task_states()
    for task_id, task in states.items():
        if task_id == completed_task_id or task.get("target_node") != node_id:
            continue
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        if task_type in {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}:
            supersede_self_update_task(task, reason, completed_task_id)


def task_worker_version_state(task: dict, node_id: str) -> tuple[bool, str]:
    params = task.get("params", {}) or {}
    required = params.get("require_worker_version") or task.get("require_worker_version")
    if not required:
        return True, "version_not_required"
    current = latest_node_record(node_id).get("worker_version", "0.0.0")
    ok = parse_worker_version(current) >= parse_worker_version(required)
    return ok, f"worker_version current={current} required={required}"


def task_worker_version_ok(task: dict, node_id: str) -> bool:
    return task_worker_version_state(task, node_id)[0]


def task_capability_state(task: dict, node_id: str) -> tuple[bool, str]:
    params = task.get("params", {}) or {}
    node = latest_node_record(node_id)
    task_type = task.get("task_type")
    supported = set(node.get("supported_task_types") or [])
    caps = set(node.get("capabilities") or [])
    required_caps = set(params.get("required_capabilities") or task.get("required_capabilities") or [])
    enforce = params.get("enforce_capabilities")
    if enforce is None:
        enforce = bool(params.get("require_worker_version") or required_caps)
    if supported and task_type not in supported:
        return False, f"task_type {task_type} not in supported_task_types"
    if required_caps and not required_caps.issubset(caps):
        return False, f"missing capabilities {sorted(required_caps - caps)}"
    if enforce and not supported:
        return False, "worker has not reported supported_task_types"
    return True, "capabilities_ok"


def task_dependencies_met(task: dict, states: dict[str, dict]) -> bool:
    params = task.get("params", {}) or {}
    deps = params.get("dependencies") or task.get("dependencies") or []
    if isinstance(deps, str):
        deps = [deps]
    for dep in deps:
        dep_state = states.get(dep, {})
        if dep_state.get("status") not in {"completed", "accepted"}:
            return False
    return True


def next_task_id(base_id: str, states: dict[str, dict]) -> str:
    if base_id not in states:
        return base_id
    idx = 1
    while True:
        candidate = f"{base_id}-{idx:03d}"
        if candidate not in states:
            return candidate
        idx += 1


def ensure_worker_upgrade_task(node_id: str, reason: str):
    ensure_failure_pattern_worker_self_update_cascade()
    manifest = current_worker_manifest()
    target_worker_version = normalize_worker_version(
        manifest.get("worker_version") or manifest.get("current_worker_version") or current_worker_version()
    )
    target_package_hash = str(manifest.get("package_hash") or "").strip()
    at_target, target_reason = worker_at_target_package(node_id, target_worker_version, target_package_hash)
    if at_target:
        append_task_generation({
            "event": "task_generation_skipped",
            "generation_id": f"self-update-skip-{node_id}-{uuid.uuid4().hex[:8]}",
            "target_node": node_id,
            "task_type": "worker_self_update",
            "trigger_reason": reason,
            "target_version": target_worker_version,
            "package_hash": target_package_hash,
            "created_task_id": "",
            "skip_reason": target_reason,
        })
        return ""
    states = latest_task_states()
    same_target_active = ""
    for task_id, task in states.items():
        if task.get("target_node") != node_id:
            continue
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        if task_type not in {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}:
            continue
        if task.get("status") not in {"pending", "claimed", "running"}:
            continue
        active_version, active_hash = self_update_task_target(task)
        same_version = active_version == target_worker_version
        same_hash = bool(target_package_hash) and active_hash == target_package_hash
        if same_version and (same_hash or not target_package_hash):
            same_target_active = task_id
            continue
        supersede_self_update_task(task, f"superseded by target_version={target_worker_version} package_hash={target_package_hash[:12]}")
    if same_target_active:
        append_task_generation({
            "event": "task_generation_deduped",
            "generation_id": f"self-update-dedupe-{node_id}-{uuid.uuid4().hex[:8]}",
            "target_node": node_id,
            "task_type": "worker_self_update",
            "trigger_reason": reason,
            "target_version": target_worker_version,
            "package_hash": target_package_hash,
            "created_task_id": same_target_active,
            "dedupe_reason": "active self_update with same target_version/package_hash already exists",
        })
        return same_target_active
    task_id = next_task_id(f"worker-self-update-{node_id}-001", states)
    status = "pending" if worker_supports_self_update(node_id) else "planned_manual_bootstrap_required"
    append_jsonl(TASKS_LEDGER, {
        "event": "task_created" if status == "pending" else "task_planned",
        "timestamp": now_iso(),
        "created_at": now_iso(),
        "task_id": task_id,
        "target_node": node_id,
        "task_type": "worker_self_update",
        "mode": "light",
        "status": status,
        "dispatch_policy": "maintenance_first",
        "params": {
            "manifest_url": "http://47.239.19.85:18080/api/package/local-worker-client_windows_v1_manifest.json",
            "download_url": "http://47.239.19.85:18080/api/package/local-worker-client_windows_v1.zip",
            "target_worker_version": target_worker_version,
            "package_hash": target_package_hash,
            "required_capabilities": ["worker_self_update"],
            "enforce_capabilities": True,
        },
        "reason": reason,
    })
    append_task_generation({
        "event": "task_generation_task_created",
        "generation_id": f"self-update-create-{node_id}-{uuid.uuid4().hex[:8]}",
        "target_node": node_id,
        "task_type": "worker_self_update",
        "trigger_reason": reason,
        "target_version": target_worker_version,
        "package_hash": target_package_hash,
        "created_task_id": task_id,
        "source_metric": "worker_version_or_capability_mismatch",
    })
    return task_id
def mark_task_need_worker_upgrade(task: dict, node_id: str, reason: str):
    update = dict(task)
    update.update({"event": "task_lifecycle", "timestamp": now_iso(), "status": "need_worker_upgrade", "result_status": "worker_version_mismatch", "blocked_node": node_id, "reason": reason, "retry_after_worker_upgrade": True})
    append_jsonl(TASKS_LEDGER, update)
    ensure_worker_upgrade_task(node_id, reason)


def next_retry_id(task_id: str, states: dict[str, dict]) -> str:
    idx = 1
    while True:
        retry_id = f"{task_id}-retry{idx:03d}"
        if retry_id not in states:
            return retry_id
        idx += 1


def create_retry_tasks_after_upgrade(node_id: str):
    states = latest_task_states()
    created = []
    for task_id, task in list(states.items()):
        if task.get("target_node") != node_id:
            continue
        if task.get("status") != "need_worker_upgrade" and task.get("result_status") != "worker_version_mismatch":
            continue
        if task.get("task_type") == "worker_self_update":
            continue
        if task.get("task_type") == "worker_state_reset":
            sibling_done = any(
                other_id != task_id
                and other.get("target_node") == node_id
                and other.get("task_type") == "worker_state_reset"
                and other.get("status") in {"pending", "claimed", "running", "completed"}
                for other_id, other in states.items()
            )
            if sibling_done:
                continue
        retry_id = next_retry_id(task_id, states)
        retry_task = dict(task)
        retry_task.update({"event": "task_created", "timestamp": now_iso(), "task_id": retry_id, "status": "pending", "retry_of": task_id, "retry_reason": "worker_upgraded_after_version_mismatch"})
        for k in ["claimed_by", "claimed_at", "running_by", "running_at", "completed_by", "completed_at", "result_status", "failure_reason", "previous_status", "stale_at", "stale_reason"]:
            retry_task.pop(k, None)
        append_jsonl(TASKS_LEDGER, retry_task)
        states[retry_id] = retry_task
        created.append(retry_id)
    return created



def parse_iso(value: str):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None


def task_has_result(task_id: str) -> bool:
    for record in read_jsonl(RESULTS_LEDGER, limit=0):
        if record.get("task_id") == task_id:
            return True
    return False


def task_latest_result(task_id: str) -> dict:
    latest = {}
    for record in read_jsonl(RESULTS_LEDGER, limit=0):
        if record.get("task_id") == task_id:
            latest = record
    return latest


def latest_result_time(task_id: str):
    latest = None
    for record in read_jsonl(RESULTS_LEDGER, limit=0):
        if record.get("task_id") != task_id:
            continue
        ts = parse_iso(record.get("timestamp") or "")
        if ts and (latest is None or ts > latest):
            latest = ts
    return latest


def task_has_evidence(task_id: str) -> bool:
    for record in read_jsonl(EVIDENCE_INDEX, limit=0):
        if record.get("task_id") == task_id:
            return True
    return False


def latest_evidence_time(task_id: str):
    latest = None
    for record in read_jsonl(EVIDENCE_INDEX, limit=0):
        if record.get("task_id") != task_id:
            continue
        ts = parse_iso(record.get("timestamp") or "")
        if ts and (latest is None or ts > latest):
            latest = ts
    return latest


def task_age_seconds(task: dict) -> float:
    ts = task.get("running_at") or task.get("claimed_at") or task.get("created_at") or task.get("timestamp")
    dt = parse_iso(ts)
    if not dt:
        return 0.0
    return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds())


def mark_task_stale_claim(task: dict, reason: str, superseded_by: str = ""):
    task_id = task.get("task_id")
    if not task_id:
        return False
    current = latest_task_states().get(task_id, task)
    if current.get("status") in {"completed", "accepted"}:
        return False
    if current.get("status") == "stale_claim" and current.get("superseded_by") == superseded_by:
        return False
    update = dict(current)
    update.update({
        "event": "task_lifecycle",
        "timestamp": now_iso(),
        "status": "stale_claim",
        "result_status": "stale_claim",
        "previous_status": current.get("status"),
        "stale_at": now_iso(),
        "stale_reason": reason,
        "retry_after_stale_claim": True,
    })
    if superseded_by:
        update["superseded_by"] = superseded_by
    append_jsonl(TASKS_LEDGER, update)
    append_jsonl(WORKER_STATE_LEDGER, {
        "event": "stale_claim_detected",
        "timestamp": now_iso(),
        "node_id": current.get("target_node") or current.get("claimed_by") or current.get("running_by") or "",
        "task_id": task_id,
        "previous_status": current.get("status"),
        "stale_reason": reason,
        "has_evidence": task_has_evidence(task_id),
        "has_result": task_has_result(task_id),
        "evidence_note": "claimed/running timeout without evidence/result; task preserved in ledger and marked stale_claim for auditable retry",
        "report_required": True,
    })
    return True


def reconcile_task_states() -> list[str]:
    """Detect claimed/running tasks that are not making real progress."""
    changed = []
    for task_id, task in latest_task_states().items():
        if task.get("status") not in {"claimed", "running"}:
            continue
        if task_has_result(task_id) or task_has_evidence(task_id):
            continue
        params = task.get("params") or {}
        try:
            task_min_survival = int(params.get("task_min_survival_seconds") or task.get("task_min_survival_seconds") or 0)
        except (TypeError, ValueError):
            task_min_survival = 0
        stale_threshold = max(STALE_CLAIM_SECONDS, task_min_survival)
        if task_age_seconds(task) < stale_threshold:
            continue
        if mark_task_stale_claim(task, f"claimed/running exceeded {stale_threshold}s without evidence/result"):
            changed.append(task_id)
    return changed


def stale_event_id_for(node_id: str, current_task: str, status: str) -> str:
    raw = f"{node_id}|{current_task}|{status or 'unknown'}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def latest_current_task_release(node_id: str, task_id: str) -> dict:
    latest = {}
    latest_ts = None
    for record in read_jsonl(WORKER_STATE_LEDGER, limit=0):
        if record.get("node_id") != node_id or record.get("task_id") != task_id:
            continue
        if record.get("event") not in {"stale_current_task_recovered", "current_task_released"}:
            continue
        ts = parse_iso(record.get("timestamp") or "")
        if ts and (latest_ts is None or ts >= latest_ts):
            latest_ts = ts
            latest = record
    return latest


def write_recovery_evidence(node_id: str, task_id: str, payload: dict) -> dict:
    timestamp = now_iso()
    content = dict(payload)
    content.update({
        "event": "stale_current_task_recovery",
        "node_id": node_id,
        "task_id": task_id,
        "created_at": timestamp,
        "evidence_type": "stale_current_task_recovery",
    })
    content_bytes = json.dumps(content, ensure_ascii=False, indent=2).encode("utf-8")
    content_sha256 = hashlib.sha256(content_bytes).hexdigest()
    safe_name = f"{timestamp[:19].replace(':', '-')}_{node_id}_stale_current_task_{task_id}.json"
    safe_name = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in safe_name)
    dest = EVIDENCE_INBOX / safe_name
    atomic_write_bytes(dest, content_bytes)
    record = {
        "event": "evidence_upload",
        "node_id": node_id,
        "task_id": task_id,
        "evidence_type": "stale_current_task_recovery",
        "filename": dest.name,
        "stored_as": dest.name,
        "size_bytes": len(content_bytes),
        "content_sha256": content_sha256,
        "timestamp": timestamp,
        "source": "cloud-hub-api",
    }
    append_jsonl(EVIDENCE_INDEX, record)
    return record


def recover_stale_current_task_if_needed(node_id: str, state: dict | None = None) -> dict | None:
    state = state or worker_state_info(node_id)
    current_task = state.get("raw_current_task") or state.get("current_task") or ""
    if not current_task:
        return None
    if state.get("stale_current_task_recovered"):
        return None

    task_state = latest_task_states().get(current_task, {})
    task_type = str(task_state.get("task_type") or "").lower().replace("_", "-")
    normalized_type = str(task_state.get("task_type") or "").lower().replace("-", "_")
    since_text = task_state.get("running_at") or task_state.get("claimed_at") or task_state.get("timestamp") or state.get("last_heartbeat")
    since_dt = parse_iso(since_text)
    if not since_dt:
        return None
    age_seconds = max(0.0, (datetime.now(timezone.utc) - since_dt).total_seconds())
    if age_seconds < STALE_CURRENT_TASK_SECONDS:
        return None

    latest_result = latest_result_time(current_task)
    latest_evidence = latest_evidence_time(current_task)
    result_after_start = bool(latest_result and latest_result >= since_dt)
    evidence_after_start = bool(latest_evidence and latest_evidence >= since_dt)
    has_prior_success = bool(task_latest_result(current_task).get("status") == "success" or task_has_evidence(current_task))

    # Conservative release: install tasks are idempotent and have already been
    # accepted before. Do not release long-running data/backtest work here.
    release_allowed = normalized_type in INSTALL_TASK_TYPES or (has_prior_success and "install" in normalized_type)
    if not release_allowed or result_after_start or evidence_after_start:
        return None

    release_id = uuid.uuid4().hex[:12]
    reason = (
        f"current_task {current_task} exceeded {STALE_CURRENT_TASK_SECONDS}s without new evidence/result; "
        "install task already has prior evidence/result and is treated as stale residual"
    )
    evidence = write_recovery_evidence(node_id, current_task, {
        "release_id": release_id,
        "reason": reason,
        "current_task": current_task,
        "current_task_type": task_state.get("task_type"),
        "current_task_status": task_state.get("status"),
        "age_seconds": age_seconds,
        "threshold_seconds": STALE_CURRENT_TASK_SECONDS,
        "result_after_start": result_after_start,
        "evidence_after_start": evidence_after_start,
        "latest_result_time": latest_result.isoformat() if latest_result else "",
        "latest_evidence_time": latest_evidence.isoformat() if latest_evidence else "",
        "heartbeat_ok": state.get("heartbeat_ok"),
        "process_visibility": "hub_cannot_inspect_local_child_process; release limited to idempotent install residual with prior success evidence",
        "stale_current_task_recovered": True,
        "can_claim_task": True,
    })

    update = dict(task_state) if task_state else {"task_id": current_task}
    update.update({
        "event": "task_lifecycle",
        "timestamp": now_iso(),
        "task_id": current_task,
        "status": "stale_current_task",
        "result_status": "stale_current_task_recovered",
        "previous_status": task_state.get("status"),
        "stale_at": now_iso(),
        "stale_reason": reason,
        "recovery_evidence": evidence.get("stored_as"),
    })
    append_jsonl(TASKS_LEDGER, update)
    record = {
        "event": "stale_current_task_recovered",
        "timestamp": now_iso(),
        "node_id": node_id,
        "task_id": current_task,
        "release_id": release_id,
        "worker_status": "idle",
        "current_task": "",
        "raw_current_task": current_task,
        "can_claim_task": True,
        "stale_current_task_recovered": True,
        "stale_reason": reason,
        "recovery_evidence": evidence.get("stored_as"),
        "current_task_cleanup_owner": "stale_recovery",
    }
    append_jsonl(WORKER_STATE_LEDGER, record)
    return record


def latest_completed_reset_by_event(node_id: str) -> dict[str, dict]:
    completed: dict[str, dict] = {}
    for record in read_jsonl(WORKER_STATE_LEDGER, limit=0):
        if record.get("node_id") != node_id:
            continue
        if record.get("event") == "worker_state_reset_completed" or record.get("state_reset_completed") is True:
            event_id = record.get("stale_event_id")
            if event_id:
                completed[event_id] = record
    return completed


def worker_state_info(node_id: str) -> dict:
    node = latest_node_record(node_id)
    raw_current_task = node.get("current_task") or ""
    release_record = latest_current_task_release(node_id, raw_current_task) if raw_current_task else {}
    current_task = "" if release_record else raw_current_task
    task_state = latest_task_states().get(raw_current_task, {}) if raw_current_task else {}
    status = task_state.get("status")
    task_type = str(task_state.get("task_type") or "").lower().replace("-", "_")
    is_maintenance_current = task_type in MAINTENANCE_TASK_TYPES
    raw_status = node.get("status") or node.get("current_mode") or ""
    worker_status = "idle" if not current_task else (raw_status or "busy")
    heartbeat_ok = bool(node.get("timestamp") or node.get("last_seen"))
    event_id = stale_event_id_for(node_id, raw_current_task, status or "unknown") if raw_current_task else ""
    completed_resets = latest_completed_reset_by_event(node_id)
    reset_completed = bool(event_id and event_id in completed_resets)
    state_stale = bool(current_task and status in STATE_STALE_TASK_STATUSES and not is_maintenance_current and not reset_completed)
    can_claim_task = bool(heartbeat_ok and not current_task and not state_stale)
    return {
        "node_id": node_id,
        "worker_status": worker_status,
        "current_task": current_task,
        "raw_current_task": raw_current_task,
        "current_task_status": status or "none",
        "current_task_type": task_type or "none",
        "maintenance_current_task": is_maintenance_current,
        "last_heartbeat": node.get("timestamp") or node.get("last_seen") or "",
        "worker_version": node.get("worker_version") or "unknown",
        "state_stale": state_stale,
        "worker_state_stale": state_stale,
        "state_reset_completed": reset_completed,
        "last_state_reset_at": completed_resets.get(event_id, {}).get("last_state_reset_at", ""),
        "reset_generation_id": completed_resets.get(event_id, {}).get("reset_generation_id", ""),
        "stale_event_id": event_id,
        "heartbeat_ok": heartbeat_ok,
        "can_claim_task": can_claim_task,
        "raw_worker_status": raw_status,
        "stale_current_task_recovered": bool(release_record),
        "current_task_release_id": release_record.get("release_id", ""),
        "current_task_recovery_evidence": release_record.get("recovery_evidence", ""),
    }


def record_worker_state(node_id: str, state: dict, reason: str):
    record = dict(state)
    record.update({"event": "worker_state", "timestamp": now_iso(), "reason": reason})
    append_jsonl(WORKER_STATE_LEDGER, record)


def record_state_reset_completed(node_id: str, task_id: str, stale_event_id: str, reset_generation_id: str, reset_action: str = "cleaned"):
    append_jsonl(WORKER_STATE_LEDGER, {
        "event": "worker_state_reset_completed",
        "timestamp": now_iso(),
        "node_id": node_id,
        "task_id": task_id,
        "worker_state_stale": False,
        "state_stale": False,
        "state_reset_completed": True,
        "last_state_reset_at": now_iso(),
        "reset_generation_id": reset_generation_id,
        "stale_event_id": stale_event_id,
        "reset_action": reset_action,
        "worker_status": "idle",
        "current_task": "",
        "can_claim_task": True,
    })


def archive_orphan_worker_state_reset_tasks(node_id: str, state: dict) -> list[str]:
    """Supersede reset tasks that no longer match the worker's stale event.

    Old pending reset rows are otherwise unclaimable and can be counted as
    manual/recovery work, starving daemon freshness recovery.
    """
    archived: list[str] = []
    current_event_id = state.get("stale_event_id") or ""
    state_stale = bool(state.get("state_stale"))
    for task_id, task in latest_task_states().items():
        if task.get("target_node") != node_id:
            continue
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        if task_type not in {"worker_state_reset", "state_reset", "clear_stale_task"}:
            continue
        if task.get("status") not in {"pending", "claimed", "running"}:
            continue
        task_event_id = task.get("stale_event_id") or (task.get("params") or {}).get("stale_event_id") or ""
        if state_stale and task_event_id == current_event_id:
            continue
        update = dict(task)
        update.update({
            "event": "task_lifecycle",
            "timestamp": now_iso(),
            "status": "superseded",
            "previous_status": task.get("status"),
            "result_status": "orphan_worker_state_reset_superseded",
            "superseded_reason": "worker no longer has matching state_stale/stale_event_id; reset task is unclaimable and must not block freshness recovery",
            "superseded_by": "archive_orphan_worker_state_reset_tasks",
        })
        append_jsonl(TASKS_LEDGER, update)
        archived.append(task_id)
    if archived:
        append_jsonl(FAILURE_PATTERNS_LEDGER, {
            "event": "failure_pattern_observed",
            "timestamp": now_iso(),
            "pattern_name": "orphan_worker_state_reset_pending_blocks_task_generation",
            "node_id": node_id,
            "root_cause": "old worker_state_reset pending row remained after stale_event changed or cleared",
            "archived_task_ids": archived,
            "immunity_rule": "archive reset tasks whose stale_event_id no longer matches active worker_state_stale before claim/generation",
            "status": "resolved",
        })
    return archived


def ensure_worker_state_reset_task(node_id: str, reason: str, state: dict | None = None):
    state = state or worker_state_info(node_id)
    if not state.get("state_stale"):
        return None
    stale_event_id = state.get("stale_event_id") or stale_event_id_for(node_id, state.get("current_task", ""), state.get("current_task_status", "unknown"))
    if stale_event_id in latest_completed_reset_by_event(node_id):
        return None
    states = latest_task_states()
    for task_id, task in states.items():
        if task.get("target_node") != node_id:
            continue
        if task.get("task_type") not in {"worker_state_reset", "state_reset", "clear_stale_task"}:
            continue
        if task.get("stale_event_id") == stale_event_id or (task.get("params") or {}).get("stale_event_id") == stale_event_id:
            if task.get("status") in {"pending", "claimed", "running", "completed"}:
                return task_id
    task_id = next_task_id(f"worker-state-reset-{node_id}-001", states)
    reset_generation_id = uuid.uuid4().hex[:12]
    params = {
        "target_node": node_id,
        "mode": "light",
        "require_worker_version": "1.1.11",
        "required_capabilities": ["worker_state_reset", "reset_not_needed_guard", "state_reset_event_dedupe"],
        "enforce_capabilities": True,
        "reason": reason,
        "stale_event_id": stale_event_id,
        "reset_generation_id": reset_generation_id,
        "stale_current_task": state.get("current_task", ""),
        "stale_current_task_status": state.get("current_task_status", "unknown"),
        "preserve": ["config", "logs", "evidence", "freqtrade"],
    }
    append_jsonl(TASKS_LEDGER, {
        "event": "task_created",
        "timestamp": now_iso(),
        "created_at": now_iso(),
        "task_id": task_id,
        "target_node": node_id,
        "task_type": "worker_state_reset",
        "mode": "light",
        "status": "pending",
        "dispatch_policy": "maintenance_first_once_per_stale_event",
        "stale_event_id": stale_event_id,
        "reset_generation_id": reset_generation_id,
        "params": params,
        "reason": reason,
    })
    return task_id

def create_retry_tasks_after_state_reset(node_id: str):
    states = latest_task_states()
    created = []
    for task_id, task in list(states.items()):
        if task.get("target_node") != node_id:
            continue
        if task.get("status") != "stale_claim" or task.get("superseded_by"):
            continue
        if task.get("task_type") in MAINTENANCE_TASK_TYPES:
            continue
        retry_id = next_retry_id(task_id, states)
        retry_task = dict(task)
        retry_task.update({"event": "task_created", "timestamp": now_iso(), "created_at": now_iso(), "task_id": retry_id, "status": "pending", "retry_of": task_id, "retry_reason": "stale_claim_after_worker_state_reset"})
        for k in ["claimed_by", "claimed_at", "running_by", "running_at", "completed_by", "completed_at", "result_status", "previous_status", "stale_at", "stale_reason", "superseded_by"]:
            retry_task.pop(k, None)
        append_jsonl(TASKS_LEDGER, retry_task)
        states[retry_id] = retry_task
        created.append(retry_id)
    return created


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    record_api_error("unhandled", exc, {"path": str(request.url.path), "method": request.method})
    return JSONResponse(status_code=500, content={"status": "error", "error": "internal_error", "message": str(exc)[:200], "path": str(request.url.path), "time": now_iso()})

# ── GET /health ──────────────────────────────────────────

@app.get("/health")
def health():
    """无需认证的健康检查。"""
    return {
        "status": "ok",
        "service": "cloud-hub-api",
        "version": VERSION,
        "time": now_iso(),
        "uptime_seconds": round(time.time() - START_TIME, 1),
    }


START_TIME = time.time()


# ── POST /api/node/register ──────────────────────────────

@app.post("/api/node/register")
def node_register(body: NodeRegisterRequest, auth: str = Depends(auth_required)):
    record = {
        "event": "node_register",
        "node_id": body.node_id,
        "hostname": body.hostname,
        "os": body.os,
        "cpu_cores": body.cpu_cores,
        "memory_gb": body.memory_gb,
        "worker_version": body.worker_version,
        "package_hash": body.package_hash,
        "capabilities": body.capabilities,
        "supported_task_types": body.supported_task_types,
        "timestamp": now_iso(),
    }
    append_jsonl(LEDGERS_DIR / "nodes.jsonl", record)
    return {"status": "registered", "node_id": body.node_id}


# ── POST /api/node/heartbeat ─────────────────────────────

@app.post("/api/node/heartbeat")
def node_heartbeat(body: HeartbeatRequest, auth: str = Depends(auth_required)):
    record = {
        "event": "heartbeat",
        "node_id": body.node_id,
        "status": body.status,
        "cpu_percent": body.cpu_percent,
        "memory_used_gb": body.memory_used_gb,
        "disk_free_gb": body.disk_free_gb,
        "worker_version": body.worker_version,
        "package_hash": body.package_hash,
        "capabilities": body.capabilities,
        "supported_task_types": body.supported_task_types,
        "current_mode": body.current_mode or body.status,
        "current_task": body.current_task,
        "last_seen": body.last_seen or now_iso(),
        "timestamp": now_iso(),
    }
    append_jsonl(LEDGERS_DIR / "heartbeats.jsonl", record)
    state = worker_state_info(body.node_id)
    recovered = recover_stale_current_task_if_needed(body.node_id, state)
    if recovered:
        state = worker_state_info(body.node_id)
    archive_orphan_worker_state_reset_tasks(body.node_id, state)
    if state.get("state_stale"):
        record_worker_state(body.node_id, state, "heartbeat current_task is stale")
        ensure_worker_state_reset_task(body.node_id, f"heartbeat stale current_task={state.get('current_task')} status={state.get('current_task_status')}", state)
    return {
        "status": "ack",
        "node_id": body.node_id,
        "worker_state_stale": state.get("state_stale", False),
        "stale_current_task_recovered": bool(recovered or state.get("stale_current_task_recovered")),
        "can_claim_task": state.get("can_claim_task", False),
    }


# ── POST /api/task/claim ─────────────────────────────────

@app.post("/api/task/claim")
def task_claim(body: TaskClaimRequest, auth: str = Depends(auth_required)):
    # Keep the append-only ledgers reconciled before assigning work. This makes
    # stale claimed/running rows self-healing instead of permanently blocking
    # newer tasks.
    stale_tasks = reconcile_task_states()
    state = worker_state_info(body.node_id)
    recovered = recover_stale_current_task_if_needed(body.node_id, state)
    if recovered:
        state = worker_state_info(body.node_id)
    orphan_resets_archived = archive_orphan_worker_state_reset_tasks(body.node_id, state)
    if state.get("state_stale"):
        record_worker_state(body.node_id, state, "heartbeat current_task points to terminal/stale task")
        ensure_worker_state_reset_task(body.node_id, f"state_stale current_task={state.get('current_task')} status={state.get('current_task_status')}", state)
    elif state.get("current_task"):
        return {
            "status": "no_task",
            "message": "worker_busy_current_task",
            "current_task": state.get("current_task"),
            "raw_current_task": state.get("raw_current_task"),
            "current_task_status": state.get("current_task_status"),
            "worker_state_stale": False,
            "stale_current_task_recovered": state.get("stale_current_task_recovered", False),
            "stale_tasks_reconciled": stale_tasks,
            "orphan_resets_archived": orphan_resets_archived,
        }

    identity = worker_identity_status(body.node_id)
    if body.node_id.startswith("local-") and not identity.get("ok"):
        append_jsonl(FAILURE_PATTERNS_LEDGER, {
            "event": "failure_pattern_observed",
            "timestamp": now_iso(),
            "pattern_name": "worker_identity_governance_quarantine",
            "node_id": body.node_id,
            "root_cause": "worker node_id does not match hub-side governance binding",
            "identity_status": identity.get("identity_status"),
            "bound_hostname": identity.get("bound_hostname"),
            "current_hostname": identity.get("current_hostname"),
            "immunity_rule": "block task claim until node_id/hostname governance binding matches",
            "status": "active" if identity.get("identity_status") != "matched" else "resolved",
        })
        return {
            "status": "no_task",
            "message": "worker_identity_quarantine",
            "identity_status": identity.get("identity_status"),
            "bound_hostname": identity.get("bound_hostname"),
            "current_hostname": identity.get("current_hostname"),
            "governance_mode": identity.get("governance_mode"),
            "can_claim_task": False,
            "stale_tasks_reconciled": stale_tasks,
            "worker_state_stale": state.get("state_stale", False),
            "orphan_resets_archived": orphan_resets_archived,
        }

    latest = latest_task_states()
    # Pick the next claimable task by governance priority, not by the first
    # historical ledger line. This prevents old daemon waterline tasks from
    # blocking self_update/manual/experiment work after a worker restarts.
    def claim_sort_key(item):
        task_id, task = item
        params = task.get("params") or {}
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        if task_type == "worker_state_reset":
            task_rank = 0
        elif task_type == "worker_self_update":
            task_rank = 1
        else:
            task_rank = 2
        source = params.get("task_source") or task.get("task_source") or "daemon"
        source_rank = {
            "manual": 0,
            "experiment": 1,
            "freqai": 1,
            "recovery": 2,
            "daemon": 3,
        }.get(str(source), 4)
        try:
            priority = int(task.get("priority") or params.get("priority") or 0)
        except (TypeError, ValueError):
            priority = 0
        created = task.get("created_at") or task.get("timestamp") or ""
        return (task_rank, -priority, source_rank, created, task_id)

    pending_candidates = sorted(
        (
            (task_id, task)
            for task_id, task in latest.items()
            if task.get("status") == "pending" and task_matches_worker(task, body.node_id)
        ),
        key=claim_sort_key,
    )

    for task_id, task in pending_candidates:
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        if task_type == "worker_state_reset":
            task_event_id = task.get("stale_event_id") or (task.get("params") or {}).get("stale_event_id")
            if not state.get("state_stale") or (task_event_id and task_event_id != state.get("stale_event_id")):
                continue
        if state.get("state_stale") and task_type not in MAINTENANCE_TASK_TYPES:
            continue
        version_ok, version_reason = task_worker_version_state(task, body.node_id)
        capability_ok, capability_reason = task_capability_state(task, body.node_id)
        if not version_ok or not capability_ok:
            mark_task_need_worker_upgrade(task, body.node_id, version_reason if not version_ok else capability_reason)
            continue
        if not task_dependencies_met(task, latest):
            continue

        claim_time = now_iso()
        claimed = dict(task)
        claimed.update({
            "event": "task_lifecycle",
            "timestamp": claim_time,
            "status": "claimed",
            "claimed_by": body.node_id,
            "claimed_at": claim_time,
            "stale_checked_at": claim_time,
        })
        append_jsonl(TASKS_LEDGER, claimed)

        running = dict(claimed)
        running.update({
            "event": "task_lifecycle",
            "timestamp": claim_time,
            "status": "running",
            "running_by": body.node_id,
            "running_at": claim_time,
        })
        append_jsonl(TASKS_LEDGER, running)

        return {
            "status": "claimed",
            "task": {
                "task_id": running.get("task_id"),
                "task_type": running.get("task_type"),
                "params": running.get("params", {}),
                "target_node": running.get("target_node") or running.get("params", {}).get("target_node"),
                "created_at": running.get("created_at") or running.get("timestamp"),
            },
            "stale_tasks_reconciled": stale_tasks,
            "worker_state_stale": state.get("state_stale", False),
            "orphan_resets_archived": orphan_resets_archived,
        }
    return {"status": "no_task", "message": "No pending tasks available", "stale_tasks_reconciled": stale_tasks, "worker_state_stale": state.get("state_stale", False), "orphan_resets_archived": orphan_resets_archived}

# ── POST /api/task/result ────────────────────────────────

@app.post("/api/task/result")
def task_result(body: TaskResultRequest, auth: str = Depends(auth_required)):
    details_hash = result_details_hash(body.details)
    existing = find_existing_result(body.node_id, body.task_id, body.status, body.summary, details_hash)
    if existing:
        return {"status": "received", "task_id": body.task_id, "idempotent": True, "task_status": latest_task_states().get(body.task_id, {}).get("status", "unknown")}
    try:
        record = {
            "event": "task_result",
            "node_id": body.node_id,
            "task_id": body.task_id,
            "status": body.status,
            "summary": body.summary,
            "details": body.details,
            "details_hash": details_hash,
            "timestamp": now_iso(),
        }
        append_jsonl(RESULTS_LEDGER, record)

        current = latest_task_states().get(body.task_id, {})
        unknown_handler = "unknown type" in body.summary.lower() and ("acknowledged" in body.summary.lower() or "no handler" in body.summary.lower())
        result_status = "worker_version_mismatch" if unknown_handler else body.status
        if unknown_handler:
            lifecycle_status = "need_worker_upgrade"
        elif result_status == "success":
            lifecycle_status = "completed"
        else:
            lifecycle_status = result_status
        task_update = dict(current) if current else {"task_id": body.task_id}
        task_update.update({
            "event": "task_lifecycle",
            "timestamp": now_iso(),
            "task_id": body.task_id,
            "status": lifecycle_status,
            "result_status": result_status,
            "completed_by": body.node_id,
            "completed_at": now_iso(),
            "result_summary": body.summary,
            "result_details_hash": details_hash,
            "has_evidence": task_has_evidence(body.task_id),
        })
        retry_tasks = []
        task_type = current.get("task_type")
        if unknown_handler:
            task_update["failure_reason"] = "worker_version_mismatch"
            task_update["retry_after_worker_upgrade"] = True
            ensure_worker_upgrade_task(body.node_id, "Unknown task type reported by worker; upgrade required before retry")
        if task_type == "worker_state_reset" and result_status == "success":
            stale_event_id = current.get("stale_event_id") or (current.get("params") or {}).get("stale_event_id") or body.details.get("stale_event_id", "")
            reset_generation_id = current.get("reset_generation_id") or (current.get("params") or {}).get("reset_generation_id") or body.details.get("reset_generation_id", uuid.uuid4().hex[:12])
            reset_action = body.details.get("reset_action", "cleaned")
            if stale_event_id:
                task_update["state_reset_completed"] = True
                task_update["last_state_reset_at"] = now_iso()
                task_update["reset_generation_id"] = reset_generation_id
                task_update["stale_event_id"] = stale_event_id
                record_state_reset_completed(body.node_id, body.task_id, stale_event_id, reset_generation_id, reset_action)
        append_jsonl(TASKS_LEDGER, task_update)
        if task_type == "worker_self_update" and result_status == "success":
            supersede_other_self_update_tasks(body.node_id, body.task_id, "worker_self_update completed; older active update tasks superseded")
            retry_tasks = create_retry_tasks_after_upgrade(body.node_id)
        if task_type == "worker_state_reset" and result_status == "success":
            retry_tasks = create_retry_tasks_after_state_reset(body.node_id)
        return {"status": "received", "task_id": body.task_id, "task_status": lifecycle_status, "retry_tasks_created": retry_tasks, "idempotent": False}
    except HTTPException:
        raise
    except Exception as exc:
        record_api_error("/api/task/result", exc, {"node_id": body.node_id, "task_id": body.task_id, "status": body.status})
        raise HTTPException(status_code=500, detail={"error": "task_result_write_failed", "message": str(exc)[:200], "task_id": body.task_id})

# ── POST /api/evidence/upload ────────────────────────────

@app.post("/api/evidence/upload")
async def evidence_upload(
    node_id: str = Header(...),
    task_id: str = Header(default=""),
    evidence_type: str = Header(default="generic"),
    file: UploadFile = File(...),
    auth: str = Depends(auth_required),
):
    try:
        content = await file.read()
        content_sha256 = hashlib.sha256(content).hexdigest()
        existing = find_existing_evidence(node_id, task_id, file.filename, content_sha256)
        if existing:
            return {"status": "stored", "file_id": existing.get("stored_as"), "size_bytes": existing.get("size_bytes", len(content)), "idempotent": True, "content_sha256": content_sha256}

        file_hash = hashlib.sha256((file.filename + str(time.time()) + content_sha256).encode()).hexdigest()[:12]
        safe_name = f"{now_iso()[:19].replace(':', '-')}_{node_id}_{file_hash}_{file.filename}"
        dest = EVIDENCE_INBOX / safe_name
        atomic_write_bytes(dest, content)

        index_record = {
            "event": "evidence_upload",
            "node_id": node_id,
            "task_id": task_id,
            "evidence_type": evidence_type,
            "filename": file.filename,
            "stored_as": str(dest.name),
            "size_bytes": len(content),
            "content_sha256": content_sha256,
            "timestamp": now_iso(),
        }
        append_jsonl(EVIDENCE_INDEX, index_record)

        return {
            "status": "stored",
            "file_id": dest.name,
            "size_bytes": len(content),
            "content_sha256": content_sha256,
            "idempotent": False,
        }
    except HTTPException:
        raise
    except Exception as exc:
        record_api_error("/api/evidence/upload", exc, {"node_id": node_id, "task_id": task_id, "filename": getattr(file, "filename", "")})
        raise HTTPException(status_code=500, detail={"error": "evidence_upload_failed", "message": str(exc)[:200], "task_id": task_id})

# ── GET /api/package/{filename} ─────────────────────────

@app.get("/api/package/{filename}")
def package_download(filename: str):
    """Unauthenticated read-only package and manifest download for local worker onboarding."""
    requested = Path(filename)
    if requested.name != filename:
        raise HTTPException(status_code=400, detail="Invalid package filename")
    if filename.endswith(".zip"):
        media_type = "application/zip"
    elif filename == "local-worker-client_windows_v1_manifest.json":
        media_type = "application/json"
    else:
        raise HTTPException(status_code=400, detail="Invalid package filename")
    package_path = PACKAGE_DIR / filename
    if not package_path.exists() or not package_path.is_file():
        raise HTTPException(status_code=404, detail="Package not found")
    return FileResponse(package_path, media_type=media_type, filename=filename)


# ── GET /api/admin/summary ───────────────────────────────

@app.get("/api/admin/summary")
def admin_summary(auth: str = Depends(auth_required)):
    nodes = read_jsonl(LEDGERS_DIR / "nodes.jsonl")
    heartbeats = read_jsonl(LEDGERS_DIR / "heartbeats.jsonl")
    tasks = list(latest_task_states().values())
    results = read_jsonl(LEDGERS_DIR / "results.jsonl")

    # 最近心跳按 node 去重
    latest_heartbeats = {}
    for h in heartbeats:
        nid = h.get("node_id")
        if nid not in latest_heartbeats or h["timestamp"] > latest_heartbeats[nid]["timestamp"]:
            latest_heartbeats[nid] = h

    worker_status = []
    for n in nodes:
        nid = n["node_id"]
        hb = latest_heartbeats.get(nid)
        worker_status.append({
            "node_id": nid,
            "hostname": n.get("hostname"),
            "registered_at": n.get("timestamp"),
            "last_heartbeat": hb.get("timestamp") if hb else None,
            "last_status": hb.get("status") if hb else "unknown",
        })

    return {
        "service": "cloud-hub-api",
        "version": VERSION,
        "workers_registered": len(nodes),
        "workers_online": sum(1 for w in worker_status if w["last_status"] == "idle"),
        "tasks_pending": sum(1 for t in tasks if t.get("status") == "pending"),
        "tasks_claimed": sum(1 for t in tasks if t.get("status") == "claimed"),
        "tasks_running": sum(1 for t in tasks if t.get("status") == "running"),
        "results_total": len(results),
        "evidence_files": len(list(EVIDENCE_INBOX.iterdir())) if EVIDENCE_INBOX.exists() else 0,
        "worker_details": worker_status,
        "timestamp": now_iso(),
    }


# ── Startup log ──────────────────────────────────────────

@app.on_event("startup")
def startup():
    print(f"[cloud-hub-api] Starting V{VERSION} on {API_HOST}:{API_PORT}")
    print(f"[cloud-hub-api] Ledgers: {LEDGERS_DIR}")
    print(f"[cloud-hub-api] Evidence: {EVIDENCE_INBOX}")
    if WORKER_API_TOKEN:
        print(f"[cloud-hub-api] Auth: enabled (token [SET])")
    else:
        print(f"[cloud-hub-api] Auth: DISABLED — set WORKER_API_TOKEN in .env")


# ── Main ─────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=API_HOST, port=API_PORT, log_level="info")
