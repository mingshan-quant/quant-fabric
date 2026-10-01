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
TARGET = ROOT / "10_scripts/daily_report_v6.py"
BACKUP = ROOT / "08_backups/v7_daily_report_truth_followup_20260717T161800Z"
PREIMAGE = BACKUP / "preimage/daily_report_v6.py"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    if not PREIMAGE.is_file():
        raise SystemExit("preimage missing")
    py_compile.compile(str(PREIMAGE), doraise=True)
    with tempfile.NamedTemporaryFile(
        dir=TARGET.parent, prefix=".daily_report_v6.rollback.", delete=False
    ) as handle:
        temp = Path(handle.name)
        handle.write(PREIMAGE.read_bytes())
        handle.flush()
        os.fsync(handle.fileno())
    temp.chmod(TARGET.stat().st_mode)
    os.replace(temp, TARGET)
    result = {
        "event": "v7_daily_report_truth_followup_rollback",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "target": str(TARGET),
        "restored_sha256": sha256(TARGET),
        "status": "rolled_back",
    }
    (BACKUP / "rollback_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
