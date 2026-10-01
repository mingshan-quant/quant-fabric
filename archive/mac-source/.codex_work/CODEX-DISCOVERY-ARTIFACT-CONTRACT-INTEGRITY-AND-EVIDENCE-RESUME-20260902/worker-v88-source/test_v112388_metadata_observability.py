#!/usr/bin/env python3
"""Builder-side safety tests for the v1.1.23.88 metadata observability fence."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent


def load_worker_module():
    spec = importlib.util.spec_from_file_location(
        "qf_worker_v112388_test", HERE / "local_worker_client.py"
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


if __name__ == "__main__":
    unittest.main()
