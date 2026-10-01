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

sys.path.insert(0, "/opt/quant-fabric/10_scripts")
from safe_task_ingestion import ingest_tasks

MANIFEST = "/opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json"
NODE_STATE = "/opt/quant-fabric/14_ledgers/latest_node_state.json"
TASKS_14 = "/opt/quant-fabric/14_ledgers/tasks.jsonl"
TASKS_02 = "/opt/quant-fabric/02_tasks/tasks.jsonl"
TARGET_NODES = ("local-01", "local-02")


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
    acceptable_hashes = {
        value
        for value in (manifest_hash_norm, manifest_source_hash_norm)
        if value
    }
    with open(NODE_STATE, encoding="utf-8") as fh:
        node_state = json.load(fh)
    workers = node_state.get("workers", node_state if isinstance(node_state, dict) else {})
    try:
        with open(TASKS_14, encoding="utf-8", errors="ignore") as fh:
            existing = fh.read()
    except Exception:
        existing = ""

    dispatched = []
    planned = []
    skipped = []
    for node_id in TARGET_NODES:
        node = workers.get(node_id, {}) if isinstance(workers, dict) else {}
        node_ver = node.get("worker_version", "")
        node_hash = node.get("package_hash", "")
        node_ver_norm = normalize_worker_version(node_ver)
        node_hash_norm = normalize_package_hash(node_hash)
        current_task = node.get("current_task", "")
        matches = (
            manifest_ver_norm == node_ver_norm
            and node_hash_norm in acceptable_hashes
        )
        if matches:
            skipped.append(f"{node_id}:match")
            continue
        if current_task:
            skipped.append(f"{node_id}:busy:{current_task}")
            continue
        version_slug = safe_version_slug(manifest_ver)
        task_id = f"daemon-manifest-check-selfupdate-{node_id}-{date}-v{version_slug}-001"
        if task_id in existing:
            skipped.append(f"{node_id}:existing:{task_id}")
            continue
        seed = f"worker_self_update:{node_id}:{date}:{manifest_ver}:{manifest_hash_norm}"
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
                "package_url": "http://47.239.19.85:18080/api/package/local-worker-client_windows_v1.zip",
                "package_sha256": manifest_hash,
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
                    "acceptable_worker_hashes": sorted(acceptable_hashes),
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
        planned.append(task)
        existing += task_id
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
