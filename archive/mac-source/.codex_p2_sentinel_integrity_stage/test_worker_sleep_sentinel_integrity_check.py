#!/usr/bin/env python3
"""Fixture attacks for the read-only worker-sleep-sentinel integrity verifier."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from worker_sleep_sentinel_integrity_check import evaluate


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class WorkerSleepSentinelIntegrityTests(unittest.TestCase):
    def make_contract(self, root: Path) -> tuple[dict, Path, Path, Path]:
        scripts = root / "scripts"
        scripts.mkdir()
        runtime = scripts / "runtime.sh"
        runtime.write_text("#!/bin/bash\necho runtime\n", encoding="utf-8")
        entrypoint = scripts / "entrypoint.sh"
        entrypoint.write_text(f"#!/bin/bash\nexec {runtime}\n", encoding="utf-8")
        runtime.chmod(0o755)
        entrypoint.chmod(0o755)
        jobs = root / "jobs.json"
        jobs.write_text(
            json.dumps(
                {
                    "jobs": [
                        {
                            "id": "sentinel-job",
                            "name": "worker-sleep-sentinel",
                            "script": "entrypoint.sh",
                            "workdir": str(root),
                            "no_agent": True,
                            "enabled": True,
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        empty = root / "empty"
        empty.mkdir()
        return (
            {
                "schema_version": "worker_sleep_sentinel_integrity_scope_v1",
                "logical_id": "worker-sleep-sentinel",
                "active_surface": {
                    "scheduler": {
                        "registry_path": str(jobs),
                        "job_id": "sentinel-job",
                        "name": "worker-sleep-sentinel",
                        "script": "entrypoint.sh",
                        "workdir": str(root),
                        "no_agent": True,
                        "enabled": True,
                    },
                    "entrypoint": {
                        "path": str(entrypoint),
                        "sha256": sha256(entrypoint),
                        "hash_scope": "HERMES_CRON_ENTRYPOINT_SHA256",
                    },
                    "runtime": {
                        "path": str(runtime),
                        "sha256": sha256(runtime),
                        "hash_scope": "DEPLOYED_RUNTIME_CORE_SHA256",
                    },
                },
                "forbidden_direct_consumer_scans": [{"path": str(empty), "needle": "entrypoint.sh"}],
            },
            entrypoint,
            runtime,
            jobs,
        )

    def test_baseline_passes(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            contract, _, _, _ = self.make_contract(Path(temp))
            self.assertTrue(evaluate(contract)["passed"])

    def test_runtime_mutation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            contract, _, runtime, _ = self.make_contract(Path(temp))
            runtime.write_text("#!/bin/bash\necho changed\n", encoding="utf-8")
            result = evaluate(contract)
            self.assertFalse(result["passed"])
            self.assertIn("runtime_hash", {item["name"] for item in result["checks"] if not item["passed"]})

    def test_entrypoint_target_mutation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            contract, entrypoint, _, _ = self.make_contract(Path(temp))
            entrypoint.write_text("#!/bin/bash\nexec /wrong/target.sh\n", encoding="utf-8")
            result = evaluate(contract)
            self.assertFalse(result["passed"])
            names = {item["name"] for item in result["checks"] if not item["passed"]}
            self.assertTrue({"entrypoint_hash", "entrypoint_exec_target"} & names)

    def test_duplicate_enabled_scheduler_consumer_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            contract, _, _, jobs = self.make_contract(Path(temp))
            payload = json.loads(jobs.read_text(encoding="utf-8"))
            duplicate = dict(payload["jobs"][0])
            duplicate["id"] = "other-sentinel-job"
            payload["jobs"].append(duplicate)
            jobs.write_text(json.dumps(payload), encoding="utf-8")
            result = evaluate(contract)
            self.assertFalse(result["passed"])
            self.assertIn("enabled_script_consumer_unique", {item["name"] for item in result["checks"] if not item["passed"]})


if __name__ == "__main__":
    unittest.main()
