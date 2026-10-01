#!/usr/bin/env python3
import tempfile
from pathlib import Path

from local_worker_client import LocalWorker


def main():
    worker = LocalWorker.__new__(LocalWorker)
    calls = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        layout = {
            "data_path": root / "data",
            "config_path": root / "config.json",
        }
        (layout["data_path"] / "raw").mkdir(parents=True)
        data_file = layout["data_path"] / "raw" / "proof.zip"
        data_file.write_bytes(b"proof")
        worker._freqtrade_layout = lambda params: layout
        worker._ensure_freqtrade_dirs = lambda current: None
        worker._write_public_freqtrade_config = (
            lambda current, pairs, params: current["config_path"]
        )
        worker._probe_http_endpoint = lambda *args, **kwargs: {
            "ok": False,
            "skipped": True,
        }
        worker._vpn_status_probe = lambda: {"status": "not_detected"}
        worker._get_network_status = lambda: {"status": "test"}
        worker._recent_timerange = lambda days: "20250601-20260601"
        worker._base_freqtrade_checks = lambda current: {
            "no_exchange_key_confirmed": True,
            "no_dry_run_process": True,
            "no_live_process": True,
            "no_trade_process": True,
        }
        worker._download_binance_vision_klines = (
            lambda current, pair, timeframe, days, **kwargs: (
                calls.append(
                    {
                        "timeframe": timeframe,
                        "start": kwargs["historical_start_date"],
                        "end": kwargs["historical_end_date"],
                    }
                )
                or {
                    "endpoint_used": "test",
                    "sample_url_probes": [],
                    "success_count": 2,
                    "total_count": 2,
                    "records": [
                        {"date": kwargs["historical_start_date"], "ok": True},
                        {"date": kwargs["historical_end_date"], "ok": True},
                    ],
                    "data_files": [str(data_file)],
                    "first_candle_time": kwargs["historical_start_date"],
                    "last_candle_time": kwargs["historical_end_date"],
                }
            )
        )
        worker._convert_binance_vision_raw_to_freqtrade_json = (
            lambda current, pair, timeframe, market: {
                "ok": True,
                "first_candle_ms": 1,
                "last_candle_ms": 2,
                "converted_candles": 2,
                "target_path": str(root / f"{timeframe}.json"),
            }
        )
        worker._finalize_light_evidence = (
            lambda task_id, task_type, evidence, *args: evidence
        )
        evidence = worker._execute_freqtrade_download_sample_data(
            "backfill-test",
            {
                "pair": "BNB/USDT:USDT",
                "pairs": ["BNB/USDT:USDT"],
                "timeframe": "1h",
                "timeframes": ["1h", "4h"],
                "days": 547,
                "market_type": "futures",
                "endpoint_preference": "binance_vision",
                "backfill_mode": "historical_prepend",
                "historical_ranges": {
                    "1h": {
                        "start_date": "2025-06-01",
                        "end_date": "2025-12-22",
                    },
                    "4h": {
                        "start_date": "2025-05-15",
                        "end_date": "2026-04-21",
                    },
                },
            },
        )
    assert calls == [
        {"timeframe": "1h", "start": "2025-06-01", "end": "2025-12-22"},
        {"timeframe": "4h", "start": "2025-05-15", "end": "2026-04-21"},
    ]
    assert evidence["status_ok"] is True
    assert evidence["result_status"] == "success"
    assert evidence["backfill_complete"] is True
    assert evidence["expected_files"] == 4
    assert evidence["available_files"] == 4
    assert evidence["coverage_pct"] == 100.0
    assert all(not dates for dates in evidence["missing_dates"].values())
    assert len(evidence["coverage_fingerprint"]) == 64
    print("worker_backfill_dispatch: PASS")


if __name__ == "__main__":
    main()
