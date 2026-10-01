"""Offline Builder regression tests, not runtime or independent acceptance.

Only selected candidate AST definitions and stdlib imports are executed. Network
entry points are denied, the shared guard is synthetic, and ledger/state writes
go to an in-memory fixture. The production lock uses a temporary local directory.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit


SOURCE_PATH = Path(__file__).resolve().parents[1] / "candidate/v7_market_opportunity_engine.py"
SOURCE_TEXT = SOURCE_PATH.read_text(encoding="utf-8")
SOURCE_SHA256 = hashlib.sha256(SOURCE_TEXT.encode()).hexdigest()
HOUR_MS = 3_600_000
DAY_MS = 24 * HOUR_MS
NOW = datetime(2026, 9, 9, 10, 37, 23, 456000, tzinfo=timezone.utc)
END_MS = int(NOW.timestamp() * 1000)
CURRENT_HOUR_MS = END_MS // HOUR_MS * HOUR_MS
METRICS = ("open_interest", "taker_buy_sell", "basis")
PAIR = "BNB/USDT:USDT"
OBSERVATION_EVENTS = {
    "usdm_microstructure_observation_v1", "usdm_microstructure_correction_v1"
}


def forbidden_external_call(*args, **kwargs):
    raise AssertionError("offline harness forbids external I/O")


class SyntheticGuardError(RuntimeError):
    def __init__(self, status=None, *, now=NOW):
        super().__init__("synthetic fixture failure")
        self.status = status
        self.body = "synthetic HTTP error" if status is not None else ""
        self.reason = "fixture_guard_budget" if status is None else "fixture_http_error"
        self.headers = {"retry-after": "120"} if status in {418, 429} else {}
        self.retry_at_ms = int((now + timedelta(seconds=120)).timestamp() * 1000)
        self.category = "FIXTURE_BUDGET" if status is None else "FIXTURE_HTTP"
        self.response_observed = status is not None
        self.scope = "offline_fixture"
        self.endpoint_family = "basis"


def load_engine():
    """Load a frozen source snapshot; never import the production module."""
    tree = ast.parse(SOURCE_TEXT, filename=str(SOURCE_PATH))
    boundaries = {
        "read_json", "existing_microstructure_rows", "append_jsonl_locked",
        "atomic_write_json", "archive_repair_dates", "archive_basis_rows",
        "now_utc", "guarded_fetch_json", "guarded_fetch_bytes", "read_jsonl_tail",
        "MICROSTRUCTURE_LEDGER_PATH", "MICROSTRUCTURE_STATE_PATH",
        "MICROSTRUCTURE_LOCK_PATH",
    }
    definitions = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            definitions[node.name] = node
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    definitions[target.id] = node
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            definitions[node.target.id] = node
    roots = {
        "microstructure_fetch_start", "microstructure_streams",
        "fetch_microstructure_stream", "refresh_microstructure_history",
        "normalize_microstructure_row", "queue_microstructure_row",
    }
    missing = roots - definitions.keys()
    if missing:
        raise AssertionError(f"candidate helper contract missing: {sorted(missing)}")
    pending = list(roots)
    selected = set()
    while pending:
        name = pending.pop()
        if name in selected or name in boundaries or name not in definitions:
            continue
        selected.add(name)
        node = definitions[name]
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            if any(isinstance(child, (ast.Call, ast.Attribute)) for child in ast.walk(node)):
                raise AssertionError(f"unapproved top-level initializer: {name}")
        pending.extend(
            child.id for child in ast.walk(node)
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
        )
    selected_nodes = {id(definitions[name]) for name in selected}
    body = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            if all(alias.name.split(".")[0] in sys.stdlib_module_names for alias in node.names):
                body.append(node)
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split(".")[0] in sys.stdlib_module_names:
                body.append(node)
        elif id(node) in selected_nodes:
            body.append(node)
    namespace = {name: forbidden_external_call for name in boundaries}
    namespace.update({"__name__": "offline_candidate", "GuardedRequestError": SyntheticGuardError})
    exec(compile(ast.Module(body=body, type_ignores=[]), str(SOURCE_PATH), "exec"), namespace)
    return namespace


def payload(timestamp_ms):
    return {
        "timestamp": timestamp_ms,
        "sumOpenInterest": "100", "sumOpenInterestValue": "200",
        "CMCCirculatingSupply": "300", "buySellRatio": "1",
        "buyVol": "10", "sellVol": "10", "indexPrice": "100",
        "futuresPrice": "101", "basis": "1", "basisRate": "0.0100",
        "annualizedBasisRate": "0", "contractType": "PERPETUAL",
    }


def timestamp_rows(timestamps, *, pair=PAIR, metric="basis"):
    return [
        {"pair": pair, "metric": metric, "period": "1h", "timestamp_ms": value}
        for value in timestamps
    ]


class MemoryLedger:
    def __init__(self, rows=()):
        self.rows = copy.deepcopy(list(rows))
        self.state = {}

    def observations(self):
        return copy.deepcopy([
            row for row in self.rows if row.get("event") in OBSERVATION_EVENTS
        ])

    def append(self, path, rows):
        self.rows.extend(copy.deepcopy(rows))
        return len(rows)

    def save_state(self, path, state):
        self.state = copy.deepcopy(state)

    def serialized_restart(self):
        restored = MemoryLedger(json.loads(json.dumps(self.rows)))
        restored.state = json.loads(json.dumps(self.state))
        return restored


class ThreeRequestBasisGuard:
    """Three admitted basis requests per synthetic refresh, shared by assets."""
    def __init__(self, engine, now):
        self.now = now
        self.now_ms = int(now.timestamp() * 1000)
        self.current_hour = self.now_ms // HOUR_MS * HOUR_MS
        self.calls = []
        self.basis_admitted = 0
        self.endpoint_metrics = {
            urlsplit(engine[constant]).path: metric
            for constant, metric in (
                ("OPEN_INTEREST_HISTORY_URL", "open_interest"),
                ("TAKER_BUY_SELL_URL", "taker_buy_sell"),
                ("BASIS_HISTORY_URL", "basis"),
            )
        }

    def __call__(self, url, **kwargs):
        parsed = urlsplit(url)
        query = parse_qs(parsed.query)
        metric = self.endpoint_metrics[parsed.path]
        symbol = (query.get("pair") or query.get("symbol"))[0]
        start, end = int(query["startTime"][0]), int(query["endTime"][0])
        admitted = metric != "basis" or self.basis_admitted < 3
        self.calls.append({
            "symbol": symbol, "metric": metric, "start": start, "end": end,
            "admitted": admitted, "limit": int(query["limit"][0]), "kwargs": kwargs,
        })
        if not admitted:
            raise SyntheticGuardError(now=self.now)
        if metric == "basis":
            self.basis_admitted += 1
        latest = self.current_hour if metric == "open_interest" else self.current_hour - HOUR_MS
        first = (start + HOUR_MS - 1) // HOUR_MS * HOUR_MS
        return [payload(ts) for ts in range(first, min(end, latest) + 1, HOUR_MS)]


class OfflineCase(unittest.TestCase):
    def setUp(self):
        self.network_mocks = []
        for target in (
            "urllib.request.urlopen", "socket.create_connection",
            "socket.socket.connect", "socket.socket.connect_ex", "socket.getaddrinfo",
        ):
            patcher = mock.patch(target, side_effect=forbidden_external_call)
            self.network_mocks.append(patcher.start())
            self.addCleanup(patcher.stop)
        self.engine = load_engine()
        self.tempdir = tempfile.TemporaryDirectory(prefix="qf-offline-microstructure-")
        self.addCleanup(self.tempdir.cleanup)

    def tearDown(self):
        for network_mock in self.network_mocks:
            network_mock.assert_not_called()

    def cursor(self, rows, *, pair=PAIR, metric="basis", end_ms=END_MS, start_ms=None):
        if start_ms is None:
            start_ms = end_ms - 29 * DAY_MS
        return self.engine["microstructure_fetch_start"](rows, pair, metric, start_ms, end_ms)

    def stream(self, rows, *, pair=PAIR, metric="basis", now=NOW):
        key = self.engine["microstructure_stream_key"](pair, metric)
        return self.engine["microstructure_streams"](rows, now)[key]

    def closed_history(self, *, days=40, metric="basis"):
        return timestamp_rows(range(CURRENT_HOUR_MS - days * DAY_MS, CURRENT_HOUR_MS, HOUR_MS), metric=metric)

    def normalized_history(self, *, latest_ms, days=40, hole=None):
        result = []
        for pair, symbol in self.engine["UNIVERSE"].items():
            for metric in METRICS:
                endpoint, _ = self.engine["metric_endpoint"](metric, symbol)
                for ts in range(CURRENT_HOUR_MS - days * DAY_MS, latest_ms + 1, HOUR_MS):
                    if hole and hole[0] <= ts < hole[1]:
                        continue
                    result.append(self.engine["normalize_microstructure_row"](
                        pair, symbol, metric, payload(ts), NOW.isoformat(), endpoint
                    ))
        return result

    def attach_store(self, store, now):
        directory = Path(self.tempdir.name)
        self.engine.update({
            "MICROSTRUCTURE_LEDGER_PATH": directory / "fixture.jsonl",
            "MICROSTRUCTURE_STATE_PATH": directory / "fixture-state.json",
            "MICROSTRUCTURE_LOCK_PATH": directory / "fixture.lock",
            "read_json": lambda path, default=None: copy.deepcopy(store.state),
            "existing_microstructure_rows": store.observations,
            "append_jsonl_locked": store.append,
            "atomic_write_json": store.save_state,
            "archive_repair_dates": lambda now: [],
            "now_utc": lambda: now,
        })

    def refresh(self, store, now, guard):
        self.attach_store(store, now)
        self.engine["guarded_fetch_json"] = guard
        return self.engine["refresh_microstructure_history"](now, write=True, force=True)


class CursorTests(OfflineCase):
    def test_empty_stream_uses_exact_retention_start(self):
        for end in (END_MS, CURRENT_HOUR_MS):
            with self.subTest(end=end):
                self.assertEqual(self.cursor([], end_ms=end), end - 29 * DAY_MS)

    def test_stale_stream_resumes_at_tail_plus_one_despite_not_ready(self):
        tail = CURRENT_HOUR_MS - 26 * HOUR_MS
        rows = timestamp_rows(range(CURRENT_HOUR_MS - 40 * DAY_MS, tail + 1, HOUR_MS))
        self.assertFalse(self.stream(rows)["research_input_ready"])
        self.assertEqual(self.cursor(rows), tail + 1)

    def test_short_history_advances_without_waiting_for_research_span(self):
        for age in (2, 26):
            with self.subTest(age=age):
                tail = CURRENT_HOUR_MS - age * HOUR_MS
                rows = timestamp_rows(range(tail - DAY_MS, tail + 1, HOUR_MS))
                self.assertFalse(self.stream(rows)["research_input_ready"])
                self.assertEqual(self.cursor(rows), tail + 1)

    def test_internal_holes_never_rewind_acquisition(self):
        hole = (CURRENT_HOUR_MS - 12 * DAY_MS, CURRENT_HOUR_MS - 9 * DAY_MS)
        rows = [row for row in self.closed_history() if not hole[0] <= row["timestamp_ms"] < hole[1]]
        self.assertFalse(self.stream(rows)["research_input_ready"])
        self.assertEqual(self.cursor(rows), CURRENT_HOUR_MS - HOUR_MS + 1)

    def test_old_only_history_clamps_cursor_to_retention_start(self):
        rows = timestamp_rows(range(CURRENT_HOUR_MS - 80 * DAY_MS, CURRENT_HOUR_MS - 40 * DAY_MS, HOUR_MS))
        self.assertEqual(self.cursor(rows), END_MS - 29 * DAY_MS)

    def test_old_rows_do_not_override_a_valid_recent_tail(self):
        rows = timestamp_rows([CURRENT_HOUR_MS - 60 * DAY_MS, CURRENT_HOUR_MS - 2 * HOUR_MS])
        self.assertEqual(self.cursor(rows), CURRENT_HOUR_MS - 2 * HOUR_MS + 1)

    def test_duplicate_future_misaligned_and_noninteger_rows_cannot_advance_tail(self):
        tail = CURRENT_HOUR_MS - 26 * HOUR_MS
        invalid = [CURRENT_HOUR_MS + HOUR_MS, CURRENT_HOUR_MS + 1, tail + 1, END_MS,
                   str(CURRENT_HOUR_MS), float(CURRENT_HOUR_MS), None, True, False, 0, -HOUR_MS]
        rows = timestamp_rows([tail, tail, *invalid])
        self.assertEqual(self.cursor(rows), tail + 1)
        self.assertEqual(self.cursor(timestamp_rows(invalid)), END_MS - 29 * DAY_MS)

    def test_cursor_is_scoped_to_pair_and_metric(self):
        tail = CURRENT_HOUR_MS - 26 * HOUR_MS
        rows = timestamp_rows([tail])
        rows += timestamp_rows([CURRENT_HOUR_MS], pair="BTC/USDT:USDT")
        rows += timestamp_rows([CURRENT_HOUR_MS], metric="open_interest")
        self.assertEqual(self.cursor(rows), tail + 1)

    def test_full_closed_history_queries_from_last_observation_plus_one(self):
        self.assertEqual(self.cursor(self.closed_history()), CURRENT_HOUR_MS - HOUR_MS + 1)

    def test_current_hour_oi_is_valid_for_tail_but_not_a_closed_slot(self):
        rows = self.closed_history(metric="open_interest")
        rows += timestamp_rows([CURRENT_HOUR_MS], metric="open_interest")
        self.assertEqual(self.cursor(rows, metric="open_interest"), CURRENT_HOUR_MS + 1)
        self.assertEqual(self.stream(rows, metric="open_interest")["coverage_ratio"], 1.0)

    def test_restart_and_row_order_are_deterministic_without_mutating_history(self):
        rows = self.closed_history()[::2]
        rows += timestamp_rows([CURRENT_HOUR_MS, CURRENT_HOUR_MS + HOUR_MS])
        before = copy.deepcopy(rows)
        expected = self.cursor(rows)
        self.engine = load_engine()
        restored = json.loads(json.dumps(list(reversed(rows))))
        self.assertEqual(self.cursor(restored), expected)
        self.assertEqual(rows, before)


class ClosedCoverageTests(OfflineCase):
    def assert_closed_accounting(self, rows, *, metric="basis", now=NOW):
        stream = self.stream(rows, metric=metric, now=now)
        now_ms = int(now.timestamp() * 1000)
        valid = sorted({
            row["timestamp_ms"] for row in rows
            if row.get("pair") == PAIR and row.get("metric") == metric
            and type(row.get("timestamp_ms")) is int and 0 < row["timestamp_ms"] <= now_ms
            and row["timestamp_ms"] % HOUR_MS == 0
        })
        stop = now_ms // HOUR_MS * HOUR_MS
        if valid:
            start = max(valid[0], now_ms - 30 * DAY_MS)
            start = (start + HOUR_MS - 1) // HOUR_MS * HOUR_MS
            expected_slots = set(range(start, stop, HOUR_MS))
        else:
            expected_slots = set()
        observed_slots = expected_slots.intersection(valid)
        expected_ratio = len(observed_slots) / len(expected_slots) if expected_slots else 0.0
        self.assertAlmostEqual(stream["coverage_ratio"], expected_ratio, places=6)
        self.assertEqual(stream["expected_closed_rows"], len(expected_slots))
        self.assertEqual(stream["observed_closed_rows"], len(observed_slots))
        self.assertEqual(stream["missing_closed_rows"], len(expected_slots - observed_slots))
        self.assertEqual(stream["row_count"], len(valid))
        return stream

    def test_full_closed_coverage_with_current_hour_oi(self):
        for now in (NOW, NOW.replace(minute=0, second=0, microsecond=0)):
            with self.subTest(now=now):
                rows = self.closed_history(metric="open_interest")
                before = self.assert_closed_accounting(rows, metric="open_interest", now=now)
                rows += timestamp_rows([CURRENT_HOUR_MS], metric="open_interest")
                after = self.assert_closed_accounting(rows, metric="open_interest", now=now)
                self.assertEqual(after["coverage_ratio"], 1.0)
                self.assertEqual(after["observed_closed_rows"], before["observed_closed_rows"])
                self.assertTrue(after["research_input_ready"])

    def test_old_records_cannot_mask_internal_holes(self):
        hole = (CURRENT_HOUR_MS - 12 * DAY_MS, CURRENT_HOUR_MS - 9 * DAY_MS)
        rows = [row for row in self.closed_history(days=90) if not hole[0] <= row["timestamp_ms"] < hole[1]]
        stream = self.assert_closed_accounting(rows)
        self.assertEqual(stream["missing_closed_rows"], 72)
        self.assertLess(stream["coverage_ratio"], 0.95)
        self.assertFalse(stream["research_input_ready"])

    def test_trailing_missing_closed_slots_are_in_denominator(self):
        rows = self.closed_history(days=90)[:-72]
        stream = self.assert_closed_accounting(rows)
        self.assertEqual(stream["missing_closed_rows"], 72)
        self.assertLess(stream["coverage_ratio"], 0.95)
        self.assertFalse(stream["research_input_ready"])

    def test_many_old_rows_and_sparse_recent_rows_still_have_low_coverage(self):
        rows = timestamp_rows(range(CURRENT_HOUR_MS - 90 * DAY_MS, CURRENT_HOUR_MS - 40 * DAY_MS, HOUR_MS))
        rows += timestamp_rows([CURRENT_HOUR_MS - 28 * DAY_MS, CURRENT_HOUR_MS - HOUR_MS])
        stream = self.assert_closed_accounting(rows)
        self.assertEqual(stream["observed_closed_rows"], 2)
        self.assertLess(stream["coverage_ratio"], 0.01)
        self.assertFalse(stream["research_input_ready"])

    def test_old_only_and_empty_history_have_zero_recent_coverage(self):
        old_rows = timestamp_rows(range(CURRENT_HOUR_MS - 90 * DAY_MS, CURRENT_HOUR_MS - 40 * DAY_MS, HOUR_MS))
        for rows in (old_rows, []):
            with self.subTest(rows=len(rows)):
                stream = self.assert_closed_accounting(rows)
                self.assertEqual(stream["coverage_ratio"], 0)
                self.assertFalse(stream["research_input_ready"])

    def test_duplicate_rows_and_corrections_do_not_fill_holes(self):
        rows = self.closed_history()[::2]
        expected = self.assert_closed_accounting(rows)
        duplicates = copy.deepcopy(rows) + copy.deepcopy(rows)
        for row in duplicates:
            row["event"] = "usdm_microstructure_correction_v1"
        actual = self.assert_closed_accounting(rows + duplicates)
        for key in ("coverage_ratio", "row_count", "observed_closed_rows", "missing_closed_rows"):
            self.assertEqual(actual[key], expected[key])
        self.assertFalse(actual["research_input_ready"])

    def test_invalid_rows_do_not_fill_holes_or_make_stale_input_fresh(self):
        rows = self.closed_history()[:-26]
        before = self.assert_closed_accounting(rows)
        invalid = [CURRENT_HOUR_MS + HOUR_MS, END_MS, CURRENT_HOUR_MS - 1,
                   None, str(CURRENT_HOUR_MS), float(CURRENT_HOUR_MS), True, False, 0, -HOUR_MS]
        after = self.assert_closed_accounting(rows + timestamp_rows(invalid))
        for key in ("coverage_ratio", "row_count", "last_timestamp_ms", "last_age_hours"):
            self.assertEqual(after[key], before[key])
        self.assertFalse(after["research_input_ready"])

    def test_current_hour_does_not_compensate_for_a_missing_closed_slot(self):
        missing = CURRENT_HOUR_MS - 10 * DAY_MS
        rows = [row for row in self.closed_history(metric="open_interest") if row["timestamp_ms"] != missing]
        before = self.assert_closed_accounting(rows, metric="open_interest")
        after = self.assert_closed_accounting(rows + timestamp_rows([CURRENT_HOUR_MS], metric="open_interest"), metric="open_interest")
        self.assertEqual(after["coverage_ratio"], before["coverage_ratio"])
        self.assertEqual(after["missing_closed_rows"], 1)
        self.assertLess(after["coverage_ratio"], 1.0)

    def test_short_contiguous_history_is_not_research_ready(self):
        rows = self.closed_history(days=2)
        stream = self.assert_closed_accounting(rows)
        self.assertEqual(stream["coverage_ratio"], 1.0)
        self.assertLess(stream["span_days"], 28)
        self.assertFalse(stream["research_input_ready"])

    def test_utc_accounting_is_independent_of_display_timezone(self):
        rows = self.closed_history()
        local = NOW.astimezone(timezone(timedelta(hours=8)))
        self.assertEqual(self.stream(rows), self.stream(rows, now=local))


class RefreshRegressionTests(OfflineCase):
    def test_three_request_budget_recovers_three_26h_stale_assets_and_resumes_after_restart(self):
        tail = CURRENT_HOUR_MS - 26 * HOUR_MS
        store = MemoryLedger(self.normalized_history(latest_ms=tail))
        original_rows = copy.deepcopy(store.rows)
        self.assertTrue(all(not s["research_input_ready"] for s in self.engine["microstructure_streams"](store.rows, NOW).values()))
        prior_basis_starts = {}
        for cycle in range(3):
            with self.subTest(cycle=cycle):
                now = NOW + timedelta(hours=cycle)
                self.engine = load_engine()
                expected_starts = {
                    (pair, metric): max(int(now.timestamp() * 1000) - 29 * DAY_MS,
                                        max(row["timestamp_ms"] for row in store.observations()
                                            if row["pair"] == pair and row["metric"] == metric) + 1)
                    for pair in self.engine["UNIVERSE"] for metric in METRICS
                }
                guard = ThreeRequestBasisGuard(self.engine, now)
                state = self.refresh(store, now, guard)
                basis_calls = [call for call in guard.calls if call["metric"] == "basis"]
                self.assertEqual(guard.basis_admitted, 3)
                self.assertEqual(len(basis_calls), 3)
                self.assertEqual(len(guard.calls), 9)
                for pair, symbol in self.engine["UNIVERSE"].items():
                    for metric in METRICS:
                        calls = [call for call in guard.calls if call["symbol"] == symbol and call["metric"] == metric]
                        self.assertEqual(len(calls), 1)
                        self.assertEqual(calls[0]["start"], expected_starts[pair, metric])
                    basis_start = expected_starts[pair, "basis"]
                    if cycle:
                        self.assertGreater(basis_start, prior_basis_starts[pair])
                    prior_basis_starts[pair] = basis_start
                    self.assertTrue(state["asset_state"][pair]["historical_input_ready"])
                self.assertTrue(state["all_assets_historical_input_ready"])
                self.assertEqual(state["fetch_errors"], [])
                self.assertFalse(state["historical_research_evidence"])
                self.assertTrue(state["live_forbidden"])
                for call in guard.calls:
                    self.assertEqual(call["limit"], 500)
                    self.assertEqual(call["kwargs"]["min_interval_seconds"], 30)
                    self.assertLessEqual(call["end"] - call["start"] + 1, 7 * DAY_MS)
                self.assertEqual(store.rows[:len(original_rows)], original_rows)
                store = store.serialized_restart()

    def test_refresh_advances_tail_but_does_not_silently_fill_internal_holes(self):
        tail = CURRENT_HOUR_MS - 26 * HOUR_MS
        hole = (CURRENT_HOUR_MS - 12 * DAY_MS, CURRENT_HOUR_MS - 9 * DAY_MS)
        store = MemoryLedger(self.normalized_history(latest_ms=tail, hole=hole))
        for cycle in range(2):
            now = NOW + timedelta(hours=cycle)
            self.engine = load_engine()
            guard = ThreeRequestBasisGuard(self.engine, now)
            state = self.refresh(store, now, guard)
            self.assertEqual(guard.basis_admitted, 3)
            self.assertEqual(len(guard.calls), 9)
            self.assertTrue(all(call["start"] > tail for call in guard.calls))
            self.assertFalse(state["all_assets_historical_input_ready"])
            for asset in state["asset_state"].values():
                self.assertFalse(asset["historical_input_ready"])
                for stream in asset["streams"].values():
                    self.assertEqual(stream["missing_closed_rows"], 72)
                    self.assertLess(stream["coverage_ratio"], 0.95)
                    self.assertLessEqual(stream["last_age_hours"], 3)
            self.assertFalse(any(hole[0] <= row["timestamp_ms"] < hole[1] for row in store.observations()))
            store = store.serialized_restart()

    def test_http_errors_and_local_denials_do_not_mark_stale_streams_ready(self):
        tail = CURRENT_HOUR_MS - 26 * HOUR_MS
        initial = self.normalized_history(latest_ms=tail)
        for status in (400, 500, 418, 429, None):
            with self.subTest(status=status):
                self.engine = load_engine()
                store = MemoryLedger(initial)
                guard = mock.Mock(side_effect=SyntheticGuardError(status))
                state = self.refresh(store, NOW, guard)
                self.assertTrue(state["fetch_errors"])
                self.assertFalse(state["all_assets_historical_input_ready"])
                self.assertEqual(state["append_count"], 0)
                self.assertEqual(store.observations(), initial)
                self.assertFalse(state["historical_research_evidence"])
                self.assertTrue(state["live_forbidden"])
                for asset in state["asset_state"].values():
                    self.assertFalse(asset["historical_input_ready"])
                    for stream in asset["streams"].values():
                        self.assertFalse(stream["research_input_ready"])
                        self.assertEqual(stream["last_timestamp_ms"], tail)
                if status is None:
                    self.assertEqual(state["rate_limit_cooldowns"], {})
                    self.assertTrue(all("local_guard_deferred" in error for error in state["fetch_errors"]))

    def test_mock_guard_defers_fourth_basis_request_without_http_ban(self):
        guard = ThreeRequestBasisGuard(self.engine, NOW)
        self.engine.update({"guarded_fetch_json": guard, "now_utc": lambda: NOW})
        endpoint, params = self.engine["metric_endpoint"]("basis", "BNBUSDT")
        url = endpoint + "?" + self.engine["urlencode"]({
            **params, "startTime": CURRENT_HOUR_MS - HOUR_MS,
            "endTime": END_MS, "limit": 500,
        })
        for _ in range(3):
            self.engine["fetch_json"](url)
        with self.assertRaises(self.engine["HttpFetchError"]) as caught:
            self.engine["fetch_json"](url)
        self.assertEqual(guard.basis_admitted, 3)
        self.assertIsNone(caught.exception.status)
        self.assertFalse(caught.exception.response_observed)
        self.assertIsNone(caught.exception.blocked_until_ms(NOW))

    def test_existing_page_and_readiness_thresholds_are_unchanged(self):
        for name, expected in {
            "MICROSTRUCTURE_PAGE_LIMIT": 500, "MICROSTRUCTURE_PAGE_HOURS": 168,
            "MICROSTRUCTURE_MAX_PAGES": 8, "MICROSTRUCTURE_QUERY_LOOKBACK_DAYS": 29,
            "MICROSTRUCTURE_RETENTION_DAYS": 30, "MICROSTRUCTURE_MIN_RESEARCH_DAYS": 28,
            "MICROSTRUCTURE_MIN_COVERAGE_RATIO": 0.95, "MICROSTRUCTURE_MAX_LAST_AGE_HOURS": 3.0,
        }.items():
            with self.subTest(name=name):
                self.assertEqual(self.engine[name], expected)


if __name__ == "__main__":
    print(f"OFFLINE Builder fixtures only; candidate_sha256={SOURCE_SHA256}", flush=True)
    unittest.main()
