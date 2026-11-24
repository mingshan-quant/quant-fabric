"""Behavioral counterexamples for generated identities, PIT inputs and paging.

Fixtures are synthetic. These checks do not assert profitability or live use.
"""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core" / "producer"))
import research_generator as G


def catalogue():
    return {
        "schema": "pit_universe/v1", "snapshot_sha256": "c" * 64,
        "source_kind": "historical_events", "coverage": "complete",
        "events": [event("BTCUSDT"), event("ETHUSDT")],
    }


def event(symbol, *, known="2026-08-01T00:00:00Z", effective=None, eligible=True):
    return {"symbol": symbol, "exchange": "binance_usdm", "market": "perpetual",
            "quote": "USDT", "known_at": known, "effective_at": effective or known,
            "eligible": eligible}


def identifiers(page, key="trial_id"):
    return {row[key] for row in page["candidates"]}


def pages(spec, universe, history=(), *, limit=1, scan_limit=3):
    output, cursor = [], None
    for _ in range(200):
        page = G.generate_page(spec, universe, iter(history), cursor=cursor,
                               limit=limit, scan_limit=scan_limit)
        output.extend(page["candidates"])
        cursor = page["next_cursor"]
        if cursor is None:
            return output, page
    raise AssertionError("pagination did not terminate")


class GeneratorBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.spec, self.universe = G.example_spec(), catalogue()

    def test_generates_product_without_registering_or_evaluating(self):
        before = deepcopy((self.spec, self.universe))
        page = G.generate_page(self.spec, self.universe, iter(()), limit=100)
        self.assertEqual(len(page["candidates"]), 4)
        self.assertEqual(len(identifiers(page)), 4)
        self.assertEqual(page["counts"]["registered_unique"], 0)
        for row in page["candidates"]:
            self.assertEqual(row["registration_status"], "NOT_REGISTERED")
            self.assertEqual(row["stage"], "PROPOSED")
            self.assertNotIn(row["status"], ("READY", "PASS", "QUALIFIED"))
        self.assertEqual((self.spec, self.universe), before)

    def test_renaming_and_reordering_do_not_create_new_trials(self):
        initial = G.generate_page(self.spec, self.universe, [], limit=100)
        self.spec["campaign_id"] = "another-name"
        self.spec["revision"] = 99
        self.spec["families"][0]["family_id"] = "renamed-mechanism"
        self.spec["families"][0]["source_ref"] = "renamed-citation"
        self.spec["data_snapshot"]["source_ref"] = "same-content-other-path"
        self.spec["families"][0]["parameter_grid"]["lookback"].reverse()
        self.universe["events"].reverse()
        renamed = G.generate_page(self.spec, self.universe, [], limit=100)
        self.assertEqual(identifiers(initial), identifiers(renamed))
        self.assertEqual(identifiers(initial, "candidate_id"),
                         identifiers(renamed, "candidate_id"))

    def test_equivalent_duration_units_have_one_identity(self):
        self.spec["families"][0]["parameter_grid"]["lookback"] = ["1d", "24h"]
        self.spec["observation_clocks"] = ["1h", "60m"]
        page = G.generate_page(self.spec, self.universe, [], limit=100)
        self.assertEqual(len(page["candidates"]), 2)
        self.assertEqual(len(identifiers(page)), 2)

    def test_failed_and_running_history_prevent_duplicate_proposals(self):
        original = G.generate_page(self.spec, self.universe, [], limit=100)
        rows = original["candidates"]
        history = [{"trial_id": rows[0]["trial_id"], "status": "FAILED"},
                   {"generator_trial_id": rows[1]["trial_id"], "status": "RUNNING"}]
        page = G.generate_page(self.spec, self.universe, iter(history), limit=100)
        self.assertEqual(identifiers(page), identifiers(original) -
                         {rows[0]["trial_id"], rows[1]["trial_id"]})
        self.assertEqual(page["counts"]["duplicate_reused"], 2)
        self.assertEqual(page["history_coverage"]["records"], 2)
        self.assertEqual(page["history_coverage"]["status_counts"]["FAILED"], 1)

    def test_unmapped_legacy_history_remains_unknown(self):
        page = G.generate_page(self.spec, self.universe,
                               iter([{"item": 14954, "status": "FAILED",
                                      "candidate_hash": "d" * 64}]), limit=100)
        self.assertEqual(page["history_coverage"]["status"], "UNKNOWN")
        self.assertEqual(page["history_coverage"]["unmapped_records"], 1)
        self.assertTrue(page["candidates"])
        self.assertTrue(all(row["dedup_status"] == "UNVERIFIED_LEGACY"
                            for row in page["candidates"]))

    def test_full_paging_has_no_missing_or_repeated_trial(self):
        first = deepcopy(self.spec["families"][0])
        first["family_id"] = "same-expression-other-family-name"
        self.spec["families"].append(first)
        whole = G.generate_page(self.spec, self.universe, [], limit=100, scan_limit=100)
        rows, last = pages(self.spec, self.universe)
        actual = [row["trial_id"] for row in rows]
        self.assertEqual(set(actual), identifiers(whole))
        self.assertEqual(len(actual), len(set(actual)))
        self.assertTrue(last["exhausted"])

    def test_cursor_rejects_changed_frozen_input(self):
        first = G.generate_page(self.spec, self.universe, [], limit=1)
        self.assertIsNotNone(first["next_cursor"])
        self.spec["costs"]["commission_bps"] += 1
        with self.assertRaises(ValueError):
            G.generate_page(self.spec, self.universe, [], cursor=first["next_cursor"])

    def test_removing_duplicate_family_between_pages_cannot_skip_a_trial(self):
        self.spec["families"].append(deepcopy(self.spec["families"][0]))
        initial = G.generate_page(self.spec, self.universe, [], limit=2)
        self.spec["families"].pop()
        expected = G.generate_page(self.spec, self.universe, [], limit=100)
        resumed = G.generate_page(self.spec, self.universe, [],
                                  cursor=initial["next_cursor"], limit=100)
        self.assertEqual(identifiers(initial) | identifiers(resumed), identifiers(expected))

    def test_irrelevant_future_universe_tail_does_not_reopen_failed_trials(self):
        initial = G.generate_page(self.spec, self.universe, [], limit=100)
        failures = [{"trial_id": row["trial_id"], "status": "FAILED"}
                    for row in initial["candidates"]]
        self.universe["events"].append(event("FUTUREUSDT",
            known="2026-11-01T00:00:00Z", effective="2026-12-01T00:00:00Z"))
        replay = G.generate_page(self.spec, self.universe, iter(failures), limit=100)
        self.assertEqual(replay["candidates"], [])
        self.assertEqual(replay["counts"]["duplicate_reused"], 4)

    def test_selection_is_frozen_and_cannot_change_while_resuming(self):
        first = G.generate_page(self.spec, self.universe, [], limit=1)
        self.assertEqual(first["candidates"][0]["frozen_context"]["selection"],
                         self.spec["selection"])
        self.spec["selection"]["minimum_trades"] += 1
        with self.assertRaises(ValueError):
            G.generate_page(self.spec, self.universe, [], cursor=first["next_cursor"])

    def test_page_scan_budget_does_not_materialize_the_cartesian_product(self):
        first = self.spec["families"][0]
        first["parameter_grid"] = {"a": [f"{i}h" for i in range(1, 1001)],
                                    "b": [f"{i}h" for i in range(1, 1001)]}
        first["expression"]["args"][0] = {"op": "add", "args": [
            {"op": "past_return", "args": [{"op": "field", "name": "close"}],
             "duration": {"param": name}} for name in ("a", "b")]}
        self.spec["bounds"]["max_lookback"] = "2000h"
        page = G.generate_page(self.spec, self.universe, [], limit=1, scan_limit=1)
        self.assertEqual(page["space_size"], 2_000_000)
        self.assertEqual(page["counts"]["proposed"], 1)
        self.assertEqual(len(page["candidates"]), 1)
        self.assertFalse(page["exhausted"])

    def test_cost_and_data_changes_are_new_trials_not_new_strategies(self):
        original = G.generate_page(self.spec, self.universe, [], limit=100)
        for field in ("costs", "data_snapshot"):
            with self.subTest(field=field):
                changed = deepcopy(self.spec)
                if field == "costs":
                    changed[field]["commission_bps"] += 1
                else:
                    changed[field]["sha256"] = "e" * 64
                page = G.generate_page(changed, self.universe, [], limit=100)
                self.assertEqual(identifiers(original, "candidate_id"),
                                 identifiers(page, "candidate_id"))
                self.assertTrue(identifiers(original).isdisjoint(identifiers(page)))

    def test_delisted_symbols_are_retained_only_for_their_known_interval(self):
        self.universe["events"].extend([
            event("DEADUSDT"),
            event("DEADUSDT", known="2026-10-08T00:00:00Z", eligible=False),
            event("FUTUREUSDT", known="2026-10-20T00:00:00Z"),
        ])
        page = G.generate_page(self.spec, self.universe, [], limit=100)
        symbols = {row["symbol"] for row in page["candidates"]}
        self.assertIn("DEADUSDT", symbols)
        self.assertNotIn("FUTUREUSDT", symbols)
        intervals = [i for row in page["candidates"] if row["symbol"] == "DEADUSDT"
                     for i in row["membership_intervals"]]
        self.assertTrue(intervals)
        self.assertTrue(all(i["start"] >= "2026-10-01T00:00:00Z" and
                            i["end"] <= "2026-10-08T00:00:00Z" for i in intervals))

    def test_late_known_eligibility_is_not_backfilled(self):
        self.universe["events"].append(event("LATEUSDT",
            known="2026-10-05T00:00:00Z", effective="2026-09-01T00:00:00Z"))
        page = G.generate_page(self.spec, self.universe, [], limit=100)
        intervals = [i for row in page["candidates"] if row["symbol"] == "LATEUSDT"
                     for i in row["membership_intervals"]]
        self.assertTrue(intervals)
        self.assertTrue(all(i["start"] >= "2026-10-05T00:00:00Z" for i in intervals))

    def test_same_eligibility_observation_cannot_reopen_failed_trials(self):
        first = G.generate_page(self.spec, self.universe, [], limit=100)
        failed = [{"trial_id": row["trial_id"], "status": "FAILED"}
                  for row in first["candidates"]]
        self.universe["events"].append(event("BTCUSDT", known="2026-10-07T00:00:00Z"))
        replay = G.generate_page(self.spec, self.universe, iter(failed), limit=100)
        self.assertEqual(replay["candidates"], [])
        self.assertEqual(replay["counts"]["duplicate_reused"], 4)

    def test_past_cross_sectional_membership_changes_the_trial(self):
        family = self.spec["families"][0]
        family["parameter_grid"] = {}
        family["expression"] = {"op": "gt", "args": [
            {"op": "lag", "duration": "1d", "args": [
                {"op": "rank_at_same_time", "scope": "full_point_in_time_universe",
                 "args": [{"op": "field", "name": "close"}]}]},
            {"op": "const", "type": "ratio", "value": 0.7}]}
        first = G.generate_page(self.spec, self.universe, [], limit=100)
        self.universe["events"][1] = event("ETHUSDT", known="2026-10-01T00:00:00Z")
        changed = G.generate_page(self.spec, self.universe, [], limit=100)
        self.assertEqual(first["candidates"][0]["membership_intervals"],
                         changed["candidates"][0]["membership_intervals"])
        self.assertEqual(identifiers(first, "candidate_id"), identifiers(changed, "candidate_id"))
        self.assertTrue(identifiers(first).isdisjoint(identifiers(changed)))

    def test_cursor_rejects_changed_membership_in_the_dependency_window(self):
        family = self.spec["families"][0]
        family["parameter_grid"] = {"lookback": ["1d", "2d"]}
        family["expression"] = {"op": "gt", "args": [
            {"op": "lag", "duration": {"param": "lookback"}, "args": [
                {"op": "rank_at_same_time", "scope": "full_point_in_time_universe",
                 "args": [{"op": "field", "name": "close"}]}]},
            {"op": "const", "type": "ratio", "value": 0.7}]}
        first = G.generate_page(self.spec, self.universe, [], limit=1)
        self.universe["events"][1] = event("ETHUSDT", known="2026-10-01T00:00:00Z")
        with self.assertRaises(ValueError):
            G.generate_page(self.spec, self.universe, [], cursor=first["next_cursor"])

    def test_cutoff_label_without_an_input_change_is_not_a_new_trial(self):
        initial = G.generate_page(self.spec, self.universe, [], limit=100)
        self.spec["source_cutoff"] = "2026-11-19T00:00:00Z"
        changed = G.generate_page(self.spec, self.universe, [], limit=100)
        self.assertEqual(identifiers(initial), identifiers(changed))

    def test_current_exchange_snapshot_cannot_prove_historical_universe(self):
        self.universe["source_kind"] = "current_exchange_info"
        with self.assertRaises(ValueError):
            G.generate_page(self.spec, self.universe, [])

    def test_cross_sectional_expression_keeps_one_whole_universe(self):
        inner = self.spec["families"][0]["expression"]["args"][0]
        self.spec["families"][0]["expression"]["args"][0] = {
            "op": "xs_zscore", "args": [inner],
            "scope": "full_point_in_time_universe"}
        page = G.generate_page(self.spec, self.universe, [], limit=100)
        self.assertEqual(len(page["candidates"]), 2)
        for row in page["candidates"]:
            self.assertTrue(row["cross_sectional"])
            self.assertIsNone(row["symbol"])
            self.assertEqual({i["symbol"] for i in row["membership_intervals"]},
                             {"BTCUSDT", "ETHUSDT"})

    def test_future_lag_or_type_error_never_yields_executable_candidate(self):
        for expression in (
            {"op": "lag", "args": [{"op": "field", "name": "close"}], "duration": "-1h"},
            {"op": "add", "args": [{"op": "field", "name": "close"},
                                      {"op": "const", "type": "boolean", "value": True}]},
        ):
            with self.subTest(expression=expression):
                changed = deepcopy(self.spec)
                changed["families"][0]["expression"] = expression
                changed["families"][0]["parameter_grid"] = {}
                try:
                    page = G.generate_page(changed, self.universe, [], limit=100)
                except ValueError:
                    continue
                self.assertEqual(page["candidates"], [])
                self.assertGreater(page["counts"]["invalid"], 0)

    def test_hourly_data_never_claims_minute_input_is_ready(self):
        self.spec["observation_clocks"] = ["5m"]
        try:
            page = G.generate_page(self.spec, self.universe, [], limit=100)
        except ValueError:
            return
        self.assertTrue(page["candidates"] or page["counts"]["invalid"])
        self.assertTrue(all(row["status"] == "DATA_PENDING"
                            for row in page["candidates"]))

    def test_hourly_data_never_claims_one_minute_exit_is_covered(self):
        self.spec["holding_rules"][0].update(duration="1m", label_window="1m")
        page = G.generate_page(self.spec, self.universe, [], limit=100)
        self.assertTrue(page["candidates"])
        self.assertTrue(all(row["status"] == "DATA_PENDING"
                            for row in page["candidates"]))

    def test_unused_parameter_does_not_manufacture_trials(self):
        self.spec["families"][0]["parameter_grid"]["meaningless_name"] = [1, 2, 3]
        try:
            page = G.generate_page(self.spec, self.universe, [], limit=100)
        except ValueError:
            return
        self.assertLessEqual(len(identifiers(page)), 4)

    def test_budget_stop_does_not_report_candidate_space_exhausted(self):
        self.spec["compute_budget"]["max_emitted_candidates"] = 1
        page = G.generate_page(self.spec, self.universe, [], limit=100)
        self.assertEqual(len(page["candidates"]), 1)
        self.assertTrue(page["budget_exhausted"])
        self.assertFalse(page["exhausted"])

    def test_history_stream_is_consumed_once(self):
        class Once:
            def __init__(self):
                self.used = False
            def __iter__(self):
                if self.used:
                    raise AssertionError("original history was consumed twice")
                self.used = True
                yield {"item": 1, "status": "FAILED"}
        page = G.generate_page(self.spec, self.universe, Once(), limit=100)
        self.assertEqual(page["history_coverage"]["records"], 1)


class GeneratorCliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(ROOT / "tools" /
                              "generate_research_candidates.py"), *map(str, args)],
                              capture_output=True, text=True, timeout=15)

    def test_example_command_and_immutable_page_roundtrip(self):
        example = self.run_cli("--example-spec")
        self.assertEqual(example.returncode, 0, example.stderr)
        spec = json.loads(example.stdout)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sp, up, out = root / "spec.json", root / "universe.json", root / "page.json"
            sp.write_text(json.dumps(spec), encoding="utf-8")
            up.write_text(json.dumps(catalogue()), encoding="utf-8")
            inputs = (sp.read_bytes(), up.read_bytes())
            args = ("--spec", sp, "--universe", up, "--limit", 1, "--output", out)
            result = self.run_cli(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            first = out.read_bytes()
            self.assertEqual(self.run_cli(*args).returncode, 0)
            self.assertEqual(out.read_bytes(), first)
            bad = self.run_cli("--spec", sp, "--universe", up, "--output", sp)
            self.assertNotEqual(bad.returncode, 0)
            self.assertEqual((sp.read_bytes(), up.read_bytes()), inputs)
            next_out = root / "next.json"
            second = self.run_cli("--spec", sp, "--universe", up, "--limit", 1,
                                  "--cursor", out, "--output", next_out)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertTrue(identifiers(json.loads(first)).isdisjoint(
                            identifiers(json.loads(next_out.read_text()))))

    def test_malformed_history_cannot_silently_disappear(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sp, up, hp = root / "s.json", root / "u.json", root / "history.jsonl"
            sp.write_text(json.dumps(G.example_spec()), encoding="utf-8")
            up.write_text(json.dumps(catalogue()), encoding="utf-8")
            hp.write_text('{"status":"FAILED"}\n{broken\n', encoding="utf-8")
            result = self.run_cli("--spec", sp, "--universe", up, "--history", hp)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("invalid trial JSON", result.stderr)


if __name__ == "__main__":
    unittest.main()
