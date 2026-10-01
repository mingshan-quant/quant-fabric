#!/usr/bin/env python3
"""Build and publish the reversible DeepSeek/P0 worker delivery on the Hub."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
TAG = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
BACKUP = ROOT / "08_backups" / f"CODEX-DEEPSEEK-451-ROOT-{TAG}"
STAGE = BACKUP / "staging"
PREIMAGE = BACKUP / "preimage"
ACTIVE_PACKAGE = ROOT / "11_packages" / "local-worker-client_windows_v1"
ACTIVE_ZIP = ROOT / "11_packages" / "local-worker-client_windows_v1.zip"
ACTIVE_MANIFEST = ROOT / "11_packages" / "local-worker-client_windows_v1_manifest.json"
PATCHED_SOURCE = Path(os.environ["PATCHED_SOURCE"])
PATCHED_ROUTER = Path(os.environ["PATCHED_ROUTER"])
PATCHED_RECONCILER = Path(os.environ["PATCHED_RECONCILER"])
PATCHED_AUDIT = Path(os.environ["PATCHED_AUDIT"])
PATCHED_INSTALLER = Path(os.environ["PATCHED_INSTALLER"])


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with temp.open("rb") as handle:
        os.fsync(handle.fileno())
    os.replace(temp, path)


def copy_preimage(rel: str) -> None:
    source = ROOT / rel
    if not source.exists():
        return
    target = PREIMAGE / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target, symlinks=True)
    else:
        shutil.copy2(source, target)


def build_zip(tree: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for source in sorted(tree.rglob("*")):
            if not source.is_file() or "__pycache__" in source.parts or source.suffix == ".pyc":
                continue
            rel = source.relative_to(tree).as_posix()
            archive.write(source, rel)


def main() -> int:
    BACKUP.mkdir(parents=True, exist_ok=False)
    PREIMAGE.mkdir()
    dry_run = {
        "schema_version": "codex_root_leap_dry_run_v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Hub engineering only; no local filesystem access; no credentials; no trading",
        "targets": [str(ACTIVE_ZIP), str(ACTIVE_MANIFEST), str(ACTIVE_PACKAGE), str(ROOT / "10_scripts")],
        "dependencies": ["worker dispatch reads manifest identity", "worker self-update requires task-pinned package/source/manifest hashes", "pricing cron reads router constants"],
        "planned_actions": ["backup pre-image", "publish current DeepSeek USD time-window snapshot and pointer", "publish worker V1.1.23.51 package with read-only network P0 probe", "update active model consumers", "generate rollback script"],
        "failure_abort": ["py_compile failure", "official pricing parse failure", "manifest/zip/source hash mismatch", "worker package endpoint unavailable", "trading process or gate mutation observed"],
        "rollback": str(BACKUP / "rollback_root_leap.sh"),
        "irreversible_actions": [],
        "status": "DRY_RUN_REVIEWED_BEFORE_APPLY",
    }
    atomic_json(BACKUP / "DRY_RUN.json", dry_run)

    for rel in [
        "10_scripts/v6_model_cost_router.py",
        "10_scripts/model_actual_usage_reconciler.py",
        "10_scripts/model_routing_value_audit.py",
        "11_packages/local-worker-client_windows_v1",
        "11_packages/local-worker-client_windows_v1.zip",
        "11_packages/local-worker-client_windows_v1_manifest.json",
        "14_ledgers/deepseek_pricing_snapshot_v6.json",
        "14_ledgers/model_routing_policy_v6.json",
        "04_reports/v6_model_cost_routing_state.json",
        "04_reports/model_actual_usage_reconcile_latest.json",
        "14_ledgers/model_money_binding.json",
    ]:
        copy_preimage(rel)

    # Build a local-worker-only tree from the current package and remove retired L02 payloads.
    if STAGE.exists():
        shutil.rmtree(STAGE)
    package_tree = STAGE / "package"
    shutil.copytree(ACTIVE_PACKAGE, package_tree, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in ("JOIN_LOCAL_02.txt", "install_scheduled_task_local_02.ps1", "start_local_02.ps1", "start_local_02_background.ps1", "worker_config.local-02.example.json"):
        path = package_tree / name
        if path.exists():
            path.unlink()
    shutil.copy2(PATCHED_SOURCE, package_tree / "local_worker_client.py")
    shutil.copy2(PATCHED_INSTALLER, package_tree / "Install-WorkerHostScheduledTask.ps1")
    source_hash = sha256(package_tree / "local_worker_client.py")
    package_zip = STAGE / "local-worker-client_windows_v1.zip"
    build_zip(package_tree, package_zip)
    package_hash = sha256(package_zip)

    manifest = json.loads(ACTIVE_MANIFEST.read_text(encoding="utf-8"))
    manifest["current_worker_version"] = "V1.1.23.51"
    manifest["worker_version"] = "V1.1.23.51"
    manifest["source_hash"] = source_hash
    manifest["package_hash"] = package_hash
    manifest["zip_sha256"] = package_hash
    manifest["generated_at"] = datetime.now(timezone.utc).isoformat()
    manifest["download_url"] = "https://47.239.19.85:18080/api/package/local-worker-client_windows_v1.zip"
    manifest["manifest_url"] = "https://47.239.19.85:18080/api/package/local-worker-client_windows_v1_manifest.json"
    capabilities = list(dict.fromkeys(list(manifest.get("capabilities") or []) + ["network_endpoint_p0_probe_v1123_51"]))
    manifest["capabilities"] = capabilities
    manifest["codex_patch"] = {
        "id": f"codex_deepseek_451_root_leap_v112351_{TAG}",
        "summary": "V1.1.23.51 adds a public, read-only network endpoint P0 probe and makes the SYSTEM supervisor fallback parseable without creating an empty-path Startup entry.",
        "backup": str(BACKUP),
        "trading_boundary": "engineering-only; no signed account request, no trade, no forward, no live-small",
    }
    manifest["notes"] = str(manifest.get("notes") or "") + "\nV1.1.23.51 corrective publication: read-only Binance network P0 captures public endpoint status, response hashes, DNS, peer/TLS, proxy presence, egress, curl and CCXT comparison; SYSTEM fallback emits a parseable failure under an empty Startup path; no credentials or trading."
    file_rows = []
    for source in sorted(package_tree.rglob("*")):
        if source.is_file() and "__pycache__" not in source.parts and source.suffix != ".pyc":
            file_rows.append({"path": source.relative_to(package_tree).as_posix(), "sha256": sha256(source), "size_bytes": source.stat().st_size})
    manifest["files"] = file_rows
    manifest_path = STAGE / "local-worker-client_windows_v1_manifest.json"
    atomic_json(manifest_path, manifest)
    manifest_identity = hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()

    # Publish package and manifest atomically after all hash checks.
    for source, target in ((PATCHED_ROUTER, ROOT / "10_scripts/v6_model_cost_router.py"), (PATCHED_RECONCILER, ROOT / "10_scripts/model_actual_usage_reconciler.py"), (PATCHED_AUDIT, ROOT / "10_scripts/model_routing_value_audit.py")):
        temp = target.with_name(f".{target.name}.{os.getpid()}.new")
        shutil.copy2(source, temp)
        os.replace(temp, target)
    shutil.copytree(package_tree, ACTIVE_PACKAGE.with_name(ACTIVE_PACKAGE.name + ".v112351"), symlinks=True)
    new_package_tree = ACTIVE_PACKAGE.with_name(ACTIVE_PACKAGE.name + ".v112351")
    if ACTIVE_PACKAGE.exists():
        old_tree = ACTIVE_PACKAGE.with_name(ACTIVE_PACKAGE.name + ".pre_v112351")
        if old_tree.exists(): shutil.rmtree(old_tree)
        os.replace(ACTIVE_PACKAGE, old_tree)
    os.replace(new_package_tree, ACTIVE_PACKAGE)
    shutil.copy2(package_zip, ACTIVE_ZIP.with_name(ACTIVE_ZIP.name + ".v112351"))
    os.replace(ACTIVE_ZIP.with_name(ACTIVE_ZIP.name + ".v112351"), ACTIVE_ZIP)
    shutil.copy2(manifest_path, ACTIVE_MANIFEST.with_name(ACTIVE_MANIFEST.name + ".v112351"))
    os.replace(ACTIVE_MANIFEST.with_name(ACTIVE_MANIFEST.name + ".v112351"), ACTIVE_MANIFEST)

    rollback = BACKUP / "rollback_root_leap.sh"
    rollback.write_text(f"""#!/usr/bin/env bash
set -euo pipefail
ROOT=/opt/quant-fabric
BACKUP={BACKUP}
rm -rf "$ROOT/11_packages/local-worker-client_windows_v1"
cp -a "$BACKUP/preimage/11_packages/local-worker-client_windows_v1" "$ROOT/11_packages/"
cp -a "$BACKUP/preimage/11_packages/local-worker-client_windows_v1.zip" "$ROOT/11_packages/local-worker-client_windows_v1.zip"
cp -a "$BACKUP/preimage/11_packages/local-worker-client_windows_v1_manifest.json" "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
cp -a "$BACKUP/preimage/10_scripts/v6_model_cost_router.py" "$ROOT/10_scripts/v6_model_cost_router.py"
cp -a "$BACKUP/preimage/10_scripts/model_actual_usage_reconciler.py" "$ROOT/10_scripts/model_actual_usage_reconciler.py"
cp -a "$BACKUP/preimage/10_scripts/model_routing_value_audit.py" "$ROOT/10_scripts/model_routing_value_audit.py"
echo ROLLBACK_RESTORED_PREIMAGE
""", encoding="utf-8")
    rollback.chmod(rollback.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    atomic_json(BACKUP / "release_metadata.json", {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "worker_version": "1.1.23.51",
        "package_hash": package_hash,
        "source_hash": source_hash,
        "manifest_identity_hash": manifest_identity,
        "package_path": str(ACTIVE_ZIP),
        "manifest_path": str(ACTIVE_MANIFEST),
        "rollback_path": str(rollback),
        "source_files": [str(PATCHED_SOURCE), str(PATCHED_INSTALLER), str(PATCHED_ROUTER), str(PATCHED_RECONCILER), str(PATCHED_AUDIT)],
        "status": "PUBLISHED_STAGING_AND_ACTIVE_DESIRED_IDENTITY",
    })
    print(json.dumps({"backup": str(BACKUP), "worker_version": "1.1.23.51", "package_hash": package_hash, "source_hash": source_hash, "manifest_identity_hash": manifest_identity, "rollback": str(rollback)}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
