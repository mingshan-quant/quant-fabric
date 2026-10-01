#!/usr/bin/env python3
"""Build the credential-free deterministic V1.1.23.46 worker package."""

from __future__ import annotations

import ast
import hashlib
import json
import py_compile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PACKAGE_DIR = ROOT / "package"
MANIFEST_BEFORE = ROOT / "worker_manifest.before.json"
MANIFEST_AFTER = ROOT / "local-worker-client_windows_v1_manifest.v112346.json"
ZIP_PATH = ROOT / "local-worker-client_windows_v1_v112346.zip"
VERSION = "V1.1.23.46"
FIXED_ZIP_TIME = (2026, 7, 30, 0, 0, 0)
BACKUP = "/opt/quant-fabric/08_backups/CODEX-ROOT-GLOBAL-LEAP-20260729T182011Z"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def package_files() -> list[Path]:
    files = []
    for path in sorted(PACKAGE_DIR.iterdir(), key=lambda item: item.name):
        if not path.is_file() or path.suffix == ".pyc":
            continue
        if path.name.startswith("worker_config.") and not path.name.endswith(".example.json"):
            raise RuntimeError(f"credential-bearing config must not enter public package: {path}")
        files.append(path)
    return files


def source_contract(source: Path) -> tuple[list[str], list[str]]:
    tree = ast.parse(source.read_text(encoding="utf-8"))
    found = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        if node.name not in {"capabilities", "supported_task_types"}:
            continue
        returned = next((item for item in ast.walk(node) if isinstance(item, ast.Return)), None)
        if returned is None:
            raise RuntimeError(f"{node.name} has no return")
        values = ast.literal_eval(returned.value)
        if not isinstance(values, list) or len(values) != len(set(values)):
            raise RuntimeError(f"{node.name} must be a unique literal list")
        found[node.name] = values
    if set(found) != {"capabilities", "supported_task_types"}:
        raise RuntimeError("worker capability contract missing")
    return found["capabilities"], found["supported_task_types"]


def build_zip(files: list[Path]) -> None:
    with zipfile.ZipFile(
        ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for path in files:
            info = zipfile.ZipInfo(path.name, FIXED_ZIP_TIME)
            info.create_system = 3
            info.external_attr = (0o100644 & 0xFFFF) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(
                info,
                path.read_bytes(),
                compress_type=zipfile.ZIP_DEFLATED,
                compresslevel=9,
            )


def assert_public_package_safe(files: list[Path]) -> None:
    forbidden_names = {
        "worker_config.local-01.json",
        "worker_config.local-02.json",
        ".env",
    }
    if forbidden_names.intersection(path.name for path in files):
        raise RuntimeError("public package contains a credential-bearing filename")
    with zipfile.ZipFile(ZIP_PATH) as archive:
        names = set(archive.namelist())
        if forbidden_names.intersection(names):
            raise RuntimeError("ZIP contains a credential-bearing filename")
        for name in names:
            content = archive.read(name)
            if b'"worker_api_token": "qf_' in content:
                raise RuntimeError(f"ZIP contains an embedded worker token: {name}")


def main() -> None:
    source = PACKAGE_DIR / "local_worker_client.py"
    if 'VERSION = "1.1.23.46"' not in source.read_text(encoding="utf-8"):
        raise RuntimeError("worker source version mismatch")
    py_compile.compile(str(source), doraise=True)
    capabilities, task_types = source_contract(source)
    files = package_files()
    build_zip(files)
    assert_public_package_safe(files)

    manifest = json.loads(MANIFEST_BEFORE.read_text(encoding="utf-8"))
    generated_at = datetime(*FIXED_ZIP_TIME, tzinfo=timezone.utc).isoformat()
    source_hash = sha256(source)
    package_hash = sha256(ZIP_PATH)
    manifest.update({
        "schema_version": "quant_fabric_worker_package_manifest_v2",
        "current_worker_version": VERSION,
        "worker_version": VERSION,
        "source_hash": source_hash,
        "package_hash": package_hash,
        "zip_sha256": package_hash,
        "package_size_bytes": ZIP_PATH.stat().st_size,
        "generated_at": generated_at,
        "updated_at": generated_at,
        "capabilities": capabilities,
        "runtime_capabilities": capabilities,
        "routing_capabilities": capabilities,
        "required_capabilities": capabilities,
        "supported_task_types": task_types,
        "public_package_credentials": False,
        "credential_delivery_contract": "node-local trusted channel only; never public ZIP",
        "immutable_release_manifest": True,
        "codex_patch": {
            "id": "codex_root_global_leap_v112346_20260730",
            "summary": "V1.1.23.46 pins worker updates to task identities, migrates bearer traffic to a private CA, and activates random node-scoped credentials through RSA-OAEP.",
            "capabilities": [
                "worker_self_update_drain_first_v1123_42",
                "worker_runtime_source_identity_v1123_42",
                "worker_single_instance_lock_v1123_42",
                "worker_persistent_supervisor_v1123_42",
                "worker_lease_continuity_canary_v1123_42",
                "worker_immutable_release_pointer_v1123_42",
                "worker_supervisor_recovery_canary_v1123_43",
                "worker_transactional_supervisor_install_v1123_44",
                "worker_preexit_host_handoff_v1123_44",
                "worker_node_bound_credential_migration_v1123_46",
                "worker_random_node_credential_activation_v1123_46",
                "worker_pinned_tls_transport_v1123_46",
                "worker_self_update_task_pinned_supply_chain_v1123_46",
            ],
            "backup": BACKUP,
        },
        "codex_patch_notes": {
            "hub_only_changes": False,
            "purpose": "make three-node runtime continuity an idempotent shared contract",
            "trading_boundary": "engineering-only; no strategy, OOS, forward, live, capital or API-key authorization change",
        },
        "rollback": {
            "path": f"{BACKUP}/rollback_root_global_leap.sh",
            "preimage": BACKUP,
            "restores_worker_version": "V1.1.23.45",
        },
        "hash_semantics": {
            "package_hash": "sha256 of credential-free transport ZIP",
            "source_hash": "sha256 of the actually executing local_worker_client.py",
            "manifest_identity_hash": "sha256 of canonical JSON manifest content",
            "runtime_identity": "version + transport package hash + source hash + manifest identity + runtime generation",
        },
        "release_notes": list(manifest.get("release_notes") or []) + [
            "V1.1.23.42 replaces periodic detached restarts with one persistent foreground WorkerHost and OS-held single-instance lock.",
            "Updates stage an immutable release, commit result/evidence, switch an atomic pointer, and require a new runtime heartbeat before completion.",
            "Task claims carry claim_id, lease token and runtime generation; stale process result/evidence is rejected by Hub fencing.",
            "The public worker ZIP no longer contains node credentials.",
            "V1.1.23.43 adds a non-trading controlled child-exit canary so the persistent WorkerHost recovery path can be proved by a new runtime generation.",
            "V1.1.23.44 preserves every legacy recovery entry until a verified SYSTEM WorkerHost task exists and reports non-admin fallback honestly.",
            "V1.1.23.44 starts the persistent WorkerHost before the old foreground worker exits, eliminating the detached delayed-launch gap.",
            "V1.1.23.44 includes a SHA-pinned administrator recovery tool for nodes whose old updater already removed their startup entry.",
            "V1.1.23.46 requires task-pinned package, source and manifest identities before an update can stage.",
            "V1.1.23.46 migrates all bearer-token calls to a TLS endpoint validated by the packaged private CA.",
            "V1.1.23.46 can activate a random node credential from RSA-OAEP ciphertext; plaintext never enters package, task, result or evidence.",
        ],
    })
    manifest["files"] = [
        {"path": path.name, "sha256": sha256(path), "size_bytes": path.stat().st_size}
        for path in files
    ]
    MANIFEST_AFTER.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "version": VERSION,
        "source_sha256": source_hash,
        "package_sha256": package_hash,
        "package_size_bytes": ZIP_PATH.stat().st_size,
        "manifest_sha256": sha256(MANIFEST_AFTER),
        "capability_count": len(capabilities),
        "task_type_count": len(task_types),
        "file_count": len(files),
        "credential_files": 0,
    }, indent=2))


if __name__ == "__main__":
    main()
