#!/usr/bin/env python3
"""Verify the orchestration rollback set without changing production files."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
SCRIPT_DIR = ROOT / "10_scripts"
REPORT_DIR = ROOT / "04_reports" / "CODEX-PROFIT-EVIDENCE-ORCHESTRATION-STATE-MACHINE-ROOT-CLOSURE-20260901"
PREIMAGE_DIR = REPORT_DIR / "preimage"
PYTHON = ROOT / "06_services" / "cloud-hub-api" / "venv" / "bin" / "python"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def main() -> int:
    targets = ("observer_candidate_bridge.py", "autonomy_sleep_wake.py")
    active_before = {name: sha256(SCRIPT_DIR / name) for name in targets}
    expected_preimage = {name: sha256(PREIMAGE_DIR / name) for name in targets}
    with tempfile.TemporaryDirectory(prefix="qf-orchestration-rollback-") as directory:
        stage = Path(directory) / "10_scripts"
        stage.mkdir(parents=True)
        for name in targets:
            shutil.copy2(PREIMAGE_DIR / name, stage / name)
        compile_result = subprocess.run(
            [str(PYTHON), "-m", "py_compile", *(str(stage / name) for name in targets)],
            text=True,
            capture_output=True,
            check=False,
        )
        restored = {name: sha256(stage / name) for name in targets}
        active_after = {name: sha256(SCRIPT_DIR / name) for name in targets}
        result = {
            "event": "orchestration_rollback_staging_drill",
            "status": "PASS" if compile_result.returncode == 0 and restored == expected_preimage and active_before == active_after else "FAIL",
            "production_files_changed": active_before != active_after,
            "preimage_files": expected_preimage,
            "restored_staging_files": restored,
            "active_files_before": active_before,
            "active_files_after": active_after,
            "compile_returncode": compile_result.returncode,
            "compile_stderr_tail": (compile_result.stderr or "")[-1000:],
            "production_state_restored": False,
            "method": "isolated staging restore; no active-file switch",
        }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    write_json(REPORT_DIR / "rollback_drill.json", result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
