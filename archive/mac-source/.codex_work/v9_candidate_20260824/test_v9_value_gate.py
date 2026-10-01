from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import types
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock


HERE = Path(__file__).resolve().parent


def load_module(name: str, path: Path, stubs: dict[str, types.ModuleType]):
    for module_name, module in stubs.items():
        sys.modules[module_name] = module
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


jsonl = types.ModuleType("jsonl_safe_reader")
jsonl.read_jsonl_tail = lambda *args, **kwargs: {"records": []}
jsonl.iter_jsonl_stream = lambda *args, **kwargs: iter(())
dispatch = types.ModuleType("worker_dispatch_gate")
dispatch.evaluate_worker_dispatch = lambda *args, **kwargs: {}
ingestion = types.ModuleType("safe_task_ingestion")
ingestion.ingest_tasks = lambda *args, **kwargs: {}
topology = types.ModuleType("topology_policy")
topology.active_worker_nodes = lambda *args, **kwargs: ["local-01"]
topology.retired_worker_nodes = lambda *args, **kwargs: ["local-02"]

market = load_module(
    "v9_market_under_test",
    HERE / "v7_market_opportunity_engine.py",
    {
        "jsonl_safe_reader": jsonl,
        "worker_dispatch_gate": dispatch,
    },
)
daemon = load_module(
    "v9_daemon_under_test",
    HERE / "self_operating_daemon.py",
    {
        "jsonl_safe_reader": jsonl,
        "worker_dispatch_gate": dispatch,
        "safe_task_ingestion": ingestion,
        "topology_policy": topology,
    },
)


def archive_zip(symbol: str, day: str, prices: list[str]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        rows = ["open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore"]
        start_ms = int(
            datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()
            * 1000
        )
        for hour, price in enumerate(prices):
            timestamp_us = (start_ms + hour * 3_600_000) * 1000
            rows.append(
                f"{timestamp_us},{price},{price},{price},{price},0,0,0,0,0,0,0"
            )
        archive.writestr(f"{symbol}-1h-{day}.csv", "\n".join(rows) + "\n")
    return output.getvalue()


class HttpCircuitTests(unittest.TestCase):
    def test_retry_after_and_ban_body_are_bounded(self):
        now = datetime(2026, 8, 24, 12, 0, tzinfo=timezone.utc)
        retry = market.HttpFetchError(429, "limited", "", {"retry-after": "90"})
        self.assertEqual(
            retry.blocked_until_ms(now),
            int((now.timestamp() + 90) * 1000),
        )
        banned = market.HttpFetchError(
            418,
            '{"code":-1003,"msg":"IP banned until 1787588689893"}',
            "",
        )
        self.assertEqual(banned.blocked_until_ms(now), 1787588689893)

    def test_legacy_error_seeds_persisted_metric_circuit(self):
        now = datetime(2026, 8, 24, 12, 0, tzinfo=timezone.utc)
        state = {
            "fetched_at": now.isoformat(),
            "fetch_errors": [
                "BNB/USDT:USDT:basis:RuntimeError:http_418:"
                "IP banned until 1787588689893"
            ],
        }
        cooldowns = market.persisted_rate_limit_cooldowns(state, now)
        self.assertEqual(cooldowns["basis"]["status"], 418)
        self.assertEqual(cooldowns["basis"]["blocked_until_ms"], 1787588689893)

    def test_refresh_makes_zero_requests_to_open_metric_circuit(self):
        now = datetime(2026, 8, 24, 12, 0, tzinfo=timezone.utc)
        calls: list[str] = []

        def fake_stream(pair, symbol, metric, start_ms, end_ms, fetched_at):
            calls.append(metric)
            return [], [], None

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = root / "microstructure.jsonl"
            state_path = root / "state.json"
            lock_path = root / "state.lock"
            state_path.write_text(
                json.dumps({
                    "fetched_at": "2026-08-24T10:00:00+00:00",
                    "fetch_errors": [
                        "BNB/USDT:USDT:basis:RuntimeError:http_418:"
                        "IP banned until 1787588689893"
                    ],
                }),
                encoding="utf-8",
            )
            with mock.patch.object(market, "MICROSTRUCTURE_LEDGER_PATH", ledger), mock.patch.object(
                market, "MICROSTRUCTURE_STATE_PATH", state_path
            ), mock.patch.object(market, "MICROSTRUCTURE_LOCK_PATH", lock_path), mock.patch.object(
                market, "archive_repair_dates", return_value=[]
            ), mock.patch.object(
                market, "fetch_microstructure_stream", side_effect=fake_stream
            ):
                state = market.refresh_microstructure_history(now, force=True)
        self.assertNotIn("basis", calls)
        self.assertEqual(calls.count("open_interest"), 3)
        self.assertEqual(calls.count("taker_buy_sell"), 3)
        self.assertEqual(len(state["network_deferred"]), 3)


class ArchiveEquivalenceTests(unittest.TestCase):
    def test_checksum_archive_produces_same_basis_payload_contract(self):
        day = datetime(2026, 8, 23, tzinfo=timezone.utc)
        futures_zip = archive_zip("BNBUSDT", "2026-08-23", ["100.00"] * 24)
        index_zip = archive_zip("BNBUSDT", "2026-08-23", ["99.90000000"] * 24)
        mapping: dict[str, bytes] = {}
        for category, content in (
            ("klines", futures_zip),
            ("indexPriceKlines", index_zip),
        ):
            url = market.archive_object_url(category, "BNBUSDT", day)
            digest = hashlib.sha256(content).hexdigest()
            mapping[url] = content
            mapping[url + ".CHECKSUM"] = f"{digest}  file.zip\n".encode()
        with mock.patch.object(market, "fetch_bytes", side_effect=mapping.__getitem__):
            rows, lineage = market.archive_basis_rows(
                "BNB/USDT:USDT",
                "BNBUSDT",
                day,
                "2026-08-24T12:00:00+00:00",
            )
        self.assertEqual(len(rows), 24)
        self.assertEqual(lineage["derived_rows"], 24)
        self.assertEqual(
            rows[0]["values"],
            {
                "indexPrice": "99.90000000",
                "futuresPrice": "100.00",
                "basis": "0.10000000",
                "basisRate": "0.0010",
                "annualizedBasisRate": "",
                "contractType": "PERPETUAL",
            },
        )
        self.assertTrue(rows[0]["source_archive_lineage"]["futures_kline"]["sha256"])

    def test_missing_closed_day_is_appended_with_archive_lineage(self):
        now = datetime(2026, 8, 24, 12, 0, tzinfo=timezone.utc)
        day = datetime(2026, 8, 23, tzinfo=timezone.utc)
        futures_zip = archive_zip("BNBUSDT", "2026-08-23", ["100.00"] * 24)
        index_zip = archive_zip("BNBUSDT", "2026-08-23", ["99.90000000"] * 24)
        mapping: dict[str, bytes] = {}
        for category, content in (
            ("klines", futures_zip),
            ("indexPriceKlines", index_zip),
        ):
            url = market.archive_object_url(category, "BNBUSDT", day)
            digest = hashlib.sha256(content).hexdigest()
            mapping[url] = content
            mapping[url + ".CHECKSUM"] = f"{digest}  file.zip\n".encode()
        with mock.patch.object(market, "fetch_bytes", side_effect=mapping.__getitem__):
            rows, lineage = market.archive_basis_rows(
                "BNB/USDT:USDT",
                "BNBUSDT",
                day,
                now.isoformat(),
            )
        by_pair = {
            "BNB/USDT:USDT": (rows, lineage),
            "BTC/USDT:USDT": ([], {"pair": "BTC/USDT:USDT"}),
            "ETH/USDT:USDT": ([], {"pair": "ETH/USDT:USDT"}),
        }

        def fake_archive(pair, symbol, archive_day, fetched_at):
            return by_pair[pair]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = root / "microstructure.jsonl"
            state_path = root / "state.json"
            lock_path = root / "state.lock"
            with mock.patch.object(market, "MICROSTRUCTURE_LEDGER_PATH", ledger), mock.patch.object(
                market, "MICROSTRUCTURE_STATE_PATH", state_path
            ), mock.patch.object(market, "MICROSTRUCTURE_LOCK_PATH", lock_path), mock.patch.object(
                market, "archive_repair_dates", return_value=[day]
            ), mock.patch.object(
                market, "archive_basis_rows", side_effect=fake_archive
            ), mock.patch.object(
                market,
                "fetch_microstructure_stream",
                return_value=([], [], None),
            ):
                state = market.refresh_microstructure_history(now, force=True)
            appended = [json.loads(line) for line in ledger.read_text().splitlines()]
        self.assertEqual(state["append_count"], 24)
        self.assertEqual(len(appended), 24)
        self.assertEqual(
            appended[0]["source_archive_lineage"]["futures_kline"]["sha256"],
            lineage["futures_kline"]["sha256"],
        )


class ValueAdmissionTests(unittest.TestCase):
    def test_healthy_sample_wait_emits_no_synthetic_maintenance_task(self):
        status = {
            "workers": {
                "local-01": {
                    "heartbeat_ok": True,
                    "current_task": "",
                    "dispatch_blockers": [],
                    "capabilities": list(daemon.DAEMON_MAINTENANCE_TASK_TYPES),
                }
            },
            "freshness_alert": {
                "checks": {
                    "local-01": {"status": "stale", "age_hours": 12.0}
                }
            },
        }

        def read_json(path, default=None):
            if path == daemon.V81_INFORMATION_GAIN_LATEST:
                return {"status": "ORTHOGONAL_SAMPLE_WAIT"}
            return {} if default is None else default

        state: dict[str, object] = {}
        with mock.patch.object(daemon, "read_json", side_effect=read_json), mock.patch.object(
            daemon, "active_root_supports_task_owner_contract", return_value=True
        ):
            candidates = daemon.candidate_tasks(status, state)
        self.assertEqual(candidates, [])
        self.assertEqual(
            state["value_admission_gate"]["decision"],
            "NO_DAEMON_MAINTENANCE_TASK_EXPECTED",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
