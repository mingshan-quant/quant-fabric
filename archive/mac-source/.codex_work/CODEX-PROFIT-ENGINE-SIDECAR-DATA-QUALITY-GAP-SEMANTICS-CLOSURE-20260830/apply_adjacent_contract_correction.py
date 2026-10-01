#!/usr/bin/env python3
"""Pre-image and atomically publish the two remaining sidecar-contract fixes."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path


TASK_ID = "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830"
TARGETS = (
    "10_scripts/strategy_research_frontend.py",
    "10_scripts/safe_task_ingestion.py",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def atomic_copy(source: Path, destination: Path) -> None:
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    shutil.copyfile(source, temporary)
    os.chmod(temporary, destination.stat().st_mode & 0o777)
    os.replace(temporary, destination)


def records_for(root: Path, stage: Path) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for relative in TARGETS:
        source = stage / Path(relative).name
        destination = root / relative
        if not source.is_file() or not destination.is_file():
            raise SystemExit(f"adjacent_correction_target_missing:{relative}")
        records.append({
            "relative_path": relative,
            "destination": str(destination),
            "preimage_sha256": sha256(destination),
            "proposed_sha256": sha256(source),
            "preimage_size_bytes": destination.stat().st_size,
            "proposed_size_bytes": source.stat().st_size,
        })
    return records


def prepare(root: Path, stage: Path, delivery: Path) -> None:
    records = records_for(root, stage)
    preimage_root = delivery / "adjacent_contract_preimage"
    for row in records:
        relative = str(row["relative_path"])
        destination = root / relative
        preimage = preimage_root / relative
        preimage.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(destination, preimage)
        row["rollback_path"] = str(preimage)
    write_json(delivery / "ADJACENT_CONTRACT_DRY_RUN.json", {
        "schema_version": "quant_fabric_change_dry_run_v1",
        "task_id": TASK_ID,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "REVIEWED_READY_TO_APPLY",
        "root_cause": {
            "front_end_projection": (
                "The v2 execution contract was materialized, but its "
                "mechanism_grammar_version was not projected into the "
                "top-level contract consumed by the formal task path."
            ),
            "receiving_validator": (
                "The receiver still assumed all sidecar tasks were the "
                "legacy V1.1.23.39 contract, so it correctly rejected the "
                "new explicit V2 contract rather than bypassing validation."
            ),
        },
        "planned_actions": [
            "project mechanism_grammar_version with the existing v2 execution contract",
            "derive exact worker version and capability pins from explicit gap_policy",
        ],
        "expected_effect": (
            "A no-fill v2 sidecar task is admissible only when it carries the "
            "v2 grammar and the V1.1.23.82 capability. Legacy contracts remain "
            "subject to their previous V1.1.23.39 pins."
        ),
        "forbidden_effects": [
            "no root/trading/capital/credential change",
            "no economic promotion",
            "no historical evidence overwrite",
            "no task-ingestion bypass",
            "no worker package modification",
        ],
        "rollback": "restore both listed preimages with --rollback",
        "records": records,
    })
    print(json.dumps({"status": "dry_run_ready", "records": records}, sort_keys=True))


def apply(root: Path, stage: Path, delivery: Path, rollback: bool) -> None:
    dry_run_path = delivery / "ADJACENT_CONTRACT_DRY_RUN.json"
    if not dry_run_path.is_file():
        raise SystemExit("adjacent_contract_dry_run_missing")
    plan = json.loads(dry_run_path.read_text(encoding="utf-8"))
    records = plan.get("records") or []
    if {str(row.get("relative_path")) for row in records} != set(TARGETS):
        raise SystemExit("adjacent_contract_dry_run_targets_invalid")
    mappings: list[tuple[dict[str, object], Path]] = []
    for row in records:
        relative = str(row["relative_path"])
        destination = root / relative
        expected = str(row["preimage_sha256"])
        if sha256(destination) != expected:
            raise SystemExit(f"adjacent_contract_preimage_drift:{relative}")
        source = Path(str(row["rollback_path"])) if rollback else stage / Path(relative).name
        if not source.is_file():
            raise SystemExit(f"adjacent_contract_source_missing:{relative}")
        expected_source = expected if rollback else str(row["proposed_sha256"])
        if sha256(source) != expected_source:
            raise SystemExit(f"adjacent_contract_source_hash_mismatch:{relative}")
        mappings.append((row, source))
    # The receiver is upgraded first: no v2 task can be emitted until the
    # frontend projection is published, and any interrupted transition fails closed.
    mappings.sort(key=lambda item: item[0]["relative_path"] != "10_scripts/safe_task_ingestion.py")
    published: list[dict[str, object]] = []
    try:
        for row, source in mappings:
            destination = root / str(row["relative_path"])
            atomic_copy(source, destination)
            actual = sha256(destination)
            expected = str(row["preimage_sha256"]) if rollback else str(row["proposed_sha256"])
            if actual != expected:
                raise RuntimeError(f"adjacent_contract_post_publish_mismatch:{row['relative_path']}")
            published.append({
                "relative_path": row["relative_path"],
                "published_sha256": actual,
                "rollback": rollback,
            })
    except Exception:
        for row, _ in reversed(mappings[:len(published)]):
            atomic_copy(Path(str(row["rollback_path"])), root / str(row["relative_path"]))
        raise
    write_json(delivery / (
        "ADJACENT_CONTRACT_ROLLBACK_MANIFEST.json" if rollback
        else "ADJACENT_CONTRACT_PUBLISH_MANIFEST.json"
    ), {
        "schema_version": "quant_fabric_atomic_correction_v1",
        "task_id": TASK_ID,
        "published_at": datetime.now(timezone.utc).isoformat(),
        "status": "ROLLED_BACK" if rollback else "PUBLISHED_BUILDER_SIDE_NOT_ACCEPTED",
        "records": published,
        "dry_run": str(dry_run_path),
    })
    print(json.dumps({"status": "rolled_back" if rollback else "published", "records": published}, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/opt/quant-fabric")
    parser.add_argument("--stage", required=True)
    parser.add_argument("--delivery", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    if args.apply and args.rollback:
        raise SystemExit("apply_and_rollback_are_exclusive")
    root, stage, delivery = Path(args.root), Path(args.stage), Path(args.delivery)
    if not args.apply and not args.rollback:
        prepare(root, stage, delivery)
    else:
        apply(root, stage, delivery, args.rollback)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
