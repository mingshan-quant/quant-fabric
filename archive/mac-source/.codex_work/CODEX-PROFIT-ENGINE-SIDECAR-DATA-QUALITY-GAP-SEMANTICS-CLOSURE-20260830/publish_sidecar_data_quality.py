#!/usr/bin/env python3
"""Atomically publish the bounded Hub and Worker release after preimage checks."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path


TASK_ID = "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830"
HUB_FILES = (
    "10_scripts/deterministic_hypothesis_dsl.py",
    "10_scripts/research_opportunity_compiler.py",
    "10_scripts/strategy_family_candidate_engine.py",
    "10_scripts/observer_candidate_bridge.py",
    "10_scripts/strategy_research_frontend.py",
    "09_configs/schemas/research_mechanism_registry_v1.json",
)
WORKER_FILES = (
    "11_packages/local-worker-client_windows_v1/local_worker_client.py",
    "11_packages/local-worker-client_windows_v1_manifest.json",
    "11_packages/local-worker-client_windows_v1.zip",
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
    mode = destination.stat().st_mode & 0o777 if destination.exists() else 0o644
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    shutil.copyfile(source, temporary)
    os.chmod(temporary, mode)
    os.replace(temporary, destination)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/opt/quant-fabric")
    parser.add_argument("--stage", required=True)
    parser.add_argument("--delivery", required=True)
    args = parser.parse_args()
    root = Path(args.root)
    stage = Path(args.stage)
    delivery = Path(args.delivery)
    preimage = json.loads((delivery / "PREIMAGE_MANIFEST.json").read_text(encoding="utf-8"))
    expected = {
        str(row["relative_path"]): str(row["sha256"])
        for row in preimage.get("records") or []
    }
    mappings: list[tuple[str, Path]] = []
    for relative in HUB_FILES:
        mappings.append((relative, stage / Path(relative).name))
    publication = delivery / "staged_publication"
    mappings.extend((
        (WORKER_FILES[0], publication / "local-worker-client_windows_v1" / "local_worker_client.py"),
        (WORKER_FILES[1], publication / "local-worker-client_windows_v1_manifest.json"),
        (WORKER_FILES[2], publication / "local-worker-client_windows_v1.zip"),
    ))
    for relative, source in mappings:
        destination = root / relative
        if not source.is_file():
            raise SystemExit(f"publish_source_missing:{source}")
        if not destination.is_file():
            raise SystemExit(f"publish_destination_missing:{destination}")
        actual = sha256(destination)
        if actual != expected.get(relative):
            raise SystemExit(
                f"preimage_drift_refusing_overwrite:{relative}:{actual}:{expected.get(relative)}"
            )
    records = []
    # Publish source code first.  The public manifest is the final visibility switch.
    ordered = [item for item in mappings if item[0] != WORKER_FILES[1]]
    ordered.extend(item for item in mappings if item[0] == WORKER_FILES[1])
    for relative, source in ordered:
        destination = root / relative
        before = sha256(destination)
        atomic_copy(source, destination)
        after = sha256(destination)
        source_hash = sha256(source)
        if after != source_hash:
            raise SystemExit(f"post_publish_hash_mismatch:{relative}")
        records.append({
            "relative_path": relative,
            "destination": str(destination),
            "preimage_sha256": before,
            "published_sha256": after,
            "size_bytes": destination.stat().st_size,
        })
    worker_manifest = json.loads(
        (root / "11_packages/local-worker-client_windows_v1_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    worker_build = json.loads(
        (delivery / "staged_publication" / "worker_publication_build.json").read_text(
            encoding="utf-8"
        )
    )
    now = datetime.now(timezone.utc).isoformat()
    write_json(delivery / "PUBLISH_MANIFEST.json", {
        "schema_version": "quant_fabric_atomic_publication_v1",
        "task_id": TASK_ID,
        "published_at": now,
        "status": "PUBLISHED_BUILDER_SIDE_NOT_ACCEPTED",
        "worker_release": {
            "worker_version": worker_build.get("worker_version"),
            "package_hash": worker_build.get("package_hash"),
            "source_hash": worker_build.get("source_hash"),
            "manifest_identity_hash": worker_build.get("manifest_identity_hash"),
            "capability": "futures_microstructure_sidecar_gap_exclusion_v1123_82",
        },
        "records": records,
        "rollback": {
            "preimage_manifest": str(delivery / "PREIMAGE_MANIFEST.json"),
            "preimage_root": str(delivery / "preimage"),
            "rule": "Restore only with a controlled reverse publication and, after worker uptake, a formal pinned worker self-update to the preimage release.",
        },
        "authority_boundary": {
            "builder_final_acceptance": "forbidden",
            "economic_promotion": "forbidden",
            "trading_capital_credential_root_change": "forbidden",
        },
    })
    print(json.dumps({
        "published_records": len(records),
        "worker_version": worker_manifest.get("worker_version"),
        "package_hash": worker_manifest.get("package_hash"),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
