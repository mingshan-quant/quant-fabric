#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
DELIVERY_ID = "CODEX-SYSTEM-BASELINE-20260801T170712Z"
DELIVERY = ROOT / "04_reports" / DELIVERY_ID
BACKUP = ROOT / "08_backups" / DELIVERY_ID
OUTPUT = DELIVERY / "source_manifest.json"
CHECKSUMS = DELIVERY / "SHA256SUMS"
MUTABLE_RUNTIME_FILES = {"final_smoke_runtime.log"}

ACTIVE = [
    ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt",
    ROOT / "06_services/cloud-hub-api/main.py",
    ROOT / "10_scripts/worker_dispatch_gate.py",
    ROOT / "10_scripts/self_operating_daemon.py",
    ROOT / "10_scripts/observer_candidate_bridge.py",
    ROOT / "10_scripts/safe_task_ingestion.py",
    ROOT / "10_scripts/worker_identity_selfupdate_immunity.py",
    ROOT / "10_scripts/v7_market_opportunity_engine.py",
    ROOT / "10_scripts/research_opportunity_compiler.py",
    ROOT / "10_scripts/worker_security_cutover.py",
    ROOT / "10_scripts/autonomy_sleep_wake.py",
    ROOT / "10_scripts/worker_sleep_sentinel.sh",
    ROOT / "09_configs/hermes/scripts/worker_sleep_sentinel.sh",
    ROOT / "10_scripts/hub_cognitive_observer.py",
    ROOT / "10_scripts/daily_report_v6.py",
    ROOT / "10_scripts/schemas/worker_supervisor_recovery_canary_v1.schema.json",
    ROOT / "09_configs/hermes/scripts/credential_delivery.sh",
    ROOT / "09_configs/hermes/scripts/l01_delivery_prep.sh",
    ROOT / "09_configs/hermes/scripts/local02_final_payload.sh",
    ROOT / "04_reports/current_software_baseline.json",
    ROOT / "14_ledgers/autonomy_sleep_wake_state.json",
]

ROLLBACK = [
    BACKUP / "rollback_system_baseline_20260801.sh",
    BACKUP / "rollback_control_plane_identity_cutover.sh",
    BACKUP / "rollback_sleep_wake_owner_convergence.sh",
    BACKUP / "rollback_failure_pattern_transition_dedup.sh",
    BACKUP / "rollback_legacy_shared_credential_path_retirement.sh",
    BACKUP / "preimage/preimage_metadata.json",
]


def sha256(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def describe(path: Path) -> dict:
    stat = path.stat()
    return {
        "path": str(path),
        "size_bytes": stat.st_size,
        "inode": stat.st_ino,
        "sha256": sha256(path),
    }


def main() -> int:
    missing = [str(path) for path in ACTIVE + ROLLBACK if not path.exists()]
    if missing:
        raise SystemExit("missing manifest inputs: " + ", ".join(missing))
    delivery_files = []
    for path in sorted(DELIVERY.rglob("*")):
        if not path.is_file() or path.name in {
            "source_manifest.json",
            "SHA256SUMS",
            *MUTABLE_RUNTIME_FILES,
        }:
            continue
        delivery_files.append(describe(path))
    metadata = json.loads((BACKUP / "preimage/preimage_metadata.json").read_text(encoding="utf-8"))
    manifest = {
        "schema_version": "codex_system_baseline_source_manifest_v1",
        "event": "source_manifest",
        "delivery_id": DELIVERY_ID,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "PASS_WITH_EXTERNAL_BLOCKER",
        "canonical_acceptance": "PENDING_HUB_CANONICAL_REVIEW",
        "active_files": [describe(path) for path in ACTIVE],
        "delivery_files": delivery_files,
        "rollback_files": [describe(path) for path in ROLLBACK],
        "sqlite_preimage": metadata["files"]["state.db.before"],
        "runtime_links": {
            "hermes": os.path.realpath(ROOT / "06_services/hermes/hermes-agent"),
            "freqtrade_repo": os.path.realpath(ROOT / "06_services/freqtrade/freqtrade"),
            "freqtrade_venv": os.path.realpath(ROOT / "06_services/freqtrade/venv"),
        },
        "official_sources": {
            "hermes": {
                "release": "https://github.com/NousResearch/hermes-agent/releases/tag/v2026.7.30",
                "tag": "v2026.7.30",
                "commit": "cc4cab2f592e60a197e796506de9168f74baf3ea",
            },
            "freqtrade": {
                "release": "https://github.com/freqtrade/freqtrade/releases/tag/2026.7",
                "tag": "2026.7",
                "commit": "52bc96f4480b1a0da6a9b455bd00b17fbb6786a5",
            },
        },
        "external_blocker": "local-02 administrator recovery required; no duplicate update or research task emitted",
        "trading_gates_changed": False,
    }
    temporary = OUTPUT.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, OUTPUT)
    checksum_lines = []
    for path in sorted(DELIVERY.rglob("*")):
        if not path.is_file() or path == CHECKSUMS or path.name in MUTABLE_RUNTIME_FILES:
            continue
        checksum_lines.append(f"{sha256(path)}  {path.relative_to(DELIVERY)}")
    checksum_temp = CHECKSUMS.with_suffix(".tmp")
    checksum_temp.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    os.replace(checksum_temp, CHECKSUMS)
    print(json.dumps({
        "status": "PASS",
        "path": str(OUTPUT),
        "active_files": len(manifest["active_files"]),
        "delivery_files": len(manifest["delivery_files"]),
        "rollback_files": len(manifest["rollback_files"]),
        "sha256": sha256(OUTPUT),
        "sha256sums": str(CHECKSUMS),
        "sha256sums_sha256": sha256(CHECKSUMS),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
