#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


WORK = Path(__file__).resolve().parents[1] / "work"
sys.path.insert(0, str(WORK))

import durable_worker_autonomy_orchestrator as orchestrator
import safe_task_ingestion


MANIFEST = {
    "worker_version": "V1.1.23.46",
    "package_hash": "a" * 64,
    "source_hash": "b" * 64,
    "capabilities": [
        "startup_governance_check",
        "worker_lease_continuity_canary_v1123_42",
        "worker_supervisor_recovery_canary_v1123_43",
        "worker_transactional_supervisor_install_v1123_44",
        "worker_preexit_host_handoff_v1123_44",
    ],
}


class OrchestratorTests(unittest.TestCase):
    def test_generated_canaries_pin_current_manifest(self) -> None:
        for task_type in (
            "worker_startup_governance_check",
            "worker_lease_continuity_canary",
            "worker_supervisor_recovery_canary",
        ):
            row = orchestrator.task(MANIFEST, "task-1", task_type, "local-01", {})
            self.assertEqual(row["params"]["require_worker_version"], "V1.1.23.46")
            self.assertTrue(row["params"]["enforce_capabilities"])
            self.assertTrue(row["params"]["required_capabilities"])

    def test_admission_contract_tracks_manifest_not_historical_version(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = Path(directory) / "manifest.json"
            manifest_path.write_text(json.dumps(MANIFEST), encoding="utf-8")
            with mock.patch.object(safe_task_ingestion, "WORKER_MANIFEST", manifest_path):
                lease = orchestrator.task(
                    MANIFEST, "lease-1", "worker_lease_continuity_canary", "local-01",
                    {"duration_seconds": 30},
                )
                safe_task_ingestion.validate_worker_lease_continuity_canary(lease)
                recovery = orchestrator.task(
                    MANIFEST, "recovery-1", "worker_supervisor_recovery_canary", "local-02", {},
                )
                safe_task_ingestion.validate_worker_supervisor_recovery_canary(recovery)
                lease["params"]["require_worker_version"] = "V1.1.23.42"
                with self.assertRaisesRegex(ValueError, "must_match_manifest"):
                    safe_task_ingestion.validate_worker_lease_continuity_canary(lease)

    def test_blocker_prevents_task_emission(self) -> None:
        emitted: list[dict] = []
        with tempfile.TemporaryDirectory() as directory, mock.patch.multiple(
            orchestrator,
            LOCK=Path(directory) / "lock",
            MANIFEST=Path("manifest"),
            STATE=Path("state"),
            MONITOR=Path("monitor"),
        ), mock.patch.object(orchestrator.subprocess, "run"), mock.patch.object(
            orchestrator, "load_object", side_effect=lambda path: MANIFEST if path == Path("manifest") else {}
        ), mock.patch.object(orchestrator, "latest_tasks", return_value={}), mock.patch.object(
            orchestrator, "worker_readiness", return_value=({}, True)
        ), mock.patch.object(
            orchestrator, "active_interventions", return_value={"local-01": {"status": "ADMIN_RECOVERY_REQUIRED"}}
        ), mock.patch.object(
            orchestrator, "emit", side_effect=lambda rows: emitted.extend(rows) or {}
        ), mock.patch.object(orchestrator, "persist"):
            self.assertEqual(orchestrator.main(), 0)
        self.assertEqual(emitted, [])

    def test_ready_nodes_emit_governance_once(self) -> None:
        emitted: list[dict] = []

        def load(path: Path) -> dict:
            if path == Path("manifest"):
                return MANIFEST
            if path == orchestrator.SECURITY_STATE:
                return {"status": "CUTOVER_PROVEN"}
            return {}

        with tempfile.TemporaryDirectory() as directory, mock.patch.multiple(
            orchestrator,
            LOCK=Path(directory) / "lock",
            MANIFEST=Path("manifest"),
            STATE=Path("state"),
            MONITOR=Path("monitor"),
        ), mock.patch.object(orchestrator.subprocess, "run"), mock.patch.object(
            orchestrator, "load_object", side_effect=load
        ), mock.patch.object(orchestrator, "latest_tasks", return_value={}), mock.patch.object(
            orchestrator, "worker_readiness", return_value=({}, True)
        ), mock.patch.object(orchestrator, "active_interventions", return_value={}), mock.patch.object(
            orchestrator,
            "emit",
            side_effect=lambda rows: emitted.extend(rows) or {
                "manifest": {"ingested": [{"task_id": row["task_id"]} for row in rows]}
            },
        ), mock.patch.object(orchestrator, "persist"):
            self.assertEqual(orchestrator.main(), 0)
        self.assertEqual(len(emitted), 2)
        self.assertEqual({row["target_node"] for row in emitted}, {"local-01", "local-02"})
        self.assertEqual({row["task_type"] for row in emitted}, {"worker_startup_governance_check"})

    def test_partial_phase_a_ingestion_reemits_only_missing_peer(self) -> None:
        emitted: list[dict] = []
        ids = orchestrator.task_ids(MANIFEST)
        existing = {
            ids["governance_local_01"]: {"task_id": ids["governance_local_01"], "status": "completed"},
            ids["governance_local_02"]: {"task_id": ids["governance_local_02"], "status": "completed"},
            ids["phase_a_recovery_local_02"]: {
                "task_id": ids["phase_a_recovery_local_02"], "status": "pending"
            },
        }

        def load(path: Path) -> dict:
            if path == Path("manifest"):
                return MANIFEST
            if path == orchestrator.SECURITY_STATE:
                return {"status": "CUTOVER_PROVEN"}
            if path == orchestrator.DURABLE_STATE:
                return {"startup_governance_proofs": {
                    "local-01": {"pass": True}, "local-02": {"pass": True}
                }}
            return {}

        with tempfile.TemporaryDirectory() as directory, mock.patch.multiple(
            orchestrator,
            LOCK=Path(directory) / "lock",
            MANIFEST=Path("manifest"),
            STATE=Path("state"),
            MONITOR=Path("monitor"),
        ), mock.patch.object(orchestrator.subprocess, "run"), mock.patch.object(
            orchestrator, "load_object", side_effect=load
        ), mock.patch.object(orchestrator, "latest_tasks", return_value=existing), mock.patch.object(
            orchestrator, "worker_readiness", return_value=({}, True)
        ), mock.patch.object(orchestrator, "active_interventions", return_value={}), mock.patch.object(
            orchestrator,
            "emit",
            side_effect=lambda rows: emitted.extend(rows) or {
                "manifest": {"ingested": [{"task_id": row["task_id"]} for row in rows]}
            },
        ), mock.patch.object(orchestrator, "persist"):
            self.assertEqual(orchestrator.main(), 0)
        self.assertEqual([row["task_id"] for row in emitted], [ids["phase_a_lease_local_01"]])


if __name__ == "__main__":
    unittest.main()
