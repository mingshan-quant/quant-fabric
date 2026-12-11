"""The read-only projection cannot invent throughput or interrupt research."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core/producer"), str(ROOT / "core/runner"), str(ROOT)]
import supply_core as S
from producer import native_daily_summary as D, freqai_research as F



class SteppedClock:
    """perf_counter that advances 1 us per call: ordered, but never near the deadline."""
    def __init__(self):
        self.ticks = 0

    def perf_counter_ns(self):
        self.ticks += 1
        return self.ticks * 1000

    def perf_counter(self):
        return self.perf_counter_ns() / 1e9

class OperationalSnapshot(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "state").mkdir()
        (self.root / "records").mkdir()
        self.journal = self.root / "records/qfthin_research.jsonl"
        self.journal.touch()
        self.now = datetime(2026, 11, 26, 5, 0, 0, tzinfo=timezone.utc)
        self.session = "a" * 32
        # The observation stops at a 0.5 s wall-clock deadline; on a loaded CI machine
        # that cut these fixtures short. Step the clock 1 us per reading instead.
        self.enterContext(patch.object(D, "monotonic_clock", SteppedClock()))

    def clock(self, offset):
        return D._wire_time(self.now + timedelta(seconds=offset))

    def append(self, name, body, previous=None):
        return F.append_trial(self.root, name, body,
                              correction_of=previous and previous["record_id"])

    def pin(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = S.canonical(value) + b"\n"
        path.write_bytes(raw)
        return dict(path=str(path), bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())

    def block(self, name="block", members=None, *, age=0, decided=True, failed=False,
              result_timing=None, registration_offset=-20):
        members = {"a"*64: "ADVANCE", "b"*64: "INSUFFICIENT", "c"*64: "REJECT"} if members is None else members
        origin = self.append(name, dict(kind=D.COARSE_KIND, state="READY", members=list(members),
                                       registered_at=(self.clock(age+registration_offset)
                                                      if registration_offset is not None else None)))
        binding = dict(kind=D.COARSE_KIND, registration_record_id=origin["record_id"])
        running = self.append(name, dict(binding, state="RUNNING", started_at=self.clock(age-19)), origin)
        if failed:
            return self.append(name, dict(binding, state="FAILED", completed_at=self.clock(age-10),
                                          **(result_timing or {})), running)
        output = []
        for trial, state in members.items():
            pin = self.pin("records/" + name + "/members/" + trial + ".json",
                           dict(candidate=trial, state=state, trades=[{}, {}], costs={"net_usdt": "1"}))
            output.append(dict(trial=trial, state=state, trades=2, costs={"net_usdt": "1"},
                               path=pin["path"], sha256=pin["sha256"]))
        manifest = self.pin("records/" + name + "/RESULT.json", dict(members=output,
            rejected=[dict(trial="not-calculated", reason="FROZEN_PREPARATION_UNREADY",
                           economic_result="NOT_EVALUATED")]))
        result = self.append(name, dict(binding, state="RESULT", output=manifest,
                                       completed_at=self.clock(age-10), **(result_timing or {})), running)
        return self.append(name, dict(binding, state="DECIDED", result=result["record_id"],
                                      decided_at=self.clock(age-1)), result) if decided else result

    def fine(self, name="a"*64, *, completed=True, times=None, qualification=None, selected=5):
        times = times or dict(started_at=self.clock(-8), completed_at=self.clock(-5),
                              decided_at=self.clock(-2))
        start = D._utc(times["started_at"])
        pins = {key: self.pin("records/"+name+"/"+key+".json", [])
                for key in ("predictions", "candles")}
        spec = dict(hypothesis="same scientific ID fine evaluation", data_use="SEEN_DEVELOPMENT",
                    source_sha256=F.digest(Path(F.__file__).read_bytes()), pair="ETH/USDT:USDT",
                    selected=[selected], as_of=D._wire_time(start-timedelta(seconds=100)),
                    ready_at=D._wire_time(start-timedelta(seconds=90)), inputs=pins)
        origin = self.append(name, dict(kind=D.OFFLINE_KIND, state="READY", spec=spec))
        binding = dict(kind=D.OFFLINE_KIND, registration_record_id=origin["record_id"],
                       recipe_key=F._offline_spec_key(spec))
        running = self.append(name, dict(binding, state="RUNNING", started_at=times["started_at"]), origin)
        if not completed:return running
        result = self.append(name, dict(binding, state="RESULT", completed_at=times["completed_at"],
                                       output={"development": "only"}), running)
        decision = {"action": "KEEP"}
        if qualification is not None:decision["economic_qualification"] = qualification
        return self.append(name, dict(binding, state="DECIDED", result_record_id=result["record_id"],
                                      decided_at=times["decided_at"], decision=decision), result)

    def view(self, **kwargs):
        return D.write_operational_snapshot(self.root, session=kwargs.pop("session", self.session),
                                            action="TEST_OBSERVATION", now=kwargs.pop("now", self.now), **kwargs)

    def test_scientific_members_and_fine_claims_are_distinct_and_durable(self):
        self.block()
        self.fine()
        original = self.journal.read_bytes()
        first = self.view()
        self.assertEqual(first["status"], "OBSERVED")
        self.assertEqual(first["counts"]["coarse"]["unique_completed_trial_ids"], 3)
        self.assertIn("UNKNOWN_COST_DERIVATION", first["counts"]["coarse"]["target_net_new_completed"])
        self.assertEqual(first["counts"]["coarse"]["advance_candidates"], 1)
        self.assertEqual(first["counts"]["coarse"]["insufficient"], 1)
        self.assertEqual(first["counts"]["fine"]["new_claims"], 1)
        self.assertEqual(first["counts"]["fine"]["completed_decisions"], 1)
        self.assertEqual(first["counts"]["fine"]["new_hypotheses"], 0)
        self.assertEqual(first["counts"]["fine"]["economic_qualified"], "UNKNOWN")
        self.assertEqual(self.journal.read_bytes(), original)
        second = self.view()
        self.assertEqual(second["counts"], first["counts"])
        self.assertEqual(second["source"]["rows_read_this_poll"], 0)
        self.assertEqual(second["source"]["bytes_read_this_poll"], 0)

    def test_fast_screening_counts_separately_and_cannot_advance(self):
        for verdict, quarantined in [("REJECT", 0), ("ADVANCE", 1)]:
            with self.subTest(verdict=verdict):
                name = "mixed-" + verdict
                native, fast = verdict[0] * 64, verdict[1] * 64
                origin = self.append(name, dict(kind=D.COARSE_KIND, state="READY", members=[native, fast],
                                                registered_at=self.clock(-20)))
                bind = dict(kind=D.COARSE_KIND, registration_record_id=origin["record_id"])
                running = self.append(name, dict(bind, state="RUNNING", started_at=self.clock(-19)), origin)
                output = self.pin(f"records/{name}/RESULT.json", dict(
                    members=[dict(trial=native, state="ADVANCE", trades=42, sha256="a" * 64)],
                    screened=[dict(trial=fast, state=verdict, trades=31, sha256="b" * 64,
                                   source="FAST_SCREEN_NOT_SDK")]))
                result = self.append(name, dict(bind, state="RESULT", output=output,
                                                completed_at=self.clock(-10)), running)
                self.append(name, dict(bind, state="DECIDED", result=result["record_id"],
                                       decided_at=self.clock(-1)), result)
                observed = self.view()
                self.assertEqual(observed["source"]["quarantined_rows"], quarantined)
                coarse = observed["counts"]["coarse"]
                self.assertEqual(coarse["unique_completed_trial_ids"], 1)
                self.assertEqual(coarse["unique_screened_trial_ids"], 1)
                self.assertEqual(coarse["advance_candidates"], 1)

    def test_original_block_measurements_are_separate_from_qualification_and_new_science(self):
        self.block(result_timing={"wall_seconds": 2.5, "process_cpu_seconds": 1.25})
        self.fine(qualification="NOT_GRANTED")
        observed = self.view()
        performance = observed["performance"]
        self.assertEqual(performance["registered_members_per_block"], [{"members": 3, "blocks": 1}])
        expected = {"ready_to_running": 1, "running_to_result": 9,
                    "result_to_decision": 9, "ready_to_decision": 19}
        for key, seconds in expected.items():
            self.assertEqual(performance["lifecycle_seconds"][key]["mean"], seconds)
        self.assertEqual(performance["result_attempt_seconds"]["wall"]["sum"], 2.5)
        self.assertEqual(performance["result_attempt_seconds"]["self_process_cpu"]["sum"], 1.25)
        self.assertFalse(performance["complete_evaluation_cpu_or_capacity_estimate_available"])
        compliance = observed["counts"]["coarse"]["compliance"]
        self.assertEqual((compliance["eligible_lower_bound"], compliance["unknown_count"]), (0, 3))
        self.assertFalse(compliance["exact_target_gap_available"])
        qualification = observed["counts"]["fine"]["qualification"]
        self.assertEqual((qualification["eligible_lower_bound"], qualification["explicit_not_granted"],
                          qualification["unknown_count"]), (0, 1, 0))

    def test_recovery_final_attempt_is_never_reported_as_full_member_service_time(self):
        self.block(result_timing={"wall_seconds": 0.01, "process_cpu_seconds": 0.001})
        first = self.view()
        with self.journal.open("ab") as stream:stream.write(self.journal.read_bytes())
        second = self.view(session="b"*32)
        self.assertEqual(first["performance"], second["performance"])
        performance = second["performance"]
        self.assertEqual(performance["completed_blocks"], 1)
        self.assertEqual(performance["lifecycle_seconds"]["running_to_result"]["sum"], 9)
        self.assertEqual(performance["result_attempt_seconds"]["wall"]["sum"], 0.01)
        self.assertIn("LAST_ATTEMPT_ONLY", performance["result_attempt_coverage"])
        self.assertIn("DO_NOT_DIVIDE", performance["per_member_service_time"])

    @staticmethod
    def resource_usage(*, gaps=False):
        attempts = [{"start": {}, "end": {}}, {"start": {}, "end": {}}]
        if gaps:
            attempts.append({"start": {}, "end": None})
        return dict(schema="coarse_attempt_resources/v1",
            scope="CURRENT_PROCESS_ALL_THREADS_COARSE_ATTEMPT", includes_concurrent_preparation=True,
            coverage="GAPS" if gaps else "RECORDED_ATTEMPTS_CLOSED",
            gaps=["UNFINISHED_ATTEMPT"] if gaps else [], closed_attempts=2,
            unclosed_attempts=1 if gaps else 0, attempts=attempts,
            observed_process_cpu_seconds=2.15, observed_wall_seconds=4.2,
            work_unit_cost_status="UNKNOWN", work_unit_cpu_seconds=None, ranking_eligible=False)

    def test_recovered_resources_reach_snapshot_without_replacing_last_attempt_or_granting_cost(self):
        self.block(result_timing=dict(wall_seconds=.01, process_cpu_seconds=.002,
                                      resource_usage=self.resource_usage()))
        original = self.journal.read_bytes()
        first = self.view()
        performance = first["performance"]
        self.assertEqual(performance["result_attempt_seconds"]["self_process_cpu"]["sum"], .002)
        resources = performance["recorded_attempt_resources"]
        self.assertEqual((resources["receipt_blocks"], resources["blocks_with_resource_usage"],
                          resources["closed_attempts"], resources["observed_process_cpu_seconds"]), (1, 1, 2, 2.15))
        self.assertIn("ATTEMPTS_MAY_PRECEDE_WINDOW", resources["window_basis"])
        self.assertIn("NOT_EXCLUSIVE_ARM_CPU", resources["cpu_scope"])
        self.assertEqual(resources["complete_work_unit_cpu_seconds"], "UNKNOWN")
        self.assertFalse(resources["ranking_eligible"])
        self.assertFalse(performance["complete_evaluation_cpu_or_capacity_estimate_available"])
        with self.journal.open("ab") as stream:
            stream.write(original)
        self.assertEqual(self.view(session="b"*32)["performance"], performance)
        (self.root / D.OPERATIONAL_CACHE).unlink()
        self.assertEqual(self.view()["performance"], performance)

    def test_failed_attempt_resources_and_gaps_remain_in_resource_denominator(self):
        self.block("failed", {"a"*64: "REJECT"}, failed=True,
                   result_timing=dict(resource_usage=self.resource_usage(gaps=True)))
        self.block("legacy", {"b"*64: "REJECT"})
        observed = self.view()
        resources = observed["performance"]["recorded_attempt_resources"]
        self.assertEqual((resources["receipt_blocks"], resources["blocks_with_resource_usage"],
                          resources["legacy_or_invalid_resource_blocks"], resources["blocks_with_gaps"]), (2, 1, 1, 1))
        self.assertEqual((resources["closed_attempts"], resources["unclosed_attempts"]), (2, 1))
        self.assertEqual(resources["observed_process_cpu_seconds"], 2.15)
        self.assertEqual(observed["counts"]["coarse"]["failed_registered"], 1)
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 1)

    def test_malformed_optional_resources_do_not_hide_valid_results_or_grant_complete_cost(self):
        for replacement in ({"closed_attempts": True}, {"closed_attempts": 2**63},
                            {"observed_process_cpu_seconds": float("nan")},
                            {"unclosed_attempts": 1}, {"gaps": "not a list"}, {"attempts": []},
                            {"coverage": []}, {"coverage": {}},
                            {"ranking_eligible": True}, {"work_unit_cost_status": "COMPLETE"}):
            with self.subTest(replacement=replacement):
                self.assertEqual(D._op_attempt_fields({"resource_usage": dict(self.resource_usage(), **replacement)}),
                                 (None,) * 5)
        self.block(result_timing=dict(resource_usage=dict(self.resource_usage(), coverage=[])))
        observed = self.view()
        self.assertEqual(observed["status"], "OBSERVED")
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 3)
        resources = observed["performance"]["recorded_attempt_resources"]
        self.assertEqual((resources["blocks_with_resource_usage"], resources["legacy_or_invalid_resource_blocks"]), (0, 1))
        self.assertIsNone(resources["observed_process_cpu_seconds"])

    def test_no_attempt_reserved_failure_is_explicit_unknown_not_an_economic_zero(self):
        usage = dict(self.resource_usage(gaps=True), gaps=["NO_RECORDED_ATTEMPTS"],
                     closed_attempts=0, unclosed_attempts=0, attempts=[],
                     observed_process_cpu_seconds=0, observed_wall_seconds=0)
        self.block(failed=True, result_timing=dict(resource_usage=usage))
        observed = self.view()
        resources = observed["performance"]["recorded_attempt_resources"]
        self.assertEqual(resources["blocks_with_resource_usage"], 1)
        self.assertEqual(resources["blocks_with_gaps"], 1)
        self.assertEqual(resources["closed_attempts"], 0)
        self.assertEqual(resources["complete_work_unit_cpu_seconds"], "UNKNOWN")
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 0)

    def test_out_of_range_resource_count_keeps_scientific_facts(self):
        self.block(result_timing=dict(
            resource_usage=dict(self.resource_usage(), closed_attempts=2**63)))
        before = self.journal.read_bytes()
        observed = self.view()
        self.assertEqual(observed["status"], "OBSERVED")
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 3)
        resources = observed["performance"]["recorded_attempt_resources"]
        self.assertEqual(resources["legacy_or_invalid_resource_blocks"], 1)
        self.assertIsNone(resources["closed_attempts"])
        self.assertEqual(self.journal.read_bytes(), before)

    def test_large_durations_do_not_break_snapshot_or_publish_nonfinite_totals(self):
        first = dict(self.resource_usage(), observed_process_cpu_seconds=2**63,
                     observed_wall_seconds=1e308)
        second = dict(self.resource_usage(), observed_wall_seconds=1e308)
        self.block("first", {"a"*64: "REJECT"}, result_timing=dict(
            resource_usage=first, process_cpu_seconds=2**63, wall_seconds=1e308))
        self.block("second", {"b"*64: "REJECT"}, result_timing=dict(
            resource_usage=second, wall_seconds=1e308))
        observed = self.view()
        self.assertEqual(observed["status"], "OBSERVED")
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 2)
        resources = observed["performance"]["recorded_attempt_resources"]
        self.assertEqual(resources["blocks_with_resource_usage"], 2)
        self.assertEqual(resources["observed_process_cpu_seconds"], float(2**63))
        self.assertIsNone(resources["observed_wall_seconds"])
        recent = observed["performance"]["result_attempt_seconds"]
        self.assertEqual(recent["self_process_cpu"]["sum"], float(2**63))
        self.assertEqual(recent["wall"]["samples"], 2)
        self.assertIsNone(recent["wall"]["sum"])

    def test_performance_aggregation_cannot_read_member_or_result_payload_columns(self):
        self.block(result_timing={"wall_seconds": 2.5, "process_cpu_seconds": 1.25})
        expected = self.view()["performance"]
        with sqlite3.connect(self.root / D.OPERATIONAL_CACHE) as db:
            db.row_factory = sqlite3.Row
            denied_payload_reads = []
            def only_measurements(action, table, column, database, trigger):
                if action == sqlite3.SQLITE_READ and table == "experiments" and column in {
                        "members", "output", "recipe", "origin", "latest", "result_id"}:
                    denied_payload_reads.append(column)
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            db.set_authorizer(only_measurements)
            actual = D._op_performance(db, self.now)
        self.assertEqual(actual, expected)
        self.assertEqual(denied_payload_reads, [])

    def test_legacy_missing_attempt_timings_and_future_registration_preserve_counts(self):
        self.block("legacy", {"a"*64: "ADVANCE"}, registration_offset=None)
        self.block("future-ready", {"b"*64: "REJECT"}, registration_offset=10,
                   result_timing={"wall_seconds": -1, "process_cpu_seconds": True})
        observed = self.view()
        self.assertEqual(observed["status"], "OBSERVED")
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 2)
        performance = observed["performance"]
        self.assertEqual(performance["lifecycle_seconds"]["ready_to_running"]["missing_or_invalid"], 2)
        self.assertEqual(performance["lifecycle_seconds"]["running_to_result"]["samples"], 2)
        self.assertEqual(performance["result_attempt_seconds"]["wall"]["missing_or_invalid"], 2)
        self.assertEqual(performance["result_attempt_seconds"]["self_process_cpu"]["missing_or_invalid"], 2)

    def test_claimed_positive_or_missing_qualification_does_not_grant_economic_success(self):
        self.block()
        self.fine("a"*64, qualification="GRANTED")
        self.fine("b"*64, selected=15)
        self.fine("c"*64, qualification="NOT_GRANTED", selected=60)
        observed = self.view()
        qualification = observed["counts"]["fine"]["qualification"]
        self.assertEqual((qualification["eligible_lower_bound"], qualification["explicit_not_granted"],
                          qualification["unknown_count"]), (0, 1, 2))
        self.assertEqual(observed["counts"]["fine"]["economic_qualified"], "UNKNOWN")

    def test_same_window_different_ids_remain_unverified_science_not_target_progress(self):
        self.block("original", {"a"*64: "ADVANCE"})
        self.block("archive-sha-alias", {"b"*64: "ADVANCE"})
        observed = self.view()
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 2)
        compliance = observed["counts"]["coarse"]["compliance"]
        self.assertEqual((compliance["eligible_lower_bound"], compliance["unknown_count"]), (0, 2))
        self.assertIn("EQUIVALENT_REEVALUATION", compliance["missing_producer_evidence"][0])

    def test_result_without_decision_and_preparation_rejections_add_no_completed_science(self):
        self.block(decided=False)
        result = self.view()
        self.assertEqual(result["counts"]["coarse"]["unique_completed_trial_ids"], 0)
        self.assertEqual(result["counts"]["coarse"]["result_waiting_decision"], 3)
        self.assertEqual(result["counts"]["coarse"]["ready_registered"], 0)

    def test_existing_core_summaries_and_unrelated_offline_are_not_new_coarse_questions(self):
        with self.journal.open("ab") as stream:
            stream.write(S.canonical({"classification": "CORE_RESULT", "summary": {"legacy": True}})+b"\n")
        self.fine("other-offline")
        result = self.view()
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["counts"]["coarse"]["unique_completed_trial_ids"], 0)
        self.assertEqual(result["counts"]["fine"]["new_claims"], 0)
        self.assertEqual(result["counts"]["other_offline_identities"], 1)

    def test_old_completion_and_replayed_scientific_ids_never_become_net_new(self):
        self.block("old", {"a"*64: "ADVANCE"}, age=-90000)
        self.block("new", {"a"*64: "ADVANCE", "b"*64: "REJECT"})
        result = self.view()
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        self.assertEqual(result["counts"]["coarse"]["advance_candidates"], 0)

    def test_duplicate_rows_and_restart_are_idempotent(self):
        self.block()
        original = self.journal.read_bytes()
        first = self.view()
        with self.journal.open("ab") as stream:stream.write(original)
        later = self.view(session="b"*32)
        self.assertEqual(later["counts"], first["counts"])
        self.assertEqual(later["resources"]["observed_cgroup_average_cores"], "UNKNOWN")
        self.assertEqual(later["resources"]["filesystem_physical_net_bytes"], "UNKNOWN")

    def test_bounded_catchup_and_torn_last_row_do_not_claim_complete_coverage(self):
        self.block()
        full = self.journal.read_bytes()
        split = full.rfind(b"\n", 0, len(full)-1)+1
        self.journal.write_bytes(full[:split]+full[split:split+30])
        first = self.view(max_rows=1)
        self.assertEqual(first["source"]["rows_read_this_poll"], 1)
        self.assertFalse(first["source"]["caught_up"])
        for _ in range(4):partial = self.view(max_rows=1)
        self.assertEqual(partial["status"], "PARTIAL_SOURCE_UNKNOWN")
        self.assertEqual(partial["counts"]["coarse"]["unique_completed_trial_ids"], 0)
        with self.journal.open("ab") as stream:stream.write(full[split+30:])
        done = self.view()
        self.assertEqual(done["counts"]["coarse"]["unique_completed_trial_ids"], 3)
        self.assertTrue(done["source"]["caught_up"])

    def test_changed_manifest_or_lifecycle_is_unknown_and_retry_uses_original_row(self):
        self.block()
        manifest = self.root / "records/block/RESULT.json"
        original = manifest.read_bytes()
        manifest.write_bytes(original+b" ")
        bad = self.view()
        self.assertEqual(bad["status"], "PARTIAL_SOURCE_UNKNOWN")
        self.assertEqual(bad["counts"]["coarse"]["unique_completed_trial_ids"], 0)
        self.assertIn("operational_result_changed", bad["source"]["issue"])
        manifest.write_bytes(original)
        good = self.view()
        self.assertEqual(good["counts"]["coarse"]["unique_completed_trial_ids"], 3)

    def test_failed_blocks_and_reserved_inputs_are_not_completed(self):
        self.block(failed=True)
        result = self.view()
        self.assertEqual(result["counts"]["coarse"]["failed_registered"], 3)
        self.assertEqual(result["counts"]["coarse"]["unique_completed_trial_ids"], 0)

    def test_failed_attempt_then_first_valid_completion_counts_once(self):
        self.block("failed", {"a"*64: "ADVANCE"}, failed=True)
        first = self.view()
        self.assertEqual(first["counts"]["coarse"]["unique_completed_trial_ids"], 0)
        self.block("recovered", {"a"*64: "ADVANCE"})
        second = self.view()
        self.assertEqual(second["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        self.block("repeated", {"a"*64: "ADVANCE"})
        self.assertEqual(self.view()["counts"]["coarse"]["unique_completed_trial_ids"], 1)

    def test_pure_preparation_rejection_block_does_not_block_next_valid_block(self):
        self.block("preparation-only", {})
        self.block("valid", {"a"*64: "ADVANCE"})
        result = self.view()
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        self.assertEqual(result["source"]["rows_read_this_poll"], 8)

    def test_untimed_decision_does_not_get_current_time_or_full_window_claim(self):
        result = self.block(decided=False)
        self.append("block", dict(kind=D.COARSE_KIND, state="DECIDED",
            registration_record_id=result["result"]["registration_record_id"],
            result=result["record_id"]), result)
        observed = self.view()
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 0)
        self.assertEqual(observed["counts"]["untimed_decisions"], 1)
        self.assertIn("CLOCK_UNKNOWN_EXCLUDED", observed["count_coverage"]["rolling_window"])
        self.assertEqual(observed["counts"]["clock_issue_unlocated_experiments"], 1)

    def test_old_timestamp_cannot_hide_a_changed_result_manifest(self):
        result = self.block("old-clock", decided=False)
        self.append("old-clock", dict(kind=D.COARSE_KIND, state="DECIDED",
            registration_record_id=result["result"]["registration_record_id"],
            result=result["record_id"], decided_at=self.clock(-2*86400)), result)
        path = self.root / "records/old-clock/RESULT.json"
        original = path.read_bytes()
        path.write_bytes(original+b"x")
        self.block("later", {"d"*64: "ADVANCE"})
        before = self.journal.read_bytes()
        blocked = self.view()
        self.assertEqual(blocked["status"], "PARTIAL_SOURCE_UNKNOWN")
        self.assertEqual(blocked["source"]["issue"], "operational_result_changed")
        self.assertEqual(blocked["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        self.assertTrue(blocked["source"]["scan_caught_up"])
        self.assertEqual(blocked["source"]["quarantined_rows"], 1)
        self.assertTrue(blocked["count_coverage"]["partial_counts_are_verified_subset_not_full_queue"])
        path.write_bytes(original)
        resumed = self.view()
        self.assertTrue(resumed["source"]["caught_up"])
        self.assertEqual(resumed["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        self.assertEqual(self.journal.read_bytes(), before)

    def test_missing_decision_time_does_not_skip_a_missing_result_manifest(self):
        result = self.block("untimed-result", decided=False)
        self.append("untimed-result", dict(kind=D.COARSE_KIND, state="DECIDED",
            registration_record_id=result["result"]["registration_record_id"],
            result=result["record_id"]), result)
        path = self.root / "records/untimed-result/RESULT.json"
        original = path.read_bytes(); path.unlink()
        self.block("later", {"d"*64: "ADVANCE"})
        blocked = self.view()
        self.assertEqual(blocked["status"], "PARTIAL_SOURCE_UNKNOWN")
        self.assertFalse(blocked["source"]["caught_up"])
        self.assertEqual(blocked["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        self.assertTrue(blocked["source"]["scan_caught_up"])
        self.assertEqual(blocked["source"]["quarantined_rows"], 1)
        self.assertTrue(blocked["count_coverage"]["partial_counts_are_verified_subset_not_full_queue"])
        path.write_bytes(original)
        resumed = self.view()
        self.assertTrue(resumed["source"]["caught_up"])
        self.assertEqual(resumed["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        self.assertEqual(resumed["counts"]["clock_issue_unlocated_experiments"], 1)

    def test_cached_prefix_and_manifest_are_not_claimed_as_continuously_reverified(self):
        self.block()
        with self.journal.open("ab") as stream:
            stream.write(S.canonical(dict(kind="CORE", padding="x"*6000))+b"\n")
        self.view()
        raw = self.journal.read_bytes()
        self.journal.write_bytes(raw.replace(b"FREQAI_EXPERIMENT", b"FREQAI_EXPERIMENX", 1))
        path = self.root / "records/block/RESULT.json"
        path.write_bytes(path.read_bytes()+b"x")
        with patch.object(D, "_op_pin", side_effect=AssertionError("no full result rescan")):
            cached = self.view()
        self.assertEqual(cached["status"], "OBSERVED")
        self.assertEqual(cached["source"]["rows_read_this_poll"], 0)
        self.assertEqual(cached["counts"]["coarse"]["unique_completed_trial_ids"], 3)
        self.assertEqual(cached["count_coverage"]["revalidation"], "NO_FULL_PREFIX_OR_PREVIOUS_RESULT_RESCAN")
        self.assertEqual(cached["count_coverage"]["source_assumptions"], "APPEND_ONLY_JOURNAL_AND_FROZEN_RESULT_ARTIFACTS")

    def test_old_result_without_a_decision_is_not_recent_clock_uncertainty(self):
        running = self.fine(completed=False, times=dict(started_at=self.clock(-3*86400),
            completed_at=self.clock(-3*86400-1), decided_at=self.clock(-3*86400+1)))
        self.append("a"*64, dict(running["result"], state="RESULT",
            completed_at=self.clock(-3*86400-1), output={}), running)
        observed = self.view()
        self.assertEqual(observed["counts"]["clock_issue_experiments"], 1)
        self.assertEqual(observed["counts"]["clock_issue_window_candidates"], 0)
        self.assertEqual(observed["counts"]["clock_issue_unlocated_experiments"], 0)
        self.assertEqual(observed["count_coverage"]["rolling_window"], "TIMED_ROWS_ONLY")

    def test_future_time_does_not_mature_inside_the_same_index(self):
        result = self.block("future", decided=False)
        self.append("future", dict(kind=D.COARSE_KIND, state="DECIDED",
            registration_record_id=result["result"]["registration_record_id"],
            result=result["record_id"], decided_at=self.clock(3600)), result)
        original = self.journal.read_bytes(); first_time = self.now.timestamp()
        first = self.view()
        self.assertEqual(first["counts"]["coarse"]["unique_completed_trial_ids"], 0)
        self.now += timedelta(hours=2)
        later = self.view()
        self.assertEqual(later["counts"]["coarse"]["unique_completed_trial_ids"], 0)
        self.assertEqual(later["counts"]["clock_issue_unlocated_experiments"], 1)
        with sqlite3.connect(self.root / D.OPERATIONAL_CACHE) as db:
            self.assertEqual(db.execute("SELECT clock_issue,clock_observed_at FROM experiments WHERE id='future'").fetchone(),
                ("EVENT_TIME_FUTURE_AT_INDEXING", first_time))
        self.assertEqual(self.journal.read_bytes(), original)

    def test_cache_rebuild_does_not_prove_historical_ingestion_or_clock_repair(self):
        result = self.block("future", decided=False)
        self.append("future", dict(kind=D.COARSE_KIND, state="DECIDED",
            registration_record_id=result["result"]["registration_record_id"],
            result=result["record_id"], decided_at=self.clock(3600)), result)
        self.view(); self.now += timedelta(hours=2)
        cached = self.view()
        (self.root / D.OPERATIONAL_CACHE).unlink()
        rebuilt = self.view()  # Same as_of, but disposable first-observation evidence is lost.
        self.assertEqual(cached["counts"]["coarse"]["unique_completed_trial_ids"], 0)
        self.assertEqual(rebuilt["counts"]["coarse"]["unique_completed_trial_ids"], 3)
        self.assertIn("NOT_HISTORICAL_INGESTION", rebuilt["count_coverage"]["clock_basis"])
        self.assertIn("REBUILD_IS_NOT_SOURCE_CLOCK_REPAIR", rebuilt["count_coverage"]["clock_correction"])
        self.assertTrue(rebuilt["counts"]["coarse"]["target_net_new_completed"].startswith("UNKNOWN"))

    def test_old_future_and_missing_times_do_not_mask_current_timed_subset(self):
        result = self.block("skew", {"a"*64: "ADVANCE"}, decided=False)
        self.append("skew", dict(kind=D.COARSE_KIND, state="DECIDED",
            registration_record_id=result["result"]["registration_record_id"],
            result=result["record_id"], decided_at=self.clock(5)), result)
        origin = self.append("untimed", dict(kind=D.COARSE_KIND, state="READY", members=["b"*64]))
        self.append("untimed", dict(kind=D.COARSE_KIND, state="RUNNING",
            registration_record_id=origin["record_id"]), origin)
        self.assertEqual(self.view()["count_coverage"]["event_time_order"], "UNKNOWN")
        self.now += timedelta(days=3)
        self.block("fresh", {"d"*64: "ADVANCE"})
        original = self.journal.read_bytes()
        observed = self.view()
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        self.assertEqual(observed["count_coverage"]["rolling_window"], "TIMED_ROWS_ONLY")
        self.assertEqual(observed["counts"]["clock_issue_unlocated_experiments"], 2)
        self.assertEqual(observed["counts"]["clock_issue_recently_observed_unlocated_experiments"], 0)
        self.assertEqual(observed["count_coverage"]["event_time_order"],
            "NO_OBSERVED_ORDER_CONFLICT_IN_LOCATED_WINDOW_ROWS")
        self.assertIn("NOT_PROVEN_OUTSIDE_WINDOW", observed["count_coverage"]["unlocated_clock_history"])
        self.assertEqual(self.journal.read_bytes(), original)

    def test_old_first_observation_cannot_hide_a_new_untimed_transition(self):
        # Counterexample to using only first observed time as a window cutoff:
        # the same old experiment can append a new, unlocatable transition today.
        origin = self.append("untimed", dict(kind=D.COARSE_KIND, state="READY", members=["a"*64]))
        running = self.append("untimed", dict(kind=D.COARSE_KIND, state="RUNNING",
            registration_record_id=origin["record_id"]), origin)
        first = self.now.timestamp(); self.view(); self.now += timedelta(days=3)
        self.append("untimed", dict(kind=D.COARSE_KIND, state="RESULT", output={},
            registration_record_id=origin["record_id"]), running)
        observed = self.view()
        self.assertEqual(observed["count_coverage"]["event_time_order"], "UNKNOWN")
        self.assertEqual(observed["counts"]["clock_issue_recently_observed_unlocated_experiments"], 1)
        with sqlite3.connect(self.root / D.OPERATIONAL_CACHE) as db:
            self.assertEqual(db.execute("SELECT clock_observed_at,clock_last_observed_at FROM experiments WHERE id='untimed'").fetchone(),
                (first, self.now.timestamp()))

    def test_quarantined_manifest_repair_retries_original_without_double_count(self):
        self.block("bad", {"a"*64: "ADVANCE"})
        path = self.root / "records/bad/RESULT.json"
        original = path.read_bytes(); path.unlink()
        self.block("good", {"d"*64: "ADVANCE"})
        ledger = self.journal.read_bytes()
        partial = self.view()
        self.assertTrue(partial["source"]["scan_caught_up"])
        self.assertFalse(partial["source"]["caught_up"])
        self.assertEqual(partial["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        self.assertEqual(partial["source"]["quarantined_rows"], 1)
        path.write_bytes(original)
        repaired = self.view()
        self.assertEqual(repaired["status"], "OBSERVED")
        self.assertEqual(repaired["source"]["rows_read_this_poll"], 0)
        self.assertEqual(repaired["source"]["retried_rows_this_poll"], 1)
        self.assertEqual(repaired["counts"]["coarse"]["unique_completed_trial_ids"], 2)
        self.assertEqual(self.view()["counts"]["coarse"]["unique_completed_trial_ids"], 2)
        self.assertEqual(self.journal.read_bytes(), ledger)

    def test_quarantined_parent_blocks_its_descendants_but_not_independent_work(self):
        self.block("broken", {"a"*64: "ADVANCE"})
        rows = [json.loads(line) for line in self.journal.read_text().splitlines()]
        rows[1]["correction_of"] = "0"*64
        rows[1]["record_id"] = F.digest({key:value for key,value in rows[1].items() if key != "record_id"})
        self.journal.write_bytes(b"".join(S.canonical(row)+b"\n" for row in rows))
        self.block("good", {"d"*64: "ADVANCE"})
        original = self.journal.read_bytes()
        for _ in range(3):
            observed = self.view()
            self.assertEqual(observed["status"], "PARTIAL_SOURCE_UNKNOWN")
            self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 1)
            self.assertEqual(observed["source"]["quarantined_rows"], 3)
            self.assertTrue(observed["source"]["scan_caught_up"])
        with sqlite3.connect(self.root / D.OPERATIONAL_CACHE) as db:
            self.assertEqual(db.execute("SELECT state FROM experiments WHERE id='broken'").fetchone()[0], "READY")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM seen").fetchone()[0], 5)
        self.assertEqual(self.journal.read_bytes(), original)

    def test_one_row_budget_rotates_retries_and_advances_new_suffix(self):
        for name,member in (("bad-a","a"*64),("bad-b","b"*64)):
            self.block(name, {member:"ADVANCE"})
        path_a=self.root/"records/bad-a/RESULT.json"
        path_b=self.root/"records/bad-b/RESULT.json"
        restore=path_b.read_bytes(); path_a.unlink(); path_b.unlink()
        self.assertEqual(self.view()["source"]["quarantined_rows"],2)
        path_b.write_bytes(restore)
        self.block("fresh", {"d"*64:"ADVANCE"})
        for _ in range(12):
            observed=self.view(max_rows=1)
            self.assertLessEqual(observed["source"]["rows_read_this_poll"]+observed["source"]["retried_rows_this_poll"],1)
            self.assertLessEqual(observed["source"]["bytes_read_this_poll"],D.OPERATIONAL_READ_BYTES)
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"],2)
        self.assertEqual(observed["source"]["quarantined_rows"],1)
        self.assertTrue(observed["source"]["scan_caught_up"])
        self.assertEqual(observed["status"],"PARTIAL_SOURCE_UNKNOWN")

    def test_retry_detects_changed_quarantined_range_outside_cursor_tail(self):
        self.block("bad", {"a"*64:"ADVANCE"})
        (self.root/"records/bad/RESULT.json").unlink()
        with self.journal.open("ab") as stream:
            stream.write(S.canonical(dict(kind="CORE",padding="x"*6000))+b"\n")
        self.view()
        original=self.journal.read_bytes()
        self.journal.write_bytes(original.replace(b'"DECIDED"',b'"DECIDEX"'))
        observed=self.view()
        self.assertEqual(observed["status"],"UNKNOWN")
        self.assertIn("operational_quarantine_source_changed",observed["issue"])

    def test_invalid_long_id_does_not_quarantine_a_valid_prefix_identity(self):
        name = "n"*512
        self.append(name+"extra", dict(kind=D.COARSE_KIND, state="READY", members=["a"*64]))
        self.append(name, dict(kind=D.COARSE_KIND, state="READY", members=["b"*64]))
        observed = self.view()
        self.assertEqual(observed["status"], "PARTIAL_SOURCE_UNKNOWN")
        self.assertEqual(observed["source"]["quarantined_rows"], 1)
        self.assertEqual(observed["counts"]["coarse"]["ready_registered"], 1)

    def test_result_manifest_fifo_is_rejected_without_waiting_for_a_writer(self):
        path = self.root / "records/RESULT.json"
        os.mkfifo(path)
        code = ("import sys; from pathlib import Path; repo=Path(sys.argv[1]); "
            "sys.path[:0]=[str(repo),str(repo/'core/producer'),str(repo/'core/runner')]; "
            "from producer import native_daily_summary as D; "
            "D._op_pin(Path(sys.argv[2]),dict(path=sys.argv[3],bytes=1,sha256='a'*64),dict(remaining=1024))")
        result = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(ROOT), str(self.root), str(path)],
            capture_output=True, timeout=2)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"operational_result_file_type", result.stderr)

    def test_valid_digest_but_wrong_parent_is_not_a_valid_lifecycle(self):
        self.block()
        rows = [json.loads(line) for line in self.journal.read_text().splitlines()]
        rows[1]["correction_of"] = "0"*64
        rows[1]["record_id"] = F.digest({key: value for key, value in rows[1].items() if key != "record_id"})
        self.journal.write_bytes(b"".join(S.canonical(row)+b"\n" for row in rows))
        result = self.view()
        self.assertEqual(result["status"], "PARTIAL_SOURCE_UNKNOWN")
        self.assertEqual(result["source"]["rows_read_this_poll"], 4)
        self.assertEqual(result["source"]["quarantined_rows"], 3)
        self.assertEqual(result["counts"]["coarse"]["unique_completed_trial_ids"], 0)
        self.assertEqual(result["source"]["issue"], "operational_lifecycle")

    def test_observed_legacy_clock_inversion_does_not_hide_valid_coarse_suffix(self):
        # Exact clock values from Main's actual ARM64 ledger review 6069075827.
        # The surrounding redacted chain is reconstructed, not the original row.
        times = dict(started_at="2026-11-18T05:38:00.000000Z",
                     completed_at="2026-11-18T05:38:04.073420Z",
                     decided_at="2026-11-18T05:38:04.059963Z")
        name = "legacy-clock-fixture"
        self.fine(name, times=times)
        self.block("after-legacy")
        original = self.journal.read_bytes()
        observed = self.view()
        self.assertEqual(observed["status"], "OBSERVED")
        self.assertTrue(observed["source"]["caught_up"])
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 3)
        self.assertEqual(observed["counts"]["clock_issue_experiments"], 1)
        self.assertEqual(observed["counts"]["clock_issue_window_candidates"], 0)
        with sqlite3.connect(self.root / D.OPERATIONAL_CACHE) as db:
            row = db.execute("SELECT completed,decided,clock_issue FROM experiments WHERE id=?", (name,)).fetchone()
        self.assertEqual(row, (D._op_time(times["completed_at"]), D._op_time(times["decided_at"]),
                               "EVENT_TIME_ORDER_UNKNOWN"))
        self.assertEqual(self.journal.read_bytes(), original)
        self.assertEqual(self.view()["source"]["rows_read_this_poll"], 0)

    def test_recent_clock_inversion_excludes_time_counts_and_marks_window_unknown(self):
        self.block()
        self.fine(times=dict(started_at=self.clock(-8), completed_at=self.clock(-3),
                             decided_at=self.clock(-4)))
        observed = self.view()
        self.assertEqual(observed["status"], "OBSERVED")
        self.assertEqual(observed["counts"]["fine"]["new_claims"], 0)
        self.assertEqual(observed["counts"]["fine"]["completed_decisions"], 0)
        self.assertEqual(observed["counts"]["clock_issue_window_candidates"], 1)
        self.assertEqual(observed["count_coverage"]["event_time_order"], "UNKNOWN")
        self.assertIn("CLOCK_UNKNOWN_EXCLUDED", observed["count_coverage"]["rolling_window"])

    def test_recent_coarse_clock_unknown_still_checks_result_and_member_evidence(self):
        result = self.block("clock-unknown", decided=False)
        self.append("clock-unknown", dict(kind=D.COARSE_KIND, state="DECIDED",
            registration_record_id=result["result"]["registration_record_id"],
            result=result["record_id"], decided_at=self.clock(-11)), result)
        self.block("later", {"d"*64: "ADVANCE"})
        manifest = self.root / "records/clock-unknown/RESULT.json"
        original = manifest.read_bytes()
        manifest.write_bytes(original+b" ")
        blocked = self.view()
        self.assertEqual(blocked["status"], "PARTIAL_SOURCE_UNKNOWN")
        self.assertEqual(blocked["source"]["issue"], "operational_result_changed")
        manifest.write_bytes(original)
        observed = self.view()
        self.assertEqual(observed["status"], "OBSERVED")
        self.assertEqual(observed["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        self.assertEqual(observed["counts"]["clock_issue_window_candidates"], 1)

    def test_recent_clock_inversion_cannot_bypass_wrong_result_pointer(self):
        result = self.block(decided=False)
        self.append("block", dict(kind=D.COARSE_KIND, state="DECIDED",
            registration_record_id=result["result"]["registration_record_id"],
            result="0"*64, decided_at=self.clock(-11)), result)
        self.block("unread-suffix", {"d"*64: "ADVANCE"})
        observed = self.view()
        self.assertEqual(observed["status"], "PARTIAL_SOURCE_UNKNOWN")
        self.assertEqual(observed["source"]["issue"], "operational_decision_result")
        self.assertFalse(observed["source"]["caught_up"])

    def test_rotate_and_corrupt_cache_rebuild_without_touching_original_business_files(self):
        self.block()
        first = self.view()
        self.assertEqual(first["counts"]["coarse"]["unique_completed_trial_ids"], 3)
        old = self.journal.with_suffix(".original")
        self.journal.rename(old)
        self.journal.touch()
        self.block("replacement", {"d"*64: "REJECT"})
        refreshed = self.view()
        self.assertEqual(refreshed["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        original = self.journal.read_bytes()
        (self.root / D.OPERATIONAL_CACHE).write_bytes(b"not a database")
        bad = self.view()
        self.assertEqual(bad["status"], "UNKNOWN")
        self.assertFalse((self.root / D.OPERATIONAL_CACHE).exists())
        rebuilt = self.view()
        self.assertEqual(rebuilt["counts"]["coarse"]["unique_completed_trial_ids"], 1)
        self.assertEqual(self.journal.read_bytes(), original)
        self.assertTrue(old.is_file())

    def test_old_cache_schema_is_rebuilt_before_new_schema_indexes_are_created(self):
        self.block()
        self.view()
        with sqlite3.connect(self.root / D.OPERATIONAL_CACHE) as db:
            db.execute("ALTER TABLE science RENAME COLUMN active_block TO first_block")
            db.execute("UPDATE meta SET value=? WHERE key='reader_sha256'", (json.dumps("old-reader"),))
        rebuilt = self.view()
        self.assertEqual(rebuilt["status"], "OBSERVED")
        self.assertEqual(rebuilt["counts"]["coarse"]["unique_completed_trial_ids"], 3)
        self.assertEqual(self.view()["source"]["rows_read_this_poll"], 0)

    def test_resource_deltas_keep_their_actual_subwindow_and_scope(self):
        def sample(tick, cpu, used, identity=1):
            return dict(monotonic_ns=tick*10**9, cpu=dict(identity=[1,identity], usage_usec=cpu),
                        disk=dict(device=1, used_bytes=used))
        with patch.object(D, "_op_resource_sample", side_effect=[sample(1, 1000, 1000),
                sample(11, 5_001_000, 800), sample(21, 100, 900, identity=2)]):
            first = self.view()
            second = self.view(now=self.now+timedelta(seconds=10))
            third = self.view(now=self.now+timedelta(seconds=20))
        self.assertEqual(first["resources"]["observed_cgroup_average_cores"], "UNKNOWN")
        self.assertEqual(second["resources"]["observed_cgroup_average_cores"], 0.5)
        self.assertEqual(second["resources"]["window_start"], self.clock(0))
        self.assertEqual(second["resources"]["filesystem_physical_net_bytes"], -200)
        self.assertEqual(second["resources"]["disk_reclaimed_bytes"], "UNKNOWN")
        self.assertEqual(second["resources"]["research_total_cores"], "UNKNOWN")
        self.assertFalse(second["resources"]["cpu_membership_verified"])
        self.assertEqual(second["resources"]["cpu_source_identity"], [1,1])
        self.assertEqual(third["resources"]["observed_cgroup_average_cores"], "UNKNOWN")

    def test_missing_journal_is_unknown_not_zero_and_never_created(self):
        self.journal.unlink()
        result = self.view()
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(result["counts"], "UNKNOWN")
        self.assertFalse(self.journal.exists())

    def test_exception_closes_and_rolls_back_cache_before_snapshot_fence_is_released(self):
        self.block()
        connections = []
        connect, fence = sqlite3.connect, S.snapshot_writes
        def observed_connect(*args, **kwargs):
            connection = connect(*args, **kwargs)
            connections.append(connection)
            return connection
        @contextmanager
        def observed_fence(*args, **kwargs):
            with fence(*args, **kwargs):
                try:
                    yield
                finally:
                    for connection in connections:
                        with self.assertRaises(sqlite3.ProgrammingError):
                            connection.execute("SELECT 1")
        with patch.object(D.sqlite3, "connect", side_effect=observed_connect), \
                patch.object(S, "snapshot_writes", side_effect=observed_fence), \
                patch.object(D, "_op_counts", side_effect=ValueError("injected-count-error")):
            failed = self.view()
        self.assertEqual(failed["status"], "UNKNOWN")
        self.assertEqual(self.view()["counts"]["coarse"]["unique_completed_trial_ids"], 3)

    def test_resident_continues_business_when_observer_raises(self):
        import loop as L
        from producer import runtime_context_v1 as R
        class Stop:
            n = 0
            def is_set(self):return self.n == 2
            def wait(self, delay):self.n += 1
        stop = Stop()
        with patch.object(R, "native_mode", return_value=True), patch.object(R, "bootstrap_native"), \
                patch.object(L, "native_iteration", return_value="WAIT_TEST") as iteration, \
                patch.object(S, "observe"), patch.object(D, "queue_wait_source", side_effect=ValueError()), \
                patch.object(D, "record_queue_wait"), \
                patch.object(D, "write_operational_snapshot", side_effect=RuntimeError("broken observer")) as observe:
            L.native_resident(self.root, research_only=True, stop=stop)
        self.assertEqual(iteration.call_count, 2)
        self.assertEqual(observe.call_count, 1)


if __name__ == "__main__":
    unittest.main()

