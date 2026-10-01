#!/usr/bin/env python3
"""Apply one pre-imaged correction for a detected contract projection omission."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path


TASK_ID = "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830"
RELATIVE = "10_scripts/strategy_research_frontend.py"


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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/opt/quant-fabric")
    parser.add_argument("--stage", required=True)
    parser.add_argument("--delivery", required=True)
    args = parser.parse_args()
    root = Path(args.root)
    stage = Path(args.stage) / "strategy_research_frontend.py"
    delivery = Path(args.delivery)
    destination = root / RELATIVE
    if not stage.is_file() or not destination.is_file():
        raise SystemExit("correction_source_or_destination_missing")
    prior_publish = json.loads((delivery / "PUBLISH_MANIFEST.json").read_text(encoding="utf-8"))
    expected = next(
        (row.get("published_sha256") for row in prior_publish.get("records") or []
        if row.get("relative_path") == RELATIVE),
        "",
    )
    before = sha256(destination)
    if not expected or before != expected:
        raise SystemExit("correction_preimage_drift_refusing_overwrite")
    after = sha256(stage)
    now = datetime.now(timezone.utc).isoformat()
    preimage = delivery / "correction_preimage" / RELATIVE
    preimage.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(destination, preimage)
    write_json(delivery / "CORRECTION_DRY_RUN.json", {
        "schema_version": "quant_fabric_change_dry_run_v1",
        "task_id": TASK_ID,
        "created_at": now,
        "reason": "The first v2 publication did not project execution_contract_sha256 into the top-level candidate contract. Receiving-side validation correctly fail-closed.",
        "target": RELATIVE,
        "preimage_sha256": before,
        "proposed_sha256": after,
        "expected_effect": "Projection repair preserves execution_contract_revision=2, its v2 outcome-blind reason, and original supersedes lineage while binding the top-level execution contract hash.",
        "forbidden_effects": [
            "no worker package replacement", "no root/trading/capital/credential change",
            "no economic promotion", "no historical overwrite",
        ],
        "rollback": str(preimage),
    })
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    shutil.copyfile(stage, temporary)
    os.chmod(temporary, destination.stat().st_mode & 0o777)
    os.replace(temporary, destination)
    published = sha256(destination)
    if published != after:
        raise SystemExit("correction_post_publish_hash_mismatch")
    write_json(delivery / "CORRECTION_PUBLISH_MANIFEST.json", {
        "schema_version": "quant_fabric_atomic_correction_v1",
        "task_id": TASK_ID,
        "published_at": now,
        "status": "PUBLISHED_BUILDER_SIDE_NOT_ACCEPTED",
        "relative_path": RELATIVE,
        "preimage_sha256": before,
        "published_sha256": published,
        "preimage_path": str(preimage),
        "correction": "top_level_execution_contract_hash_projection_and_reconciliation",
    })
    print(json.dumps({"preimage_sha256": before, "published_sha256": published}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
