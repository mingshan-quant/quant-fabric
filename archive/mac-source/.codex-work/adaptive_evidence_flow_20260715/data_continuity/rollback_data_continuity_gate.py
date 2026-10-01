#!/usr/bin/env python3
"""Fail-closed rollback for the 2026-07-15 futures data-continuity gate."""

import argparse
import hashlib
import json
import os
import py_compile
import shutil
from pathlib import Path


BACKUP = Path(
    "/opt/quant-fabric/08_backups/"
    "codex_data_continuity_gate_20260715T070700Z"
)
MANIFEST = BACKUP / "manifest.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    checked = []
    for item in manifest.get("changed_files") or []:
        target = Path(item["path"])
        preimage = Path(item["preimage"])
        current_sha = sha256(target)
        preimage_sha = sha256(preimage)
        if preimage_sha != item["pre_sha256"]:
            raise SystemExit(f"PREIMAGE_DRIFT:{preimage}")
        if current_sha != item["post_sha256"] and not args.force:
            raise SystemExit(f"POSTIMAGE_DRIFT:{target}")
        checked.append(str(target))
        if not args.apply:
            continue
        temp = target.with_name(f".{target.name}.data-continuity-rollback.tmp")
        shutil.copy2(preimage, temp)
        os.replace(temp, target)
        if sha256(target) != item["pre_sha256"]:
            raise SystemExit(f"RESTORE_HASH_MISMATCH:{target}")
        py_compile.compile(str(target), doraise=True)
    print(json.dumps({
        "status": "ROLLED_BACK" if args.apply else "ROLLBACK_DRY_RUN_PASS",
        "checked_files": checked,
        "append_only_ledgers_rewritten": False,
        "note": (
            "Rollback restores the three readers/controllers only. Existing correction "
            "records remain append-only audit facts and are superseded by future evidence."
        ),
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
