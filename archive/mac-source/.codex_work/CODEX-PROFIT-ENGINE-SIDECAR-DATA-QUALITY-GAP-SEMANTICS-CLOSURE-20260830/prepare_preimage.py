#!/usr/bin/env python3
"""Capture a minimum rollback set and a persistent change dry run."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path


TARGETS = [
    "10_scripts/deterministic_hypothesis_dsl.py",
    "10_scripts/research_opportunity_compiler.py",
    "10_scripts/strategy_family_candidate_engine.py",
    "10_scripts/observer_candidate_bridge.py",
    "10_scripts/strategy_research_frontend.py",
    "09_configs/schemas/research_mechanism_registry_v1.json",
    "11_packages/local-worker-client_windows_v1/local_worker_client.py",
    "11_packages/local-worker-client_windows_v1_manifest.json",
    "11_packages/local-worker-client_windows_v1.zip",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/opt/quant-fabric")
    parser.add_argument("--delivery", required=True)
    args = parser.parse_args()
    root = Path(args.root)
    delivery = Path(args.delivery)
    preimage = delivery / "preimage"
    records = []
    for relative in TARGETS:
        source = root / relative
        if not source.is_file():
            raise SystemExit(f"preimage_source_missing:{source}")
        target = preimage / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        records.append({
            "path": str(source),
            "relative_path": relative,
            "sha256": sha256(source),
            "size_bytes": source.stat().st_size,
            "preimage_path": str(target),
            "preimage_sha256": sha256(target),
        })
    now = datetime.now(timezone.utc).isoformat()
    write_json(delivery / "DRY_RUN.json", {
        "schema_version": "quant_fabric_change_dry_run_v1",
        "task_id": "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830",
        "created_at": now,
        "scope": "Hub data-quality contract, compiler, worker package, and formal Worker self-update only",
        "targets": records,
        "dependencies_and_consumers": [
            "research_opportunity_compiler -> strategy_research_frontend -> strategy_family_candidate_engine -> observer_candidate_bridge",
            "published worker manifest -> pinned worker_self_update -> local-01 SYSTEM WorkerHost",
            "local-01 result/evidence -> Hub canonical absorption",
        ],
        "expected_result": [
            "old strict contracts retain v1 behavior",
            "new v2 N1 contract excludes only explicitly contaminated consumed buckets",
            "no stale, forward-filled, or future values are materialized",
            "N1 mechanism and sealed OOS identity remain unchanged",
        ],
        "rollback_or_compensation": [
            "restore each preimage path atomically before any new worker self-update is admitted",
            "restore the prior v81 zip and manifest if the v82 publication or admission smoke fails",
            "append correction/supersede receipts; never overwrite historical N1 failure evidence",
        ],
        "planned_actions": [
            "publish a hash-pinned V1.1.23.82 worker package with one new capability",
            "apply versioned sidecar and DSL contract changes on Hub",
            "run builder-side offline and staged-root tests",
            "admit a research-only worker self-update; N1 redispatch remains governed by the normal candidate path",
        ],
        "forbidden_effects": [
            "no root activation", "no capital or credential change", "no trading or economic promotion", "no fabricated market data",
        ],
    })
    write_json(delivery / "PREIMAGE_MANIFEST.json", {
        "schema_version": "quant_fabric_preimage_manifest_v1",
        "task_id": "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830",
        "captured_at": now,
        "records": records,
    })
    print(json.dumps({"delivery": str(delivery), "preimage_records": len(records)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
