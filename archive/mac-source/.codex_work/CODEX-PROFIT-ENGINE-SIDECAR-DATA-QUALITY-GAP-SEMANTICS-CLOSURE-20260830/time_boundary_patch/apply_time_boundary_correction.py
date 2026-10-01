#!/usr/bin/env python3
"""Publish the outcome-blind research time-boundary correction atomically.

This helper deliberately refuses to overwrite a changed live baseline.  It is
not a runtime component; it creates the pre-image and delivery records needed
to roll this narrowly scoped correction back.
"""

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
PREIMAGE = DELIVERY / "time_boundary_preimage"
STAGE = Path(__file__).resolve().parent
TASK_ID = "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830"

# These are the verified live identities from the fresh pre-publication read.
TARGETS = {
    "10_scripts/research_opportunity_compiler.py": "9630356e2796a6c25b3b2fabc46c2970271af561c4fc8490a5d56f3d952d9a8a",
    "10_scripts/strategy_research_frontend.py": "8850c0125ccfb85ccf383789160beafc50e6b62fcab2252e43cfe1d58e1fa2f3",
    "10_scripts/strategy_family_candidate_engine.py": "5aa30205c845c7b07792501abfcc5c0d4f0d3d2b0ec26474937f23425330eb94",
    "10_scripts/observer_candidate_bridge.py": "4056c28aa2c1c498902aba2ff459e08aecc238a9ea16968f894fc1e3c5efab9b",
    "10_scripts/safe_task_ingestion.py": "e627facdd0b5b8a737e1a6c5a0abff0ffafc53f263256d0f1a1db98aae21980b",
    "10_scripts/research_data_time_contract.py": None,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def record_path(name: str) -> Path:
    DELIVERY.mkdir(parents=True, exist_ok=True)
    return DELIVERY / name


def object_record(relative: str, expected: str | None) -> dict[str, object]:
    destination = ROOT / relative
    staged = STAGE / Path(relative).name
    exists = destination.exists()
    actual = sha256(destination) if exists else None
    return {
        "path": str(destination),
        "relative_path": relative,
        "role": "runtime_source" if expected is not None else "new_runtime_module",
        "expected_preimage_sha256": expected,
        "actual_preimage_sha256": actual,
        "staged_path": str(staged),
        "staged_sha256": sha256(staged),
        "exists": exists,
    }


def manifest(phase: str) -> dict[str, object]:
    return {
        "task_id": TASK_ID,
        "phase": phase,
        "generated_at_utc": now(),
        "purpose": "Outcome-blind correction of inclusive archive dates versus half-open research windows; no economic-policy change.",
        "targets": [object_record(relative, expected) for relative, expected in TARGETS.items()],
        "rollback": {
            "preimage_directory": str(PREIMAGE),
            "procedure": "Restore every existing target from time_boundary_preimage and remove the new research_data_time_contract.py module, then run the recorded compile and admission smoke tests.",
        },
        "expected_effect": [
            "Historical archive requests stop at the inclusive knowledge-cutoff date.",
            "Sidecar end dates remain explicitly exclusive and unchanged in behavior.",
            "Ambiguous or missing time-boundary contracts fail closed before dispatch.",
        ],
    }


def write_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def verify_baseline(entries: list[dict[str, object]]) -> None:
    failures: list[str] = []
    for entry in entries:
        destination = Path(str(entry["path"]))
        expected = entry["expected_preimage_sha256"]
        exists = destination.exists()
        actual = sha256(destination) if exists else None
        if expected is None:
            if exists:
                failures.append(f"new-module path unexpectedly exists: {destination} ({actual})")
        elif actual != expected:
            failures.append(f"baseline drift: {destination}; expected {expected}, got {actual}")
    if failures:
        raise RuntimeError("publish refused due to live baseline drift:\n" + "\n".join(failures))


def capture_preimage(entries: list[dict[str, object]]) -> None:
    PREIMAGE.mkdir(parents=True, exist_ok=True)
    for entry in entries:
        destination = Path(str(entry["path"]))
        expected = entry["expected_preimage_sha256"]
        if expected is not None:
            backup = PREIMAGE / Path(str(entry["relative_path"])).name
            if not backup.exists():
                shutil.copy2(destination, backup)
            if sha256(backup) != expected:
                raise RuntimeError(f"preimage hash mismatch for {backup}")


def publish(entries: list[dict[str, object]]) -> None:
    for entry in entries:
        destination = Path(str(entry["path"]))
        staged = Path(str(entry["staged_path"]))
        temporary = destination.with_name(destination.name + ".time-boundary-new")
        shutil.copy2(staged, temporary)
        os.replace(temporary, destination)


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    result = manifest("DRY_RUN" if args.dry_run else "PUBLISH")
    entries = result["targets"]
    assert isinstance(entries, list)
    verify_baseline(entries)

    if args.dry_run:
        write_json(record_path("TIME_BOUNDARY_DRY_RUN.json"), result)
        print("time_boundary_publish=dry_run_ready")
        return 0

    capture_preimage(entries)
    write_json(record_path("TIME_BOUNDARY_PREIMAGE_MANIFEST.json"), {**result, "phase": "PREIMAGE"})
    publish(entries)
    post = manifest("PUBLISH")
    post["post_publish_sha256"] = {
        entry["relative_path"]: sha256(Path(str(entry["path"])))
        for entry in post["targets"]
    }
    write_json(record_path("TIME_BOUNDARY_PUBLISH_MANIFEST.json"), post)
    print("time_boundary_publish=applied")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"time_boundary_publish=refused error={error}", file=sys.stderr)
        raise SystemExit(2)
