"""Synthetic local observations only: no credentials, Windows, Hub or orders."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

ROOT = Path(__file__).resolve().parents[1]
BASE = Path(os.environ.get("QF_BOARD_BASE", ROOT))
DASH = (BASE / ("core" if (BASE / "core").is_dir() else "producer/windows_runtime")) / 'dashboard'
PIPE = Path(os.environ.get("QF_BOARD_PIPELINE", ROOT / "PIPELINE.md"))
sys.path.insert(0, str(DASH))
import view_contract as view
spec = importlib.util.spec_from_file_location("candidate_local_board", DASH / "board.py")
board = importlib.util.module_from_spec(spec)
spec.loader.exec_module(board)
NOW = datetime(2026, 10, 24, 1, 0, tzinfo=timezone.utc)
AT = "2026-10-24T01:00:00Z"


def floors():
    return [{"id": i, "name": str(i), "history": int(i in (2, 3)), "health": "green", "note": "历史原证"}
            for i in range(1, 6)]


def native(*, fault=False, at=AT):
    until = (view.stamp(at)+timedelta(seconds=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"simulation": {"native_observations": [{"run_status": "RUNNING", "run_id": "synthetic-run", "package_sha256": "a"*64,
        "runtime_state": "FAULT_RECORDED" if fault else "RUNNING_OBSERVED",
        "reconcile_state": "UNKNOWN_OR_FAILED" if fault else "PASS", "fresh": not fault,
        "source_at": at, "valid_until": until,
        "account_reconciliation": {"state": "PASS", "fresh": True, "run_id": "synthetic-run", "package_sha256": "a"*64,
                                   "scope": '["TEST","binance","synthetic"]', "source_at": at}}]}}


class DefinitionTests(unittest.TestCase):
    def test_current_thirteen_machine_ids_and_seven_five_views(self):
        result = view.pipeline_definition(PIPE)
        self.assertEqual(len(result["machines"]), 13)
        self.assertEqual([sum(r["line"] == name for r in result["views"]) for name in ("生产", "管理")], [7, 5])
        self.assertEqual(result["views"][1]["members"], [["cost_verdict", "backtest"]])
        self.assertEqual(result["views"][2]["members"], [["cost_verdict", "verdict"]])
        self.assertEqual(result["views"][10]["members"], [["release_regression"], ["evidence_followup"]])
        self.assertEqual(result["sha256"], hashlib.sha256(PIPE.read_bytes()).hexdigest())

    def test_old_pm_mapping_remains_provisional(self):
        lines = ["# SYNTHETIC legacy"]
        for key in view.LEGACY_KEYS:
            lines.append("| %s | 原展示 | %s | tech | original | 120 |" % (key, "生产" if key[0] == "P" else "管理"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "PIPELINE.md"; path.write_text("\n".join(lines))
            result = view.pipeline_definition(path)
        self.assertEqual(len(result["views"]), 12)
        self.assertTrue(result["kind"].startswith("LEGACY_PROVISIONAL"))
        self.assertEqual(result["views"][4]["source_key"], "P5-hub-accept")

    def test_missing_machine_or_ambiguous_facet_fails_closed(self):
        source = PIPE.read_text()
        for old, new in (("cost_verdict/verdict", "cost_verdict/backtest"),
                         ("release_regression+evidence_followup", "release_regression")):
            self.assertIn(old, source)
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "PIPELINE.md"; path.write_text(source.replace(old, new))
                with self.assertRaises(ValueError):
                    view.pipeline_definition(path)


class CurrentStateTests(unittest.TestCase):
    def test_unknown_stale_future_or_unbound_auth_never_becomes_registered(self):
        for feedback in ({}, {"state": "RECEIVED", "collected_at": AT, "source_sha256": "a"*64},
                         {"state": "RECEIVED", "collected_at": "2026-10-24T02:00:00Z", "source_sha256": "b"*64},
                         {"state": "RECEIVED", "collected_at": "2026-10-23T01:00:00Z", "source_sha256": "b"*64}):
            result = view.current_registration(feedback, "b"*64, NOW)
            self.assertIsNone(result["registered"])
            self.assertEqual(result["color"], "gray")

    def test_confirmed_auth_failure_survives_collection_gap_then_fresh_bound_success_recovers(self):
        failed = view.current_registration({"state": "UNKNOWN", "http_status": 401, "collected_at": AT}, None, NOW)
        missing = view.current_registration({}, None, NOW + timedelta(days=1), failed)
        self.assertEqual(missing["color"], "red")
        # Recovery is a new original observation, never the fault's same time.
        ok = view.current_registration({"state": "RECEIVED", "source_generated_at": "2026-10-24T01:00:01Z", "collected_at": "2026-10-24T01:00:01Z", "source_sha256": "b"*64}, "b"*64, NOW+timedelta(seconds=1), failed)
        self.assertTrue(ok["registered"])
        self.assertFalse(ok["fault"])
        old = view.current_registration({"state": "REVOKED", "collected_at": "2026-08-01T00:00:00Z"}, None, NOW)
        self.assertEqual(old["color"], "red")

    def test_current_native_fault_cannot_turn_yellow_from_age_or_disappear_on_missing_source(self):
        failed = view.current_execution(native(fault=True, at="2026-10-23T01:00:00Z"), NOW)
        self.assertEqual(failed["color"], "red")
        self.assertEqual(view.current_execution({}, NOW, failed)["color"], "red")
        self.assertEqual(view.current_execution({}, NOW)["color"], "gray")
        self.assertEqual(view.current_execution(native(), NOW, failed)["color"], "green")

    def test_run_local_pass_requires_the_original_account_source_too(self):
        hub = native(); row = hub["simulation"]["native_observations"][0]
        row["account_reconciliation"]["state"] = "UNKNOWN_HELD"
        row["account_reconciliation"]["reason"] = "UNKNOWN_ORDER_RESERVATION_HELD"
        self.assertEqual(view.current_execution(hub, NOW)["color"], "red")
        row.pop("account_reconciliation")
        self.assertEqual(view.current_execution(hub, NOW)["color"], "gray")
        self.assertEqual(view.current_execution(native(), NOW+timedelta(seconds=21))["color"], "gray")

    def test_account_pending_is_yellow_not_a_failure_and_mismatch_cannot_pass(self):
        hub = native(); row = hub["simulation"]["native_observations"][0]
        row["account_reconciliation"]["state"] = "PENDING"
        self.assertEqual(view.current_execution(hub, NOW)["color"], "yellow")
        row["account_reconciliation"].update(state="PASS", run_id="another-run")
        self.assertEqual(view.current_execution(hub, NOW)["color"], "gray")

    def test_auth_recovery_needs_later_original_source_and_same_producer(self):
        now = NOW+timedelta(seconds=20)
        failed = view.current_registration({"state": "REVOKED", "collected_at": "2026-10-24T01:00:15Z"}, None, now)
        for original in ("2026-10-24T01:00:10Z", "2026-10-24T01:00:15Z"):
            old = {"state": "RECEIVED", "source_generated_at": original,
                   "collected_at": "2026-10-24T01:00:20Z", "source_sha256": "b"*64}
            self.assertEqual(view.current_registration(old, "b"*64, now, failed)["color"], "red")
        later = {"state": "RECEIVED", "source_generated_at": "2026-10-24T01:00:16Z",
                 "collected_at": "2026-10-24T01:00:20Z", "source_sha256": "b"*64}
        self.assertEqual(view.current_registration({**later, "producer_id": "another-producer"}, "b"*64, now, failed)["color"], "red")
        self.assertEqual(view.current_registration(later, "b"*64, now, failed)["color"], "green")
        no_source = {"state": "RECEIVED", "collected_at": "2026-10-24T01:00:20Z", "source_sha256": "b"*64}
        self.assertEqual(view.current_registration(no_source, "b"*64, now, failed)["color"], "red")
        self.assertEqual(view.current_registration(no_source, "b"*64, now)["color"], "gray")
        self.assertEqual(failed["source_time_kind"], "ORIGINAL_AUTH_FAILURE_OBSERVATION")
        http_fault = view.current_registration({"state": "UNKNOWN", "http_status": 401,
            "collected_at": "2026-10-24T01:00:15Z", "source_generated_at": "2026-10-24T01:00:10Z"}, None, now)
        self.assertEqual(http_fault["source_at"], "2026-10-24T01:00:15Z")
        self.assertEqual(http_fault["source_time_kind"], "ORIGINAL_HTTP_FAILURE_EVENT")

    def test_native_and_account_recovery_both_need_later_original_source_same_identity(self):
        now = NOW+timedelta(seconds=20)
        bad = native(at="2026-10-24T01:00:15Z")
        bad["simulation"]["native_observations"][0]["account_reconciliation"]["state"] = "UNKNOWN_HELD"
        failed = view.current_execution(bad, now)
        newer = native(at="2026-10-24T01:00:16Z")
        row = newer["simulation"]["native_observations"][0]
        row["account_reconciliation"].update(source_at="2026-10-24T01:00:10Z", ledger_observed_at="2026-10-24T01:00:20Z")
        self.assertEqual(view.current_execution(newer, now, failed)["color"], "red")
        row["account_reconciliation"]["source_at"] = "2026-10-24T01:00:16Z"
        for field, new in (("run_id", "another-run"), ("package_sha256", "b"*64)):
            old = row[field]; row[field] = new; row["account_reconciliation"][field] = new
            self.assertEqual(view.current_execution(newer, now, failed)["color"], "red")
            row[field] = old; row["account_reconciliation"][field] = old
        row["account_reconciliation"]["scope"] = '["TEST","binance","another-account"]'
        self.assertEqual(view.current_execution(newer, now, failed)["color"], "red")
        row["account_reconciliation"]["scope"] = failed["account_reconciliation"]["scope"]
        self.assertEqual(view.current_execution(newer, now, failed)["color"], "green")

    def test_out_of_order_fault_cannot_lower_recovery_source_barriers(self):
        now = NOW+timedelta(seconds=20)
        def fault(at, account_at):
            value = native(at=at); scope = value["simulation"]["native_observations"][0]["account_reconciliation"]
            scope.update(state="UNKNOWN_HELD", source_at=account_at)
            return value
        latest = view.current_execution(fault("2026-10-24T01:00:15Z", "2026-10-24T01:00:15Z"), now)
        replay = view.current_execution(fault("2026-10-24T01:00:10Z", "2026-10-24T01:00:10Z"), now, latest)
        self.assertEqual(replay["source_at"], latest["source_at"])
        mixed = view.current_execution(fault("2026-10-24T01:00:16Z", "2026-10-24T01:00:10Z"), now, latest)
        candidate = native(at="2026-10-24T01:00:17Z")
        candidate["simulation"]["native_observations"][0]["account_reconciliation"]["source_at"] = "2026-10-24T01:00:14Z"
        self.assertEqual(view.current_execution(candidate, now, mixed)["color"], "red")

    def test_bad_projection_types_are_unknown_or_keep_the_known_fault(self):
        known = view.current_execution(native(fault=True), NOW)
        for bad in (None, [], {"simulation": ["bad"]}, {"simulation": {"native_observations": {}}},
                    {"simulation": {"native_observations": [None]}}, {"simulation": {"native_observations": ["bad"]}},
                    {"simulation": {"native_observations": [{"run_status": "RUNNING", "run_id": None, "package_sha256": None}]}}):
            self.assertEqual(view.current_execution(bad, NOW)["color"], "gray")
            self.assertEqual(view.current_execution(bad, NOW, known)["color"], "red")

    def test_historical_verified_does_not_cover_revoked_auth_in_any_surface(self):
        definition = view.pipeline_definition(PIPE)
        display = [dict(v, color="green", last_evidence_at=AT) for v in definition["views"]]
        floor = floors()
        reg = view.current_registration({"state": "REVOKED", "collected_at": AT}, None, NOW)
        execution = view.current_execution(native(fault=True), NOW)
        result = view.apply_current(display, floor, reg, execution, {"state": "unknown", "color": "gray"})
        self.assertEqual(floor[1]["history"], 1)
        self.assertEqual(floor[1]["health"], "red")
        self.assertIs(result["registration"], reg)
        self.assertEqual([r["color"] for r in display if r["source_key"] in ("P5-hub-accept", "P6-sim", "P7-recon")], ["red"]*3)
        self.assertEqual([floor[i]["health"] for i in (0, 1, 2, 3)], ["gray", "red", "red", "red"])
        machine = view.machine_rows(display, definition)
        self.assertEqual(len(machine), 13)
        self.assertEqual(next(r for r in machine if r["station_id"] == "hub_intake")["color"], "red")


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for directory in ("dashboard", "items", "records", "inbox", "state", "handoff", "producer"):
            (self.root / directory).mkdir()
        (self.root / "dashboard/PIPELINE.md").write_bytes(PIPE.read_bytes())
        self.now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.write("records/qfthin_research.jsonl", {"classification": "RESEARCH_ITEM", "package_id": "synthetic", "recorded_at_utc": self.now, "param_id": "fixed", "timerange": "frozen"})
        self.write("handoff/upload_log_v3.jsonl", {"state": "VERIFIED", "at": self.now})
        self.patchers = [patch.object(board, name, str(self.root / value)) for name, value in (
            ("ROOT", ""), ("DASH", "dashboard"), ("STATUS", "dashboard/status.json"),
            ("PAGE", "dashboard/index.html"), ("PIPE", "dashboard/PIPELINE.md"),
            ("STATE", "dashboard/board_state.json"), ("CFG", "dashboard/board_config.json"), ("ITEMS", "items"))]
        fake = SimpleNamespace(cpu_percent=lambda **_: 10, virtual_memory=lambda: SimpleNamespace(available=8, total=10),
                               disk_usage=lambda _: SimpleNamespace(free=100*1024**3))
        self.patchers.append(patch.dict(sys.modules, {"psutil": fake}))
        for p in self.patchers: p.start()

    def tearDown(self):
        for p in reversed(self.patchers): p.stop()
        self.tmp.cleanup()

    def write(self, name, value):
        raw = json.dumps(value).encode()
        (self.root / name).write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def test_build_all_surfaces_use_same_current_state_and_machine_ids(self):
        self.write("inbox/hub_status.json", native(fault=True, at=self.now))
        self.write("state/hub_feedback.json", {"state": "REVOKED", "collected_at": self.now})
        result = board.build()
        self.assertEqual(len(result["stations"]), 13)
        self.assertEqual(len(result["display_stations"]), 12)
        schema = json.loads((Path(os.environ.get("QF_BOARD_REPO", ROOT)) / "producer/status_v1.schema.json").read_bytes())["$defs"]["station"]
        for row in result["stations"]:
            self.assertTrue(set(schema["required"]) <= set(row))
            self.assertTrue(set(row) <= set(schema["properties"]))
        self.assertFalse(result["pairing"]["registered"])
        self.assertEqual(result["registration_consistency"]["current"], result["current"]["registration"])
        self.assertFalse(result["registration_consistency"]["hub_projection_has_receipt"])
        self.assertEqual(result["floor"]["items"][1]["history"], 1)
        self.assertEqual(result["floor"]["items"][1]["health"], "red")
        html = (self.root / "dashboard/index.html").read_text()
        self.assertNotIn("十轮进度 3/10", html)
        self.assertIn("当前登记 否", html)
        self.assertIn("历史回执不代当前", html)

    def test_build_missing_activity_source_is_unknown_not_a_stopped_producer(self):
        result = board.build()
        self.assertEqual(result["stall"]["state"], "unknown")
        self.assertEqual(result["floor"]["items"][0]["health"], "gray")
        self.assertIsNone(result["pairing"]["registered"])
        self.assertEqual(next(r for r in result["display_stations"] if r["station_id"] == "m2")["activity"], "unknown")
        self.assertEqual(result["supply"]["natural_triggers"], "UNKNOWN")

    def test_unbounded_wait_does_not_hide_a_confirmed_research_stall(self):
        old = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.write("records/qfthin_research.jsonl", {"classification": "RESEARCH_ITEM", "package_id": "synthetic", "recorded_at_utc": old})
        self.write("state/continuation.json", {"checked_at": self.now, "wait_reason": "waiting forever"})
        first = board.build()
        self.assertEqual(first["stall"]["state"], "stalled")
        self.assertEqual(first["floor"]["items"][0]["health"], "red")
        (self.root / "state/continuation.json").unlink()
        self.assertEqual(board.build()["floor"]["items"][0]["health"], "red")

    def test_build_positive_auth_requires_bound_body_and_only_clears_auth(self):
        sha = self.write("inbox/hub_status.json", native(fault=True, at=self.now))
        self.write("state/hub_feedback.json", {"state": "RECEIVED", "source_generated_at": self.now, "collected_at": self.now, "source_sha256": sha})
        result = board.build()
        self.assertTrue(result["pairing"]["registered"])
        self.assertEqual(result["floor"]["items"][1]["health"], "green")
        self.assertEqual(result["floor"]["items"][2]["health"], "red")

    def test_build_preserves_fault_on_next_missing_observation(self):
        self.write("inbox/hub_status.json", native(fault=True, at=self.now))
        board.build()
        self.write("inbox/hub_status.json", {})
        result = board.build()
        self.assertEqual(result["current"]["execution"]["color"], "red")
        self.assertEqual(next(s for s in result["display_stations"] if s["station_id"] == "p6")["color"], "red")

    def test_bad_hub_projection_types_do_not_abort_the_page_or_erase_a_fault(self):
        for value in (["bad"], {"simulation": ["bad"]}, {"simulation": {"prepared_runs": [None], "native_observations": [None]}}):
            self.write("inbox/hub_status.json", value)
            self.assertEqual(board.build()["current"]["execution"]["color"], "gray")
        self.write("inbox/hub_status.json", native(fault=True, at=self.now)); board.build()
        self.write("inbox/hub_status.json", {"simulation": {"native_observations": ["bad"]}})
        result = board.build()
        self.assertEqual(result["current"]["execution"]["color"], "red")
        self.assertTrue((self.root/"dashboard/index.html").exists())


if __name__ == "__main__":
    unittest.main()
