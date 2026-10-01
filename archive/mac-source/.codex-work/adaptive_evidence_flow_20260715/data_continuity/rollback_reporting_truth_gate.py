#!/usr/bin/env python3
"""Fail-closed rollback for the 2026-07-15 daily-report truth gate."""

import argparse
import hashlib
import json
import os
import py_compile
import shutil
from pathlib import Path


BACKUP = Path("/opt/quant-fabric/08_backups/codex_reporting_truth_gate_20260715T080000Z")
MANIFEST = BACKUP / "manifest.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    item = json.loads(MANIFEST.read_text(encoding="utf-8"))["changed_files"][0]
    target = Path(item["path"])
    preimage = Path(item["preimage"])
    if sha256(preimage) != item["pre_sha256"]:
        raise SystemExit("PREIMAGE_DRIFT")
    if sha256(target) != item["post_sha256"] and not args.force:
        raise SystemExit("POSTIMAGE_DRIFT")
    if args.apply:
        temp = target.with_name(f".{target.name}.report-truth-rollback.tmp")
        shutil.copy2(preimage, temp)
        os.replace(temp, target)
        py_compile.compile(str(target), doraise=True)
        if sha256(target) != item["pre_sha256"]:
            raise SystemExit("RESTORE_HASH_MISMATCH")
    print(json.dumps({
        "status": "ROLLED_BACK" if args.apply else "ROLLBACK_DRY_RUN_PASS",
        "checked_files": [str(target)],
        "append_only_ledgers_rewritten": False,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
