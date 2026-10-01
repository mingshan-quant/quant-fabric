#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Fail-closed, ownership-scoped rollback for V2 maintenance changes."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path


TASK_ID = "CODEX-CONSOLIDATED-MAINTENANCE-CLEANUP-AND-RUNTIME-PROMPT-V2-20260827"
ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups" / TASK_ID
STATE = BACKUP / "post_apply_state.json"
RETENTION_JOB_ID = "e9f0a3c158d2"
RETENTION_JOB_STABLE_FIELDS = {
    "name": "maintenance-retention-v2-weekly",
    "script": "maintenance_retention_v2.py",
    "deliver": "local",
    "no_agent": True,
    "enabled": True,
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_json_write(path: Path, payload: dict) -> None:
    temporary = path.with_name(f".{path.name}.{TASK_ID}.rollback")
    mode = path.stat().st_mode & 0o777
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, mode)
    temporary.replace(path)


def validate_owned_job(jobs_path: Path) -> tuple[dict, list[dict], list[str]]:
    failures: list[str] = []
    try:
        document = json.loads(jobs_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {}, [], [f"jobs: unreadable JSON: {exc}"]
    jobs = document.get("jobs") if isinstance(document, dict) else None
    if not isinstance(jobs, list):
        return document, [], ["jobs: expected an object with a jobs list"]
    matches = [job for job in jobs if job.get("id") == RETENTION_JOB_ID]
    if len(matches) != 1:
        failures.append(f"jobs: expected one owned job, found {len(matches)}")
        return document, jobs, failures
    job = matches[0]
    for field, expected in RETENTION_JOB_STABLE_FIELDS.items():
        if job.get(field) != expected:
            failures.append(
                f"jobs: owned job field {field!r} changed from {expected!r} to {job.get(field)!r}"
            )
    return document, jobs, failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.check == args.apply:
        parser.error("choose exactly one of --check or --apply")
    if not STATE.exists():
        print("missing post-apply state", file=sys.stderr)
        return 2
    state = json.loads(STATE.read_text(encoding="utf-8"))
    configuration = state["configuration"]
    soul = configuration["soul"]
    soul_target = Path(soul["target"])
    soul_preimage = Path(soul["preimage"])
    jobs = configuration["jobs"]
    jobs_target = Path(jobs["target"])
    jobs_preimage = Path(jobs["preimage"])
    failures: list[str] = []
    if not soul_target.exists() or sha256(soul_target) != soul["post_sha256"]:
        failures.append("soul: target differs from recorded post-image")
    if not soul_preimage.exists() or sha256(soul_preimage) != soul["pre_sha256"]:
        failures.append("soul: preimage missing or changed")
    if not jobs_preimage.exists() or sha256(jobs_preimage) != jobs["pre_sha256"]:
        failures.append("jobs: preimage missing or changed")
    jobs_document, current_jobs, job_failures = validate_owned_job(jobs_target)
    failures.extend(job_failures)
    if failures:
        print(json.dumps({"status": "FAIL_CLOSED", "failures": failures}, sort_keys=True))
        return 3
    if args.check:
        print(json.dumps({"status": "ROLLBACK_READY", "task_id": TASK_ID}, sort_keys=True))
        return 0
    jobs_document["jobs"] = [
        job for job in current_jobs if job.get("id") != RETENTION_JOB_ID
    ]
    jobs_document["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    atomic_json_write(jobs_target, jobs_document)
    temporary = soul_target.with_name(f".{soul_target.name}.{TASK_ID}.rollback")
    shutil.copy2(soul_preimage, temporary)
    temporary.replace(soul_target)
    print(
        json.dumps(
            {
                "status": "CONFIGURATION_ROLLED_BACK",
                "task_id": TASK_ID,
                "removed_job_id": RETENTION_JOB_ID,
                "preserved_scheduler_runtime_metadata": True,
                "runtime_constitution_artifacts": "PRESERVED_AS_AUDIT_ONLY",
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
