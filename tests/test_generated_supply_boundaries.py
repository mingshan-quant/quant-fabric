"""The four #747 follow-up boundaries, using the real Freqtrade imports.

Only market evaluation, market coverage/config and the container loopback guard
are fixture-controlled. Pins, generator IDs, journals, CAS, quota recovery and
cursor writes are the actual implementation. These are not throughput or
economic measurements. expectedFailure names an open requirement, not a pass.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from tests import test_generated_history_supply as fixtures
from producer import generated_history_supply as supply, freqai_research as research, runtime_context_v1


class GeneratedSupplyBoundaries(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.NativeGeneratedSupply()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        for control in (patch.object(research, "_joint_once_loopback"),
                        patch.object(runtime_context_v1, "execution_guard", return_value={"ok": True}),
                        patch.object(supply, "_coarse_result", side_effect=self.fixture.complete_automatic_block)):
            control.start()
            self.addCleanup(control.stop)
        # unittest does not apply expectedFailure to setUp. Build and verify
        # evidence here so import/I/O/fixture errors cannot masquerade as an
        # expected gap; only the explicit desired-behaviour assertion may fail.
        if self._testMethodName == "test_boundary_c_remaining_full_journal_scans_have_linear_work":
            self.boundary_evidence = self.count_reads(32)
            self.assertEqual(self.boundary_evidence["blocks"], 16)
        elif self._testMethodName == "test_boundary_d_provenance_only_scope_change_preserves_scientific_scope":
            self.boundary_evidence = self.observe_scope_boundary()

    def origins(self):
        return [row for row in supply._coarse_scan(self.root)
                if row["result"].get("kind") == supply.COARSE_KIND and row["result"]["state"] == "READY"]

    def drive(self, rounds=20):
        return [supply.refill(self.root) for _ in range(rounds)]

    def space(self, *, starts=("01", "02", "03"), survivors=3, thresholds=None):
        pin = self.fixture.automatic_fixture(starts=starts, survivors=survivors)
        value = supply._read(self.root, pin)
        if thresholds is not None:
            campaign = supply._read(self.root, value["campaign"])
            campaign["families"][0]["parameter_grid"]["threshold"] = thresholds
            value["campaign"] = self.fixture.pin(self.root / "boundary-campaign.json", campaign)
        return value

    def publish(self, value, name="boundary-space.json"):
        pin = self.fixture.pin(self.root / name, value)
        self.fixture.pin(self.root / supply.REQUEST, {"automatic_space": pin})
        return pin

    def test_boundary_b_waiting_middle_profile_is_isolated_then_revisited(self):
        value = self.space()
        value["profiles"][1]["source_cutoff"] = "2099-01-01T00:00:00Z"
        self.publish(value)
        self.drive()
        self.assertEqual([row["result"]["range_index"] for row in self.origins()], [0, 2])
        state = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertEqual(state["range_waits"]["1"]["state"], "WAIT_COARSE_SUCCESSOR_INPUT")
        self.assertNotIn("terminal", state)
        before = self.origins()

        class Later(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2100, 1, 1, tzinfo=timezone.utc)

        with patch.object(supply, "datetime", Later):
            self.drive()
        after = self.origins()
        self.assertEqual(after[:2], before)
        self.assertEqual([row["result"]["range_index"] for row in after], [0, 2, 1])
        ids = [trial for row in after for trial in row["result"]["members"]]
        self.assertEqual(len(ids), len(set(ids)))
        state = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertEqual(state["terminal"]["ranges"], 3)
        self.assertEqual(state["range_waits"], {})

    def test_waiting_first_profile_does_not_prevent_later_profiles(self):
        value = self.space()
        value["profiles"][0]["source_cutoff"] = "2099-01-01T00:00:00Z"
        self.publish(value)
        self.drive()
        self.assertEqual([row["result"]["range_index"] for row in self.origins()], [1, 2])
        self.assertNotIn("terminal", supply.core.load(self.root / supply.SCAN_STATE))

    def test_reserved_middle_profile_does_not_publish_or_block_unreserved_work(self):
        value = self.space(starts=("01", "03", "05"))
        for index, end in enumerate(("02", "04", "06")):
            profile = value["profiles"][index]
            profile["split"]["windows"][0]["end"] = f"2026-10-{end}T00:00:00Z"
            plan = supply._read(self.root, profile["templates"]["BTCUSDT"])
            plan["recipe_identity"]["timerange"] = plan["recipe_identity"]["timerange"][:9] + "202610" + end
            profile["templates"]["BTCUSDT"] = self.fixture.pin(self.root / f"reserved-template-{index}.json", plan)
        self.publish(value)
        with patch.object(supply.paths, "_profile_queue", return_value=[{
                "value": {"reserved_intervals": ["20261003-20261004"]}}]):
            self.drive()
        self.assertEqual([row["result"]["range_index"] for row in self.origins()], [0, 2])
        state = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertEqual(state["range_waits"]["1"]["reserved_interval"], "20261003-20261004")
        self.assertNotIn("terminal", state)
        self.drive()
        self.assertEqual([row["result"]["range_index"] for row in self.origins()], [0, 2, 1])

    def test_wait_after_one_page_retains_original_cursor_and_budget(self):
        value = self.space(survivors=6, thresholds=[.01, .02, .03, .04])
        self.publish(value)
        prepare = supply._prepare
        blocked = True

        def wait_one(root, candidate, *args, **kwargs):
            window = candidate["frozen_context"]["split"]["windows"][0]["start"]
            settings = supply.from_candidate(candidate)
            if blocked and window == "2026-10-02T00:00:00Z" and settings["threshold"] >= .03:
                supply._coarse_wait(root, "WAIT_GENERATED_INPUT", reasons=["FIXTURE_TRANSIENT_INPUT"])
                return supply.COARSE_WAIT
            return prepare(root, candidate, *args, **kwargs)

        with patch.object(supply, "_prepare", side_effect=wait_one):
            self.drive()
            before = self.origins()
            self.assertEqual([row["result"]["range_index"] for row in before], [0, 0, 1, 2, 2])
            self.assertNotIn("terminal", supply.core.load(self.root / supply.SCAN_STATE))
            blocked = False
            self.drive()
        after = self.origins()
        self.assertEqual(after[:-1], before)
        self.assertEqual([row["result"]["range_index"] for row in after], [0, 0, 1, 2, 2, 1])
        self.assertEqual(after[-1]["result"]["scanned"], 4)
        ids = [trial for row in after for trial in row["result"]["members"]]
        self.assertEqual(len(ids), 12)
        self.assertEqual(len(ids), len(set(ids)))

    def test_wrapped_profile_READY_survives_crash_before_pointer_CAS(self):
        value = self.space()
        value["profiles"][1]["source_cutoff"] = "2099-01-01T00:00:00Z"
        self.publish(value)
        self.drive()
        before = self.origins()

        class Later(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2100, 1, 1, tzinfo=timezone.utc)

        with patch.object(supply, "datetime", Later):
            with patch.object(supply, "_activate_request", side_effect=OSError("after_wrapped_READY")):
                with self.assertRaisesRegex(OSError, "after_wrapped_READY"):
                    supply.refill(self.root)
            self.assertEqual(supply.core.load(self.root / supply.REQUEST)["range_index"], 2)
            self.assertEqual([row["result"]["range_index"] for row in self.origins()], [0, 2, 1])
            self.drive()
        after = self.origins()
        self.assertEqual(after[:2], before)
        self.assertEqual(len(after), 3)
        self.assertEqual(supply.core.load(self.root / supply.SCAN_STATE)["terminal"]["ranges"], 3)

    def test_wrapped_READY_recovers_cursor_after_state_write_failure(self):
        value = self.space()
        value["profiles"][1]["source_cutoff"] = "2099-01-01T00:00:00Z"
        self.publish(value)
        self.drive()
        atomic = supply.core.atomic

        class Later(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2100, 1, 1, tzinfo=timezone.utc)

        def fail_cursor(path, value, *args, **kwargs):
            if path == self.root / supply.SCAN_STATE and value.get("range_index") == 1:
                raise OSError("after_READY_before_scan_cursor")
            return atomic(path, value, *args, **kwargs)

        with patch.object(supply, "datetime", Later):
            with patch.object(supply.core, "atomic", side_effect=fail_cursor):
                with self.assertRaisesRegex(OSError, "before_scan_cursor"):
                    supply.refill(self.root)
            self.assertEqual(supply.core.load(self.root / supply.SCAN_STATE)["range_index"], 2)
            self.drive()
        self.assertEqual([row["result"]["range_index"] for row in self.origins()], [0, 2, 1])
        state = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertEqual(len(state["terminal"]["range_summaries"]), 3)
        self.assertEqual(state["range_waits"], {})

    def test_newer_empty_page_is_not_replaced_by_older_pending_profile(self):
        value = self.space(starts=("01", "02", "01"))
        value["profiles"][1]["source_cutoff"] = "2099-01-01T00:00:00Z"
        self.publish(value)
        supply.refill(self.root)
        with patch.object(supply, "_coarse_result", side_effect=OSError("before_current_block_runs")):
            with self.assertRaisesRegex(OSError, "before_current_block_runs"):
                supply.refill(self.root)
        # Profile 2 only repeats existing scientific IDs, so it saves an empty
        # completed scan. Its newer cursor must survive recovery of profile 0.
        self.assertEqual(supply.core.load(self.root / supply.REQUEST)["range_index"], 2)
        self.drive()
        self.assertEqual(supply.core.load(self.root / supply.REQUEST)["range_index"], 2)
        self.assertEqual([row["result"]["range_index"] for row in self.origins()], [0])
        state = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertEqual(set(state["range_summaries"]), {"0", "2"})
        self.assertNotIn("terminal", state)

    def test_all_waiting_profiles_do_not_claim_completion_or_prepare_any_ID(self):
        value = self.space()
        for profile in value["profiles"]:
            profile["source_cutoff"] = "2099-01-01T00:00:00Z"
        self.publish(value)
        self.drive()
        self.assertEqual(self.origins(), [])
        state = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertNotIn("terminal", state)
        self.assertEqual(set(state["range_waits"]), {"0", "1", "2"})

    def count_reads(self, count):
        value = self.space(starts=("01",), survivors=count + 1,
                           thresholds=[i / 10000 for i in range(1, count + 1)])
        self.publish(value)
        read, scan = supply._read, supply._coarse_scan
        counts = dict(result_reads=0, scan_rows=0)

        def counted_read(root, pin):
            if pin.get("path", "").endswith("/RESULT.json"):
                counts["result_reads"] += 1
            return read(root, pin)

        def counted_scan(*args, **kwargs):
            for row in scan(*args, **kwargs):
                counts["scan_rows"] += 1
                yield row

        with patch.object(supply, "_read", side_effect=counted_read), patch.object(
                supply, "_coarse_scan", side_effect=counted_scan):
            for _ in range(100):
                if supply.refill(self.root) is None:
                    break
            else:
                self.fail("finite fixture did not settle")
        counts["blocks"] = len(self.origins())
        return counts

    def test_boundary_c_each_new_decided_RESULT_is_read_once_for_handoff(self):
        counts = self.count_reads(32)
        self.assertEqual(counts["blocks"], 16)
        self.assertEqual(counts["result_reads"], counts["blocks"])
        journal = (self.root / "records/qfthin_research.jsonl").read_bytes()
        request = supply.core.load(self.root / supply.REQUEST)
        with patch.object(supply, "_read", wraps=supply._read) as read:
            supply._automatic_handoff(self.root, request)
        self.assertFalse(any(call.args[1].get("path", "").endswith("/RESULT.json")
                             for call in read.call_args_list))
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), journal)

    @unittest.expectedFailure
    def test_boundary_c_remaining_full_journal_scans_have_linear_work(self):
        # RESULT materialization is incremental; shared append_trial and the
        # other journal consumers still rescan prefixes. This remains open.
        self.assertLessEqual(self.boundary_evidence["scan_rows"], 20 * 32)

    def test_handoff_cursor_loss_replays_without_new_fine_admissions(self):
        self.count_reads(8)
        state = supply.core.load(self.root / supply.SCAN_STATE)
        state.pop("handoff_after")
        supply.core.atomic(self.root / supply.SCAN_STATE, state)
        journal = (self.root / "records/qfthin_research.jsonl").read_bytes()
        self.assertEqual(supply._automatic_handoff(self.root,
                         supply.core.load(self.root / supply.REQUEST))["registered"], 0)
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), journal)

    def test_partial_fine_publication_recovers_frozen_block_rank(self):
        pin = self.publish(self.space(starts=("01",), survivors=2))
        request = supply._automatic_request(self.root, pin, 0)
        request_sha = self.fixture.pin(self.root / supply.REQUEST, request)["sha256"]
        origin = supply._coarse_next(self.root, request, supply._request_scope(request, request_sha),
            request_sha, {}, supply._read(self.root, request["campaign"]), supply._read(self.root, request["universe"]))
        base, ready = supply._coarse_plan(self.root, origin)
        self.fixture.complete_automatic_block(self.root, origin, base, ready)
        register = supply._register
        calls = 0

        def fail_second(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("after_second_PLAN_before_READY")
            return register(*args, **kwargs)

        with patch.object(supply, "_register", side_effect=fail_second):
            with self.assertRaisesRegex(OSError, "second_PLAN"):
                supply._automatic_handoff(self.root, request)
        self.assertEqual(supply._automatic_handoff(self.root, request)["allocated"], 2)
        fine = [row for row in supply._coarse_scan(self.root)
                if row["result"].get("kind") == research.OFFLINE_BATCH_KIND and row["result"]["state"] == "READY"]
        ranks = [supply._read(self.root, row["result"]["spec"]["inputs"]["plan"])["coarse_allocation"]["block_rank"]
                 for row in fine]
        self.assertEqual(ranks, [1, 2])
        self.assertEqual(supply._automatic_handoff(self.root, request)["registered"], 0)

    def test_changed_valid_prefix_invalidates_handoff_cache_and_replays(self):
        self.count_reads(8)
        journal = self.root / "records/qfthin_research.jsonl"
        body = dict(classification="FREQAI_EXPERIMENT", experiment_id="legacy-paper-prefix",
                    result={"classification": "FORWARD_PREREGISTRATION", "promotion": {"minimum": 10}})
        row = dict(body, record_id=supply.core.digest(body))
        journal.write_bytes(supply.core.canonical(row) + b"\n" + journal.read_bytes())
        before = journal.read_bytes()
        with patch.object(supply, "_read", wraps=supply._read) as read:
            self.assertEqual(supply._automatic_handoff(self.root,
                             supply.core.load(self.root / supply.REQUEST))["registered"], 0)
        self.assertEqual(sum(call.args[1].get("path", "").endswith("/RESULT.json")
                             for call in read.call_args_list), 4)
        self.assertEqual(journal.read_bytes(), before)

    def test_damaged_handoff_cursor_rebuilds_without_permanent_wait(self):
        self.count_reads(8)
        state = supply.core.load(self.root / supply.SCAN_STATE)
        state["handoff_after"]["record_id"] = "f" * 64  # Checksum must reject this cache.
        supply.core.atomic(self.root / supply.SCAN_STATE, state)
        before = (self.root / "records/qfthin_research.jsonl").read_bytes()
        with patch.object(supply, "_read", wraps=supply._read) as read:
            self.assertEqual(supply._automatic_handoff(self.root,
                             supply.core.load(self.root / supply.REQUEST))["registered"], 0)
        self.assertEqual(sum(call.args[1].get("path", "").endswith("/RESULT.json")
                             for call in read.call_args_list), 4)
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), before)

    def test_handoff_checkpoint_does_not_skip_journal_digest_validation(self):
        self.count_reads(8)
        journal = self.root / "records/qfthin_research.jsonl"
        rows = list(supply._coarse_scan(self.root))
        origin = next(row for row in rows if row["result"].get("kind") == supply.COARSE_KIND)
        origin["result"]["members"] = []  # Do not recompute its digest.
        journal.write_bytes(b"".join(supply.core.canonical(row) + b"\n" for row in rows))
        with self.assertRaisesRegex(ValueError, "coarse_automatic_allocation_digest|coarse_fine_origin"):
            supply._automatic_handoff(self.root, supply.core.load(self.root / supply.REQUEST))

    def continuation_policy(self, old_pin, next_space):
        sample = Path(__file__).resolve().parents[1] / "producer/node_research_v1.json"
        profile = json.loads(sample.read_bytes())
        profile.update(schema_version=2, training_clock="FIXED_CLOSED_UTC_WINDOW")
        self.fixture.pin(self.root / supply.paths.NODE_RESEARCH_PATH, dict(
            schema="fixed_development_queue_tail_v1",
            profiles=[dict(value=profile, sha256=supply.core.digest(supply.core.canonical(profile)+b"\n"))],
            generated_space_continuations={old_pin["sha256"]: next_space}))

    def ended_declaration(self, *, allocate_fine=False):
        space = self.space(starts=("01",), survivors=1)
        if not allocate_fine:
            space["profile_limits"] = [0]
        old_pin = self.publish(space, "old-space.json")
        self.drive()
        request = supply.core.load(self.root / supply.REQUEST)
        terminal = supply.core.load(self.root / supply.SCAN_STATE)["terminal"]
        self.assertEqual(terminal["state"], "AUTOMATIC_DECLARATION_COMPLETE")
        self.assertEqual(request["automatic_space"], old_pin)
        self.assertEqual(self.drive(), [None] * 20)
        before = (self.root / "records/qfthin_research.jsonl").read_bytes()
        next_space = supply._read(self.root, old_pin)
        profile = next_space["profiles"][0]
        profile["split"]["windows"][0]["start"] = "2026-10-02T00:00:00Z"
        template = supply._read(self.root, profile["templates"]["BTCUSDT"])
        template["recipe_identity"]["timerange"] = "20261002-20261015"
        profile["templates"]["BTCUSDT"] = self.fixture.pin(self.root / "next-template.json", template)
        return old_pin, next_space, before

    def test_boundary_a_completed_automatic_declaration_builds_next_and_gets_ready_after_restart(self):
        old_pin, next_space, before = self.ended_declaration()
        self.continuation_policy(old_pin, next_space)
        old_pointer = (self.root / supply.REQUEST).read_bytes()
        new_digest = sha256(supply.core.canonical(next_space)+b"\n").hexdigest()
        sealed = self.root / "freeze/generated_spaces" / new_digest / "SPACE.json"
        self.assertFalse(sealed.exists())
        atomic = supply.core.atomic
        def interrupted(path, value):
            if path == self.root / supply.REQUEST:
                raise OSError("pointer interrupted")
            return atomic(path, value)
        with patch.object(supply.core, "atomic", side_effect=interrupted):
            with self.assertRaisesRegex(OSError, "pointer interrupted"):
                supply.refill(self.root)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), old_pointer)
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), before)
        self.assertTrue(sealed.is_file())
        initial_members = [item for row in self.origins() for item in row["result"]["members"]]
        self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        with patch.object(supply, "_coarse_result", side_effect=OSError("after new READY")):
            with self.assertRaisesRegex(OSError, "after new READY"):
                supply.refill(self.root)
        next_origin = self.origins()[-1]
        self.assertEqual(next_origin["result"]["automatic_space"]["sha256"], new_digest)
        self.assertTrue(next_origin["result"]["members"])
        self.drive()
        self.assertEqual(supply.core.load(self.root / supply.REQUEST)["automatic_space"]["sha256"], new_digest)
        members = [item for row in self.origins() for item in row["result"]["members"]]
        self.assertGreater(len(members), len(initial_members))
        self.assertEqual(len(members), len(set(members)))
        self.assertEqual(members[:len(initial_members)], initial_members)
        self.assertEqual(self.origins()[-1]["record_id"], next_origin["record_id"])
        self.assertTrue((self.root / "records/qfthin_research.jsonl").read_bytes().startswith(before))
        self.assertEqual(self.drive(), [None] * 20)

    def test_automatic_continuation_preserves_unclaimed_fine_evaluation(self):
        old_pin, next_space, before = self.ended_declaration(allocate_fine=True)
        original = (self.root / supply.REQUEST).read_bytes()
        self.continuation_policy(old_pin, next_space)
        self.assertEqual(research.next_registered_evaluation(self.root)["state"], "READY")
        self.assertIsNone(supply.refill(self.root))
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), original)
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), before)

    def test_automatic_continuation_with_waiting_first_profile_offers_the_second(self):
        old_pin, next_space, before = self.ended_declaration()
        later = self.fixture.asset_profile(next_space["profiles"][0], "XAU")
        later["source_cutoff"] = "2099-01-01T00:00:00Z"
        next_space["profiles"].insert(0, later)
        next_space["profile_limits"].insert(0, 0)
        self.continuation_policy(old_pin, next_space)
        self.drive(rounds=8)
        current = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertEqual(current["range_waits"]["0"]["state"], "WAIT_COARSE_SUCCESSOR_INPUT")
        self.assertEqual(self.origins()[-1]["result"]["range_index"], 1)
        self.assertEqual(self.origins()[-1]["result"]["automatic_space"]["sha256"],
                         sha256(supply.core.canonical(next_space) + b"\n").hexdigest())
        self.assertTrue((self.root / "records/qfthin_research.jsonl").read_bytes().startswith(before))

    def test_automatic_continuation_reuses_old_profile_without_repeating_work(self):
        old_pin, next_space, before = self.ended_declaration()
        new_digest = next_space["profiles"][0]["templates"]["BTCUSDT"]["sha256"]
        primary = supply._read(self.root, old_pin)["profiles"][0]
        self.assertNotEqual(primary["templates"]["BTCUSDT"]["sha256"], new_digest)
        next_space["profiles"].insert(0, primary)
        next_space["profile_limits"].insert(0, 0)
        members_before = self.origins()[0]["result"]["members"]
        self.continuation_policy(old_pin, next_space)
        self.drive()
        old, new = self.origins()
        self.assertEqual(old["result"]["members"], members_before)
        self.assertTrue(set(new["result"]["members"]).isdisjoint(members_before))
        self.assertEqual(new["result"]["range_index"], 1)
        self.assertEqual(new["result"]["automatic_space"]["sha256"],
                         sha256(supply.core.canonical(next_space) + b"\n").hexdigest())
        self.assertTrue((self.root / "records/qfthin_research.jsonl").read_bytes().startswith(before))

    def test_automatic_continuation_cycle_preserves_the_original_pointer(self):
        old_pin, _, before = self.ended_declaration()
        self.continuation_policy(old_pin, supply._read(self.root, old_pin))
        original = (self.root / supply.REQUEST).read_bytes()
        with self.assertRaisesRegex(ValueError, "coarse_continuation_cycle"):
            supply.refill(self.root)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), original)
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), before)

    def observe_scope_boundary(self):
        # Identity unit boundary, not two installed-release compatibility.
        # Scope cannot be loosened before evaluator/source closure is complete.
        pin = self.publish(self.space(starts=("01",), survivors=1))
        request = supply._automatic_request(self.root, pin, 0)
        request_sha = self.fixture.pin(self.root / supply.REQUEST, request)["sha256"]
        with patch.dict(os.environ, QF_NODE_SOURCE_MANIFEST_SHA256="a" * 64):
            before = supply._request_scope(request, request_sha)
        with patch.dict(os.environ, QF_NODE_SOURCE_MANIFEST_SHA256="b" * 64):
            after = supply._request_scope(request, request_sha)
        return before, after

    @unittest.expectedFailure
    def test_boundary_d_provenance_only_scope_change_preserves_scientific_scope(self):
        self.assertEqual(*self.boundary_evidence)


if __name__ == "__main__":
    unittest.main()
