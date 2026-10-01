#!/usr/bin/env python3
"""Focused contract tests for Hub-produced offline validator metadata."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


SOURCE_DIR = Path(__file__).resolve().parents[1] / "metadata_source"


def canonical_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")


class MetadataArtifactProducerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ("09_configs", "11_packages/strategy_family_candidates", "14_ledgers", "04_reports/raw"):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        self.raw_path = self.root / "04_reports/raw/exchangeinfo.json"
        self.raw = {
            "timezone": "UTC",
            "symbols": [{"symbol": "BTCUSDT", "status": "TRADING", "contractType": "PERPETUAL"}],
        }
        self.write_raw()
        self.candidate_path = self.root / "11_packages/strategy_family_candidates/btc_fixture.contract.json"
        self.candidate = {
            "candidate_id": "btc_fixture",
            "market_type": "futures",
            "execution_asset": "BTC/USDT:USDT",
            "data_requirements": {"execution_pairs": ["BTC/USDT:USDT"]},
        }
        self.candidate_path.write_bytes(canonical_bytes(self.candidate))
        self.write_registry()
        self.write_source_registry()
        self.write_runtime_result()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write_raw(self) -> None:
        self.raw_path.write_bytes(canonical_bytes(self.raw))

    def write_registry(self) -> None:
        payload = {
            "schema_version": "deterministic_validator_metadata_contract_registry_v1",
            "contract_hash_algorithm": "sha256_canonical_json_utf8_sort_keys_compact_v1",
            "entries": [],
        }
        (self.root / "11_packages/deterministic_validator_metadata_contract_registry_v1.json").write_bytes(canonical_bytes(payload))

    def write_source_registry(self) -> None:
        raw_sha = hashlib.sha256(self.raw_path.read_bytes()).hexdigest()
        payload = {
            "schema_version": "deterministic_validator_metadata_source_registry_v1",
            "active_source_id": "fixture-source",
            "sources": [{
                "source_id": "fixture-source",
                "exchange": "binanceusdm",
                "source_url": "https://fapi.binance.com/fapi/v1/exchangeInfo",
                "raw_artifact_path": "04_reports/raw/exchangeinfo.json",
                "raw_exchange_info_sha256": raw_sha,
                "raw_exchange_info_schema": "binance_usdm_exchange_info_snapshot_v1",
                "observed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "max_age_seconds": 86400,
                "minimum_refresh_interval_seconds": 3600,
                "refresh_policy": "hub_guarded_when_stale_and_active_candidate_requires_metadata_v1",
                "historical_truth": False,
                "snapshot_semantic_class": "AS_OF_AUTHORITATIVE_SNAPSHOT",
                "producer": "test",
            }],
        }
        (self.root / "09_configs/deterministic_validator_metadata_source_registry_v1.json").write_bytes(canonical_bytes(payload))

    def write_runtime_result(self) -> None:
        row = {
            "task_id": "worker-fixture",
            "result_id": "result:fixture",
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "details": {
                "freqtrade_client_version": "freqtrade-client 2026.8",
                "freqtrade_version": "CCXT Version:\t\t4.5.76\nFreqtrade Version:\tfreqtrade 2026.8",
            },
        }
        (self.root / "14_ledgers/results.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")

    def producer(self):
        previous_root = os.environ.get("QF_ROOT")
        os.environ["QF_ROOT"] = str(self.root)
        sys.path.insert(0, str(SOURCE_DIR))
        sys.modules.pop("deterministic_validator_metadata_artifact_producer", None)
        module = importlib.import_module("deterministic_validator_metadata_artifact_producer")
        if previous_root is None:
            self.addCleanup(os.environ.pop, "QF_ROOT", None)
        else:
            self.addCleanup(os.environ.__setitem__, "QF_ROOT", previous_root)
        return module

    def rows(self, candidate_id: str = "btc_fixture") -> list[dict[str, object]]:
        return [{
            "candidate_id": candidate_id,
            "loadable_contract": True,
            "market_type": "futures",
            "execution_asset": "BTC/USDT:USDT",
            "candidate_stage": "discovery",
            "stage": "DISCOVERY_METADATA_ARTIFACT_SUPPLY_REQUIRED",
            "contract_path": "11_packages/strategy_family_candidates/btc_fixture.contract.json",
        }]

    def test_publish_is_content_addressed_and_idempotent(self) -> None:
        producer = self.producer()
        first = producer.run(candidate_rows=self.rows(), write=True)
        self.assertEqual(first["status"], "OK")
        self.assertEqual(first["published_count"], 1)
        registry_path = self.root / "11_packages/deterministic_validator_metadata_contract_registry_v1.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        contract = registry["entries"][0]["execution_contract"]
        bundle = self.root / "11_packages" / contract["bundle_filename"]
        self.assertTrue(bundle.is_file())
        self.assertEqual(hashlib.sha256(bundle.read_bytes()).hexdigest(), contract["bundle_sha256"])
        self.assertEqual(contract["bundle_filename"], f"validator_metadata_bundle_v1_{contract['bundle_sha256']}.json")
        self.assertNotIn("runtime_evidence", contract)
        self.assertEqual(producer.run(candidate_rows=self.rows(), write=True)["unchanged_count"], 1)

    def test_source_mutation_fails_closed(self) -> None:
        producer = self.producer()
        self.raw["symbols"].append({"symbol": "ETHUSDT"})
        self.write_raw()
        result = producer.run(candidate_rows=self.rows(), write=True)
        self.assertEqual(result["status"], "FAIL_CLOSED")
        self.assertEqual(result["reason"], "source_raw_artifact_hash_mismatch")

    def test_missing_symbol_fails_closed_without_registry_write(self) -> None:
        producer = self.producer()
        self.candidate["candidate_id"] = "eth_fixture"
        self.candidate["execution_asset"] = "ETH/USDT:USDT"
        self.candidate["data_requirements"] = {"execution_pairs": ["ETH/USDT:USDT"]}
        self.candidate_path.write_bytes(canonical_bytes(self.candidate))
        result = producer.run(candidate_rows=self.rows("eth_fixture"), write=True)
        self.assertEqual(result["status"], "FAIL_CLOSED")
        self.assertIn("source_missing_required_symbol", result["decisions"][0]["reason"])
        registry = json.loads((self.root / "11_packages/deterministic_validator_metadata_contract_registry_v1.json").read_text())
        self.assertEqual(registry["entries"], [])


if __name__ == "__main__":
    unittest.main()
