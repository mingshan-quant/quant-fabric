#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""Daemon manifest-version-check organ.

Compares the central worker package manifest with latest L01/L02 heartbeats and
generates worker_self_update tasks when either semantic version or package hash
differs. This is Hub-only: workers update themselves through task claim.
"""

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "/opt/quant-fabric/10_scripts")
from safe_task_ingestion import append_jsonl, ingest_tasks

MANIFEST = "/opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json"
NODE_STATE = "/opt/quant-fabric/14_ledgers/latest_node_state.json"
TASKS_14 = "/opt/quant-fabric/14_ledgers/tasks.jsonl"
TASKS_02 = "/opt/quant-fabric/02_tasks/tasks.jsonl"
UPGRADE_INTERVENTION_STATE = (
    "/opt/quant-fabric/14_ledgers/worker_upgrade_intervention_state.json"
)
TARGET_NODES = ("local-01", "local-02")
ACTIVE_TASK_STATUSES = {"pending", "claimed", "running", "pending_activation"}
MAX_DAILY_SELF_UPDATE_RETRIES = 4
WORKER_UPDATE_BASE_URL = os.environ.get(
    "WORKER_UPDATE_BASE_URL", "https://47.239.19.85:18080"
).rstrip("/")
UPDATE_MANIFEST_URL = (
    WORKER_UPDATE_BASE_URL
    + "/api/package/local-worker-client_windows_v1_update_manifest.json"
)
PACKAGE_DOWNLOAD_URL = (
    WORKER_UPDATE_BASE_URL
    + "/api/package/local-worker-client_windows_v1.zip"
)


def normalize_worker_version(value):
    text = str(value or "").strip()
    if text[:1].lower() == "v":
        text = text[1:].strip()
    return text.lower()


def normalize_package_hash(value):
    return str(value or "").strip().lower()


def safe_version_slug(value):
    text = normalize_worker_version(value) or "unknown"
    return re.sub(r"[^A-Za-z0-9]+", "", text)


def append_dual(record):
    line = json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
    ok = 0
    for path in (TASKS_14, TASKS_02):
        try:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())
            ok += 1
        except Exception as exc:
            print(f"ERROR {path}: {exc}")
    return ok


def load_latest_task_states(path=TASKS_14):
    """Return the latest valid lifecycle row per task without trusting bad lines."""
    states = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                try:
                    record = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                task_id = str(record.get("task_id") or "").strip()
                if task_id:
                    states[task_id] = record
    except OSError:
        return {}
    return states


def load_upgrade_interventions(path=UPGRADE_INTERVENTION_STATE):
    try:
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, TypeError, ValueError):
        return {}
    nodes = state.get("nodes") if isinstance(state, dict) else {}
    if not isinstance(nodes, dict):
        return {}
    return {
        node_id: record
        for node_id, record in nodes.items()
        if isinstance(record, dict)
        and record.get("status") == "ADMIN_RECOVERY_REQUIRED"
    }


def retry_task_identity(base_task_id, states):
    """Select one bounded retry after a terminal/stale update attempt.

    A pending/claimed/running attempt remains the only owner.  A terminal
    attempt may grow through ``-r4`` while the heartbeat still proves the old
    package.  r3 consumes the immutable-body transport repair; r4 consumes the
    full-manifest-to-minimal-manifest repair.  The fixed ceiling prevents an
    unbounded update storm.
    """
    family = []
    prefix = base_task_id + "-r"
    for task_id, record in states.items():
        if task_id == base_task_id:
            family.append((0, task_id, record))
            continue
        if not task_id.startswith(prefix):
            continue
        try:
            ordinal = int(task_id[len(prefix) :])
        except ValueError:
            continue
        family.append((ordinal, task_id, record))
    if not family:
        return base_task_id, "", 0, "new"
    family.sort(key=lambda item: item[0])
    for ordinal, task_id, record in family:
        if str(record.get("status") or "").lower() in ACTIVE_TASK_STATUSES:
            return "", task_id, ordinal, "active"
    previous_ordinal, previous_id, previous = family[-1]
    retry_ordinal = previous_ordinal + 1
    if retry_ordinal > MAX_DAILY_SELF_UPDATE_RETRIES:
        return "", previous_id, retry_ordinal, "exhausted"
    return (
        f"{base_task_id}-r{retry_ordinal}",
        previous_id,
        retry_ordinal,
        str(previous.get("status") or "terminal"),
    )


def supersede_obsolete_update_tasks(
    states,
    node_id,
    desired_version,
    desired_package_hash,
    desired_source_hash,
    desired_manifest_identity_hash,
    timestamp,
):
    """Append lifecycle corrections for active updates targeting old identities."""
    superseded = []
    desired_version_norm = normalize_worker_version(desired_version)
    desired_hash_norm = normalize_package_hash(desired_package_hash)
    desired_source_norm = normalize_package_hash(desired_source_hash)
    desired_manifest_norm = normalize_package_hash(
        desired_manifest_identity_hash
    )
    for task_id, record in list(states.items()):
        if str(record.get("task_type") or "") != "worker_self_update":
            continue
        if str(record.get("target_node") or "") != node_id:
            continue
        previous_status = str(record.get("status") or "").lower()
        if previous_status not in ACTIVE_TASK_STATUSES:
            continue
        params = record.get("params") or {}
        target_version = (
            params.get("target_version")
            or record.get("activation_target_version")
            or ""
        )
        target_hash = params.get("package_sha256") or ""
        target_source = params.get("source_hash") or ""
        target_manifest = params.get("manifest_identity_hash") or ""
        identity_matches = (
            normalize_worker_version(target_version) == desired_version_norm
            and normalize_package_hash(target_hash) == desired_hash_norm
            and normalize_package_hash(target_source) == desired_source_norm
            and normalize_package_hash(target_manifest) == desired_manifest_norm
        )
        if identity_matches:
            continue
        correction = {
            "event": "task_lifecycle",
            "timestamp": timestamp,
            "task_id": task_id,
            "task_type": "worker_self_update",
            "target_node": node_id,
            "status": "superseded",
            "previous_status": previous_status,
            "supersede_reason": "desired_worker_identity_changed",
            "superseded_by_identity": {
                "worker_version": desired_version,
                "package_sha256": desired_package_hash,
                "source_sha256": desired_source_hash,
                "manifest_identity_sha256": desired_manifest_identity_hash,
            },
            "append_only_correction": True,
            "live_forbidden": True,
            "deploy_forbidden": True,
        }
        append_jsonl(Path(TASKS_14), correction)
        states[task_id] = correction
        superseded.append(task_id)
    return superseded


def main():
    now = datetime.now(timezone.utc)
    ts = now.isoformat()
    date = now.strftime("%Y%m%d")
    with open(MANIFEST, encoding="utf-8") as fh:
        manifest = json.load(fh)
    manifest_ver = manifest.get("worker_version", "")
    manifest_ver_norm = normalize_worker_version(manifest_ver)
    manifest_hash = manifest.get("package_hash", "")
    manifest_hash_norm = normalize_package_hash(manifest_hash)
    manifest_source_hash = manifest.get("source_hash", "")
    manifest_source_hash_norm = normalize_package_hash(
        manifest_source_hash
    )
    manifest_identity_hash = hashlib.sha256(
        json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    with open(NODE_STATE, encoding="utf-8") as fh:
        node_state = json.load(fh)
    workers = node_state.get("workers", node_state if isinstance(node_state, dict) else {})
    task_states = load_latest_task_states()
    interventions = load_upgrade_interventions()

    dispatched = []
    planned = []
    skipped = []
    for node_id in TARGET_NODES:
        superseded = supersede_obsolete_update_tasks(
            task_states,
            node_id,
            manifest_ver,
            manifest_hash,
            manifest_source_hash,
            manifest_identity_hash,
            ts,
        )
        skipped.extend(f"{node_id}:superseded_obsolete:{task_id}" for task_id in superseded)
        intervention = interventions.get(node_id) or {}
        if intervention:
            skipped.append(
                f"{node_id}:admin_recovery_required:"
                f"{intervention.get('classification') or 'unclassified'}"
            )
            continue
        node = workers.get(node_id, {}) if isinstance(workers, dict) else {}
        node_ver = node.get("worker_version", "")
        node_hash = node.get("package_hash", "")
        node_source_hash = node.get("runtime_source_hash", "")
        node_manifest_identity = node.get("manifest_identity_hash", "")
        node_ver_norm = normalize_worker_version(node_ver)
        node_hash_norm = normalize_package_hash(node_hash)
        current_task = node.get("current_task", "")
        matches = (
            manifest_ver_norm == node_ver_norm
            and node_hash_norm == manifest_hash_norm
            and normalize_package_hash(node_source_hash) == manifest_source_hash_norm
            and normalize_package_hash(node_manifest_identity)
            == manifest_identity_hash
        )
        if matches:
            skipped.append(f"{node_id}:match")
            continue
        if current_task:
            skipped.append(f"{node_id}:busy:{current_task}")
            continue
        version_slug = safe_version_slug(manifest_ver)
        base_task_id = f"daemon-manifest-check-selfupdate-{node_id}-{date}-v{version_slug}-001"
        task_id, retry_of, retry_ordinal, prior_status = retry_task_identity(
            base_task_id, task_states
        )
        if not task_id:
            skipped.append(
                f"{node_id}:{prior_status}:{retry_of}:retry_ordinal={retry_ordinal}"
            )
            continue
        seed = (
            f"worker_self_update:{node_id}:{date}:{manifest_ver}:"
            f"{manifest_hash_norm}:{manifest_source_hash_norm}:"
            f"{manifest_identity_hash}"
        )
        sig = f"qf:{hashlib.sha256(seed.encode()).hexdigest()[:20]}"
        task = {
            "event": "task_created",
            "task_id": task_id,
            "task_type": "worker_self_update",
            "target_node": node_id,
            "status": "pending",
            "task_layer": "repair_task",
            "source_dimension": "stability",
            "source_metric": "version_upgrade_auto",
            "mode": "light",
            "params": {
                "target_version": manifest_ver,
                "manifest_url": UPDATE_MANIFEST_URL,
                "download_url": PACKAGE_DOWNLOAD_URL,
                "package_url": PACKAGE_DOWNLOAD_URL,
                "package_sha256": manifest_hash,
                "package_hash": manifest_hash,
                "source_hash": manifest_source_hash,
                "manifest_identity_hash": manifest_identity_hash,
                "generated_by": "daemon_manifest_version_check_organ",
                "governance_signature": sig,
                "governance_signature_fields": {
                    "task_family": "worker_self_update",
                    "task_source": "daemon_manifest_version_check",
                    "worker_target": node_id,
                    "priority": 99,
                    "date": date,
                    "authorization_scope_id": "scope-v2-mvp-default-draft-001",
                },
                "priority": 99,
                "retry_of": retry_of,
                "retry_ordinal": retry_ordinal,
                "prior_attempt_status": prior_status,
                "detected_diff": {
                    "manifest_worker_version": manifest_ver,
                    "worker_heartbeat_version": node_ver,
                    "manifest_worker_version_normalized": manifest_ver_norm,
                    "worker_heartbeat_version_normalized": node_ver_norm,
                    "manifest_package_hash": manifest_hash,
                    "manifest_source_hash": manifest_source_hash,
                    "worker_package_hash": node_hash,
                    "manifest_package_hash_normalized": manifest_hash_norm,
                    "manifest_source_hash_normalized": (
                        manifest_source_hash_norm
                    ),
                    "worker_package_hash_normalized": node_hash_norm,
                    "manifest_identity_hash": manifest_identity_hash,
                    "worker_manifest_identity_hash": node_manifest_identity,
                },
            },
            "expected_evidence": [f"worker_version_{manifest_ver}", "package_hash_match"],
            "live_forbidden": True,
            "dispatch_policy": "self_operating_watermark",
            "trigger_reason": f"daemon organ: manifest {manifest_ver}/{manifest_hash[:12]} != {node_id} heartbeat {node_ver}/{str(node_hash)[:12]}",
            "timestamp": ts,
            "created_at": ts,
            "cycle_id": "daemon_manifest_check_001",
        }
        if retry_of:
            task["retry_of"] = retry_of
            task["retry_reason"] = (
                "previous self-update attempt reached a terminal/stale state "
                "while the authoritative heartbeat still proves the old package"
            )
        planned.append(task)
        task_states[task_id] = task
    if planned:
        ingestion = ingest_tasks(
            planned,
            source="daemon_manifest_version_check_organ",
            protect_hot=False,
            dry_run=False,
            payload_label="manifest_version_check_in_process",
            write_evidence=True,
        )
        manifest = ingestion.get("manifest") or {}
        dispatched = [
            str(item.get("task_id") or "")
            for item in manifest.get("ingested") or []
            if item.get("task_id")
        ]
        skipped.extend(
            f"ingestion_error:{item.get('error')}"
            for item in manifest.get("errors") or []
        )
        skipped.extend(
            f"ingestion_skipped:{item.get('task_id')}:{item.get('reason')}"
            for item in manifest.get("skipped") or []
        )
    if dispatched:
        print("DISPATCHED " + ", ".join(dispatched))
    else:
        print("NO_DISPATCH " + ", ".join(skipped))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
