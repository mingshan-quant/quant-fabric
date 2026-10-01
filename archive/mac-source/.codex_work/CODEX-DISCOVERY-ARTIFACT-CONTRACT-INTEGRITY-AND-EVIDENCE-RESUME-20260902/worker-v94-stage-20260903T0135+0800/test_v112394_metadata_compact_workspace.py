#!/usr/bin/env python3
"""Builder-side safety tests for the v1.1.23.94 package contracts."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path


HERE = Path(__file__).resolve().parent


def load_worker_module(source=None):
    source = Path(source or HERE / "local_worker_client.py")
    spec = importlib.util.spec_from_file_location(
        "qf_worker_v112394_test", source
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

    def test_atomic_bundle_download_keeps_transport_and_destination_safe(self):
        worker_module = load_worker_module()
        worker = worker_module.LocalWorker.__new__(worker_module.LocalWorker)
        worker.api_url = "https://hub.invalid"

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'{"immutable":true}'

        class Client:
            def open(self, _request, timeout):
                self.timeout = timeout
                return Response()

        worker.client = Client()
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "nested" / "bundle.json"
            actual = worker._download_metadata_bundle_atomically(
                "https://hub.invalid/api/package/bundle.json", destination, timeout=9
            )
            self.assertEqual(actual, destination)
            self.assertEqual(destination.read_bytes(), b'{"immutable":true}')
            self.assertEqual(list(destination.parent.glob("*.partial")), [])
            self.assertEqual(worker.client.timeout, 9)
        safe = worker_module.LocalWorker._safe_deterministic_metadata_error_observations(
            [
                "metadata_bundle_transport_download_failed",
                "metadata_bundle_destination_activate_permission_denied",
            ]
        )
        self.assertEqual(
            [item["category"] for item in safe], ["transport", "local_io"]
        )

    def test_v94_reports_only_safe_destination_substage(self):
        worker_module = load_worker_module()
        worker = worker_module.LocalWorker.__new__(worker_module.LocalWorker)
        worker.api_url = "https://hub.invalid"

        captured = {}

        def fail_download(_url, destination, **_kwargs):
            captured["destination"] = destination
            raise RuntimeError("metadata_bundle_destination_activate_permission_denied")

        worker._download_metadata_bundle_atomically = fail_download
        with tempfile.TemporaryDirectory() as temp:
            contract = {
                "schema_version": "deterministic_validator_execution_contract_v1",
                "metadata_bundle_schema_version": "deterministic_validator_metadata_bundle_v1",
                "metadata_semantic_class": "AS_OF_AUTHORITATIVE_SNAPSHOT",
                "historical_truth": False,
                "network_mode": "offline_replay_fail_closed",
                "execution_assumption_semantic_class": "PRE_REGISTERED_EXECUTION_ASSUMPTION",
                "fee_source": "task_explicit_only",
                "bundle_filename": "validator_metadata_bundle_v1_" + "a" * 64 + ".json",
                "bundle_sha256": "a" * 64,
                "raw_exchange_info_sha256": "b" * 64,
                "required_symbols": ["BTC/USDT:USDT"],
                "contract_hash_algorithm": "sha256_canonical_json_utf8_sort_keys_compact_v1",
                "freqtrade_version_expected": "2026.8",
                "ccxt_version_expected": "4.5.76",
            }
            identity = {
                key: value
                for key, value in contract.items()
                if key != "execution_contract_sha256"
            }
            contract["execution_contract_sha256"] = __import__("hashlib").sha256(
                json.dumps(identity, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            result = worker._prepare_deterministic_validator_metadata(
                {
                    "exchange": "binanceusdm",
                    "metadata_preflight_observability": {
                        "capability": "freqtrade_offline_market_metadata_failure_stage_observability_v1123_90"
                    },
                    "deterministic_validator_metadata": contract,
                },
                Path(temp) / ("descriptive-task-" + "x" * 128),
                ["BTC/USDT:USDT"],
                "futures",
                layout={"backtest_results_path": Path(temp) / "results"},
            )
        self.assertFalse(result["all_ready"])
        self.assertEqual(result["materialization_stage"], "bundle_download")
        self.assertEqual(result["materialization_substage"], "bundle_destination_activate")
        self.assertEqual(
            result["failure_observation_schema_version"],
            "deterministic_validator_metadata_failure_observation_v2",
        )
        safe = worker_module.LocalWorker._safe_deterministic_metadata_error_observations(
            result["errors"]
        )
        encoded = json.dumps(safe, sort_keys=True)
        self.assertIn("metadata_bundle_destination_activate_permission_denied", encoded)
        self.assertNotIn("C:/private", encoded)
        self.assertNotIn("node-only", encoded)
        self.assertEqual(captured["destination"].name, "bundle.json")
        self.assertIn(".qf_meta", str(captured["destination"]))
        self.assertNotIn("descriptive-task", str(captured["destination"]))

    def test_compact_workspace_is_task_scoped_and_path_budgeted(self):
        worker_module = load_worker_module()
        with tempfile.TemporaryDirectory() as temp:
            layout = {"backtest_results_path": Path(temp) / "results"}
            run_a = Path(temp) / ("observer-organ-" + "a" * 180)
            run_b = Path(temp) / ("observer-organ-" + "b" * 180)
            root_a, bundle_a, audit_a = worker_module.LocalWorker._metadata_compact_workspace(
                layout, run_a, "a" * 64, "b" * 64
            )
            root_b, bundle_b, audit_b = worker_module.LocalWorker._metadata_compact_workspace(
                layout, run_b, "a" * 64, "b" * 64
            )
            self.assertLessEqual(max(len(str(bundle_a)), len(str(audit_a))), 200)
            self.assertEqual(bundle_a.name, "bundle.json")
            self.assertEqual(audit_a.name, "runtime_audit.json")
            self.assertNotEqual(root_a, root_b)
            self.assertNotIn("observer-organ", str(bundle_a))
            with self.assertRaisesRegex(
                RuntimeError, "metadata_bundle_destination_path_budget_exceeded"
            ):
                worker_module.LocalWorker._metadata_compact_workspace(
                    {"backtest_results_path": Path(temp) / ("z" * 240)},
                    run_a,
                    "a" * 64,
                    "b" * 64,
                )

    def test_destination_activate_failure_is_granular_and_redacted(self):
        worker_module = load_worker_module()
        worker = worker_module.LocalWorker.__new__(worker_module.LocalWorker)
        worker.api_url = "https://hub.invalid"

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'{"immutable":true}'

        class Client:
            def open(self, _request, timeout):
                return Response()

        worker.client = Client()
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "nested" / "bundle.json"
            with mock.patch.object(
                worker_module.os,
                "replace",
                side_effect=PermissionError("C:/private/node-only"),
            ):
                with self.assertRaisesRegex(
                    RuntimeError,
                    "metadata_bundle_destination_activate_permission_denied",
                ) as raised:
                    worker._download_metadata_bundle_atomically(
                        "https://hub.invalid/api/package/bundle.json", destination
                    )
            self.assertNotIn("C:/private", str(raised.exception))
            self.assertFalse(destination.exists())
            self.assertEqual(list(destination.parent.glob("*.partial")), [])

    def test_startup_governance_uses_manifest_filename_token(self):
        worker_module = load_worker_module()
        worker = worker_module.LocalWorker.__new__(worker_module.LocalWorker)
        worker.node_id = "local-01"
        worker._freqtrade_process_snapshot = lambda: {"running": False}
        worker._freqtrade_process_flags = lambda _snapshot: {
            "any_freqtrade_process": False,
            "dry_run_process": False,
            "live_process": False,
        }
        worker._finalize_light_evidence = (
            lambda _task_id, _kind, evidence: {"details": evidence}
        )
        result = worker._execute_worker_startup_governance_check(
            "governance-filename-contract", {"active_worker_nodes": ["local-01"]}
        )
        checks = result["details"]["script_checks"]
        expected = {
            "install_scheduled_task_local_01.ps1",
            "start_local_01.ps1",
            "start_local_01_background.ps1",
        }
        self.assertTrue(expected.issubset(checks))
        self.assertTrue(all(checks[name]["exists"] for name in expected))
        self.assertFalse(any("local-01" in name for name in checks))

    def test_verified_release_manifest_projects_runtime_capabilities_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            release = Path(temp) / "release"
            release.mkdir()
            source = release / "local_worker_client.py"
            source.write_bytes((HERE / "local_worker_client.py").read_bytes())
            source_hash = __import__("hashlib").sha256(source.read_bytes()).hexdigest()
            manifest_only_capability = "manifest_only_runtime_capability_v1123_90"
            manifest = {
                "worker_version": "V1.1.23.94",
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
            contract_spec = importlib.util.spec_from_file_location(
                "metadata_preflight_observability_contract",
                HERE / "metadata_preflight_observability_contract.py",
            )
            contract_module = importlib.util.module_from_spec(contract_spec)
            assert contract_spec.loader is not None
            sys.modules[contract_spec.name] = contract_module
            contract_spec.loader.exec_module(contract_module)
            spec = importlib.util.spec_from_file_location(
                "qf_candidate_v112394_test", HERE / "strategy_family_candidate_engine.py"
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
            capability = "freqtrade_offline_market_metadata_failure_stage_observability_v1123_90"
            worker = {
                "canonical_authoritative": True,
                "canonical_runtime_freshness_proven": True,
                "latest_observation_authoritative": True,
                "runtime_capabilities": [capability],
                "worker_version": "1.1.23.91",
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
            retried["result_details"] = {
                "deterministic_validator_metadata": {
                    "required": True,
                    "prepared": False,
                    "preflight_failure_class": "deterministic_validator_metadata_preflight_failed",
                    "error_observation_schema_version": "deterministic_validator_metadata_failure_observation_v2",
                    "materialization_stage": "bundle_download",
                }
            }
            repair = engine.metadata_preflight_runtime_recovery_state(
                retried, {}, "discovery"
            )
            self.assertFalse(repair["dispatch_ready"])
            self.assertEqual(repair["repair_owner"], "local-01_worker_runtime")
            self.assertEqual(
                repair["repair_interface"]["materialization_stage"], "bundle_download"
            )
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

    def test_new_release_identity_gets_one_new_cohort(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ledger = root / "14_ledgers"
            ledger.mkdir(parents=True)
            capability = "freqtrade_offline_market_metadata_failure_stage_observability_v1123_90"
            (ledger / "latest_node_state.json").write_text(
                json.dumps(
                    {
                        "workers": {
                            "local-01": {
                                "canonical_authoritative": True,
                                "canonical_runtime_freshness_proven": True,
                                "latest_observation_authoritative": True,
                                "runtime_capabilities": [capability],
                                "worker_version": "1.1.23.94",
                                "package_hash": "d" * 64,
                                "source_hash": "e" * 64,
                                "manifest_identity_hash": "f" * 64,
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            engine = self.load_engine(root)
            old_release_failure = self.old_failure()
            old_release_failure["params"]["metadata_preflight_observability"] = {
                "capability": capability,
                "worker_version": "V1.1.23.91",
                "package_hash": "a" * 64,
                "source_hash": "b" * 64,
                "manifest_identity_hash": "c" * 64,
            }
            old_release_failure["result_details"]["deterministic_validator_metadata"].update(
                {
                    "error_observation_schema_version": "deterministic_validator_metadata_failure_observation_v2",
                    "materialization_stage": "bundle_download",
                }
            )
            release_retry = engine.metadata_preflight_runtime_recovery_state(
                old_release_failure, {}, "discovery"
            )
            self.assertTrue(release_retry["dispatch_ready"])
            self.assertEqual(
                release_retry["metadata_preflight_observability"]["worker_version"],
                "V1.1.23.94",
            )
            self.assertNotEqual(
                release_retry["metadata_preflight_retry_cohort_id"],
                engine.retry_cohort_id(
                    old_release_failure["params"]["metadata_preflight_observability"]
                ),
            )

    def test_v88_marker_cannot_create_v90_stage_repair(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ledger = root / "14_ledgers"
            ledger.mkdir(parents=True)
            (ledger / "latest_node_state.json").write_text(
                json.dumps({"workers": {"local-01": {}}}), encoding="utf-8"
            )
            engine = self.load_engine(root)
            task = self.old_failure()
            task["params"]["metadata_preflight_observability"] = {
                "capability": "freqtrade_offline_market_metadata_failure_observability_v1123_88",
                "worker_version": "V1.1.23.89",
                "package_hash": "a" * 64,
                "source_hash": "b" * 64,
                "manifest_identity_hash": "c" * 64,
            }
            task["result_details"]["deterministic_validator_metadata"].update({
                "error_observation_schema_version": "deterministic_validator_metadata_failure_observation_v1",
                "materialization_stage": "bundle_download",
            })
            self.assertEqual(engine.metadata_preflight_materialization_stage(task), "")

    def test_initial_probe_cohort_is_singleton(self):
        with tempfile.TemporaryDirectory() as temp:
            engine = self.load_engine(Path(temp))
            marker = {
                "capability": "freqtrade_offline_market_metadata_failure_stage_observability_v1123_90",
                "worker_version": "V1.1.23.91",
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
