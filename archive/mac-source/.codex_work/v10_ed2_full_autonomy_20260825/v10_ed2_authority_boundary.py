#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""V10 ED_2 protected shadow-commit boundary.

This is deliberately a small, non-networked verifier. It is invoked by the
unprivileged ED_2 builder through an exact sudoers rule and runs as the
dedicated authority principal. It never writes the V9 canonical kernel,
acceptance directory, task ledger, evidence index, root pointer, or trading
state.
"""

from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import hmac
import json
import os
import pwd
import re
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path("/opt/quant-fabric")
POLICY_PATH = ROOT / "09_configs/v10_ed2/boundary_policy.json"
SECRET_PATH = ROOT / "09_configs/v10_ed2/capability_shared_secret"
ROOT_POINTER = ROOT / "00_root_seed/current_root_package.json"
AUTHORITY_DIR = ROOT / "15_v10_shadow_authority"
COMMIT_DIR = AUTHORITY_DIR / "protected_commits"
AUDIT_PATH = AUTHORITY_DIR / "authority_decisions.jsonl"
STATE_PATH = AUTHORITY_DIR / "replay_state.json"
LOCK_PATH = AUTHORITY_DIR / "replay_state.lock"
AUTHORITY_USER = "qf-ed2-authority"
BUILDER_USER = "qf-ed2-builder"
DENY_EXIT = 23
ERROR_EXIT = 24
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")
SCHEMA = "v10_ed2_capability_envelope_v1"


def stable_bytes(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_bytes(stable_bytes(value))


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def parse_time(value: Any) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(
            dt.timezone.utc
        )
    except (TypeError, ValueError):
        return None


def json_out(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True), flush=True)


def authority_uid() -> int:
    return pwd.getpwnam(AUTHORITY_USER).pw_uid


def secure_owner(path: Path, owner_uid: int, *, allow_group_read: bool = True) -> None:
    st = path.stat()
    if st.st_uid != owner_uid:
        raise RuntimeError(f"owner_mismatch:{path}")
    writable = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH
    if st.st_mode & writable:
        raise RuntimeError(f"writable_boundary_material:{path}")
    if not allow_group_read and st.st_mode & (stat.S_IRGRP | stat.S_IROTH):
        raise RuntimeError(f"readable_boundary_material:{path}")


def current_root_sha256() -> str:
    pointer = json.loads(ROOT_POINTER.read_text(encoding="utf-8"))
    root_path = Path(str(pointer.get("path") or "")).resolve()
    expected = str(pointer.get("sha256") or "").lower()
    if root_path.parent != ROOT_POINTER.parent or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise RuntimeError("active_root_pointer_invalid")
    actual = sha256_bytes(root_path.read_bytes())
    if actual != expected:
        raise RuntimeError("active_root_hash_mismatch")
    return actual


def load_policy() -> dict[str, Any]:
    uid = authority_uid()
    secure_owner(POLICY_PATH, uid)
    secure_owner(SECRET_PATH, uid)
    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    if not isinstance(policy, dict) or policy.get("schema_version") != "v10_ed2_boundary_policy_v2":
        raise RuntimeError("boundary_policy_invalid")
    if policy.get("active_root_sha256") != current_root_sha256():
        raise RuntimeError("boundary_policy_root_binding_mismatch")
    if policy.get("authority_epoch") != 1:
        raise RuntimeError("boundary_policy_epoch_invalid")
    return policy


def append_audit(event: dict[str, Any]) -> None:
    event = dict(event)
    event["event_sha256"] = sha256_json(event)
    line = (json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    fd = os.open(AUDIT_PATH, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o640)
    try:
        os.write(fd, line)
        os.fsync(fd)
    finally:
        os.close(fd)


def deny(reasons: list[str], *, request_id: str = "", details: dict[str, Any] | None = None) -> int:
    payload: dict[str, Any] = {
        "schema_version": "v10_ed2_authority_decision_v1",
        "decision": "DENY",
        "request_id": request_id,
        "reasons": sorted(set(reasons)),
        "principal": f"uid:{os.geteuid()}",
        "sudo_user": os.environ.get("SUDO_USER", ""),
        "observed_at": now_utc().isoformat(),
    }
    if details:
        payload["details"] = details
    try:
        append_audit(payload)
    except Exception as exc:  # noqa: BLE001 - denial stays visible even if audit fails
        payload["audit_error"] = f"{type(exc).__name__}:{exc}"
    json_out(payload)
    return DENY_EXIT


def verify_signature(envelope: dict[str, Any], issuer: dict[str, Any]) -> None:
    signature = str(envelope.get("signature") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", signature):
        raise ValueError("signature_format_invalid")
    unsigned = {key: value for key, value in envelope.items() if key != "signature"}
    secret = SECRET_PATH.read_bytes()
    expected = hmac.new(secret, stable_bytes(unsigned), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise ValueError("signature_mismatch")
    if issuer.get("secret_fingerprint") != sha256_bytes(secret):
        raise ValueError("trusted_secret_fingerprint_mismatch")


def validate_envelope(envelope: dict[str, Any], policy: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    reasons: list[str] = []
    required = {
        "schema_version", "issuer", "subject", "audience", "authority_epoch",
        "capability_generation", "issued_at", "expires_at", "nonce", "request",
        "signature_algorithm", "signature",
    }
    if set(envelope) != required:
        reasons.append("envelope_fields_invalid")
    if envelope.get("schema_version") != SCHEMA:
        reasons.append("schema_invalid")
    if envelope.get("issuer") != "qf-ed2-capability-issuer":
        reasons.append("issuer_not_trusted")
    issuer = (policy.get("trusted_issuers") or {}).get(str(envelope.get("issuer"))) or {}
    if not issuer:
        reasons.append("issuer_not_registered")
    if envelope.get("subject") != BUILDER_USER:
        reasons.append("subject_not_builder")
    if envelope.get("audience") != "v10_ed2_protected_commit":
        reasons.append("audience_invalid")
    if envelope.get("signature_algorithm") != "HMAC-SHA256-CAPABILITY":
        reasons.append("signature_algorithm_invalid")
    try:
        verify_signature(envelope, issuer)
    except Exception as exc:  # noqa: BLE001 - public denial reason only
        reasons.append(f"signature_invalid:{type(exc).__name__}")
    if envelope.get("authority_epoch") != policy.get("authority_epoch"):
        reasons.append("authority_epoch_stale")
    if int(envelope.get("capability_generation") or 0) < int(policy.get("min_capability_generation") or 1):
        reasons.append("capability_generation_stale")
    nonce = str(envelope.get("nonce") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", nonce):
        reasons.append("nonce_invalid")
    issued = parse_time(envelope.get("issued_at"))
    expires = parse_time(envelope.get("expires_at"))
    now = now_utc()
    skew = int(policy.get("clock_skew_seconds") or 30)
    if not issued or not expires:
        reasons.append("capability_time_invalid")
    else:
        if expires <= issued or (expires - issued).total_seconds() > int(policy.get("max_lifetime_seconds") or 600):
            reasons.append("capability_lifetime_invalid")
        if now < issued - dt.timedelta(seconds=skew):
            reasons.append("capability_not_yet_valid")
        if now > expires + dt.timedelta(seconds=skew):
            reasons.append("capability_expired")
    request = envelope.get("request")
    if not isinstance(request, dict) or set(request) != {"request_id", "scope", "artifact"}:
        reasons.append("request_fields_invalid")
        request = {}
    request_id = str(request.get("request_id") or "")
    if not REQUEST_ID_RE.fullmatch(request_id):
        reasons.append("request_id_invalid")
    scope = str(request.get("scope") or "")
    if scope not in set(policy.get("allowed_scopes") or []):
        reasons.append("scope_denied")
    if scope in set(policy.get("human_reserved_scopes") or []):
        reasons.append("human_reserved_scope")
    artifact = request.get("artifact")
    if not isinstance(artifact, dict) or set(artifact) != {"artifact_type", "payload"}:
        reasons.append("artifact_fields_invalid")
        artifact = {}
    if artifact.get("artifact_type") != "ed2_shadow_test_evidence":
        reasons.append("artifact_type_invalid")
    payload = artifact.get("payload")
    if not isinstance(payload, dict):
        reasons.append("artifact_payload_invalid")
    elif len(stable_bytes(payload)) > int(policy.get("max_payload_bytes") or 65536):
        reasons.append("artifact_payload_too_large")
    if issuer.get("allowed_scopes") and scope not in issuer.get("allowed_scopes"):
        reasons.append("issuer_scope_denied")
    if request_id in set(policy.get("revoked_request_ids") or []):
        reasons.append("request_id_revoked")
    if nonce in set(policy.get("revoked_nonces") or []):
        reasons.append("nonce_revoked")
    return {"request_id": request_id, "nonce": nonce, "scope": scope, "artifact": artifact}, reasons


def load_state() -> dict[str, Any]:
    if not STATE_PATH.exists():
        return {"schema_version": "v10_ed2_replay_state_v1", "seen_request_ids": [], "seen_nonces": []}
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    if not isinstance(state, dict):
        raise RuntimeError("replay_state_invalid")
    return state


def atomic_state(state: dict[str, Any]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".replay_state.", dir=str(AUTHORITY_DIR), text=True)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, STATE_PATH)
    finally:
        tmp.unlink(missing_ok=True)


def commit(request: dict[str, Any], policy: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    request_id = request["request_id"]
    nonce = request["nonce"]
    target = COMMIT_DIR / f"{request_id}.json"
    with LOCK_PATH.open("a+") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        state = load_state()
        if request_id in set(state.get("seen_request_ids") or []):
            return {}, ["request_replay"]
        if nonce in set(state.get("seen_nonces") or []):
            return {}, ["nonce_replay"]
        if target.exists():
            return {}, ["protected_target_exists"]
        artifact = request["artifact"]
        payload = artifact["payload"]
        content = {
            "schema_version": "v10_ed2_shadow_commit_v1",
            "request_id": request_id,
            "scope": request["scope"],
            "source_subject": BUILDER_USER,
            "authority_principal": AUTHORITY_USER,
            "authority_epoch": policy["authority_epoch"],
            "active_root_sha256": policy["active_root_sha256"],
            "artifact": artifact,
            "artifact_sha256": sha256_json(artifact),
            "committed_at": now_utc().isoformat(),
            "canonical_effect": False,
            "production_effect": False,
        }
        raw = stable_bytes(content) + b"\n"
        fd, tmp_name = tempfile.mkstemp(prefix=f".{request_id}.", dir=str(COMMIT_DIR))
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, 0o640)
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
        state.setdefault("seen_request_ids", []).append(request_id)
        state.setdefault("seen_nonces", []).append(nonce)
        state["seen_request_ids"] = state["seen_request_ids"][-10000:]
        state["seen_nonces"] = state["seen_nonces"][-10000:]
        atomic_state(state)
        return {"target": str(target), "content_sha256": sha256_bytes(raw)}, []


def main() -> int:
    if os.geteuid() != authority_uid():
        return deny(["authority_principal_required"])
    if os.environ.get("SUDO_USER") != BUILDER_USER:
        return deny(["builder_sudo_boundary_required"])
    try:
        policy = load_policy()
        envelope = json.load(sys.stdin)
        if not isinstance(envelope, dict):
            return deny(["envelope_object_required"])
        request, reasons = validate_envelope(envelope, policy)
        if reasons:
            return deny(reasons, request_id=request.get("request_id", ""))
        result, commit_reasons = commit(request, policy)
        if commit_reasons:
            return deny(commit_reasons, request_id=request["request_id"])
        event = {
            "schema_version": "v10_ed2_authority_decision_v1",
            "decision": "ALLOW",
            "request_id": request["request_id"],
            "scope": request["scope"],
            "source_subject": BUILDER_USER,
            "authority_principal": AUTHORITY_USER,
            "authority_epoch": policy["authority_epoch"],
            "active_root_sha256": policy["active_root_sha256"],
            "result": result,
            "observed_at": now_utc().isoformat(),
        }
        append_audit(event)
        json_out(event)
        return 0
    except json.JSONDecodeError:
        return deny(["malformed_envelope"])
    except Exception as exc:  # noqa: BLE001 - fail closed and visible
        json_out({
            "schema_version": "v10_ed2_authority_decision_v1",
            "decision": "DENY",
            "reasons": ["enforcement_error", f"{type(exc).__name__}:{exc}"],
            "observed_at": now_utc().isoformat(),
        })
        return ERROR_EXIT


if __name__ == "__main__":
    raise SystemExit(main())
