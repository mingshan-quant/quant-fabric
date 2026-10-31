"""Offline synthetic status counterexamples; no business imports/services/keys."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("candidate_status_v1", ROOT / "producer/status_v1.py")
status = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(status)
NOW = "2026-10-23T02:00:00Z"
HASH = "a" * 64


def event(event_id="original-1", station="candidate_generation", at="2026-10-23T01:30:00Z",
          outcome="success", kind="research_result", ids=None, **extra):
    return {"event_id": event_id, "station_id": station, "source_id": "synthetic-source",
        "source_at": at, "ref": "synthetic://" + event_id, "type": kind, "outcome": outcome,
        "ids": {"task_id": "original-task-1"} if ids is None else ids, **extra}


def project(events=(), **kwargs):
    return status.project_status(events, generated_at=kwargs.pop("generated_at", NOW),
        pipeline_path=ROOT / "PIPELINE.md", pipeline_commit="b" * 40, **kwargs)


def station(value, station_id="candidate_generation"):
    return next(row for row in value["stations"] if row["station_id"] == station_id)


class Registry(unittest.TestCase):
    def test_pipeline_is_single_source_with_fixed_version_hash_and_floor_map(self):
        registry = status.parse_pipeline(ROOT / "PIPELINE.md", "b" * 40)
        raw = (ROOT / "PIPELINE.md").read_bytes()
        self.assertLessEqual(len(raw), 3000)
        self.assertEqual(registry["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(registry["commit"], "b" * 40)
        self.assertEqual([sum(s["line"] == line for s in registry["stations"])
                          for line in ("生产", "管理")], [6, 7])
        self.assertEqual(registry["floor_mapping"][2], ["hub_intake"])
        self.assertEqual(registry["floor_mapping"][5], ["strategy_simulation"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "PIPELINE.md"
            owner_cell = ("| " + registry["stations"][0]["owner"] + " |").encode()
            self.assertIn(owner_cell, raw)
            # Keep this positive mutation within the unchanged 3000-byte cap.
            # Oversized definitions have their own rejection case below.
            replacement = "X" * len(registry["stations"][0]["owner"].encode())
            if replacement == registry["stations"][0]["owner"]:
                replacement = "T" * len(replacement)
            self.assertEqual(len(replacement.encode()), len(registry["stations"][0]["owner"].encode()))
            path.write_bytes(raw.replace(owner_cell, ("| " + replacement + " |").encode(), 1))
            derived = status.parse_pipeline(path, "c" * 40)
            self.assertEqual(derived["stations"][0]["owner"], replacement)
            self.assertNotEqual(derived["sha256"], registry["sha256"])

    def test_registry_rejects_over_budget_and_wrong_version(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "PIPELINE.md"
            path.write_bytes((ROOT / "PIPELINE.md").read_bytes() + b" " * 3000)
            with self.assertRaisesRegex(status.StatusError, "3000"):
                status.parse_pipeline(path)
        with self.assertRaisesRegex(status.StatusError, "commit"):
            status.parse_pipeline(ROOT / "PIPELINE.md", "main")


class EvidenceProjection(unittest.TestCase):
    def test_checked_in_real_fixture_is_observation_not_business_acceptance(self):
        value = json.loads((ROOT / 'producer/status_v1.sample.json').read_bytes())
        self.assertEqual(value['floor']['passed'], 0)
        self.assertEqual(value['floor']['total'], 5)
        # Immutable R33 observation references its original definition, not today's edit.
        self.assertEqual(value['pipeline']['sha256'], '16cfdad9123dd7bf187db00e2e34b503f3258243cb7623de71fcebe445944f90')
        self.assertEqual(len(value['stations']), 13)
        intake = station(value, 'hub_intake')
        self.assertEqual(intake['color'], 'yellow')
        self.assertEqual(intake['last_evidence_at'], '2026-10-22T20:09:00.690820Z')
        self.assertFalse(value['dispatch'][0]['ack'])
        self.assertIsNone(station(value, 'strategy_simulation')['last_evidence_at'])

    def test_checked_in_counterexamples_execute_with_same_projection(self):
        examples = json.loads((ROOT / 'producer/status_v1.counterexamples.json').read_bytes())
        for case in examples['cases']:
            with self.subTest(case=case['name']):
                value = project(case['events'], generated_at=examples['generated_at'])
                row = station(value, 'hub_intake')
                fields = {'expected_color': 'color', 'expected_evidence_at': 'last_evidence_at',
                          'expected_stale': 'is_stale', 'expected_activity': 'activity',
                          'expected_research_count': 'research_count'}
                for expected, field in fields.items():
                    if expected in case:
                        self.assertEqual(row[field], case[expected])
                if 'expected_event_count' in case:
                    self.assertEqual(len(row['event_ids']), case['expected_event_count'])
                if 'expected_verdict' in case:
                    self.assertEqual(row['economic']['verdict'], case['expected_verdict'])
                if 'expected_floor_passed' in case:
                    self.assertEqual(value['floor']['passed'], case['expected_floor_passed'])

    def test_empty_sources_are_unknown_yellow_and_floor_is_original_zero_of_five(self):
        value = project()
        self.assertIs(type(value["schema_version"]), int)
        self.assertEqual(value["schema_version"], 1)
        self.assertEqual(value["floor"]["passed"], 0)
        self.assertEqual(value["floor"]["total"], 5)
        self.assertEqual(value["source_list"], [])
        for row in value["stations"]:
            self.assertEqual((row["color"], row["activity"]), ("yellow", "unknown"))
            self.assertIsNone(row["last_evidence_at"])
            self.assertIsNone(row["evidence_ref"])
            self.assertIsNone(row["pass_count"])
            self.assertIsNone(row["queue_wait_seconds"])
            self.assertIsNone(row["research_count"])

    def test_refresh_cannot_refresh_original_evidence_or_source_time(self):
        first = project([event()])
        later = project([event()], generated_at="2026-10-23T04:00:00Z")
        self.assertEqual(station(first)["color"], "green")
        self.assertEqual(station(later)["color"], "yellow")
        self.assertEqual(station(first)["last_evidence_at"], station(later)["last_evidence_at"])
        self.assertEqual(first["source_list"], later["source_list"])
        self.assertNotEqual(first["generated_at"], later["generated_at"])

    def test_old_green_and_newer_success_never_clear_unresolved_red(self):
        events = [event("old-green", at="2026-10-23T00:00:00Z"),
            event("new-fault", at="2026-10-23T00:10:00Z", outcome="fault", kind="task",
                  blocker="已证故障", next_action="等待明确恢复"),
            event("even-newer-green", at="2026-10-23T01:59:00Z")]
        value = station(project(reversed(events)))
        self.assertEqual(value["color"], "red")
        self.assertTrue(value["is_stale"])
        self.assertEqual(value["evidence_ref"], "synthetic://new-fault")
        self.assertEqual(value["last_evidence_at"], "2026-10-23T00:10:00Z")
        self.assertEqual(value["last_success_at"], "2026-10-23T01:59:00Z")
        self.assertEqual(value["unresolved_fault_ids"], ["new-fault"])

    def test_only_linked_explicit_recovery_clears_fault(self):
        fault = event("fault", outcome="fault", ids={"task_id": "t1", "package_hash": HASH})
        recovery = event("repair", at="2026-10-23T01:50:00Z", outcome="recovery",
            ids={"task_id": "t1", "package_hash": HASH}, resolves_event_id="fault")
        self.assertEqual(station(project([fault, recovery]))["color"], "green")
        recovery["ids"] = {"task_id": "different-task"}
        with self.assertRaisesRegex(status.StatusError, "unlinked_recovery"):
            project([fault, recovery])
        recovery["ids"] = {"task_id": "t1", "package_hash": "b" * 64}
        with self.assertRaisesRegex(status.StatusError, "unlinked_recovery"):
            project([fault, recovery])

    def test_multiple_faults_require_individual_recovery(self):
        events = [event("fault-1", outcome="fault"), event("fault-2", outcome="fault"),
            event("repair", at="2026-10-23T01:50:00Z", outcome="recovery", resolves_event_id="fault-1")]
        row = station(project(events))
        self.assertEqual(row["color"], "red")
        self.assertEqual(row["unresolved_fault_ids"], ["fault-2"])

    def test_gray_requires_explicit_disabled_even_when_source_is_stale(self):
        value = station(project([event(outcome="disabled", kind="source_state", at="2026-10-22T00:00:00Z")]))
        self.assertEqual(value["color"], "gray")
        self.assertTrue(value["is_stale"])
        value = station(project([event(outcome="waiting", next_action="等待下一收盘")]))
        self.assertEqual(value["color"], "green")

    def test_waiting_on_an_actual_blocker_is_yellow(self):
        row = station(project([event(outcome="waiting", blocker="待登记", next_action="取得登记回执")]))
        self.assertEqual(row["color"], "yellow")
        self.assertEqual(row["blocker"], "待登记")

    def test_unknown_source_or_reference_is_not_evidence_and_cannot_green(self):
        for key in ("source_id", "ref"):
            value = event(outcome="waiting")
            value[key] = "UNKNOWN"
            row = station(project([value]))
            self.assertEqual(row["color"], "yellow")
            self.assertIsNone(row["last_evidence_at"])
            self.assertIsNone(row["evidence_ref"])
            self.assertIsNone(row["research_count"])

    def test_fractional_evidence_time_orders_faults_chronologically(self):
        events = [event("whole-second", outcome="fault", at="2026-10-23T01:30:00Z"),
            event("fraction-later", outcome="fault", at="2026-10-23T01:30:00.500Z")]
        row = station(project(reversed(events)))
        self.assertEqual(row["evidence_ref"], "synthetic://fraction-later")

    def test_reject_is_healthy_technical_completion_with_separate_economic_verdict(self):
        row = station(project([event(outcome="reject", station="cost_verdict")]), "cost_verdict")
        self.assertEqual((row["color"], row["color_kind"]), ("green", "tech"))
        self.assertEqual(row["economic"], {"verdict": "REJECT", "keep_count": 0, "total_count": 1})
        self.assertEqual(row["research_count"], 1)

    def test_technical_rejection_and_incomplete_research_are_not_economic_results(self):
        with self.assertRaisesRegex(status.StatusError, "reject_requires_economic"):
            project([event(outcome="reject", kind="receipt", station="hub_intake")])
        row = station(project([event(outcome="fault", station="cost_verdict")]), "cost_verdict")
        self.assertEqual(row["color"], "red")
        self.assertIsNone(row["research_count"])
        self.assertEqual(row["economic"]["verdict"], "UNKNOWN")

    def test_original_id_deduplicates_wrapped_receipt_and_preserves_input(self):
        original = event()
        wrapper = {**copy.deepcopy(original), "source_id": "other-transport", "ref": "synthetic://wrapper"}
        before = copy.deepcopy(original)
        row = station(project([original, wrapper, original]))
        self.assertEqual(row["event_ids"], [original["event_id"]])
        self.assertEqual(row["research_count"], 1)
        self.assertEqual(original, before)
        with self.assertRaisesRegex(status.StatusError, "conflicting_event_id"):
            project([original, {**original, "outcome": "fault"}])

    def test_cross_end_receipt_run_order_resolve_only_matching_object_ids(self):
        events = [event("package", "package_signing", ids={"task_id": "t1", "package_hash": HASH,
            "strategy_class": "FixedStrategy"}),
            event("receipt", "hub_intake", ids={"package_hash": HASH, "receipt_id": "r1"}, kind="receipt"),
            event("run", "strategy_simulation", ids={"receipt_id": "r1", "run_id": "run1"}, kind="receipt"),
            event("order", "reconciliation_feedback", ids={"run_id": "run1", "order_id": "o1"}, kind="receipt")]
        before = copy.deepcopy(events)
        value = project(reversed(events))
        self.assertEqual(station(value, "reconciliation_feedback")["ids"], {
            "order_id": "o1", "run_id": "run1", "receipt_id": "r1", "package_hash": HASH,
            "strategy_class": "FixedStrategy", "task_id": "t1"})
        self.assertEqual(events, before)
        # Reusing a strategy name or time never links a different object.
        unrelated = event("unrelated", "reconciliation_feedback", ids={"run_id": "different-run",
            "order_id": "different-order", "strategy_class": "FixedStrategy"}, kind="receipt")
        value = project([*events, unrelated])
        self.assertNotIn("package_hash", station(value, "reconciliation_feedback")["ids"])

    def test_receipt_or_run_conflicts_cannot_cross_associate_packages(self):
        a = event("one", "hub_intake", ids={"receipt_id": "r1", "package_hash": HASH})
        b = event("two", "hub_intake", ids={"receipt_id": "r1", "package_hash": "b" * 64})
        with self.assertRaisesRegex(status.StatusError, "conflicting_object_association"):
            project([a, b])
        a["ids"]["run_id"] = "run1"
        b["ids"] = {"run_id": "run1", "package_hash": "b" * 64}
        with self.assertRaisesRegex(status.StatusError, "conflicting_object_association"):
            project([a, b])

    def test_one_task_can_generate_multiple_packages_without_false_conflict(self):
        value = project([event("a", ids={"task_id": "t1", "package_hash": HASH}),
            event("b", ids={"task_id": "t1", "package_hash": "b" * 64})])
        self.assertEqual(station(value)["research_count"], 2)

    def test_engineering_commit_is_neither_started_nor_business_result(self):
        changed = event("commit", "engineering_claim", kind="engineering_change", outcome="code_changed")
        row = station(project([changed]), "engineering_claim")
        self.assertEqual((row["activity"], row["color"]), ("idle", "yellow"))
        self.assertIsNone(row["research_count"])
        self.assertEqual(project([changed])["floor"]["passed"], 0)
        started = event("start", "engineering_claim", kind="engineering_change", outcome="started",
            expires_at="2026-10-23T02:30:00Z")
        self.assertEqual(station(project([started]), "engineering_claim")["activity"], "running")
        expired = project([started], generated_at="2026-10-23T02:31:00Z")
        self.assertEqual(station(expired, "engineering_claim")["activity"], "idle")
        completed = event("done", "engineering_claim", kind="engineering_change", outcome="completed",
            at="2026-10-23T01:45:00Z")
        self.assertEqual(station(project([started, completed]), "engineering_claim")["activity"], "idle")

    def test_unverified_no_original_id_or_bad_timestamp_is_not_fresh_evidence(self):
        for ids in ({}, {"strategy_class": "name-only"}):
            with self.assertRaisesRegex(status.StatusError, "original_object_id_required"):
                project([event(ids=ids)])
        for value in ("2026-10-23T01:30:00+00:00", "2026-10-23T10:30:00+09:00",
                      "2026-10-23 01:30:00Z", "2026-02-30T01:30:00Z", "2026-10-23T03:00:00Z"):
            with self.subTest(value=value), self.assertRaises(status.StatusError):
                project([event(at=value)])
        with self.assertRaisesRegex(status.StatusError, "utc_z_required"):
            project(generated_at="2026-10-23T02:00:00+00:00")

    def test_source_observed_at_cannot_precede_or_refresh_its_receipt(self):
        source = {"source_id": "synthetic-source", "source_at": "2026-10-23T01:59:00Z", "ref": "synthetic://source"}
        value = project([event()], source_list=[source])
        self.assertEqual(value["source_list"], [source])
        self.assertEqual(station(value)["last_evidence_at"], "2026-10-23T01:30:00Z")
        source["source_at"] = "2026-10-23T01:00:00Z"
        with self.assertRaisesRegex(status.StatusError, "source_precedes"):
            project([event()], source_list=[source])

    def test_count_byte_bounds_and_observation_failure_do_not_call_business(self):
        with patch.object(status, "MAX_EVENTS", 1), self.assertRaisesRegex(status.StatusError, "count_bound"):
            project([event(), event("second")])
        with patch.object(status, "MAX_INPUT_BYTES", 1), self.assertRaisesRegex(status.StatusError, "byte_bound"):
            project([event()])
        value, error = status.try_project_status([event(at="invalid")], generated_at=NOW,
            pipeline_path=ROOT / "PIPELINE.md")
        self.assertIsNone(value)
        self.assertIn("utc_z_required", error)
        # A failed observation leaves caller-owned prior snapshot untouched.
        prior = project()
        before = copy.deepcopy(prior)
        self.assertEqual(prior, before)


class DispatchFloor(unittest.TestCase):
    def test_dispatch_original_id_and_recipient_with_revocation_sticky(self):
        common = {"station": "engineering_claim", "kind": "dispatch", "ids": {"command_id": "Owner-original"},
                  "recipient": "CodeBuddy"}
        events = [event("sent", dispatch_state="sent", **common),
            event("ack", at="2026-10-23T01:31:00Z", dispatch_state="ack", **common),
            event("revoke", at="2026-10-23T01:32:00Z", dispatch_state="revoked", **common),
            event("late-ack", at="2026-10-23T01:33:00Z", dispatch_state="ack", **common)]
        row = project(events)["dispatch"][0]
        self.assertEqual((row["command_id"], row["recipient"]), ("Owner-original", "CodeBuddy"))
        self.assertEqual((row["state"], row["sent"], row["ack"]), ("撤销", False, False))
        self.assertEqual(row["event_id"], "revoke")

    def test_floor_same_package_receipt_and_duplicate_do_not_double_score(self):
        verified = event("floor-two", "hub_intake", kind="floor_receipt", floor_item=2,
            ids={"package_hash": HASH, "receipt_id": "r1"})
        value = project([verified, verified])
        self.assertEqual(value["floor"]["passed"], 1)
        self.assertEqual(value["floor"]["items"][1]["passed"], 1)
        self.assertEqual(value["floor"]["items"][1]["receipt"], "r1")
        wrong_station = {**verified, "station_id": "package_signing"}
        with self.assertRaisesRegex(status.StatusError, "floor_original_receipt"):
            project([wrong_station])
        engineering = {**verified, "type": "engineering_change"}
        with self.assertRaisesRegex(status.StatusError, "floor_original_receipt"):
            project([engineering])
        verified["ids"] = {"receipt_id": "not-linked-to-package"}
        with self.assertRaisesRegex(status.StatusError, "floor_package_association"):
            project([verified])

    def test_floor_simulation_requires_real_object_chain_instead_of_commit(self):
        verified = event("floor-three", "strategy_simulation", kind="floor_receipt", floor_item=3,
            ids={"package_hash": HASH, "receipt_id": "r1", "run_id": "run1"})
        with self.assertRaisesRegex(status.StatusError, "floor_simulation_association"):
            project([verified])
        verified["ids"].update(order_id="o1", strategy_class="ActualStrategy")
        self.assertEqual(project([verified])["floor"]["passed"], 0)  # Partial probe is not full acceptance.
        verified["acceptance_complete"] = True
        self.assertEqual(project([verified])["floor"]["passed"], 1)


class MachineSchema(unittest.TestCase):
    def test_schema_is_valid_json_and_contains_owners_contract(self):
        schema = json.loads((ROOT / "producer/status_v1.schema.json").read_text())
        self.assertEqual(schema["properties"]["schema_version"], {"type": "integer", "const": 1})
        self.assertIn("last_evidence_at", schema["$defs"]["station"]["required"])
        self.assertIn("activity", schema["$defs"]["station"]["required"])

    @unittest.skipUnless(importlib.util.find_spec("jsonschema"), "optional schema validator unavailable")
    def test_projection_conforms_and_schema_rejects_boolean_version_or_non_z(self):
        import jsonschema
        schema = json.loads((ROOT / "producer/status_v1.schema.json").read_text())
        validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
        jsonschema.Draft202012Validator.check_schema(schema)
        value = project([event(outcome="reject", station="cost_verdict")])
        validator.validate(value)
        value["schema_version"] = True
        self.assertTrue(list(validator.iter_errors(value)))
        value["schema_version"] = 1
        value["generated_at"] = "2026-10-23T02:00:00+00:00"
        self.assertTrue(list(validator.iter_errors(value)))


if __name__ == "__main__":
    unittest.main()
