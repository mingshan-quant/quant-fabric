"""
cloud-hub-api V1 — 分布式量化协作组 云端中枢 API
=================================================
提供 worker 注册、心跳、任务领取、结果提交、证据上传 等基础能力。

数据层: V8 事务命令日志与 append-only JSONL 投影（14_ledgers/）
证据层: 文件上传至 03_evidence/inbox/
"""
# LEDGER_READER_MODE: bounded_tail

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import stat
import sqlite3
import sys
import time
import traceback
import uuid
import fcntl
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, Header, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse, Response
from pydantic import BaseModel, Field

# ── Config ──────────────────────────────────────────────

PROJECT_ROOT = Path(os.environ.get("QUANT_FABRIC_ROOT", "/opt/quant-fabric"))
sys.path.insert(0, str(PROJECT_ROOT / "10_scripts"))
from worker_dispatch_gate import classify_task_risk, evaluate_worker_dispatch
from producer_attestation import build_producer_attestation
from v8_canonical_kernel import (
    CORE_LEDGER_NAMES as V8_CORE_LEDGER_NAMES,
    project_pending as v8_project_pending,
    status as v8_kernel_status,
    submit_command as v8_submit_command,
    submit_single_projection as v8_submit_single_projection,
)

LEDGERS_DIR = PROJECT_ROOT / "14_ledgers"
EVIDENCE_INBOX = PROJECT_ROOT / "03_evidence" / "inbox"
PACKAGE_DIR = PROJECT_ROOT / "11_packages"
RESEARCH_ARTIFACT_DIR = PACKAGE_DIR / "research_artifacts"
REGISTRY_DIR = PROJECT_ROOT / "01_registry"
TASKS_LEDGER = LEDGERS_DIR / "tasks.jsonl"
LEGACY_TASKS_LEDGER = PROJECT_ROOT / "02_tasks" / "tasks.jsonl"
READ_LEGACY_TASKS = os.environ.get("CLOUD_HUB_READ_LEGACY_TASKS", "0") == "1"
RESULTS_LEDGER = LEDGERS_DIR / "results.jsonl"
EVIDENCE_INDEX = LEDGERS_DIR / "evidence_index.jsonl"
NODES_LEDGER = LEDGERS_DIR / "nodes.jsonl"
HEARTBEATS_LEDGER = LEDGERS_DIR / "heartbeats.jsonl"
WORKER_STATE_LEDGER = LEDGERS_DIR / "worker_state.jsonl"
API_ERRORS_LEDGER = LEDGERS_DIR / "api_errors.jsonl"
TASK_GENERATION_LEDGER = LEDGERS_DIR / "task_generation.jsonl"
FAILURE_PATTERNS_LEDGER = LEDGERS_DIR / "failure_patterns.jsonl"
CREDENTIAL_INCIDENTS_LEDGER = LEDGERS_DIR / "credential_incidents.jsonl"
LATEST_NODE_STATE = LEDGERS_DIR / "latest_node_state.json"
LATEST_NODE_STATE_LOCK = LEDGERS_DIR / "latest_node_state.json.lock"
WORKER_UPGRADE_INTERVENTION_STATE = (
    LEDGERS_DIR / "worker_upgrade_intervention_state.json"
)
TASK_CLAIM_LOCK = LEDGERS_DIR / "task_claim.lock"
ASSET_HOT_LANE_STATE = LEDGERS_DIR / "asset_hot_lane_state.json"
STALE_CLAIM_SECONDS = int(os.environ.get("CLOUD_HUB_STALE_CLAIM_SECONDS", "900"))
STALE_CURRENT_TASK_SECONDS = int(os.environ.get("CLOUD_HUB_STALE_CURRENT_TASK_SECONDS", "600"))
HEARTBEAT_STALE_SECONDS = int(os.environ.get("CLOUD_HUB_HEARTBEAT_STALE_SECONDS", "180"))
TERMINAL_TASK_STATUSES = {"completed", "accepted", "failed", "superseded", "stale", "stale_claim", "need_worker_upgrade"}
STATE_STALE_TASK_STATUSES = {"completed", "accepted", "failed", "superseded", "stale", "stale_claim", "need_worker_upgrade", "partial"}
MAINTENANCE_TASK_TYPES = {"worker_self_update", "self_update", "worker_update", "upgrade_worker", "worker_state_reset", "state_reset", "clear_stale_task"}
INSTALL_TASK_TYPES = {"install_freqtrade_native_windows", "install_freqtrade", "install-freqtrade", "freqtrade_install"}
API_PORT = int(os.environ.get("CLOUD_HUB_API_PORT", "18080"))
API_HOST = os.environ.get("CLOUD_HUB_API_HOST", "0.0.0.0")
WORKER_API_TOKEN = os.environ.get("WORKER_API_TOKEN", "")
WORKER_BOOTSTRAP_TOKEN = os.environ.get("WORKER_BOOTSTRAP_TOKEN", "")
WORKER_BOOTSTRAP_TOKEN_ACCEPT = os.environ.get(
    "WORKER_BOOTSTRAP_TOKEN_ACCEPT", "1"
).strip().lower() in {"1", "true", "yes"}
WORKER_NODE_IDS = tuple(
    value.strip()
    for value in os.environ.get("WORKER_NODE_IDS", "local-01,local-02").split(",")
    if value.strip()
)
WORKER_NODE_TOKEN_CONTEXT = "quant-fabric/node-bound-worker-token/v1"
WORKER_PUBLIC_BASE_URL = os.environ.get(
    "WORKER_PUBLIC_BASE_URL", "http://47.239.19.85:18080"
).rstrip("/")
WORKER_HTTPS_BASE_URL = os.environ.get(
    "WORKER_HTTPS_BASE_URL", ""
).rstrip("/")
WORKER_CA_FILE = PACKAGE_DIR / "cloud_hub_worker_ca.pem"
WORKER_NODE_CREDENTIALS = Path(
    os.environ.get(
        "WORKER_NODE_CREDENTIALS_FILE",
        str(PROJECT_ROOT / "09_configs/cloud-hub-api/worker_node_credentials.json"),
    )
)
TOPOLOGY_POLICY = PROJECT_ROOT / "09_configs" / "quant_fabric_topology_v1.json"
WORKER_DERIVED_NODE_TOKEN_ACCEPT = os.environ.get(
    "WORKER_DERIVED_NODE_TOKEN_ACCEPT", "1"
).strip().lower() in {"1", "true", "yes"}
VERSION = "1.0.0"
# Fixed at module load, not reread from a possibly replaced deployment file.
API_LOADED_SOURCE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
RESULT_LOOKUP_TAIL_BYTES = int(os.environ.get("CLOUD_HUB_RESULT_LOOKUP_TAIL_BYTES", str(16 * 1024 * 1024)))

LEDGERS_DIR.mkdir(parents=True, exist_ok=True)
EVIDENCE_INBOX.mkdir(parents=True, exist_ok=True)
api_logger = logging.getLogger("cloud-hub-api")

_NODE_STATE_CACHE: dict[str, dict] = {}
_NODE_STATE_CACHE_STAT: tuple[int, int] | None = None
_RESULT_LATEST_CACHE: dict[str, dict] = {}
_RESULT_CACHE_STAT: tuple[int, int] | None = None
_RESULT_TASK_CACHE: dict[str, tuple[tuple[int, int], dict]] = {}
_EVIDENCE_LATEST_CACHE: dict[str, dict] = {}
_EVIDENCE_CACHE_STAT: tuple[int, int] | None = None
_WORKER_CREDENTIAL_CACHE: dict[str, dict] = {}
_WORKER_CREDENTIAL_CACHE_STAT: tuple[int, int] | None = None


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


def current_worker_manifest_identity_hash() -> str:
    manifest = current_worker_manifest()
    # The manifest does not carry a manifest_identity_hash field (identity is
    # derived externally), so hashing the full canonical content is stable.
    encoded = json.dumps(
        manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def worker_ca_sha256() -> str:
    try:
        return hashlib.sha256(WORKER_CA_FILE.read_bytes()).hexdigest()
    except OSError:
        return ""


def worker_credential_registry() -> dict[str, dict]:
    """Load only one-way node credential proofs from the root-only registry."""
    global _WORKER_CREDENTIAL_CACHE, _WORKER_CREDENTIAL_CACHE_STAT
    try:
        stat = WORKER_NODE_CREDENTIALS.stat()
        fingerprint = (stat.st_mtime_ns, stat.st_size)
        if fingerprint == _WORKER_CREDENTIAL_CACHE_STAT:
            return _WORKER_CREDENTIAL_CACHE
        payload = json.loads(WORKER_NODE_CREDENTIALS.read_text(encoding="utf-8"))
        nodes = payload.get("nodes") if isinstance(payload, dict) else {}
        normalized = {}
        if isinstance(nodes, dict):
            for node_id, record in nodes.items():
                if node_id not in active_worker_nodes() or not isinstance(record, dict):
                    continue
                token_sha256 = str(record.get("token_sha256") or "").lower()
                if len(token_sha256) != 64 or str(record.get("status") or "") != "active":
                    continue
                normalized[node_id] = {
                    "token_sha256": token_sha256,
                    "credential_id": str(record.get("credential_id") or token_sha256[:16]),
                    "status": str(record.get("status") or "pending"),
                }
        _WORKER_CREDENTIAL_CACHE = normalized
        _WORKER_CREDENTIAL_CACHE_STAT = fingerprint
    except (OSError, ValueError, TypeError):
        _WORKER_CREDENTIAL_CACHE = {}
        _WORKER_CREDENTIAL_CACHE_STAT = None
    return _WORKER_CREDENTIAL_CACHE


def active_worker_nodes() -> set[str]:
    """Read the one active topology instead of inheriting historical node IDs."""
    try:
        payload = json.loads(TOPOLOGY_POLICY.read_text(encoding="utf-8"))
        nodes = payload.get("active_worker_nodes") if isinstance(payload, dict) else []
        active = {str(node).strip() for node in nodes or [] if str(node).strip()}
        if active:
            return active
    except (OSError, ValueError, TypeError):
        pass
    return {node for node in WORKER_NODE_IDS if node == "local-01"}


def retired_worker_nodes() -> set[str]:
    """Read retired topology identities for current-snapshot audit metadata."""
    try:
        payload = json.loads(TOPOLOGY_POLICY.read_text(encoding="utf-8"))
        nodes = payload.get("retired_worker_nodes") if isinstance(payload, dict) else []
        return {str(node).strip() for node in nodes or [] if str(node).strip()}
    except (OSError, ValueError, TypeError):
        return set()


def write_worker_credential_registry(nodes: dict[str, dict]) -> None:
    """Persist hash-only active node credentials with one atomic authority file."""
    global _WORKER_CREDENTIAL_CACHE, _WORKER_CREDENTIAL_CACHE_STAT
    payload = {
        "schema_version": "worker_node_credentials_v2",
        "updated_at": now_iso(),
        "nodes": nodes,
    }
    atomic_write_bytes(
        WORKER_NODE_CREDENTIALS,
        (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )
    os.chmod(WORKER_NODE_CREDENTIALS, 0o600)
    _WORKER_CREDENTIAL_CACHE = {}
    _WORKER_CREDENTIAL_CACHE_STAT = None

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
    source_hash: str = Field(default="")
    runtime_source_hash: str = Field(default="")
    package_identity_status: str = Field(default="")
    manifest_identity_hash: str = Field(default="")
    runtime_instance_id: str = Field(default="")
    runtime_pid: int = Field(default=0)
    process_started_at: str = Field(default="")
    activation_nonce: str = Field(default="")
    startup_owner: str = Field(default="")
    capabilities: list[str] = Field(default_factory=list)
    supported_task_types: list[str] = Field(default_factory=list)


class NodeCredentialActivationRequest(NodeRegisterRequest):
    """Full runtime proof required before bootstrap credential promotion."""


def observed_worker_http_health(value):
    """Bounded producer diagnostic, never authority or readiness evidence."""
    if not isinstance(value, dict):
        return {"classification": "UNAVAILABLE", "authority": False}
    result = {"classification": "WORKER_REPORTED_NOT_INDEPENDENTLY_VERIFIED", "authority": False}
    for key in ("status", "last_success_at", "last_success_path", "last_failure_at",
                "last_failure_path", "last_failure_type", "last_failure"):
        item = value.get(key)
        if not isinstance(item, str):
            continue
        item = item[:500]
        if re.search(r"(?i)token|secret|password|authorization|api[_-]?key|bearer|https?://", item):
            item = "[REDACTED_DIAGNOSTIC]"
        result[key] = re.sub(r"[\x00-\x1f\x7f]", " ", item)
    count = value.get("consecutive_failures")
    if type(count) is int and 0 <= count <= 1000000:
        result["consecutive_failures"] = count
    return result


class HeartbeatRequest(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64)
    hostname: str = Field(default="", max_length=128)
    status: str = Field(default="idle")
    cpu_percent: float = Field(default=0.0)
    memory_used_gb: float = Field(default=0.0)
    disk_free_gb: float = Field(default=0.0)
    worker_version: str = Field(default="")
    package_hash: str = Field(default="")
    source_hash: str = Field(default="")
    runtime_source_hash: str = Field(default="")
    package_identity_status: str = Field(default="")
    manifest_identity_hash: str = Field(default="")
    runtime_instance_id: str = Field(default="")
    runtime_pid: int = Field(default=0)
    process_started_at: str = Field(default="")
    activation_nonce: str = Field(default="")
    startup_owner: str = Field(default="")
    capabilities: list[str] = Field(default_factory=list)
    supported_task_types: list[str] = Field(default_factory=list)
    current_mode: str = Field(default="")
    current_task: str = Field(default="")
    current_claim_id: str = Field(default="")
    lease_token: str = Field(default="")
    worker_generation: str = Field(default="")
    last_seen: str = Field(default="")
    hub_http_health: object = None
    deterministic_resources: Optional[dict] = None
    owned_leaf_native_sample: Optional[dict] = None


class DeterministicPreengineRequest(HeartbeatRequest):
    params_sha256: str = Field(...,pattern="^[0-9a-f]{64}$")
    execution_contract_version: Optional[str] = Field(default=None,max_length=128)
    leaf_source_sha256: Optional[str] = Field(default=None,pattern="^[0-9a-f]{64}$")


class DTaskInventoryRequest(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64)
    worker_generation: str = Field(..., min_length=1, max_length=128)
    runtime_source_hash: str = Field(..., pattern="^[0-9a-f]{64}$")
    retained_task_ids: list[str] = Field(default_factory=list, max_length=256)


class TaskClaimRequest(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64)
    worker_generation: str = Field(default="")
    runtime_source_hash: str = Field(default="")


class TaskResultRequest(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64)
    task_id: str = Field(..., min_length=3)
    status: str = Field(..., pattern="^(success|failed|partial)$")
    summary: str = Field(default="")
    details: dict = Field(default_factory=dict)
    claim_id: str = Field(default="")
    lease_token: str = Field(default="")
    worker_generation: str = Field(default="")


class EvidenceUploadRequest(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64)
    task_id: str = Field(default="")
    evidence_type: str = Field(default="generic")
    tags: list[str] = Field(default_factory=list)


# ── Auth ─────────────────────────────────────────────────

def derive_node_bound_token(master_token: str, node_id: str) -> str:
    """Derive a node-scoped credential without transporting a new secret."""
    message = f"{WORKER_NODE_TOKEN_CONTEXT}\0{node_id}".encode("utf-8")
    return hmac.new(master_token.encode("utf-8"), message, hashlib.sha256).hexdigest()


def credential_id(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]


def verify_token(authorization: Optional[str] = Header(None)) -> dict:
    """Authenticate Hub admin or one node-bound worker credential."""
    if not WORKER_API_TOKEN:
        return {"authenticated": False, "scope": "anonymous"}
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Invalid token")
    if hmac.compare_digest(token, WORKER_API_TOKEN):
        return {
            "authenticated": True,
            "scope": "hub_admin",
            "node_id": "",
            "credential_id": credential_id(token),
        }
    if (
        WORKER_BOOTSTRAP_TOKEN_ACCEPT
        and WORKER_BOOTSTRAP_TOKEN
        and hmac.compare_digest(token, WORKER_BOOTSTRAP_TOKEN)
    ):
        return {
            "authenticated": True,
            "scope": "bootstrap_shared",
            "node_id": "",
            "credential_id": credential_id(token),
        }
    token_sha256 = hashlib.sha256(token.encode("utf-8")).hexdigest()
    for node_id, record in worker_credential_registry().items():
        if hmac.compare_digest(token_sha256, record["token_sha256"]):
            return {
                "authenticated": True,
                "scope": "node_bound",
                "node_id": node_id,
                "credential_id": record["credential_id"],
            }
    if WORKER_DERIVED_NODE_TOKEN_ACCEPT:
        for node_id in WORKER_NODE_IDS:
            candidate = derive_node_bound_token(WORKER_API_TOKEN, node_id)
            if hmac.compare_digest(token, candidate):
                return {
                    "authenticated": True,
                    "scope": "node_bound_legacy",
                    "node_id": node_id,
                    "credential_id": credential_id(token),
                }
    raise HTTPException(status_code=401, detail="Invalid token")


def auth_required(auth: dict = Depends(verify_token)) -> dict:
    """需要有效 token 的依赖注入。"""
    if not auth.get("authenticated"):
        raise HTTPException(status_code=401, detail="Authentication required")
    return auth


def require_node_auth(auth: dict, node_id: str) -> dict:
    """Bind every worker mutation to its authenticated node identity."""
    if node_id not in WORKER_NODE_IDS:
        raise HTTPException(status_code=403, detail="Unknown worker node")
    scope = str(auth.get("scope") or "")
    if scope in {"node_bound", "node_bound_legacy"}:
        if auth.get("node_id") != node_id:
            raise HTTPException(status_code=403, detail="Credential is bound to another node")
        return auth
    if scope == "bootstrap_shared":
        return auth
    raise HTTPException(
        status_code=403,
        detail="Shared worker bootstrap credential is disabled",
    )


def require_secure_bootstrap_transport(request: Request, auth: dict) -> None:
    """A bootstrap bearer may never traverse the plaintext worker backend."""
    if auth.get("scope") == "bootstrap_shared" and request.url.scheme.lower() != "https":
        raise HTTPException(
            status_code=426,
            detail="Bootstrap credential requires pinned HTTPS transport",
        )


def require_admin_auth(auth: dict) -> dict:
    if auth.get("scope") != "hub_admin":
        raise HTTPException(status_code=403, detail="Hub admin credential required")
    return auth


def worker_auth_response(auth: dict, node_id: str) -> dict:
    scope = str(auth.get("scope") or "")
    return {
        "credential_scope": scope,
        "credential_id": auth.get("credential_id") or "",
        "credential_node_id": auth.get("node_id") or "",
        "node_token_migration_required": False,
        "node_token_derivation": None,
        "secure_transport": {
            "required": bool(WORKER_HTTPS_BASE_URL),
            "https_base_url": WORKER_HTTPS_BASE_URL,
            "ca_filename": WORKER_CA_FILE.name,
            "ca_sha256": worker_ca_sha256(),
        },
        "random_node_credential_required": scope == "bootstrap_shared",
        "node_credential_activation": (
            {
                "required": True,
                "endpoint": "/api/node/credential/activate",
                "transport": "https_pinned_ca",
                "lifecycle": "bootstrap_to_random_node_bound_v1",
            }
            if scope == "bootstrap_shared"
            else None
        ),
    }


# ── Helpers ──────────────────────────────────────────────

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_QUARANTINE_DIGEST_CACHE: dict[str, tuple[tuple[int, int], set[str]]] = {}


def quarantine_index_path(filepath: Path) -> Path:
    stem = filepath.name[:-6] if filepath.name.endswith(".jsonl") else filepath.stem
    return filepath.with_name(f"{stem}_quarantine_index.json")


def quarantine_digests(filepath: Path) -> set[str]:
    index_path = quarantine_index_path(filepath)
    if not index_path.exists():
        return set()
    try:
        stat = index_path.stat()
        key = (stat.st_mtime_ns, stat.st_size)
        cached = _QUARANTINE_DIGEST_CACHE.get(str(index_path))
        if cached and cached[0] == key:
            return cached[1]
        document = json.loads(index_path.read_text(encoding="utf-8"))
        digests = {
            str(item.get("line_sha256") or "").strip()
            for item in document.get("quarantined_lines", [])
            if isinstance(item, dict) and item.get("line_sha256")
        }
        _QUARANTINE_DIGEST_CACHE[str(index_path)] = (key, digests)
        return digests
    except Exception:
        return set()


def append_jsonl(filepath: Path, record: dict):
    """Append a JSONL row with an inter-process file lock and fsync.

    The Hub has multiple workers posting heartbeat/evidence/result at the same
    time. Locked append keeps the append-only ledgers durable and avoids partial
    writes during concurrent requests.
    """
    if (
        filepath.resolve().parent == LEDGERS_DIR.resolve()
        and filepath.name in V8_CORE_LEDGER_NAMES
    ):
        v8_submit_single_projection(
            filepath,
            record,
            root=PROJECT_ROOT,
            command_type="cloud_hub_api_ledger_append",
        )
        return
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
    quarantined = quarantine_digests(filepath)
    with open(filepath, encoding="utf-8", errors="replace") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            line_sha = hashlib.sha256(line.encode("utf-8")).hexdigest()
            if line_sha in quarantined:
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


def stat_key(filepath: Path) -> tuple[int, int]:
    if not filepath.exists():
        return (0, 0)
    stat = filepath.stat()
    return (stat.st_mtime_ns, stat.st_size)


def count_jsonl_lines(filepath: Path) -> int:
    if not filepath.exists():
        return 0
    count = 0
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            count += chunk.count(b"\n")
    return count


def read_jsonl_tail(filepath: Path, max_lines: int = 5000, max_bytes: int = 4 * 1024 * 1024) -> list[dict]:
    """Read recent JSONL rows without scanning large ledgers from the beginning."""
    if not filepath.exists():
        return []
    size = filepath.stat().st_size
    with open(filepath, "rb") as f:
        start = max(0, size - max_bytes)
        f.seek(start)
        data = f.read()
    lines = data.splitlines()
    if start > 0 and lines:
        lines = lines[1:]
    if max_lines and len(lines) > max_lines:
        lines = lines[-max_lines:]
    records: list[dict] = []
    quarantined = quarantine_digests(filepath)
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            continue
        if hashlib.sha256(stripped).hexdigest() in quarantined:
            continue
        try:
            record = json.loads(stripped.decode("utf-8", errors="replace"))
            if isinstance(record, str):
                record = json.loads(record)
            if isinstance(record, dict):
                records.append(record)
        except Exception:
            continue
    return records


def load_latest_node_state_file(max_bytes: int = 0) -> dict[str, dict]:
    try:
        if max_bytes:
            with LATEST_NODE_STATE.open("rb") as handle:
                raw = handle.read(max_bytes + 1)
            if len(raw) > max_bytes:
                return {}
            data = json.loads(raw)
        else:
            data = json.loads(LATEST_NODE_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    workers = data.get("workers", data)
    if not isinstance(workers, dict):
        return {}
    return {str(k): v for k, v in workers.items() if isinstance(v, dict)}


def write_latest_node_state_file(workers: dict[str, dict]) -> dict[str, dict]:
    """Persist only active workers in the current snapshot.

    Historical worker identities stay in append-only ledgers.  A retired node
    must not remain a current control-plane participant merely because an old
    snapshot predates a topology change.
    """
    active_nodes = active_worker_nodes()
    filtered = {
        node_id: record
        for node_id, record in workers.items()
        if not node_id.startswith("local-") or node_id in active_nodes
    }
    retired_excluded = sorted(
        retired_worker_nodes()
        | {
            node_id
            for node_id in workers
            if node_id.startswith("local-") and node_id not in active_nodes
        }
    )
    payload = {
        "event": "latest_node_state_snapshot",
        "generated_at": now_iso(),
        "updated_at": now_iso(),
        "source": "cloud-hub-api",
        "active_worker_nodes": sorted(active_nodes),
        "retired_worker_nodes_excluded": retired_excluded,
        "workers": filtered,
    }
    atomic_write_bytes(LATEST_NODE_STATE, json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
    return filtered


def worker_runtime_identity_authority(record: dict, prefix: str) -> tuple[bool, str]:
    version = normalize_worker_version(record.get("worker_version") or "")
    if not version:
        return False, f"{prefix}_worker_version_missing"
    package_hash = str(record.get("package_hash") or "").lower()
    if len(package_hash) != 64 or any(char not in "0123456789abcdef" for char in package_hash):
        return False, f"{prefix}_package_hash_unproven"
    source_hash = str(record.get("source_hash") or "").lower()
    runtime_source_hash = str(record.get("runtime_source_hash") or "").lower()
    if (
        len(source_hash) != 64
        or any(char not in "0123456789abcdef" for char in source_hash)
        or runtime_source_hash != source_hash
    ):
        return False, f"{prefix}_runtime_source_hash_unproven"
    if str(record.get("package_identity_status") or "") not in {
        "manifest_and_files_proven",
        "cached_manifest_proof",
        "release_manifest_proof",
        "release_manifest_and_files_proven",
    }:
        return False, f"{prefix}_package_identity_unproven"
    manifest_hash = str(record.get("manifest_identity_hash") or "").lower()
    if len(manifest_hash) != 64 or any(char not in "0123456789abcdef" for char in manifest_hash):
        return False, f"{prefix}_manifest_identity_unproven"
    runtime_instance = str(record.get("runtime_instance_id") or "").lower()
    if len(runtime_instance) != 32 or any(char not in "0123456789abcdef" for char in runtime_instance):
        return False, f"{prefix}_runtime_instance_unproven"
    if int(record.get("runtime_pid") or 0) <= 0 or not record.get("process_started_at"):
        return False, f"{prefix}_runtime_process_unproven"
    desired = current_worker_manifest()
    desired_match = bool(
        version
        == normalize_worker_version(
            desired.get("worker_version") or desired.get("current_worker_version") or ""
        )
        and package_hash == str(desired.get("package_hash") or "").lower()
        and source_hash == str(desired.get("source_hash") or "").lower()
        and manifest_hash == current_worker_manifest_identity_hash()
    )
    return True, (
        f"{prefix}_runtime_package_identity_proven_desired"
        if desired_match
        else f"{prefix}_runtime_package_identity_proven_pending_desired_update"
    )


def node_registration_authority(record: dict) -> tuple[bool, str]:
    """Classify whether a registration may update canonical worker identity.

    Old recovery clients still register with the generic ``v1`` identity and
    no package/capability proof.  Those observations belong in the append-only
    node ledger, but must not overwrite the identity established by a current
    worker package and its heartbeat.
    """
    node_id = str(record.get("node_id") or "").strip()
    if not node_id.startswith("local-"):
        return True, "non_local_registration"

    governance_path = REGISTRY_DIR / f"{node_id}_governance.json"
    try:
        governance = json.loads(governance_path.read_text(encoding="utf-8"))
    except Exception:
        governance = {}
    bound_hostname = str(
        governance.get("bound_hostname")
        or governance.get("real_hostname")
        or governance.get("hostname")
        or ""
    ).strip()
    hostname = str(record.get("hostname") or "").strip()
    if not bound_hostname:
        return False, "governance_hostname_missing"
    if hostname != bound_hostname:
        return False, "governance_hostname_mismatch"

    runtime_ok, runtime_reason = worker_runtime_identity_authority(record, "register")
    if not runtime_ok:
        return False, runtime_reason
    if not (record.get("capabilities") or []):
        return False, "capabilities_unproven"
    if not (record.get("supported_task_types") or []):
        return False, "task_types_unproven"
    return True, runtime_reason


def heartbeat_identity_authority(record: dict) -> tuple[bool, str]:
    """Decide whether a heartbeat may replace canonical package identity.

    Heartbeats intentionally omit hostname and static hardware fields.  They
    can still prove package identity through version, package hash,
    capabilities and task types.  A compatibility heartbeat without that
    proof remains useful telemetry but cannot erase a proven identity.
    """
    node_id = str(record.get("node_id") or "").strip()
    if not node_id.startswith("local-"):
        return True, "non_local_heartbeat"
    runtime_ok, runtime_reason = worker_runtime_identity_authority(record, "heartbeat")
    if not runtime_ok:
        return False, runtime_reason
    if not (record.get("capabilities") or []):
        return False, "heartbeat_capabilities_unproven"
    if not (record.get("supported_task_types") or []):
        return False, "heartbeat_task_types_unproven"
    return True, runtime_reason


IDENTITY_FIELDS = frozenset({
    "hostname",
    "os",
    "cpu_cores",
    "memory_gb",
    "worker_version",
    "package_hash",
    "source_hash",
    "runtime_source_hash",
    "package_identity_status",
    "manifest_identity_hash",
    "runtime_instance_id",
    "runtime_pid",
    "process_started_at",
    "activation_nonce",
    "startup_owner",
    "capabilities",
    "supported_task_types",
    "canonical_authoritative",
    "registration_authority_reason",
})

CANONICAL_FRESHNESS_FIELDS = frozenset({
    "timestamp",
    "last_seen",
    "status",
    "cpu_percent",
    "memory_used_gb",
    "disk_free_gb",
    "current_mode",
    "current_task",
    "current_claim_id",
    "worker_generation",
})


def same_canonical_runtime(current: dict, record: dict) -> bool:
    """Prove telemetry belongs to the already accepted runtime generation."""
    required = (
        "worker_version",
        "runtime_source_hash",
        "runtime_instance_id",
        "startup_owner",
    )
    for key in required:
        expected = str(current.get(key) or "").strip()
        observed = str(record.get(key) or "").strip()
        if not expected or not observed or expected != observed:
            return False
    for key in ("package_hash", "manifest_identity_hash"):
        expected = str(current.get(key) or "").strip()
        observed = str(record.get(key) or "").strip()
        if expected and observed and expected != observed:
            return False
    return True


def transport_observation(record: dict, reason: str) -> dict:
    return {
        key: record.get(key)
        for key in (
            "timestamp",
            "worker_version",
            "package_hash",
            "runtime_source_hash",
            "manifest_identity_hash",
            "runtime_instance_id",
            "runtime_pid",
            "startup_owner",
            "current_task",
            "current_claim_id",
            "status",
        )
    } | {"authority_reason": reason}


def merge_worker_observation(
    current: dict,
    record: dict,
    *,
    identity_authoritative: bool,
    authority_reason: str,
) -> dict:
    """Keep canonical runtime and transport observation as separate facts."""
    merged = dict(current)
    if identity_authoritative:
        merged.update(record)
        merged["canonical_authoritative"] = True
        merged["registration_authority_reason"] = authority_reason
        merged["canonical_runtime_observed_at"] = record.get("timestamp")
        merged["canonical_runtime_freshness_proven"] = True
        merged["latest_transport_observation"] = transport_observation(
            record, authority_reason
        )
        merged["latest_observation_authoritative"] = True
        merged["latest_observation_authority_reason"] = authority_reason
        merged["latest_observation_timestamp"] = record.get("timestamp")
        merged["identity_conflict"] = False
        return merged
    runtime_matches = same_canonical_runtime(current, record)
    if runtime_matches:
        for key in CANONICAL_FRESHNESS_FIELDS:
            if key in record:
                merged[key] = record[key]
        merged["canonical_runtime_observed_at"] = record.get("timestamp")
        merged["canonical_runtime_freshness_proven"] = True
    merged["latest_transport_observation"] = transport_observation(
        record, authority_reason
    )
    merged["latest_observation_authoritative"] = False
    merged["latest_observation_authority_reason"] = authority_reason
    merged["latest_observation_timestamp"] = record.get("timestamp")
    merged["identity_conflict"] = not runtime_matches
    return merged


def record_registration_rejection(record: dict, reason: str) -> None:
    """Persist one deduplicated failure pattern for a degraded registration."""
    signature = hashlib.sha256(json.dumps({
        "node_id": record.get("node_id"),
        "hostname": record.get("hostname"),
        "worker_version": record.get("worker_version"),
        "package_hash": record.get("package_hash"),
        "reason": reason,
    }, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    for row in read_jsonl_tail(FAILURE_PATTERNS_LEDGER, max_lines=512, max_bytes=2 * 1024 * 1024):
        if row.get("registration_signature") == signature:
            return
    append_jsonl(FAILURE_PATTERNS_LEDGER, {
        "event": "failure_pattern_observed",
        "timestamp": now_iso(),
        "pattern_name": "degraded_worker_registration_identity_poisoning",
        "status": "active",
        "node_id": record.get("node_id"),
        "observed_hostname": record.get("hostname"),
        "observed_worker_version": record.get("worker_version"),
        "registration_authority_reason": reason,
        "registration_signature": signature,
        "root_cause": "legacy/recovery registration lacked the governed worker package identity proof",
        "immunity_rule": "retain the observation in nodes.jsonl but deny canonical latest_node_state mutation",
    })


def record_worker_identity_governance_transition(node_id: str, identity: dict) -> None:
    """Append identity-governance evidence only when its material state changes."""
    blockers = sorted(str(item) for item in (identity.get("dispatch_blockers") or []))
    status = "resolved" if identity.get("ok") else "active"
    material = {
        "node_id": node_id,
        "status": status,
        "identity_status": identity.get("identity_status"),
        "bound_hostname": identity.get("bound_hostname"),
        "current_hostname": identity.get("current_hostname"),
        "dispatch_blockers": blockers,
    }
    signature = hashlib.sha256(
        json.dumps(material, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    for row in reversed(
        read_jsonl_tail(
            FAILURE_PATTERNS_LEDGER,
            max_lines=512,
            max_bytes=2 * 1024 * 1024,
        )
    ):
        if (
            row.get("pattern_name") == "worker_identity_governance_quarantine"
            and row.get("node_id") == node_id
        ):
            if row.get("governance_signature") == signature:
                return
            break
    append_jsonl(FAILURE_PATTERNS_LEDGER, {
        "event": "failure_pattern_observed",
        "timestamp": now_iso(),
        "pattern_name": "worker_identity_governance_quarantine",
        "node_id": node_id,
        "root_cause": "worker claim is blocked by identity governance or an active administrator recovery boundary",
        "identity_status": identity.get("identity_status"),
        "bound_hostname": identity.get("bound_hostname"),
        "current_hostname": identity.get("current_hostname"),
        "dispatch_blockers": blockers,
        "governance_signature": signature,
        "immunity_rule": "block task claim until node identity matches and any persisted administrator recovery boundary is resolved by canonical runtime proof",
        "status": status,
    })


def build_latest_node_state_from_ledgers() -> dict[str, dict]:
    workers: dict[str, dict] = {}
    for record in read_jsonl(NODES_LEDGER, limit=0):
        node_id = record.get("node_id")
        authoritative, _ = node_registration_authority(record)
        if node_id and authoritative:
            workers[str(node_id)] = dict(record)
    latest_hb_ts: dict[str, datetime] = {}
    for record in read_jsonl_tail(HEARTBEATS_LEDGER, max_lines=20000, max_bytes=8 * 1024 * 1024):
        node_id = record.get("node_id")
        if not node_id:
            continue
        ts = parse_iso(record.get("timestamp") or record.get("last_seen") or "")
        current = latest_hb_ts.get(str(node_id))
        if current is None or (ts is not None and ts >= current):
            latest_hb_ts[str(node_id)] = ts or datetime.fromtimestamp(0, timezone.utc)
            authoritative, reason = heartbeat_identity_authority(record)
            workers[str(node_id)] = merge_worker_observation(
                workers.get(str(node_id), {}),
                record,
                identity_authoritative=authoritative,
                authority_reason=reason,
            )
    return workers


def rebuild_latest_node_state() -> dict[str, dict]:
    with LATEST_NODE_STATE_LOCK.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        workers = build_latest_node_state_from_ledgers()
        workers = write_latest_node_state_file(workers)
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return workers


def latest_node_state(force: bool = False) -> dict[str, dict]:
    global _NODE_STATE_CACHE, _NODE_STATE_CACHE_STAT
    snapshot_stat = stat_key(LATEST_NODE_STATE)
    nodes_stat = stat_key(NODES_LEDGER)
    heartbeats_stat = stat_key(HEARTBEATS_LEDGER)
    combined_stat = (
        max(snapshot_stat[0], nodes_stat[0], heartbeats_stat[0]),
        snapshot_stat[1] + nodes_stat[1] + heartbeats_stat[1],
    )
    if not force and _NODE_STATE_CACHE and _NODE_STATE_CACHE_STAT == combined_stat:
        return _NODE_STATE_CACHE
    snapshot_new_enough = snapshot_stat[0] >= max(nodes_stat[0], heartbeats_stat[0])
    workers = load_latest_node_state_file() if snapshot_new_enough else {}
    if not workers:
        workers = rebuild_latest_node_state()
        snapshot_stat = stat_key(LATEST_NODE_STATE)
        combined_stat = (
            max(snapshot_stat[0], nodes_stat[0], heartbeats_stat[0]),
            snapshot_stat[1] + nodes_stat[1] + heartbeats_stat[1],
        )
    _NODE_STATE_CACHE = workers
    _NODE_STATE_CACHE_STAT = combined_stat
    return workers


def update_latest_node_state(
    node_id: str,
    record: dict,
    *,
    identity_authoritative: bool = True,
    authority_reason: str = "direct_authoritative_update",
):
    global _NODE_STATE_CACHE, _NODE_STATE_CACHE_STAT
    with LATEST_NODE_STATE_LOCK.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        # Always re-read the on-disk snapshot while holding the cross-thread
        # lock. Reusing the process cache here can let simultaneous worker
        # heartbeats overwrite each other's node update.
        workers = load_latest_node_state_file()
        if not workers:
            workers = build_latest_node_state_from_ledgers()
        merged = merge_worker_observation(
            workers.get(node_id, {}),
            record,
            identity_authoritative=identity_authoritative,
            authority_reason=authority_reason,
        )
        workers[node_id] = merged
        workers = write_latest_node_state_file(workers)
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    snapshot_stat = stat_key(LATEST_NODE_STATE)
    nodes_stat = stat_key(NODES_LEDGER)
    heartbeats_stat = stat_key(HEARTBEATS_LEDGER)
    _NODE_STATE_CACHE = workers
    _NODE_STATE_CACHE_STAT = (
        max(snapshot_stat[0], nodes_stat[0], heartbeats_stat[0]),
        snapshot_stat[1] + nodes_stat[1] + heartbeats_stat[1],
    )


def latest_results_by_task() -> dict[str, dict]:
    global _RESULT_LATEST_CACHE, _RESULT_CACHE_STAT
    current_stat = stat_key(RESULTS_LEDGER)
    if _RESULT_CACHE_STAT == current_stat:
        return _RESULT_LATEST_CACHE
    cache: dict[str, dict] = {}
    for record in read_jsonl_tail(
        RESULTS_LEDGER,
        max_lines=20000,
        max_bytes=RESULT_LOOKUP_TAIL_BYTES,
    ):
        task_id = record.get("task_id")
        if task_id:
            cache[task_id] = record
    _RESULT_LATEST_CACHE = cache
    _RESULT_CACHE_STAT = current_stat
    return cache


def result_from_task_lifecycle(task_id: str, task_state: dict | None = None) -> dict:
    """Return minimal result truth already materialized in tasks.jsonl.

    This is a fallback for hot paths.  The append-only result ledger remains the
    audit source, but task lifecycle rows written by /api/task/result already
    carry enough terminal result truth to avoid rescanning results.jsonl for
    every claim request.
    """
    state = task_state if task_state is not None else latest_task_states().get(task_id, {})
    if not state:
        return {}
    status = str(state.get("status") or "").lower()
    result_status = str(state.get("result_status") or "").lower()
    if status in {"completed", "accepted"}:
        result_status = result_status or "success"
    elif status in {"failed", "partial"}:
        result_status = result_status or status
    if result_status not in {"success", "failed", "partial"}:
        return {}
    return {
        "event": "task_result_lifecycle_projection",
        "task_id": task_id,
        "node_id": state.get("completed_by") or state.get("claimed_by") or state.get("running_by") or "",
        "status": result_status,
        "summary": state.get("result_summary") or "",
        "details_hash": state.get("result_details_hash") or "",
        "timestamp": state.get("completed_at") or state.get("timestamp") or "",
        "source": "tasks_lifecycle_projection",
    }


def latest_result_for_task_light(task_id: str, task_state: dict | None = None) -> dict:
    """Lookup one task result without rebuilding the full results.jsonl map.

    /api/task/claim is a hot path hit every 20-30s by workers.  Rebuilding a
    task_id -> result map from a multi-hundred-MB results.jsonl on each append
    made claim CPU/memory heavy.  This function scans only the recent tail, then
    falls back to task lifecycle truth for terminal tasks.
    """
    if not task_id:
        return {}
    current_stat = stat_key(RESULTS_LEDGER)
    cached = _RESULT_TASK_CACHE.get(task_id)
    if cached and cached[0] == current_stat:
        return dict(cached[1])
    for record in reversed(read_jsonl_tail(RESULTS_LEDGER, max_lines=20000, max_bytes=RESULT_LOOKUP_TAIL_BYTES)):
        if record.get("task_id") == task_id:
            _RESULT_TASK_CACHE[task_id] = (current_stat, dict(record))
            return record
    projected = result_from_task_lifecycle(task_id, task_state)
    _RESULT_TASK_CACHE[task_id] = (current_stat, dict(projected))
    return projected


def remember_result_record(record: dict):
    global _RESULT_CACHE_STAT
    if _RESULT_CACHE_STAT is None:
        task_id = record.get("task_id")
        if task_id:
            _RESULT_TASK_CACHE[task_id] = (stat_key(RESULTS_LEDGER), dict(record))
        return
    task_id = record.get("task_id")
    if task_id:
        _RESULT_LATEST_CACHE[task_id] = record
        _RESULT_TASK_CACHE[task_id] = (stat_key(RESULTS_LEDGER), dict(record))
        _RESULT_CACHE_STAT = stat_key(RESULTS_LEDGER)


def latest_evidence_by_task() -> dict[str, dict]:
    global _EVIDENCE_LATEST_CACHE, _EVIDENCE_CACHE_STAT
    current_stat = stat_key(EVIDENCE_INDEX)
    if _EVIDENCE_CACHE_STAT == current_stat:
        return _EVIDENCE_LATEST_CACHE
    cache: dict[str, dict] = {}
    for record in read_jsonl_tail(
        EVIDENCE_INDEX,
        max_lines=20000,
        max_bytes=32 * 1024 * 1024,
    ):
        task_id = record.get("task_id")
        if task_id:
            cache[task_id] = record
    _EVIDENCE_LATEST_CACHE = cache
    _EVIDENCE_CACHE_STAT = current_stat
    return cache


def remember_evidence_record(record: dict):
    global _EVIDENCE_CACHE_STAT
    if _EVIDENCE_CACHE_STAT is None:
        return
    task_id = record.get("task_id")
    if task_id:
        _EVIDENCE_LATEST_CACHE[task_id] = record
        _EVIDENCE_CACHE_STAT = stat_key(EVIDENCE_INDEX)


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


def result_envelope_hash(body: TaskResultRequest) -> str:
    """Hash the received result envelope before adding attestation fields.

    The lease token is intentionally excluded from the artifact identity.  It
    authenticates/fences the request, but is not evidence content and must not
    be copied into a hash-bearing projection.
    """
    envelope = {
        "node_id": body.node_id,
        "task_id": body.task_id,
        "status": body.status,
        "summary": body.summary,
        "details": body.details,
        "claim_id": body.claim_id,
        "worker_generation": body.worker_generation,
    }
    try:
        raw = json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except TypeError:
        envelope["details"] = str(body.details)
        raw = json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def find_existing_result(node_id: str, task_id: str, status: str, summary: str, details_hash: str) -> dict:
    """Treat one terminal status for one task/node as immutable.

    Worker retries can regenerate timestamps, evidence filenames and command
    diagnostics while representing the same execution.  Hashing the entire
    details payload made those retries append hundreds of kilobytes again.
    A real state transition (failed/partial -> success) still has a different
    status and is therefore accepted.
    """
    record = latest_result_for_task_light(task_id)
    if (record.get("node_id") == node_id and record.get("task_id") == task_id
            and record.get("status") == status):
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


def publish_recovery_evidence_bytes(path: Path, content: bytes):
    """Publish complete evidence without replacing an existing filesystem object."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".recovery-evidence-{uuid.uuid4().hex}.tmp"
    try:
        with tmp.open("xb") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        try:
            # Same-directory hardlink is atomic and fails if any target exists.
            os.link(tmp, path)
        except FileExistsError:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise ValueError("recovery_evidence_existing_content_conflict")
                with os.fdopen(fd, "rb", closefd=False) as f:
                    if f.read(len(content) + 1) != content:
                        raise ValueError("recovery_evidence_existing_content_conflict")
            finally:
                os.close(fd)
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        tmp.unlink(missing_ok=True)


def task_ledger_records(include_legacy: bool | None = None) -> list[dict]:
    """Read the canonical task ledger, with opt-in legacy recovery support."""
    if include_legacy is None:
        include_legacy = READ_LEGACY_TASKS
    records: list[dict] = []
    paths = [LEGACY_TASKS_LEDGER, TASKS_LEDGER] if include_legacy else [TASKS_LEDGER]
    for path in paths:
        for record in read_jsonl(path, limit=0):
            records.append(record)
    return records


def latest_task_states() -> dict[str, dict]:
    """Rebuild latest task state from the canonical append-only task ledger."""
    states: dict[str, dict] = {}
    for record in task_ledger_records():
        task_id = record.get("task_id")
        if task_id:
            states[task_id] = record
    return states


def evidence_identity_context(task_id: str, payload: dict | None = None) -> dict:
    """Project the canonical task identity into the evidence index."""
    task = latest_task_states().get(task_id) or {}
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    identity = params.get("research_identity_v7")
    identity = identity if isinstance(identity, dict) else {}
    task_pair = str(params.get("pair") or task.get("pair") or "")
    task_market = str(
        params.get("market_type") or params.get("trading_mode") or ""
    ).lower()
    payload = payload if isinstance(payload, dict) else {}
    payload_pair = str(payload.get("pair") or "")
    payload_market = str(
        payload.get("market_type") or payload.get("trading_mode") or ""
    ).lower()
    mismatches = []
    if task_pair and payload_pair and task_pair != payload_pair:
        mismatches.append("pair_mismatch")
    if task_market and payload_market and task_market != payload_market:
        mismatches.append("market_type_mismatch")
    if identity:
        status = "MISMATCH" if mismatches else str(identity.get("status") or "PRESENT")
    elif task:
        status = "NOT_APPLICABLE_OR_LEGACY_TASK"
    else:
        status = "TASK_NOT_FOUND"
    context = {
        "contract_pair": task_pair or payload_pair,
        "contract_market_type": task_market or payload_market,
        "contract_identity_status": status,
        "contract_identity_mismatches": mismatches,
    }
    if identity:
        context["research_identity_v7"] = identity
        for key in (
            "mechanism_lineage_id",
            "artifact_instance_id",
            "experiment_id",
            "validation_window_id",
            "evidence_instance_id",
        ):
            context[key] = identity.get(key) or params.get(key)
    return context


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
    return dict(latest_node_state().get(node_id, {}))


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


def worker_claim_gate(
    node_id: str,
    task_risk_class: str = "UNKNOWN",
    task_type: str = "",
) -> dict:
    """Recheck the shared runtime contract at the final task-claim hop."""
    if not node_id.startswith("local-"):
        return {"decision": "ALLOW", "dispatch_eligible": True, "blockers": []}
    return evaluate_worker_dispatch(
        node_id,
        require_idle=False,
        task_risk_class=task_risk_class,
        task_type=task_type,
    )


def bootstrap_stage_task_allowed(task: dict, node_id: str) -> bool:
    """Allow only the exact first leg of the v51/v52-to-v55 bootstrap bridge."""
    if node_id != "local-01":
        return False
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    task_type = str(task.get("task_type") or "").lower().replace("-", "_")
    if task_type != "worker_self_update" or params.get("bootstrap_self_update_staging") is not True:
        return False
    manifest = current_worker_manifest()
    desired_version = normalize_worker_version(
        manifest.get("worker_version") or manifest.get("current_worker_version") or ""
    )
    return bool(
        normalize_worker_version(params.get("target_worker_version") or "") == desired_version
        and str(params.get("package_hash") or "").lower() == str(manifest.get("package_hash") or "").lower()
        and str(params.get("source_hash") or "").lower() == str(manifest.get("source_hash") or "").lower()
        and str(params.get("manifest_identity_hash") or "").lower() == current_worker_manifest_identity_hash()
        and params.get("deploy_forbidden") is True
        and params.get("research_only") is True
        and params.get("no_trading") is True
    )


def bootstrap_transport_observation_matches(body, node_id: str) -> bool:
    """Trust only a fresh, self-consistent transport observation for stage-only repair."""
    node = latest_node_record(node_id)
    observation = node.get("latest_transport_observation")
    if not isinstance(observation, dict):
        return False
    observed_at = parse_iso(observation.get("timestamp") or "")
    if not observed_at:
        return False
    age = (datetime.now(timezone.utc) - observed_at).total_seconds()
    return bool(
        0 <= age <= HEARTBEAT_STALE_SECONDS
        and str(body.worker_generation or "") == str(observation.get("runtime_instance_id") or "")
        and str(body.runtime_source_hash or "") == str(observation.get("runtime_source_hash") or "")
        and str(observation.get("startup_owner") or "") == "task_scheduler_worker_host"
    )


def worker_identity_status(
    node_id: str,
    task_risk_class: str = "UNKNOWN",
) -> dict:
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
    dispatch_gate = worker_claim_gate(node_id, task_risk_class)
    dispatch_blockers = list(dispatch_gate.get("blockers") or [])
    governance_runtime_recovered = False
    if (
        can_claim is False
        and mode in {"enabled", "active"}
        and bound
        and current
        and bound == current
        and not dispatch_blockers
    ):
        desired = current_worker_manifest()
        desired_version = normalize_worker_version(
            desired.get("worker_version") or desired.get("current_worker_version") or ""
        )
        desired_package_hash = str(desired.get("package_hash") or "")
        desired_source_hash = str(desired.get("source_hash") or "")
        recovered, _ = worker_admin_recovery_proved(
            node_id,
            desired_version,
            desired_package_hash,
            desired_source_hash,
        )
        if recovered:
            can_claim = True
            governance_runtime_recovered = True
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
    elif dispatch_blockers:
        status = "administrator_recovery_required"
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
        "can_claim_task": bool(can_claim and not dispatch_blockers),
        "dispatch_blockers": dispatch_blockers,
        "dispatch_gate": dispatch_gate,
        "governance_runtime_recovered": governance_runtime_recovered,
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
    version = normalize_worker_version(
        params.get("target_worker_version")
        or params.get("target_version")
        or task.get("target_worker_version")
        or task.get("activation_target_version")
        or ""
    )
    package_hash = str(
        params.get("package_hash")
        or params.get("package_sha256")
        or task.get("package_hash")
        or task.get("activation_target_package_hash")
        or ""
    ).strip()
    return version, package_hash


def read_json_object(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def self_update_admin_failure(result: dict) -> str:
    """Classify only explicit privilege/supervisor failures as non-retryable."""
    text = json.dumps(result or {}, ensure_ascii=False, sort_keys=True).lower()
    signatures = {
        "persistent supervisor install failed": "persistent_supervisor_install_failed",
        "canonical system workerhost supervisor is required before self-update handoff": "bootstrap_supervisor_contract_unprovable",
        "parameter path cannot be empty": "bootstrap_supervisor_contract_unprovable",
        "parameter “path” cannot be empty": "bootstrap_supervisor_contract_unprovable",
        "parameter \"path\" cannot be empty": "bootstrap_supervisor_contract_unprovable",
        "path cannot be empty": "bootstrap_supervisor_contract_unprovable",
        "user_startup_fallback": "persistent_supervisor_admin_required",
        "requested operation requires elevation": "administrator_elevation_required",
        "the requested operation requires elevation": "administrator_elevation_required",
        "access is denied": "administrator_access_denied",
        "access denied": "administrator_access_denied",
        "拒绝访问": "administrator_access_denied",
    }
    for needle, classification in signatures.items():
        if needle in text:
            return classification
    return ""


def self_update_admin_intervention(
    node_id: str,
    target_version: str,
    target_package_hash: str,
    states: dict[str, dict],
) -> dict:
    candidates = []
    for task_id, task in states.items():
        if task.get("target_node") != node_id:
            continue
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        if task_type not in {
            "worker_self_update", "self_update", "worker_update", "upgrade_worker",
        }:
            continue
        task_version, task_hash = self_update_task_target(task)
        if task_version != target_version or (
            target_package_hash and task_hash != target_package_hash
        ):
            continue
        if str(task.get("status") or "").lower() not in {
            "failed", "partial", "pending_activation",
        }:
            continue
        result = latest_result_for_task_light(task_id, task)
        classification = self_update_admin_failure(result)
        if classification:
            candidates.append((
                str(
                    task.get("completed_at")
                    or result.get("timestamp")
                    or task.get("timestamp")
                    or ""
                ),
                task_id,
                classification,
            ))
    if not candidates:
        return {}
    _, task_id, classification = sorted(candidates)[-1]
    return {
        "status": "ADMIN_RECOVERY_REQUIRED",
        "node_id": node_id,
        "target_worker_version": target_version,
        "target_package_hash": target_package_hash,
        "source_task_id": task_id,
        "classification": classification,
    }


def record_worker_upgrade_intervention(intervention: dict) -> bool:
    if not intervention:
        return False
    state = read_json_object(WORKER_UPGRADE_INTERVENTION_STATE)
    nodes = state.get("nodes") if isinstance(state.get("nodes"), dict) else {}
    nodes = dict(nodes)
    node_id = str(intervention.get("node_id") or "")
    fingerprint = hashlib.sha256(
        json.dumps(
            intervention,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    previous = nodes.get(node_id) if isinstance(nodes.get(node_id), dict) else {}
    if previous.get("intervention_fingerprint") == fingerprint:
        return False
    entry = {
        **intervention,
        "origin_source_task_id": (
            previous.get("origin_source_task_id")
            or previous.get("source_task_id")
            or intervention.get("source_task_id")
        ),
        "origin_classification": (
            previous.get("origin_classification")
            or previous.get("classification")
            or intervention.get("classification")
        ),
        "intervention_fingerprint": fingerprint,
        "recorded_at": now_iso(),
        "retry_policy": "fail_closed_until_canonical_supervisor_recovery_proof",
    }
    nodes[node_id] = entry
    payload = {
        "schema_version": "worker_upgrade_intervention_state_v1",
        "generated_at": now_iso(),
        "nodes": nodes,
    }
    atomic_write_bytes(
        WORKER_UPGRADE_INTERVENTION_STATE,
        (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
            "utf-8"
        ),
    )
    append_task_generation({
        "event": "task_generation_blocked",
        "generation_id": f"self-update-admin-boundary-{node_id}-{fingerprint[:12]}",
        "target_node": node_id,
        "task_type": "worker_self_update",
        "target_version": intervention.get("target_worker_version"),
        "package_hash": intervention.get("target_package_hash"),
        "source_task_id": intervention.get("source_task_id"),
        "skip_reason": intervention.get("classification"),
        "next_execution_owner": "windows_local_administrator_via_sha_pinned_recovery_package",
    })
    return True


def resolve_worker_upgrade_intervention(node_id: str, reason: str) -> bool:
    state = read_json_object(WORKER_UPGRADE_INTERVENTION_STATE)
    nodes = state.get("nodes") if isinstance(state.get("nodes"), dict) else {}
    current = nodes.get(node_id) if isinstance(nodes.get(node_id), dict) else {}
    if not current or current.get("status") == "RESOLVED":
        return False
    nodes = dict(nodes)
    nodes[node_id] = {
        **current,
        "status": "RESOLVED",
        "resolved_at": now_iso(),
        "resolution_reason": reason,
    }
    state.update({"generated_at": now_iso(), "nodes": nodes})
    atomic_write_bytes(
        WORKER_UPGRADE_INTERVENTION_STATE,
        (json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
            "utf-8"
        ),
    )
    return True


def persisted_worker_upgrade_intervention(
    node_id: str, target_version: str, target_package_hash: str
) -> dict:
    """Carry a privilege boundary across package changes until runtime proves recovery."""
    state = read_json_object(WORKER_UPGRADE_INTERVENTION_STATE)
    nodes = state.get("nodes") if isinstance(state.get("nodes"), dict) else {}
    current = nodes.get(node_id) if isinstance(nodes.get(node_id), dict) else {}
    if current.get("status") != "ADMIN_RECOVERY_REQUIRED":
        return {}
    # Preserve the latest concrete failure semantics across heartbeats. The
    # origin remains audit context, but must not overwrite a newer diagnosis.
    classification = str(
        current.get("classification")
        or current.get("origin_classification")
        or "administrator_recovery_required"
    )
    return {
        "status": "ADMIN_RECOVERY_REQUIRED",
        "node_id": node_id,
        "target_worker_version": target_version,
        "target_package_hash": target_package_hash,
        "source_task_id": str(
            current.get("origin_source_task_id")
            or current.get("source_task_id")
            or ""
        ),
        "classification": classification,
    }


def worker_admin_recovery_proved(
    node_id: str,
    target_version: str,
    target_package_hash: str,
    target_source_hash: str,
) -> tuple[bool, str]:
    at_target, target_reason = worker_at_target_package(
        node_id, target_version, target_package_hash
    )
    node = latest_node_record(node_id)
    owner = str(node.get("startup_owner") or "")
    source_hash = str(node.get("runtime_source_hash") or "")
    source_ok = bool(target_source_hash) and source_hash == target_source_hash
    owner_ok = owner == "task_scheduler_worker_host"
    if at_target and source_ok and owner_ok:
        return True, (
            f"canonical supervisor recovery proved owner={owner} "
            f"source_hash_match={source_ok}; {target_reason}"
        )
    return False, (
        f"canonical supervisor recovery unproved owner={owner or 'missing'} "
        f"source_hash_match={source_ok}; {target_reason}"
    )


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


def bootstrap_pointer_task_allowed(task: dict, node_id: str) -> bool:
    """Allow only the two-step SYSTEM WorkerHost release-pointer bridge.

    This is deliberately narrower than the normal maintenance whitelist. It
    cannot claim research work, credentials, or arbitrary config deployment
    while a desired identity mismatch is active.
    """
    if node_id != "local-01":
        return False
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    task_type = str(task.get("task_type") or "").lower().replace("-", "_")
    manifest = current_worker_manifest()
    version = normalize_worker_version(
        manifest.get("worker_version") or manifest.get("current_worker_version") or ""
    )
    package_hash = str(manifest.get("package_hash") or "").lower()
    source_hash = str(manifest.get("source_hash") or "").lower()
    manifest_hash = current_worker_manifest_identity_hash().lower()
    if params.get("bootstrap_self_update_staging") is True:
        return bool(
            task_type == "worker_self_update"
            and normalize_worker_version(params.get("target_worker_version")) == version
            and str(params.get("package_hash") or "").lower() == package_hash
            and str(params.get("source_hash") or "").lower() == source_hash
            and str(params.get("manifest_identity_hash") or "").lower() == manifest_hash
            and params.get("no_trading") is True
            and params.get("live_forbidden") is True
            and params.get("forward_forbidden") is True
            and params.get("dry_run_forbidden") is True
        )
    if params.get("bootstrap_pointer_activation") is not True:
        return False
    expected_release = (
        f"c:\\quant-fabric\\workers\\local-01\\work\\worker_releases\\V{version}"
    ).lower()
    if task_type == "config_file_deploy":
        target = str(
            params.get("file_path")
            or params.get("config_path")
            or params.get("target_path")
            or ""
        ).replace("/", "\\").lower()
        pointer = params.get("config_content")
        if target != r"c:\quant-fabric\workers\local-01\work\active_worker_release.json":
            return False
        if not isinstance(pointer, dict):
            return False
        return bool(
            pointer.get("schema_version") == "worker_active_release_pointer_v1"
            and str(pointer.get("release_dir") or "").rstrip("\\").lower() == expected_release
            and normalize_worker_version(pointer.get("worker_version")) == version
            and str(pointer.get("package_hash") or "").lower() == package_hash
            and str(pointer.get("source_hash") or "").lower() == source_hash
            and str(pointer.get("manifest_identity_hash") or "").lower() == manifest_hash
            and len(str(pointer.get("activation_nonce") or "")) >= 16
        )
    if task_type == "worker_supervisor_recovery_canary":
        pointer_task_id = str(params.get("pointer_task_id") or "")
        if not pointer_task_id:
            return False
        pointer_task = latest_task_states().get(pointer_task_id, {})
        if pointer_task.get("status") not in {"partial", "completed", "accepted"}:
            return False
        runtime_version = normalize_worker_version(
            latest_node_record(node_id).get("worker_version") or ""
        )
        bootstrap_version = normalize_worker_version(
            params.get("bootstrap_runtime_version") or ""
        )
        return bool(
            bootstrap_version
            and runtime_version == bootstrap_version
            and str(params.get("require_worker_version") or "")
            and normalize_worker_version(params.get("require_worker_version")) == bootstrap_version
        )
    return False


def supersede_other_self_update_tasks(node_id: str, completed_task_id: str, reason: str):
    states = latest_task_states()
    for task_id, task in states.items():
        if task_id == completed_task_id or task.get("target_node") != node_id:
            continue
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        if task_type in {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}:
            supersede_self_update_task(task, reason, completed_task_id)


def task_worker_version_state(task: dict, node_id: str, *, runtime=None) -> tuple[bool, str]:
    params = task.get("params", {}) or {}
    required = params.get("require_worker_version") or task.get("require_worker_version")
    if not required:
        return True, "version_not_required"
    current = (latest_node_record(node_id) if runtime is None else runtime).get("worker_version", "0.0.0")
    ok = parse_worker_version(current) >= parse_worker_version(required)
    return ok, f"worker_version current={current} required={required}"


def task_worker_version_ok(task: dict, node_id: str) -> bool:
    return task_worker_version_state(task, node_id)[0]


def task_capability_state(task: dict, node_id: str, *, runtime=None) -> tuple[bool, str]:
    params = task.get("params", {}) or {}
    node = latest_node_record(node_id) if runtime is None else runtime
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
    task_type = str(task.get("task_type") or "").lower().replace("-", "_")
    bridge_pointer = (
        task_type == "config_file_deploy"
        and params.get("bootstrap_pointer_activation") is True
        and params.get("allow_failed_stage_dependency") is True
    )
    bridge_supervisor = (
        task_type == "worker_supervisor_recovery_canary"
        and params.get("bootstrap_pointer_activation") is True
    )
    stage_task_id = str(params.get("stage_task_id") or "")
    pointer_task_id = str(params.get("pointer_task_id") or "")
    for dep in deps:
        dep_state = states.get(dep, {})
        if dep_state.get("status") in {"completed", "accepted"}:
            continue
        if bridge_supervisor and str(dep) == pointer_task_id and dep_state.get("status") == "partial":
            pointer_result = latest_result_for_task_light(str(dep), dep_state)
            pointer_details = pointer_result.get("details") if isinstance(pointer_result.get("details"), dict) else {}
            pointer_target = str(pointer_details.get("target_path") or "").replace("/", "\\").lower()
            pointer_before = str(pointer_details.get("sha256_before") or "").lower()
            pointer_after = str(pointer_details.get("sha256_after") or "").lower()
            pointer_failure = str(pointer_details.get("failure_reason") or "").lower()
            if (
                pointer_target == r"c:\quant-fabric\workers\local-01\work\active_worker_release.json"
                and pointer_details.get("backup_created") is True
                and len(pointer_before) == 64
                and len(pointer_after) == 64
                and pointer_before != pointer_after
                and pointer_failure == "config_deployed_with_preflight_warning_or_no_hash_change"
            ):
                continue
        if not (bridge_pointer and str(dep) == stage_task_id and dep_state.get("status") == "failed"):
            return False
        stage_params = dep_state.get("params") if isinstance(dep_state.get("params"), dict) else {}
        if dep_state.get("task_type") != "worker_self_update" or stage_params.get("bootstrap_self_update_staging") is not True:
            return False
        result = latest_result_for_task_light(str(dep), dep_state)
        details = result.get("details") if isinstance(result.get("details"), dict) else {}
        error = str(details.get("error") or result.get("summary") or "")
        if details.get("update_state") != "STAGE_FAILED" or "supervisor" not in error.lower():
            return False
    return True


def task_lease_seconds(task: dict) -> int:
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    try:
        minimum = int(
            params.get("task_min_survival_seconds")
            or task.get("task_min_survival_seconds")
            or 0
        )
    except (TypeError, ValueError):
        minimum = 0
    return max(900, min(86400, minimum + 300))


def task_declared_runtime_pin_blockers(task, node_id, worker_generation):
    params = task.get('params')
    if not isinstance(params, dict) or 'require_cashflow_worker_identity' not in params:
        return []  # No new behavior for legacy tasks without this declaration.
    pin = params['require_cashflow_worker_identity']
    fields = {'version', 'package_hash', 'source_hash', 'manifest_identity_hash'}
    if (not isinstance(pin, dict) or set(pin) != fields
            or not isinstance(pin.get('version'), str)
            or not re.fullmatch(r'[0-9]{1,5}(?:\.[0-9]{1,5}){2,3}', pin['version'])
            or not all(isinstance(pin[k], str) and re.fullmatch(r'[0-9a-f]{64}', pin[k])
                       for k in fields - {'version'})):
        return ['task_declared_runtime_pin_malformed']
    try:
        snapshot_stat = stat_key(LATEST_NODE_STATE)
        if not 0 < snapshot_stat[1] <= 1048576:
            return ['task_declared_runtime_canonical_unavailable']
        node = load_latest_node_state_file(max_bytes=1048576).get(node_id)
        if (stat_key(LATEST_NODE_STATE) != snapshot_stat or snapshot_stat[0]
                < max(stat_key(NODES_LEDGER)[0], stat_key(HEARTBEATS_LEDGER)[0])):
            return ['task_declared_runtime_snapshot_not_current']
    except Exception:
        return ['task_declared_runtime_canonical_unavailable']
    if not isinstance(node, dict) or node.get('canonical_authoritative') is not True:
        return ['task_declared_runtime_not_authoritative']
    try:
        stamp = node.get('canonical_runtime_observed_at')
        seen = parse_iso(stamp) if isinstance(stamp, str) else None
        if not isinstance(seen, datetime) or seen.tzinfo is None:
            return ['task_declared_runtime_not_fresh']
        age = (datetime.now(timezone.utc) - seen).total_seconds()
    except Exception:
        return ['task_declared_runtime_not_fresh']
    if not 0 <= age <= HEARTBEAT_STALE_SECONDS:
        return ['task_declared_runtime_not_fresh']
    blockers = []
    if node.get('identity_conflict') is True:
        blockers.append('task_declared_runtime_identity_conflict')
    if (not isinstance(worker_generation, str) or not worker_generation
            or worker_generation != node.get('runtime_instance_id')):
        blockers.append('task_declared_runtime_caller_generation_mismatch')
    actual = (normalize_worker_version(node.get('worker_version')),
              node.get('package_hash'), node.get('runtime_source_hash'),
              node.get('manifest_identity_hash'))
    for field, value in zip(('version', 'package_hash', 'source_hash', 'manifest_identity_hash'), actual):
        if value != pin[field]:
            blockers.append('task_declared_runtime_' + field + '_mismatch')
    return blockers


def worker_claim_task_envelope(task, task_type, risk):
    """One public contract for fresh and replayed leases; no ledger-only fields."""
    params = task.get('params') if isinstance(task.get('params'), dict) else {}
    result = {
        'task_id': task.get('task_id'), 'task_type': task_type,
        'task_risk_class': risk, 'params': params,
        'target_node': task.get('target_node') or params.get('target_node'),
        'created_at': task.get('created_at') or task.get('timestamp'),
    }
    for key in ('required_capabilities', 'require_worker_version'):
        if key in task:
            result[key] = task[key]
    return result


def paired_claim_rejection_diagnostic(task, node_id, worker_generation, exc):
    """Bounded claim-side facts only; never echo exception payloads or input values."""
    reasons = {
        'branch_contract_invalid',
        'canonical_task_sequence_contradiction',
        'cashflow_report_hash_mismatch',
        'cashflow_strategy_cost_identity',
        'compatibility_economic_rules_changed',
        'compatibility_frozen_binding_changed',
        'compatibility_parent_mutated',
        'compatibility_trial_intent_changed',
        'compatibility_trial_set_changed',
        'conflicting_result_for_trial',
        'dependency_not_earlier_trial',
        'development_program_cannot_self_claim_independence',
        'development_sample_class_required',
        'duplicate_semantic_trial',
        'duplicate_trial_id',
        'engineering_predecessor_conflicting_claim',
        'engineering_predecessor_custody_unproven',
        'engineering_predecessor_exposed_or_unproven_failure',
        'engineering_predecessor_limit',
        'engineering_successor_economic_intent_changed',
        'evidence_path_scope',
        'evidence_precedes_execution_claim',
        'execution_budget',
        'execution_evidence_contract',
        'execution_scope',
        'experiment_kind',
        'failed_local_materialization_artifact_identity',
        'failed_transport_artifact_identity',
        'fee_contract_mismatch',
        'multiple_active_research_programs',
        'one_program_trial_per_atomic_admission',
        'paired_allocation_identity',
        'paired_allocation_limit:automatic_retries',
        'paired_allocation_limit:max_task_seconds',
        'paired_allocation_limit:model_calls',
        'paired_allocation_limit:new_external_paid_spend',
        'paired_allocation_limit:worker_concurrency',
        'paired_allocation_not_current',
        'paired_attempt_input_metering',
        'paired_authority_hash_binding',
        'paired_automatic_retry_forbidden',
        'paired_boundary:dry_run_forbidden',
        'paired_boundary:external_fetch_forbidden',
        'paired_boundary:live_forbidden',
        'paired_boundary:research_only',
        'paired_capability_required',
        'paired_cli_deadline_exceeded',
        'paired_cli_execution_binding',
        'paired_cli_metering:cpu_seconds',
        'paired_cli_metering:market_source_requests',
        'paired_cli_metering:model_calls',
        'paired_cli_metering:wall_seconds',
        'paired_cli_metering_input_bytes',
        'paired_cli_metering_scope',
        'paired_cli_result_raw_hash',
        'paired_cli_result_shape',
        'paired_completed_deadline',
        'paired_completed_status',
        'paired_consumer_node_binding',
        'paired_deadline_contract',
        'paired_development_only',
        'paired_duplicate_json_key',
        'paired_duplicate_program_tasks',
        'paired_execution_contract',
        'paired_explicit_calibration_reopen',
        'paired_failure_without_economic_result',
        'paired_file_changed_during_read',
        'paired_file_size_or_type',
        'paired_formal_artifact_route',
        'paired_frozen_cost:base_slippage',
        'paired_frozen_cost:fee_rate',
        'paired_governance_receipts_required',
        'paired_hash_required',
        'paired_history_deadline_exhausted',
        'paired_hub_engine_identity',
        'paired_input_contract',
        'paired_input_pin_identity',
        'paired_input_pins',
        'paired_input_size',
        'paired_legal_reopen_scope',
        'paired_limit:concurrency',
        'paired_limit:external_paid',
        'paired_limit:max_executions',
        'paired_limit:model_calls',
        'paired_metering:external_paid_calls',
        'paired_metering:market_source_requests',
        'paired_metering:model_calls',
        'paired_missing_original_metering',
        'paired_nonfinite_json',
        'paired_not_native_freqtrade',
        'paired_object_required',
        'paired_one_shot_program',
        'paired_owner_allocation_scope',
        'paired_owner_source_binding',
        'paired_params_object',
        'paired_path_scope',
        'paired_pending_claim_history',
        'paired_pending_claim_not_current',
        'paired_pending_claim_required',
        'paired_preflight_canonical_projection_conflict',
        'paired_preflight_capabilities_changed',
        'paired_preflight_capability',
        'paired_preflight_economic_execution_forbidden',
        'paired_preflight_frozen_params_mutated',
        'paired_preflight_original_binding',
        'paired_preflight_original_claim',
        'paired_preflight_original_claim_conflict',
        'paired_preflight_original_history',
        'paired_preflight_original_id',
        'paired_preflight_original_mutated',
        'paired_preflight_original_not_terminal',
        'paired_preflight_published_runtime_mismatch',
        'paired_preflight_shape',
        'paired_preflight_stable_identity',
        'paired_preflight_worker_version',
        'paired_private_input_path',
        'paired_program_cost_model_invalid:fee_per_side',
        'paired_program_cost_model_invalid:slippage_per_side',
        'paired_program_cost_model_required',
        'paired_program_mutation_after_admission',
        'paired_protected_outcomes_forbidden',
        'paired_published_input_hash_or_size',
        'paired_receiver_contract',
        'paired_reference_hash_mismatch',
        'paired_reference_shape',
        'paired_registered_program_required',
        'paired_reopen_issuer',
        'paired_reopen_source_required',
        'paired_research_semantic_binding',
        'paired_result_execution_binding',
        'paired_result_schema',
        'paired_result_scope',
        'paired_result_status',
        'paired_runtime_deadline',
        'paired_runtime_deadline:history_deadline_exhausted',
        'paired_spec_binding',
        'paired_symlink_forbidden',
        'paired_task_pin_binding',
        'paired_time_limit',
        'paired_timezone_required',
        'paired_worker_identity_required',
        'paired_worker_version',
        'paired_worker_version_binding',
        'program_admission_hash',
        'program_admission_identity',
        'program_admission_registry_ambiguous',
        'program_boundary:no_automatic_promotion',
        'program_boundary:no_real_funds',
        'program_boundary:research_only',
        'program_cashflow_capability_required',
        'program_cashflow_worker_required',
        'program_evidence_budget_exceeded',
        'program_execution_task_type_mismatch',
        'program_expired',
        'program_history_budget_exceeded',
        'program_identity_authority_missing',
        'program_mutation_after_execution',
        'program_registry_schema',
        'program_result_not_development_scope',
        'program_schema',
        'program_spec_hash_mismatch',
        'program_strategy_registry_identity',
        'program_trial_unknown',
        'protected_outcomes_forbidden',
        'received_evidence_hash_mismatch',
        'receiver_contract',
        'recovered_cashflow_conflicts_with_original_result',
        'recovered_cashflow_not_valid',
        'reference_not_file',
        'reopen_or_replication_provenance_required',
        'result_authenticated_claim_binding',
        'result_lineage_mismatch',
        'result_research_input_identity',
        'result_research_input_identity:artifact_id',
        'result_research_input_identity:artifact_version',
        'result_research_input_identity:bundle_sha256',
        'result_research_input_identity:manifest_sha256',
        'result_validator_identity',
        'result_window_or_network_scope',
        'result_worker_identity_mismatch:manifest_identity_hash',
        'result_worker_identity_mismatch:package_hash',
        'result_worker_identity_mismatch:source_hash',
        'result_worker_version_mismatch',
        'semantic_identity_incomplete',
        'slippage_contract_mismatch',
        'strategy_compatibility_policy_not_proven',
        'task_budget_mismatch',
        'task_payload_hash_mismatch',
        'task_time_budget',
        'timezone_required',
        'transport_retry_policy_invalid',
        'trial_count',
        'unfrozen_program_execution_parameters',
    }
    classes = ((sqlite3.Error, 'SQLITE_ERROR'), (PermissionError, 'PERMISSION_ERROR'),
               (OSError, 'OS_ERROR'), (KeyError, 'KEY_ERROR'),
               (TypeError, 'TYPE_ERROR'), (ValueError, 'VALUE_ERROR'))
    error_class = next((label for kind, label in classes if isinstance(exc, kind)), 'AUTHORITY_CHECK_ERROR')
    argument = exc.args[0] if exc.args else None
    reason = argument if type(argument) is str and argument in reasons else error_class

    def binding(value, present=True):
        if not present:
            return {'status': 'MISSING', 'sha256': None}
        try:
            raw = json.dumps(value, sort_keys=True, ensure_ascii=True,
                             separators=(',', ':'), allow_nan=False).encode('utf-8')
            return {'status': 'BOUND', 'sha256': hashlib.sha256(raw).hexdigest()}
        except (ValueError, TypeError, RecursionError):
            return {'status': 'UNSERIALIZABLE', 'sha256': None}

    def identifier(value):
        return value if type(value) is str and re.fullmatch(r'[A-Za-z0-9_.:-]{1,180}', value) else None

    params = task.get('params') if isinstance(task.get('params'), dict) else {}
    diagnostic = {
        'schema': 'qf_hub_claim_rejection_v1', 'failed_stage': 'HUB_CLAIM_AUTHORITY',
        'reason': reason, 'error_class': error_class,
        'scope': 'AUTHENTICATED_REQUEST_CONTEXT_NOT_WORKER_EXECUTION',
        'request_context': {'node_id': identifier(node_id),
                            'worker_generation': identifier(worker_generation),
                            'binding': binding([node_id, worker_generation]),
                            'auth_basis': 'caller_task_claim_require_node_auth',
                            'worker_execution_proven': False},
        'bindings': {'task': binding(task), 'params': binding(task.get('params'), 'params' in task),
                     'input': binding(params.get('paired_input'), 'paired_input' in params),
                     'required_runtime': binding(params.get('require_cashflow_worker_identity'),
                                                 'require_cashflow_worker_identity' in params)},
        'binding_semantics': 'CANONICAL_JSON_SHA256_NOT_VALIDATION_OR_AUTHORIZATION',
    }
    return {'status': 'no_task', 'message': 'paired_claim_authority_blocked',
            'task_id': identifier(task.get('task_id')), 'blockers': [reason],
            'new_claim_created': False, 'can_claim_task': False,
            'diagnostic': diagnostic}


def claim_task_atomically(task_id: str, node_id: str, worker_generation: str) -> dict:
    """Fence one claim across concurrent API request threads/processes."""
    TASK_CLAIM_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with TASK_CLAIM_LOCK.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        v8_project_pending(root=PROJECT_ROOT)
        states = latest_task_states()
        if any(task.get("target_node") == node_id and worker_activation_obligation(task)
               for task in states.values()):
            return {"status": "no_task", "message": "worker_activation_pending",
                    "can_claim_task": False, "new_claim_created": False}
        current = states.get(task_id, {})
        # A concurrent request cannot issue a second execution while an earlier
        # reply is in flight. A later poll recovers that exact reply instead.
        if any(t.get('status') in {'claimed','running'} and t.get('claimed_by') == node_id
               for t in states.values()):
            return {}
        if current.get("status") != "pending" or not task_matches_worker(current, node_id):
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            return {}
        if current.get("task_type") == "research_paired_calibration":
            from research_program_controller import validate_registered_task
            try:
                if 'paired_live_preflight' in (current.get('params') or {}):
                    from paired_research_contract import validate_live_preflight_task
                    validate_live_preflight_task(current, PROJECT_ROOT, states=states)
                else:
                    validate_registered_task(current, PROJECT_ROOT, pending_claim=True)
            except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
                return paired_claim_rejection_diagnostic(current, node_id, worker_generation, exc)
        submitted = False
        try:
            from research_deterministic_grant import claim_guard
            with claim_guard(PROJECT_ROOT,current,states,node_id,worker_generation) as grant_recheck:
                claim_time = now_iso()
                claim_id = uuid.uuid4().hex
                lease_token = secrets.token_hex(32)
                lease_seconds = task_lease_seconds(current)
                lease_expires_at = (
                    datetime.now(timezone.utc) + timedelta(seconds=lease_seconds)
                ).isoformat()
                claimed = dict(current)
                claimed.update({
                    "event": "task_lifecycle",
                    "timestamp": claim_time,
                    "status": "claimed",
                    "claimed_by": node_id,
                    "claimed_at": claim_time,
                    "stale_checked_at": claim_time,
                    "claim_id": claim_id,
                    "lease_token_sha256": hashlib.sha256(lease_token.encode("utf-8")).hexdigest(),
                    "worker_generation": worker_generation,
                    "lease_expires_at": lease_expires_at,
                    "lease_seconds": lease_seconds,
                    "lease_fencing_required": True,
                })
                running = dict(claimed)
                running.update({
                    "event": "task_lifecycle",
                    "timestamp": claim_time,
                    "status": "running",
                    "running_by": node_id,
                    "running_at": claim_time,
                })
                pin_blockers = task_declared_runtime_pin_blockers(current, node_id, worker_generation)
                if pin_blockers:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
                    return {'status': 'no_task', 'message': 'task_declared_runtime_pin_blocked',
                            'task_id': task_id, 'blockers': pin_blockers}
                from qf_claim_reply_cache import retain, prune
                cache = Path(__file__).resolve().parent / '.claim_reply_cache'
                prune(cache, states)
                cap = grant_recheck()
                if cap is not None:
                    bounded = min(parse_iso(lease_expires_at),cap).isoformat()
                    claimed["lease_expires_at"] = running["lease_expires_at"] = lease_expires_at = bounded
                retain(cache,running,lease_token)
                def final_claim_check(_connection):
                    final_cap = grant_recheck()
                    if parse_iso(running["lease_expires_at"]) <= datetime.now(timezone.utc) or (final_cap is not None and parse_iso(running["lease_expires_at"]) > final_cap):
                        raise ValueError("deterministic_grant:final_claim_interval")
                submitted = True
                v8_submit_command(
                    f"task_claim:{task_id}:{claim_id}",
                    "task_claim",
                    [(TASKS_LEDGER, claimed), (TASKS_LEDGER, running)],
                    root=PROJECT_ROOT,
                    metadata={
                        "task_id": task_id,
                        "node_id": node_id,
                        "worker_generation": worker_generation,
                    },
                    precommit_check=final_claim_check,
                )
        except (ValueError,OSError,KeyError,TypeError,sqlite3.Error,RuntimeError):
            if submitted:
                return {"status":"no_task","message":"claim_commit_or_projection_unknown",
                    "can_claim_task":False,"new_claim_created":None,
                    "reconcile_command_id":f"task_claim:{task_id}:{claim_id}",
                    "reply_retained":True,"automatic_retry":False}
            return {'status':'no_task','message':'deterministic_grant_denied','can_claim_task':False,'new_claim_created':False}
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return {
        "task": running,
        "claim_id": claim_id,
        "lease_token": lease_token,
        "worker_generation": worker_generation,
        "lease_expires_at": lease_expires_at,
    }


def replay_active_claim_reply(body, allow_maintenance=False):
    """Replay only an unexpired canonical lease through unchanged risk gates."""
    from qf_claim_reply_cache import recover, ReplyUnavailable
    with TASK_CLAIM_LOCK.open('a+b') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        states = latest_task_states()
        candidates = [t for t in states.values()
                      if t.get('status') in {'claimed','running'}
                      and t.get('claimed_by') == body.node_id]
        if not candidates:
            return None
        denied = {'status':'no_task','message':'active_claim_reply_unavailable',
                  'can_claim_task':False,'new_claim_created':False}
        if len(candidates) != 1:
            return dict(denied, reason='multiple_active_claims_fail_closed')
        task = candidates[0]
        expiry = parse_iso(task.get('lease_expires_at'))
        if (task.get('worker_generation') != body.worker_generation
                or not expiry or expiry <= datetime.now(timezone.utc)):
            return dict(denied, reason='expired_or_generation_mismatch')
        task_type = str(task.get('task_type') or '').lower().replace('-','_')
        params = task.get('params') if isinstance(task.get('params'),dict) else {}
        risk = str(task.get('task_risk_class') or classify_task_risk(task_type,params)).upper()
        gate_allowed = worker_claim_gate(body.node_id,risk,task_type).get('decision') == 'ALLOW'
        maintenance_allowed = allow_maintenance and task_type in MAINTENANCE_TASK_TYPES
        if ((not gate_allowed and not maintenance_allowed)
                or task_declared_runtime_pin_blockers(task,body.node_id,body.worker_generation)
                or not task_worker_version_state(task,body.node_id)[0]
                or not task_capability_state(task,body.node_id)[0]
                or not task_dependencies_met(task,states)):
            return dict(denied, reason='current_gate_denied')
        try:
            from research_deterministic_grant import claim_guard
            try:
                token = recover(Path(__file__).resolve().parent/'.claim_reply_cache',task)
            except ReplyUnavailable:
                return dict(denied, reason='receipt_not_retained_or_invalid')
            with claim_guard(PROJECT_ROOT,task,states,body.node_id,body.worker_generation,
                             retained_reply_token=token) as grant_recheck:
                grant_recheck()
                if parse_iso(task['lease_expires_at']) <= datetime.now(timezone.utc):
                    return dict(denied, reason='lease_expired_during_reply')
                return {'status':'claimed','task':worker_claim_task_envelope(task, task_type, risk),
                    'claim_id':task['claim_id'],'lease_token':token,
                    'worker_generation':task['worker_generation'],'lease_expires_at':task['lease_expires_at'],
                    'claim_reply_replayed':True,'new_claim_created':False}
        except (ValueError,OSError,KeyError,TypeError,sqlite3.Error):
            return dict(denied,reason='deterministic_grant_denied')



def deterministic_preengine_check(body):
    """Read-only revalidation in the original claim/Registry lock chain."""
    version = getattr(body, 'execution_contract_version', None)
    if version is not None:
        if version == 'owned-D-interpreter-job-v1':
            from qf_owned_leaf_resource_v2 import interpreter_probe_preengine_check
            return interpreter_probe_preengine_check(sys.modules[__name__],body)
        if version != 'r19_owned_worker_leaf_execution_contract_v2':
            return {'allowed':False,'reason':'unsupported_execution_contract_version'}
        from qf_owned_leaf_resource_v2 import preengine_check
        return preengine_check(sys.modules[__name__],body)
    if getattr(body, 'leaf_source_sha256', None) is not None:
        return {'allowed':False,'reason':'explicit_execution_contract_version_required'}
    from research_deterministic_grant import claim_guard, digest, obj, validate_policy
    try:
        from deterministic_preengine_snapshot import task_snapshot, node_snapshot
    except (ValueError,OSError,ImportError):
        return {'allowed':False,'reason':'original_snapshot_unavailable'}
    try:
        original_lock = TASK_CLAIM_LOCK.open('rb')
    except OSError:
        return {'allowed':False,'reason':'original_snapshot_unavailable'}
    with original_lock:
        try:
            fcntl.flock(original_lock.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)
        except OSError:
            return {'allowed':False,'reason':'original_snapshot_busy'}
        try:
            states = task_snapshot(PROJECT_ROOT, include_legacy=READ_LEGACY_TASKS)
            runtime = node_snapshot(PROJECT_ROOT,body.node_id)
        except (ValueError,OSError,KeyError,TypeError,sqlite3.Error):
            return {'allowed':False,'reason':'original_snapshot_unavailable'}
        task = states.get(body.current_task) or {}
        generation = body.worker_generation or body.runtime_instance_id
        if (task.get('status') not in {'claimed','running'} or task.get('claimed_by') != body.node_id
            or task.get('claim_id') != body.current_claim_id or task.get('worker_generation') != generation
            or hashlib.sha256(str(body.lease_token or '').encode()).hexdigest() != task.get('lease_token_sha256')
            or not body.lease_token or not parse_iso(task.get('lease_expires_at'))
            or parse_iso(task['lease_expires_at']) <= datetime.now(timezone.utc)
            or runtime.get('runtime_instance_id') != generation
            or runtime.get('runtime_source_hash') != body.runtime_source_hash
            or digest(task.get('params')) != body.params_sha256
            or 'deterministic_grant' not in (task.get('params') or {})):
            return {'allowed':False,'reason':'original_claim_or_input_fence'}
        risk = str(task.get('task_risk_class') or classify_task_risk(task['task_type'],task['params'])).upper()
        if (worker_claim_gate(body.node_id,risk,task['task_type']).get('decision') != 'ALLOW'
            or task_declared_runtime_pin_blockers(task,body.node_id,generation)
            or not task_worker_version_state(task,body.node_id,runtime=runtime)[0]
            or not task_capability_state(task,body.node_id,runtime=runtime)[0]
            or not task_dependencies_met(task,states)):
            return {'allowed':False,'reason':'existing_worker_gate'}
        try:
            with claim_guard(PROJECT_ROOT,task,states,body.node_id,generation,readonly=True) as recheck:
                cap = recheck()
                # Hash-bound original policy already admitted under this same
                # readonly claim guard. Task params cannot supply engine limits.
                policy = obj(PROJECT_ROOT, task['params']['deterministic_grant'])
                validate_policy(policy, datetime.now(timezone.utc))
                limits = policy['limits']
                # Compute slots and processes in one owned Job are different
                # caps: one root engine plus at most seven helper processes.
                if (type(limits['ram_peak_bytes']) is not int or not 0 < limits['ram_peak_bytes'] <= 2**63-1
                    or type(limits['max_concurrent_executions']) is not int
                    or not 1 <= limits['max_concurrent_executions'] <= 2):
                    return {'allowed':False,'reason':'engine2_limits_invalid'}
                # Original kernel commits do not all share the projection lock.
                # Re-read at the terminal boundary and reject changed inventory;
                # never report a stale or unprojected command as ready.
                if task_snapshot(PROJECT_ROOT,include_legacy=READ_LEGACY_TASKS) != states:
                    return {'allowed':False,'reason':'original_snapshot_changed'}
                if node_snapshot(PROJECT_ROOT,body.node_id) != runtime:
                    return {'allowed':False,'reason':'original_snapshot_changed'}
                now = datetime.now(timezone.utc)
                from research_deterministic_grant import business_day, timestamp
                resource=runtime.get('deterministic_resources') or {}
                if (not 0 <= (now-timestamp(runtime['timestamp'])).total_seconds() <= 90
                    or not 0 <= (now-timestamp(resource['observed_utc'])).total_seconds() <= 90
                    or resource['business_day'] != business_day(now)):
                    return {'allowed':False,'reason':'final_resource_time'}
                expiry = min(parse_iso(task['lease_expires_at']),cap,parse_iso(policy['expires_at']))
                if expiry <= now:return {'allowed':False,'reason':'original_lease_expired'}
                engine2 = {'schema_version':'deterministic_engine_limits_v2',
                    'task_id':task['task_id'],'claim_id':task['claim_id'],'worker_generation':generation,
                    'runtime_source_hash':body.runtime_source_hash,'params_sha256':body.params_sha256,
                    'grant':task['params']['deterministic_grant'],'checked_at':now.isoformat(),
                    'expires_at':expiry.isoformat(),'ram_peak_bytes':limits['ram_peak_bytes'],
                    'compute_slot_limit':limits['max_concurrent_executions'],'job_compute_slots':1,
                    'helper_process_limit':7,'job_active_process_limit':8,
                    'memory_accounting':'windows_job_committed_bytes'}
                return {'schema_version':'deterministic_preengine_readback_v1','allowed':True,
                    'task_id':task['task_id'],'claim_id':task['claim_id'],'worker_generation':generation,
                    'params_sha256':body.params_sha256,'grant':task['params']['deterministic_grant'],
                    'lease_expires_at':expiry.isoformat(),'checked_at':now.isoformat(),
                    'engine_limits':engine2,
                    'new_lease':False,'new_grant':False,'canonical_write':False}
        except (ValueError,OSError,KeyError,TypeError,sqlite3.Error):
            return {'allowed':False,'reason':'deterministic_grant_denied'}


@app.post('/api/task/deterministic-preengine')
def deterministic_preengine(body: DeterministicPreengineRequest, request: Request,
                            auth: dict = Depends(auth_required)):
    auth = require_node_auth(auth,body.node_id)
    require_secure_bootstrap_transport(request,auth)
    if auth.get('scope') != 'node_bound':
        raise HTTPException(status_code=403,detail='node_bound_worker_required')
    return deterministic_preengine_check(body)


def canonical_d_task_inventory(body):
    """Original node-bound canonical inventory, never a volume/writer fence.

    No grant, claim token, issuer, projection writer or summary cache is needed.
    All potential nonterminal tasks are included, including old generations and
    unassigned pending work. Terminal records are returned only when explicitly
    retained by the local checkpoint; they never release local UNKNOWN usage.
    """
    schema = 'canonical_D_task_inventory_readback_v1'
    unknown = {'schema_version': schema, 'complete': False, 'rows': None,
        'reason': 'canonical_inventory_unknown', 'canonical_write': False,
        'new_grant': False, 'new_claim': False, 'refund': False,
        'filesystem_writer_coverage': 'UNKNOWN', 'execution_eligible': False}
    started = datetime.now(timezone.utc)
    tick = time.monotonic()
    terminal = {'completed', 'success', 'failed', 'partial', 'rejected',
                'cancelled', 'expired', 'superseded', 'archived'}
    def instant(value):
        if type(value) is not str or len(value) > 64:
            raise ValueError('inventory_timestamp')
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if result.utcoffset() is None:
            raise ValueError('inventory_timestamp_timezone')
        return result
    def compact(value):
        return json.dumps(value, ensure_ascii=True, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode('ascii')
    def bounded_id(value, maximum=256):
        return (type(value) is str and 0 < len(value) <= maximum
                and value == value.strip() and not any(c in value for c in '\x00\r\n'))
    try:
        from deterministic_preengine_snapshot import task_snapshot, node_snapshot
        retained = body.retained_task_ids
        if (not bounded_id(body.node_id, 64) or not bounded_id(body.worker_generation, 128)
            or type(body.runtime_source_hash) is not str
            or re.fullmatch('[0-9a-f]{64}', body.runtime_source_hash) is None
            or type(retained) is not list or len(retained) > 256
            or any(not bounded_id(v) for v in retained) or len(set(retained)) != len(retained)
            or type(API_LOADED_SOURCE_SHA256) is not str
            or re.fullmatch('[0-9a-f]{64}', API_LOADED_SOURCE_SHA256) is None):
            raise ValueError('inventory_identity_or_bound')
        with TASK_CLAIM_LOCK.open('rb') as original_lock:
            fcntl.flock(original_lock.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            states = task_snapshot(PROJECT_ROOT, include_legacy=READ_LEGACY_TASKS)
            runtime = node_snapshot(PROJECT_ROOT, body.node_id)
            if (type(states) is not dict or len(states) > 65536
                or runtime.get('canonical_authoritative') is not True
                or runtime.get('credential_scope') != 'node_bound'
                or runtime.get('runtime_instance_id') != body.worker_generation
                or runtime.get('runtime_source_hash') != body.runtime_source_hash):
                raise ValueError('inventory_runtime_identity')
            rows, missing, unknown_bounds = [], [], []
            for task_id, task in sorted(states.items()):
                if type(task) is not dict or not bounded_id(task_id):
                    raise ValueError('inventory_task_shape')
                target, claimed = task.get('target_node'), task.get('claimed_by')
                owned = target == body.node_id or claimed == body.node_id
                potential = owned or target in (None, '') and claimed in (None, '')
                requested = task_id in retained
                if requested and not owned:
                    missing.append(task_id)
                if not potential or task.get('status') in terminal and not (requested and owned):
                    continue
                if task.get('task_id') != task_id or not bounded_id(task.get('task_type'), 128):
                    raise ValueError('inventory_task_identity')
                params = task.get('params')
                if type(params) is not dict:
                    raise ValueError('inventory_params_unknown')
                request = params.get('D_storage_request')
                reservation = params.get('deterministic_resource_reservation')
                # Original values and hashes are returned; no missing bound is
                # replaced with zero, and Hub terminality grants no local refund.
                if len(compact([request, reservation])) > 16384:
                    raise ValueError('inventory_storage_metadata_bound')
                status = task.get('status')
                if not bounded_id(status, 64):
                    raise ValueError('inventory_status_unknown')
                bounds_known = (type(request) is dict
                    and type(request.get('persistent_growth_bound_bytes')) is int
                    and type(request.get('peak_bound_bytes')) is int
                    and 0 <= request['persistent_growth_bound_bytes'] <= request['peak_bound_bytes'])
                if status not in terminal and not bounds_known:
                    unknown_bounds.append(task_id)
                row = {key: task.get(key) for key in ('task_id', 'task_type', 'status',
                    'target_node', 'claimed_by', 'claim_id', 'worker_generation', 'lease_expires_at')}
                row.update(params_sha256=hashlib.sha256(compact(params)).hexdigest(),
                    D_input_sha256=hashlib.sha256(compact({'task_type': task['task_type'].lower().replace('-', '_'),
                    'params': params})).hexdigest(), D_storage_request=request,
                    deterministic_resource_reservation=reservation,
                    canonical_terminal=status in terminal,
                    local_started_or_UNKNOWN_released=False)
                rows.append(row)
                if len(rows) > 256:
                    raise ValueError('inventory_row_bound_no_truncation')
            missing += [v for v in retained if v not in states]
            snapshot_sha = hashlib.sha256(compact(states)).hexdigest()
            if task_snapshot(PROJECT_ROOT, include_legacy=READ_LEGACY_TASKS) != states:
                raise ValueError('inventory_task_snapshot_changed')
            if node_snapshot(PROJECT_ROOT, body.node_id) != runtime:
                raise ValueError('inventory_runtime_snapshot_changed')
            finished = datetime.now(timezone.utc)
            if (finished < started or not 0 <= time.monotonic()-tick <= 10
                or not 0 <= (finished-instant(runtime.get('timestamp'))).total_seconds() <= 90):
                raise ValueError('inventory_final_clock_or_age')
            result = {'schema_version': schema, 'complete': not missing,
                'coverage': 'all_potential_node_nonterminal_tasks_plus_requested_retained_records',
                'canonical_history_coverage': 'requested_retained_tasks_only',
                'node_id': body.node_id, 'worker_generation': body.worker_generation,
                'runtime_source_hash': body.runtime_source_hash,
                'API_loaded_source_sha256': API_LOADED_SOURCE_SHA256,
                'checked_at': finished.isoformat(), 'snapshot_sha256': snapshot_sha,
                'rows': rows, 'missing_or_foreign_retained_task_ids': sorted(set(missing)),
                'unknown_storage_bound_task_ids': unknown_bounds,
                'all_storage_bounds_known': not missing and not unknown_bounds,
                'canonical_write': False, 'new_grant': False, 'new_claim': False,
                'refund': False, 'filesystem_writer_coverage': 'UNKNOWN',
                'full_external_pending_coverage': False, 'execution_eligible': False}
            if len(compact(result)) > 1048576:
                raise ValueError('inventory_reply_bound_no_truncation')
            return result
    except (ValueError, OSError, ImportError, KeyError, TypeError, AttributeError,
            OverflowError, RecursionError, sqlite3.Error):
        return unknown


@app.post('/api/task/D-canonical-inventory')
def canonical_d_inventory(body: DTaskInventoryRequest, request: Request,
                          auth: dict = Depends(auth_required)):
    auth = require_node_auth(auth, body.node_id)
    require_secure_bootstrap_transport(request, auth)
    if auth.get('scope') != 'node_bound':
        raise HTTPException(status_code=403, detail='node_bound_worker_required')
    return canonical_d_task_inventory(body)


def result_fence_state(body: TaskResultRequest, current: dict) -> tuple[bool, str]:
    if not current.get("lease_fencing_required"):
        return True, "legacy_claim_without_fence"
    if current.get("status") not in {"claimed", "running"}:
        return False, f"task_not_active:{current.get('status')}"
    if not body.claim_id or body.claim_id != current.get("claim_id"):
        return False, "claim_id_mismatch"
    if not body.worker_generation or body.worker_generation != current.get("worker_generation"):
        return False, "worker_generation_mismatch"
    token_hash = hashlib.sha256(str(body.lease_token or "").encode("utf-8")).hexdigest()
    if token_hash != current.get("lease_token_sha256"):
        return False, "lease_token_mismatch"
    return True, "lease_fence_match"


def next_task_id(base_id: str, states: dict[str, dict]) -> str:
    if base_id not in states:
        return base_id
    idx = 1
    while True:
        candidate = f"{base_id}-{idx:03d}"
        if candidate not in states:
            return candidate
        idx += 1


def worker_update_retry_delay(node_id, target, states, now=None):
    """Use the existing canonical projection; unproven failures get no extra time."""
    now = now or datetime.now(timezone.utc)
    if (not isinstance(states, dict) or len(target) != 4
            or not all(isinstance(v, str) and v for v in target)):
        return {}
    newest = None
    invalid = None
    for task_id, task in states.items():
        if (not isinstance(task_id, str) or not isinstance(task, dict)
                or task.get('target_node') != node_id
                or str(task.get('task_type', '')).lower().replace('-', '_') not in
                {'worker_self_update', 'self_update', 'worker_update', 'upgrade_worker'}):
            continue
        params = task.get('params')
        if not isinstance(params, dict):
            continue  # No exact target identity, so no new delay is authorized.
        identity = (str(params.get('target_worker_version', '')).lstrip('Vv'),
                    params.get('package_hash'), params.get('source_hash'),
                    params.get('manifest_identity_hash'))
        status = task.get('status')
        if identity != target or status not in ('failed', 'partial', 'completed', 'accepted'):
            continue
        try:
            completed = datetime.fromisoformat(str(task.get('completed_at', '')).replace('Z', '+00:00'))
            if completed.tzinfo is None or completed > now:
                raise ValueError('invalid_hub_completion_time')
            deadline = completed + timedelta(seconds=600)
        except (TypeError, ValueError, OverflowError):
            if status in ('failed', 'partial'):
                invalid = {'defer': False, 'source_task_id': task_id,
                           'reason': 'terminal_update_failure_timestamp_unproven',
                           'proof_status': 'unproven', 'retry_not_before': ''}
            continue
        if newest is None or (completed, task_id) > newest[:2]:
            newest = (completed, task_id, task, deadline)
    if newest is None:
        return invalid or {}
    completed, task_id, task, deadline = newest
    if task.get('status') not in ('failed', 'partial') or now >= deadline:
        return {}
    authenticated = (task.get('lease_fencing_required') is True
                     and task.get('result_fence_status') == 'lease_fence_match'
                     and task.get('producer_attestation_status') == 'VERIFIED'
                     and task.get('completed_by') == node_id
                     and all(isinstance(task.get(k), str) and task[k]
                             for k in ('claim_id', 'worker_generation')))
    return {'defer': True, 'source_task_id': task_id,
            'reason': 'terminal_update_failure_retry_delay',
            'proof_status': 'authenticated_canonical_terminal' if authenticated else 'unproven',
            'diagnostic_code': 'canonical_task_fence_verified' if authenticated else 'canonical_task_proof_missing_or_malformed',
            'retry_not_before': deadline.isoformat(), 'completed_at': completed.isoformat(),
            'cooldown_seconds': 600}

def record_worker_update_retry_delay(node_id, target, decision):
    """Best-effort bounded diagnostics must not change the finite delay decision."""
    basis = (node_id, target, decision['source_task_id'], decision['retry_not_before'], decision['reason'])
    generation_id = 'self-update-terminal-delay-' + hashlib.sha256(
        json.dumps(basis, sort_keys=True).encode('utf-8')).hexdigest()[:24]
    try:
        rows = read_jsonl_tail(TASK_GENERATION_LEDGER, max_lines=2000, max_bytes=1048576)
        if not any(isinstance(row, dict) and row.get('generation_id') == generation_id for row in rows):
            append_task_generation({
                'event': 'task_generation_skipped' if decision['defer'] else 'task_generation_diagnostic',
                'generation_id': generation_id, 'target_node': node_id,
                'task_type': 'worker_self_update', 'created_task_id': '',
                'target_worker_version': target[0], 'package_hash': target[1],
                'source_hash': target[2], 'manifest_identity_hash': target[3],
                'skip_reason': decision['reason'], **decision,
            })
    except Exception as exc:
        # Process-local log pacing only; the canonical completed_at remains truth.
        clock = time.monotonic()
        if clock >= getattr(record_worker_update_retry_delay, '_log_after', 0):
            record_worker_update_retry_delay._log_after = clock + 60
            try:
                api_logger.warning('terminal_update_retry_diagnostic_unavailable error_type=%s', type(exc).__name__)
            except Exception:
                pass


def ensure_worker_upgrade_task(node_id: str, reason: str):
    # Serialize the fresh decision with native result acceptance and lease writes.
    TASK_CLAIM_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with TASK_CLAIM_LOCK.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        v8_project_pending(root=PROJECT_ROOT)
        return _ensure_worker_upgrade_task_locked(node_id, reason)


def _ensure_worker_upgrade_task_locked(node_id: str, reason: str):
    # Only the public lock entry and task_result's held claim-lock scope call this.
    ensure_failure_pattern_worker_self_update_cascade()
    manifest = current_worker_manifest()
    target_worker_version = normalize_worker_version(
        manifest.get("worker_version") or manifest.get("current_worker_version") or current_worker_version()
    )
    target_package_hash = str(manifest.get("package_hash") or "").strip()
    target_source_hash = str(manifest.get("source_hash") or "").strip()
    target_manifest_identity_hash = current_worker_manifest_identity_hash()
    at_target, target_reason = worker_at_target_package(node_id, target_worker_version, target_package_hash)
    persisted_intervention = persisted_worker_upgrade_intervention(
        node_id, target_worker_version, target_package_hash
    )
    if at_target:
        recovery_proved, recovery_reason = worker_admin_recovery_proved(
            node_id,
            target_worker_version,
            target_package_hash,
            target_source_hash,
        )
        if persisted_intervention and not recovery_proved:
            record_worker_upgrade_intervention(persisted_intervention)
            return ""
        if persisted_intervention:
            resolve_worker_upgrade_intervention(node_id, recovery_reason)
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
    if persisted_intervention:
        record_worker_upgrade_intervention(persisted_intervention)
        for task in states.values():
            if task.get("target_node") != node_id:
                continue
            task_type = str(task.get("task_type") or "").lower().replace("-", "_")
            if task_type not in {
                "worker_self_update", "self_update", "worker_update", "upgrade_worker",
            }:
                continue
            if str(task.get("status") or "").lower() not in {
                "pending", "claimed", "running", "pending_activation",
            }:
                continue
            task_params = task.get("params") if isinstance(task.get("params"), dict) else {}
            if task_params.get("bootstrap_self_update_staging") is True:
                # This is the only allowed bridge while the historical
                # intervention is active: the current SYSTEM WorkerHost
                # stages the exact manifest-pinned release so its runtime can
                # prove the new identity. All ordinary retries stay blocked.
                continue
            supersede_self_update_task(
                task,
                "administrator recovery remains required until canonical supervisor runtime proof",
            )
        return ""
    # A successful staging result is still an in-flight update, not a retry.
    # Never supersede its accepted activation receipt or queue a second installer.
    activation_tasks = []
    for task_id, task in states.items():
        if task.get("target_node") != node_id or not worker_activation_obligation(task):
            continue
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        if task_type not in {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}:
            continue
        params = task.get("params") if isinstance(task.get("params"), dict) else {}
        version, package_hash = self_update_task_target(task)
        source_hash = str(params.get("source_hash") or task.get("activation_target_source_hash") or "")
        manifest_hash = str(params.get("manifest_identity_hash") or "")
        same_target = (
            version == target_worker_version
            and (not target_package_hash or package_hash == target_package_hash)
            and (not target_source_hash or source_hash == target_source_hash)
            and (not target_manifest_identity_hash or manifest_hash == target_manifest_identity_hash)
        )
        activation_tasks.append((task_id, same_target))
    if activation_tasks:
        same_target_id = next((task_id for task_id, same in activation_tasks if same), "")
        append_task_generation({
            "event": "task_generation_deduped" if same_target_id else "task_generation_skipped",
            "generation_id": f"self-update-activation-{node_id}-{uuid.uuid4().hex[:8]}",
            "target_node": node_id,
            "task_type": "worker_self_update",
            "trigger_reason": reason,
            "target_version": target_worker_version,
            "package_hash": target_package_hash,
            "created_task_id": same_target_id,
            "skip_reason": "pending_activation_same_identity" if same_target_id else "pending_activation_different_identity",
        })
        return same_target_id
    intervention = self_update_admin_intervention(
        node_id,
        target_worker_version,
        target_package_hash,
        states,
    )
    if intervention:
        record_worker_upgrade_intervention(intervention)
        for task in states.values():
            if task.get("target_node") != node_id:
                continue
            if str(task.get("status") or "").lower() not in {
                "pending", "claimed", "running",
            }:
                continue
            active_version, active_hash = self_update_task_target(task)
            if active_version == target_worker_version and (
                not target_package_hash or active_hash == target_package_hash
            ):
                supersede_self_update_task(
                    task,
                    "administrator recovery required for same desired worker identity",
                )
        return ""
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
    retry_target = (target_worker_version, target_package_hash, target_source_hash,
                    target_manifest_identity_hash)
    retry_delay = worker_update_retry_delay(node_id, retry_target, states)
    if retry_delay:
        record_worker_update_retry_delay(node_id, retry_target, retry_delay)
        if retry_delay['defer']:
            return ''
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
            "manifest_url": f"{WORKER_PUBLIC_BASE_URL}/api/package/local-worker-client_windows_v1_manifest.json",
            "download_url": f"{WORKER_PUBLIC_BASE_URL}/api/package/local-worker-client_windows_v1.zip",
            "target_worker_version": target_worker_version,
            "package_hash": target_package_hash,
            "source_hash": target_source_hash,
            "manifest_identity_hash": target_manifest_identity_hash,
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


def renew_worker_task_lease(body: HeartbeatRequest) -> dict:
    task_id = str(body.current_task or "")
    if not task_id:
        return {"renewed": False, "reason": "no_current_task"}
    # Keep the fresh read, decision and canonical projection in one claim-lock scope.
    with TASK_CLAIM_LOCK.open("a+b") as lifecycle_lock:
        fcntl.flock(lifecycle_lock.fileno(), fcntl.LOCK_EX)
        v8_project_pending(root=PROJECT_ROOT)
        current = latest_task_states().get(task_id, {})
        if current.get("status") not in {"claimed", "running"}:
            return {"renewed": False, "reason": "task_not_running"}
        if current.get("claimed_by") != body.node_id:
            return {"renewed": False, "reason": "node_mismatch"}
        if current.get("claim_id") != body.current_claim_id:
            return {"renewed": False, "reason": "claim_id_mismatch"}
        generation = body.worker_generation or body.runtime_instance_id
        if current.get("worker_generation") != generation:
            return {"renewed": False, "reason": "worker_generation_mismatch"}
        token_hash = hashlib.sha256(str(body.lease_token or "").encode("utf-8")).hexdigest()
        if token_hash != current.get("lease_token_sha256"):
            return {"renewed": False, "reason": "lease_token_mismatch"}
        if parse_iso(current.get("lease_expires_at")) is None or parse_iso(current["lease_expires_at"]) <= datetime.now(timezone.utc):
            return {"renewed":False,"reason":"original_lease_expired"}
        submitted = False
        command_id = None
        try:
            from research_deterministic_grant import claim_guard
            with claim_guard(PROJECT_ROOT,current,latest_task_states(),body.node_id,generation) as grant_recheck:
                lease_seconds = task_lease_seconds(current)
                renewed = dict(current)
                renewed.update({
                    "event": "task_lifecycle",
                    "timestamp": now_iso(),
                    "status": "running",
                    "lease_renewed_at": now_iso(),
                    "lease_expires_at": (
                        datetime.now(timezone.utc) + timedelta(seconds=lease_seconds)
                    ).isoformat(),
                })
                cap = grant_recheck()
                if cap is not None:
                    renewed["lease_expires_at"] = min(parse_iso(renewed["lease_expires_at"]),cap).isoformat()
                def final_renewal_check(_connection):
                    grant_recheck()
                    if parse_iso(current["lease_expires_at"]) <= datetime.now(timezone.utc):
                        raise ValueError("deterministic_grant:expired_original_lease")
                command_id = "task_lease_renewal:"+task_id+":"+renewed["lease_renewed_at"]
                submitted = True
                v8_submit_command(command_id,
                    "task_lease_renewal",[(TASKS_LEDGER,renewed)],root=PROJECT_ROOT,
                    precommit_check=final_renewal_check)
                return {"renewed": True, "task_id": task_id, "lease_expires_at": renewed["lease_expires_at"]}
        except (ValueError,OSError,KeyError,TypeError,sqlite3.Error,RuntimeError):
            if submitted:
                return {'renewed':None,'reason':'renewal_commit_or_projection_unknown',
                    'reconcile_command_id':command_id,'automatic_retry':False}
            return {'renewed':False,'reason':'deterministic_grant_denied'}



def self_update_activation_kind(task: dict) -> str:
    """Classify activation custody without changing an existing lifecycle row."""
    task_type = str(task.get("task_type") or "").lower().replace("-", "_")
    if task_type not in {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}:
        return ""
    if task.get("activation_state") == "ACTIVE_VERIFIED":
        return ""
    if task.get("status") == "pending_activation":
        return "pending_activation"
    if task.get("status") in {"claimed", "running"}:
        result = task_latest_result(str(task.get("task_id") or ""), task)
        details = result.get("details") if isinstance(result.get("details"), dict) else {}
        # Holding custody is not accepting identity. Missing/mismatched receipt
        # proof must never fall back to ordinary success/completed. Only a real
        # False retains the legacy no-activation completion; malformed flags hold.
        if (result.get("status") == "success" and "activation_pending" in details
                and details["activation_pending"] is not False):
            return "staging_result_activation_pending"
    if (task.get("status") == "completed"
            and task.get("previous_status") == "pending_activation"
            and task.get("current_task_cleanup_owner") == "results_first_recovery_guard"
            and task.get("current_task_release_status") == "current_task_released_result_evidence_truth"
            and task.get("result_status") == "success"
            and task.get("activation_result_received_at")):
        return "recovery_terminal_activation_pending"
    return ""


def self_update_activation_binding(task: dict, *, require_result: bool = True) -> dict:
    """Join the original accepted staging receipt, claim and exact target tuple."""
    result = task_latest_result(str(task.get("task_id") or ""), task) if require_result else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    attestation = result.get("producer_attestation")
    lineage = attestation.get("lineage", {}) if isinstance(attestation, dict) else {}
    attested_identity = attestation.get("runtime_identity", {}) if isinstance(attestation, dict) else {}
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    version, package_hash = self_update_task_target(task)
    source_hash = task.get("activation_target_source_hash")
    manifest_hash = task.get("activation_target_manifest_identity_hash") or params.get("manifest_identity_hash")
    nonce = task.get("activation_nonce")
    hashes = (package_hash, source_hash, manifest_hash, task.get("result_details_hash"))
    if not all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in hashes):
        return {}
    if not (isinstance(nonce, str) and len(nonce) >= 16
            and isinstance(task.get("claim_id"), str) and task["claim_id"]
            and isinstance(task.get("worker_generation"), str) and task["worker_generation"]
            and re.fullmatch(r"[0-9a-f]{32}", task["worker_generation"])
            and task.get("lease_fencing_required") is True
            and task.get("result_fence_status") == "lease_fence_match"
            and task.get("producer_attestation_status") == "VERIFIED"
            and isinstance(task.get("result_id"), str) and task["result_id"]
            and version == normalize_worker_version(task.get("activation_target_version"))
            and package_hash == task.get("activation_target_package_hash") == params.get("package_hash")
            and ("activation_target_manifest_identity_hash" not in task
                 or task["activation_target_manifest_identity_hash"] == params.get("manifest_identity_hash"))
            and source_hash == params.get("source_hash")):
        return {}
    if require_result and not (
            result.get("node_id") == task.get("target_node")
            and result.get("task_id") == task.get("task_id")
            and result.get("status") == "success"
            and result.get("result_id") == task.get("result_id")
            and result.get("details_hash") == task.get("result_details_hash")
            and result.get("producer_attestation_status") == "VERIFIED"
            and isinstance(lineage, dict)
            and lineage.get("task_id") == task.get("task_id")
            and lineage.get("claim_id") == task.get("claim_id")
            and lineage.get("result_id") == result.get("result_id")
            and isinstance(attested_identity, dict)
            and attested_identity.get("runtime_instance_id") == task["worker_generation"]
            and attested_identity.get("worker_generation") == task["worker_generation"]
            and result_details_hash(details) == task["result_details_hash"]
            and details.get("activation_pending") is True
            and details.get("activation_nonce") == nonce
            and normalize_worker_version(details.get("target_version")) == version
            and normalize_worker_version(task.get("activation_target_version")) == version
            and details.get("actual_package_hash") == package_hash == params.get("package_hash")
            and details.get("actual_source_hash") == source_hash == params.get("source_hash")):
        return {}
    return {"task_id": task["task_id"], "node_id": task["target_node"],
            "claim_id": task["claim_id"], "previous_worker_generation": task["worker_generation"],
            "source_result_id": task["result_id"], "source_result_details_hash": task["result_details_hash"],
            "target_worker_version": version, "target_package_hash": package_hash,
            "target_source_hash": source_hash, "target_manifest_identity_hash": manifest_hash,
            "activation_nonce_sha256": hashlib.sha256(nonce.encode("utf-8")).hexdigest()}


def package_activation_canonical_record(row: dict, command_type: str) -> bool:
    """Verify one typed package event against the original accepted V8 batch."""
    command_id = row.get('_v8_command_id')
    if not (type(command_id) is str and len(command_id) <= 160
            and command_type in {'worker_activation_forward_verification', 'fixed197_approved213_activation_abort'}
            and command_id.startswith('worker_activation_forward:' if command_type == 'worker_activation_forward_verification'
                                      else 'fixed197_approved213_abort:')):
        return False
    path = PROJECT_ROOT / '14_ledgers' / 'v8_canonical_core.sqlite3'
    connection = None
    try:
        if path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode):
            return False
        connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=3)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA query_only=ON')
        connection.execute('BEGIN')
        command = connection.execute('SELECT c.command_type,c.payload_sha256,c.payload_json,c.status,'
            'k.commit_seq,k.commit_sha256 FROM commands c JOIN commits k USING(command_id) '
            'WHERE c.command_id=?', (command_id,)).fetchone()
        if not (command and command['command_type'] == command_type and command['status'] in {'accepted', 'projected'}
                and type(command['commit_seq']) is int and command['commit_seq'] > 0
                and type(command['commit_sha256']) is str and re.fullmatch(r'[0-9a-f]{64}',command['commit_sha256'])
                and type(command['payload_sha256']) is str and re.fullmatch(r'[0-9a-f]{64}',command['payload_sha256'])):
            return False
        encoded = lambda value: json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
        document = json.loads(command['payload_json'])
        if (set(document) != {'command_type','metadata','projections'}
                or command['payload_json'] != encoded(document)
                or hashlib.sha256(command['payload_json'].encode()).hexdigest() != command['payload_sha256']
                or document.get('command_type') != command_type):
            return False
        projections = document.get('projections')
        outbox = connection.execute('SELECT ordinal,ledger_path,payload_sha256,payload_json FROM outbox '
            'WHERE commit_seq=? ORDER BY ordinal', (command['commit_seq'],)).fetchall()
        if type(projections) is not list or len(outbox) != len(projections) or not projections:
            return False
        if type(document['metadata']) is not dict:
            return False
        if command_type == 'fixed197_approved213_activation_abort':
            if type(row.get('approval_ref')) is not dict or type(row['approval_ref'].get('sha256')) is not str:
                return False
            expected_metadata={'node_id':'local-01','task_id':'worker-self-update-local-01-001-197',
                'Root_local_admin':True,'approval_sha256':row['approval_ref']['sha256'],
                'historical_status_write':False}
            if (command_id != 'fixed197_approved213_abort:'+row['approval_ref']['sha256']
                    or len(projections) not in {1,2} or encoded(document['metadata']) != encoded(expected_metadata)):
                return False
        else:
            identity={key:row.get(key) for key in ('task_id','node_id','claim_id','previous_worker_generation',
                'source_result_id','source_result_details_hash','target_worker_version','target_package_hash',
                'target_source_hash','target_manifest_identity_hash','activation_nonce_sha256','activated_runtime_instance_id')}
            expected_metadata={'node_id':row.get('node_id'),'task_id':row.get('task_id'),
                'source_result_id':row.get('source_result_id'),'historical_status_write':False}
            if (command_id != 'worker_activation_forward:'+hashlib.sha256(encoded(identity).encode()).hexdigest()
                    or encoded(document['metadata']) != encoded(expected_metadata)):
                return False
        found = False
        writer_epoch = None
        for ordinal, (projection, accepted) in enumerate(zip(projections, outbox)):
            if type(projection) is not dict or set(projection) != {'ledger_path','payload_sha256','record'}:
                return False
            record = projection.get('record')
            if type(record) is not dict:
                return False
            record_hash = hashlib.sha256(encoded(record).encode()).hexdigest()
            projected = json.loads(accepted['payload_json'])
            expected = dict(record, _v8_command_id=command_id, _v8_commit_seq=command['commit_seq'],
                _v8_commit_sha256=command['commit_sha256'], _v8_projection_ordinal=ordinal,
                _v8_payload_sha256=record_hash, _v8_writer_epoch=projected.get('_v8_writer_epoch'))
            if not (type(accepted['ordinal']) is int and accepted['ordinal'] == ordinal
                    and projection.get('ledger_path') == accepted['ledger_path']
                    and accepted['ledger_path'] in {str(PROJECT_ROOT / '14_ledgers' / 'root_package_events.jsonl'), str(TASKS_LEDGER)}
                    and projection.get('payload_sha256') == accepted['payload_sha256'] == record_hash
                    and type(projected.get('_v8_writer_epoch')) is str
                    and re.fullmatch(r'[0-9a-f]{32}', projected['_v8_writer_epoch'])
                    and accepted['payload_json'] == encoded(expected)):
                return False
            if writer_epoch is None:
                writer_epoch=projected['_v8_writer_epoch']
            elif projected['_v8_writer_epoch'] != writer_epoch:
                return False
            if (accepted['ledger_path'] == str(PROJECT_ROOT / '14_ledgers' / 'root_package_events.jsonl')
                    and encoded(projected) == encoded(row)):
                if found or ordinal != 0:
                    return False
                found = True
            else:
                params=record.get('params') if type(record.get('params')) is dict else {}
                if not (accepted['ledger_path'] == str(TASKS_LEDGER) and ordinal > 0
                        and record.get('event') == 'task_lifecycle' and record.get('status') == 'superseded'
                        and record.get('result_status') == 'superseded'
                        and record.get('target_node') == row.get('node_id')
                        and record.get('task_id') != row.get('task_id')
                        and record.get('superseded_by') == row.get('task_id')
                        and record.get('timestamp') == row.get('timestamp')
                        and normalize_worker_version(params.get('target_worker_version')) == row.get('target_worker_version')
                        and params.get('package_hash') == row.get('target_package_hash')
                        and params.get('source_hash') == row.get('target_source_hash')
                        and params.get('manifest_identity_hash') == row.get('target_manifest_identity_hash')):
                    return False
                if command_type == 'fixed197_approved213_activation_abort' and (
                        record.get('task_id') != 'worker-self-update-local-01-001-198'
                        or not all(k not in record or record[k] is None or (type(record[k]) is str and record[k]=='')
                            for k in ('claim_id','claimed_by','worker_generation','result_id',
                            'claimed_at','running_at','running_by','lease_token_sha256','lease_expires_at'))):
                    return False
        derived_commit=hashlib.sha256(encoded({'command_id':command_id,'payload_sha256':command['payload_sha256'],
                                               'writer_epoch':writer_epoch}).encode()).hexdigest()
        return found and derived_commit == command['commit_sha256']
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        return False
    finally:
        if connection is not None:
            connection.close()


def fixed197_activation_read_json(name: str) -> tuple[dict, dict]:
    """Fixed protected public decision files only; never a task-selected path."""
    if name not in {'approval.json', 'failure-source-review.json', 'replacement-source-review.json'}:
        raise ValueError('fixed197:fixed_filename_required')
    directory = PROJECT_ROOT / '04_reports' / 'r19-fixed197-approved213-abort-20261021-r1'
    if directory.resolve(strict=True) != directory:
        raise ValueError('fixed197:decision_directory_alias')
    parent = directory.lstat()
    if not (stat.S_ISDIR(parent.st_mode) and parent.st_uid == 0 and not parent.st_mode & 0o077):
        raise ValueError('fixed197:decision_directory_protection')
    path = directory / name
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        before = os.fstat(fd)
        if not (stat.S_ISREG(before.st_mode) and before.st_uid == 0 and before.st_nlink == 1
                and not before.st_mode & 0o077 and 0 < before.st_size <= 32768):
            raise ValueError('fixed197:decision_file_protection')
        raw = b''
        while len(raw) <= 32768:
            block = os.read(fd, min(4096, 32769-len(raw)))
            if not block:
                break
            raw += block
        after = os.fstat(fd)
        identity = lambda value: (value.st_dev,value.st_ino,value.st_mode,value.st_uid,value.st_nlink,
                                  value.st_size,value.st_mtime_ns,value.st_ctime_ns)
        if (len(raw) != before.st_size or identity(before) != identity(after)
                or identity(after) != identity(path.lstat()) or path.resolve(strict=True) != path):
            raise ValueError('fixed197:decision_file_changed')
    finally:
        os.close(fd)
    value = json.loads(raw)
    if type(value) is not dict:
        raise ValueError('fixed197:decision_object_required')
    return value, {'path':str(path.relative_to(PROJECT_ROOT)), 'bytes':len(raw),
                   'sha256':hashlib.sha256(raw).hexdigest()}


def fixed197_activation_abort_authority(task: dict, *, accepted_at=None) -> tuple[dict, dict]:
    """Main Root's one fixed disposition; no research/credential/active claim authority."""
    if (task.get('task_id') != 'worker-self-update-local-01-001-197'
            or task.get('target_node') != 'local-01'
            or self_update_activation_kind(task) != 'recovery_terminal_activation_pending'):
        raise ValueError('fixed197:original_obligation_required')
    binding = self_update_activation_binding(task, require_result=accepted_at is None)
    fixed = {'task_id':'worker-self-update-local-01-001-197', 'node_id':'local-01',
        'claim_id':'bd423ec81f934216980d777e7574ff81',
        'previous_worker_generation':'321eea4225f14d6fbb79ccde2b7c5971',
        'source_result_id':'result:84be60c8202fd6514b85647d3bc3e41009e6b0ff73fcd705103dc5acb03e14b2',
        'target_worker_version':'1.1.23.212',
        'target_package_hash':'9d8bbff7645ad10d7af551913e6c833c535a5acfce7ac3e7f32c80fd6eb1d584',
        'target_source_hash':'5992b2caf40c5298e1ad2f020529d4bc1ebbd70771c45f28bc39b47e94c8dd04',
        'target_manifest_identity_hash':'4e0518ccf2cb82cf9fd018c255c64fa81b780e0117932b91922e407c0dd02747'}
    if not binding or any(type(binding.get(k)) is not type(v) or binding[k] != v for k,v in fixed.items()):
        raise ValueError('fixed197:original_identity_mismatch')
    authority, ref = fixed197_activation_read_json('approval.json')
    expected_keys = {'schema','decision','authority','node_id','original_binding','replacement',
        'canonical_manifest_ref','failure_review_ref','replacement_review_ref','not_before','expires',
        'runtime_abort_GO','rewrite_historical_status','research_authority','restore_old_credential'}
    if not (set(authority) == expected_keys
            and authority['schema'] == 'fixed197_approved213_activation_abort_authorization_v1'
            and authority['decision'] == 'ABORTED_FOR_APPROVED_FORWARD_REPLACEMENT'
            and authority['authority'] == 'Main_existing_Root_local_admin'
            and authority['node_id'] == 'local-01'
            and authority['runtime_abort_GO'] is True
            and authority['rewrite_historical_status'] is False
            and authority['research_authority'] is False
            and authority['restore_old_credential'] is False
            and json.dumps(authority['original_binding'],sort_keys=True,separators=(',',':'),allow_nan=False)
                == json.dumps(binding,sort_keys=True,separators=(',',':'),allow_nan=False)):
        raise ValueError('fixed197:Main_authorization_shape_or_binding')
    replacement = authority['replacement']
    if not (type(replacement) is dict and set(replacement) == {'worker_version','package_hash','source_hash',
            'runtime_source_hash','manifest_identity_hash'}
            and replacement['worker_version'] == '1.1.23.213'
            and all(type(replacement[k]) is str and re.fullmatch(r'[0-9a-f]{64}',replacement[k])
                    for k in set(replacement)-{'worker_version'})
            and replacement['runtime_source_hash'] == replacement['source_hash']
            and all(replacement[k] != '0'*64 for k in set(replacement)-{'worker_version'})):
        raise ValueError('fixed197:frozen213_identity_required')
    for name,key in [('failure-source-review.json','failure_review_ref'),
                     ('replacement-source-review.json','replacement_review_ref')]:
        review, actual_ref = fixed197_activation_read_json(name)
        # Main's protected decision binds the actual independent documents by
        # whole bytes; their original schemas/content are preserved, not recast
        # as a new reviewer's PASS or as evidence of native runtime success.
        if (json.dumps(authority[key],sort_keys=True,separators=(',',':'),allow_nan=False)
                != json.dumps(actual_ref,sort_keys=True,separators=(',',':'),allow_nan=False) or not review):
            raise ValueError('fixed197:actual_Source_review_required')
    if type(authority['not_before']) is not str or type(authority['expires']) is not str:
        raise ValueError('fixed197:typed_submission_window')
    start, end = parse_iso(authority['not_before']), parse_iso(authority['expires'])
    checked = accepted_at if accepted_at is not None else datetime.now(timezone.utc)
    if not (start and end and checked and start.tzinfo and end.tzinfo and checked.tzinfo
            and 0 < (end-start).total_seconds() <= 1800 and start <= checked < end):
        raise ValueError('fixed197:submission_window')
    # Current manifest is a write-time condition only. An accepted historical
    # disposition must not revive when 214 is later adopted or its submit TTL ends.
    if accepted_at is None:
        manifest_path = PACKAGE_DIR / 'local-worker-client_windows_v1_manifest.json'
        if manifest_path.resolve(strict=True) != manifest_path:
            raise ValueError('fixed197:manifest_alias')
        fd=os.open(manifest_path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            before=os.fstat(fd)
            if not (stat.S_ISREG(before.st_mode) and before.st_uid==0 and before.st_nlink==1
                    and not before.st_mode&0o022 and 0<before.st_size<=1048576):
                raise ValueError('fixed197:manifest_protection_or_1MiB_bound')
            raw=b''
            while len(raw)<=1048576:
                block=os.read(fd,min(65536,1048577-len(raw)))
                if not block:break
                raw+=block
            after=os.fstat(fd)
            identity=lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
            if (len(raw)!=before.st_size or identity(before)!=identity(after)
                    or identity(after)!=identity(manifest_path.lstat())):
                raise ValueError('fixed197:manifest_changed')
        finally:
            os.close(fd)
        manifest=json.loads(raw)
        manifest_identity=hashlib.sha256(json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
        if not (normalize_worker_version(manifest.get('worker_version') or manifest.get('current_worker_version'))
                == replacement['worker_version']
                and manifest.get('package_hash') == replacement['package_hash']
                and manifest.get('source_hash') == replacement['source_hash']
                and manifest_identity == replacement['manifest_identity_hash']):
            raise ValueError('fixed197:current_canonical213_manifest_required')
        actual_ref = {'path':str(manifest_path.relative_to(PROJECT_ROOT)), 'bytes':len(raw),
                      'sha256':hashlib.sha256(raw).hexdigest()}
        if (json.dumps(authority['canonical_manifest_ref'],sort_keys=True,separators=(',',':'),allow_nan=False)
                != json.dumps(actual_ref,sort_keys=True,separators=(',',':'),allow_nan=False)):
            raise ValueError('fixed197:manifest_whole_ref')
    elif (type(authority['canonical_manifest_ref']) is not dict
            or set(authority['canonical_manifest_ref']) != {'path','bytes','sha256'}
            or authority['canonical_manifest_ref']['path'] != '11_packages/local-worker-client_windows_v1_manifest.json'
            or type(authority['canonical_manifest_ref']['bytes']) is not int
            or not 0 < authority['canonical_manifest_ref']['bytes'] <= 1048576
            or type(authority['canonical_manifest_ref']['sha256']) is not str
            or not re.fullmatch(r'[0-9a-f]{64}',authority['canonical_manifest_ref']['sha256'])):
        raise ValueError('fixed197:accepted_manifest_ref_shape')
    return authority, ref


def fixed197_activation_abort_plan(task: dict, duplicate: dict, *, duplicate_has_result: bool) -> dict:
    """Pure plan from original canonical objects; original lock/writer owns commit."""
    authority, ref = fixed197_activation_abort_authority(task)
    if type(duplicate_has_result) is not bool:
        raise ValueError('fixed197:typed_duplicate_result_state')
    binding = self_update_activation_binding(task)
    if worker_activation_forward_proof(task):
        raise ValueError('fixed197:already_activated212')
    duplicate_update = None
    if duplicate:
        p = duplicate.get('params') if type(duplicate.get('params')) is dict else {}
        if not (duplicate.get('task_id') == 'worker-self-update-local-01-001-198'
                and duplicate.get('target_node') == 'local-01'
                and str(duplicate.get('task_type') or '').lower().replace('-','_') == 'worker_self_update'
                and duplicate.get('status') == 'pending'
                and all(k not in duplicate or duplicate[k] is None or (type(duplicate[k]) is str and duplicate[k]=='')
                    for k in ('claim_id','claimed_by','worker_generation','result_id','result_status',
                    'claimed_at','running_at','running_by','lease_token_sha256','lease_expires_at'))
                and not duplicate_has_result
                and self_update_task_target(duplicate) == (binding['target_worker_version'],binding['target_package_hash'])
                and p.get('source_hash') == binding['target_source_hash']
                and p.get('manifest_identity_hash') == binding['target_manifest_identity_hash']):
            raise ValueError('fixed197:198_not_unclaimed_same_target_pending')
        duplicate_update = dict(duplicate)
    elif duplicate_has_result:
        raise ValueError('fixed197:198_result_without_canonical_task')
    timestamp = now_iso()
    if duplicate_update is not None:
        duplicate_update.update(event='task_lifecycle', timestamp=timestamp, status='superseded',
            result_status='superseded', superseded_by=task['task_id'],
            superseded_reason='fixed Root-approved failed212 activation aborted for separately approved213 replacement')
    event = {'event':'worker_package_activation_aborted_for_approved_forward_replacement',
        'schema':'fixed197_approved213_activation_abort_receipt_v1',
        'activation_state':'ABORTED_FOR_APPROVED_FORWARD_REPLACEMENT', 'timestamp':timestamp,
        **binding, 'approval_ref':ref, 'replacement':authority['replacement'],
        'canonical_manifest_ref':authority['canonical_manifest_ref'],
        'failure_review_ref':authority['failure_review_ref'],
        'replacement_review_ref':authority['replacement_review_ref'],
        'historical_task_status_preserved':'completed', 'historical_result_or_finance_write':False}
    command_id = 'fixed197_approved213_abort:' + ref['sha256']
    return {'command_id':command_id, 'command_type':'fixed197_approved213_activation_abort',
        'event':event, 'duplicate_update':duplicate_update, 'approval_ref':ref}


def worker_activation_abort_disposition(task: dict) -> dict:
    """Consume only the one Root-authorized accepted package abort, not a HB."""
    if task.get('task_id') != 'worker-self-update-local-01-001-197':
        return {}
    try:
        for row in reversed(read_jsonl(PROJECT_ROOT / '14_ledgers' / 'root_package_events.jsonl', limit=0)):
            if not (row.get('event') == 'worker_package_activation_aborted_for_approved_forward_replacement'
                    and row.get('schema') == 'fixed197_approved213_activation_abort_receipt_v1'
                    and row.get('activation_state') == 'ABORTED_FOR_APPROVED_FORWARD_REPLACEMENT'
                    and row.get('historical_task_status_preserved') == 'completed'):
                continue
            accepted = parse_iso(row.get('timestamp'))
            if not accepted or not accepted.tzinfo or accepted > datetime.now(timezone.utc):
                continue
            authority, ref = fixed197_activation_abort_authority(task, accepted_at=accepted)
            binding = self_update_activation_binding(task, require_result=False)
            expected = {'event':'worker_package_activation_aborted_for_approved_forward_replacement',
                'schema':'fixed197_approved213_activation_abort_receipt_v1',
                'activation_state':'ABORTED_FOR_APPROVED_FORWARD_REPLACEMENT',
                'timestamp':row['timestamp'], **binding, 'approval_ref':ref,
                'replacement':authority['replacement'], 'canonical_manifest_ref':authority['canonical_manifest_ref'],
                'failure_review_ref':authority['failure_review_ref'],
                'replacement_review_ref':authority['replacement_review_ref'],
                'historical_task_status_preserved':'completed', 'historical_result_or_finance_write':False}
            actual = {k:v for k,v in row.items() if not k.startswith('_v8_')}
            if (json.dumps(actual,sort_keys=True,separators=(',',':'),allow_nan=False)
                    == json.dumps(expected,sort_keys=True,separators=(',',':'),allow_nan=False)
                    and package_activation_canonical_record(row,'fixed197_approved213_activation_abort')):
                return row
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error):
        pass
    return {}


def worker_activation_forward_proof(task: dict) -> dict:
    # An already canonical verification must survive the hot result-tail cache
    # rotating; its original result ID/hash remain bound by the canonical task.
    binding = self_update_activation_binding(task, require_result=False)
    if not binding:
        return {}
    for row in reversed(read_jsonl(PROJECT_ROOT / '14_ledgers' / 'root_package_events.jsonl', limit=0)):
        expected_checks = {"accepted_staging_receipt", "node_bound", "authoritative", "canonical_current",
            "node_id", "version", "package_hash", "source_hash", "runtime_source_hash",
            "manifest_identity_hash", "activation_nonce", "new_generation", "worker_generation", "runtime_pid", "fresh_new_process"}
        checks = row.get("activation_checks")
        if not (row.get("event") == "worker_activation_forward_verified"
                and row.get("activation_state") == "ACTIVE_VERIFIED_FORWARD"
                and row.get("schema") == "canonical_self_update_activation_forward_verification_v1"
                and all(type(row.get(k)) is type(v) and row.get(k) == v for k, v in binding.items())
                and isinstance(checks, dict) and set(checks) == expected_checks
                and all(v is True for v in checks.values())
                and isinstance(row.get("activated_runtime_instance_id"), str)
                and re.fullmatch(r"[0-9a-f]{32}", row["activated_runtime_instance_id"])
                and row["activated_runtime_instance_id"] != binding["previous_worker_generation"]
                and type(row.get("activated_runtime_pid")) is int and row["activated_runtime_pid"] > 0
                and row.get("historical_task_status_preserved") == "completed"
                and package_activation_canonical_record(row, "worker_activation_forward_verification")):
            continue
        started = parse_iso(row.get("activated_process_started_at") or "")
        heartbeat = parse_iso(row.get("canonical_heartbeat_timestamp") or "")
        verified = parse_iso(row.get("activation_verified_at") or "")
        staged = parse_iso(task.get("activation_result_received_at") or "")
        if (started and heartbeat and verified and staged
                and all(v.tzinfo for v in (started, heartbeat, verified, staged))
                and staged <= started <= heartbeat <= verified <= datetime.now(timezone.utc)
                and row.get("timestamp") == row.get("activation_verified_at")):
            return row
    return {}


def worker_activation_obligation(task: dict) -> bool:
    kind = self_update_activation_kind(task)
    return bool(kind and not (kind == "recovery_terminal_activation_pending"
                             and (worker_activation_forward_proof(task) or worker_activation_abort_disposition(task))))


def worker_activation_record_checks(record: dict, task: dict, binding: dict) -> dict:
    """A new transport observation must also be the fresh canonical generation."""
    current = latest_node_record(str(record.get("node_id") or ""))
    keys = ("node_id", "worker_version", "package_hash", "source_hash", "runtime_source_hash",
            "manifest_identity_hash", "runtime_instance_id", "worker_generation", "runtime_pid", "process_started_at",
            "activation_nonce", "timestamp", "credential_scope")
    observed = parse_iso(record.get("timestamp") or "")
    started = parse_iso(record.get("process_started_at") or "")
    staged = parse_iso(task.get("activation_result_received_at") or "")
    now = datetime.now(timezone.utc)
    clock_ok = bool(observed and started and staged and observed.tzinfo and started.tzinfo and staged.tzinfo
                    and staged <= started <= observed <= now
                    and (now - observed).total_seconds() <= HEARTBEAT_STALE_SECONDS)
    authoritative, _ = heartbeat_identity_authority(record)
    return {
        "accepted_staging_receipt": bool(binding),
        "node_bound": record.get("credential_scope") == "node_bound",
        "authoritative": authoritative and record.get("canonical_authoritative") is True,
        "canonical_current": current.get("canonical_authoritative") is True
            and current.get("identity_conflict") is not True
            and all(type(current.get(k)) is type(record.get(k)) and current.get(k) == record.get(k) for k in keys),
        "node_id": record.get("node_id") == task.get("target_node"),
        "version": normalize_worker_version(record.get("worker_version")) == binding.get("target_worker_version"),
        "package_hash": record.get("package_hash") == binding.get("target_package_hash"),
        "source_hash": record.get("source_hash") == binding.get("target_source_hash"),
        "runtime_source_hash": record.get("runtime_source_hash") == binding.get("target_source_hash"),
        "manifest_identity_hash": record.get("manifest_identity_hash") == binding.get("target_manifest_identity_hash"),
        "activation_nonce": bool(binding) and record.get("activation_nonce") == task.get("activation_nonce"),
        "new_generation": isinstance(record.get("runtime_instance_id"), str)
            and bool(re.fullmatch(r"[0-9a-f]{32}", record["runtime_instance_id"]))
            and record["runtime_instance_id"] != task.get("worker_generation"),
        "worker_generation": record.get("worker_generation") == record.get("runtime_instance_id"),
        "runtime_pid": type(record.get("runtime_pid")) is int and record["runtime_pid"] > 0,
        "fresh_new_process": clock_ok,
    }


def complete_pending_worker_activation(record: dict) -> list[str]:
    # Serialize activation with result acceptance, recovery, dedupe and claims.
    with TASK_CLAIM_LOCK.open("a+b") as lifecycle_lock:
        fcntl.flock(lifecycle_lock.fileno(), fcntl.LOCK_EX)
        v8_project_pending(root=PROJECT_ROOT)
        return _complete_pending_worker_activation_locked(record)


def _complete_pending_worker_activation_locked(record: dict) -> list[str]:
    completed = []
    for task_id, task in latest_task_states().items():
        kind = self_update_activation_kind(task)
        if not kind or not worker_activation_obligation(task):
            continue
        if task.get("target_node") != record.get("node_id"):
            continue
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        if task_type != "worker_self_update":
            continue
        binding = self_update_activation_binding(task)
        checks = worker_activation_record_checks(record, task, binding)
        if not all(checks.values()):
            continue
        if worker_activation_record_checks(record, task, binding) != checks:
            continue
        if kind == "recovery_terminal_activation_pending":
            # The historical recovery-completed lifecycle, lease and finance stay
            # untouched. This distinct canonical event closes only activation.
            verified_at = now_iso()
            proof = {"event": "worker_activation_forward_verified", "timestamp": verified_at,
                     "schema": "canonical_self_update_activation_forward_verification_v1",
                     "activation_state": "ACTIVE_VERIFIED_FORWARD", **binding,
                     "activation_verified_at": verified_at, "activation_checks": checks,
                     "activated_runtime_instance_id": record["runtime_instance_id"],
                     "activated_runtime_pid": record["runtime_pid"],
                     "activated_process_started_at": record["process_started_at"],
                     "canonical_heartbeat_timestamp": record["timestamp"],
                     "historical_task_status_preserved": task["status"]}
            projections = [(PROJECT_ROOT / '14_ledgers' / 'root_package_events.jsonl', proof)]
            for other_id, other in latest_task_states().items():
                if (other_id == task_id or other.get("target_node") != record["node_id"]
                        or other.get("status") not in {"pending", "claimed", "running"}
                        or str(other.get("task_type") or "").lower().replace("-", "_") not in
                            {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}):
                    continue
                other_params = other.get("params") if isinstance(other.get("params"), dict) else {}
                if (self_update_task_target(other) != (binding["target_worker_version"], binding["target_package_hash"])
                        or other_params.get("source_hash") != binding["target_source_hash"]
                        or other_params.get("manifest_identity_hash") != binding["target_manifest_identity_hash"]):
                    continue
                update = dict(other)
                update.update(event="task_lifecycle", timestamp=verified_at, status="superseded",
                    result_status="superseded", superseded_by=task_id,
                    superseded_reason="worker activation separately verified after historical results-first recovery")
                projections.append((TASKS_LEDGER, update))
            identity = json.dumps({**binding, "activated_runtime_instance_id": record["runtime_instance_id"]},
                                  ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            v8_submit_command("worker_activation_forward:" + hashlib.sha256(identity.encode()).hexdigest(),
                "worker_activation_forward_verification", projections, root=PROJECT_ROOT,
                metadata={"node_id": record["node_id"], "task_id": task_id,
                          "source_result_id": binding["source_result_id"], "historical_status_write": False})
            # No retry/rematerialization of historical business or finance occurs
            # in this distinct forward-only acceptance of an already terminal task.
            completed.append(task_id)
            continue
        update = dict(task)
        update.update({
            "event": "task_lifecycle",
            "timestamp": now_iso(),
            "status": "completed",
            "result_status": "success",
            "activation_state": "ACTIVE_VERIFIED",
            "activation_verified_at": now_iso(),
            "activated_runtime_instance_id": record.get("runtime_instance_id"),
            "activated_runtime_pid": record.get("runtime_pid"),
            "activated_process_started_at": record.get("process_started_at"),
            "activation_checks": checks,
        })
        append_jsonl(TASKS_LEDGER, update)
        supersede_other_self_update_tasks(
            record.get("node_id", ""),
            task_id,
            "worker activation verified by new runtime heartbeat",
        )
        create_retry_tasks_after_upgrade(record.get("node_id", ""))
        completed.append(task_id)
    return completed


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


def normalize_asset(value: str) -> str:
    text = str(value or "").strip().upper()
    text = text.replace(" ", "")
    if ":" in text:
        text = text.split(":", 1)[0]
    return text


def asset_slug(value: str) -> str:
    return normalize_asset(value).replace("/", "_").replace(":", "_").lower()


def active_asset_hot_lane() -> dict:
    try:
        state = json.loads(ASSET_HOT_LANE_STATE.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or not state.get("active"):
            return {}
        expires = parse_iso(state.get("expires_at") or "")
        if expires and expires <= datetime.now(timezone.utc):
            return {}
        return state
    except Exception:
        return {}


def task_asset_value(task: dict) -> str:
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    return str(
        task.get("asset")
        or task.get("pair")
        or params.get("hot_lane_asset")
        or params.get("asset")
        or params.get("pair")
        or (params.get("pairs") or [""])[0] if isinstance(params.get("pairs"), list) and params.get("pairs") else ""
    )


def task_matches_hot_lane(task: dict, hot_lane: dict | None = None) -> bool:
    hot_lane = hot_lane or active_asset_hot_lane()
    if not hot_lane:
        return False
    hot_asset = normalize_asset(hot_lane.get("asset") or hot_lane.get("pair") or "")
    if not hot_asset:
        return False
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    task_asset = normalize_asset(task_asset_value(task))
    if task_asset and task_asset == hot_asset:
        return True
    text = json.dumps({
        "task_id": task.get("task_id"),
        "campaign_id": task.get("campaign_id") or params.get("campaign_id"),
        "dedup_key": task.get("dedup_key") or params.get("dedup_key"),
        "hot_lane_asset": params.get("hot_lane_asset"),
    }, ensure_ascii=False).lower()
    slug = asset_slug(hot_asset)
    return bool(slug and slug in text)


def task_protected_hot(task: dict, hot_lane: dict | None = None) -> bool:
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    if task.get("protected") or params.get("protected") or task.get("hot_lane") or params.get("hot_lane"):
        return True
    lease_until = task.get("protected_lease_until") or params.get("protected_lease_until")
    if lease_until:
        lease_ts = parse_iso(lease_until)
        if lease_ts and lease_ts > datetime.now(timezone.utc):
            return True
    return task_matches_hot_lane(task, hot_lane)


def task_has_result(task_id: str, task_state: dict | None = None) -> bool:
    return bool(latest_result_for_task_light(task_id, task_state))


def task_latest_result(task_id: str, task_state: dict | None = None) -> dict:
    return latest_result_for_task_light(task_id, task_state)


def latest_result_time(task_id: str, task_state: dict | None = None):
    record = task_latest_result(task_id, task_state)
    return parse_iso(record.get("timestamp") or record.get("submitted_at") or "")


def task_has_evidence(task_id: str) -> bool:
    return task_id in latest_evidence_by_task()


def latest_evidence_time(task_id: str):
    record = latest_evidence_by_task().get(task_id, {})
    return parse_iso(record.get("timestamp") or "")


def task_completion_truth(task_id: str, task_state: dict | None = None) -> dict:
    """Return result/evidence-backed terminal truth for a worker current_task.

    Worker heartbeats can lag behind task result submission. In that case the
    hub should release the residual current_task instead of creating a
    worker_state_reset task and making the worker redo already completed work.
    """
    if not task_id:
        return {"release_current_task": False}

    state = task_state or latest_task_states().get(task_id, {})
    task_status = str(state.get("status") or "").lower()
    result = task_latest_result(task_id, state)
    evidence = latest_evidence_by_task().get(task_id, {})

    if worker_activation_obligation(state):
        return {
            "release_current_task": False,
            "truth_source": "self_update_activation_still_required",
            "release_status": task_status,
            "task_status": task_status,
            "result_status": str(result.get("status") or "").lower(),
            "result_timestamp": result.get("timestamp") or result.get("submitted_at") or "",
            "evidence_timestamp": evidence.get("timestamp") or "",
            "has_result": bool(result), "has_evidence": bool(evidence),
            "activation_pending": True,
        }

    if result:
        result_status = str(result.get("status") or "").lower()
        release_status = {
            "success": "completed",
            "completed": "completed",
            "accepted": "accepted",
            "failed": "failed",
            "partial": "partial",
        }.get(result_status, result_status or task_status or "completed")
        return {
            "release_current_task": True,
            "truth_source": "result",
            "release_status": release_status,
            "task_status": task_status,
            "result_status": result_status,
            "result_timestamp": result.get("timestamp") or result.get("submitted_at") or "",
            "evidence_timestamp": evidence.get("timestamp") or "",
            "has_result": True,
            "has_evidence": bool(evidence),
        }

    if evidence and task_status in STATE_STALE_TASK_STATUSES:
        return {
            "release_current_task": True,
            "truth_source": "terminal_lifecycle_with_evidence",
            "release_status": task_status,
            "task_status": task_status,
            "result_status": "",
            "result_timestamp": "",
            "evidence_timestamp": evidence.get("timestamp") or "",
            "has_result": False,
            "has_evidence": True,
        }

    return {
        "release_current_task": False,
        "truth_source": "",
        "release_status": task_status,
        "task_status": task_status,
        "result_status": "",
        "result_timestamp": "",
        "evidence_timestamp": evidence.get("timestamp") or "",
        "has_result": False,
        "has_evidence": bool(evidence),
    }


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
        "has_result": task_has_result(task_id, current),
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
        if task_has_result(task_id, task) or task_has_evidence(task_id):
            continue
        lease_expires = parse_iso(task.get("lease_expires_at") or "")
        if lease_expires and lease_expires > datetime.now(timezone.utc):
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


def write_recovery_evidence(
    node_id: str,
    task_id: str,
    payload: dict,
    *,
    evidence_type: str = "stale_current_task_recovery",
) -> dict:
    timestamp = now_iso()
    content = dict(payload)
    content.update({
        "event": evidence_type,
        "node_id": node_id,
        "task_id": task_id,
        "created_at": timestamp,
        "evidence_type": evidence_type,
    })
    content_bytes = json.dumps(content, ensure_ascii=False, indent=2).encode("utf-8")
    content_sha256 = hashlib.sha256(content_bytes).hexdigest()
    stem = f"{timestamp[:19].replace(':', '-')}_{node_id}_{evidence_type}_{task_id}"
    # Preserve the human-readable prefix, but identity is the complete raw hash.
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", stem)[:150]
    safe_name = f"{stem}_{content_sha256}.json"
    dest = EVIDENCE_INBOX / safe_name
    publish_recovery_evidence_bytes(dest, content_bytes)
    record = {
        "event": "evidence_upload",
        "node_id": node_id,
        "task_id": task_id,
        "evidence_type": evidence_type,
        "filename": dest.name,
        "stored_as": dest.name,
        "size_bytes": len(content_bytes),
        "content_sha256": content_sha256,
        "timestamp": timestamp,
        "source": "cloud-hub-api",
        "storage_contract": "recovery_evidence_content_sha256_no_replace_v1",
    }
    record.update(evidence_identity_context(task_id, content))
    append_jsonl(EVIDENCE_INDEX, record)
    remember_evidence_record(record)
    return record


def recover_stale_current_task_if_needed(node_id: str, state: dict | None = None) -> dict | None:
    state = state or worker_state_info(node_id)
    current_task = state.get("raw_current_task") or state.get("current_task") or ""
    if not current_task:
        return None
    if state.get("current_task_release_id"):
        return None

    # Keep the fresh read, decision and canonical projection in one claim-lock scope.
    with TASK_CLAIM_LOCK.open("a+b") as lifecycle_lock:
        fcntl.flock(lifecycle_lock.fileno(), fcntl.LOCK_EX)
        v8_project_pending(root=PROJECT_ROOT)
        state = worker_state_info(node_id)
        fresh_task = state.get("raw_current_task") or state.get("current_task") or ""
        if fresh_task != current_task or state.get("current_task_release_id"):
            return None
        task_state = latest_task_states().get(current_task, {})
        if task_state.get("current_task_release_id"):
            return None
        task_type = str(task_state.get("task_type") or "").lower().replace("_", "-")
        normalized_type = str(task_state.get("task_type") or "").lower().replace("-", "_")
        completion_truth = task_completion_truth(current_task, task_state)
        if completion_truth.get("activation_pending") is True:
            return None
        since_text = task_state.get("running_at") or task_state.get("claimed_at") or task_state.get("timestamp") or state.get("last_heartbeat")
        since_dt = parse_iso(since_text)
        age_seconds = max(0.0, (datetime.now(timezone.utc) - since_dt).total_seconds()) if since_dt else 0.0

        latest_result = latest_result_time(current_task, task_state)
        latest_evidence = latest_evidence_time(current_task)
        result_after_start = bool(since_dt and latest_result and latest_result >= since_dt)
        evidence_after_start = bool(since_dt and latest_evidence and latest_evidence >= since_dt)
        has_prior_success = bool(task_latest_result(current_task, task_state).get("status") == "success" or task_has_evidence(current_task))

        # Installation age is not completion. Modern claims can still own a live
        # child process even if no final evidence has been uploaded yet.
        params = task_state.get("params") or {}
        fenced_or_versioned = bool(
            task_state.get("lease_fencing_required") or task_state.get("claim_id")
            or task_state.get("lease_expires_at")
            or (isinstance(params, dict) and "versioned_upgrade" in params)
        )
        release_allowed = (
            not fenced_or_versioned and has_prior_success
            and (normalized_type in INSTALL_TASK_TYPES or "install" in normalized_type)
        )
        truth_backed_release = bool(completion_truth.get("release_current_task"))
        if not truth_backed_release:
            if not since_dt:
                return None
            if age_seconds < STALE_CURRENT_TASK_SECONDS:
                return None
            if not release_allowed or result_after_start or evidence_after_start:
                return None
            recovery_status = "stale_current_task"
            recovery_result_status = "stale_current_task_recovered"
            reason = (
                f"current_task {current_task} exceeded {STALE_CURRENT_TASK_SECONDS}s without new evidence/result; "
                "install task already has prior evidence/result and is treated as stale residual"
            )
        else:
            recovery_status = completion_truth.get("release_status") or task_state.get("status") or "completed"
            recovery_result_status = "current_task_released_result_evidence_truth"
            reason = (
                f"current_task {current_task} points to task already backed by "
                f"{completion_truth.get('truth_source')}; release stale heartbeat residual and skip worker_state_reset"
            )

        release_id = uuid.uuid4().hex[:12]
        evidence_type = (
            "current_task_terminal_release"
            if truth_backed_release
            else "stale_current_task_recovery"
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
            "completion_truth": completion_truth,
            "heartbeat_ok": state.get("heartbeat_ok"),
            "process_visibility": "hub_cannot_inspect_local_child_process; release only when result/evidence truth or idempotent install residual proves reset is unnecessary",
            "stale_current_task_recovered": not truth_backed_release,
            "current_task_terminal_released": truth_backed_release,
            "can_claim_task": True,
        }, evidence_type=evidence_type)

        update = dict(task_state) if task_state else {"task_id": current_task}
        update.update({
            "event": "task_lifecycle",
            "timestamp": now_iso(),
            "task_id": current_task,
            "status": recovery_status,
            "current_task_release_status": recovery_result_status,
            "previous_status": task_state.get("status"),
            "released_at" if truth_backed_release else "stale_at": now_iso(),
            "release_reason" if truth_backed_release else "stale_reason": reason,
            "recovery_evidence": evidence.get("stored_as"),
            "current_task_release_id": release_id,
            "current_task_cleanup_owner": "results_first_recovery_guard" if truth_backed_release else "stale_recovery",
        })
        if not truth_backed_release:
            update["result_status"] = recovery_result_status
        append_jsonl(TASKS_LEDGER, update)
        record = {
            "event": "current_task_released" if truth_backed_release else "stale_current_task_recovered",
            "timestamp": now_iso(),
            "node_id": node_id,
            "task_id": current_task,
            "release_id": release_id,
            "worker_status": "idle",
            "current_task": "",
            "raw_current_task": current_task,
            "can_claim_task": True,
            "stale_current_task_recovered": not truth_backed_release,
            "current_task_terminal_released": truth_backed_release,
            "release_reason" if truth_backed_release else "stale_reason": reason,
            "recovery_evidence": evidence.get("stored_as"),
            "completion_truth": completion_truth,
            "current_task_cleanup_owner": "results_first_recovery_guard" if truth_backed_release else "stale_recovery",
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
    task_states = latest_task_states()
    activation_pending_ids = sorted(task_id for task_id, task in task_states.items()
        if task.get("target_node") == node_id and worker_activation_obligation(task))
    release_record = latest_current_task_release(node_id, raw_current_task) if raw_current_task else {}
    task_state = task_states.get(raw_current_task, {}) if raw_current_task else {}
    if raw_current_task in activation_pending_ids:
        release_record = {}  # Historical premature release is retained, not reused as activation.
    completion_truth = task_completion_truth(raw_current_task, task_state) if raw_current_task else {"release_current_task": False}
    result_or_evidence_released = bool(completion_truth.get("release_current_task"))
    current_task = "" if release_record or result_or_evidence_released else raw_current_task
    status = task_state.get("status")
    task_type = str(task_state.get("task_type") or "").lower().replace("-", "_")
    is_maintenance_current = task_type in MAINTENANCE_TASK_TYPES
    raw_status = node.get("status") or node.get("current_mode") or ""
    worker_status = "idle" if not current_task else (raw_status or "busy")
    heartbeat_text = node.get("timestamp") or node.get("last_seen") or ""
    heartbeat_dt = parse_iso(heartbeat_text)
    heartbeat_age_seconds = (
        max(0.0, (datetime.now(timezone.utc) - heartbeat_dt).total_seconds())
        if heartbeat_dt
        else None
    )
    heartbeat_ok = bool(
        heartbeat_dt
        and heartbeat_age_seconds is not None
        and heartbeat_age_seconds <= HEARTBEAT_STALE_SECONDS
    )
    event_id = stale_event_id_for(node_id, raw_current_task, status or "unknown") if raw_current_task else ""
    completed_resets = latest_completed_reset_by_event(node_id)
    reset_completed = bool(event_id and event_id in completed_resets)
    state_stale = bool(current_task and status in STATE_STALE_TASK_STATUSES and not is_maintenance_current and not reset_completed)
    can_claim_task = bool(heartbeat_ok and not current_task and not state_stale and not activation_pending_ids)
    return {
        "node_id": node_id,
        "worker_status": worker_status,
        "current_task": current_task,
        "raw_current_task": raw_current_task,
        "current_task_status": status or "none",
        "current_task_type": task_type or "none",
        "maintenance_current_task": is_maintenance_current,
        "last_heartbeat": node.get("timestamp") or node.get("last_seen") or "",
        "heartbeat_age_seconds": heartbeat_age_seconds,
        "heartbeat_stale_threshold_seconds": HEARTBEAT_STALE_SECONDS,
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
        "stale_current_task_recovered": bool(
            release_record.get("event") == "stale_current_task_recovered"
        ),
        "current_task_terminal_released": bool(
            release_record.get("event") == "current_task_released"
            or result_or_evidence_released
        ),
        "current_task_release_id": release_record.get("release_id", ""),
        "current_task_recovery_evidence": release_record.get("recovery_evidence", ""),
        "current_task_completion_truth": completion_truth,
        "worker_activation_pending": bool(activation_pending_ids),
        "worker_activation_pending_task_ids": activation_pending_ids,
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


# ── POST /api/node/credential/activate ───────────────────

@app.post("/api/node/credential/activate")
def activate_node_credential(
    body: NodeCredentialActivationRequest,
    request: Request,
    auth: dict = Depends(auth_required),
):
    """Atomically promote an HTTPS bootstrap session to one random node secret.

    Claim-time activation made the worker need a credential before it could
    claim the credential task. The bootstrap secret is accepted only for the
    active node, over TLS, after its desired runtime identity is proven.
    """
    auth = require_node_auth(auth, body.node_id)
    require_secure_bootstrap_transport(request, auth)
    if auth.get("scope") != "bootstrap_shared":
        raise HTTPException(status_code=409, detail="Bootstrap credential activation is not required")
    if body.node_id not in active_worker_nodes():
        raise HTTPException(status_code=403, detail="Node is retired from the active topology")

    record = {
        "node_id": body.node_id,
        "hostname": body.hostname,
        "os": body.os,
        "cpu_cores": body.cpu_cores,
        "memory_gb": body.memory_gb,
        "worker_version": body.worker_version,
        "package_hash": body.package_hash,
        "source_hash": body.source_hash,
        "runtime_source_hash": body.runtime_source_hash,
        "package_identity_status": body.package_identity_status,
        "manifest_identity_hash": body.manifest_identity_hash,
        "runtime_instance_id": body.runtime_instance_id,
        "runtime_pid": body.runtime_pid,
        "process_started_at": body.process_started_at,
        "activation_nonce": body.activation_nonce,
        "startup_owner": body.startup_owner,
        "capabilities": body.capabilities,
        "supported_task_types": body.supported_task_types,
        "timestamp": now_iso(),
    }
    authoritative, reason = node_registration_authority(record)
    if not authoritative:
        raise HTTPException(status_code=409, detail=f"Runtime identity is not eligible for credential activation: {reason}")

    try:
        previous_payload = json.loads(WORKER_NODE_CREDENTIALS.read_text(encoding="utf-8"))
        nodes = previous_payload.get("nodes", {}) if isinstance(previous_payload, dict) else {}
    except (OSError, ValueError, TypeError):
        nodes = {}
    nodes = dict(nodes) if isinstance(nodes, dict) else {}
    previous = nodes.get(body.node_id) if isinstance(nodes.get(body.node_id), dict) else {}
    token = secrets.token_urlsafe(48)
    token_sha256 = hashlib.sha256(token.encode("utf-8")).hexdigest()
    identity_hash = hashlib.sha256(
        json.dumps(
            {
                key: record.get(key)
                for key in (
                    "node_id", "hostname", "worker_version", "package_hash",
                    "runtime_source_hash", "manifest_identity_hash", "runtime_instance_id",
                )
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    generation = f"random-node-v1-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:12]}"
    nodes[body.node_id] = {
        "status": "active",
        "generation": generation,
        "credential_id": token_sha256[:16],
        "token_sha256": token_sha256,
        "issued_at": now_iso(),
        "activation_identity_sha256": identity_hash,
        "previous_credential_id": str(previous.get("credential_id") or ""),
        "lifecycle": "bootstrap_to_random_node_bound_v1",
    }
    write_worker_credential_registry(nodes)
    append_jsonl(CREDENTIAL_INCIDENTS_LEDGER, {
        "event": "worker_random_node_credential_issued",
        "timestamp": now_iso(),
        "node_id": body.node_id,
        "generation": generation,
        "credential_id": token_sha256[:16],
        "credential_fingerprint_sha256": token_sha256,
        "activation_identity_sha256": identity_hash,
        "previous_credential_id": str(previous.get("credential_id") or ""),
        "transport": "https_pinned_ca",
        "token_material_logged": False,
    })
    return {
        "status": "issued",
        "node_id": body.node_id,
        "credential_scope": "node_bound",
        "credential_id": token_sha256[:16],
        "credential_generation": generation,
        "token": token,
    }


# ── POST /api/node/register ──────────────────────────────


def ensure_node_bound_auth_canary(node_id: str, record: dict, auth: dict) -> str:
    """Emit one non-trading proof only after a real random-credential registration."""
    if node_id not in active_worker_nodes() or auth.get("scope") != "node_bound":
        return ""
    package_hash = str(record.get("package_hash") or "").lower()
    if len(package_hash) != 64:
        return ""
    task_id = f"worker-auth-canary-{node_id}-{package_hash[:12]}"
    states = latest_task_states()
    if task_id in states:
        return ""
    timestamp = now_iso()
    append_jsonl(TASKS_LEDGER, {
        "event": "task_created",
        "timestamp": timestamp,
        "created_at": timestamp,
        "task_id": task_id,
        "task_type": "smoke_test",
        "target_node": node_id,
        "mode": "light",
        "status": "pending",
        "research_only": True,
        "engineering_canary": True,
        "dedup_key": f"node_bound_auth_canary:{node_id}:{package_hash}",
        "reason": "first canonical node-bound registration for the current immutable package",
        "params": {
            "auth_canary": True,
            "expected_credential_scope": "node_bound",
            "expected_package_hash": package_hash,
            "trading_boundary": "none",
        },
    })
    append_task_generation({
        "event": "node_bound_auth_canary_created",
        "generation_id": f"node-bound-auth-canary-{node_id}-{package_hash[:12]}",
        "target_node": node_id,
        "task_id": task_id,
        "task_type": "smoke_test",
        "reason": "canonical random node credential registration",
    })
    return task_id


@app.post("/api/node/register")
def node_register(body: NodeRegisterRequest, request: Request, auth: dict = Depends(auth_required)):
    auth = require_node_auth(auth, body.node_id)
    require_secure_bootstrap_transport(request, auth)
    record = {
        "event": "node_register",
        "node_id": body.node_id,
        "hostname": body.hostname,
        "os": body.os,
        "cpu_cores": body.cpu_cores,
        "memory_gb": body.memory_gb,
        "worker_version": body.worker_version,
        "package_hash": body.package_hash,
        "source_hash": body.source_hash,
        "runtime_source_hash": body.runtime_source_hash,
        "package_identity_status": body.package_identity_status,
        "manifest_identity_hash": body.manifest_identity_hash,
        "runtime_instance_id": body.runtime_instance_id,
        "runtime_pid": body.runtime_pid,
        "process_started_at": body.process_started_at,
        "activation_nonce": body.activation_nonce,
        "startup_owner": body.startup_owner,
        "capabilities": body.capabilities,
        "supported_task_types": body.supported_task_types,
        "credential_scope": auth.get("scope"),
        "credential_id": auth.get("credential_id"),
        "timestamp": now_iso(),
    }
    authoritative, authority_reason = node_registration_authority(record)
    record["canonical_authoritative"] = authoritative
    record["registration_authority_reason"] = authority_reason
    append_jsonl(NODES_LEDGER, record)
    if authoritative:
        update_latest_node_state(
            body.node_id,
            record,
            identity_authoritative=True,
            authority_reason=authority_reason,
        )
    else:
        record_registration_rejection(record, authority_reason)
    auth_canary_task_id = ensure_node_bound_auth_canary(body.node_id, record, auth) if authoritative else ""
    return {
        "status": "registered",
        "node_id": body.node_id,
        "hostname": body.hostname,
        "registration_authority": "canonical" if authoritative else "observed_not_authoritative",
        "canonical_state_updated": authoritative,
        "registration_authority_reason": authority_reason,
        "auth_canary_task_id": auth_canary_task_id,
        **worker_auth_response(auth, body.node_id),
    }


# ── POST /api/node/heartbeat ─────────────────────────────

@app.post("/api/node/heartbeat")
def node_heartbeat(body: HeartbeatRequest, request: Request, auth: dict = Depends(auth_required)):
    auth = require_node_auth(auth, body.node_id)
    require_secure_bootstrap_transport(request, auth)
    record = {
        "event": "heartbeat",
        "node_id": body.node_id,
        "hostname": body.hostname,
        "status": body.status,
        "cpu_percent": body.cpu_percent,
        "memory_used_gb": body.memory_used_gb,
        "disk_free_gb": body.disk_free_gb,
        "worker_version": body.worker_version,
        "package_hash": body.package_hash,
        "source_hash": body.source_hash,
        "runtime_source_hash": body.runtime_source_hash,
        "package_identity_status": body.package_identity_status,
        "manifest_identity_hash": body.manifest_identity_hash,
        "runtime_instance_id": body.runtime_instance_id,
        "runtime_pid": body.runtime_pid,
        "process_started_at": body.process_started_at,
        "activation_nonce": body.activation_nonce,
        "startup_owner": body.startup_owner,
        "capabilities": body.capabilities,
        "supported_task_types": body.supported_task_types,
        "current_mode": body.current_mode or body.status,
        "current_task": body.current_task,
        "current_claim_id": body.current_claim_id,
        "worker_generation": body.worker_generation or body.runtime_instance_id,
        "credential_scope": auth.get("scope"),
        "credential_id": auth.get("credential_id"),
        "last_seen": body.last_seen or now_iso(),
        "hub_http_health": observed_worker_http_health(body.hub_http_health),
        "deterministic_resources": body.deterministic_resources,
        "owned_leaf_native_sample": __import__("qf_owned_leaf_resource_v2").observed_sample(body.owned_leaf_native_sample),
        "timestamp": now_iso(),
    }
    authoritative, authority_reason = heartbeat_identity_authority(record)
    record["canonical_authoritative"] = authoritative
    record["registration_authority_reason"] = authority_reason
    append_jsonl(HEARTBEATS_LEDGER, record)
    update_latest_node_state(
        body.node_id,
        record,
        identity_authoritative=authoritative,
        authority_reason=authority_reason,
    )
    if not authoritative:
        record_registration_rejection(record, authority_reason)
    lease = renew_worker_task_lease(body) if authoritative else {"renewed": False, "reason": authority_reason}
    activated_updates = complete_pending_worker_activation(record) if authoritative else []
    desired_manifest = current_worker_manifest()
    desired_version = normalize_worker_version(
        desired_manifest.get("worker_version")
        or desired_manifest.get("current_worker_version")
        or ""
    )
    desired_package_hash = str(desired_manifest.get("package_hash") or "")
    desired_source_hash = str(desired_manifest.get("source_hash") or "")
    at_desired, desired_reason = worker_at_target_package(
        body.node_id,
        desired_version,
        desired_package_hash,
    )
    update_task_id = ""
    intervention_resolved = False
    if authoritative and not at_desired:
        update_task_id = ensure_worker_upgrade_task(
            body.node_id,
            f"runtime identity is valid but desired package differs: {desired_reason}",
        )
    elif authoritative and persisted_worker_upgrade_intervention(
        body.node_id, desired_version, desired_package_hash
    ):
        recovery_proved, recovery_reason = worker_admin_recovery_proved(
            body.node_id,
            desired_version,
            desired_package_hash,
            desired_source_hash,
        )
        if recovery_proved:
            intervention_resolved = resolve_worker_upgrade_intervention(
                body.node_id, recovery_reason
            )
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
        # The worker clears its local current_task only after this signal. A
        # terminal result/evidence release is equally safe to clear as a stale
        # recovery; omitting it leaves the worker permanently unable to claim.
        "stale_current_task_recovered": bool(
            recovered
            or state.get("stale_current_task_recovered")
            or state.get("current_task_terminal_released")
        ),
        "current_task_terminal_released": bool(state.get("current_task_terminal_released")),
        "can_claim_task": state.get("can_claim_task", False),
        "lease_renewal": lease,
        "worker_activations_completed": activated_updates,
        "desired_identity_satisfied": at_desired,
        "desired_identity_reason": desired_reason,
        "worker_update_task_id": update_task_id,
        "worker_upgrade_intervention_resolved": intervention_resolved,
        **worker_auth_response(auth, body.node_id),
    }


# ── POST /api/task/claim ─────────────────────────────────

@app.post("/api/task/claim")
def task_claim(body: TaskClaimRequest, request: Request, auth: dict = Depends(auth_required)):
    auth = require_node_auth(auth, body.node_id)
    require_secure_bootstrap_transport(request, auth)
    v8_project_pending(root=PROJECT_ROOT)
    if auth.get("scope") == "bootstrap_shared":
        return {
            "status": "no_task",
            "message": "node_credential_activation_required",
            "can_claim_task": False,
        }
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
    elif state.get("worker_activation_pending"):
        return {
            "status": "no_task", "message": "worker_activation_pending",
            "activation_task_ids": state["worker_activation_pending_task_ids"],
            "can_claim_task": False,
        }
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

    # Establish the node binding with the lowest-risk read-only gate first.
    # Candidate-specific dispatch is evaluated only after the pending task is
    # known, so a missing supervisor proof cannot freeze safe research work.
    identity = worker_identity_status(
        body.node_id,
        task_risk_class="OBSERVABILITY_READ_ONLY",
    )
    if body.node_id.startswith("local-"):
        record_worker_identity_governance_transition(body.node_id, identity)
    # A desired-package mismatch must be repairable by the already-issued
    # self-update task.  Previously this identity gate returned before the
    # maintenance whitelist below, so the worker could heartbeat forever while
    # its only repair task remained pending.  Permit exactly one narrow path:
    # a pending self-update for this node, with no stale/identity-conflict or
    # administrator blocker.  Research and trading tasks remain fail-closed.
    maintenance_claim_exception = False
    maintenance_claim_reason = ""
    bootstrap_stage_claim_exception = False
    bootstrap_transport_claim_exception = False
    if body.node_id.startswith("local-") and not identity.get("ok"):
        blockers = set(identity.get("dispatch_blockers") or [])
        unsafe_blockers = {
            "heartbeat_stale",
            "canonical_runtime_stale",
            "untrusted_runtime_identity_conflict",
            "administrator_recovery_required",
            "node_retired_from_active_topology",
            "canonical_runtime_not_authoritative",
            "canonical_worker_missing",
        }
        pending_states = latest_task_states()
        pending_updates = [
            task for task in pending_states.values()
            if task.get("status") in {"pending", "claimed", "running"}
            and task_matches_worker(task, body.node_id)
            and str(task.get("task_type") or "").lower().replace("-", "_")
            in {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}
        ]
        pending_bootstrap = [
            task for task in pending_states.values()
            if task.get("status") == "pending"
            and task_matches_worker(task, body.node_id)
            and bootstrap_pointer_task_allowed(task, body.node_id)
        ]
        pending_bootstrap_stage = [
            task for task in pending_states.values()
            if task.get("status") == "pending"
            and task_matches_worker(task, body.node_id)
            and bootstrap_stage_task_allowed(task, body.node_id)
        ]
        bootstrap_safe_blockers = {
            "heartbeat_stale",
            "canonical_runtime_stale",
            "untrusted_runtime_identity_conflict",
            "administrator_recovery_required",
            "desired_runtime_identity_mismatch",
            "desired_worker_version_mismatch",
            "desired_package_hash_mismatch",
            "desired_runtime_source_hash_mismatch",
        }
        normal_maintenance_allowed = not blockers.intersection(unsafe_blockers)
        bootstrap_maintenance_allowed = bool(
            pending_bootstrap and blockers.issubset(bootstrap_safe_blockers)
        )
        bootstrap_stage_claim_exception = bool(
            pending_bootstrap_stage
            and blockers.issubset(bootstrap_safe_blockers)
            and bootstrap_transport_observation_matches(body, body.node_id)
        )
        bootstrap_transport_claim_exception = bool(
            (pending_bootstrap or pending_bootstrap_stage)
            and blockers.issubset(bootstrap_safe_blockers)
            and bootstrap_transport_observation_matches(body, body.node_id)
        )
        if (
            (normal_maintenance_allowed and pending_updates)
            or bootstrap_maintenance_allowed
            or bootstrap_stage_claim_exception
            or bootstrap_transport_claim_exception
        ):
            maintenance_claim_exception = True
            maintenance_claim_reason = (
                "pending_bootstrap_stage_transport_recovery"
                if bootstrap_stage_claim_exception
                else
                "pending_bootstrap_transport_recovery"
                if bootstrap_transport_claim_exception
                else
                "pending_bootstrap_pointer_recovery"
                if bootstrap_maintenance_allowed
                else "pending_self_update_repairs_desired_identity_mismatch"
            )
    if body.node_id.startswith("local-") and not identity.get("ok") and not maintenance_claim_exception:
        return {
            "status": "no_task",
            "message": (
                "worker_dispatch_blocked"
                if identity.get("dispatch_blockers")
                else "worker_identity_quarantine"
            ),
            "identity_status": identity.get("identity_status"),
            "bound_hostname": identity.get("bound_hostname"),
            "current_hostname": identity.get("current_hostname"),
            "governance_mode": identity.get("governance_mode"),
            "can_claim_task": False,
            "dispatch_blockers": identity.get("dispatch_blockers") or [],
            "maintenance_claim_exception": False,
            "stale_tasks_reconciled": stale_tasks,
            "worker_state_stale": state.get("state_stale", False),
            "orphan_resets_archived": orphan_resets_archived,
        }
    if maintenance_claim_exception:
        identity = dict(identity)
        identity["maintenance_claim_exception"] = True
        identity["maintenance_claim_reason"] = maintenance_claim_reason

    runtime = latest_node_record(body.node_id)
    runtime_generation_matches = bool(
        body.worker_generation
        and body.worker_generation == runtime.get("runtime_instance_id")
        and body.runtime_source_hash == runtime.get("runtime_source_hash")
    )
    if (
        body.node_id.startswith("local-")
        and not runtime_generation_matches
        and not (bootstrap_transport_claim_exception and bootstrap_transport_observation_matches(body, body.node_id))
    ):
        return {
            "status": "no_task",
            "message": "worker_runtime_generation_quarantine",
            "can_claim_task": False,
            "expected_worker_generation": runtime.get("runtime_instance_id", ""),
            "expected_runtime_source_hash": runtime.get("runtime_source_hash", ""),
        }

    replayed = replay_active_claim_reply(
        body, allow_maintenance=maintenance_claim_exception and
        maintenance_claim_reason == 'pending_self_update_repairs_desired_identity_mismatch')
    if replayed is not None:
        return replayed
    desired_manifest = current_worker_manifest()
    worker_at_desired, desired_reason = worker_at_target_package(
        body.node_id,
        normalize_worker_version(
            desired_manifest.get("worker_version")
            or desired_manifest.get("current_worker_version")
            or ""
        ),
        str(desired_manifest.get("package_hash") or ""),
    )

    latest = latest_task_states()
    # Pick the next claimable task by governance priority, not by the first
    # historical ledger line. This prevents old daemon waterline tasks from
    # blocking self_update/manual/experiment work after a worker restarts.
    hot_lane = active_asset_hot_lane()

    def claim_sort_key(item):
        task_id, task = item
        params = task.get("params") or {}
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        hot_rank = 0 if task_protected_hot(task, hot_lane) else 1
        if task_type == "worker_self_update" and task_protected_hot(task, hot_lane):
            task_rank = -1
        elif task_type == "worker_state_reset":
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
        return (hot_rank, task_rank, -priority, source_rank, created, task_id)

    pending_candidates = sorted(
        (
            (task_id, task)
            for task_id, task in latest.items()
            if task.get("status") == "pending" and task_matches_worker(task, body.node_id)
        ),
        key=claim_sort_key,
    )

    blocked_candidate_gates = []
    for task_id, task in pending_candidates:
        task_type = str(task.get("task_type") or "").lower().replace("-", "_")
        pin_blockers = task_declared_runtime_pin_blockers(task, body.node_id, body.worker_generation)
        if pin_blockers:
            blocked_candidate_gates.append({
                'task_id': task_id, 'task_type': task_type,
                'decision': 'DENY', 'blockers': pin_blockers,
            })
            continue
        bootstrap_task = bootstrap_pointer_task_allowed(task, body.node_id)
        task_params = task.get("params") if isinstance(task.get("params"), dict) else {}
        task_risk_class = str(
            task.get("task_risk_class")
            or classify_task_risk(task_type, task_params)
        ).upper()
        candidate_gate = worker_claim_gate(body.node_id, task_risk_class, task_type)
        candidate_recovery_exception = bool(
            maintenance_claim_exception
            and (task_type in MAINTENANCE_TASK_TYPES or bootstrap_task)
        )
        if candidate_gate.get("decision") != "ALLOW" and not candidate_recovery_exception:
            blocked_candidate_gates.append({
                "task_id": task_id,
                "task_type": task_type,
                "task_risk_class": task_risk_class,
                "decision": candidate_gate.get("decision"),
                "blockers": candidate_gate.get("blockers") or [],
            })
            continue
        if not worker_at_desired and task_type not in MAINTENANCE_TASK_TYPES and not bootstrap_task:
            ensure_worker_upgrade_task(
                body.node_id,
                f"drain-first desired identity gate blocked non-maintenance claim: {desired_reason}",
            )
            continue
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

        claim = claim_task_atomically(
            task_id,
            body.node_id,
            body.worker_generation,
        )
        if not claim:
            continue
        if claim.get('status') == 'no_task':
            blocked_candidate_gates.append({
                'task_id': task_id, 'task_type': task_type,
                'decision': 'DENY', 'blockers': claim.get('blockers') or [],
            })
            continue
        running = claim["task"]

        return {
            "status": "claimed",
            "task": worker_claim_task_envelope(running, running.get("task_type"), task_risk_class),
            "claim_id": claim["claim_id"],
            "lease_token": claim["lease_token"],
            "worker_generation": claim["worker_generation"],
            "lease_expires_at": claim["lease_expires_at"],
            "stale_tasks_reconciled": stale_tasks,
            "worker_state_stale": state.get("state_stale", False),
            "orphan_resets_archived": orphan_resets_archived,
        }
    return {
        "status": "no_task",
        "message": "No pending tasks available",
        "stale_tasks_reconciled": stale_tasks,
        "worker_state_stale": state.get("state_stale", False),
        "orphan_resets_archived": orphan_resets_archived,
        "blocked_candidate_gates": blocked_candidate_gates[:20],
    }

# ── POST /api/task/result ────────────────────────────────

@app.post("/api/task/result")
def task_result(body: TaskResultRequest, request: Request, auth: dict = Depends(auth_required)):
    auth = require_node_auth(auth, body.node_id)
    require_secure_bootstrap_transport(request, auth)
    # Keep the fresh read, decision and canonical projection in one claim-lock scope.
    with TASK_CLAIM_LOCK.open("a+b") as lifecycle_lock:
        fcntl.flock(lifecycle_lock.fileno(), fcntl.LOCK_EX)
        v8_project_pending(root=PROJECT_ROOT)
        current = latest_task_states().get(body.task_id, {})
        details_hash = result_details_hash(body.details)
        result_id = "result:" + hashlib.sha256(
            f"{body.node_id}|{body.task_id}|{body.status}|{details_hash}".encode("utf-8")
        ).hexdigest()
        existing = find_existing_result(body.node_id, body.task_id, body.status, body.summary, details_hash)
        if existing:
            return {
                "status": "received",
                "task_id": body.task_id,
                "idempotent": True,
                "idempotent_reason": "same_node_task_terminal_status",
                "task_status": current.get("status", "unknown"),
            }
        fence_ok, fence_reason = result_fence_state(body, current)
        if not fence_ok:
            append_jsonl(FAILURE_PATTERNS_LEDGER, {
                "event": "failure_pattern_observed",
                "timestamp": now_iso(),
                "pattern_name": "stale_worker_generation_result_rejected",
                "task_id": body.task_id,
                "node_id": body.node_id,
                "claim_id": body.claim_id,
                "worker_generation": body.worker_generation,
                "expected_claim_id": current.get("claim_id", ""),
                "expected_worker_generation": current.get("worker_generation", ""),
                "reason": fence_reason,
                "status": "blocked_by_fence",
            })
            raise HTTPException(status_code=409, detail={
                "error": "stale_worker_generation_rejected",
                "reason": fence_reason,
                "task_id": body.task_id,
            })
        try:
            result_envelope_sha256 = result_envelope_hash(body)
            record = {
                "event": "task_result",
                "node_id": body.node_id,
                "task_id": body.task_id,
                "result_id": result_id,
                "status": body.status,
                "summary": body.summary,
                "details": body.details,
                "details_hash": details_hash,
                "timestamp": now_iso(),
            }
            producer_attestation = build_producer_attestation(
                node_id=body.node_id,
                auth=auth,
                canonical_node=latest_node_record(body.node_id),
                payload=body.details,
                lineage={
                    "task_id": body.task_id,
                    "claim_id": body.claim_id,
                    "result_id": result_id,
                },
                artifact={
                    "artifact_id": "result-envelope:" + result_id,
                    "artifact_sha256": result_envelope_sha256,
                    "binding_source": "hub_computed_result_envelope",
                },
                expected_artifact={
                    "artifact_id": (current.get("params") or {}).get("artifact_id") or current.get("artifact_id", ""),
                    "artifact_sha256": (current.get("params") or {}).get("artifact_sha256") or current.get("artifact_sha256", ""),
                },
                projection="result",
            )
            record["producer_attestation"] = producer_attestation
            record["producer_attestation_status"] = producer_attestation["attestation_status"]
            unknown_handler = "unknown type" in body.summary.lower() and ("acknowledged" in body.summary.lower() or "no handler" in body.summary.lower())
            result_status = "worker_version_mismatch" if unknown_handler else body.status
            if (result_status == "success" and current.get("task_type") == "worker_self_update"
                    and "activation_pending" in body.details
                    and type(body.details["activation_pending"]) is not bool):
                raise HTTPException(status_code=422, detail="activation_pending_must_be_boolean")
            if unknown_handler:
                lifecycle_status = "need_worker_upgrade"
            elif (
                result_status == "success"
                and current.get("task_type") == "worker_self_update"
                and body.details.get("activation_pending") is True
            ):
                lifecycle_status = "pending_activation"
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
                "result_fence_status": fence_reason,
                "result_id": result_id,
                "producer_attestation_status": producer_attestation["attestation_status"],
                "producer_attestation_hash": producer_attestation["attestation_hash"],
            })
            if lifecycle_status == "pending_activation":
                task_update.update({
                    "activation_nonce": body.details.get("activation_nonce", ""),
                    "activation_target_version": normalize_worker_version(body.details.get("target_version", "")),
                    "activation_target_package_hash": body.details.get("actual_package_hash", ""),
                    "activation_target_source_hash": body.details.get("actual_source_hash", ""),
                    "activation_target_manifest_identity_hash": (current.get("params") or {}).get("manifest_identity_hash", ""),
                    "activation_result_received_at": now_iso(),
                })
                classification = self_update_admin_failure(body.details)
                if classification:
                    task_update.update({
                        "activation_blocked": "ADMIN_RECOVERY_REQUIRED",
                        "activation_block_reason": classification,
                    })
                    record_worker_upgrade_intervention({
                        "status": "ADMIN_RECOVERY_REQUIRED",
                        "node_id": body.node_id,
                        "target_worker_version": task_update["activation_target_version"],
                        "target_package_hash": task_update["activation_target_package_hash"],
                        "source_task_id": body.task_id,
                        "classification": classification,
                    })
            retry_tasks = []
            task_type = current.get("task_type")
            if unknown_handler:
                task_update["failure_reason"] = "worker_version_mismatch"
                task_update["retry_after_worker_upgrade"] = True
                _ensure_worker_upgrade_task_locked(body.node_id, "Unknown task type reported by worker; upgrade required before retry")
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
            v8_submit_command(
                f"task_result:{body.node_id}:{body.task_id}:{body.status}:{details_hash}",
                "task_result_acceptance",
                [(RESULTS_LEDGER, record), (TASKS_LEDGER, task_update)],
                root=PROJECT_ROOT,
                metadata={
                    "task_id": body.task_id,
                    "node_id": body.node_id,
                    "result_status": result_status,
                    "lifecycle_status": lifecycle_status,
                    "fence_status": fence_reason,
                },
            )
            remember_result_record(record)
            if task_type == "worker_self_update" and result_status == "success" and lifecycle_status == "completed":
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
    request: Request,
    node_id: str = Header(...),
    task_id: str = Header(default=""),
    evidence_type: str = Header(default="generic"),
    claim_id: str = Header(default=""),
    lease_token: str = Header(default=""),
    worker_generation: str = Header(default=""),
    file: UploadFile = File(...),
    auth: dict = Depends(auth_required),
):
    try:
        auth = require_node_auth(auth, node_id)
        require_secure_bootstrap_transport(request, auth)
        v8_project_pending(root=PROJECT_ROOT)
        current = latest_task_states().get(task_id, {}) if task_id else {}
        if current.get("lease_fencing_required"):
            token_hash = hashlib.sha256(str(lease_token or "").encode("utf-8")).hexdigest()
            fence_checks = {
                "claim_id": bool(claim_id) and claim_id == current.get("claim_id"),
                "lease_token": token_hash == current.get("lease_token_sha256"),
                "worker_generation": bool(worker_generation)
                and worker_generation == current.get("worker_generation"),
                "node_id": node_id == (current.get("claimed_by") or current.get("target_node")),
            }
            if not all(fence_checks.values()):
                append_jsonl(FAILURE_PATTERNS_LEDGER, {
                    "event": "failure_pattern_observed",
                    "timestamp": now_iso(),
                    "pattern_name": "stale_worker_generation_evidence_rejected",
                    "task_id": task_id,
                    "node_id": node_id,
                    "claim_id": claim_id,
                    "worker_generation": worker_generation,
                    "fence_checks": fence_checks,
                    "status": "blocked_by_fence",
                })
                raise HTTPException(status_code=409, detail={
                    "error": "stale_worker_generation_evidence_rejected",
                    "task_id": task_id,
                    "fence_checks": fence_checks,
                })
        content = await file.read()
        content_sha256 = hashlib.sha256(content).hexdigest()
        existing = find_existing_evidence(node_id, task_id, file.filename, content_sha256)
        if existing:
            return {"status": "stored", "file_id": existing.get("stored_as"), "size_bytes": existing.get("size_bytes", len(content)), "idempotent": True, "content_sha256": content_sha256}

        file_hash = hashlib.sha256((file.filename + str(time.time()) + content_sha256).encode()).hexdigest()[:12]
        safe_name = f"{now_iso()[:19].replace(':', '-')}_{node_id}_{file_hash}_{file.filename}"
        dest = EVIDENCE_INBOX / safe_name
        atomic_write_bytes(dest, content)

        evidence_payload = {}
        if (
            len(content) <= 16 * 1024 * 1024
            and content.lstrip().startswith(b"{")
        ):
            try:
                decoded = json.loads(content.decode("utf-8"))
                if isinstance(decoded, dict):
                    evidence_payload = decoded
            except (UnicodeDecodeError, json.JSONDecodeError):
                evidence_payload = {}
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
        evidence_id = "evidence:" + hashlib.sha256(
            f"{node_id}|{task_id}|{evidence_type}|{file.filename}|{content_sha256}".encode("utf-8")
        ).hexdigest()
        latest_result = latest_result_for_task_light(task_id) if task_id else {}
        producer_attestation = build_producer_attestation(
            node_id=node_id,
            auth=auth,
            canonical_node=latest_node_record(node_id),
            payload=evidence_payload,
            artifact={
                "artifact_id": dest.name,
                "artifact_sha256": content_sha256,
                "binding_source": "hub_computed_evidence_content",
            },
            lineage={
                "task_id": task_id,
                "claim_id": claim_id,
                "result_id": latest_result.get("result_id", ""),
                "evidence_id": evidence_id,
            },
            expected_artifact={
                "artifact_id": (current.get("params") or {}).get("artifact_id") or current.get("artifact_id", ""),
                "artifact_sha256": (current.get("params") or {}).get("artifact_sha256") or current.get("artifact_sha256", ""),
            },
            projection="evidence",
        )
        index_record["evidence_id"] = evidence_id
        index_record.update(evidence_identity_context(task_id, evidence_payload))
        index_record["producer_attestation"] = producer_attestation
        index_record["producer_attestation_status"] = producer_attestation["attestation_status"]
        evidence_command_id = "evidence_acceptance:" + hashlib.sha256(
            json.dumps(
                {
                    "node_id": node_id,
                    "task_id": task_id,
                    "evidence_type": evidence_type,
                    "filename": file.filename,
                    "content_sha256": content_sha256,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        v8_submit_command(
            evidence_command_id,
            "evidence_acceptance",
            [(EVIDENCE_INDEX, index_record)],
            root=PROJECT_ROOT,
            metadata={
                "task_id": task_id,
                "node_id": node_id,
                "content_sha256": content_sha256,
            },
        )
        remember_evidence_record(index_record)

        return {
            "status": "stored",
            "file_id": dest.name,
            "size_bytes": len(content),
            "content_sha256": content_sha256,
            "evidence_id": evidence_id,
            "producer_attestation_status": producer_attestation["attestation_status"],
            "idempotent": False,
        }
    except HTTPException:
        raise
    except Exception as exc:
        record_api_error("/api/evidence/upload", exc, {"node_id": node_id, "task_id": task_id, "filename": getattr(file, "filename", "")})
        raise HTTPException(status_code=500, detail={"error": "evidence_upload_failed", "message": str(exc)[:200], "task_id": task_id})

# ── GET /api/package/{filename} ─────────────────────────

@app.get("/api/package/{filename}")
def package_download(filename: str, request: Request, auth: dict = Depends(auth_required)):
    """Private, bounded original package delivery to the existing local-01 node.

    No public legacy/bootstrap exception is inferred. This authenticates a
    transfer; it does not authorize an update, claim, resource or research run.
    """
    node = str(auth.get("node_id") or "")
    if auth.get("authenticated") is not True or auth.get("scope") not in {"node_bound", "node_bound_legacy"} or node != "local-01":
        raise HTTPException(status_code=403, detail="Node-bound package credential required")
    require_node_auth(auth, node)
    if node not in active_worker_nodes() or node in retired_worker_nodes():
        raise HTTPException(status_code=403, detail="Inactive package consumer")
    if request.url.scheme.lower() != "https":
        raise HTTPException(status_code=426, detail="Pinned HTTPS package transport required")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,179}", filename) or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid package filename")
    if filename.endswith(".zip"):
        media_type, limit = "application/zip", 4 * 1024 * 1024
    elif filename in {
        "local-worker-client_windows_v1_manifest.json",
        "local-worker-client_windows_v1_update_manifest.json",
        "local-worker-client_windows_v1_v62_manifest.json",
        "validator_metadata_bundle_v1.json",
    } or re.fullmatch(r"validator_metadata_bundle_v1_[0-9a-f]{64}\.json", filename):
        media_type, limit = "application/json", 1024 * 1024
    elif filename == "worker_admin_recovery_v112346.ps1":
        media_type, limit = "text/plain; charset=utf-8", 65536
    else:
        raise HTTPException(status_code=400, detail="Invalid package filename")

    def stable_package(path, bound):
        # Auth/transport checks above precede every package lookup/read.
        path = Path(path)
        if not path.is_absolute() or any(p.is_symlink() for p in (path, *path.parents)):
            raise ValueError("package_path_alias")
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 0 < before.st_size <= bound:
            raise ValueError("package_file_bound_or_kind")
        signature = lambda s: (s.st_dev, s.st_ino, s.st_mode, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            opened = os.fstat(stream.fileno())
            if signature(opened) != signature(before):
                raise ValueError("package_file_changed")
            content = stream.read(bound + 1)
            after = os.fstat(stream.fileno())
        if len(content) != before.st_size or signature(before) != signature(after) or signature(before) != signature(path.lstat()):
            raise ValueError("package_file_changed")
        return content

    try:
        if filename == "local-worker-client_windows_v1_update_manifest.json":
            full_manifest = json.loads(stable_package(PACKAGE_DIR / "local-worker-client_windows_v1_manifest.json", 1024 * 1024))
            if type(full_manifest) is not dict:
                raise ValueError("package_manifest_object")
            value = {
                "schema_version": "worker_self_update_manifest_v1",
                "worker_version": full_manifest.get("worker_version") or full_manifest.get("current_worker_version"),
                "current_worker_version": full_manifest.get("current_worker_version") or full_manifest.get("worker_version"),
                "package_hash": full_manifest.get("package_hash"),
                "source_hash": full_manifest.get("source_hash"),
                "package_size_bytes": full_manifest.get("package_size_bytes"),
                "download_url": full_manifest.get("download_url"),
                "derived_from": "local-worker-client_windows_v1_manifest.json",
            }
            content = (json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        else:
            content = stable_package(PACKAGE_DIR / filename, limit)
        if not 0 < len(content) <= limit:
            raise ValueError("package_response_byte_bound")
    except (OSError, ValueError, TypeError):
        # No file error/path/token or public fallback is exported.
        raise HTTPException(status_code=404, detail="Private package unavailable") from None
    digest = hashlib.sha256(content).hexdigest()
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Content-SHA256": digest,
        "ETag": f'"sha256:{digest}"',
        "Cache-Control": "private, no-store",
        "Vary": "Authorization",
        "X-Content-Type-Options": "nosniff",
        "X-QF-Package-Access": "node-bound-v1",
    }
    if filename == "local-worker-client_windows_v1_update_manifest.json":
        headers["X-Derived-From"] = "local-worker-client_windows_v1_manifest.json"
    return Response(content=content, media_type=media_type, headers=headers)


# ── GET /api/research-artifact/{filename} ───────────────

@app.get("/api/research-artifact/{filename}")
def research_artifact_download(filename: str):
    """Serve one Hub-produced, immutable research-input artifact.

    This is a narrow static delivery surface, not a proxy.  The basename is
    constrained so a task cannot turn it into arbitrary source fetch or path
    traversal; the Worker verifies the pinned digest and manifest before use.
    """
    requested = Path(filename)
    if requested.name != filename or not re.fullmatch(
        r"qf_research_artifact_[A-Za-z0-9][A-Za-z0-9_.-]{1,180}\.(?:zip|json)",
        filename,
    ):
        raise HTTPException(status_code=400, detail="Invalid research artifact filename")
    from private_paired_artifact import PrivateArtifactError, read_public
    try:
        content = read_public(RESEARCH_ARTIFACT_DIR, filename)
    except PrivateArtifactError:
        raise HTTPException(status_code=404, detail="Research artifact not found") from None
    content_sha256 = hashlib.sha256(content).hexdigest()
    media_type = "application/zip" if filename.endswith(".zip") else "application/json"
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-SHA256": content_sha256,
            "ETag": f'"sha256:{content_sha256}"',
            "Cache-Control": "no-cache",
        },
    )


class PrivateArtifactResponse(Response):
    """Correlate ASGI transmission with the receiver's independent hash receipt."""

    async def __call__(self, scope, receive, send):
        started = time.monotonic()
        stage = "response_ready"
        error_class = None

        async def tracked_send(message):
            nonlocal stage
            await send(message)
            if message["type"] == "http.response.start":
                stage = "headers_sent_to_asgi"
            elif message["type"] == "http.response.body" and not message.get("more_body", False):
                stage = "body_sent_to_asgi"

        try:
            await super().__call__(scope, receive, tracked_send)
        except BaseException as error:
            error_class = type(error).__name__
            raise
        finally:
            logging.getLogger("uvicorn.error.private_artifact").info(
                "private_artifact_transfer %s", json.dumps({
                    "schema": "qf_private_transfer_server_v1",
                    "transfer_id": self.headers["X-QF-Transfer-ID"],
                    "api_loaded_source_sha256": API_LOADED_SOURCE_SHA256,
                    "content_sha256": self.headers["X-Content-SHA256"],
                    "content_bytes": len(self.body), "stage": stage,
                    "elapsed_seconds": round(time.monotonic() - started, 6),
                    "error_class": error_class, "receiver_completion_proven": False,
                }, sort_keys=True))


@app.get("/api/research-artifact/private/{revision}/{filename}")
def private_research_artifact_download(revision: str, filename: str,
                                      auth: dict = Depends(auth_required)):
    """Node-bound, immutable private input; no public fallback or proxy."""
    from private_paired_artifact import PrivateArtifactError, read_private

    if auth.get("scope") != "node_bound" or not auth.get("node_id"):
        raise HTTPException(status_code=403, detail="Node-bound credential required")
    require_node_auth(auth, auth["node_id"])
    try:
        content = read_private(RESEARCH_ARTIFACT_DIR, revision, filename, auth["node_id"])
    except PrivateArtifactError:
        raise HTTPException(status_code=404, detail="Private research artifact unavailable") from None
    digest = hashlib.sha256(content).hexdigest()
    return PrivateArtifactResponse(content=content, media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Content-SHA256": digest,
        "X-QF-API-Source-SHA256": API_LOADED_SOURCE_SHA256,
        "X-QF-Transfer-ID": uuid.uuid4().hex,
        "ETag": f'"sha256:{digest}"',
        "Cache-Control": "private, no-store",
        "Vary": "Authorization",
        "X-Content-Type-Options": "nosniff",
    })


# ── GET /api/admin/summary ───────────────────────────────

@app.get("/api/admin/v8-core")
def admin_v8_core(auth: dict = Depends(auth_required)):
    require_admin_auth(auth)
    return {
        "service": "v8-canonical-core",
        "kernel": v8_kernel_status(PROJECT_ROOT),
        "active_core_ledgers": sorted(V8_CORE_LEDGER_NAMES),
        "timestamp": now_iso(),
    }


@app.get("/api/admin/summary")
def admin_summary(auth: dict = Depends(auth_required)):
    require_admin_auth(auth)
    nodes = latest_node_state()
    active_nodes = active_worker_nodes()
    tasks = list(latest_task_states().values())
    summary_time = datetime.now(timezone.utc)

    worker_status = []
    for nid, n in sorted(nodes.items()):
        if nid not in active_nodes:
            continue
        heartbeat_text = n.get("timestamp") or n.get("last_seen") or ""
        heartbeat_time = parse_iso(heartbeat_text)
        heartbeat_age = (
            max(0.0, (summary_time - heartbeat_time).total_seconds())
            if heartbeat_time is not None
            else None
        )
        worker_status.append({
            "node_id": nid,
            "hostname": n.get("hostname"),
            "registered_at": n.get("timestamp"),
            "last_heartbeat": heartbeat_text,
            "heartbeat_age_seconds": round(heartbeat_age, 3) if heartbeat_age is not None else None,
            "heartbeat_fresh": heartbeat_age is not None and heartbeat_age <= 180,
            "last_status": n.get("status") or "unknown",
            "worker_version": n.get("worker_version"),
            "package_hash": n.get("package_hash"),
            "runtime_source_hash": n.get("runtime_source_hash"),
            "runtime_instance_id": n.get("runtime_instance_id"),
            "runtime_pid": n.get("runtime_pid"),
            "startup_owner": n.get("startup_owner"),
            "canonical_authoritative": n.get("canonical_authoritative") is True,
            "current_task": n.get("current_task", ""),
        })

    return {
        "service": "cloud-hub-api",
        "version": VERSION,
        "workers_registered": len(worker_status),
        "workers_expected": len(active_nodes),
        "workers_online": sum(1 for w in worker_status if w["heartbeat_fresh"]),
        "tasks_pending": sum(1 for t in tasks if t.get("status") == "pending"),
        "tasks_claimed": sum(1 for t in tasks if t.get("status") == "claimed"),
        "tasks_running": sum(1 for t in tasks if t.get("status") == "running"),
        "results_total": count_jsonl_lines(RESULTS_LEDGER),
        "evidence_files": len(list(EVIDENCE_INBOX.iterdir())) if EVIDENCE_INBOX.exists() else 0,
        "worker_details": worker_status,
        "timestamp": now_iso(),
        "state_source": "latest_node_state_snapshot",
    }


# ── Startup log ──────────────────────────────────────────

@app.on_event("startup")
def startup():
    projection = v8_project_pending(root=PROJECT_ROOT)
    kernel = v8_kernel_status(PROJECT_ROOT)
    print(f"[cloud-hub-api] Starting V{VERSION} on {API_HOST}:{API_PORT}")
    print(
        "[cloud-hub-api] V8 canonical core: "
        f"integrity={kernel.get('integrity')} "
        f"pending_outbox={(kernel.get('counts') or {}).get('pending_outbox')} "
        f"recovered={projection.get('recovered')}"
    )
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


# Original auth/secure transport are mandatory; the body is never an authority.
class DFiniteEffectV2Request(BaseModel):
    node_id: str = Field(..., min_length=3, max_length=64)
    task_id: str = Field(..., min_length=1, max_length=256)
    claim_id: str = Field(..., min_length=1, max_length=128)
    worker_generation: str = Field(..., min_length=1, max_length=128)
    lease_token: str = Field(..., min_length=1, max_length=512)
    runtime_source_sha256: str = Field(..., pattern='^[0-9a-f]{64}$')
    scope_sha256: str = Field(..., pattern='^[0-9a-f]{64}$')
    volume_id: str = Field(..., min_length=1, max_length=256)
    project_id: str = Field(..., min_length=1, max_length=256)

@app.post('/api/task/D-finite-effect-v2-register')
def finite_D_effect_v2_register(body: DFiniteEffectV2Request, request: Request,
                            auth: dict = Depends(auth_required)):
    auth = require_node_auth(auth, body.node_id)
    require_secure_bootstrap_transport(request, auth)
    if auth.get('scope') != 'node_bound':
        raise HTTPException(status_code=403, detail='node_bound_worker_required')
    from qf_d_finite_effect_hub_v2 import handle
    return handle(globals(), body.model_dump(), register=True)

@app.post('/api/task/D-finite-effect-v2-readback')
def finite_D_effect_v2_readback(body: DFiniteEffectV2Request, request: Request,
                            auth: dict = Depends(auth_required)):
    auth = require_node_auth(auth, body.node_id)
    require_secure_bootstrap_transport(request, auth)
    if auth.get('scope') != 'node_bound':
        raise HTTPException(status_code=403, detail='node_bound_worker_required')
    from qf_d_finite_effect_hub_v2 import handle
    return handle(globals(), body.model_dump(), register=False)

@app.post('/api/task/D-finite-effect-current-mediated-cut')
def finite_D_current_mediated_cut(body: DFiniteEffectV2Request, request: Request,
                                 auth: dict = Depends(auth_required)):
    auth = require_node_auth(auth, body.node_id)
    require_secure_bootstrap_transport(request, auth)
    if auth.get('scope') != 'node_bound':
        raise HTTPException(status_code=403, detail='node_bound_worker_required')
    from qf_d_finite_effect_mediated_hub_v2 import handle
    return handle(globals(), body.model_dump())
