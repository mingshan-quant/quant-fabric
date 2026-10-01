#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
TARGET = ROOT / "10_scripts/self_operating_daemon.py"
STAGED = Path("/tmp/self_operating_daemon.remote.py")


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def emit(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if not TARGET.is_file() or TARGET.is_symlink() or not STAGED.is_file():
        raise SystemExit("daemon delivery precondition failed")
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    backup = ROOT / "08_backups" / ("CODEX-DAEMON-RETIRED-FAILURE-FILTER-" + stamp)
    pre = backup / "preimage"
    pre.mkdir(parents=True)
    before = digest(TARGET)
    staged = digest(STAGED)
    shutil.copy2(TARGET, pre / "self_operating_daemon.py.before")
    emit(backup / "DRY_RUN.json", {
        "event": "DRY_RUN",
        "generated_at": now.isoformat(),
        "target": str(TARGET),
        "before_sha256": before,
        "staged_sha256": staged,
        "change": "ignore fast_fail_precheck rows that mention retired topology nodes in current capability-gap scan",
        "append_only_ledger_rewrite": False,
        "trade_boundary_changed": False,
        "rollback": str(backup / "rollback.sh"),
    })
    if digest(STAGED) != staged:
        raise SystemExit("daemon staged file drifted")
    tmp = TARGET.with_name(TARGET.name + ".codex-" + stamp + ".tmp")
    shutil.copy2(STAGED, tmp)
    os.chmod(tmp, tmp.stat().st_mode | stat.S_IXUSR)
    os.replace(tmp, TARGET)
    after = digest(TARGET)
    rollback = backup / "rollback.sh"
    rollback.write_text(
        "#!/bin/sh\nset -eu\n"
        "TARGET=/opt/quant-fabric/10_scripts/self_operating_daemon.py\n"
        "BACKUP=" + str(pre) + "\nEXPECTED=" + after + "\n"
        "if [ \"$(sha256sum \"$TARGET\" | awk '{print $1}')\" != \"$EXPECTED\" ]; then echo rollback_guard_target_changed >&2; exit 2; fi\n"
        "cp \"$BACKUP/self_operating_daemon.py.before\" \"$TARGET\"\nchmod 755 \"$TARGET\"\necho rollback_ok\n",
        encoding="utf-8",
    )
    os.chmod(rollback, 0o755)
    emit(backup / "manifest.json", {
        "event": "daemon_retired_failure_filter_delivery",
        "generated_at": now.isoformat(),
        "target": str(TARGET),
        "before_sha256": before,
        "after_sha256": after,
        "backup_dir": str(backup),
        "dry_run": str(backup / "DRY_RUN.json"),
        "rollback": str(rollback),
        "append_only_ledger_rewrite": False,
        "trade_boundary_changed": False,
    })
    files = [backup / "DRY_RUN.json", pre / "self_operating_daemon.py.before", rollback, backup / "manifest.json"]
    (backup / "SHA256SUMS").write_text("\n".join(digest(p) + "  " + str(p.relative_to(backup)) for p in files) + "\n", encoding="utf-8")
    print(json.dumps({"backup": str(backup), "before": before, "after": after, "rollback": str(rollback)}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
