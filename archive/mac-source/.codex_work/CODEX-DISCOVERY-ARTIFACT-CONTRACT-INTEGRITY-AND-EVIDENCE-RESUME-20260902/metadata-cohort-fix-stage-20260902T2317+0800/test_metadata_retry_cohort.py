#!/usr/bin/env python3
"""Builder-side tests for release-pinned metadata preflight retry cohorts."""

from __future__ import annotations

import importlib.util
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
REMOTE_SCRIPTS = "/opt/quant-fabric/10_scripts"

MARKER = {
    "capability": "freqtrade_offline_market_metadata_failure_stage_observability_v1123_90",
    "worker_version": "V1.1.23.91",
    "package_hash": "a" * 64,
    "source_hash": "b" * 64,
    "manifest_identity_hash": "c" * 64,
}


def load_module(name: str, filename: str):
    sys.path.insert(0, str(HERE))
    sys.path.insert(1, REMOTE_SCRIPTS)
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class MetadataRetryCohortTests(unittest.TestCase):
    def setUp(self):
        self.contract = load_module(
            "metadata_preflight_observability_contract",
            "metadata_preflight_observability_contract.py",
        )

    def test_marker_cohort_is_canonical_and_release_pinned(self):
        reordered = {
            "source_hash": MARKER["source_hash"],
            "worker_version": MARKER["worker_version"],
            "capability": MARKER["capability"],
            "manifest_identity_hash": MARKER["manifest_identity_hash"],
            "package_hash": MARKER["package_hash"],
        }
        cohort = self.contract.retry_cohort_id(MARKER)
        self.assertEqual(cohort, self.contract.retry_cohort_id(reordered))
        self.assertTrue(cohort.startswith(
            "metadata_preflight_observability_cohort_v1:"
        ))
        changed = dict(MARKER, package_hash="d" * 64)
        self.assertNotEqual(cohort, self.contract.retry_cohort_id(changed))

    def test_missing_or_spoofed_cohort_fails_closed(self):
        cohort = self.contract.retry_cohort_id(MARKER)
        self.assertEqual(self.contract.retry_cohort_errors(cohort, MARKER), [])
        self.assertEqual(
            self.contract.retry_cohort_errors("", MARKER),
            ["metadata_preflight_observability_retry_cohort_missing"],
        )
        self.assertEqual(
            self.contract.retry_cohort_errors("spoofed", MARKER),
            ["metadata_preflight_observability_retry_cohort_mismatch"],
        )

    def test_safe_ingestion_requires_the_derived_cohort(self):
        ingestion = load_module("qf_safe_task_ingestion_cohort_test", "safe_task_ingestion.py")
        original = ingestion.current_worker_contract
        ingestion.current_worker_contract = lambda: (
            "V1.1.23.91", {MARKER["capability"]}
        )
        try:
            rec = {
                "params": {
                    "metadata_preflight_observability": dict(MARKER),
                    "metadata_preflight_retry_cohort_id": self.contract.retry_cohort_id(MARKER),
                }
            }
            normalized, errors = ingestion.validate_metadata_preflight_observability_requirement(rec)
            self.assertEqual(normalized, MARKER)
            self.assertEqual(errors, [])
            rec["params"]["metadata_preflight_retry_cohort_id"] = "spoofed"
            _, errors = ingestion.validate_metadata_preflight_observability_requirement(rec)
            self.assertIn("metadata_preflight_observability_retry_cohort_mismatch", errors)
        finally:
            ingestion.current_worker_contract = original

    def test_candidate_recovery_carries_one_stable_cohort(self):
        old_root = os.environ.get("QF_ROOT")
        try:
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                ledger = root / "14_ledgers"
                ledger.mkdir(parents=True)
                worker = {
                    "canonical_authoritative": True,
                    "canonical_runtime_freshness_proven": True,
                    "latest_observation_authoritative": True,
                    "runtime_capabilities": [MARKER["capability"]],
                    "worker_version": "1.1.23.91",
                    "package_hash": MARKER["package_hash"],
                    "source_hash": MARKER["source_hash"],
                    "manifest_identity_hash": MARKER["manifest_identity_hash"],
                }
                (ledger / "latest_node_state.json").write_text(
                    json.dumps({"workers": {"local-01": worker}}), encoding="utf-8"
                )
                os.environ["QF_ROOT"] = str(root)
                engine = load_module("qf_candidate_cohort_test", "strategy_family_candidate_engine.py")
                old_failure = {
                    "task_id": "old-v89-failure",
                    "status": "failed",
                    "_attempt_count": 27,
                    "params": {"candidate_id": "btc_test", "candidate_stage": "discovery"},
                    "result_details": {"deterministic_validator_metadata": {
                        "required": True,
                        "prepared": False,
                        "preflight_failure_class": "deterministic_validator_metadata_preflight_failed",
                    }},
                }
                state = engine.metadata_preflight_runtime_recovery_state(
                    old_failure, {}, "discovery"
                )
                self.assertTrue(state["dispatch_ready"])
                self.assertEqual(
                    state["metadata_preflight_retry_cohort_id"],
                    self.contract.retry_cohort_id(MARKER),
                )
                self.assertEqual(state["retry_generation"], 27)
        finally:
            if old_root is None:
                os.environ.pop("QF_ROOT", None)
            else:
                os.environ["QF_ROOT"] = old_root

    def test_observer_dedup_ignores_retry_counter_for_marker_cohort(self):
        observer = load_module("qf_observer_cohort_test", "observer_candidate_bridge.py")
        observer.market_scheduler_action = lambda *_args, **_kwargs: ("WAIT", "test")
        observer.lookup_deterministic_validator_metadata_contract = (
            lambda *_args, **_kwargs: {"schema_version": "test"}
        )
        handler = {
            "task_type": "freqtrade_min_backtest",
            "priority": 99,
            "strategy_artifact": True,
            "annotation": "test only",
        }
        with tempfile.TemporaryDirectory() as temp:
            artifact = Path(temp) / "BTCProbe.py"
            artifact.write_text("class BTCProbe:\n    pass\n", encoding="utf-8")
            base = {
                "candidate_id": "btc_test",
                "candidate_stage": "discovery",
                "target_pair": "BTC/USDT:USDT",
                "timeframe": "1h",
                "timerange": "20250601-20260712",
                "strategy_class": "BTCProbe",
                "artifact_path": str(artifact),
                "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                "contract_path": str(Path(temp) / "BTCProbe.contract.json"),
                "contract_sha256": "f" * 64,
                "mechanism_experiment_sha256": "1" * 64,
                "metadata_preflight_observability": dict(MARKER),
                "metadata_preflight_retry_cohort_id": self.contract.retry_cohort_id(MARKER),
            }
            first = observer.build_task(
                "asset_strategy_family_artifact", handler, "20260902", {},
                dict(base, retry_generation=1),
            )
            later = observer.build_task(
                "asset_strategy_family_artifact", handler, "20260902", {},
                dict(base, retry_generation=999),
            )
        self.assertEqual(first["params"]["dedup_key"], later["params"]["dedup_key"])
        self.assertEqual(
            first["params"]["metadata_preflight_retry_cohort_id"],
            self.contract.retry_cohort_id(MARKER),
        )
        self.assertIn(
            self.contract.STAGE_OBSERVATION_EVIDENCE,
            first["expected_evidence"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
