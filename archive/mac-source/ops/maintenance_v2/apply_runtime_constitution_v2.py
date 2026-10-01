#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Atomically install the V2 runtime-constitution loader and one retention job."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
from pathlib import Path


TASK_ID = "CODEX-CONSOLIDATED-MAINTENANCE-CLEANUP-AND-RUNTIME-PROMPT-V2-20260827"
ROOT = Path("/opt/quant-fabric")
CONFIG = ROOT / "09_configs" / "hermes"
BACKUP = ROOT / "08_backups" / TASK_ID
PREIMAGE = BACKUP / "preimage"
SOUL = CONFIG / "SOUL.md"
PENDING_SOUL = CONFIG / "SOUL.v2.pending.md"
JOBS = CONFIG / "cron" / "jobs.json"
CONSTITUTION = ROOT / "00_root_seed" / "runtime_constitutions" / "quant_fabric_runtime_constitution_v2_20260827.md"
MANIFEST = CONSTITUTION.with_suffix(".manifest.json")
POST_STATE = BACKUP / "post_apply_state.json"
RETENTION_SCRIPT = CONFIG / "scripts" / "maintenance_retention_v2.py"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_write(path: Path, text: str, mode: int = 0o644) -> None:
    temporary = path.with_name(f".{path.name}.{TASK_ID}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.chmod(temporary, mode)
    temporary.replace(path)


def job(now: str, origin: dict[str, object]) -> dict[str, object]:
    return {
        "base_url": None,
        "context_from": None,
        "created_at": now,
        "deliver": "local",
        "enabled": True,
        "enabled_toolsets": None,
        "fire_claim": None,
        "id": "e9f0a3c158d2",
        "last_delivery_error": None,
        "last_error": None,
        "last_run_at": None,
        "last_status": None,
        "model": None,
        "name": "maintenance-retention-v2-weekly",
        "next_run_at": None,
        "no_agent": True,
        "origin": origin,
        "paused_at": None,
        "paused_reason": None,
        "profile": None,
        "prompt": "Run maintenance_retention_v2.py --mode recurring. Keep normal output local; existing owner-attention policy handles material errors.",
        "provider": None,
        "repeat": {"completed": 0, "times": None},
        "schedule": {"kind": "cron", "expr": "25 3 * * 0", "display": "25 3 * * 0"},
        "schedule_display": "25 3 * * 0",
        "script": "maintenance_retention_v2.py",
        "skill": None,
        "skills": [],
        "state": "scheduled",
        "workdir": "/opt/quant-fabric",
        "failure_streak": 0,
    }


def main() -> int:
    required = [PREIMAGE / "SOUL.md", PREIMAGE / "jobs.json", PENDING_SOUL, CONSTITUTION, RETENTION_SCRIPT]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise SystemExit(f"missing required pre-image or payload: {missing}")

    jobs_document = json.loads(JOBS.read_text(encoding="utf-8"))
    existing_jobs = jobs_document["jobs"]
    ledger_job = next(item for item in existing_jobs if item.get("id") == "6e19fb6b594b")
    now = dt.datetime.now().astimezone().isoformat()
    replacement = job(now, ledger_job.get("origin") or {})
    jobs_document["jobs"] = [
        item for item in existing_jobs
        if item.get("id") != replacement["id"] and item.get("name") != replacement["name"]
    ] + [replacement]
    jobs_document["updated_at"] = now

    temporary_soul = SOUL.with_name(f".{SOUL.name}.{TASK_ID}.tmp")
    shutil.copy2(PENDING_SOUL, temporary_soul)
    os.chmod(temporary_soul, 0o644)
    temporary_soul.replace(SOUL)
    atomic_write(JOBS, json.dumps(jobs_document, ensure_ascii=True, indent=2, sort_keys=True) + "\n", 0o600)

    constitution_sha = sha256(CONSTITUTION)
    manifest = {
        "artifact_kind": "RUNTIME_CONSTITUTION",
        "version": "2.0.0",
        "task_id": TASK_ID,
        "generated_at": now,
        "artifact_path": str(CONSTITUTION),
        "artifact_sha256": constitution_sha,
        "loader_path": str(SOUL),
        "loader_sha256": sha256(SOUL),
        "loader_mode": "AUTO_LOAD_REFERENCE__LOAD_ON_DEMAND",
        "parent_runtime_pack": {
            "path": str(ROOT / "00_root_seed" / "project_continuity_pack_v1.md"),
            "sha256": sha256(ROOT / "00_root_seed" / "project_continuity_pack_v1.md"),
        },
        "active_root_reference": "V9 / V9-R1-20260824; root remains unchanged by this artifact",
        "supersede_semantics": "Supersedes V1 only as the current compact runtime-constitution loader. It does not supersede root, append-only history, or controlled authority artifacts.",
        "legacy_full_handoff_prompt": "ACCESS_GAP: no runtime-reachable full historical prompt source was located; no claim is made about its content.",
        "binding_vs_skill": "Binding rules live in this hash-pinned artifact. Skills may provide procedural HOW only and cannot create authority.",
    }
    atomic_write(MANIFEST, json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True) + "\n", 0o444)

    post = {
        "task_id": TASK_ID,
        "created_at": now,
        "configuration": {
            "soul": {
                "target": str(SOUL),
                "preimage": str(PREIMAGE / "SOUL.md"),
                "pre_sha256": sha256(PREIMAGE / "SOUL.md"),
                "post_sha256": sha256(SOUL),
            },
            "jobs": {
                "target": str(JOBS),
                "preimage": str(PREIMAGE / "jobs.json"),
                "pre_sha256": sha256(PREIMAGE / "jobs.json"),
                "post_sha256": sha256(JOBS),
            },
        },
        "new_artifacts": {
            "runtime_constitution": {"path": str(CONSTITUTION), "sha256": constitution_sha},
            "runtime_constitution_manifest": {"path": str(MANIFEST), "sha256": sha256(MANIFEST)},
            "retention_script": {"path": str(RETENTION_SCRIPT), "sha256": sha256(RETENTION_SCRIPT)},
        },
    }
    atomic_write(POST_STATE, json.dumps(post, ensure_ascii=True, indent=2, sort_keys=True) + "\n", 0o600)
    print(json.dumps({"post_apply_state": str(POST_STATE), "post_apply_state_sha256": sha256(POST_STATE), "constitution_sha256": constitution_sha}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
