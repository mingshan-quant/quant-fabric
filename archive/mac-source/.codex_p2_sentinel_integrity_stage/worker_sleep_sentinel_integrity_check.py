#!/usr/bin/env python3
"""Read-only verifier for the layered worker-sleep-sentinel runtime surface."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _check(checks: list[dict[str, Any]], name: str, passed: bool, **detail: Any) -> None:
    checks.append({"name": name, "passed": passed, **detail})


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def evaluate(contract: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a contract without changing runtime, ledgers, or notification state."""
    checks: list[dict[str, Any]] = []
    _check(
        checks,
        "schema_version",
        contract.get("schema_version") == "worker_sleep_sentinel_integrity_scope_v1",
        actual=contract.get("schema_version"),
    )

    active = contract.get("active_surface") or {}
    scheduler = active.get("scheduler") or {}
    entrypoint = active.get("entrypoint") or {}
    runtime = active.get("runtime") or {}

    entrypoint_path = Path(str(entrypoint.get("path") or ""))
    runtime_path = Path(str(runtime.get("path") or ""))
    for name, item, path in (
        ("entrypoint", entrypoint, entrypoint_path),
        ("runtime", runtime, runtime_path),
    ):
        _check(checks, f"{name}_exists", path.is_file(), path=str(path))
        if path.is_file():
            _check(
                checks,
                f"{name}_hash",
                sha256_file(path) == item.get("sha256"),
                expected=item.get("sha256"),
                actual=sha256_file(path),
                scope=item.get("hash_scope"),
            )
            _check(checks, f"{name}_executable", os.access(path, os.X_OK), path=str(path))

    _check(
        checks,
        "entrypoint_scope",
        entrypoint.get("hash_scope") == "HERMES_CRON_ENTRYPOINT_SHA256",
        actual=entrypoint.get("hash_scope"),
    )
    _check(
        checks,
        "runtime_scope",
        runtime.get("hash_scope") == "DEPLOYED_RUNTIME_CORE_SHA256",
        actual=runtime.get("hash_scope"),
    )

    if entrypoint_path.is_file():
        text = entrypoint_path.read_text(encoding="utf-8")
        executable_lines = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        exec_targets = []
        for line in executable_lines:
            match = re.match(r"^exec\s+([^\s]+)\s*$", line)
            if match:
                exec_targets.append(match.group(1))
        _check(
            checks,
            "entrypoint_single_exec",
            len(exec_targets) == 1,
            actual_targets=exec_targets,
        )
        _check(
            checks,
            "entrypoint_exec_target",
            exec_targets == [str(runtime_path)],
            expected=str(runtime_path),
            actual=exec_targets,
        )

    registry_path = Path(str(scheduler.get("registry_path") or ""))
    _check(checks, "scheduler_registry_exists", registry_path.is_file(), path=str(registry_path))
    if registry_path.is_file():
        registry = _load_json(registry_path)
        jobs = registry.get("jobs", registry) if isinstance(registry, dict) else registry
        job_id = scheduler.get("job_id")
        matching = [job for job in jobs if isinstance(job, dict) and job.get("id") == job_id]
        _check(
            checks,
            "logical_job_unique",
            len(matching) == 1,
            job_id=job_id,
            matches=len(matching),
        )
        if len(matching) == 1:
            job = matching[0]
            for key in ("name", "script", "workdir", "no_agent", "enabled"):
                _check(
                    checks,
                    f"scheduler_{key}",
                    job.get(key) == scheduler.get(key),
                    expected=scheduler.get(key),
                    actual=job.get(key),
                )
            same_script = [
                item
                for item in jobs
                if isinstance(item, dict)
                and item.get("enabled") is True
                and item.get("script") == scheduler.get("script")
            ]
            _check(
                checks,
                "enabled_script_consumer_unique",
                len(same_script) == 1,
                script=scheduler.get("script"),
                matches=len(same_script),
            )

    for scan in contract.get("forbidden_direct_consumer_scans") or []:
        path = Path(str(scan.get("path") or ""))
        needle = str(scan.get("needle") or "")
        hits: list[str] = []
        if path.exists() and needle:
            candidates = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
            for candidate in candidates:
                try:
                    if needle in candidate.read_text(encoding="utf-8", errors="ignore"):
                        hits.append(str(candidate))
                except OSError:
                    continue
        _check(
            checks,
            f"forbidden_direct_consumer:{path}",
            not hits,
            needle=needle,
            hits=hits,
        )

    passed = all(check["passed"] for check in checks)
    return {
        "schema_version": "worker_sleep_sentinel_integrity_verification_v1",
        "logical_id": contract.get("logical_id"),
        "passed": passed,
        "checks": checks,
        "assertion": "builder-side verification only; not independent acceptance",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--assert", dest="assert_result", action="store_true")
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()
    result = evaluate(_load_json(args.contract))
    print(json.dumps(result, indent=2 if args.pretty else None, sort_keys=True))
    return 0 if result["passed"] or not args.assert_result else 1


if __name__ == "__main__":
    raise SystemExit(main())
