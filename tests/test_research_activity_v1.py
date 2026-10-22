"""Synthetic, deterministic activity policy tests; no production inputs or IO."""
import ast
import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch

from producer import research_activity_v1 as activity

NOW = "2026-10-23T12:00:00Z"
BASE = datetime(2026, 10, 23, 12, tzinfo=timezone.utc)


def at(seconds=0):
    return (BASE + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def snapshot(idle=7_201):
    return {"station_id": "candidate_generation", "owner": "工蜂/CodeBuddy",
        "next_action": "沿原任务恢复研究并记录原证", "source_id": "original-ledger",
        "source_at": NOW, "ref": "ledger:event-source-1",
        "last_research_finished_at": at(-idle)}


def task(age=14_400, progress_age=10, kind="research_step"):
    return {"task_id": "original-task-17", "started_at": at(-age),
        "ref": "ledger:start-17", "progress_at": at(-progress_age),
        "progress_ref": "ledger:actual-step-17", "progress_kind": kind,
        "heartbeat_at": NOW}


def waiting(**changes):
    value = {"wait_id": "original-wait-2", "started_at": at(-600),
        "ref": "ledger:wait-2", "reason": "等待冻结数据自然收盘",
        "release_condition": "原数据时段自然收盘并完成读取", "next_check_at": at(300),
        "expires_at": at(600)}
    value.update(changes)
    return value


def fault(**changes):
    value = {"event_id": "original-fault-3", "source_at": at(-900),
        "ref": "ledger:fault-3", "reason": "实际研究进程因已证资源错误退出"}
    value.update(changes)
    return value


def evaluate(value=None, **kwargs):
    return activity.evaluate_research_activity(snapshot() if value is None else value,
        now=kwargs.pop("now", NOW), **kwargs)


class IdleAndSources(unittest.TestCase):
    def test_strict_default_120_minute_boundary_and_shared_chinese_blocker(self):
        for seconds, color in ((7_199, "yellow"), (7_200, "yellow"), (7_201, "red")):
            with self.subTest(seconds=seconds):
                result = evaluate(snapshot(seconds))
                self.assertEqual(result["color"], color)
                self.assertEqual(result["idle_seconds"], seconds)
                self.assertEqual(result["first_blocker"], result["blocker"])
        result = evaluate()
        for text in ("研究停摆：原因未知", "已空闲时长：7201秒", "负责者：", "下一动作："):
            self.assertIn(text, result["blocker"])
        self.assertTrue(result["alarm_eligible"])

    def test_fractional_second_above_boundary_is_red_without_rounding_away(self):
        result = evaluate(snapshot(7_200), now="2026-10-23T12:00:00.000001Z")
        self.assertEqual(result["color"], "red")

    def test_configurable_threshold_and_source_freshness_boundary(self):
        self.assertEqual(evaluate(snapshot(61), policy={"idle_after_seconds": 60})["state"], "stopped")
        self.assertEqual(evaluate(snapshot(60), policy={"idle_after_seconds": 60})["state"], "idle")
        value = snapshot(); value["source_at"] = at(-900)
        self.assertEqual(evaluate(value)["state"], "stopped")
        value["source_at"] = at(-901)
        self.assertEqual(evaluate(value)["source_status"], "stale")

    def test_missing_source_never_infers_stoppage(self):
        for key in ("source_id", "source_at", "ref"):
            for missing in (None, "UNKNOWN") if key != "source_at" else (None,):
                value = snapshot(); value[key] = missing
                with self.subTest(key=key, value=missing):
                    result = evaluate(value)
                    self.assertEqual((result["state"], result["color"]), ("pending", "yellow"))
                    self.assertIn("来源缺失", result["blocker"])

    def test_stale_source_pending_keeps_original_utc_evidence_time(self):
        value = snapshot(86_400); value["source_at"] = at(-901)
        result = evaluate(value)
        self.assertEqual((result["color"], result["activity"]), ("yellow", "unknown"))
        self.assertEqual(result["source_at"], at(-901))
        self.assertEqual(result["as_of"], NOW)
        self.assertTrue(result["source_stale"])

    def test_unknown_idle_is_null_and_known_start_is_a_real_baseline(self):
        value = snapshot(); del value["last_research_finished_at"]
        result = evaluate(value)
        self.assertIsNone(result["idle_seconds"])
        self.assertIsNone(result["idle_since"])
        self.assertEqual(result["state"], "pending")
        value["research_started_at"] = at(-7_201)
        self.assertEqual(evaluate(value)["idle_seconds"], 7_201)
        self.assertEqual(evaluate(value)["state"], "stopped")

    def test_latest_finish_or_start_not_collector_heartbeat_is_baseline(self):
        value = snapshot(14_400); value["research_started_at"] = at(-7_201)
        value["active_research"] = task(age=10_000, progress_age=1, kind="heartbeat")
        self.assertEqual(evaluate(value)["idle_seconds"], 7_201)
        self.assertEqual(evaluate(value)["state"], "stopped")


class WaitingAndProgress(unittest.TestCase):
    def test_bounded_evidenced_wait_yellow_and_recheck_does_not_rewrite_source(self):
        value = snapshot(50_000); value["waiting"] = waiting()
        result = evaluate(value)
        self.assertEqual((result["state"], result["color"]), ("waiting", "yellow"))
        self.assertTrue(result["waiting_valid"])
        self.assertEqual(result["waiting_started_at"], at(-600))
        self.assertEqual(result["retry_at"], at(300))
        self.assertEqual(result["source_at"], NOW)
        self.assertFalse(result["alarm_eligible"])

    def test_bounded_next_check_alone_can_be_the_expiry(self):
        value = snapshot(); value["waiting"] = waiting()
        del value["waiting"]["expires_at"]
        self.assertTrue(evaluate(value)["waiting_valid"])

    def test_expired_and_overdue_waits_cannot_hide_stoppage(self):
        cases = ({"next_check_at": NOW}, {"next_check_at": at(-1)},
            {"expires_at": at(-1)}, {"expires_at": NOW})
        for change in cases:
            value = snapshot(); value["waiting"] = waiting(**change)
            with self.subTest(change=change):
                result = evaluate(value)
                self.assertFalse(result["waiting_valid"])
                self.assertEqual(result["state"], "stopped")

    def test_missing_unknown_or_permanent_wait_never_exempts_idle(self):
        cases = [{"reason": v} for v in (None, "", "UNKNOWN", "原因未知", "forever")]
        cases += [{"release_condition": "UNKNOWN"}, {"ref": None}, {"wait_id": None},
            {"started_at": None}, {"next_check_at": None},
            {"next_check_at": at(90_000), "expires_at": at(90_001)},
            {"next_check_at": at(900), "expires_at": at(600)}]
        for change in cases:
            value = snapshot(); value["waiting"] = waiting(**change)
            with self.subTest(change=change):
                self.assertEqual(evaluate(value)["state"], "stopped")

    def test_wait_maximum_is_configurable_and_stale_source_still_pending(self):
        value = snapshot(); value["waiting"] = waiting()
        self.assertFalse(evaluate(value, policy={"max_wait_seconds": 1_000})["waiting_valid"])
        self.assertTrue(evaluate(value, policy={"max_wait_seconds": 1_200})["waiting_valid"])
        value["source_at"] = at(-901)
        self.assertEqual(evaluate(value)["state"], "pending")

    def test_long_task_fresh_actual_progress_is_running_despite_old_result(self):
        for kind in sorted(activity.REAL_PROGRESS):
            value = snapshot(86_400); value["active_research"] = task(kind=kind)
            with self.subTest(kind=kind):
                result = evaluate(value)
                self.assertEqual((result["color"], result["activity"]), ("green", "running"))
                self.assertEqual(result["idle_seconds"], 14_400)
                self.assertEqual(result["blocker"], "")

    def test_heartbeat_or_unproven_progress_does_not_keep_long_task_running(self):
        for change in ({"progress_kind": "heartbeat"}, {"progress_ref": "UNKNOWN"},
                       {"ref": None}, {"progress_at": None}):
            value = snapshot(86_400); value["active_research"] = task()
            value["active_research"].update(change)
            with self.subTest(change=change):
                self.assertEqual(evaluate(value)["state"], "stopped")

    def test_fresh_proven_start_and_real_progress_freshness_exact_boundary(self):
        value = snapshot(86_400); value["active_research"] = task(age=900, progress_age=900)
        self.assertEqual(evaluate(value)["state"], "running")
        value["active_research"] = task(age=10_000, progress_age=900)
        self.assertEqual(evaluate(value)["state"], "running")
        value["active_research"]["progress_at"] = at(-901)
        self.assertEqual(evaluate(value)["state"], "stopped")
        self.assertEqual(evaluate(value, policy={"progress_stale_after_seconds": 901})["state"], "running")


class FaultsAndTransitions(unittest.TestCase):
    def test_proven_unresolved_fault_remains_red_even_when_sources_stale_or_missing(self):
        for source_at in (None, at(-9_000), NOW):
            value = snapshot(); value["source_at"] = source_at; value["faults"] = [fault()]
            value["active_research"] = task()
            value["waiting"] = waiting()
            with self.subTest(source_at=source_at):
                result = evaluate(value)
                self.assertEqual((result["state"], result["color"]), ("fault", "red"))
                self.assertEqual(result["unresolved_fault_ids"], ["original-fault-3"])

    def test_only_original_recovery_evidence_resolves_fault(self):
        for recovery, expected in ((None, "fault"),
            ({"event_id": "recovered-3", "source_at": at(-10), "ref": "UNKNOWN"}, "fault"),
            ({"event_id": "original-fault-3", "source_at": at(-10), "ref": "ledger:recovery"}, "fault"),
            ({"event_id": "recovered-3", "source_at": at(-10), "ref": "ledger:recovery"}, "stopped")):
            value = snapshot(); value["faults"] = [fault(recovery=recovery)]
            with self.subTest(recovery=recovery):
                self.assertEqual(evaluate(value)["state"], expected)

    def test_unproven_fault_is_pending_and_fault_duplicate_conflicts_rejected(self):
        value = snapshot(); value["faults"] = [fault(ref=None)]
        self.assertEqual(evaluate(value)["state"], "pending")
        value["faults"] = [fault(), fault()]
        self.assertEqual(len(evaluate(value)["unresolved_fault_ids"]), 1)
        value["faults"][1]["reason"] = "different"
        with self.assertRaisesRegex(activity.ActivityError, "conflicting_fault"):
            evaluate(value)

    def test_repeated_alarm_key_ignores_elapsed_idle_and_source_refresh(self):
        first = evaluate()
        value = snapshot(); value["source_at"] = at(30)
        again = evaluate(value, now=at(30), previous=first)
        self.assertEqual(first["transition_key"], again["transition_key"])
        self.assertEqual(first["transition_started_at"], again["transition_started_at"])
        self.assertFalse(again["transition_changed"])
        self.assertNotEqual(first["blocker"], again["blocker"])
        self.assertEqual(first["transition_key"], evaluate()["transition_key"])

    def test_fault_key_stable_when_feed_becomes_stale(self):
        value = snapshot(); value["faults"] = [fault()]
        first = evaluate(value)
        again = evaluate(value, now=at(901), previous=first)
        self.assertEqual(first["transition_key"], again["transition_key"])
        self.assertTrue(again["source_stale"])

    def test_omitted_prior_fault_stays_red_even_with_fresh_progress_or_missing_feed(self):
        value = snapshot(); value["faults"] = [fault()]
        first = evaluate(value)
        for source_at in (None, at(-901), NOW):
            later = snapshot(); later["source_at"] = source_at
            later["active_research"] = task()
            with self.subTest(source_at=source_at):
                result = evaluate(later, previous=first)
                self.assertEqual(result["state"], "fault")
                self.assertEqual(result["transition_key"], first["transition_key"])
                self.assertEqual(result["unresolved_faults"], first["unresolved_faults"])
        missing_feed = evaluate({"owner": value["owner"]}, previous=first)
        self.assertEqual(missing_feed["state"], "fault")
        self.assertEqual(missing_feed["transition_key"], first["transition_key"])
        self.assertIsNone(missing_feed["source_at"])

    def test_carried_fault_clears_only_with_explicit_evidenced_recovery(self):
        value = snapshot(); value["faults"] = [fault()]
        first = evaluate(value)
        later = snapshot(); later["active_research"] = task()
        later["faults"] = [{"event_id": "original-fault-3", "recovery": {
            "event_id": "recovered-3", "source_at": at(-1), "ref": "UNKNOWN"}}]
        self.assertEqual(evaluate(later, previous=first)["state"], "fault")
        later["faults"][0]["recovery"]["ref"] = "ledger:recovered-3"
        recovered = evaluate(later, previous=first)
        self.assertEqual(recovered["state"], "running")
        self.assertEqual(recovered["unresolved_faults"], [])
        self.assertTrue(recovered["transition_changed"])

    def test_prior_original_fault_cannot_be_overwritten_or_forged_unproven(self):
        value = snapshot(); value["faults"] = [fault()]
        first = evaluate(value)
        later = snapshot(); later["faults"] = [fault(reason="rewritten original")]
        with self.assertRaisesRegex(activity.ActivityError, "original_changed"):
            evaluate(later, previous=first)
        invalid = dict(first, unresolved_faults=[fault(ref=None)])
        with self.assertRaisesRegex(activity.ActivityError, "previous_fault_facts"):
            evaluate(previous=invalid)
        with self.assertRaisesRegex(activity.ActivityError, "previous_fault_facts"):
            evaluate(previous=dict(first, unresolved_faults=None))
        with self.assertRaisesRegex(activity.ActivityError, "previous_station_mismatch"):
            evaluate(dict(snapshot(), station_id="cost_verdict"), previous=first)

    def test_resume_and_later_stop_have_distinct_transition_keys(self):
        stopped = evaluate()
        value = snapshot(); value["active_research"] = task()
        resumed = evaluate(value, previous=stopped)
        self.assertTrue(resumed["transition_changed"])
        self.assertNotEqual(resumed["transition_key"], stopped["transition_key"])
        value["active_research"]["progress_at"] = at(-1)
        repeat = evaluate(value, previous=resumed)
        self.assertEqual(repeat["transition_key"], resumed["transition_key"])
        later_stop = evaluate(previous=repeat)
        self.assertEqual(later_stop["transition_fingerprint"], stopped["transition_fingerprint"])
        self.assertNotEqual(later_stop["transition_key"], stopped["transition_key"])


class CountsAndValidation(unittest.TestCase):
    def test_counts_unknown_not_zero_and_quality_threshold_is_observed_not_a_quota(self):
        result = evaluate()
        self.assertTrue(all(value is None for value in result["counts"].values()))
        self.assertEqual(result["quality"]["state"], "unknown")
        value = snapshot(); value["active_research"] = task()
        value["counts"] = {"research_count": 10, "keep_count": 1, "reject_count": 9,
            "effective_bytes": activity.MAX_SAFE_INTEGER, "pass_count": 1, "total_count": 2}
        result = evaluate(value, policy={"quality_threshold_bps": 5_001})
        self.assertEqual(result["state"], "running")
        self.assertEqual(result["color"], "yellow")
        self.assertEqual(result["quality"]["observed_bps"], 5_000)
        self.assertEqual(evaluate(value, policy={"quality_threshold_bps": 5_000})["color"], "green")
        self.assertEqual(evaluate(value, policy={"quality_min_samples": 3})["quality"]["state"], "unknown")
        value["counts"] = {"pass_count": 0, "total_count": 0}
        self.assertEqual(evaluate(value)["quality"]["state"], "unknown")

    def test_bad_counts_booleans_floats_unsafe_ints_and_denominators_rejected(self):
        for counts in ({"research_count": True}, {"research_count": -1},
            {"effective_bytes": 2**53}, {"research_count": 1.0},
            {"research_count": 1, "keep_count": 1, "reject_count": 1},
            {"pass_count": 2, "total_count": 1}, [], False, {"daily_quota": 3}):
            value = snapshot(); value["counts"] = counts
            with self.subTest(counts=counts), self.assertRaises(activity.ActivityError):
                evaluate(value)

    def test_all_evidence_times_future_or_non_utc_z_rejected(self):
        values = []
        for key in ("source_at", "last_research_finished_at", "research_started_at"):
            value = snapshot(); value[key] = at(1); values.append(value)
        for key in ("started_at", "progress_at", "heartbeat_at"):
            value = snapshot(); value["active_research"] = task(); value["active_research"][key] = at(1)
            values.append(value)
        value = snapshot(); value["waiting"] = waiting(started_at=at(1)); values.append(value)
        value = snapshot(); value["faults"] = [fault(source_at=at(1))]; values.append(value)
        value = snapshot(); value["faults"] = [fault(recovery={"event_id": "r3",
            "source_at": at(1), "ref": "ledger:r3"})]; values.append(value)
        for value in values:
            with self.subTest(value=value), self.assertRaises(activity.ActivityError):
                evaluate(value)
        for bad in ("2026-10-23T12:00:00+00:00", "2026-10-23T21:00:00+09:00",
                    "2026-02-30T12:00:00Z", "2026-10-23", "UNKNOWN"):
            value = snapshot(); value["source_at"] = bad
            with self.subTest(time=bad), self.assertRaises(activity.ActivityError):
                evaluate(value)
        with self.assertRaises(activity.ActivityError): evaluate(now=None)

    def test_progress_and_recovery_ordering_rejected(self):
        value = snapshot(); value["active_research"] = task(age=10, progress_age=11)
        with self.assertRaisesRegex(activity.ActivityError, "progress_before"):
            evaluate(value)
        value = snapshot(); value["faults"] = [fault(recovery={"event_id": "r3",
            "source_at": at(-1_000), "ref": "ledger:r3"})]
        with self.assertRaisesRegex(activity.ActivityError, "recovery_before"):
            evaluate(value)

    def test_bounded_input_schema_and_policy(self):
        cases = [dict(snapshot(), extra="not-normalized"), dict(snapshot(), owner="UNKNOWN"),
            dict(snapshot(), faults=[fault()] * 65), dict(snapshot(), ref="x" * 4_097),
            dict(snapshot(), ref="\ud800")]
        for value in cases:
            with self.subTest(value=str(value)[:70]), self.assertRaises(activity.ActivityError):
                evaluate(value)
        for policy in ({"idle_after_seconds": 0}, {"idle_after_seconds": True},
            {"max_wait_seconds": activity.MAX_POLICY_SECONDS + 1},
            {"quality_threshold_bps": 10_001}, {"quality_min_samples": 0},
            {"max_research_per_day": 1}):
            with self.subTest(policy=policy), self.assertRaises(activity.ActivityError):
                evaluate(policy=policy)
        large = snapshot(); large["faults"] = [fault(event_id=str(i), ref="x"*1_024,
            reason="x"*1_024) for i in range(64)]
        with self.assertRaisesRegex(activity.ActivityError, "byte_bound"):
            evaluate(large)

    def test_previous_transition_requires_valid_past_keys_and_utc(self):
        for previous in ({}, {"transition_key": "0" * 64},
            dict(evaluate(), transition_started_at=at(1)),
            dict(evaluate(), transition_key="UNKNOWN")):
            with self.subTest(previous=previous), self.assertRaises(activity.ActivityError):
                evaluate(previous=previous)

    def test_no_mutation_no_io_no_clock_no_scheduler_or_business_import(self):
        value = snapshot(); value["active_research"] = task(); value["waiting"] = waiting()
        value["counts"] = {"research_count": 3}
        before = copy.deepcopy(value)
        with patch("builtins.open", side_effect=AssertionError("file IO")), \
             patch("socket.socket", side_effect=AssertionError("network")), \
             patch("sqlite3.connect", side_effect=AssertionError("database")), \
             patch("os.getenv", side_effect=AssertionError("environment")), \
             patch("time.time", side_effect=AssertionError("clock")), \
             patch("time.sleep", side_effect=AssertionError("timer")):
            result = evaluate(value)
        self.assertEqual(value, before)
        self.assertEqual(result["state"], "running")
        source = Path(activity.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        modules = {node.module.split(".")[0] for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)} | {alias.name.split(".")[0]
            for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        self.assertEqual(modules, {"__future__", "datetime", "hashlib", "json", "re"})


if __name__ == "__main__":
    unittest.main()
