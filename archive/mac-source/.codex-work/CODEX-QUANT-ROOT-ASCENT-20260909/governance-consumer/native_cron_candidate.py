#!/usr/bin/env python3
"""Print a native job plan by default; Main may create ONE PAUSED native job.

No scheduler loop, direct jobs.json editing, cron.d, systemd unit, task write,
or automatic enable is implemented here.
"""
import argparse
import inspect
import json
import os
import sys
from pathlib import Path

NAME = "development-research-semantic-review-v1"
SCRIPT = "research_governance_tick.sh"


def candidate():
    return {"name": NAME, "schedule": "*/10 * * * *", "prompt": "",
            "script": SCRIPT, "no_agent": True, "deliver": "local",
            "paused": True, "paused_reason": "Main integration and independent acceptance required"}


def register_paused(jobs):
    matching = [job for job in jobs.list_jobs(include_disabled=True) if job.get("name") == NAME]
    if len(matching) > 1:
        raise ValueError("duplicate_native_jobs_require_owner_resolution")
    if matching:
        job = matching[0]
        if job.get("script") != SCRIPT or job.get("no_agent") is not True:
            raise ValueError("existing_job_payload_conflict")
        return {"status": "EXISTS_UNCHANGED", "id": job["id"]}
    if "paused" not in inspect.signature(jobs.create_job).parameters:
        raise ValueError("runtime_cannot_create_paused_atomically")
    job = jobs.create_job(**candidate())
    if job.get("enabled") is not False and not job.get("paused"):
        raise ValueError("native_paused_postcondition_failed")
    return {"status": "CREATED_PAUSED", "id": job["id"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--create-paused", action="store_true")
    args = parser.parse_args()
    if not args.create_paused:
        print(json.dumps(candidate(), indent=2))
        return
    root = Path("/opt/quant-fabric")
    os.environ["HERMES_HOME"] = str(root / "09_configs/hermes")
    sys.path.insert(0, str(root / "06_services/hermes/hermes-agent"))
    from cron import jobs
    print(json.dumps(register_paused(jobs)))


if __name__ == "__main__":
    main()
