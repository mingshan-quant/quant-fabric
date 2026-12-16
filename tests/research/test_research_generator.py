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
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "core" / "producer"))
import research_generator as G
from qf.research import freqai_research as F
from tests.test_freqai_research import legacy_offline_ready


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


def native_chain(root, identity, *, final_state="DECIDED", legacy_alias_of=None):
    """Record synthetic native lifecycle rows with distinct recipe pins by default."""
    recipe_id = identity if legacy_alias_of is None else legacy_alias_of
    spec = {"hypothesis": "合成原账 fixture ASCII", "data_use": "SEEN_DEVELOPMENT",
            "source_sha256": F.digest(Path(F.__file__).read_bytes()), "pair": "BTC/USDT:USDT",
            "selected": [60], "as_of": "2026-11-20T00:00:00Z", "ready_at": "2026-11-20T00:00:00Z",
            "inputs": {role: {"path": str(root / (role + ".json")), "bytes": 2,
                              "sha256": F.digest([role, recipe_id])}
                       for role in ("predictions", "candles")}}
    if legacy_alias_of is None:
        origin = F.append_trial(root, identity, {"kind": F.OFFLINE_BATCH_KIND, "state": "READY", "spec": spec})
    else:
        origin = legacy_offline_ready(root, identity, spec)
    rows = [origin]
    if final_state != "READY":
        binding = {"kind": F.OFFLINE_BATCH_KIND, "registration_record_id": origin["record_id"],
                   "recipe_key": F._offline_spec_key(spec)}
        sequence = ["RUNNING"]
        if final_state == "FAILED":
            sequence.append("FAILED")
        elif final_state in {"RESULT", "DECIDED"}:
            sequence.append("RESULT")
            if final_state == "DECIDED":
                sequence.append("DECIDED")
        for state in sequence:
            body = dict(binding, state=state)
            if state == "RESULT":
                body["output"] = {"scope": "SYNTHETIC_FIXTURE_NOT_EVALUATION"}
            if state == "DECIDED":
                body.update(result_record_id=rows[-1]["record_id"], decision={"observation": "SYNTHETIC"})
            rows.append(F.append_trial(root, identity, body, correction_of=rows[-1]["record_id"],
                                       stamp_decided_at=state == "DECIDED"))
    return rows


def rehash_original(record):
    record["record_id"] = F.digest({key: value for key, value in record.items() if key != "record_id"})
    return record


class GeneratorBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.spec, self.universe = G.example_spec(), catalogue()

    def test_page_reuses_equal_dependency_windows_without_changing_proposals(self):
        self.spec["families"][0]["expression"]["args"][1]["value"] = {"param": "threshold"}
        self.spec["families"][0]["parameter_grid"]["threshold"] = [-.02, -.01, 0, .01, .02]
        self.universe["events"].append(event("BTCUSDT", known="2026-10-07T00:00:00Z", eligible=False))
        candidate = G._candidate
        def uncached(*args, **kwargs):
            kwargs["dependency_cache"] = None
            return candidate(*args, **kwargs)
        with patch.object(G, "_candidate", side_effect=uncached), patch.object(G, "_universe", wraps=G._universe) as old:
            expected = G.generate_page(self.spec, self.universe, [], limit=100, scan_limit=100)
            old_calls = old.call_count
        with patch.object(G, "_universe", wraps=G._universe) as current:
            actual = G.generate_page(self.spec, self.universe, [], limit=100, scan_limit=100)
        self.assertEqual(actual, expected)
        self.assertGreater(old_calls, len(actual["candidates"]))
        self.assertLess(current.call_count, len(actual["candidates"]))

    def test_dependency_cache_does_not_alias_outputs_or_survive_a_page_call(self):
        self.spec["families"][0]["expression"]["args"][1]["value"] = {"param": "threshold"}
        self.spec["families"][0]["parameter_grid"]["threshold"] = [-.01, .01]
        before = G.generate_page(self.spec, self.universe, [], limit=100)
        page = G.generate_page(self.spec, self.universe, [], limit=100)
        page["candidates"][0]["dependency_membership_intervals"][0]["start"] = "CALLER_EDIT"
        self.assertEqual(page["candidates"][1:], before["candidates"][1:])
        self.assertEqual(G.generate_page(self.spec, self.universe, [], limit=100), before)
        self.universe["events"].append(event("BTCUSDT", known="2026-10-07T00:00:00Z", eligible=False))
        after = G.generate_page(self.spec, self.universe, [], limit=100)
        for symbol in ("BTCUSDT", "ETHUSDT"):
            old_ids = {r["trial_id"] for r in before["candidates"] if r["symbol"] == symbol}
            new_ids = {r["trial_id"] for r in after["candidates"] if r["symbol"] == symbol}
            if symbol == "BTCUSDT":
                self.assertTrue(old_ids.isdisjoint(new_ids))
            else:
                self.assertEqual(old_ids, new_ids)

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

    def test_single_symbol_receipt_only_resolves_the_covered_proposal(self):
        self.universe["coverage"] = "incomplete"
        before = G.generate_page(self.spec, self.universe, [])
        self.universe["symbol_coverage"] = [{
            "symbol": "BTCUSDT", "start": "2026-09-28T00:00:00Z", "end": "2026-10-16T00:00:00Z",
            "known_at": "2026-08-01T00:00:00Z", "data_sha256": self.spec["data_snapshot"]["sha256"],
            "receipt_sha256": "f" * 64,
        }]
        result = G.generate_page(self.spec, self.universe, [])
        self.assertEqual(before["universe_coverage"]["status"], result["universe_coverage"]["status"])
        self.assertEqual(result["universe_coverage"]["status"], "UNKNOWN")
        self.assertEqual(identifiers(before), identifiers(result))
        for row in result["candidates"]:
            if row["symbol"] == "BTCUSDT":
                self.assertEqual(row["status"], "PROPOSED")
                self.assertEqual(row["provenance"]["single_symbol_coverage_receipts"], ["f" * 64])
                self.assertEqual(row["registration_status"], "NOT_REGISTERED")
            else:
                self.assertIn("INCOMPLETE_HISTORICAL_UNIVERSE", row["data_pending_reasons"])
        failed = next(row for row in before["candidates"] if row["symbol"] == "BTCUSDT")
        dedup = G.generate_page(self.spec, self.universe, [{"trial_id": failed["trial_id"], "status": "FAILED"}])
        self.assertNotIn(failed["trial_id"], identifiers(dedup))
        self.assertEqual(dedup["counts"]["registered_unique"], 0)

    def test_symbol_evidence_respects_full_dependency_span_and_frozen_data(self):
        self.universe["coverage"] = "incomplete"
        self.universe["symbol_coverage"] = [{
            "symbol": "BTCUSDT", "start": "2026-10-01T00:00:00Z", "end": "2026-10-15T00:00:00Z",
            "known_at": "2026-08-01T00:00:00Z", "data_sha256": self.spec["data_snapshot"]["sha256"],
            "receipt_sha256": "f" * 64,
        }]
        before = G.generate_page(self.spec, self.universe, [], limit=1)
        self.assertTrue(all(row["status"] == "DATA_PENDING" for row in before["candidates"]))
        receipt = self.universe["symbol_coverage"][0]
        receipt.update(start="2026-09-28T00:00:00Z", end="2026-10-16T00:00:00Z")
        with self.assertRaises(ValueError):
            G.generate_page(self.spec, self.universe, [], cursor=before["next_cursor"])
        self.spec["data_snapshot"]["sha256"] = "d" * 64
        result = G.generate_page(self.spec, self.universe, [])
        self.assertTrue(all(row["status"] == "DATA_PENDING" for row in result["candidates"]))

    def test_symbol_receipts_do_not_supply_cross_sectional_coverage(self):
        self.universe["coverage"] = "incomplete"
        self.universe["symbol_coverage"] = [
            {"symbol": symbol, "start": "2026-09-28T00:00:00Z", "end": "2026-10-16T00:00:00Z",
             "known_at": "2026-08-01T00:00:00Z", "data_sha256": self.spec["data_snapshot"]["sha256"],
             "receipt_sha256": "f" * 64}
            for symbol in ("BTCUSDT", "ETHUSDT")
        ]
        family = self.spec["families"][0]
        target = family["expression"]["args"][0]
        family["expression"]["args"][0] = {"op": "rank_at_same_time", "scope": "full_point_in_time_universe", "args": [target]}
        page = G.generate_page(self.spec, self.universe, [])
        self.assertTrue(page["candidates"])
        self.assertTrue(all(row["cross_sectional"] and row["status"] == "DATA_PENDING" for row in page["candidates"]))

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

    def test_duplicate_science_merges_source_provenance_without_order_or_identity_changes(self):
        original = G.generate_page(self.spec, self.universe, [], limit=100)
        first = deepcopy(self.spec['families'][0])
        self.spec['families'].append(deepcopy(first))
        self.assertEqual(G.generate_page(self.spec, self.universe, [], limit=100), original)
        other = deepcopy(first)
        other.update(family_id='z_independent_source', source_ref='https://example.test/primary')
        self.spec['families'] = [first, other]
        combined = G.generate_page(self.spec, self.universe, [], limit=100)
        self.spec['families'].reverse()
        self.assertEqual(G.generate_page(self.spec, self.universe, [], limit=100), combined)
        stripped = deepcopy(combined)
        expected = [{'family_id': first['family_id'], 'source_ref': first['source_ref']},
                    {'family_id': other['family_id'], 'source_ref': other['source_ref']}]
        for row in stripped['candidates']:
            self.assertEqual(row.pop('family_provenance'), expected)
        self.assertEqual(stripped, original)
        self.assertEqual(identifiers(combined), identifiers(original))
        combined['candidates'][0]['family_provenance'][0]['source_ref'] = 'CALLER_EDIT'
        self.assertEqual(combined['candidates'][1]['family_provenance'], expected)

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

    def test_selection_changes_reuse_trials_and_invalidate_cursor(self):
        original = G.generate_page(self.spec, self.universe, [], limit=1)
        before = G.generate_page(self.spec, self.universe, [], limit=100)
        history = [{"trial_id": row["trial_id"], "status": "FAILED"} for row in before["candidates"]]
        for field in ("maximum_survivors", "minimum_trades"):
            with self.subTest(field=field):
                changed = deepcopy(self.spec)
                changed["selection"][field] += 1
                after = G.generate_page(changed, self.universe, [], limit=100)
                self.assertEqual(identifiers(after), identifiers(before))
                replay = G.generate_page(changed, self.universe, history, limit=100)
                self.assertEqual(replay["candidates"], [])
                self.assertEqual(replay["history_coverage"]["status_counts"], {"FAILED": len(history)})
                self.assertEqual(replay["counts"]["duplicate_reused"], len(history))
                with self.assertRaises(ValueError):
                    G.generate_page(changed, self.universe, [], cursor=original["next_cursor"])

    def test_legacy_failed_trials_match_original_proposals_or_frozen_selection(self):
        original = G.generate_page(self.spec, self.universe, [], limit=100)["candidates"]
        old_records = [
            {**row, "trial_id": "rg1_" + G._hash({
                "candidate_id": row["candidate_id"], "frozen_context": row["frozen_context"]}),
             "status": "FAILED"}
            for row in original
        ]
        old_selection = {k:self.spec["selection"][k] for k in ("minimum_trades", "maximum_survivors")}
        self.spec["selection"]["maximum_survivors"] += 1
        proof = G.generate_page(self.spec, self.universe, iter(old_records), limit=100)
        self.assertEqual(proof["candidates"], [])
        self.assertEqual(proof["history_coverage"]["matched_unique_trials"], len(old_records))

        self.spec["historical_selections"] = [old_selection]
        flat = [{"trial_id": row["trial_id"], "status": "FAILED"} for row in old_records]
        proof = G.generate_page(self.spec, self.universe, iter(flat), limit=100)
        self.assertEqual(proof["candidates"], [])
        self.assertEqual(proof["legacy_history_selections_checked"], [
            old_selection, dict(old_selection, maximum_survivors=old_selection["maximum_survivors"] + 1)])
        self.assertEqual(proof["history_coverage"]["status_counts"], {"FAILED": len(flat)})

    def test_legacy_native_failure_keeps_original_registration_and_failure(self):
        row = G.generate_page(self.spec, self.universe, [], limit=1)["candidates"][0]
        old_id = "rg1_" + G._hash({
            "candidate_id": row["candidate_id"], "frozen_context": row["frozen_context"]})
        old_selection = {k:self.spec["selection"][k] for k in ("minimum_trades", "maximum_survivors")}
        self.spec["selection"]["minimum_trades"] += 1
        self.spec["historical_selections"] = [old_selection]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            chain = native_chain(root, old_id, final_state="FAILED")
            journal = root / "records/qfthin_research.jsonl"
            original = journal.read_bytes()
            page = G.generate_page(self.spec, self.universe, chain, limit=100)
            self.assertNotIn(row["trial_id"], identifiers(page))
            self.assertEqual(page["history_coverage"]["native_current_page"]["latest_state_counts"],
                             {"FAILED": 1})
            self.assertEqual(journal.read_bytes(), original)

    def test_old_cursor_still_filters_equivalent_durations_across_pages(self):
        self.spec["families"][0]["parameter_grid"]["lookback"] = ["1d", "24h"]
        first = G.generate_page(self.spec, self.universe, [], limit=1, scan_limit=1)
        row = first["candidates"][0]
        cursor = first["next_cursor"]
        cursor["seen_trial_ids"] = [
            G._trial_id(row["candidate_id"], row["frozen_context"],
                        legacy_selection=self.spec["selection"])
        ]
        emitted = [row["trial_id"]]
        while cursor is not None:
            page = G.generate_page(self.spec, self.universe, [], cursor=cursor, limit=1, scan_limit=1)
            emitted.extend(item["trial_id"] for item in page["candidates"])
            cursor = page["next_cursor"]
        self.assertEqual(len(emitted), len(set(emitted)))
        self.assertEqual(set(emitted), identifiers(G.generate_page(self.spec, self.universe, [], limit=10)))

    def test_missing_legacy_selection_keeps_digest_coverage_unknown(self):
        row = G.generate_page(self.spec, self.universe, [], limit=1)["candidates"][0]
        old_selection = {k:self.spec["selection"][k] for k in ("minimum_trades", "maximum_survivors")}
        old_id = G._trial_id(row["candidate_id"], row["frozen_context"], legacy_selection=old_selection)
        history = [{"trial_id": old_id, "status": "FAILED"}]
        self.spec["selection"]["maximum_survivors"] += 1
        page = G.generate_page(self.spec, self.universe, history, limit=10)
        self.assertEqual(page["history_coverage"]["unmatched_digest_only_records"], 1)
        self.assertEqual(page["history_coverage"]["status"], "UNKNOWN")
        self.assertEqual(page["candidates"][0]["dedup_status"], "UNVERIFIED_LEGACY")
        self.spec["historical_selections"] = [old_selection]
        page = G.generate_page(self.spec, self.universe, history, limit=10)
        self.assertNotIn(row["trial_id"], identifiers(page))
        self.assertEqual(page["history_coverage"]["status"], "MAPPED")

    def test_native_aliases_preserve_original_attempts_but_normalize_evaluations(self):
        before = G.generate_page(self.spec, self.universe, [], limit=10)
        old_selection = {k:self.spec["selection"][k] for k in ("minimum_trades", "maximum_survivors")}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            history = []
            states = ("READY", "RUNNING", "RESULT", "DECIDED")
            for row, state in zip(before["candidates"], states, strict=True):
                old_id = G._trial_id(row["candidate_id"], row["frozen_context"], legacy_selection=old_selection)
                history.extend(native_chain(root, old_id, final_state=state))
            history.extend(native_chain(root, before["candidates"][0]["trial_id"], final_state="FAILED",
                                        legacy_alias_of=history[0]["experiment_id"]))
            page = G.generate_page(self.spec, self.universe, history, limit=10)
            self.assertEqual(page["candidates"], [])
            lifecycle = page["history_coverage"]["native_current_page"]
            self.assertEqual(lifecycle["registered_unique"], 5)
            self.assertEqual(lifecycle["normalized_evaluation_count"], 4)
            self.assertEqual(set(lifecycle["latest_state_counts"]), {*states, "FAILED"})
            self.spec["historical_selections"] = [old_selection]
            self.spec["selection"]["maximum_survivors"] += 1
            self.spec["costs"]["commission_bps"] += 1
            page = G.generate_page(self.spec, self.universe, history, limit=10)
            self.assertEqual(len(page["candidates"]), 4)
            self.assertFalse(identifiers(page) & identifiers(before))
            self.assertEqual(page["history_coverage"]["matched_unique_trials"], 0)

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


class NativeJournalHistoryTests(unittest.TestCase):
    def setUp(self):
        self.spec, self.universe = G.example_spec(), catalogue()
        self.original = G.generate_page(self.spec, self.universe, [], limit=100)
        self.ids = [row["trial_id"] for row in self.original["candidates"]]

    def page(self, rows):
        return G.generate_page(self.spec, self.universe, iter(rows), limit=100)

    def foreign_trial(self):
        other = deepcopy(self.spec)
        other["costs"]["commission_bps"] += 1
        return G.generate_page(other, self.universe, [], limit=1)["candidates"][0]["trial_id"]

    def test_same_journal_isolates_foreign_bad_digest_like_the_producer(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            native_chain(root, "independent-native-control", final_state="READY")
            foreign = self.foreign_trial()
            native_chain(root, foreign, final_state="READY")
            ledger = root / "records/qfthin_research.jsonl"
            rows = [json.loads(line) for line in ledger.read_text().splitlines()]
            rows[-1]["record_id"] = "0" * 64
            ledger.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))
            before = ledger.read_bytes()
            records, original_isolation = F._offline_records(root, ["independent-native-control"])
            self.assertEqual(records["independent-native-control"]["latest"]["result"]["state"], "READY")
            self.assertEqual(original_isolation["count"], 1)
            with self.assertRaisesRegex(ValueError, "offline_journal_chain"):
                F._offline_records(root, [foreign])
            page = self.page(rows)
            self.assertEqual(identifiers(page), set(self.ids))
            coverage = page["history_coverage"]
            self.assertEqual(coverage["status"], "UNKNOWN")
            self.assertEqual(coverage["records"], 2)
            self.assertEqual(coverage["mapped_records"], 0)
            self.assertEqual(coverage["unmapped_records"], 1)
            self.assertEqual(coverage["isolated_native"]["records"], 1)
            example = coverage["isolated_native"]["examples"][0]
            self.assertEqual((example["record_number"], example["experiment_id"], example["record_id"]),
                             (2, foreign, "0" * 64))
            self.assertEqual(example["declared_state"], "READY")
            self.assertIn("native record digest changed", example["reason"])
            self.assertEqual(coverage["native_current_page"]["registered_unique"], 0)
            self.assertEqual(ledger.read_bytes(), before)

    def test_bad_foreign_row_still_fails_when_next_page_targets_it(self):
        with tempfile.TemporaryDirectory() as directory:
            rows = native_chain(Path(directory), self.ids[-1], final_state="READY")
            rows[0]["record_id"] = "0" * 64
            cursor, proposed = None, set()
            for _ in self.ids[:-1]:
                page = G.generate_page(self.spec, self.universe, iter(rows), cursor=cursor,
                                       limit=1, scan_limit=1)
                proposed.update(identifiers(page))
                self.assertEqual(page["history_coverage"]["isolated_native"]["records"], 1)
                self.assertEqual(page["history_coverage"]["status"], "UNKNOWN")
                cursor = page["next_cursor"]
            self.assertEqual(proposed, set(self.ids[:-1]))
            with self.assertRaisesRegex(ValueError, "native record digest changed"):
                G.generate_page(self.spec, self.universe, iter(rows), cursor=cursor,
                                limit=1, scan_limit=1)

    def test_isolated_failed_rows_remain_in_raw_denominator_with_bounded_examples(self):
        with tempfile.TemporaryDirectory() as directory:
            rows = native_chain(Path(directory), self.foreign_trial(), final_state="FAILED")
            rows[-1]["record_id"] = "0" * 64
            # Repeated exports repeat raw observations, not the count of trials.
            page = self.page(rows * 4)
            self.assertEqual(identifiers(page), set(self.ids))
            coverage = page["history_coverage"]
            self.assertEqual(coverage["records"], 12)
            self.assertEqual(coverage["mapped_records"], 8)
            self.assertEqual(coverage["unmapped_records"], 0)
            self.assertEqual(coverage["isolated_native"]["records"], 4)
            self.assertEqual(coverage["status_counts"], {"READY": 4, "RUNNING": 4, "FAILED": 4})
            self.assertEqual(len(coverage["isolated_native"]["examples"]), 3)
            self.assertEqual(coverage["matched_unique_trials"], 0)
            self.assertEqual(coverage["native_current_page"]["registered_unique"], 0)
            self.assertEqual(coverage["native_current_page"]["durable_conclusions"], "UNKNOWN")

    def test_real_writer_states_suppress_duplicates_without_asserting_execution(self):
        for state in ("READY", "RUNNING", "RESULT", "DECIDED", "FAILED"):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                native_chain(root, self.ids[0], final_state=state)
                rows = [json.loads(line) for line in (root / "records/qfthin_research.jsonl").read_text().splitlines()]
                page = self.page(rows)
                self.assertEqual(identifiers(page), set(self.ids[1:]))
                self.assertEqual(page["counts"]["duplicate_reused"], 1)
                self.assertEqual(page["counts"]["registered_unique"], 0)
                lifecycle = page["history_coverage"]["native_current_page"]
                self.assertEqual(lifecycle["registered_unique"], 1)
                self.assertEqual(lifecycle["latest_state_counts"], {state: 1})
                self.assertEqual(lifecycle["admission_and_result_artifacts"], "NOT_VERIFIED")
                self.assertEqual(lifecycle["durable_conclusions"], "UNKNOWN")

    def test_real_writer_hash_is_not_the_generator_compact_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            rows = native_chain(Path(directory), self.ids[0], final_state="READY")
            body = {key: value for key, value in rows[0].items() if key != "record_id"}
            self.assertIn("合成", body["result"]["spec"]["hypothesis"])
            self.assertEqual(rows[0]["record_id"], F.digest(body))
            self.assertNotEqual(rows[0]["record_id"], G._hash(body))
            self.assertEqual(self.page(rows)["counts"]["duplicate_reused"], 1)
            rows[0]["record_id"] = G._hash(body)
            with self.assertRaisesRegex(ValueError, "native record digest"):
                self.page(rows)

    def test_changed_digest_or_missing_origin_cannot_reopen_a_trial(self):
        with tempfile.TemporaryDirectory() as directory:
            original = native_chain(Path(directory), self.ids[0], final_state="FAILED")
            changed = deepcopy(original)
            changed[-1]["result"]["state"] = "RESULT"
            with self.assertRaisesRegex(ValueError, "native record digest"):
                self.page(changed)
            with self.assertRaisesRegex(ValueError, "READY origin missing"):
                self.page(original[1:])

    def test_rehashed_invalid_corrections_do_not_claim_a_valid_lifecycle(self):
        with tempfile.TemporaryDirectory() as directory:
            original = native_chain(Path(directory), self.ids[0])
            for label, index, change in (
                ("parent", 1, lambda r: r.update(correction_of="f" * 64)),
                ("registration", 1, lambda r: r["result"].update(registration_record_id="f" * 64)),
                ("recipe", 2, lambda r: r["result"].update(recipe_key="f" * 64)),
                ("decision-result", 3, lambda r: r["result"].update(result_record_id="f" * 64)),
                ("skipped-running", 1, lambda r: r["result"].update(state="RESULT")),
            ):
                with self.subTest(label=label):
                    rows = deepcopy(original)
                    change(rows[index])
                    rehash_original(rows[index])
                    with self.assertRaisesRegex(ValueError, "native lifecycle link"):
                        self.page(rows[:index + 1])

    def test_unknown_or_forked_state_cannot_masquerade_as_completion(self):
        with tempfile.TemporaryDirectory() as directory:
            original = native_chain(Path(directory), self.ids[0], final_state="RUNNING")
            rows = deepcopy(original)
            rows[-1]["result"]["state"] = "UNKNOWN"
            rehash_original(rows[-1])
            with self.assertRaisesRegex(ValueError, "invalid native trial record"):
                self.page(rows)
            # Rename only a continuation into another generated trial. Rehashing
            # does not make its missing registration or old parent valid.
            rows = deepcopy(original)
            rows[-1]["experiment_id"] = self.ids[1]
            rehash_original(rows[-1])
            with self.assertRaisesRegex(ValueError, "READY origin missing"):
                self.page(rows)

    def test_failed_original_stays_deduplicated_after_campaign_rename_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            rows = native_chain(Path(directory), self.ids[0], final_state="FAILED")
            self.spec["campaign_id"] = "重新开会话"
            self.spec["revision"] = 99
            self.spec["families"][0]["family_id"] = "renamed-again"
            first = G.generate_page(self.spec, self.universe, iter(rows), limit=1)
            remainder = G.generate_page(self.spec, self.universe, iter(rows),
                                        cursor=first["next_cursor"], limit=100)
            fresh = self.page(rows)
            self.assertEqual(identifiers(first) | identifiers(remainder), set(self.ids[1:]))
            self.assertEqual(identifiers(fresh), set(self.ids[1:]))
            self.assertEqual(fresh["history_coverage"]["native_current_page"]["latest_state_counts"], {"FAILED": 1})

    def test_repeated_exports_and_legacy_records_preserve_distinct_denominators(self):
        with tempfile.TemporaryDirectory() as directory:
            rows = native_chain(Path(directory), self.ids[0], final_state="FAILED")
            legacy = native_chain(Path(directory), "legacy-unmappable", final_state="READY")
            flat = [{"trial_id": self.ids[1], "status": "FAILED", "experiment_id": "flat-export-label"},
                    {"generator_trial_id": self.ids[2], "status": "RUNNING"}]
            page = self.page(rows + rows + legacy + flat)
            self.assertEqual(identifiers(page), {self.ids[3]})
            history = page["history_coverage"]
            self.assertEqual(history["status"], "UNKNOWN")
            self.assertEqual(history["records"], len(rows) * 2 + len(legacy) + len(flat))
            self.assertEqual(history["unmapped_records"], 1)
            self.assertEqual(history["matched_unique_trials"], 3)
            self.assertEqual(history["native_current_page"]["registered_unique"], 1)
            self.assertEqual(history["native_current_page"]["latest_state_counts"], {"FAILED": 1})
            self.assertEqual(history["flat_rows_with_native_fields"], 1)

    def test_explicit_flat_identity_survives_native_looking_metadata(self):
        for field in ("generator_trial_id", "trial_id"):
            with self.subTest(field=field):
                flat = {field: self.ids[0], "experiment_id": "legacy-native-name",
                        "record_id": "a" * 64, "result": {"state": "FAILED"}, "status": "FAILED"}
                page = self.page([flat])
                self.assertEqual(identifiers(page), set(self.ids[1:]))
                self.assertEqual(page["history_coverage"]["matched_unique_trials"], 1)
                self.assertEqual(page["history_coverage"]["unmapped_records"], 0)
                self.assertEqual(page["history_coverage"]["native_current_page"]["registered_unique"], 0)
                self.assertEqual(page["history_coverage"]["flat_rows_with_native_fields"], 1)

    def test_explicit_native_classification_cannot_bypass_validation_with_flat_id(self):
        with tempfile.TemporaryDirectory() as directory:
            rows = native_chain(Path(directory), self.ids[0], final_state="READY")
            rows[0].update(generator_trial_id=self.ids[0], record_id="a" * 64)
            with self.assertRaises(ValueError):
                self.page(rows)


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

    def test_cli_reads_real_native_journal_without_writing_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            spec = G.example_spec()
            initial = G.generate_page(spec, catalogue(), [], limit=100)
            identity = initial["candidates"][0]["trial_id"]
            native_chain(root, identity, final_state="FAILED")
            history = root / "records/qfthin_research.jsonl"
            before = history.read_bytes()
            sp, up = root / "spec.json", root / "universe.json"
            sp.write_text(json.dumps(spec), encoding="utf-8")
            up.write_text(json.dumps(catalogue()), encoding="utf-8")
            result = self.run_cli("--spec", sp, "--universe", up, "--history", history, "--limit", 100)
            self.assertEqual(result.returncode, 0, result.stderr)
            page = json.loads(result.stdout)
            self.assertNotIn(identity, identifiers(page))
            self.assertEqual(page["history_coverage"]["native_current_page"]["latest_state_counts"], {"FAILED": 1})
            self.assertEqual(history.read_bytes(), before)

    def test_cli_isolates_foreign_digest_failure_without_erasing_originals(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            spec = G.example_spec()
            other = deepcopy(spec)
            other["costs"]["commission_bps"] += 1
            foreign = G.generate_page(other, catalogue(), [], limit=1)["candidates"][0]["trial_id"]
            rows = native_chain(root, foreign, final_state="READY")
            rows[0]["record_id"] = "0" * 64
            history = root / "records/qfthin_research.jsonl"
            history.write_text(json.dumps(rows[0]) + "\n")
            before = history.read_bytes()
            sp, up = root / "spec.json", root / "universe.json"
            sp.write_text(json.dumps(spec))
            up.write_text(json.dumps(catalogue()))
            result = self.run_cli("--spec", sp, "--universe", up, "--history", history)
            self.assertEqual(result.returncode, 0, result.stderr)
            page = json.loads(result.stdout)
            self.assertEqual(len(page["candidates"]), 4)
            self.assertEqual(page["history_coverage"]["isolated_native"]["records"], 1)
            self.assertEqual(page["history_coverage"]["status"], "UNKNOWN")
            sp.write_text(json.dumps(other))
            target = self.run_cli("--spec", sp, "--universe", up, "--history", history)
            self.assertNotEqual(target.returncode, 0)
            self.assertIn("native record digest changed", target.stderr)
            self.assertEqual(history.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

