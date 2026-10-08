"""Only pure fixtures; no Worker startup, filesystem probes, model or network.

Run: python3 -B tests/test_research_storage_budget.py
"""

import ast
import copy
from datetime import datetime, timedelta
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runtime/worker"))
import qf_research_storage_budget as storage

PROJECT_ID = "fixture-original-project"
PROJECT_ROOTS = [r"D:\quant-fabric\research", r"D:\quant-fabric\.qf_ra"]


def sample(at, *, identity="current", persistent=101_000_000, free=20_000_000_000):
    return {"sample_id": identity, "source": "fixture:existing-volume-and-allocated-scope",
            "observed_at": at, "drive": "D:", "volume_id": "fixture-volume-id",
            "capacity_bytes": 100_000_000_000, "free_bytes": free,
            "persistent_bytes": persistent, "persistent_basis": "measured_allocated_persistent_bytes",
            "persistent_scope": storage.PERSISTENT_SCOPE,
            "project_id": PROJECT_ID, "persistent_roots": list(PROJECT_ROOTS)}


class StorageTests(unittest.TestCase):
    def setUp(self):
        at = "2026-10-09T08:00:00+08:00"
        self.args = {
            "at": at, "adopted_at": "2026-10-08T23:30:00+08:00",
            "day_start": sample("2026-10-09T06:00:00+08:00", identity="baseline", persistent=100_000_000),
            "current": sample(at),
            "project_scope": {"project_id": PROJECT_ID, "persistent_roots": list(PROJECT_ROOTS),
                              "source": "fixture:original-consumer-controlled-roots"},
            "request": {"task_id": "fixture-task", "input_sha256": "a" * 64,
                        "persistent_growth_bound_bytes": 10_000_000, "temp_peak_bound_bytes": 20_000_000,
                        "peak_bound_bytes": 30_000_000,
                        "bounds_source": "fixture:allocated-upper-bound", "bounds_basis": "allocated_bytes_upper_bound"},
            "recovery": {"source": "fixture:existing-recovery-policy", "observed_at": at,
                         "volume_id": "fixture-volume-id",
                         "reserve_bytes": 5_000_000_000},
            "pending": {"source": "fixture:existing-owner-lease", "observed_at": at,
                        "volume_id": "fixture-volume-id",
                        "project_id": PROJECT_ID, "persistent_roots": list(PROJECT_ROOTS),
                        "persistent_growth_bytes": 0, "peak_bytes": 0},
            "input_index": {"source": "fixture:existing-index", "observed_at": at,
                            "complete": True, "entries": []},
        }

    def decision(self):
        return storage.evaluate_admission(**self.args)

    def blocked(self, code):
        result = self.decision()
        self.assertFalse(result["admission_allowed"])
        self.assertIn(code, result["blockers"])
        return result

    def test_allow_with_sourced_measurements_and_bounds(self):
        result = self.decision()
        self.assertTrue(result["admission_allowed"])
        self.assertEqual(result["net_bytes"], 1_000_000)
        self.assertEqual(result["projected_persistent_growth_bytes"], 11_000_000)
        self.assertEqual(result["residual_free_bytes"], 19_970_000_000)
        self.assertFalse(result["reservation_created"])
        self.assertFalse(result["automatic_deletion_authorized"])
        self.assertEqual(result["project_id"], PROJECT_ID)
        self.assertEqual(result["applies_to"], "requested_project_task_only")

    def test_unrelated_d_growth_does_not_consume_project_cap(self):
        self.args["current"]["free_bytes"] -= 3_000_000_000
        result = self.decision()
        self.assertTrue(result["admission_allowed"])
        self.assertEqual(result["measurement"]["volume_net_bytes"], 3_000_000_000)
        self.assertEqual(result["net_bytes"], 1_000_000)
        self.assertEqual(result["projected_persistent_growth_bytes"], 11_000_000)
        self.assertEqual(result["daily_headroom_bytes"], 1_999_000_000)

    def test_unrelated_d_growth_affects_reserve_not_project_cap(self):
        self.args["current"]["free_bytes"] = 5_029_999_999
        result = self.blocked("recovery_reserve_would_be_breached")
        self.assertEqual(result["net_bytes"], 1_000_000)
        self.assertNotIn("daily_persistent_cap_exceeded", result["blockers"])
        self.assertNotIn("daily_persistent_cap_would_exceed", result["blockers"])

    def test_unrelated_d_release_cannot_mask_project_over_cap(self):
        self.args["current"]["free_bytes"] += 3_000_000_000
        self.args["current"]["persistent_bytes"] = 2_100_000_001
        result = self.blocked("daily_persistent_cap_exceeded")
        self.assertEqual(result["measurement"]["volume_net_bytes"], -3_000_000_000)
        self.assertEqual(result["net_bytes"], 2_000_000_001)

    def test_no_whole_d_persistent_measurement_required(self):
        self.args["current"]["whole_d_persistent_bytes"] = None
        self.args["day_start"]["whole_d_persistent_bytes"] = None
        self.assertTrue(self.decision()["admission_allowed"])

    def test_original_consumer_must_supply_sourced_project_scope(self):
        self.args["project_scope"]["source"] = None
        self.blocked("project_scope_unknown")
        self.args["project_scope"] = None
        self.blocked("project_scope_unknown")

    def test_scope_subset_or_other_project_cannot_substitute(self):
        for key, value in (("persistent_roots", [PROJECT_ROOTS[0]]), ("project_id", "other-project")):
            with self.subTest(key=key):
                args = copy.deepcopy(self.args)
                self.args["day_start"][key] = copy.deepcopy(value)
                self.args["current"][key] = copy.deepcopy(value)
                result = self.blocked("project_measurement_scope_mismatch")
                self.assertIsNone(result["net_bytes"])
                self.args = args

    def test_scope_change_between_samples_has_unknown_project_net(self):
        self.args["current"]["persistent_roots"] = [r"D:\quant-fabric\other-research"]
        result = storage.measure_interval(self.args["day_start"], self.args["current"])
        self.assertIsNone(result["net_bytes"])
        self.assertIsNone(result["persistent_roots"])
        self.blocked("project_measurement_scope_mismatch")

    def test_order_and_case_do_not_change_root_set(self):
        self.args["current"]["persistent_roots"] = [root.upper() for root in reversed(PROJECT_ROOTS)]
        self.assertTrue(self.decision()["admission_allowed"])

    def test_whole_drive_unc_escape_duplicate_and_overlapping_roots_rejected(self):
        cases = [["D:\\"], [r"C:\quant-fabric"], [r"\\host\share\research"],
                 [r"D:\quant-fabric\..\unrelated"], [PROJECT_ROOTS[0]] * 2,
                 [r"D:\quant-fabric", PROJECT_ROOTS[0]], [PROJECT_ROOTS[0]] * 17]
        for roots in cases:
            with self.subTest(roots=roots):
                self.args["project_scope"]["persistent_roots"] = roots
                with self.assertRaises(ValueError):
                    self.decision()

    def test_pending_daily_growth_is_bound_to_project_roots(self):
        self.args["pending"]["project_id"] = "other-project"
        self.args["pending"]["persistent_growth_bytes"] = 3_000_000_000
        self.args["pending"]["peak_bytes"] = 3_000_000_000
        result = self.blocked("pending_capacity_unknown")
        self.assertIsNone(result["projected_persistent_growth_bytes"])

    def test_other_project_pending_peak_does_not_inflate_daily_growth(self):
        # Existing consumer separates this project's growth from aggregate D peaks.
        self.args["pending"]["peak_bytes"] = 3_000_000_000
        result = self.decision()
        self.assertTrue(result["admission_allowed"])
        self.assertEqual(result["projected_persistent_growth_bytes"], 11_000_000)
        self.assertEqual(result["residual_free_bytes"], 16_970_000_000)

    def test_legacy_whole_d_scope_is_not_relabelled_as_project(self):
        self.args["current"]["persistent_scope"] = "D:all_persistent_allocations_excluding_temp"
        self.blocked("persistent_net_growth_unknown")

    def test_unrelated_project_counters_are_not_reported_as_ours(self):
        counter = {"bytes": 3_000_000_000, "basis": "measured_io_write_bytes", "source": "fixture",
                   "volume_id": "fixture-volume-id", "project_id": "other-project",
                   "persistent_roots": list(PROJECT_ROOTS),
                   "start": self.args["day_start"]["observed_at"], "end": self.args["at"]}
        result = storage.measure_interval(self.args["day_start"], self.args["current"], {"write_bytes": counter})
        self.assertIsNone(result["write_bytes"])
        self.assertEqual(result["net_bytes"], 1_000_000)

    def test_window_before_at_and_after_0600(self):
        for at, expected in (("2026-10-09T05:59:59+08:00", "2026-10-08"),
                             ("2026-10-09T06:00:00+08:00", "2026-10-09"),
                             ("2026-10-09T06:00:01+08:00", "2026-10-09")):
            with self.subTest(at=at):
                result = storage.business_window(at)
                self.assertEqual(result["start"], expected + "T06:00:00+08:00")

    def test_utc_and_offsets_convert_across_date_and_boundary(self):
        for at, expected in (("2026-10-08T21:59:59Z", "2026-10-08"),
                             ("2026-10-08T22:00:00Z", "2026-10-09"),
                             ("2026-10-08T18:00:00-04:00", "2026-10-09")):
            with self.subTest(at=at):
                result = storage.business_window(at)
                self.assertEqual(result["start"], expected + "T06:00:00+08:00")
                self.assertEqual(result["original_at"], at)

    def test_adoption_strict_next_0600(self):
        for adopted, expected in (("2026-10-08T05:59:59+08:00", "2026-10-08"),
                                  ("2026-10-08T06:00:00+08:00", "2026-10-09"),
                                  ("2026-10-08T06:00:00.000001+08:00", "2026-10-09"),
                                  ("2026-10-07T22:00:00Z", "2026-10-09")):
            with self.subTest(adopted=adopted):
                result = storage.business_window(self.args["at"], adopted)
                self.assertEqual(result["first_full_window_start"], expected + "T06:00:00+08:00")

    def test_not_adopted_and_partial_window_do_not_claim_full_day(self):
        self.args["adopted_at"] = None
        self.blocked("not_adopted")
        self.args["adopted_at"] = "2026-10-09T07:00:00+08:00"
        self.blocked("before_first_full_window")
        self.args["adopted_at"] = "2026-10-10T07:00:00+08:00"
        self.blocked("adoption_in_future")

    def test_first_boundary_needs_measured_baseline(self):
        self.args["at"] = "2026-10-09T06:00:00+08:00"
        self.args["current"] = copy.deepcopy(self.args["day_start"])
        for key in ("pending", "recovery", "input_index"):
            self.args[key]["observed_at"] = self.args["at"]
        self.assertEqual(self.decision()["net_bytes"], 0)
        self.assertTrue(self.decision()["admission_allowed"])
        self.args["day_start"] = None
        self.blocked("day_start_persistent_measurement_unknown")

    def test_cross_boundary_does_not_apportion_or_reuse_yesterday(self):
        self.args["day_start"]["observed_at"] = "2026-10-08T06:00:00+08:00"
        result = self.blocked("day_start_persistent_measurement_unknown")
        self.assertIsNone(result["net_bytes"])
        self.assertEqual(result["measurement"]["daily_apportionment"], "NOT_PERFORMED")

    def test_utc_baseline_identity_is_same_business_instant(self):
        self.args["day_start"]["observed_at"] = "2026-10-08T22:00:00Z"
        self.assertTrue(self.decision()["admission_allowed"])

    def test_cap_exact_and_one_byte_over(self):
        self.args["current"]["persistent_bytes"] = 2_090_000_000
        self.assertEqual(self.decision()["projected_persistent_growth_bytes"], 2_000_000_000)
        self.assertTrue(self.decision()["admission_allowed"])
        self.args["current"]["persistent_bytes"] += 1
        self.blocked("daily_persistent_cap_would_exceed")

    def test_already_over_cap_even_with_zero_new_growth(self):
        self.args["current"]["persistent_bytes"] = 2_100_000_001
        self.args["request"]["persistent_growth_bound_bytes"] = 0
        self.blocked("daily_persistent_cap_exceeded")

    def test_pending_work_is_not_ignored(self):
        self.args["pending"].update(persistent_growth_bytes=2_000_000_000, peak_bytes=2_000_000_000)
        self.blocked("daily_persistent_cap_would_exceed")

    def test_missing_fields_never_become_zero(self):
        for key in ("persistent_bytes", "persistent_basis", "persistent_scope", "project_id", "persistent_roots"):
            with self.subTest(key=key):
                args = copy.deepcopy(self.args)
                del self.args["current"][key]
                result = self.blocked("persistent_net_growth_unknown")
                self.assertIsNone(result["net_bytes"])
                self.args = args
        self.args["pending"] = None
        self.blocked("pending_capacity_unknown")
        self.args["recovery"] = None
        self.blocked("recovery_reserve_unknown")

    def test_logical_size_is_not_persistent_measurement(self):
        self.args["current"]["persistent_basis"] = "logical_size_bytes"
        self.args["current"]["size_bytes"] = 123
        self.blocked("persistent_net_growth_unknown")
        self.args["request"]["bounds_basis"] = "logical_size_bytes"
        self.blocked("request_allocated_bounds_unknown")

    def test_free_space_and_recovery_floor_plus_temporary_peak(self):
        self.args["current"]["free_bytes"] = 5_030_000_000
        self.assertTrue(self.decision()["admission_allowed"])
        self.args["current"]["free_bytes"] -= 1
        self.blocked("recovery_reserve_would_be_breached")
        self.args["current"]["free_bytes"] = 29_999_999
        self.blocked("insufficient_free_space")

    def test_pending_peak_in_free_space_guard(self):
        self.args["current"]["free_bytes"] = 5_030_000_000
        self.args["pending"]["peak_bytes"] = 1
        self.blocked("recovery_reserve_would_be_breached")

    def test_missing_free_bytes_blocks(self):
        del self.args["current"]["free_bytes"]
        self.blocked("current_volume_measurement_unknown_or_stale")

    def test_stale_future_and_previous_window_samples_block(self):
        for at in ("2026-10-09T07:54:59+08:00", "2026-10-09T08:00:01+08:00",
                   "2026-10-09T05:59:59+08:00"):
            with self.subTest(at=at):
                self.args["current"]["observed_at"] = at
                self.blocked("current_volume_measurement_unknown_or_stale")

    def test_wrong_volume_and_capacity_do_not_prove_delta(self):
        for key, value in (("volume_id", "other-volume"), ("capacity_bytes", 100_000_000_001),
                           ("drive", "C:")):
            with self.subTest(key=key):
                args = copy.deepcopy(self.args)
                self.args["current"][key] = value
                result = self.decision()
                self.assertFalse(result["admission_allowed"])
                self.assertIsNone(result["net_bytes"])
                self.args = args

    def test_replay_duplicate_and_task_conflict(self):
        for task, digest, code in (("fixture-task", "a" * 64, "task_replay"),
                                   ("other-task", "a" * 64, "duplicate_input"),
                                   ("fixture-task", "b" * 64, "task_input_conflict")):
            for state in ("RUNNING", "COMPLETED", "FAILED"):
                with self.subTest(code=code, state=state):
                    self.args["input_index"]["entries"] = [{"task_id": task, "input_sha256": digest, "state": state}]
                    self.blocked(code)

    def test_unknown_partial_or_stale_index_blocks(self):
        self.args["input_index"]["complete"] = False
        self.blocked("input_deduplication_unknown")
        self.args["input_index"]["complete"] = True
        self.args["input_index"]["observed_at"] = "2026-10-09T07:00:00+08:00"
        self.blocked("input_deduplication_unknown")
        self.args["input_index"] = None
        self.blocked("input_deduplication_unknown")

    def test_input_index_is_bounded(self):
        self.args["input_index"]["entries"] = [{"task_id": "other", "input_sha256": "b" * 64}] * 257
        with self.assertRaisesRegex(ValueError, "input_index_bound"):
            self.decision()

    def test_measurement_categories_independent_and_unknown_preserved(self):
        counters = {key: {"bytes": number, "basis": basis, "source": "fixture:counter",
                          "volume_id": "fixture-volume-id",
                          "project_id": PROJECT_ID, "persistent_roots": list(PROJECT_ROOTS),
                          "start": self.args["day_start"]["observed_at"], "end": self.args["at"]}
                    for (key, basis), number in zip(storage.COUNTER_BASES.items(), (500, 900, 850, 700))}
        result = storage.measure_interval(self.args["day_start"], self.args["current"], counters)
        self.assertEqual([result[key] for key in storage.COUNTER_BASES], [500, 900, 850, 700])
        self.assertEqual(result["net_bytes"], 1_000_000)
        self.assertEqual(result["volume_net_bytes"], 0)
        del counters["write_bytes"]
        result = storage.measure_interval(self.args["day_start"], self.args["current"], counters)
        self.assertIsNone(result["write_bytes"])
        self.assertEqual(result["cleanup_bytes"], 850)

    def test_logical_mismatched_or_unsourced_counters_unknown(self):
        counter = {"bytes": 100, "basis": "logical_size_bytes", "source": "fixture",
                   "volume_id": "fixture-volume-id",
                   "project_id": PROJECT_ID, "persistent_roots": list(PROJECT_ROOTS),
                   "start": self.args["day_start"]["observed_at"], "end": self.args["at"]}
        for change in ({}, {"basis": storage.COUNTER_BASES["write_bytes"], "source": None},
                       {"basis": storage.COUNTER_BASES["write_bytes"], "end": "2026-10-09T07:00:00+08:00"}):
            with self.subTest(change=change):
                result = storage.measure_interval(self.args["day_start"], self.args["current"],
                                                  {"write_bytes": {**counter, **change}})
                self.assertIsNone(result["write_bytes"])

    def test_negative_net_does_not_expand_daily_budget(self):
        self.args["current"]["persistent_bytes"] = 0
        self.args["request"]["persistent_growth_bound_bytes"] = 2_000_000_001
        self.args["request"]["peak_bound_bytes"] = 2_020_000_001
        result = self.blocked("daily_persistent_cap_would_exceed")
        self.assertEqual(result["net_bytes"], -100_000_000)
        self.assertEqual(result["daily_headroom_bytes"], storage.DAILY_CAP_BYTES)

    def test_originals_unchanged_and_repeat_call_identical(self):
        self.args["current"]["native_unknown_metadata"] = {"original": [None, "keep"]}
        original = copy.deepcopy(self.args)
        first, second = self.decision(), self.decision()
        self.assertEqual(first, second)
        first["window"]["start"] = "changed-output"
        self.assertEqual(self.args, original)

    def test_measurement_originals_unchanged(self):
        counters = {"write_bytes": {"bytes": 5, "basis": "measured_io_write_bytes",
                    "volume_id": "fixture-volume-id",
                    "project_id": PROJECT_ID, "persistent_roots": list(PROJECT_ROOTS),
                    "source": "fixture", "start": self.args["day_start"]["observed_at"], "end": self.args["at"]}}
        original = copy.deepcopy((self.args, counters))
        storage.measure_interval(self.args["day_start"], self.args["current"], counters)
        self.assertEqual((self.args, counters), original)

    def test_sourceless_sample_is_unknown_not_measured_zero(self):
        self.args["current"]["source"] = None
        result = self.blocked("persistent_net_growth_unknown")
        self.assertIsNone(result["net_bytes"])

    def test_equal_time_changed_measurement_cannot_prove_zero(self):
        self.args["current"]["observed_at"] = self.args["day_start"]["observed_at"]
        self.assertIsNone(self.decision()["net_bytes"])

    def test_inconsistent_pending_peak_rejected(self):
        self.args["pending"].update(persistent_growth_bytes=1, peak_bytes=0)
        with self.assertRaisesRegex(ValueError, "pending_peak_below_persistent_growth"):
            self.decision()

    def test_runtime_audit_observes_no_io_in_pure_interfaces(self):
        active = [True]
        events = []

        def audit(event, args):
            if active[0] and (event == "open" or event.startswith(("socket.", "subprocess.", "os."))):
                events.append(event)
                raise AssertionError("unexpected_io:" + event)

        sys.addaudithook(audit)
        try:
            self.decision()
            storage.business_window(self.args["at"], self.args["adopted_at"])
            storage.measure_interval(self.args["day_start"], self.args["current"])
        finally:
            active[0] = False
        self.assertEqual(events, [])

    def test_invalid_bytes_bool_float_negative_and_unbounded(self):
        for value in (True, 1.5, -1, 2**63, "100"):
            with self.subTest(value=value):
                self.args["current"]["free_bytes"] = value
                with self.assertRaises(ValueError):
                    self.decision()

    def test_naive_timestamps_rejected(self):
        with self.assertRaisesRegex(ValueError, "aware_timestamp_required"):
            storage.business_window("2026-10-09T06:00:00")

    def test_replacement_overlap_in_peak_is_not_hidden_by_zero_net(self):
        self.args["request"].update(persistent_growth_bound_bytes=0, temp_peak_bound_bytes=0,
                                    peak_bound_bytes=16_000_000_000)
        self.blocked("recovery_reserve_would_be_breached")

    def test_missing_or_understated_peak_is_backpressure(self):
        del self.args["request"]["peak_bound_bytes"]
        self.blocked("request_allocated_bounds_unknown")
        self.args["request"]["peak_bound_bytes"] = 1
        self.blocked("request_peak_bound_below_growth_and_temp")

    def test_unsupported_scope_is_not_project_daily_growth(self):
        self.args["current"]["persistent_scope"] = "researchcache-only"
        self.blocked("persistent_net_growth_unknown")

    def test_other_volume_reserve_and_pending_not_reused(self):
        self.args["recovery"]["volume_id"] = "other-volume"
        self.blocked("recovery_reserve_unknown")
        self.args["pending"]["volume_id"] = "other-volume"
        self.blocked("pending_capacity_unknown")

    def test_stale_reserve_pending_or_unsourced_zero_unknown(self):
        for key, code in (("pending", "pending_capacity_unknown"), ("recovery", "recovery_reserve_unknown")):
            for field, value in (("observed_at", "2026-10-09T07:00:00+08:00"), ("source", None)):
                with self.subTest(key=key, field=field):
                    args = copy.deepcopy(self.args)
                    self.args[key][field] = value
                    self.blocked(code)
                    self.args = args

    def test_cross_year_window_in_utc(self):
        result = storage.business_window("2026-12-31T22:00:00Z", "2026-12-31T21:00:00Z")
        self.assertEqual(result["start"], "2027-01-01T06:00:00+08:00")
        self.assertEqual(result["first_full_window_start"], result["start"])

    def test_free_space_delta_does_not_invent_persistent_or_io(self):
        self.args["current"].pop("persistent_bytes")
        self.args["current"]["free_bytes"] -= 123
        result = storage.measure_interval(self.args["day_start"], self.args["current"])
        self.assertEqual(result["volume_net_bytes"], 123)
        for key in ("net_bytes", *storage.COUNTER_BASES):
            self.assertIsNone(result[key])

    def test_cleanup_does_not_discount_independent_write_or_peak(self):
        counters = {key: {"bytes": count, "basis": storage.COUNTER_BASES[key], "source": "fixture",
                         "project_id": PROJECT_ID, "persistent_roots": list(PROJECT_ROOTS),
                         "volume_id": "fixture-volume-id", "start": self.args["day_start"]["observed_at"],
                         "end": self.args["at"]}
                    for key, count in (("write_bytes", 30_000_000_000), ("cleanup_bytes", 30_000_000_000))}
        result = storage.measure_interval(self.args["day_start"], self.args["current"], counters)
        self.assertEqual(result["write_bytes"], 30_000_000_000)
        self.assertEqual(result["cleanup_bytes"], 30_000_000_000)
        self.assertIsNone(result["temp_peak_bytes"])
        self.assertEqual(result["net_bytes"], 1_000_000)

    def test_replayed_or_reverse_sample_rejected(self):
        before = self.args["day_start"]
        after = copy.deepcopy(self.args["current"])
        after["sample_id"] = before["sample_id"]
        with self.assertRaisesRegex(ValueError, "replayed_sample_identity"):
            storage.measure_interval(before, after)
        with self.assertRaisesRegex(ValueError, "nonincreasing_interval"):
            storage.measure_interval(self.args["current"], before)

    def test_many_utc_instants_match_half_open_shanghai_windows(self):
        base = datetime.fromisoformat("2026-10-07T00:00:00+00:00")
        for minute in range(0, 4 * 24 * 60, 13):
            instant = base + timedelta(minutes=minute)
            window = storage.business_window(instant.isoformat())
            start, end = map(datetime.fromisoformat, (window["start"], window["end"]))
            self.assertLessEqual(start, instant)
            self.assertLess(instant, end)
            self.assertEqual(end - start, timedelta(days=1))
            self.assertEqual(start.hour, 6)

    def test_module_has_no_io_or_existing_runtime_imports(self):
        tree = ast.parse(Path(storage.__file__).read_text(encoding="utf-8"))
        imports = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        imports |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        self.assertEqual(imports, {"datetime", "pathlib", "re", "zoneinfo"})
        calls = {node.func.id for node in ast.walk(tree)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
        self.assertFalse(calls & {"open", "eval", "exec", "__import__"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
