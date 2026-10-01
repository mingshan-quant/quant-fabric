#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import importlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


REMOTE = Path(__file__).parent / "remote"
sys.path.insert(0, str(REMOTE))


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")


def append_jsonl(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(value, ensure_ascii=False) + "\n")


def coverage_payload(pair: str, task_id: str) -> dict:
    return {
        "task_id": task_id,
        "pair": pair,
        "status_ok": True,
        "result_status": "success",
        "market_type": "futures",
        "no_trading_started": True,
        "backfill_complete": True,
        "historical_ranges": {
            "1h": {"start_date": "2025-05-15", "end_date": "2026-07-16"}
        },
        "freqtrade_data_conversions": {
            "1h": {
                "ok": True,
                "first_candle_ms": 1747267200000,
                "last_candle_ms": 1784242800000,
            }
        },
        "binance_vision_download": {
            "source_trust": "official_public_binance_vision"
        },
    }


def test_durable_coverage_proof() -> None:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        os.environ["QF_ROOT"] = str(root)
        os.environ["V7_NOW"] = "2026-07-18T12:00:00+00:00"
        module = importlib.import_module("v7_market_opportunity_engine")
        module = importlib.reload(module)
        write_json(
            root / "00_root_seed/current_root_package.json",
            {"current_root_package_version": "V7.0-R2-20260714"},
        )
        symbols = {}
        for pair in module.UNIVERSE:
            symbols[pair] = {
                "identity_ok": True,
                "current_market_metrics": {"mark_price": "1"},
            }
        write_json(
            root / "04_reports/binance_usdm_market_capability_v7.json",
            {"symbols": symbols},
        )
        append_jsonl(
            root / "14_ledgers/execution_quality_ledger.jsonl",
            {
                "pair": "BNB/USDT:USDT",
                "net_pnl": -1,
                "profit_factor": 0.8,
                "timestamp": "2026-07-18T00:00:00+00:00",
            },
        )
        append_jsonl(
            root / "14_ledgers/heartbeats.jsonl",
            {
                "node_id": "local-02",
                "timestamp": "2026-07-18T11:59:30+00:00",
                "status": "idle",
                "current_task": "",
                "capabilities": [
                    "freqtrade_download_sample_data",
                    "binance_vision_public_data_v1123_35",
                ],
            },
        )
        for symbol in ("BTC", "ETH"):
            pair = f"{symbol}/USDT:USDT"
            task_id = f"coverage-{symbol.lower()}"
            payload = coverage_payload(pair, task_id)
            content = (json.dumps(payload) + "\n").encode()
            stored_as = f"{symbol.lower()}-coverage.json"
            evidence_path = root / "03_evidence/inbox" / stored_as
            evidence_path.parent.mkdir(parents=True, exist_ok=True)
            evidence_path.write_bytes(content)
            append_jsonl(
                root / "14_ledgers/evidence_index.jsonl",
                {
                    "event": "evidence_upload",
                    "task_id": task_id,
                    "evidence_type": "freqtrade_download_sample_data",
                    "stored_as": stored_as,
                    "content_sha256": hashlib.sha256(content).hexdigest(),
                    "timestamp": "2026-07-18T00:00:30+00:00",
                },
            )
        state = module.build_state(
            datetime(2026, 7, 18, 12, tzinfo=timezone.utc),
            refresh_market=False,
        )
        assert state["data_proof_registry"]["proof_count"] == 2
        assert state["research_input_state"]["cross_asset_ohlcv_1h"]["ready"] is True
        assert state["candidate_count"] == 0
        for pair in ("BTC/USDT:USDT", "ETH/USDT:USDT"):
            coverage = state["asset_roles"][pair]["data_coverage"]
            assert coverage["requested_window_ready"] is True
            assert coverage["proof_source"] == "hash_pinned_evidence_index_and_inbox"


def test_conditional_beta_artifact() -> None:
    proposer = importlib.import_module("strategy_family_proposer")
    frontend = importlib.import_module("strategy_research_frontend")
    state = {
        "research_input_state": {
            "cross_asset_ohlcv_1h": {"ready": True},
            "bnb_ohlcv_1h": {"ready": True},
        }
    }
    rows = proposer.mechanism_blueprints(state)
    blueprint = next(
        row for row in rows
        if row["mechanism_id"] == "conditional_beta_break_continuation_v1"
    )
    recipe = dict(blueprint)
    recipe["orthogonality_score"] = 1.0
    source = frontend.render_mechanism_spec_v2(recipe)
    compile(source, blueprint["artifact_file"], "exec")
    assert "class BNBConditionalBetaBreakContinuationV1" in source
    assert "beta_shift_z" in source


def test_daemon_builder_does_not_append_directly() -> None:
    daemon = importlib.import_module("self_operating_daemon")
    with tempfile.TemporaryDirectory() as raw:
        daemon.TASKS = Path(raw) / "tasks.jsonl"
        candidate = {
            "signature": "qf:test",
            "slug": "doctor",
            "node": "local-01",
            "task_type": "freqtrade_basic_doctor",
            "mode": "light",
            "task_layer": "repair_task",
            "source_dimension": "stability",
            "source_metric": "worker_health",
            "trigger_reason": "test",
            "expected_evidence": ["doctor"],
            "expected_score_delta": {"stability": 0.1},
            "params": {"priority": 5},
        }
        record = daemon.create_task(candidate, {}, "test-generation")
        assert record and record["task_id"]
        assert not daemon.TASKS.exists()


if __name__ == "__main__":
    test_durable_coverage_proof()
    test_conditional_beta_artifact()
    test_daemon_builder_does_not_append_directly()
    print("PASS")
