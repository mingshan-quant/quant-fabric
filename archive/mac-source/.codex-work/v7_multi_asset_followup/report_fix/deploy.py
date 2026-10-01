#!/usr/bin/env python3
import hashlib
import json
import os
import py_compile
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
SOURCE = Path("/tmp/v7_daily_report_truth_daily_report_v6.py")
TARGET = ROOT / "10_scripts/daily_report_v6.py"
BACKUP = ROOT / "08_backups/v7_daily_report_truth_followup_20260717T161800Z"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    if not SOURCE.is_file() or not TARGET.is_file():
        raise SystemExit("source or production target missing")
    py_compile.compile(str(SOURCE), doraise=True)
    (BACKUP / "preimage").mkdir(parents=True, exist_ok=False)
    before = sha256(TARGET)
    shutil.copy2(TARGET, BACKUP / "preimage" / TARGET.name)
    shutil.copy2(SOURCE, BACKUP / "staging.daily_report_v6.py")
    staged = sha256(SOURCE)
    with tempfile.NamedTemporaryFile(
        dir=TARGET.parent, prefix=".daily_report_v6.", delete=False
    ) as handle:
        temp = Path(handle.name)
        handle.write(SOURCE.read_bytes())
        handle.flush()
        os.fsync(handle.fileno())
    temp.chmod(TARGET.stat().st_mode)
    os.replace(temp, TARGET)
    after = sha256(TARGET)
    if after != staged:
        shutil.copy2(BACKUP / "preimage" / TARGET.name, TARGET)
        raise SystemExit("post-install hash mismatch; preimage restored")
    result = {
        "event": "v7_daily_report_truth_followup_deploy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "target": str(TARGET),
        "before_sha256": before,
        "after_sha256": after,
        "backup_path": str(BACKUP / "preimage" / TARGET.name),
        "status": "applied",
    }
    (BACKUP / "deploy_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
