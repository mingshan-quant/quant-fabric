#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
ENTRY = ROOT / "06_services/hermes/hermes-agent/hermes"
REPORT = ROOT / "10_scripts/daily_report_v6.py"
STAGED_REPORT = Path("/tmp/daily_report_v6.remote.py")


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if not ENTRY.is_file() or ENTRY.is_symlink():
        raise SystemExit("entrypoint precondition failed")
    if not STAGED_REPORT.is_file():
        raise SystemExit("staged report missing")

    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    backup = ROOT / "08_backups" / ("CODEX-HUB-ENTRYPOINT-" + stamp)
    preimage = backup / "preimage"
    preimage.mkdir(parents=True)

    entry_before = digest(ENTRY)
    report_before = digest(REPORT)
    staged_hash = digest(STAGED_REPORT)
    shutil.copy2(ENTRY, preimage / "hermes.before")
    shutil.copy2(REPORT, preimage / "daily_report_v6.py.before")

    grep_cmd = [
        "grep", "-RIl", "--exclude=*.log", "--exclude=*.jsonl",
        "--exclude-dir=sessions", "--exclude-dir=__pycache__",
        "hermes-agent/hermes", "/etc/systemd/system", "/etc/cron.d",
        "/etc/cron.daily", "/etc/cron.hourly", "/opt/quant-fabric/10_scripts",
        "/opt/quant-fabric/09_configs",
    ]
    refs = subprocess.run(grep_cmd, capture_output=True, text=True, check=False).stdout.splitlines()
    dry_run = {
        "event": "DRY_RUN",
        "generated_at": now.isoformat(),
        "scope": "unique_hermes_entrypoint_and_daily_lease_schema",
        "targets": [str(ENTRY), str(REPORT)],
        "entry_before_sha256": entry_before,
        "report_before_sha256": report_before,
        "staged_report_sha256": staged_hash,
        "active_service_restart": False,
        "active_task_ledger_rewrite": False,
        "evidence_rewrite": False,
        "trade_boundary_changed": False,
        "active_legacy_entry_refs": refs,
        "planned_actions": [
            "replace top-level regular hermes launcher with relative symlink to venv/bin/hermes",
            "atomically install daily_report_v6.py with plural lease proof compatibility",
            "run compile and version smoke",
            "preserve rollback preimage",
        ],
        "abort_conditions": [
            "entrypoint is no longer a regular file",
            "staged report hash changes before apply",
            "service or active task state requires restart",
        ],
    }
    write_json(backup / "DRY_RUN.json", dry_run)

    if digest(STAGED_REPORT) != staged_hash:
        raise SystemExit("staged report drifted")

    ENTRY.unlink()
    ENTRY.symlink_to("venv/bin/hermes")
    staged_target = REPORT.with_name(REPORT.name + ".codex-" + stamp + ".tmp")
    shutil.copy2(STAGED_REPORT, staged_target)
    os.chmod(staged_target, staged_target.stat().st_mode | stat.S_IXUSR)
    os.replace(staged_target, REPORT)

    entry_after = digest(ENTRY.resolve())
    report_after = digest(REPORT)
    rollback = backup / "rollback.sh"
    rollback.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        "ENTRY=/opt/quant-fabric/06_services/hermes/hermes-agent/hermes\n"
        "REPORT=/opt/quant-fabric/10_scripts/daily_report_v6.py\n"
        "BACKUP=" + str(preimage) + "\n"
        "EXPECTED_REPORT=" + report_after + "\n"
        "if [ ! -L \"$ENTRY\" ] || [ \"$(readlink \"$ENTRY\")\" != \"venv/bin/hermes\" ]; then echo rollback_guard_entry_mismatch >&2; exit 2; fi\n"
        "if [ \"$(sha256sum \"$REPORT\" | awk '{print $1}')\" != \"$EXPECTED_REPORT\" ]; then echo rollback_guard_report_changed >&2; exit 3; fi\n"
        "rm \"$ENTRY\"\n"
        "cp \"$BACKUP/hermes.before\" \"$ENTRY\"\n"
        "cp \"$BACKUP/daily_report_v6.py.before\" \"$REPORT\"\n"
        "chmod 755 \"$ENTRY\" \"$REPORT\"\n"
        "echo rollback_ok\n",
        encoding="utf-8",
    )
    os.chmod(rollback, 0o755)
    manifest = {
        "event": "hub_unique_entrypoint_delivery",
        "generated_at": now.isoformat(),
        "backup_dir": str(backup),
        "files": [
            {
                "path": str(ENTRY),
                "before_sha256": entry_before,
                "after_sha256": entry_after,
                "mode": "relative_symlink_to_current_venv",
            },
            {
                "path": str(REPORT),
                "before_sha256": report_before,
                "after_sha256": report_after,
                "mode": "atomic_replace",
            },
        ],
        "active_services_restarted": [],
        "trade_boundary": {
            "real_trading_changed": False,
            "forward_dry_run_changed": False,
            "live_small_changed": False,
            "funds_or_api_keys_changed": False,
        },
        "rollback": str(rollback),
        "dry_run": str(backup / "DRY_RUN.json"),
    }
    write_json(backup / "manifest.json", manifest)
    checksum_files = [backup / "DRY_RUN.json", preimage / "hermes.before", preimage / "daily_report_v6.py.before", rollback, backup / "manifest.json"]
    checksums = [digest(path) + "  " + str(path.relative_to(backup)) for path in checksum_files]
    (backup / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="utf-8")
    print(json.dumps({"backup": str(backup), "entry_before": entry_before, "entry_after": entry_after, "report_before": report_before, "report_after": report_after, "rollback": str(rollback), "active_legacy_entry_refs": refs}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
