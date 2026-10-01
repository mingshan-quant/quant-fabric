#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
REPORT = ROOT / "04_reports/codex_strategy_research_frontend_leap_report_20260712.md"
MANIFEST = ROOT / "04_reports/codex_strategy_research_frontend_leap_manifest_20260712.json"
SMOKE = ROOT / "04_reports/codex_strategy_research_frontend_leap_smoke_20260712.json"
PYTHON = "/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11"


def read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def atomic_json(path: Path, value: dict) -> None:
    temp = path.with_name(path.name + f".tmp.{os.getpid()}")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], timeout: int = 180) -> dict:
    completed = subprocess.run(command, text=True, capture_output=True, timeout=timeout, check=False)
    return {
        "returncode": completed.returncode,
        "stdout_tail": (completed.stdout or "")[-2000:],
        "stderr_tail": (completed.stderr or "")[-2000:],
        "passed": completed.returncode == 0,
    }


timestamp = datetime.now(timezone.utc).isoformat()
integrity_run = run([PYTHON, str(ROOT / "10_scripts/jsonl_incremental_integrity_guard.py")])
append_run = run([PYTHON, str(ROOT / "10_scripts/append_only_guard.py"), "check"])
reader_run = run([PYTHON, str(ROOT / "10_scripts/ledger_reader_audit.py")])
integrity = read_json(ROOT / "04_reports/jsonl_incremental_integrity_latest.json")
reader = read_json(ROOT / "04_reports/ledger_reader_audit_latest.json")

post = {
    "timestamp": timestamp,
    "jsonl_integrity_run": integrity_run,
    "append_only_guard_run": append_run,
    "reader_audit_run": {"returncode": reader_run["returncode"], "passed": reader_run["passed"]},
    "jsonl_integrity_status": integrity.get("status"),
    "unquarantined_error_count": integrity.get("unquarantined_error_count"),
    "reader_blocking_count": reader.get("blocking_reader_count"),
    "reader_apply_ready": reader.get("reader_apply_ready"),
}
post["passed"] = all([
    integrity_run["passed"], append_run["passed"], reader_run["passed"],
    integrity.get("status") == "pass",
    integrity.get("unquarantined_error_count") == 0,
    reader.get("blocking_reader_count") == 0,
])

smoke = read_json(SMOKE)
smoke["post_finalize_verification"] = post
smoke["passed"] = bool(smoke.get("passed")) and post["passed"]
atomic_json(SMOKE, smoke)

marker = "## Post-finalize Integrity"
text = REPORT.read_text(encoding="utf-8")
if marker not in text:
    text += (
        f"\n{marker}\n\n"
        f"- Timestamp: `{timestamp}`\n"
        f"- JSONL integrity: `{integrity.get('status')}`; unquarantined errors: `{integrity.get('unquarantined_error_count')}`.\n"
        f"- Append-only guard: `{'PASS' if append_run['passed'] else 'FAIL'}`.\n"
        f"- Reader blockers: `{reader.get('blocking_reader_count')}`; compactor reader-ready: `{reader.get('reader_apply_ready')}`.\n"
    )
    REPORT.write_text(text, encoding="utf-8")

manifest = read_json(MANIFEST)
manifest["post_finalize_verification"] = post
manifest["report_sha256"] = sha256(REPORT)
manifest["smoke_sha256"] = sha256(SMOKE)
atomic_json(MANIFEST, manifest)

print(json.dumps({"status": "PASS" if post["passed"] else "FAIL", "post_finalize": post}, indent=2))
raise SystemExit(0 if post["passed"] else 1)
