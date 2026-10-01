#!/usr/bin/env python3
"""Atomically publish the narrow observer-selection anti-starvation fix."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
DELIVERY = ROOT / "04_reports" / "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830"
PREIMAGE = DELIVERY / "observer_selection_preimage"
STAGE = Path(__file__).resolve().parent
LIVE = ROOT / "10_scripts" / "observer_candidate_bridge.py"
EXPECTED = "e5f1a44e71cc159b66b1b32a307002e46ef328a30a746b27d52e1b1febbceb0a"
TASK_ID = "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def timestamp() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def write_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def record(phase: str) -> dict[str, object]:
    staged = STAGE / LIVE.name
    return {
        "task_id": TASK_ID,
        "phase": phase,
        "generated_at_utc": timestamp(),
        "purpose": "A terminal, day-deduplicated generic backfill cannot mask a distinct ready strategy-family card in the same observer cycle.",
        "target": {
            "path": str(LIVE),
            "role": "single_observer_control_path",
            "expected_preimage_sha256": EXPECTED,
            "actual_preimage_sha256": sha256(LIVE) if LIVE.exists() else None,
            "staged_sha256": sha256(staged),
        },
        "rollback": {
            "preimage": str(PREIMAGE / LIVE.name),
            "procedure": "Restore observer_candidate_bridge.py from this preimage, compile it, then run observer_candidate_bridge.py --dry-run.",
        },
        "scope": "selection only; no task is injected by this publisher and no economic gate changes",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    DELIVERY.mkdir(parents=True, exist_ok=True)
    value = record("DRY_RUN" if args.dry_run else "PUBLISH")
    if value["target"]["actual_preimage_sha256"] != EXPECTED:
        raise RuntimeError("live observer baseline drift; publish refused")
    if args.dry_run:
        write_json(DELIVERY / "OBSERVER_SELECTION_DRY_RUN.json", value)
        print("observer_selection_publish=dry_run_ready")
        return 0
    PREIMAGE.mkdir(parents=True, exist_ok=True)
    backup = PREIMAGE / LIVE.name
    if not backup.exists():
        shutil.copy2(LIVE, backup)
    if sha256(backup) != EXPECTED:
        raise RuntimeError("observer preimage hash mismatch")
    write_json(DELIVERY / "OBSERVER_SELECTION_PREIMAGE_MANIFEST.json", {**value, "phase": "PREIMAGE"})
    staged = STAGE / LIVE.name
    temporary = LIVE.with_name(LIVE.name + ".selection-new")
    shutil.copy2(staged, temporary)
    os.replace(temporary, LIVE)
    published = record("PUBLISH")
    published["post_publish_sha256"] = sha256(LIVE)
    write_json(DELIVERY / "OBSERVER_SELECTION_PUBLISH_MANIFEST.json", published)
    print("observer_selection_publish=applied")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"observer_selection_publish=refused error={exc}", file=sys.stderr)
        raise SystemExit(2)
