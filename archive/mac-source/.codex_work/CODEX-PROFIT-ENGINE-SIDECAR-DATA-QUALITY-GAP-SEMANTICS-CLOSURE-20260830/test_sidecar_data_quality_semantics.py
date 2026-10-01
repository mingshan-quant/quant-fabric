#!/usr/bin/env python3
"""Offline adversarial tests for the v2 sidecar data-quality contract."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from deterministic_hypothesis_dsl import render_strategy_source, validate_execution_contract
from local_worker_client import LocalWorker
from strategy_family_candidate_engine import stage_state


FIELDS = [
    "sum_open_interest",
    "sum_open_interest_value",
    "sum_taker_long_short_vol_ratio",
]


class DownloadHarness:
    def __init__(self, archive: Path) -> None:
        self.archive = archive

    def _download_checked_archive(self, url: str, _destination: Path) -> dict:
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        return {
            "ok": True,
            "url": url,
            "local_path": str(self.archive),
            "official_sha256": digest,
            "actual_sha256": digest,
        }


def make_archive(path: Path, *, missing: set[int] | None = None, conflict: set[int] | None = None) -> None:
    missing = missing or set()
    conflict = conflict or set()
    start = datetime(2026, 8, 12, tzinfo=timezone.utc)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["create_time", *FIELDS])
    writer.writeheader()
    for index in range(24 * 12):
        timestamp = start + timedelta(minutes=5 * index)
        timestamp_ms = int(timestamp.timestamp() * 1000)
        if timestamp_ms in missing:
            continue
        row = {
            "create_time": timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            "sum_open_interest": str(1000 + index),
            "sum_open_interest_value": str(100000 + index),
            "sum_taker_long_short_vol_ratio": "1.0",
        }
        writer.writerow(row)
        if timestamp_ms in conflict:
            row["sum_open_interest_value"] = str(200000 + index)
            writer.writerow(row)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("BNBUSDT-metrics-2026-08-12.csv", buffer.getvalue())


def spec(policy: str = "strict_fail_closed") -> dict:
    value = {
        "feature_id": "binance_usdm_daily_metrics",
        "source": "binance_vision_usdm_daily_metrics",
        "symbol": "BNBUSDT",
        "source_period": "5m",
        "output_period": "1h",
        "fields": FIELDS,
        "aggregation": "last_complete_bucket",
        "availability_lag_buckets": 1,
        "checksum_required": True,
        "continuity_required": True,
        "start_date": "2026-08-12",
        "end_date": "2026-08-13",
        "gap_policy": policy,
    }
    if policy == "exclude_incomplete_bucket":
        value["data_quality_schema_version"] = "feature_sidecar_data_quality_v2"
    return value


class SidecarDataQualityTests(unittest.TestCase):
    def build(self, archive: Path, policy: str, output: Path) -> dict:
        return LocalWorker._prepare_binance_metrics_sidecar(
            DownloadHarness(archive), {"data_path": output / "data"}, spec(policy), output
        )

    def test_missing_consumed_observation_is_excluded_only_under_v2_policy(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            missing = int(datetime(2026, 8, 12, 11, 55, tzinfo=timezone.utc).timestamp() * 1000)
            archive = root / "metrics.zip"
            make_archive(archive, missing={missing})
            strict = self.build(archive, "strict_fail_closed", root / "strict")
            excluded = self.build(archive, "exclude_incomplete_bucket", root / "excluded")
            self.assertFalse(strict["ok"])
            self.assertTrue(excluded["ok"])
            self.assertEqual(excluded["record_count"], 23)
            self.assertEqual(excluded["excluded_output_bucket_count"], 1)
            item = excluded["excluded_output_buckets"][0]
            self.assertEqual(item["timestamp_ms"], int(datetime(2026, 8, 12, 11, tzinfo=timezone.utc).timestamp() * 1000))
            self.assertEqual(item["reason"], "missing_consumed_source_observation")
            payload = json.loads(Path(excluded["sidecar_path"]).read_text(encoding="utf-8"))
            self.assertEqual(payload["schema_version"], "quant_fabric_feature_sidecar_v2")
            self.assertEqual(payload["data_quality"]["missing_value_policy"], "not_materialized_no_fill")
            self.assertTrue(payload["data_quality"]["all_expected_buckets_accounted"])

    def test_unconsumed_gap_never_fills_or_excludes_an_unaffected_bucket(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            missing = int(datetime(2026, 8, 12, 11, 50, tzinfo=timezone.utc).timestamp() * 1000)
            archive = root / "metrics.zip"
            make_archive(archive, missing={missing})
            result = self.build(archive, "exclude_incomplete_bucket", root / "run")
            self.assertTrue(result["ok"])
            self.assertEqual(result["record_count"], 24)
            self.assertEqual(result["excluded_output_bucket_count"], 0)
            self.assertIn("source_grid_gap_not_consumed_by_last_complete_bucket", result["source_quality_warnings"])

    def test_conflicting_consumed_observation_is_never_used(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            conflict = int(datetime(2026, 8, 12, 11, 55, tzinfo=timezone.utc).timestamp() * 1000)
            archive = root / "metrics.zip"
            make_archive(archive, conflict={conflict})
            result = self.build(archive, "exclude_incomplete_bucket", root / "run")
            self.assertTrue(result["ok"])
            self.assertEqual(result["excluded_output_bucket_count"], 1)
            self.assertEqual(result["excluded_output_buckets"][0]["reason"], "conflicting_consumed_source_observation")
            self.assertEqual(result["record_count"], 23)

    def test_policy_is_deterministic_and_unknown_policy_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            missing = int(datetime(2026, 8, 12, 11, 55, tzinfo=timezone.utc).timestamp() * 1000)
            archive = root / "metrics.zip"
            make_archive(archive, missing={missing})
            first = self.build(archive, "exclude_incomplete_bucket", root / "first")
            second = self.build(archive, "exclude_incomplete_bucket", root / "second")
            self.assertEqual(first["canonical_rows_sha256"], second["canonical_rows_sha256"])
            self.assertEqual(first["exclusion_manifest_sha256"], second["exclusion_manifest_sha256"])
            rejected = self.build(archive, "silently_fill", root / "rejected")
            self.assertFalse(rejected["ok"])
            self.assertIn("gap_policy_invalid", rejected["errors"])

    def test_dsl_v2_requires_and_renders_explicit_no_fill(self) -> None:
        registry = json.loads(
            (Path(__file__).parent / "research_mechanism_registry_v1.json").read_text(encoding="utf-8")
        )
        contract = registry["alphas"]["funding_oi_price_divergence"]["execution_contract"]
        normalized = validate_execution_contract(contract)
        source = render_strategy_source("DataQualityContractProbe", normalized)
        self.assertIn("fill_method=None", source)
        legacy = json.loads(json.dumps(normalized))
        legacy["schema_version"] = "deterministic_hypothesis_dsl_v1"
        legacy["runtime_inputs"].pop("data_quality", None)
        legacy_source = render_strategy_source("LegacyDataQualityContractProbe", legacy)
        self.assertIn('fill_method="pad"', legacy_source)

    def test_quality_contract_revision_does_not_reuse_prior_failure(self) -> None:
        candidate_id = "data-quality-revision-probe"
        old_contract_sha = "old-contract"
        task = {
            "task_id": "prior-feature-sidecar-failure",
            "status": "failed",
            "failure_reason": "feature_sidecar_not_ready",
            "params": {
                "candidate_id": candidate_id,
                "strategy_file_sha256": "strategy-sha",
                "strategy_contract_sha256": old_contract_sha,
                "timerange": "20260801-20260802",
            },
            "result_details": {
                "feature_sidecar_preparation": {
                    "required": True,
                    "sidecars": [{
                        "ok": False,
                        "feature_id": "probe",
                        "archive_results": [],
                    }],
                },
            },
        }
        revised = {
            "candidate_id": candidate_id,
            "hot_asset": "BNB/USDT:USDT",
            "artifact_sha256_actual": "strategy-sha",
            "generated_by": "research_opportunity_compiler_v1",
            "windows": {"discovery": "20260801-20260802"},
            "contract_sha256_actual": "new-contract",
            "supersedes_contract_sha256": old_contract_sha,
            "execution_contract_revision_reason": (
                "outcome_blind_sidecar_data_quality_contract_upgrade_v2"
            ),
            "loadable_contract": True,
        }
        state = stage_state(
            revised, {(candidate_id, "discovery"): task}, {}, []
        )
        self.assertEqual(state["stage"], "DISCOVERY_READY")
        compatible = dict(revised)
        compatible["execution_contract_revision_reason"] = (
            "active_topology_retired_worker_migration"
        )
        blocked = stage_state(
            compatible, {(candidate_id, "discovery"): task}, {}, []
        )
        self.assertEqual(
            blocked["stage"], "DISCOVERY_DATA_CONTRACT_BLOCKED_ENGINEERING_REPAIR"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
