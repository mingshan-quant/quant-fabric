#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Finalize the compact V2 artifact and append its correction lineage."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path


TASK_ID = "CODEX-CONSOLIDATED-MAINTENANCE-CLEANUP-AND-RUNTIME-PROMPT-V2-20260827"
ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups" / TASK_ID
REPORTS = ROOT / "04_reports"
CONSTITUTION = ROOT / "00_root_seed" / "runtime_constitutions" / "quant_fabric_runtime_constitution_v2_20260827.md"
MANIFEST = CONSTITUTION.with_suffix(".manifest.json")
SOUL = ROOT / "09_configs" / "hermes" / "SOUL.md"
V1 = ROOT / "00_root_seed" / "project_continuity_pack_v1.md"
RETENTION = ROOT / "09_configs" / "hermes" / "scripts" / "maintenance_retention_v2.py"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_json(path: Path, value: dict[str, object], mode: int) -> None:
    temporary = path.with_name(f".{path.name}.{TASK_ID}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(temporary, mode)
    temporary.replace(path)


def main() -> int:
    draft_manifest = BACKUP / "superseded_runtime_constitution_v2_draft1.manifest.json"
    draft_artifact = BACKUP / "superseded_runtime_constitution_v2_draft1.md"
    if not draft_manifest.exists() or not draft_artifact.exists():
        raise SystemExit("missing preserved draft-1 lineage")
    now = dt.datetime.now().astimezone().isoformat()
    manifest: dict[str, object] = {
        "artifact_kind": "RUNTIME_CONSTITUTION",
        "version": "2.0.0",
        "task_id": TASK_ID,
        "generated_at": now,
        "artifact_path": str(CONSTITUTION),
        "artifact_sha256": sha256(CONSTITUTION),
        "artifact_bytes": CONSTITUTION.stat().st_size,
        "loader_path": str(SOUL),
        "loader_sha256": sha256(SOUL),
        "loader_mode": "AUTO_LOAD_REFERENCE__LOAD_ON_DEMAND",
        "parent_runtime_pack": {"path": str(V1), "sha256": sha256(V1), "bytes": V1.stat().st_size},
        "active_root_reference": "V9 / V9-R1-20260824; unchanged",
        "supersede_semantics": "Supersedes V1 only as compact runtime-constitution loader; root, authority, and history remain unchanged.",
        "binding_vs_skill": "Binding rules live in this hash-pinned artifact; Skills provide procedural HOW only.",
        "legacy_full_handoff_prompt": "ACCESS_GAP: no runtime-reachable full historical source was located.",
        "supersedes_candidate": {
            "artifact": str(draft_artifact),
            "artifact_sha256": sha256(draft_artifact),
            "manifest": str(draft_manifest),
            "manifest_sha256": sha256(draft_manifest),
            "reason": "Draft exceeded the runtime-reachable compact V1 size; wording was deduplicated without changing the nine required semantics.",
        },
    }
    atomic_json(MANIFEST, manifest, 0o444)
    correction = {
        "task_id": TASK_ID,
        "event": "APPEND_ONLY_CORRECTION_SUPERSEDE",
        "created_at": now,
        "old_artifact_sha256": manifest["supersedes_candidate"]["artifact_sha256"],
        "new_artifact_sha256": manifest["artifact_sha256"],
        "old_bytes": draft_artifact.stat().st_size,
        "new_bytes": CONSTITUTION.stat().st_size,
        "parent_bytes": V1.stat().st_size,
        "retention_script_sha256": sha256(RETENTION),
        "root_transition": False,
        "trading_or_capital_change": False,
    }
    correction_path = REPORTS / "runtime_constitution_v2_correction_20260827.json"
    atomic_json(correction_path, correction, 0o444)
    print(json.dumps({
        "manifest": str(MANIFEST),
        "manifest_sha256": sha256(MANIFEST),
        "correction": str(correction_path),
        "correction_sha256": sha256(correction_path),
        "artifact_sha256": manifest["artifact_sha256"],
        "artifact_bytes": manifest["artifact_bytes"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
