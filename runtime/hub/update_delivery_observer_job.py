#!/usr/bin/env python3
"""Replace the model observer with deterministic delivery and exact ACK."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    path = Path(args.jobs)
    before = path.read_bytes()
    payload = json.loads(before)
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(jobs, list):
        raise SystemExit("jobs array missing")
    matches = [row for row in jobs if row.get("name") == "codex-window-and-delivery-observer"]
    if len(matches) != 1:
        raise SystemExit(f"expected one delivery observer, found {len(matches)}")
    observer = matches[0]
    observer.update(
        {
            "prompt": "",
            "script": (
                "/opt/quant-fabric/09_configs/hermes/scripts/"
                "canonical_delivery_notification_dispatch.py"
            ),
            "no_agent": True,
            "model": None,
            "provider": None,
            "provider_snapshot": None,
            "model_snapshot": None,
            "enabled_toolsets": [],
            "deliver": "local",
            "workdir": "/opt/quant-fabric",
            "schedule": {
                "kind": "interval",
                "minutes": 10,
                "display": "every 10m",
            },
            "schedule_display": "every 10m",
        }
    )
    after = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if args.apply:
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        temporary.write_bytes(after)
        os.replace(temporary, path)
    print(json.dumps({
        "jobs_path": str(path),
        "observer_id": observer.get("id"),
        "enabled_toolsets": observer.get("enabled_toolsets"),
        "script": observer.get("script"),
        "no_agent": observer.get("no_agent"),
        "schedule": observer.get("schedule"),
        "before_sha256": sha(before),
        "after_sha256": sha(after),
        "changed": before != after,
        "applied": args.apply,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
