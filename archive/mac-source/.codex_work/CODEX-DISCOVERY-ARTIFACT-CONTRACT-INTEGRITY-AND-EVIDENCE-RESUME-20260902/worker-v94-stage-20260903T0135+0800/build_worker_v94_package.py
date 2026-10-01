#!/usr/bin/env python3
"""Build the V1.1.23.94 immutable Worker release from the v93 baseline.

This is a staging-only release builder.  It intentionally packages only the
files declared by the prior manifest, uses a fixed ZIP timestamp, and writes
the resulting package, manifest, and task-pinning identity together.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path


HERE = Path(__file__).resolve().parent
BASE_MANIFEST = HERE / "base_manifest.json"
OUT_DIR = HERE / "release_v112394"
VERSION = "V1.1.23.94"
OBSERVABILITY_CAPABILITY = "freqtrade_offline_market_metadata_failure_observability_v1123_88"
STAGE_OBSERVABILITY_CAPABILITY = "freqtrade_offline_market_metadata_failure_stage_observability_v1123_90"
PROJECTION_CAPABILITY = "worker_release_manifest_runtime_capability_projection_v1123_89"
ATOMIC_METADATA_MATERIALIZATION_CAPABILITY = (
    "freqtrade_offline_market_metadata_atomic_materialization_v1123_92"
)
DESTINATION_SUBSTAGE_CAPABILITY = (
    "freqtrade_offline_market_metadata_destination_substage_observability_v1123_93"
)
COMPACT_WORKSPACE_CAPABILITY = (
    "freqtrade_offline_market_metadata_compact_workspace_v1123_94"
)
TASK_ID = "CODEX-DISCOVERY-ARTIFACT-CONTRACT-INTEGRITY-AND-EVIDENCE-RESUME-20260902"


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def canonical_json(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def extend_capabilities(manifest: dict, key: str, additions: list[str]) -> None:
    existing = manifest.get(key)
    values = [str(value) for value in existing] if isinstance(existing, list) else []
    for capability in additions:
        if capability not in values:
            values.append(capability)
    manifest[key] = values


def main() -> int:
    manifest = json.loads(BASE_MANIFEST.read_text(encoding="utf-8"))
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise RuntimeError("base_manifest_files_missing")
    source = HERE / "local_worker_client.py"
    if 'VERSION = "1.1.23.94"' not in source.read_text(encoding="utf-8"):
        raise RuntimeError("source_version_not_v112394")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = OUT_DIR / "local-worker-client_windows_v1.zip"
    updated_files = []
    for item in files:
        relative = str(item.get("path") or "").replace("\\", "/")
        path = HERE / relative
        if not relative or relative.startswith("/") or ".." in Path(relative).parts:
            raise RuntimeError(f"invalid_manifest_path:{relative}")
        if not path.is_file():
            raise RuntimeError(f"declared_source_missing:{relative}")
        updated_files.append({"path": relative, "sha256": sha256_bytes(path.read_bytes())})

    with zipfile.ZipFile(
        zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for item in sorted(updated_files, key=lambda row: row["path"]):
            source_path = HERE / item["path"]
            info = zipfile.ZipInfo(item["path"], date_time=(2026, 9, 3, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, source_path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)

    package_hash = sha256_bytes(zip_path.read_bytes())
    source_hash = sha256_bytes(source.read_bytes())
    release_capabilities = [
        OBSERVABILITY_CAPABILITY,
        PROJECTION_CAPABILITY,
        STAGE_OBSERVABILITY_CAPABILITY,
        ATOMIC_METADATA_MATERIALIZATION_CAPABILITY,
        DESTINATION_SUBSTAGE_CAPABILITY,
        COMPACT_WORKSPACE_CAPABILITY,
    ]
    for key in (
        "capabilities",
        "runtime_capabilities",
        "routing_capabilities",
        "required_capabilities",
    ):
        extend_capabilities(manifest, key, release_capabilities)
    manifest.update(
        {
            "worker_version": VERSION,
            "current_worker_version": VERSION,
            "manifest_id": f"local-worker-client_windows_v1_{VERSION}",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "files": updated_files,
            "package_hash": package_hash,
            "zip_sha256": package_hash,
            "source_hash": source_hash,
            "metadata_preflight_failure_observability_patch": {
                "id": TASK_ID,
                "capability": OBSERVABILITY_CAPABILITY,
                "schema_version": "deterministic_validator_metadata_failure_observation_v1",
                "summary": (
                    "Worker preserves fail-closed metadata materialization while returning "
                    "only safe error category and namespaced SHA-256 fingerprint; raw "
                    "transport and node-local exception text remains local."
                ),
                "trading_boundary": (
                    "research-only observability; no trading, capital, credential, "
                    "forward, live, or economic-promotion authorization change."
                ),
            },
            "metadata_preflight_failure_stage_observability_patch": {
                "id": TASK_ID,
                "capability": STAGE_OBSERVABILITY_CAPABILITY,
                "schema_version": "deterministic_validator_metadata_failure_observation_v2",
                "safe_materialization_stages": [
                    "contract_validation",
                    "bundle_download",
                    "bundle_hash",
                    "bundle_parse",
                    "bundle_semantic_validation",
                    "offline_support_files",
                    "prepared",
                ],
                "summary": (
                    "For a v90-pinned task only, Worker returns a finite safe "
                    "metadata materialization stage while retaining redacted error "
                    "categories and fingerprints. Raw transport and node-local "
                    "exception text remains local."
                ),
                "trading_boundary": (
                    "research-only observability; no trading, capital, credential, "
                    "forward, live, or economic-promotion authorization change."
                ),
            },
            "metadata_preflight_atomic_materialization_patch": {
                "id": TASK_ID,
                "capability": ATOMIC_METADATA_MATERIALIZATION_CAPABILITY,
                "schema_version": "metadata_bundle_atomic_materialization_v2",
                "safe_materialization_substages": [
                    "contract_validation",
                    "bundle_transport_fetch",
                    "bundle_destination_prepare",
                    "bundle_destination_write",
                    "bundle_destination_flush",
                    "bundle_destination_sync",
                    "bundle_destination_activate",
                    "bundle_hash",
                    "bundle_parse",
                    "bundle_semantic_validation",
                    "offline_support_files",
                    "prepared",
                ],
                "summary": (
                    "Worker fetches an immutable offline metadata bundle before "
                    "creating the destination and atomically replaces the final "
                    "path only after write, flush, and fsync complete. It reports "
                    "a finite safe destination substage and never falls back to a "
                    "live exchange source."
                ),
                "trading_boundary": (
                    "research-only offline metadata materialization; no trading, "
                    "capital, credential, forward, live, or economic-promotion "
                    "authorization change."
                ),
            },
            "metadata_preflight_destination_substage_patch": {
                "id": TASK_ID,
                "capability": DESTINATION_SUBSTAGE_CAPABILITY,
                "schema_version": "metadata_bundle_destination_substage_v1",
                "durability_mode": "write_flush_fsync_atomic_replace_v1",
                "safe_materialization_substages": [
                    "bundle_destination_prepare",
                    "bundle_destination_write",
                    "bundle_destination_flush",
                    "bundle_destination_sync",
                    "bundle_destination_activate",
                ],
                "summary": (
                    "A local metadata materialization failure exposes only the "
                    "failed destination operation and a redacted error category. "
                    "No raw node-local path or exception text crosses the Worker "
                    "boundary."
                ),
                "trading_boundary": (
                    "research-only offline metadata materialization; no trading, "
                    "capital, credential, forward, live, or economic-promotion "
                    "authorization change."
                ),
            },
            "metadata_preflight_compact_workspace_patch": {
                "id": TASK_ID,
                "capability": COMPACT_WORKSPACE_CAPABILITY,
                "schema_version": "metadata_bundle_compact_workspace_v1",
                "workspace_mode": "compact_content_task_scoped_v1",
                "summary": (
                    "Worker materializes each immutable offline metadata bundle in "
                    "a compact identity-derived workspace instead of using long task "
                    "and filename paths. Content hash and contract hash remain the "
                    "only accepted bundle identity; an over-budget base path fails "
                    "closed without a live exchange fallback."
                ),
                "trading_boundary": (
                    "research-only offline metadata materialization; no trading, "
                    "capital, credential, forward, live, or economic-promotion "
                    "authorization change."
                ),
            },
            "startup_governance_filename_normalization_patch": {
                "id": TASK_ID,
                "schema_version": "worker_startup_governance_filename_contract_v1",
                "node_identity_form": "canonical_hyphenated_node_id",
                "package_filename_form": "node_id_hyphen_to_underscore_v1",
                "summary": (
                    "Startup governance derives package script filenames from the "
                    "same underscore-normalized node token used by the immutable "
                    "release manifest. It never changes the canonical node id."
                ),
                "trading_boundary": (
                    "worker package/runtime contract repair only; no trading, capital, "
                    "credential, forward, live, or economic-promotion authorization change."
                ),
            },
        }
    )
    manifest["release_manifest_runtime_capability_projection_patch"] = {
        "id": TASK_ID,
        "capability": PROJECTION_CAPABILITY,
        "summary": (
            "Heartbeat capabilities are the union of code-native capabilities and "
            "runtime_capabilities declared by the adjacent immutable release manifest "
            "only after version, source hash, and package-file verification succeeds."
        ),
        "fail_closed": (
            "A missing, malformed, or mismatched release manifest contributes no "
            "manifest-derived runtime capability."
        ),
        "trading_boundary": (
            "worker package/runtime contract repair only; no trading, capital, "
            "credential, forward, live, or economic-promotion authorization change."
        ),
    }
    notes = str(manifest.get("notes") or "")
    manifest["notes"] = (
        notes
        + "\nV1.1.23.94: deterministic-validator offline metadata bundle "
        "materialization uses a compact content-and-task-scoped workspace below "
        "the results root, so descriptive task and bundle names cannot exceed the "
        "legacy Windows path budget. A path-budget error remains fail-closed and "
        "cannot trigger live exchange fallback."
    )
    manifest_path = OUT_DIR / "local-worker-client_windows_v1_manifest.json"
    write_json(manifest_path, manifest)
    manifest_identity_hash = sha256_bytes(canonical_json(manifest))
    write_json(
        OUT_DIR / "release_identity.json",
        {
            "task_id": TASK_ID,
            "worker_version": VERSION,
            "package_hash": package_hash,
            "source_hash": source_hash,
            "manifest_identity_hash": manifest_identity_hash,
            "capabilities": release_capabilities,
            "manifest_path": manifest_path.name,
            "zip_path": zip_path.name,
        },
    )
    write_json(
        HERE / "worker_self_update_v112393.payload.json",
        {
            "task_id": (
                "codex-discovery-artifact-metadata-compact-workspace-"
                "worker-v94-20260903-001"
            ),
            "task_type": "worker_self_update",
            "target_node": "local-01",
            "priority": "high",
            "require_worker_version": "V1.1.23.93",
            "required_capabilities": ["worker_self_update"],
            "params": {
                "bootstrap_self_update_staging": True,
                "target_worker_version": VERSION.lstrip("V"),
                "download_url": (
                    "https://47.239.19.85:18080/api/package/"
                    "local-worker-client_windows_v1.zip"
                ),
                "manifest_url": (
                    "https://47.239.19.85:18080/api/package/"
                    "local-worker-client_windows_v1_manifest.json"
                ),
                "package_hash": package_hash,
                "source_hash": source_hash,
                "manifest_identity_hash": manifest_identity_hash,
                "required_capabilities": ["worker_self_update"],
                "task_source": (
                    "codex_discovery_artifact_metadata_compact_workspace_"
                    "v112394"
                ),
                "research_only": True,
                "no_trading": True,
                "live_forbidden": True,
                "forward_forbidden": True,
                "dry_run_forbidden": True,
                "deploy_forbidden": True,
                "enforce_capabilities": True,
                "handler_schema": "worker_self_update_stage_v1",
                "mutation_scope": "worker_release_staging_and_system_workerhost_handoff",
            },
        },
    )
    print(json.dumps(json.loads((OUT_DIR / "release_identity.json").read_text()), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
