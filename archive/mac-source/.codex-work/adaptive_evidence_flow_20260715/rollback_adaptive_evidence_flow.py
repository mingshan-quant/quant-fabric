#!/usr/bin/env python3
"""Fail-closed rollback for the 2026-07-15 adaptive evidence-flow patch."""

import argparse
import hashlib
import json
import os
import py_compile
import shutil
from pathlib import Path


BACKUP = Path(
    "/opt/quant-fabric/08_backups/"
    "codex_adaptive_evidence_flow_20260715T060500Z"
)
MANIFEST = BACKUP / "manifest.json"


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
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
        tmp = target.with_name(target.name + ".rollback.tmp")
        shutil.copy2(preimage, tmp)
        os.replace(tmp, target)
        if sha256(target) != item["pre_sha256"]:
            raise SystemExit(f"RESTORE_HASH_MISMATCH:{target}")
        if target.suffix == ".py":
            py_compile.compile(str(target), doraise=True)
    print(json.dumps({
        "status": "ROLLED_BACK" if args.apply else "ROLLBACK_DRY_RUN_PASS",
        "checked_files": checked,
        "append_only_ledgers_rewritten": False,
        "note": (
            "Generated candidates/results/evidence remain append-only audit facts; "
            "rollback restores code and the non-canonical compatibility pointer only."
        ),
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
