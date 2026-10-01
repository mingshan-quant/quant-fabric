#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Two-phase removal of the shared worker credential.

The cutover is fail-closed on worker identity and fail-safe on service health.
It never creates research or trading tasks.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from worker_dispatch_gate import evaluate_worker_dispatch
from topology_policy import active_worker_nodes


ROOT = Path("/opt/quant-fabric")
MANIFEST = ROOT / "11_packages/local-worker-client_windows_v1_manifest.json"
NODE_STATE = ROOT / "14_ledgers/latest_node_state.json"
STATE = ROOT / "14_ledgers/worker_security_cutover_state.json"
EVENTS = ROOT / "14_ledgers/worker_security_cutover_events.jsonl"
LOCK = ROOT / "14_ledgers/.worker_security_cutover.lock"
SECURITY_ENV = ROOT / "09_configs/cloud-hub-api/worker_transport_security.env"
CA_FILE = ROOT / "09_configs/cloud-hub-api/tls/worker-ca.pem"
BACKUP_ROOT = ROOT / "08_backups"
LEGACY_TOKEN_HANDOFF = ROOT / "09_configs/cloud-hub-api/worker_token_for_local_nodes.txt"
RETIRED_TOKEN_HANDOFF = (
    ROOT
    / "08_backups/CODEX-ROOT-GLOBAL-LEAP-20260729T182011Z/root-only"
    / "retired-worker-token-handoff/worker_token_for_local_nodes.txt"
)
NODES = active_worker_nodes(ROOT)
CANONICAL_OWNER = "task_scheduler_worker_host"
NODE_SCOPES = {"node_bound", "node_bound_legacy"}
FRESH_SECONDS = 180
PROOF_TIMEOUT_SECONDS = 300


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None = None) -> str:
    return (value or now()).isoformat()


def parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip().replace("Z", "+00:00")
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def normalize_version(value: Any) -> str:
    text = str(value or "").strip()
    return text[1:] if text[:1].lower() == "v" else text


def load_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def append_event(payload: dict[str, Any]) -> None:
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS.open("a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def manifest_identity(manifest: dict[str, Any]) -> str:
    encoded = json.dumps(
        manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def assess_workers(
    manifest: dict[str, Any], node_state: dict[str, Any], after: datetime | None = None
) -> tuple[dict[str, Any], bool]:
    workers = node_state.get("workers")
    workers = workers if isinstance(workers, dict) else node_state
    desired_version = normalize_version(
        manifest.get("worker_version") or manifest.get("current_worker_version")
    )
    desired_manifest = manifest_identity(manifest)
    assessed: dict[str, Any] = {}
    credential_ids: set[str] = set()
    for node_id in NODES:
        row = workers.get(node_id) if isinstance(workers, dict) else {}
        row = row if isinstance(row, dict) else {}
        gate = evaluate_worker_dispatch(
            node_id,
            require_idle=True,
            heartbeat_fresh_seconds=FRESH_SECONDS,
        )
        stamp = parse_time(
            row.get("canonical_runtime_observed_at")
            or row.get("timestamp")
            or row.get("last_seen")
        )
        age = (now() - stamp).total_seconds() if stamp else None
        checks = {
            "heartbeat_fresh": age is not None and age <= FRESH_SECONDS,
            "post_cutover_heartbeat": after is None or (stamp is not None and stamp > after),
            "worker_version": normalize_version(row.get("worker_version")) == desired_version,
            "package_hash": str(row.get("package_hash") or "") == str(manifest.get("package_hash") or ""),
            "source_hash": str(row.get("runtime_source_hash") or "") == str(manifest.get("source_hash") or ""),
            "manifest_identity": str(row.get("manifest_identity_hash") or "") == desired_manifest,
            "canonical_supervisor": str(row.get("startup_owner") or "") == CANONICAL_OWNER,
            "node_bound_credential": str(row.get("credential_scope") or "") in NODE_SCOPES,
            "idle": not str(row.get("current_task") or "") and not str(row.get("current_claim_id") or ""),
            "canonical_authoritative": row.get("canonical_authoritative") is True,
            "no_shadow_identity_conflict": row.get("identity_conflict") is not True,
            "shared_dispatch_gate": gate.get("decision") == "ALLOW",
        }
        credential_id = str(row.get("credential_id") or "")
        if credential_id:
            credential_ids.add(credential_id)
        assessed[node_id] = {
            "heartbeat_at": stamp.isoformat() if stamp else "",
            "heartbeat_age_seconds": round(age, 3) if age is not None else None,
            "credential_scope": row.get("credential_scope"),
            "credential_id": credential_id,
            "startup_owner": row.get("startup_owner"),
            "current_task": row.get("current_task"),
            "checks": checks,
            "dispatch_gate": gate,
            "pass": all(checks.values()) and bool(credential_id),
        }
    unique_credentials = len(credential_ids) == len(NODES)
    return assessed, unique_credentials and all(item["pass"] for item in assessed.values())


def security_flags() -> dict[str, str]:
    result: dict[str, str] = {}
    try:
        for raw in SECURITY_ENV.read_text(encoding="utf-8").splitlines():
            if "=" not in raw or raw.lstrip().startswith("#"):
                continue
            key, value = raw.split("=", 1)
            result[key.strip()] = value.strip()
    except OSError:
        pass
    return result


def shared_disabled() -> bool:
    flags = security_flags()
    return (
        flags.get("WORKER_SHARED_TOKEN_ACCEPT") == "0"
        and flags.get("WORKER_DERIVED_NODE_TOKEN_ACCEPT") == "1"
    )


def write_cutover_flags() -> None:
    SECURITY_ENV.parent.mkdir(parents=True, exist_ok=True)
    temporary = SECURITY_ENV.with_name(f".{SECURITY_ENV.name}.{os.getpid()}.tmp")
    temporary.write_text(
        "WORKER_SHARED_TOKEN_ACCEPT=0\n"
        "WORKER_DERIVED_NODE_TOKEN_ACCEPT=1\n",
        encoding="utf-8",
    )
    os.chmod(temporary, 0o600)
    os.replace(temporary, SECURITY_ENV)


def service_state(name: str) -> str:
    return subprocess.run(
        ["systemctl", "is-active", name],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    ).stdout.strip()


def runtime_security_flags(service: str) -> dict[str, str]:
    pid = subprocess.run(
        ["systemctl", "show", service, "-p", "MainPID", "--value"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    ).stdout.strip()
    try:
        values = Path(f"/proc/{int(pid)}/environ").read_bytes().split(b"\0")
    except (OSError, ValueError):
        return {}
    result: dict[str, str] = {}
    for raw in values:
        if b"=" not in raw:
            continue
        key, value = raw.split(b"=", 1)
        name = key.decode("utf-8", "replace")
        if name in {"WORKER_SHARED_TOKEN_ACCEPT", "WORKER_DERIVED_NODE_TOKEN_ACCEPT"}:
            result[name] = value.decode("utf-8", "replace")
    return result


def restart_and_smoke(expect_shared_disabled: bool | None = None) -> dict[str, Any]:
    services = ("cloud-hub-api.service", "cloud-hub-api-tls.service")
    for service in services:
        subprocess.run(["systemctl", "restart", service], check=True, timeout=30)
    deadline = time.monotonic() + 30
    last_error = ""
    while time.monotonic() < deadline:
        try:
            subprocess.run(
                ["curl", "-fsS", "http://127.0.0.1:18080/health"],
                check=True,
                timeout=5,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            subprocess.run(
                [
                    "curl", "-fsS", "--cacert", str(CA_FILE),
                    "--resolve", "47.239.19.85:18080:127.0.0.1",
                    "https://47.239.19.85:18080/health",
                ],
                check=True,
                timeout=5,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            states = {service: service_state(service) for service in services}
            states["cloud-hub-worker-transport-mux.service"] = service_state(
                "cloud-hub-worker-transport-mux.service"
            )
            flags = {service: runtime_security_flags(service) for service in services}
            flags_ok = True
            if expect_shared_disabled is True:
                flags_ok = all(
                    values.get("WORKER_SHARED_TOKEN_ACCEPT") == "0"
                    and values.get("WORKER_DERIVED_NODE_TOKEN_ACCEPT") == "1"
                    for values in flags.values()
                )
            if all(value == "active" for value in states.values()) and flags_ok:
                return {"pass": True, "services": states, "runtime_security_flags": flags}
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            last_error = str(exc)
        time.sleep(1)
    return {"pass": False, "error": last_error, "services": {s: service_state(s) for s in services}}


def backup_security_env() -> tuple[Path, bool]:
    stamp = now().strftime("%Y%m%dT%H%M%SZ")
    backup = BACKUP_ROOT / f"WORKER-SECURITY-CUTOVER-{stamp}"
    backup.mkdir(parents=True, exist_ok=False)
    existed = SECURITY_ENV.exists()
    if existed:
        shutil.copy2(SECURITY_ENV, backup / SECURITY_ENV.name)
    (backup / "preimage.json").write_text(
        json.dumps(
            {"security_env_existed": existed, "security_env": str(SECURITY_ENV)},
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    return backup, existed


def restore_security_env(backup: Path, existed: bool) -> None:
    source = backup / SECURITY_ENV.name
    if existed and source.exists():
        shutil.copy2(source, SECURITY_ENV)
    else:
        SECURITY_ENV.unlink(missing_ok=True)


def retire_legacy_token_handoff() -> dict[str, Any]:
    if not LEGACY_TOKEN_HANDOFF.is_file():
        return {"status": "ALREADY_ABSENT", "active_path": str(LEGACY_TOKEN_HANDOFF)}
    try:
        RETIRED_TOKEN_HANDOFF.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(RETIRED_TOKEN_HANDOFF.parent, 0o700)
        source_sha = hashlib.sha256(LEGACY_TOKEN_HANDOFF.read_bytes()).hexdigest()
        if RETIRED_TOKEN_HANDOFF.is_file():
            target_sha = hashlib.sha256(RETIRED_TOKEN_HANDOFF.read_bytes()).hexdigest()
            if target_sha != source_sha:
                raise RuntimeError("retired token handoff hash conflict")
            LEGACY_TOKEN_HANDOFF.unlink()
        else:
            os.replace(LEGACY_TOKEN_HANDOFF, RETIRED_TOKEN_HANDOFF)
        os.chmod(RETIRED_TOKEN_HANDOFF, 0o600)
        return {
            "status": "RETIRED",
            "active_path": str(LEGACY_TOKEN_HANDOFF),
            "archive_path": str(RETIRED_TOKEN_HANDOFF),
            "sha256": source_sha,
            "active_copy_exists": LEGACY_TOKEN_HANDOFF.exists(),
        }
    except Exception as exc:
        return {
            "status": "ERROR",
            "active_path": str(LEGACY_TOKEN_HANDOFF),
            "error": str(exc),
        }


def persist(payload: dict[str, Any], previous: dict[str, Any]) -> None:
    semantic = {
        "status": payload.get("status"),
        "desired_worker_version": payload.get("desired_worker_version"),
        "desired_package_hash": payload.get("desired_package_hash"),
        "desired_manifest_identity": payload.get("desired_manifest_identity"),
        "shared_worker_credential_disabled": payload.get("shared_worker_credential_disabled"),
        "activated_at": payload.get("activated_at"),
        "proof_deadline": payload.get("proof_deadline"),
        "backup_path": payload.get("backup_path"),
        "workers": {
            node: {
                "pass": item.get("pass"),
                "checks": item.get("checks"),
                "credential_scope": item.get("credential_scope"),
                "credential_id": item.get("credential_id"),
                "startup_owner": item.get("startup_owner"),
                "current_task": item.get("current_task"),
            }
            for node, item in (payload.get("workers") or {}).items()
        },
    }
    fingerprint = hashlib.sha256(
        json.dumps(semantic, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    payload["state_fingerprint"] = fingerprint
    atomic_json(STATE, payload)
    if previous.get("state_fingerprint") != fingerprint:
        append_event(payload)


def main() -> int:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"status": "SKIPPED_ALREADY_RUNNING"}))
            return 0
        manifest = load_object(MANIFEST)
        nodes = load_object(NODE_STATE)
        previous = load_object(STATE)
        enabled = shared_disabled()
        activated_at = parse_time(previous.get("activated_at"))
        assessed, ready = assess_workers(
            manifest,
            nodes,
            activated_at if enabled and previous.get("status") == "CUTOVER_PENDING_RUNTIME_PROOF" else None,
        )
        base = {
            "schema_version": "worker_security_cutover_state_v1",
            "event": "worker_security_cutover_state",
            "generated_at": iso(),
            "desired_worker_version": manifest.get("worker_version"),
            "desired_package_hash": manifest.get("package_hash"),
            "desired_manifest_identity": manifest_identity(manifest),
            "workers": assessed,
            "shared_worker_credential_disabled": enabled,
            "trading_boundary": "engineering-only; no forward, live_small, capital or exchange-key change",
        }
        if enabled and previous.get("status") == "CUTOVER_PENDING_RUNTIME_PROOF":
            deadline = parse_time(previous.get("proof_deadline"))
            if ready:
                retirement = retire_legacy_token_handoff()
                payload = {
                    **base,
                    **{k: previous.get(k) for k in ("activated_at", "proof_deadline", "backup_path")},
                    "status": (
                        "CUTOVER_PROVEN"
                        if retirement.get("status") in {"RETIRED", "ALREADY_ABSENT"}
                        else "CUTOVER_PROVEN_CLEANUP_PENDING"
                    ),
                    "legacy_token_handoff_retirement": retirement,
                }
            elif deadline and now() > deadline:
                backup = Path(str(previous.get("backup_path") or ""))
                restore_security_env(backup, bool(previous.get("security_env_preexisted")))
                smoke = restart_and_smoke(expect_shared_disabled=False)
                payload = {**base, "status": "CUTOVER_ROLLED_BACK_AUTOMATICALLY", "rollback_smoke": smoke, "backup_path": str(backup), "shared_worker_credential_disabled": False}
            else:
                payload = {**base, **{k: previous.get(k) for k in ("activated_at", "proof_deadline", "backup_path", "security_env_preexisted")}, "status": "CUTOVER_PENDING_RUNTIME_PROOF"}
            persist(payload, previous)
            print(json.dumps({"status": payload["status"], "ready": ready}))
            return 0
        if enabled:
            retirement = (
                retire_legacy_token_handoff()
                if ready and previous.get("status") in {
                    "CUTOVER_PROVEN", "CUTOVER_PROVEN_CLEANUP_PENDING"
                }
                else previous.get("legacy_token_handoff_retirement") or {}
            )
            payload = {
                **base,
                "status": (
                    "CUTOVER_PROVEN"
                    if previous.get("status") in {
                        "CUTOVER_PROVEN", "CUTOVER_PROVEN_CLEANUP_PENDING"
                    }
                    and retirement.get("status") in {"RETIRED", "ALREADY_ABSENT"}
                    else "CUTOVER_ENABLED_AWAITING_CANONICAL_REVIEW"
                ),
                "legacy_token_handoff_retirement": retirement,
            }
            persist(payload, previous)
            print(json.dumps({"status": payload["status"], "ready": ready}))
            return 0
        if not ready:
            payload = {
                **base,
                "status": "WAITING_FOR_ACTIVE_WORKER_RUNTIME_PROOF",
                "active_worker_nodes": list(NODES),
                "retired_worker_nodes": ["local-02"],
            }
            persist(payload, previous)
            print(json.dumps({"status": payload["status"], "ready": False}))
            return 0
        backup, preexisted = backup_security_env()
        try:
            write_cutover_flags()
            smoke = restart_and_smoke(expect_shared_disabled=True)
            if not smoke.get("pass"):
                raise RuntimeError(f"post-cutover smoke failed: {smoke}")
        except Exception as exc:
            restore_security_env(backup, preexisted)
            rollback_smoke = restart_and_smoke(expect_shared_disabled=False)
            payload = {**base, "status": "CUTOVER_APPLY_FAILED_ROLLED_BACK", "error": str(exc), "backup_path": str(backup), "rollback_smoke": rollback_smoke}
            persist(payload, previous)
            print(json.dumps({"status": payload["status"], "error": str(exc)}))
            return 1
        activated = now()
        payload = {
            **base,
            "status": "CUTOVER_PENDING_RUNTIME_PROOF",
            "activated_at": iso(activated),
            "proof_deadline": iso(activated + timedelta(seconds=PROOF_TIMEOUT_SECONDS)),
            "backup_path": str(backup),
            "security_env_preexisted": preexisted,
            "apply_smoke": smoke,
            "shared_worker_credential_disabled": True,
        }
        persist(payload, previous)
        print(json.dumps({"status": payload["status"], "ready": True}))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
