#!/usr/bin/env python3
"""Restore the delivery pre-image into an isolated directory and validate it."""

from __future__ import annotations

import hashlib
import json
import py_compile
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


DELIVERY = Path(
    "/opt/quant-fabric/08_backups/"
    "CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z"
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_sums(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        digest, file_name = line.split(None, 1)
        values[file_name.strip()] = digest
    return values


def main() -> int:
    core_expected = parse_sums(DELIVERY / "SHA256SUMS.before")
    errors = []
    checked = []
    with tempfile.TemporaryDirectory(
        prefix="codex-open-frontier-restore-", dir=str(DELIVERY)
    ) as directory:
        target = Path(directory)
        for source_name, expected in sorted(core_expected.items()):
            source = Path(source_name)
            relative = source.relative_to(DELIVERY)
            restored = target / relative
            restored.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, restored)
            actual = sha256_file(restored)
            checked.append({
                "source": str(source),
                "restored": str(restored.relative_to(target)),
                "sha256": actual,
            })
            if actual != expected:
                errors.append(f"core_sha_mismatch:{relative}")
            if restored.suffix == ".py":
                try:
                    py_compile.compile(str(restored), doraise=True)
                except py_compile.PyCompileError as exc:
                    errors.append(f"core_py_compile:{relative}:{exc.msg}")
            if restored.suffix == ".json":
                try:
                    json.loads(restored.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    errors.append(f"core_json:{relative}:{exc}")

        worker_preimage = DELIVERY / "preimage/worker_package"
        worker_files = {
            "local_worker_client.py": (
                "de14ed0a115266af188065afded49229627c77a4957c012d8097155fbe5feb4c"
            ),
            "local-worker-client_windows_v1.zip": (
                "dbb5204aefbd6b067c5c727704b6090feb946f9ea7950a08989192e9dc8bb181"
            ),
            "local-worker-client_windows_v1_manifest.json": (
                "1a5620f00d199b17e03e5ec365a34a992c1307bdf313df61e9367b5c59cc69fa"
            ),
        }
        restored_worker = target / "preimage/worker_package"
        restored_worker.mkdir(parents=True, exist_ok=True)
        for name, expected in worker_files.items():
            source = worker_preimage / name
            restored = restored_worker / name
            shutil.copy2(source, restored)
            actual = sha256_file(restored)
            checked.append({
                "source": str(source),
                "restored": str(restored.relative_to(target)),
                "sha256": actual,
            })
            if actual != expected:
                errors.append(f"worker_sha_mismatch:{name}")

        try:
            manifest = json.loads(
                (restored_worker / "local-worker-client_windows_v1_manifest.json")
                .read_text(encoding="utf-8")
            )
            if manifest.get("worker_version") != "V1.1.23.40":
                errors.append("worker_manifest_version_mismatch")
            if manifest.get("package_hash") != worker_files[
                "local-worker-client_windows_v1.zip"
            ]:
                errors.append("worker_manifest_package_hash_mismatch")
            if manifest.get("source_hash") != worker_files["local_worker_client.py"]:
                errors.append("worker_manifest_source_hash_mismatch")
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"worker_manifest_json:{exc}")

        try:
            with zipfile.ZipFile(
                restored_worker / "local-worker-client_windows_v1.zip"
            ) as archive:
                bad_member = archive.testzip()
                if bad_member:
                    errors.append(f"worker_zip_crc:{bad_member}")
                source_bytes = archive.read("local_worker_client.py")
                zip_source_sha = hashlib.sha256(source_bytes).hexdigest()
                if zip_source_sha != worker_files["local_worker_client.py"]:
                    errors.append("worker_zip_source_hash_mismatch")
        except (OSError, KeyError, zipfile.BadZipFile) as exc:
            errors.append(f"worker_zip:{exc}")

    report = {
        "schema_version": "codex_open_research_frontier_restore_drill_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "delivery_id": "CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z",
        "mode": "isolated_temp_restore_no_production_write",
        "status": "PASS" if not errors else "FAIL",
        "checked_file_count": len(checked),
        "checked": checked,
        "errors": errors,
        "production_rollback_invoked": False,
        "rollback_script": str(DELIVERY / "rollback_open_research_frontier.sh"),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
