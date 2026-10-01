#!/usr/bin/env python3
"""Builder-side tests for current-contract resume and v89 marker projection."""

from __future__ import annotations

import importlib.util
import hashlib
import copy
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


HERE = Path(__file__).resolve().parent


def load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def candidate(*, dispatch_ready: bool):
    return {
        "candidate_id": "btc_shared_probe_sibling",
        "candidate_stage": "discovery",
        "stage": "DISCOVERY_METADATA_RUNTIME_OBSERVABILITY_AWAITING_SHARED_PROBE",
        "dispatch_ready": dispatch_ready,
        "loadable_contract": True,
        "artifact_sha256_actual": "a" * 64,
        "contract_sha256_actual": "b" * 64,
        "windows": {"discovery": "20250601-20260712"},
        "data_requirements": {"data_pairs": ["BTC/USDT:USDT"]},
        "wait_reason": "awaiting_shared_metadata_runtime_probe",
        "shared_probe_candidate_id": "btc_open_interest_probe",
        "research_input_artifact": {"artifact_id": "existing-input"},
    }


def failed_task():
    return {
        "task_id": "old-environmental-attempt",
        "status": "failed",
        "timestamp": "2026-09-02T10:00:00+00:00",
        "failure_reason": "metadata_unreachable",
        "params": {
            "candidate_id": "btc_shared_probe_sibling",
            "candidate_stage": "discovery",
            "strategy_artifact_sha256": "a" * 64,
            "strategy_contract_sha256": "b" * 64,
            "timerange": "20250601-20260712",
        },
    }


class ResumeProjectionTests(unittest.TestCase):
    def reconcile(self, *, dispatch_ready: bool):
        module = load_module(
            f"qf_profit_orchestrator_{dispatch_ready}",
            "profit_evidence_orchestrator.py",
        )
        row = candidate(dispatch_ready=dispatch_ready)
        task = failed_task()
        module._merge_task_rows = lambda: {task["task_id"]: task}
        module._candidate_rows = lambda: [row]
        module._continuity_map = lambda: {}
        module._continuity_by_candidate = lambda _row: {
            "continuity_gate_passed": False,
            "failure_reason": "metadata_unreachable",
        }
        module._read_json = lambda _path, default=None: default
        module._task_readiness_fingerprint = lambda *_args: "prior-readiness"
        module._readiness_fingerprint = lambda *_args: "current-readiness"
        module._worker_snapshot = lambda: {"available": True, "healthy": True}
        module._audit_ids = lambda: set()
        return module.reconcile(
            write=False,
            now=datetime(2026, 9, 2, tzinfo=timezone.utc),
        )

    def test_not_ready_current_candidate_is_visible_but_cannot_be_resumed(self):
        state = self.reconcile(dispatch_ready=False)
        self.assertEqual(state["resume_requests"], [])
        self.assertEqual(state["counts"]["reopen_ready_count"], 0)
        self.assertEqual(state["counts"]["reopen_deferred_count"], 1)
        deferred = state["deferred_resume_requests"][0]
        self.assertFalse(deferred["task_eligible"])
        self.assertEqual(
            deferred["reason"], "current_candidate_engine_dispatch_not_ready"
        )
        lineage = state["lineages"][0]
        self.assertEqual(lineage["decision"], "DEFERRED_CURRENT_CANDIDATE_GATE")
        self.assertFalse(lineage["candidate_dispatch_ready"])

    def test_ready_current_candidate_can_resume_with_its_current_contract(self):
        state = self.reconcile(dispatch_ready=True)
        self.assertEqual(state["counts"]["reopen_deferred_count"], 0)
        self.assertEqual(len(state["resume_requests"]), 1)
        request = state["resume_requests"][0]
        self.assertEqual(request["candidate_id"], "btc_shared_probe_sibling")
        self.assertEqual(request["data_requirements"]["data_pairs"], ["BTC/USDT:USDT"])
        self.assertEqual(request["strategy_artifact_sha256"] if "strategy_artifact_sha256" in request else request["artifact_sha256_actual"], "a" * 64)


class ObserverProjectionTests(unittest.TestCase):
    def load_observer(self):
        previous_path = list(sys.path)
        sys.path.insert(0, str(HERE))
        try:
            return load_module("qf_observer_resume_projection", "observer_candidate_bridge.py")
        finally:
            sys.path[:] = previous_path

    def test_valid_v89_marker_is_preserved_and_gates_worker_selection(self):
        observer = self.load_observer()
        with tempfile.TemporaryDirectory() as temp:
            registry = Path(temp) / "registry"
            registry.mkdir()
            artifact = registry / "strategy.py"
            contract = registry / "contract.json"
            artifact.write_text("class Strategy: pass\n", encoding="utf-8")
            contract.write_text("{}\n", encoding="utf-8")
            artifact_hash = hashlib.sha256(artifact.read_bytes()).hexdigest()
            contract_hash = hashlib.sha256(contract.read_bytes()).hexdigest()
            marker = {
                "capability": "freqtrade_offline_market_metadata_failure_observability_v1123_88",
                "worker_version": "V1.1.23.89",
                "package_hash": "c" * 64,
                "source_hash": "d" * 64,
                "manifest_identity_hash": "e" * 64,
            }
            state = {
                "status": "CANDIDATE_READY",
                "active_candidate": {
                    **candidate(dispatch_ready=True),
                    "hypothesis": "outcome-blind probe",
                    "hot_asset": "BTC/USDT:USDT",
                    "artifact_path": str(artifact),
                    "contract_path": str(contract),
                    "artifact_sha256_actual": artifact_hash,
                    "contract_sha256_actual": contract_hash,
                    "metadata_preflight_observability": marker,
                },
            }
            original_read = observer.read_json_file
            original_gate = observer.research_worker_resource_gate
            original_path = observer.Path
            try:
                observer.read_json_file = lambda path, default=None: (
                    state
                    if str(path) == observer.STRATEGY_FAMILY_CANDIDATE_STATE
                    else default
                )
                observer.research_worker_resource_gate = lambda **_kwargs: (
                    True,
                    {"node_id": "local-01"},
                )
                observer.Path = lambda value: (
                    registry
                    if str(value) == "/opt/quant-fabric/11_packages/strategy_family_candidates"
                    else original_path(value)
                )
                projected = observer.bnb_strategy_family_artifact_candidate()
            finally:
                observer.read_json_file = original_read
                observer.research_worker_resource_gate = original_gate
                observer.Path = original_path
            self.assertIsNotNone(projected)
            self.assertEqual(projected["metadata_preflight_observability"], marker)
            self.assertEqual(projected["required_worker_version"], "V1.1.23.89")
            self.assertIn(marker["capability"], projected["required_worker_capabilities"])
            original_lookup = observer.lookup_deterministic_validator_metadata_contract
            try:
                observer.lookup_deterministic_validator_metadata_contract = (
                    lambda *_args: {"contract": "test"}
                )
                task = observer.build_task(
                    projected["candidate"],
                    observer.HANDLER_MAP[projected["candidate"]],
                    "20260902",
                    candidate=projected,
                )
            finally:
                observer.lookup_deterministic_validator_metadata_contract = original_lookup
            self.assertEqual(
                task["params"]["metadata_preflight_observability"], marker
            )
            self.assertEqual(task["require_worker_version"], "V1.1.23.89")
            self.assertIn(marker["capability"], task["required_capabilities"])
            self.assertIn(
                "deterministic_validator_metadata_failure_observation",
                task["expected_evidence"],
            )
            original_lookup = observer.lookup_deterministic_validator_metadata_contract
            try:
                observer.lookup_deterministic_validator_metadata_contract = (
                    lambda *_args: None
                )
                with self.assertRaisesRegex(
                    ValueError,
                    "metadata_preflight_observability_contract_missing",
                ):
                    observer.build_task(
                        projected["candidate"],
                        observer.HANDLER_MAP[projected["candidate"]],
                        "20260902",
                        candidate=projected,
                    )
            finally:
                observer.lookup_deterministic_validator_metadata_contract = original_lookup

    def test_malformed_marker_fails_closed_before_candidate_emission(self):
        observer = self.load_observer()
        with tempfile.TemporaryDirectory() as temp:
            registry = Path(temp) / "registry"
            registry.mkdir()
            artifact = registry / "strategy.py"
            artifact.write_text("class Strategy: pass\n", encoding="utf-8")
            state = {
                "status": "CANDIDATE_READY",
                "active_candidate": {
                    **candidate(dispatch_ready=True),
                    "hypothesis": "outcome-blind probe",
                    "hot_asset": "BTC/USDT:USDT",
                    "artifact_path": str(artifact),
                    "metadata_preflight_observability": {"capability": "wrong"},
                },
            }
            original_read = observer.read_json_file
            original_path = observer.Path
            original_record = observer.record_failure_pattern
            recorded = []
            try:
                observer.read_json_file = lambda path, default=None: (
                    state
                    if str(path) == observer.STRATEGY_FAMILY_CANDIDATE_STATE
                    else default
                )
                observer.Path = lambda value: (
                    registry
                    if str(value) == "/opt/quant-fabric/11_packages/strategy_family_candidates"
                    else original_path(value)
                )
                observer.record_failure_pattern = lambda *args, **kwargs: recorded.append((args, kwargs))
                self.assertIsNone(observer.bnb_strategy_family_artifact_candidate())
            finally:
                observer.read_json_file = original_read
                observer.Path = original_path
                observer.record_failure_pattern = original_record
            self.assertTrue(recorded)


class SafeIngestionProjectionTests(unittest.TestCase):
    def load_modules(self):
        previous_path = list(sys.path)
        sys.path.insert(0, str(HERE))
        try:
            observer = load_module(
                'qf_observer_safe_ingestion_projection',
                'observer_candidate_bridge.py',
            )
            ingestion = load_module(
                'qf_safe_ingestion_projection',
                'safe_task_ingestion.py',
            )
            return observer, ingestion
        finally:
            sys.path[:] = previous_path

    def current_v89_task(self):
        observer, ingestion = self.load_modules()
        projected = observer.bnb_strategy_family_artifact_candidate()
        self.assertIsNotNone(projected)
        self.assertEqual(projected['required_worker_version'], 'V1.1.23.89')
        task = observer.build_task(
            projected['candidate'],
            observer.HANDLER_MAP[projected['candidate']],
            '20260902',
            candidate=projected,
        )
        gate = observer.annotate_task(task)
        self.assertEqual(gate['status'], 'PASS')
        return task, ingestion

    def test_safe_ingestion_accepts_admitted_v89_metadata_observability_task(self):
        task, ingestion = self.current_v89_task()
        ingestion.validate_strategy_family_artifact_task(task)
        self.assertEqual(task['require_worker_version'], 'V1.1.23.89')
        self.assertIn(
            'freqtrade_offline_market_metadata_failure_observability_v1123_88',
            task['required_capabilities'],
        )

    def test_safe_ingestion_rejects_unadmitted_marker_version(self):
        task, ingestion = self.current_v89_task()
        task['params']['metadata_preflight_observability']['worker_version'] = (
            'V9.9.9'
        )
        with self.assertRaisesRegex(
            ValueError,
            'metadata_preflight_observability_worker_version_not_admitted',
        ):
            ingestion.validate_strategy_family_artifact_task(task)

    def test_legacy_metadata_contract_keeps_its_v84_semantics_without_marker(self):
        task, ingestion = self.current_v89_task()
        legacy = copy.deepcopy(task)
        legacy['params'].pop('metadata_preflight_observability', None)
        legacy['require_worker_version'] = 'V1.1.23.84'
        legacy['required_capabilities'].remove(
            'freqtrade_offline_market_metadata_failure_observability_v1123_88'
        )
        legacy['expected_evidence'].remove(
            'deterministic_validator_metadata_failure_observation'
        )
        ingestion.validate_strategy_family_artifact_task(legacy)


if __name__ == "__main__":
    unittest.main()
