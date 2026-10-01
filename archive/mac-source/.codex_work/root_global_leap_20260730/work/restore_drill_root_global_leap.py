#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
from __future__ import annotations

import hashlib
import json
import os
import py_compile
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


PREIMAGE = Path("/opt/quant-fabric/08_backups/CODEX-ROOT-GLOBAL-LEAP-20260729T182011Z")
REPORT = PREIMAGE / "restore_drill.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main() -> int:
    checksum = subprocess.run(
        ["sha256sum", "-c", "SHA256SUMS.before"],
        cwd=PREIMAGE,
        text=True,
        capture_output=True,
    )
    rollback = PREIMAGE / "rollback_root_global_leap.sh"
    syntax = subprocess.run(
        ["bash", "-n", str(rollback)], text=True, capture_output=True
    )
    python_files = sorted(PREIMAGE.glob("opt/quant-fabric/**/*.py"))
    compile_failures: list[dict[str, str]] = []
    with tempfile.TemporaryDirectory(prefix="qf-root-leap-restore-") as directory:
        target = Path(directory)
        for path in python_files:
            try:
                py_compile.compile(str(path), cfile=str(target / (path.name + ".pyc")), doraise=True)
            except py_compile.PyCompileError as exc:
                compile_failures.append({"path": str(path), "error": str(exc)})
        package = PREIMAGE / "opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip"
        with zipfile.ZipFile(package) as archive:
            bad_member = archive.testzip()
            archive.extractall(target / "worker")
            members = sorted(name for name in archive.namelist() if not name.endswith("/"))
        restored_worker = target / "worker/local_worker_client.py"
        expected_worker = PREIMAGE / "opt/quant-fabric/11_packages/local-worker-client_windows_v1/local_worker_client.py"
        package_source_match = restored_worker.is_file() and sha256(restored_worker) == sha256(expected_worker)

    status = "PASS" if (
        checksum.returncode == 0
        and syntax.returncode == 0
        and not compile_failures
        and bad_member is None
        and package_source_match
    ) else "FAIL"
    payload = {
        "schema_version": "codex_root_global_leap_restore_drill_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "preimage_path": str(PREIMAGE),
        "preimage_checksum_count": len((PREIMAGE / "SHA256SUMS.before").read_text().splitlines()),
        "preimage_checksum_pass": checksum.returncode == 0,
        "rollback_shell_syntax_pass": syntax.returncode == 0,
        "python_preimage_compile_count": len(python_files),
        "python_preimage_compile_failures": compile_failures,
        "worker_package_zip_integrity_pass": bad_member is None,
        "worker_package_entry_count": len(members),
        "worker_package_source_matches_preimage": package_source_match,
        "append_only_ledgers_restored": False,
        "append_only_policy": "preserve history; rollback only executable control plane",
        "production_mutated": False,
    }
    atomic_json(REPORT, payload)
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
