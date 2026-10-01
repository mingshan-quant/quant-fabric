#!/usr/bin/env python3
"""Install the Hub-side buy-signal organ and atomically publish worker V1.1.23.19."""
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
STAGE = Path("/tmp/codex_buy_signal_organ_20260628")
BACKUP = ROOT / "08_backups" / "buy_signal_entry_quality_v1123_19_20260628"
WINDOWS_DIR = ROOT / "11_packages" / "local-worker-client_windows_v1"
PORTABLE_DIR = ROOT / "11_packages" / "local-worker-client_v1_1"
ZIP_PATH = ROOT / "11_packages" / "local-worker-client_windows_v1.zip"
MANIFEST_PATH = (
    ROOT / "11_packages" / "local-worker-client_windows_v1_manifest.json"
)

SCRIPT_TARGETS = {
    "observer_candidate_bridge.py": ROOT / "10_scripts" / "observer_candidate_bridge.py",
    "evidence_index_parameter_matrix_absorber.py": ROOT / "10_scripts" / "evidence_index_parameter_matrix_absorber.py",
    "bnb_factory_state_v2.py": ROOT / "10_scripts" / "bnb_factory_state_v2.py",
    "daily_control_plane.py": ROOT / "10_scripts" / "daily_control_plane.py",
    "bnb_entry_quality_effectiveness_v1.schema.json": ROOT / "09_configs" / "schemas" / "bnb_entry_quality_effectiveness_v1.schema.json",
}


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def atomic_copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=target.name + ".", dir=str(target.parent), delete=False
    ) as handle:
        tmp = Path(handle.name)
    shutil.copy2(str(source), str(tmp))
    os.replace(str(tmp), str(target))


def backup_file(source, relative):
    if not source.exists():
        return
    target = BACKUP / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(source), str(target))


def build_zip():
    with tempfile.NamedTemporaryFile(
        prefix="local-worker-client_windows_v1.",
        suffix=".zip",
        dir=str(ZIP_PATH.parent),
        delete=False,
    ) as handle:
        temporary = Path(handle.name)
    with zipfile.ZipFile(
        str(temporary), "w", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        for path in sorted(WINDOWS_DIR.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                archive.write(str(path), str(path.relative_to(WINDOWS_DIR)))
    with zipfile.ZipFile(str(temporary), "r") as archive:
        source_bytes = archive.read("local_worker_client.py")
        source_hash = hashlib.sha256(source_bytes).hexdigest()
        members = sorted(archive.namelist())
    os.replace(str(temporary), str(ZIP_PATH))
    return source_hash, members


def main():
    if not STAGE.exists():
        raise RuntimeError("staging directory missing")
    if BACKUP.exists():
        shutil.rmtree(str(BACKUP))
    BACKUP.mkdir(parents=True)

    backup_file(
        WINDOWS_DIR / "local_worker_client.py",
        "packages/local_worker_client_windows_v1.py.before",
    )
    backup_file(
        PORTABLE_DIR / "local_worker_client.py",
        "packages/local_worker_client_v1_1.py.before",
    )
    backup_file(
        ZIP_PATH, "packages/local-worker-client_windows_v1.zip.before"
    )
    backup_file(
        MANIFEST_PATH,
        "packages/local-worker-client_windows_v1_manifest.json.before",
    )
    for name, target in SCRIPT_TARGETS.items():
        backup_file(target, "hub/" + target.name + ".before")

    for name, target in SCRIPT_TARGETS.items():
        atomic_copy(STAGE / name, target)
        if target.suffix == ".py":
            target.chmod(0o755)

    worker_source = STAGE / "local_worker_client.py"
    atomic_copy(worker_source, WINDOWS_DIR / "local_worker_client.py")
    atomic_copy(worker_source, PORTABLE_DIR / "local_worker_client.py")
    source_hash, members = build_zip()
    expected_source_hash = digest(worker_source)
    if source_hash != expected_source_hash:
        raise RuntimeError("zip source hash mismatch")
    package_hash = digest(ZIP_PATH)

    manifest = json.loads(
        (BACKUP / "packages/local-worker-client_windows_v1_manifest.json.before")
        .read_text(encoding="utf-8")
    )
    old_version = manifest.get("worker_version")
    old_hash = manifest.get("package_hash")
    for capability in (
        "entry_signal_parameter_effectiveness_v1123_19",
        "enter_tag_evidence_v1123_19",
    ):
        if capability not in manifest["capabilities"]:
            manifest["capabilities"].append(capability)
        if capability not in manifest["required_capabilities"]:
            manifest["required_capabilities"].append(capability)
    timestamp = datetime.now(timezone.utc).isoformat()
    manifest.update({
        "worker_version": "V1.1.23.19",
        "current_worker_version": "V1.1.23.19",
        "source_hash": source_hash,
        "package_hash": package_hash,
        "codex_patch": "buy_signal_entry_quality_organ_v1123_19",
        "updated_at": timestamp,
        "generated_at": timestamp,
        "rollback": {
            "backup_path": str(BACKUP),
            "previous_version": old_version,
            "previous_package_hash": old_hash,
            "restore_files": [
                "packages/local_worker_client_windows_v1.py.before",
                "packages/local_worker_client_v1_1.py.before",
                "packages/local-worker-client_windows_v1.zip.before",
                "packages/local-worker-client_windows_v1_manifest.json.before",
                "hub/observer_candidate_bridge.py.before",
                "hub/evidence_index_parameter_matrix_absorber.py.before",
                "hub/bnb_factory_state_v2.py.before",
                "hub/daily_control_plane.py.before",
            ],
        },
    })
    manifest["notes"] = (
        str(manifest.get("notes") or "")
        + "\nV1.1.23.19: generated parameter strategies consume buy_rsi through auditable entry_signal_mode expressions; backtest evidence records enter_tag counts and within-timeframe entry-count variance; observer grows one research-only BNB entry-quality affected slice after exit-parameter consumption is proven."
    )
    manifest_tmp = MANIFEST_PATH.with_suffix(".json.tmp")
    manifest_tmp.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(str(manifest_tmp), str(MANIFEST_PATH))

    report = {
        "event": "buy_signal_entry_quality_release",
        "timestamp": timestamp,
        "version": "V1.1.23.19",
        "source_hash": source_hash,
        "package_hash": package_hash,
        "zip_member_count": len(members),
        "zip_members": members,
        "manifest_path": str(MANIFEST_PATH),
        "zip_path": str(ZIP_PATH),
        "backup_path": str(BACKUP),
        "scripts": [str(target) for target in SCRIPT_TARGETS.values()],
        "capabilities": [
            "entry_signal_parameter_effectiveness_v1123_19",
            "enter_tag_evidence_v1123_19",
        ],
        "live_or_authorization_changed": False,
    }
    (BACKUP / "release_manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
