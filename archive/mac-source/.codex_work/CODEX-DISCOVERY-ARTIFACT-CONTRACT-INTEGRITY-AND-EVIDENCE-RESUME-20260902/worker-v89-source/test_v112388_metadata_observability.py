#!/usr/bin/env python3
"""Builder-side safety tests for the v1.1.23.89 runtime capability contract."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent


def load_worker_module(source=None):
    source = Path(source or HERE / "local_worker_client.py")
    spec = importlib.util.spec_from_file_location(
        "qf_worker_v112389_test", source
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class WorkerObservationTests(unittest.TestCase):
    def test_redacted_categories_and_fingerprints(self):
        worker = load_worker_module()
        observations = worker.LocalWorker._safe_deterministic_metadata_error_observations(
            [
                "HTTP Error 451: Unavailable For Legal Reasons at https://example.invalid/private",
                "certificate verify failed: node-local detail",
                "metadata_bundle_hash_mismatch",
            ]
        )
        codes = [item["code"] for item in observations]
        self.assertEqual(
            codes,
            [
                "metadata_transport_http_451",
                "metadata_transport_tls_verification_failed",
                "metadata_bundle_hash_mismatch",
            ],
        )
        encoded = json.dumps(observations, sort_keys=True)
        self.assertNotIn("example.invalid", encoded)
        self.assertNotIn("node-local detail", encoded)
        self.assertTrue(all(len(item["fingerprint_sha256"]) == 64 for item in observations))
        self.assertEqual(
            worker.LocalWorker._safe_deterministic_metadata_error_codes(
                ["HTTP Error 451: Unavailable For Legal Reasons at https://example.invalid/private"]
            ),
            ["metadata_transport_http_451"],
        )

    def test_verified_release_manifest_projects_runtime_capabilities_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            release = Path(temp) / "release"
            release.mkdir()
            source = release / "local_worker_client.py"
            source.write_bytes((HERE / "local_worker_client.py").read_bytes())
            source_hash = __import__("hashlib").sha256(source.read_bytes()).hexdigest()
            manifest_only_capability = "manifest_only_runtime_capability_v1123_89"
            manifest = {
                "worker_version": "V1.1.23.89",
                "source_hash": source_hash,
                "package_hash": "a" * 64,
                "files": [{"path": "local_worker_client.py", "sha256": source_hash}],
                "runtime_capabilities": [manifest_only_capability],
            }
            manifest_path = release / "worker_release_manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            module = load_worker_module(source)
            worker = module.LocalWorker.__new__(module.LocalWorker)
            self.assertIn(manifest_only_capability, worker.capabilities())

            manifest["source_hash"] = "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            self.assertNotIn(manifest_only_capability, worker.capabilities())


class CandidateRecoveryTests(unittest.TestCase):
    def load_engine(self, root: Path):
        old_root = os.environ.get("QF_ROOT")
        os.environ["QF_ROOT"] = str(root)
        sys.path.insert(0, str(HERE))
        sys.path.insert(1, "/opt/quant-fabric/10_scripts")
        try:
            spec = importlib.util.spec_from_file_location(
                "qf_candidate_v112388_test", HERE / "strategy_family_candidate_engine.py"
            )
            module = importlib.util.module_from_spec(spec)
            assert spec.loader is not None
            spec.loader.exec_module(module)
            return module
        finally:
            sys.path = [path for path in sys.path if path not in {str(HERE), "/opt/quant-fabric/10_scripts"}]
            if old_root is None:
                os.environ.pop("QF_ROOT", None)
            else:
                os.environ["QF_ROOT"] = old_root

    @staticmethod
    def old_failure():
        return {
            "task_id": "old-v87-attempt",
            "status": "failed",
            "_attempt_count": 1,
            "params": {"candidate_id": "btc_test", "candidate_stage": "discovery"},
            "result_details": {
                "deterministic_validator_metadata": {
                    "required": True,
                    "prepared": False,
                    "preflight_failure_class": "deterministic_validator_metadata_preflight_failed",
                    "error_codes": ["metadata_materialization_failed"],
                }
            },
        }

    def test_runtime_capability_allows_one_shared_retry_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ledger = root / "14_ledgers"
            ledger.mkdir(parents=True)
            capability = "freqtrade_offline_market_metadata_failure_observability_v1123_88"
            worker = {
                "canonical_authoritative": True,
                "canonical_runtime_freshness_proven": True,
                "latest_observation_authoritative": True,
                "runtime_capabilities": [capability],
                "worker_version": "1.1.23.88",
                "package_hash": "a" * 64,
                "source_hash": "b" * 64,
                "manifest_identity_hash": "c" * 64,
            }
            (ledger / "latest_node_state.json").write_text(
                json.dumps({"workers": {"local-01": worker}}), encoding="utf-8"
            )
            engine = self.load_engine(root)
            initial = engine.metadata_preflight_runtime_recovery_state(
                self.old_failure(), {}, "discovery"
            )
            self.assertTrue(initial["dispatch_ready"])
            marker = initial["metadata_preflight_observability"]
            retried = self.old_failure()
            retried["task_id"] = "v88-probe"
            retried["params"] = {
                **retried["params"],
                "metadata_preflight_observability": marker,
            }
            peer = self.old_failure()
            peer["task_id"] = "peer-old-v87"
            blocked = engine.metadata_preflight_runtime_recovery_state(
                peer, {("btc_test", "discovery"): {"_attempt_rows": [retried]}}, "discovery"
            )
            self.assertFalse(blocked["dispatch_ready"])
            self.assertIn("ENGINEERING_REPAIR", blocked["stage"])
            prepared = dict(retried)
            prepared["result_details"] = {
                "deterministic_validator_metadata": {"required": True, "prepared": True}
            }
            released = engine.metadata_preflight_runtime_recovery_state(
                peer, {("btc_test", "discovery"): {"_attempt_rows": [prepared]}}, "discovery"
            )
            self.assertTrue(released["dispatch_ready"])
            self.assertIn("SHARED_METADATA_RUNTIME_PROOF", released["stage"])

    def test_initial_probe_cohort_is_singleton(self):
        with tempfile.TemporaryDirectory() as temp:
            engine = self.load_engine(Path(temp))
            marker = {
                "capability": "freqtrade_offline_market_metadata_failure_observability_v1123_88",
                "worker_version": "V1.1.23.89",
                "package_hash": "a" * 64,
                "source_hash": "b" * 64,
                "manifest_identity_hash": "c" * 64,
            }
            rows = [
                {
                    "candidate_id": "zeta",
                    "candidate_stage": "discovery",
                    "stage": "DISCOVERY_RETRY_READY_AFTER_METADATA_RUNTIME_OBSERVABILITY",
                    "dispatch_ready": True,
                    "metadata_preflight_observability": marker,
                },
                {
                    "candidate_id": "alpha",
                    "candidate_stage": "discovery",
                    "stage": "DISCOVERY_RETRY_READY_AFTER_METADATA_RUNTIME_OBSERVABILITY",
                    "dispatch_ready": True,
                    "metadata_preflight_observability": marker,
                },
            ]
            engine.gate_metadata_preflight_observability_cohorts(rows)
            by_id = {row["candidate_id"]: row for row in rows}
            self.assertTrue(by_id["alpha"]["dispatch_ready"])
            self.assertFalse(by_id["zeta"]["dispatch_ready"])
            self.assertEqual(by_id["zeta"]["shared_probe_candidate_id"], "alpha")


if __name__ == "__main__":
    unittest.main()
