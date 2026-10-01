#!/usr/bin/env python3
"""Read-only, secret-safe P0/P1/P2 snapshot for cloud-hub-01."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
PY311 = ROOT / "06_services/cloud-hub-api/venv/bin/python"
SENSITIVE = re.compile(r"(?:secret|password|passwd|api[_-]?key|private[_-]?key|access[_-]?key|token$)", re.I)


def run(argv: list[str], timeout: int = 15) -> dict[str, Any]:
    try:
        proc = subprocess.run(argv, text=True, capture_output=True, timeout=timeout, check=False)
        return {
            "returncode": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
        }
    except Exception as exc:  # snapshot must remain partial rather than aborting
        return {"returncode": None, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"}


def sha256(path: Path) -> str | None:
    if not path.is_file() or path.stat().st_size > 64 * 1024 * 1024:
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_fact(path: Path) -> dict[str, Any]:
    fact: dict[str, Any] = {"path": str(path), "exists": path.exists() or path.is_symlink()}
    if not fact["exists"]:
        return fact
    meta = path.lstat()
    fact.update(
        {
            "type": (
                "symlink" if stat.S_ISLNK(meta.st_mode) else "file" if stat.S_ISREG(meta.st_mode) else "directory"
            ),
            "mode": oct(stat.S_IMODE(meta.st_mode)),
            "uid": meta.st_uid,
            "gid": meta.st_gid,
            "size": meta.st_size,
            "mtime": dt.datetime.fromtimestamp(meta.st_mtime, dt.timezone.utc).isoformat(),
        }
    )
    if path.is_symlink():
        fact["symlink_target"] = os.readlink(path)
        fact["resolved"] = str(path.resolve(strict=False))
    if path.is_file():
        fact["sha256"] = sha256(path)
    return fact


def redact(value: Any, parent_key: str = "") -> Any:
    if isinstance(value, dict):
        clean: dict[str, Any] = {}
        for key, item in value.items():
            if SENSITIVE.search(str(key)) and "fingerprint" not in str(key).lower():
                clean[str(key)] = "[REDACTED_SET]" if item not in (None, "", [], {}) else "[MISSING]"
            else:
                clean[str(key)] = redact(item, str(key))
        return clean
    if isinstance(value, list):
        return [redact(item, parent_key) for item in value]
    return value


def safe_json(path: Path) -> dict[str, Any]:
    fact = file_fact(path)
    if not path.is_file():
        return fact
    try:
        fact["content"] = redact(json.loads(path.read_text(encoding="utf-8")))
    except Exception as exc:
        fact["parse_error"] = f"{type(exc).__name__}: {exc}"
    return fact


def jsonl_fact(path: Path) -> dict[str, Any]:
    fact = file_fact(path)
    if not path.is_file():
        return fact
    lines = 0
    valid = 0
    invalid = 0
    last: Any = None
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            if not raw.strip():
                continue
            lines += 1
            try:
                last = redact(json.loads(raw))
                valid += 1
            except Exception:
                invalid += 1
    fact.update({"nonblank_lines": lines, "valid_json": valid, "invalid_json": invalid, "last_record": last})
    return fact


def directory_entries(path: Path, limit: int = 300) -> list[dict[str, Any]]:
    if not path.is_dir():
        return []
    entries = sorted(path.iterdir(), key=lambda p: p.name)
    return [file_fact(item) for item in entries[:limit]]


def top_level_bytes() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not ROOT.is_dir():
        return rows
    for item in sorted(ROOT.iterdir(), key=lambda p: p.name):
        usage = run(["du", "-sx", "--block-size=1", str(item)], timeout=120)
        size = None
        if usage["returncode"] == 0 and usage["stdout"]:
            try:
                size = int(usage["stdout"].split()[0])
            except Exception:
                pass
        rows.append({"path": str(item), "bytes": size})
    return rows


def relevant_processes() -> list[str]:
    result = run(["ps", "-eo", "pid,ppid,user,lstart,etimes,stat,args", "--sort=pid"])
    needles = ("quant-fabric", "hermes", "freqtrade", "cloud-hub", "uvicorn", "gunicorn")
    return [line for line in result["stdout"].splitlines() if any(word in line.lower() for word in needles)]


def relevant_units(kind: str) -> list[str]:
    result = run(["systemctl", "list-units", "--all", f"--type={kind}", "--no-legend", "--no-pager"])
    needles = ("quant", "hermes", "freqtrade", "cloud-hub")
    return [line for line in result["stdout"].splitlines() if any(word in line.lower() for word in needles)]


def sanitize_crontab(text: str) -> list[str]:
    rows: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if re.search(r"(?:TOKEN|SECRET|PASSWORD|API_KEY|ACCESS_KEY)=", line, re.I):
            rows.append("[REDACTED_SENSITIVE_CRON_ENV]")
        else:
            rows.append(raw)
    return rows


def main() -> None:
    important_json = [
        ROOT / "00_root_seed/current_root_package.json",
        ROOT / "14_ledgers/latest_node_state.json",
        ROOT / "14_ledgers/autonomy_sleep_wake_state.json",
        ROOT / "14_ledgers/bnb_factory_state.json",
        ROOT / "14_ledgers/multi_asset_factory_state_v7.json",
        ROOT / "14_ledgers/level_gate_v2.json",
        ROOT / "14_ledgers/codex_root_global_leap_delivery_state.json",
    ]
    root_files = [
        ROOT / "00_root_seed/current_root_package.txt",
        ROOT / "00_root_seed/current_root_package.json",
        ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt",
    ]
    ledger_dir = ROOT / "14_ledgers"
    jsonl_files = sorted(ledger_dir.glob("*.jsonl")) if ledger_dir.is_dir() else []
    crontab = run(["crontab", "-l"])
    df = shutil.disk_usage(ROOT)
    meminfo: dict[str, int] = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        match = re.search(r"\d+", value)
        if match:
            meminfo[key] = int(match.group()) * 1024

    snapshot = {
        "schema": "quant_fabric_v8_readonly_snapshot_v1",
        "captured_at": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(),
        "host": {
            "hostname": platform.node(),
            "platform": platform.platform(),
            "python": platform.python_version(),
            "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
            "uptime_seconds": float(Path("/proc/uptime").read_text().split()[0]),
        },
        "resources": {
            "disk_total": df.total,
            "disk_used": df.used,
            "disk_free": df.free,
            "loadavg": os.getloadavg(),
            "mem_total": meminfo.get("MemTotal"),
            "mem_available": meminfo.get("MemAvailable"),
            "swap_total": meminfo.get("SwapTotal"),
            "swap_free": meminfo.get("SwapFree"),
            "top_level_bytes": top_level_bytes(),
        },
        "root": {"files": [file_fact(path) for path in root_files], "entries": directory_entries(ROOT / "00_root_seed")},
        "canonical_json": [safe_json(path) for path in important_json],
        "ledger_jsonl": [jsonl_fact(path) for path in jsonl_files],
        "packages": directory_entries(ROOT / "11_packages"),
        "scripts": directory_entries(ROOT / "10_scripts"),
        "reports_tail": sorted(
            [file_fact(path) for path in (ROOT / "04_reports").iterdir()] if (ROOT / "04_reports").is_dir() else [],
            key=lambda item: item.get("mtime", ""),
            reverse=True,
        )[:120],
        "runtime": {
            "processes": relevant_processes(),
            "services": relevant_units("service"),
            "timers": relevant_units("timer"),
            "listeners": run(["ss", "-lntup"]),
            "root_crontab": sanitize_crontab(crontab["stdout"]),
            "cron_d": directory_entries(Path("/etc/cron.d")),
            "failed_units": run(["systemctl", "--failed", "--no-pager"]),
        },
        "versions": {
            "hub_python": run([str(PY311), "--version"]),
            "hermes": run([str(ROOT / "06_services/hermes/hermes-agent/venv/bin/hermes"), "--version"]),
            "hermes_git": run(["git", "-C", str(ROOT / "06_services/hermes/hermes-agent"), "status", "--short", "--branch"]),
            "hermes_commit": run(["git", "-C", str(ROOT / "06_services/hermes/hermes-agent"), "rev-parse", "HEAD"]),
            "freqtrade_current": file_fact(ROOT / "06_services/freqtrade/current"),
            "freqtrade": run([str(ROOT / "06_services/freqtrade/current/bin/freqtrade"), "--version"]),
        },
    }
    print(json.dumps(snapshot, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
