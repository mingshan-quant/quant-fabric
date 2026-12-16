"""Known #747/#755 boundaries, using the real Freqtrade imports.

Only market evaluation, market coverage/config and the container loopback guard
are fixture-controlled. Pins, generator IDs, journals, CAS, quota recovery and
cursor writes are the actual implementation. These are not throughput or
economic measurements. expectedFailure names an open requirement, not a pass.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import gzip
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.research import test_generated_history_supply as fixtures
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
        elif self._testMethodName == "test_boundary_e_partial_scientific_overlap_has_frozen_ownership":
            self.boundary_evidence = self.observe_partial_overlap_ownership()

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
        request = supply._automatic_request(self.root, state["automatic_space"], 1)
        request_sha = sha256(supply.core.canonical(request) + b"\n").hexdigest()
        self.assertEqual(state["range_waits"]["1"]["scope"], supply._request_scope(request, request_sha))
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
        value = self.space(starts=("01", "02", "03"))
        value["profiles"][1]["source_cutoff"] = "2099-01-01T00:00:00Z"
        universe = supply._read(self.root, value["profiles"][2]["universe"])
        universe["events"][0]["eligible"] = False
        value["profiles"][2]["universe"] = self.fixture.pin(self.root / "empty-universe.json", universe)
        self.publish(value)
        supply.refill(self.root)
        with patch.object(supply, "_coarse_result", side_effect=OSError("before_current_block_runs")):
            with self.assertRaisesRegex(OSError, "before_current_block_runs"):
                supply.refill(self.root)
        # Profile 2 has no eligible historical members, so it saves an empty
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

    def large_profile(self, count, *, profiles=1):
        """A real generator checkpoint, with no forged membership IDs.

        The earlier generated page is a cursor fixture; it is not represented
        as evaluated work or as an economic sample in the trial ledger.
        """
        size = max(5000, count + 10)
        value = self.space(starts=tuple(f"{i + 1:02}" for i in range(profiles)),
                           survivors=profiles, thresholds=[i / 100000 for i in range(1, size + 1)])
        campaign = supply._read(self.root, value["campaign"])
        campaign["compute_budget"] = dict(max_scanned_candidates=size + 1000, max_emitted_candidates=size + 1000)
        value["campaign"] = self.fixture.pin(self.root / "large-campaign.json", campaign)
        pin = self.publish(value, "large-space.json")
        requests = []
        for index in range(profiles):
            request = supply._automatic_request(self.root, pin, index)
            campaign = supply._read(self.root, request["campaign"])
            universe = supply._read(self.root, request["universe"])
            page = supply.generator.generate_page(campaign, universe, [], limit=count)
            self.assertEqual(len(page["candidates"]), count)
            self.assertIsNotNone(page["next_cursor"])
            request_sha = sha256(supply.core.canonical(request) + b"\n").hexdigest()
            scope = supply._request_scope(request, request_sha)
            current = dict(scope=scope, cursor=page["next_cursor"], automatic_space=pin, range_index=index)
            requests.append((request, scope, request_sha, current, campaign, universe))
        return requests

    def test_3800_real_IDs_keep_READY_and_state_bounded_with_one_cursor_payload(self):
        args, = self.large_profile(3800)
        origin = supply._coarse_next(self.root, *args)
        ready = supply._read(self.root, origin["result"]["ready"])
        state = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertEqual(supply.core.MAX_STATE, 524288)
        self.assertLess(origin["result"]["ready"]["bytes"], 16384)
        self.assertLess((self.root / supply.SCAN_STATE).stat().st_size, 16384)
        self.assertEqual(ready["cursor"]["cursor"], ready["cursor"]["range_cursors"]["0"]["cursor"])
        reference = state["cursor"]
        self.assertEqual(reference["schema"], supply.CURSOR_REFERENCE)
        self.assertEqual(len(list((self.root / "state/native_generated_cursors").glob("*/*.json"))), 1)
        self.assertGreater(reference["payload"]["bytes"], 250000)
        self.assertLess(reference["payload"]["bytes"], supply.core.MAX_STATE)
        recovered = supply._restore_cursor(self.root, args[1], reference)
        self.assertEqual(recovered["emitted_total"], 3802)
        self.assertEqual(len(set(recovered["seen_trial_ids"])), 3802)
        self.assertTrue(set(args[3]["cursor"]["seen_trial_ids"]) <= set(recovered["seen_trial_ids"]))

    def test_multiple_partial_profiles_do_not_aggregate_ID_tails_into_READY(self):
        requests = self.large_profile(1900, profiles=4)
        for args in requests:
            origin = supply._coarse_next(self.root, *args)
            self.assertLess(origin["result"]["ready"]["bytes"], 16384)
            self.assertLess((self.root / supply.SCAN_STATE).stat().st_size, 16384)
        state = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertEqual(set(state["range_cursors"]), {"0", "1", "2", "3"})
        for index, args in enumerate(requests):
            current = supply._automatic_cursor(state, args[0]["automatic_space"], index)
            cursor = supply._restore_cursor(self.root, args[1], current["cursor"])
            self.assertEqual(cursor["emitted_total"], 1902)
            self.assertEqual(len(set(cursor["seen_trial_ids"])), 1902)

    def test_single_profile_beyond_7300_IDs_uses_existing_exact_membership_chunks(self):
        args, = self.large_profile(8200)
        origin = supply._coarse_next(self.root, *args)
        state = supply.core.load(self.root / supply.SCAN_STATE)
        native = supply._cursor_payload(self.root, args[1], state["cursor"])
        self.assertEqual(len(native["membership_chunks"]), 2)
        self.assertEqual(len(native["seen_trial_ids"]), 10)
        self.assertLess(origin["result"]["ready"]["bytes"], 16384)
        self.assertLess(state["cursor"]["payload"]["bytes"], 16384)
        restored = supply._restore_cursor(self.root, args[1], state["cursor"])
        self.assertEqual(restored["emitted_total"], 8202)
        self.assertEqual(len(set(restored["seen_trial_ids"])), 8202)

    def test_reference_cursor_crosses_existing_binary_membership_boundary(self):
        args, = self.large_profile(4094)
        supply._coarse_next(self.root, *args)
        state = supply.core.load(self.root / supply.SCAN_STATE)
        first = state["cursor"]
        original = Path(first["payload"]["path"]).read_bytes()
        native = supply._cursor_payload(self.root, args[1], first)
        self.assertEqual(native["schema"], supply.NATIVE_CURSOR)
        self.assertEqual(native["seen_trial_ids"], [])
        self.assertEqual(len(native["membership_chunks"]), 1)
        following = (*args[:3], state, *args[4:])
        supply._coarse_next(self.root, *following)
        latest = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertEqual(supply._restore_cursor(self.root, args[1], latest["cursor"])["emitted_total"], 4098)
        self.assertEqual(Path(first["payload"]["path"]).read_bytes(), original)
        self.assertNotEqual(first, latest["cursor"])

    def test_READY_reference_recovers_after_mutable_state_write_fails(self):
        args, = self.large_profile(3800)
        self.fixture.pin(self.root / supply.REQUEST, args[0])
        supply.core.atomic(self.root / supply.SCAN_STATE, args[3])
        before = (self.root / supply.SCAN_STATE).read_bytes()
        atomic = supply.core.atomic

        def crash(path, value, *extra, **kwargs):
            if path == self.root / supply.SCAN_STATE:
                raise OSError("after_READY_before_scan_state")
            return atomic(path, value, *extra, **kwargs)

        with patch.object(supply.core, "atomic", side_effect=crash):
            with self.assertRaisesRegex(OSError, "before_scan_state"):
                supply._coarse_next(self.root, *args)
        self.assertEqual((self.root / supply.SCAN_STATE).read_bytes(), before)
        origin, = self.origins()
        ref = supply._read(self.root, origin["result"]["ready"])["cursor"]["cursor"]
        self.assertEqual(supply._restore_cursor(self.root, args[1], ref)["emitted_total"], 3802)
        supply.refill(self.root)
        state = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertGreaterEqual(state["scanned"], 3802)
        self.assertEqual(self.origins()[0], origin)
        members = [trial for row in self.origins() for trial in row["result"]["members"]]
        self.assertEqual(len(members), len(set(members)))

    def test_sealed_cursor_before_failed_READY_is_reused_without_rewriting(self):
        args, = self.large_profile(3800)
        with patch.object(research, "append_trial", side_effect=OSError("before_READY_append")):
            with self.assertRaisesRegex(OSError, "before_READY_append"):
                supply._coarse_next(self.root, *args)
        payload, = list((self.root / "state/native_generated_cursors").glob("*/*.json"))
        original = payload.read_bytes()
        self.assertEqual(self.origins(), [])
        supply._coarse_next(self.root, *args)
        self.assertEqual(payload.read_bytes(), original)
        self.assertEqual(len(list((self.root / "state/native_generated_cursors").glob("*/*.json"))), 1)
        self.assertEqual(len(self.origins()), 1)

    def test_legacy_inline_profile_table_is_compacted_without_moving_checkpoints(self):
        requests = self.large_profile(1900, profiles=3)
        state = dict(requests[1][3], range_cursors={str(i): requests[i][3] for i in range(2)})
        supply.core.atomic(self.root / supply.SCAN_STATE, state)
        supply._coarse_next(self.root, *requests[2])
        compact = supply.core.load(self.root / supply.SCAN_STATE)
        self.assertLess((self.root / supply.SCAN_STATE).stat().st_size, 16384)
        for index, args in enumerate(requests):
            cursor = supply._restore_cursor(self.root, args[1], compact["range_cursors"][str(index)]["cursor"])
            self.assertEqual(cursor["emitted_total"], 1902 if index == 2 else 1900)
            if index < 2:
                self.assertEqual(cursor, args[3]["cursor"])

    def test_corrupted_or_cross_scope_cursor_reference_cannot_resume(self):
        args, = self.large_profile(32)
        supply._coarse_next(self.root, *args)
        state = supply.core.load(self.root / supply.SCAN_STATE)
        reference = state["cursor"]
        with self.assertRaisesRegex(ValueError, "generated_history_cursor_pin"):
            supply._restore_cursor(self.root, "f" * 64, reference)
        payload = Path(reference["payload"]["path"])
        payload.write_bytes(b"X" + payload.read_bytes()[1:])
        before = list(supply._coarse_scan(self.root))
        with self.assertRaisesRegex(ValueError, "historical_input_changed"):
            supply._coarse_next(self.root, *args[:3], state, *args[4:])
        self.assertEqual(list(supply._coarse_scan(self.root)), before)

    def test_cutoff_only_alias_is_rejected_before_readiness_can_choose_owner(self):
        value = self.space(starts=("01", "01"), survivors=2)
        value["profiles"][0]["source_cutoff"] = "2099-01-01T00:00:00Z"
        pin = self.publish(value)
        ids = []
        for index in range(2):
            request = supply._automatic_request(self.root, pin, index)
            page = supply.generator.generate_page(supply._read(self.root, request["campaign"]),
                                                  supply._read(self.root, request["universe"]), [])
            ids.append([row["trial_id"] for row in page["candidates"]])
        self.assertTrue(ids[0])
        self.assertEqual(ids[0], ids[1])
        before = (self.root / supply.REQUEST).read_bytes()
        with self.assertRaisesRegex(ValueError, "coarse_duplicate_scientific_profiles:0:1"):
            supply.refill(self.root)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), before)
        self.assertEqual(self.origins(), [])
        self.assertFalse((self.root / supply.SCAN_STATE).exists())

    def test_cutoff_with_changed_historical_membership_is_distinct_science(self):
        value = self.space(starts=("01", "01"), survivors=2)
        universe = supply._read(self.root, value["profiles"][0]["universe"])
        event = dict(universe["events"][0], eligible=False,
                     known_at="2026-10-05T00:00:00Z", effective_at="2026-10-05T00:00:00Z")
        universe["events"].append(event)
        universe_pin = self.fixture.pin(self.root / "changed-membership.json", universe)
        for profile, cutoff in zip(value["profiles"], ("2026-10-04T00:00:00Z", "2026-10-20T00:00:00Z")):
            profile.update(universe=universe_pin, source_cutoff=cutoff)
        pin = self.publish(value)
        self.assertIsNone(supply._validate_automatic_ownership(self.root, pin))
        pages = []
        for index in range(2):
            request = supply._automatic_request(self.root, pin, index)
            pages.append(supply.generator.generate_page(supply._read(self.root, request["campaign"]),
                         supply._read(self.root, request["universe"]), []))
        self.assertNotEqual([row["trial_id"] for row in pages[0]["candidates"]],
                            [row["trial_id"] for row in pages[1]["candidates"]])

    def test_already_activated_legacy_alias_declaration_is_not_reinterpreted(self):
        value = self.space(starts=("01", "01"), survivors=2)
        pin = self.publish(value)
        request = supply._automatic_request(self.root, pin, 0)
        self.fixture.pin(self.root / supply.REQUEST, request)
        self.drive()
        origins = self.origins()
        self.assertEqual(len(origins), 1)
        self.assertEqual(len(origins[0]["result"]["members"]), 2)
        self.assertEqual(supply.core.load(self.root / supply.SCAN_STATE)["terminal"]["ranges"], 2)

    def test_direct_successor_activation_rejects_equivalent_new_profiles(self):
        value = self.space(starts=("01",), survivors=2)
        old_pin = self.publish(value, "activation-old-space.json")
        old = supply._automatic_request(self.root, old_pin, 0)
        old_request = self.fixture.pin(self.root / supply.REQUEST, old)
        value["profiles"].append(dict(value["profiles"][0]))
        value["profile_limits"] = [1, 1]
        new_pin = self.fixture.pin(self.root / "activation-new-space.json", value)
        following = supply._automatic_request(self.root, new_pin, 0)
        self.assertEqual(old["campaign"]["sha256"], following["campaign"]["sha256"])
        before = (self.root / supply.REQUEST).read_bytes()
        observation = supply.core.state_locked(self.root).get("nr_evaluation")
        with self.assertRaisesRegex(ValueError, "coarse_duplicate_scientific_profiles:0:1"):
            supply._activate_request(self.root, old_request["sha256"], following, previous_scope="a" * 64)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), before)
        self.assertEqual(supply.core.state_locked(self.root).get("nr_evaluation"), observation)
        self.assertEqual(self.origins(), [])
        # A stale caller loses the CAS before checking someone else's new
        # declaration; it cannot replace the competing pointer or observation.
        concurrent = dict(automatic_space=old_pin)
        self.fixture.pin(self.root / supply.REQUEST, concurrent)
        with self.assertRaisesRegex(ValueError, "coarse_successor_request_changed"):
            supply._activate_request(self.root, old_request["sha256"], following, previous_scope="a" * 64)
        self.assertEqual(supply.core.load(self.root / supply.REQUEST), concurrent)
        self.assertEqual(supply.core.state_locked(self.root).get("nr_evaluation"), observation)

    def test_direct_profile_rotation_preserves_activated_legacy_declaration(self):
        pin = self.publish(self.space(starts=("01", "01"), survivors=2), "activation-legacy-space.json")
        current = supply._automatic_request(self.root, pin, 0)
        request_sha = self.fixture.pin(self.root / supply.REQUEST, current)["sha256"]
        following = supply._automatic_request(self.root, pin, 1)
        self.assertEqual(supply._activate_request(self.root, request_sha, following, previous_scope="a" * 64),
                         supply.SCAN_ADVANCED)
        self.assertEqual(supply.core.load(self.root / supply.REQUEST), following)
        self.assertEqual(self.origins(), [])

    def test_plain_request_successor_uses_the_same_new_declaration_check(self):
        pin = self.publish(self.space(starts=("01", "01"), survivors=2), "plain-successor-space.json")
        following = supply._automatic_request(self.root, pin, 0)
        current = dict(self.fixture.request, coarse=dict(block_size=2),
                       successor_request=self.fixture.pin(self.root / "plain-successor.json", following))
        self.assertNotEqual(current["campaign"]["sha256"], following["campaign"]["sha256"])
        request_sha = self.fixture.pin(self.root / supply.REQUEST, current)["sha256"]
        before = (self.root / supply.REQUEST).read_bytes()
        with self.assertRaisesRegex(ValueError, "coarse_duplicate_scientific_profiles:0:1"):
            supply._coarse_advance_scope(self.root, current, request_sha, "a" * 64)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), before)
        self.assertEqual(self.origins(), [])

    def test_successor_pointer_changed_during_validation_is_never_overwritten(self):
        value = self.space(starts=("01",), survivors=2)
        pin = self.publish(value, "validation-old-space.json")
        current = supply._automatic_request(self.root, pin, 0)
        request_sha = self.fixture.pin(self.root / supply.REQUEST, current)["sha256"]
        following_pin = self.fixture.pin(self.root / "validation-new-space.json", value)
        following = supply._automatic_request(self.root, following_pin, 0)
        observation = supply.core.state_locked(self.root).get("nr_evaluation")
        validate = supply._validate_automatic_ownership
        concurrent = dict(automatic_space=pin)

        def changed_pointer(root, new_pin):
            validate(root, new_pin)
            self.fixture.pin(root / supply.REQUEST, concurrent)

        with patch.object(supply, "_validate_automatic_ownership", side_effect=changed_pointer):
            with self.assertRaisesRegex(ValueError, "coarse_successor_request_changed"):
                supply._activate_request(self.root, request_sha, following, previous_scope="a" * 64)
        self.assertEqual(supply.core.load(self.root / supply.REQUEST), concurrent)
        self.assertEqual(supply.core.state_locked(self.root).get("nr_evaluation"), observation)
        self.assertEqual(self.origins(), [])

    def test_direct_new_declaration_activation_still_honors_pause(self):
        value = self.space(starts=("01",), survivors=2)
        pin = self.publish(value, "pause-old-space.json")
        current = supply._automatic_request(self.root, pin, 0)
        request_sha = self.fixture.pin(self.root / supply.REQUEST, current)["sha256"]
        following_pin = self.fixture.pin(self.root / "pause-new-space.json", value)
        following = supply._automatic_request(self.root, following_pin, 0)
        with patch.object(supply.core, "control", return_value=dict(pause_new=True)):
            with self.assertRaises(supply._Paused):
                supply._activate_request(self.root, request_sha, following, previous_scope="a" * 64)
        self.assertEqual(supply.core.load(self.root / supply.REQUEST), current)
        self.assertEqual(self.origins(), [])

    def observe_partial_overlap_ownership(self):
        # Entire-profile equivalence is rejected before activation. Distinct
        # universes can still overlap on individual scientific IDs; that is a
        # separate, unresolved ownership rule, not an excuse to inflate IDs.
        observations = []
        for waiting in (False, True):
            fixture = fixtures.NativeGeneratedSupply()
            fixture.setUp()
            try:
                root = fixture.root
                pin = fixture.automatic_fixture(starts=("01", "01"), survivors=2)
                value = supply._read(root, pin)
                universe = supply._read(root, value["profiles"][1]["universe"])
                universe["events"].append(dict(universe["events"][0], symbol="ETHUSDT"))
                value["profiles"][1]["universe"] = fixture.pin(root / "overlap-universe.json", universe)
                if waiting:
                    value["profiles"][0]["source_cutoff"] = "2099-01-01T00:00:00Z"
                pin = fixture.pin(root / "overlap-space.json", value)
                fixture.pin(root / supply.REQUEST, dict(automatic_space=pin))
                for _ in range(20):
                    supply.refill(root)
                origins = [row for row in supply._coarse_scan(root)
                           if row["result"].get("kind") == supply.COARSE_KIND
                           and row["result"]["state"] == "READY"]
                owners = {trial: row["result"]["range_index"] for row in origins
                          for trial in row["result"]["members"]}
                self.assertEqual(len(owners), 2)
                observations.append(owners)
            finally:
                fixture.doCleanups()
        self.assertEqual(set(observations[0]), set(observations[1]))
        return observations

    @unittest.expectedFailure
    def test_boundary_e_partial_scientific_overlap_has_frozen_ownership(self):
        # Evidence/import/I/O/setup faults occur outside expectedFailure.
        self.assertEqual(*self.boundary_evidence)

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

    def test_invalid_successor_page_size_fails_before_sealing_the_space(self):
        old, next_space, before = self.ended_declaration()
        next_space["coarse"]["block_size"] = 1
        self.continuation_policy(old, next_space)
        request = (self.root / supply.REQUEST).read_bytes()
        target = self.root / "freeze/generated_spaces" / sha256(supply.core.canonical(next_space) + b"\n").hexdigest()
        with self.assertRaisesRegex(ValueError, "coarse_campaign_fields"):
            supply.refill(self.root)
        self.assertFalse(target.exists())
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), request)
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), before)

    def archive_source(self, first, last, *, gap=False, missing_mark=False, missing_market_file=False,
                       legacy_terminal=False, preheat_days=1, market="BTCUSDT"):
        start = datetime.strptime(first, "%Y%m%d").replace(tzinfo=timezone.utc)
        end = datetime.strptime(last, "%Y%m%d").replace(tzinfo=timezone.utc)
        hour = 3_600_000
        begin_ms = int((start - timedelta(days=preheat_days)).timestamp()) * 1000
        end_ms = int(end.timestamp()) * 1000
        asset = market.removesuffix("USDT") + "_USDT_USDT-1h-"
        raw = {f"{asset}{kind}.json": supply.core.canonical(
            [[at, 100, 110, 90, 104, 20] for at in range(begin_ms, end_ms, hour)
             if not (gap and kind == "futures" and at == begin_ms + 26 * hour)]) + b"\n"
            for kind in ("mark", "futures")}
        fund = [[at, .0001] for at in range(begin_ms, end_ms, 8 * hour)]
        funding_name = f"{asset}funding_rate.json"
        raw[funding_name] = supply.core.canonical(fund) + b"\n"
        if missing_market_file:
            del raw[f"{asset}mark.json"]
        identity = dict(timerange=f"{first}-{last}", files={
            name: dict(bytes=len(body), sha256=sha256(body).hexdigest()) for name, body in raw.items()})
        if preheat_days > 1:
            identity["preheat_days"] = preheat_days
        version = supply.core.digest(identity)
        base = self.root / "state/native_input_versions" / version
        (base / "futures").mkdir(parents=True)
        for name, body in raw.items():
            (base / "futures" / name).write_bytes(body)
        page_name = f"public-funding/{market}/{begin_ms}.json"
        page_times = [at for at, _ in fund]
        if legacy_terminal:
            page_times.append(end_ms)
        page = self.fixture.pin(base / page_name, [dict(symbol=market, fundingTime=at,
            fundingRate="0.0001", markPrice=None if missing_mark and at == fund[0][0] else "100") for at in page_times])
        return self.fixture.pin(base / "MANIFEST.json", dict(version=version, identity=identity,
            download_receipt={"funding_completion": {funding_name: dict(verified_original_events=True,
                rows=len(page_times), pages=[dict(page, path=page_name, rows=len(page_times))])}}))

    def archive_policy(self, old, sources):
        # No predecessor map or pre-rendered declaration is installed.
        self.continuation_policy(old, {})
        path = self.root / supply.paths.NODE_RESEARCH_PATH
        config = supply.core.load(path)
        del config["generated_space_continuations"]
        space = supply._read(self.root, old)
        profile = space["profiles"][0]
        config["generated_archive_supply"] = dict(campaign=space["campaign"], sources=sources,
            markets={"BTCUSDT": dict(template=profile["templates"]["BTCUSDT"], universe=profile["universe"])},
            exit_buffer_days=3, block_size=2)
        self.fixture.pin(path, config)
        return path

    def test_appended_archive_keeps_cursor_and_only_opens_new_window(self):
        old, _, _ = self.ended_declaration()
        original = self.archive_source("20261001", "20261015")
        added = self.archive_source("20261018", "20261102")
        path = self.archive_policy(old, [original])
        self.drive()
        pending = research.next_registered_evaluation(self.root)
        with patch.object(research, "_offline_evaluate", side_effect=ValueError("fixture_fine_failure")):
            research.run_registered_batch(self.root, [pending["experiment_id"]])
        self.assertEqual(self.drive(), [None] * 20)
        journal = self.root / "records/qfthin_research.jsonl"
        settled = journal.read_bytes()
        old_origins = self.origins()
        config = supply.core.load(path)
        config["generated_archive_supply"]["sources"].append(added)
        self.fixture.pin(path, config)

        with patch.object(supply, "_archive_payload", wraps=supply._archive_payload) as read:
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        self.assertEqual([call.args[1] for call in read.call_args_list], [added])
        request = supply.core.load(self.root / supply.REQUEST)
        self.assertEqual(supply._read(self.root, request["automatic_space"])["archive_slot"]["index"], 1)
        self.drive()
        current = self.origins()
        self.assertEqual(current[:-1], old_origins)
        new_members = set(current[-1]["result"]["members"])
        self.assertEqual(len(new_members), 2)
        self.assertFalse(new_members.intersection(
            member for row in old_origins for member in row["result"]["members"]))
        self.assertTrue(journal.read_bytes().startswith(settled))

    def stage_native_publication(self, pin, previous, *, commit=True, exact_funding=True, reviewed=True):
        import input_versions as inputs
        source = supply._read(self.root, pin)
        identity = dict(source["identity"], native_profile=inputs.NATIVE_PROFILE,
                        previous_input_version=previous)
        if reviewed:
            identity["reviewed_profile_order"] = ["1" * 64]
        plan_identity = {key: value for key, value in identity.items() if key != "files"}
        plan_id = supply.core.digest(plan_identity)
        plan = {"identity": plan_identity, "plan_id": plan_id}
        version = supply.core.digest(identity)
        receipt = dict(source["download_receipt"], plan_id=plan_id, execution_id=plan_id + "-0001",
                       status="EXITED", exit_code=0, engine_version="2026.10", resource_stop=None)
        if not exact_funding:
            receipt.pop("funding_completion")
        new = inputs.version_path(self.root, version, native=True)
        Path(pin["path"]).parent.rename(new)
        published = self.fixture.pin(new / "MANIFEST.json",
                                     dict(identity=identity, version=version, download_receipt=receipt))
        intent = self.root / ("state/input_download/" + plan_id + ".publish.json")
        self.fixture.pin(intent, dict(version=version, manifest_sha256=published["sha256"]))
        self.fixture.pin(intent.with_name(receipt["execution_id"] + ".receipt.json"), receipt)
        if commit:
            inputs._adopt(self.root, plan, version)
        return published, plan, version, intent

    def test_committed_native_publications_continue_unchanged_archive_in_order(self):
        import input_versions as inputs
        old, _, _ = self.ended_declaration()
        first = self.archive_source("20261001", "20261015")
        file = self.archive_policy(old, [first])
        config = file.read_bytes()
        def settle_generated_work():
            self.drive()
            pending = research.next_registered_evaluation(self.root)
            if pending is not None:
                with patch.object(research, "_offline_evaluate", side_effect=ValueError("fixture_fine_failure")):
                    research.run_registered_batch(self.root, [pending["experiment_id"]])
        settle_generated_work()
        prior = self.origins()
        self.assertEqual(self.drive(), [None] * 20)
        base = Path(first["path"]).parent.name
        supply.core.observe(self.root, input_version_current=base)
        a, plan, ver, _ = self.stage_native_publication(
            self.archive_source("20261001", "20261102"), base, commit=False)
        self.assertEqual(self.drive(), [None] * 20)
        inputs._adopt(self.root, plan, ver)
        gap, _, newer, _ = self.stage_native_publication(
            self.archive_source("20260910", "20260925"), ver, exact_funding=False)
        b, _, _, _ = self.stage_native_publication(self.archive_source("20261001", "20261119"), newer)
        # An older node can have valid publications and an exhausted archive
        # before it gets an explicit publication base. Refill consumes them
        # without waiting for another publication or changing the old cursor first.
        supply.core.observe(self.root, input_update={"state": "WAIT_INPUT"},
                            native_input_publication_base=None)
        cursor_before_refill = supply.core.load(self.root / supply.REQUEST)
        preceding_space = supply._read(self.root, cursor_before_refill["automatic_space"])
        policy = supply.core.load(file)["generated_archive_supply"]
        self.assertIsNone(supply._archive_slot(policy, preceding_space))
        self.assertEqual(len(inputs.committed_native_inputs(self.root)), 3)
        with patch.object(supply, "_archive_payload", wraps=supply._archive_payload) as read:
            settle_generated_work()
            settle_generated_work()
        self.assertEqual([call.args[1] for call in read.call_args_list], [a, gap, b])
        self.assertEqual([(call.args[5].strftime("%Y%m%d"), call.args[6].strftime("%Y%m%d"))
                          for call in read.call_args_list if call.args[1] != gap],
                         [("20261012", "20261030"), ("20261030", "20261116")])
        req = supply.core.load(self.root / supply.REQUEST)
        slot = supply._read(self.root, req["automatic_space"])["archive_slot"]
        self.assertEqual(slot["index"], 3)
        skipped = self.root / "records/native-generated-archive" / slot["policy_sha256"] / "2/UNAVAILABLE.json"
        self.assertEqual(supply.core.load(skipped)["reason"], "MISSING_PINNED_FUNDING_ORIGINALS")
        observed = self.origins()
        self.assertEqual(observed[:-2], prior)
        self.assertEqual(len({candidate for row in observed for candidate in row["result"]["members"]}),
                         sum(len(row["result"]["members"]) for row in observed))
        self.assertEqual(file.read_bytes(), config)
        self.assertEqual(self.drive(), [None] * 20)
        before = (self.root / supply.REQUEST).read_bytes()
        supply.core.observe(self.root, native_input_publication_base=None)
        self.assertEqual(inputs.committed_native_inputs(self.root), [(a, "20261001-20261102"),
            (gap, "20260910-20260925"), (b, "20261001-20261119")])
        self.assertEqual(self.drive(), [None] * 20)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), before)

    def add_committed_market_metadata(self, path):
        fixed = supply.core.load(path)
        existing = fixed["generated_archive_supply"]["markets"]["BTCUSDT"]
        template = supply._read(self.root, existing["template"])
        folder = self.root / "new-market-public"
        listing = dict(symbol="BNBUSDT", contractType="PERPETUAL", quoteAsset="USDT", marginAsset="USDT",
                       status="TRADING", onboardDate=1, deliveryDate=4133404800000)
        meta = self.fixture.pin(folder / "exchangeInfo.json", {"symbols": [listing]})
        plan = "e" * 64
        ledger = self.fixture.pin(folder / "ledger.json", dict(schema_version=1, plan_id=plan,
            max_new_bytes=2_000_000_000, charged_new_bytes=meta["bytes"],
            cache={key: meta[key] for key in ("bytes", "sha256")}))
        freeze = self.fixture.pin(folder / "FREEZE.json", dict(plan_id=plan, metadata_sha256=meta["sha256"],
                                                               endpoint=supply.public_market_proxy_v1.ENDPOINT))
        template.update(public_cache_dir=str(folder), public_freeze=freeze["path"],
                        public_freeze_sha256=freeze["sha256"], public_ledger_sha256=ledger["sha256"],
                        base_config={"exchange": {"pair_whitelist": ["BTC/USDT:USDT"]}})
        template["recipe_identity"]["public_metadata_sha256"] = meta["sha256"]
        existing["template"] = self.fixture.pin(self.root / "market-template.json", template)
        self.fixture.pin(path, fixed)
        return fixed

    def settle_archive_evaluation(self):
        self.drive()
        work = research.next_registered_evaluation(self.root)
        if work is not None:
            with patch.object(research, "_offline_evaluate", side_effect=ValueError("fixture_fine_failure")):
                research.run_registered_batch(self.root, [work["experiment_id"]])

    def test_committed_new_market_continues_exhausted_archive_without_rewriting_prefix(self):
        import input_versions as inputs

        old, _, _ = self.ended_declaration()
        first = self.archive_source("20261001", "20261015")
        path = self.archive_policy(old, [first])
        fixed = self.add_committed_market_metadata(path)

        self.settle_archive_evaluation()
        self.assertEqual(self.drive(), [None] * 20)
        before = self.origins()
        predecessor = Path(first["path"]).parent.name
        supply.core.observe(self.root, input_version_current=predecessor)
        independent = self.archive_source("20261001", "20261015", market="BNBUSDT")
        publication, publication_plan, version, _ = self.stage_native_publication(
            independent, predecessor, commit=False)
        self.assertEqual(self.drive(), [None] * 20)
        inputs._adopt(self.root, publication_plan, version)
        self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        request = supply.core.load(self.root / supply.REQUEST)
        expanded = supply._read(self.root, request["automatic_space"])
        profile = expanded["profiles"][0]
        self.assertEqual(set(profile["templates"]), {"BNBUSDT"})
        self.assertEqual(supply.core.load(Path(profile["data_snapshot"]["source_ref"]))["source"], publication)
        legacy = fixed["generated_archive_supply"]
        self.assertEqual(expanded["archive_slot"]["policy_sha256"], supply.core.digest(legacy))
        self.assertEqual(expanded["archive_slot"]["next_index"], 1)
        marker = Path(profile["data_snapshot"]["source_ref"]).with_name("MARKET_COMPLETED.json")
        self.assertFalse(marker.exists())
        self.settle_archive_evaluation()
        self.assertEqual(self.drive(), [None] * 20)
        self.assertEqual(supply.core.load(marker)["space_sha256"], request["automatic_space"]["sha256"])
        self.assertEqual(self.origins()[:len(before)], before)
        self.assertGreater(len(self.origins()), len(before))
        self.assertEqual(supply.core.load(path), fixed)

    def test_committed_market_runs_while_unrelated_fixed_window_is_reserved(self):
        self.check_committed_market_during_reservation(
            new_window=("20261018", "20261101"), preheat_days=1,
            reserved=["2026-10-10T00:00:00Z", "2026-10-11T00:00:00Z"],
            expected_cursor=2)

    def test_committed_market_runs_when_every_fixed_slot_is_still_reserved(self):
        self.check_committed_market_during_reservation(
            new_window=("20261001", "20261015"), preheat_days=4,
            reserved=["2026-09-28T00:00:00Z", "2026-09-29T00:00:00Z"],
            expected_cursor=None)

    def check_committed_market_during_reservation(self, *, new_window, preheat_days, reserved, expected_cursor):
        old, _, prefix = self.ended_declaration()
        prior = self.archive_source("20261001", "20261015", preheat_days=preheat_days)
        path = self.archive_policy(old, [prior])
        fixed = self.add_committed_market_metadata(path)
        fixed["sealed_interval_utc"] = reserved
        self.fixture.pin(path, fixed)
        self.assertEqual(self.drive(), [supply.COARSE_WAIT] * 20)
        predecessor = Path(prior["path"]).parent.name
        supply.core.observe(self.root, input_version_current=predecessor)
        new_market = self.archive_source(*new_window, market="BNBUSDT")
        publication, _, _, _ = self.stage_native_publication(new_market, predecessor)
        with patch.object(supply, "_archive_payload", wraps=supply._archive_payload) as payload:
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        self.assertNotIn(prior, [call.args[1] for call in payload.call_args_list])
        pin = supply.core.load(self.root / supply.REQUEST)["automatic_space"]
        space = supply._read(self.root, pin)
        if expected_cursor is None:
            self.assertNotIn("archive_slot", space)
        else:
            self.assertEqual(space["archive_slot"]["next_index"], expected_cursor)
            self.assertEqual(space["archive_slot"]["reserved_waits"], {"0": "/".join(reserved)})
        profile, = space["profiles"]
        self.assertEqual(set(profile["templates"]), {"BNBUSDT"})
        archive = Path(profile["data_snapshot"]["source_ref"])
        self.assertEqual(supply.core.load(archive)["source"], publication)
        self.settle_archive_evaluation()
        self.assertEqual(self.drive(), [supply.COARSE_WAIT] * 20)
        self.assertEqual(supply.core.load(archive.with_name("MARKET_COMPLETED.json"))["space_sha256"], pin["sha256"])

        del fixed["sealed_interval_utc"]
        self.fixture.pin(path, fixed)
        with patch.object(supply, "_archive_payload", wraps=supply._archive_payload) as payload:
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        self.assertEqual([call.args[1] for call in payload.call_args_list], [prior])
        self.settle_archive_evaluation()
        self.assertEqual(self.drive(), [None] * 20)
        self.assertTrue((self.root / "records/qfthin_research.jsonl").read_bytes().startswith(prefix))
        self.assertEqual(len(self.origins()), 3)

    def test_first_new_publication_preserves_recovered_prefix_and_rejects_partial_proof(self):
        import input_versions as inputs
        _, base_plan, base, base_intent = self.stage_native_publication(
            self.archive_source("20260901", "20260919"), "2" * 64, commit=False, reviewed=False)
        base_intent.unlink()
        base_intent.with_name(base_plan["plan_id"] + "-0001.receipt.json").unlink()
        supply.core.observe(self.root, input_version_current=base)
        source, plan, version, intent = self.stage_native_publication(
            self.archive_source("20261001", "20261015"), base)
        supply.core.observe(self.root, native_input_publication_base=None)
        state = self.root / "state/continuation.json"
        before = state.read_bytes()
        receipt = intent.with_name(plan["plan_id"] + "-0001.receipt.json")
        original = receipt.read_bytes()
        receipt.unlink()
        with self.assertRaisesRegex(ValueError, "native_input_publication_originals"):
            inputs.committed_native_inputs(self.root)
        self.assertEqual(state.read_bytes(), before)
        receipt.write_bytes(original)
        self.assertEqual(inputs.committed_native_inputs(self.root), [(source, "20261001-20261015")])
        self.assertEqual(state.read_bytes(), before)
        successor, _, _, _ = self.stage_native_publication(
            self.archive_source("20261021", "20261107"), version)
        self.assertEqual(supply.core.load(state)["native_input_publication_base"], base)
        self.assertEqual(inputs.committed_native_inputs(self.root),
                         [(source, "20261001-20261015"), (successor, "20261021-20261107")])
        # Losing all three files for an interior reviewed publication must
        # not convert that member into a legacy boundary.
        supply.core.observe(self.root, native_input_publication_base=None)
        preimage = self.root / "records/native-input-adoption" / plan["plan_id"] / "continuation.before.json"
        for path in (receipt, intent, preimage):
            path.unlink()
        before = state.read_bytes()
        with self.assertRaisesRegex(ValueError, "native_input_publication_originals"):
            inputs.committed_native_inputs(self.root)
        self.assertEqual(state.read_bytes(), before)
        current = supply.core.load(state)["input_version_current"]
        _, pending, pending_version, _ = self.stage_native_publication(
            self.archive_source("20261111", "20261124"), current, commit=False)
        with self.assertRaisesRegex(ValueError, "native_input_publication_originals"):
            inputs._adopt(self.root, pending, pending_version)
        self.assertEqual(state.read_bytes(), before)
        self.assertFalse((preimage.parent.parent / pending["plan_id"] / preimage.name).exists())

    def test_corrupt_native_publication_intent_does_not_move_archive_pointer(self):
        old, _, _ = self.ended_declaration()
        first = self.archive_source("20261001", "20261015")
        self.archive_policy(old, [first])
        self.drive()
        pending = research.next_registered_evaluation(self.root)
        if pending is not None:
            with patch.object(research, "_offline_evaluate", side_effect=ValueError("fixture_fine_failure")):
                research.run_registered_batch(self.root, [pending["experiment_id"]])
        base = Path(first["path"]).parent.name
        supply.core.observe(self.root, input_version_current=base)
        _, _, version, intent = self.stage_native_publication(
            self.archive_source("20261018", "20261102"), base)
        supply.core.observe(self.root, native_input_publication_base=None)
        before = (self.root / supply.REQUEST).read_bytes()
        self.fixture.pin(intent, dict(version=version, manifest_sha256="0" * 64))
        with patch.object(research, "next_registered_evaluation", return_value={"state": "READY"}) as lookup:
            self.assertIsNone(supply.refill(self.root))
        lookup.assert_called_once_with(self.root)
        with self.assertRaisesRegex(ValueError, "native_input_publication_intent"):
            supply.refill(self.root)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), before)

    def test_unclosed_publication_cannot_reorder_the_archive_prefix(self):
        old, _, _ = self.ended_declaration()
        first = self.archive_source("20261001", "20261015")
        config = self.archive_policy(old, [first])
        base = Path(first["path"]).parent.name
        supply.core.observe(self.root, input_version_current=base)
        _, _, future, _ = self.stage_native_publication(self.archive_source("20990101", "20990114"), base)
        self.stage_native_publication(self.archive_source("20261018", "20261102"), future)
        policy = supply.core.load(config)["generated_archive_supply"]
        with self.assertRaisesRegex(ValueError, "coarse_published_archive_not_closed"):
            supply._published_archive_sources(self.root, policy, {})

    def test_same_window_publication_recovers_only_the_unavailable_archive_slot(self):
        old, _, _ = self.ended_declaration()
        first = self.archive_source("20261001", "20261015")
        config = self.archive_policy(old, [first])
        base = Path(first["path"]).parent.name
        supply.core.observe(self.root, input_version_current=base)
        missing, _, version, _ = self.stage_native_publication(
            self.archive_source("20261018", "20261101", missing_market_file=True), base)

        def settle():
            self.drive()
            pending = research.next_registered_evaluation(self.root)
            if pending is not None:
                with patch.object(research, "_offline_evaluate", side_effect=ValueError("fixture_fine_failure")):
                    research.run_registered_batch(self.root, [pending["experiment_id"]])

        settle()
        self.assertEqual(self.drive(), [None] * 20)
        policy = supply.core.load(config)["generated_archive_supply"]
        original_archive = dict(policy, sources=[first, missing])
        receipt = (self.root / "records/native-generated-archive"
                   / supply.core.digest(original_archive) / "1/UNAVAILABLE.json")
        before = receipt.read_bytes()
        self.assertEqual(json.loads(before)["reason"], "MISSING_PINNED_MARKET_FILES")
        repaired_receipt = receipt.with_name("REPAIRED.json")
        journal = self.root / "records/qfthin_research.jsonl"
        prefix = journal.read_bytes()
        pointer = (self.root / supply.REQUEST).read_bytes()
        old_origins = self.origins()

        _, _, same_complete, _ = self.stage_native_publication(
            self.archive_source("20261001", "20261015", preheat_days=2), version)
        bad, _, same_bad, _ = self.stage_native_publication(
            self.archive_source("20261018", "20261101", missing_mark=True), same_complete)
        fixed, _, same_fixed, _ = self.stage_native_publication(
            self.archive_source("20261018", "20261101"), same_bad)
        later, _, _, _ = self.stage_native_publication(
            self.archive_source("20261104", "20261119"), same_fixed)
        reserved = {"20261108-20261109": (
            datetime(2026, 11, 8, tzinfo=timezone.utc), datetime(2026, 11, 9, tzinfo=timezone.utc))}
        atomic = supply.core.atomic

        def interrupted(path, value):
            if path == self.root / supply.REQUEST:
                raise OSError("repair pointer interrupted")
            return atomic(path, value)

        with patch.object(supply.paths, "research_reserved_windows", return_value=reserved), \
             patch.object(supply, "_archive_payload", wraps=supply._archive_payload) as read, \
             patch.object(supply.core, "atomic", side_effect=interrupted):
            with self.assertRaisesRegex(OSError, "repair pointer interrupted"):
                supply.refill(self.root)
        self.assertEqual([call.args[1] for call in read.call_args_list], [bad, fixed])
        self.assertEqual(receipt.read_bytes(), before)
        self.assertFalse(repaired_receipt.exists())
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), pointer)
        self.assertEqual(journal.read_bytes(), prefix)

        with patch.object(supply.paths, "research_reserved_windows", return_value=reserved):
            with patch.object(supply, "_archive_payload", wraps=supply._archive_payload) as read:
                self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            self.assertEqual([call.args[1] for call in read.call_args_list], [fixed])
            pointer = supply.core.load(self.root / supply.REQUEST)
            repaired = supply._read(self.root, pointer["automatic_space"])
            extended = dict(policy, sources=[first, missing, later])
            self.assertEqual(repaired["archive_slot"], dict(policy_sha256=supply.core.digest(extended),
                index=1, next_index=3, reserved_waits={"2": next(iter(reserved))}, published_inputs=True))
            self.assertFalse(repaired_receipt.exists())
            settle()
            self.assertEqual(len(self.origins()), len(old_origins)+1)
            self.assertEqual(self.drive(), [supply.COARSE_WAIT] * 20)
        mark = repaired_receipt.read_bytes()
        self.assertEqual(json.loads(mark)["space_sha256"], pointer["automatic_space"]["sha256"])

        with patch.object(supply, "_archive_payload", wraps=supply._archive_payload) as read:
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        self.assertEqual([call.args[1] for call in read.call_args_list], [later])
        settle()
        self.assertEqual(self.drive(), [None] * 20)
        self.assertEqual(self.origins()[:len(old_origins)], old_origins)
        self.assertEqual(len(self.origins()), len(old_origins)+2)
        self.assertTrue(journal.read_bytes().startswith(prefix))
        self.assertEqual(receipt.read_bytes(), before)
        self.assertEqual(repaired_receipt.read_bytes(), mark)

    def test_appended_archive_uses_original_unavailable_receipt(self):
        old, _, _ = self.ended_declaration()
        valid = self.archive_source("20261001", "20261015")
        missing = self.archive_source("20261018", "20261102", missing_mark=True)
        later_gap = self.archive_source("20261104", "20261120", gap=True)
        added = self.archive_source("20260901", "20260915")
        policy = supply.core.load(self.archive_policy(old, [valid, missing]))["generated_archive_supply"]
        scope = "a" * 64
        previous = supply._next_archive_space(self.root, policy, {}, scope)
        self.assertIsNone(supply._next_archive_space(self.root, policy, previous, scope))
        old_path = (self.root / "records/native-generated-archive" /
                    supply.core.digest(policy) / "1/UNAVAILABLE.json")
        receipt = old_path.read_bytes()
        changed_receipt = dict(json.loads(receipt), source_sha256=added["sha256"])
        old_path.write_bytes(supply.core.canonical(changed_receipt))
        intermediate = dict(policy, sources=[valid, missing, later_gap])
        with self.assertRaisesRegex(ValueError, "coarse_archive_unavailable_receipt"):
            supply._next_archive_space(self.root, intermediate, previous, scope)
        old_path.write_bytes(receipt)
        # This append produces only a gap receipt, so the SPACE cursor still
        # belongs to the original policy when another source is appended.
        with patch.object(supply, "_archive_payload", wraps=supply._archive_payload) as read:
            self.assertIsNone(supply._next_archive_space(self.root, intermediate, previous, scope))
        self.assertEqual([call.args[1] for call in read.call_args_list], [later_gap])
        intermediate_path = (self.root / "records/native-generated-archive" /
                             supply.core.digest(intermediate) / "2/UNAVAILABLE.json")
        intermediate_receipt = intermediate_path.read_bytes()
        extended = dict(intermediate, sources=[*intermediate["sources"], added])
        with patch.object(supply, "_archive_payload", wraps=supply._archive_payload) as read:
            resumed = supply._next_archive_space(self.root, extended, previous, scope)
        self.assertEqual([call.args[1] for call in read.call_args_list], [added])
        self.assertEqual(resumed["archive_slot"]["index"], 3)
        self.assertEqual(old_path.read_bytes(), receipt)
        self.assertEqual(intermediate_path.read_bytes(), intermediate_receipt)
        self.assertFalse((self.root / "records/native-generated-archive" /
                          supply.core.digest(extended) / "1/UNAVAILABLE.json").exists())

    def test_archive_append_carries_reserved_indices_only_for_same_prefix(self):
        old, _, _ = self.ended_declaration()
        reserved = self.archive_source("20261018", "20261102")
        valid = self.archive_source("20261001", "20261015")
        added = self.archive_source("20261104", "20261120")
        policy = supply.core.load(self.archive_policy(old, [reserved, valid]))["generated_archive_supply"]
        old_slot = {"archive_slot": dict(policy_sha256=supply.core.digest(policy), index=1,
                                        next_index=2, reserved_waits={"0": "original_seal"})}
        extended = dict(policy, sources=[reserved, valid, added])
        _, index, _, waits = supply._archive_slot(extended, old_slot)
        self.assertEqual((index, waits), (2, {"0": "original_seal"}))
        past_prefix = {"archive_slot": dict(old_slot["archive_slot"], next_index=3)}
        with self.assertRaisesRegex(ValueError, "coarse_archive_slot"):
            supply._archive_slot(extended, past_prefix)
        for changed in (dict(extended, sources=[valid, reserved, added]),
                        dict(extended, exit_buffer_days=4)):
            with self.subTest(changed=changed):
                _, index, _, waits = supply._archive_slot(changed, old_slot)
                self.assertEqual((index, waits), (0, {}))

    def test_frozen_archive_policy_derives_two_new_spaces_and_retries_publication(self):
        old, _, prefix = self.ended_declaration()
        path = self.archive_policy(old, [self.archive_source("20261018", "20261102"),
                                         self.archive_source("20261104", "20261120")])
        config = path.read_bytes()
        journal = self.root / "records/qfthin_research.jsonl"
        old_pointer = (self.root / supply.REQUEST).read_bytes()
        atomic = supply.core.atomic

        def interrupted(target, value):
            if target == self.root / supply.REQUEST:
                raise OSError("pointer interrupted")
            return atomic(target, value)

        with patch.object(supply.core, "atomic", side_effect=interrupted):
            with self.assertRaisesRegex(OSError, "pointer interrupted"):
                supply.refill(self.root)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), old_pointer)
        self.assertEqual(journal.read_bytes(), prefix)
        for expected in (2, 3):
            self.drive()
            self.assertEqual(len(self.origins()), expected)
            pending = research.next_registered_evaluation(self.root)
            self.assertEqual(pending["state"], "READY")
            with patch.object(research, "_offline_evaluate", side_effect=ValueError("fixture_fine_failure")):
                outcome = research.run_registered_batch(self.root, [pending["experiment_id"]])
            self.assertEqual(outcome["experiments"][0]["state"], "FAILED")
        self.assertEqual(path.read_bytes(), config)
        self.assertTrue(journal.read_bytes().startswith(prefix))
        origins = self.origins()
        pins = [row["result"]["automatic_space"] for row in origins]
        self.assertEqual(len(pins), 3)
        self.assertEqual(len({pin["sha256"] for pin in pins}), 3)
        members = [trial for row in origins for trial in row["result"]["members"]]
        self.assertEqual(len(members), 6)
        self.assertEqual(len(set(members)), 6)
        for index, pin in enumerate(pins[1:]):
            space = supply._read(self.root, pin)
            self.assertEqual(space["archive_slot"]["index"], index)
            plan = supply._read(self.root, space["profiles"][0]["templates"]["BTCUSDT"])
            data = Path(plan["datadir"]) / "futures/BTC_USDT_USDT-1h-futures.json.gz"
            terminal = json.loads(gzip.decompress(data.read_bytes()))[-1]
            self.assertEqual(terminal[1:], [100, 100, 100, 100, 0])
        final = journal.read_bytes()
        pointer = (self.root / supply.REQUEST).read_bytes()
        with patch.object(research, "next_registered_evaluation", wraps=research.next_registered_evaluation) as lookup:
            self.assertEqual(self.drive(), [None] * 20)
        lookup.assert_not_called()
        self.assertEqual(journal.read_bytes(), final)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), pointer)

        changed = supply.core.load(path)
        changed["generated_archive_supply"]["block_size"] = 1
        self.fixture.pin(path, changed)
        with patch.object(research, "next_registered_evaluation", return_value={"state": "READY"}) as lookup:
            self.assertIsNone(supply.refill(self.root))
        lookup.assert_called_once_with(self.root)
        with self.assertRaisesRegex(ValueError, "coarse_archive_policy"):
            supply.refill(self.root)
        self.assertEqual(journal.read_bytes(), final)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), pointer)

    def test_changed_archive_bytes_cannot_publish_a_new_declaration(self):
        old, _, prefix = self.ended_declaration()
        source = self.archive_source("20261018", "20261102")
        self.archive_policy(old, [source])
        directory = Path(source["path"]).parent
        original = (self.root / supply.REQUEST).read_bytes()
        file = directory / "futures/BTC_USDT_USDT-1h-futures.json"
        file.write_bytes(file.read_bytes().replace(b"104", b"105"))
        with self.assertRaisesRegex(ValueError, "coarse_archive_candle_changed"):
            supply.refill(self.root)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), original)
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), prefix)
        self.assertFalse((self.root / "records/native-generated-archive").exists())

    @patch.dict(os.environ, QF_NODE_SOURCE_MANIFEST_SHA256="a" * 64)
    def test_archive_reuses_only_intact_decided_equivalent_rejections(self):
        pinned_sources = supply.history.pinned_sources

        def check_checkout_sources(*args, **kwargs):
            # This fixture simulates two installed manifests. The source bytes
            # are those of the ARM64 test checkout, with its original pin check.
            with patch.dict(os.environ):
                del os.environ["QF_NODE_SOURCE_MANIFEST_SHA256"]
                return pinned_sources(*args, **kwargs)

        patcher = patch.object(supply.history, "pinned_sources", side_effect=check_checkout_sources)
        patcher.start()
        self.addCleanup(patcher.stop)
        old, _, _ = self.ended_declaration()
        source = self.archive_source("20261018", "20261102")
        self.archive_policy(old, [source])
        finish = self.fixture.complete_automatic_block
        journal = self.root / "records/qfthin_research.jsonl"
        source_file = Path(source["path"])
        manifest = supply._read(self.root, source)
        funding = manifest["download_receipt"]["funding_completion"]["BTC_USDT_USDT-1h-funding_rate.json"]
        with patch.object(supply, "_coarse_result", side_effect=lambda *args, **kw: finish(*args, verdict="REJECT", **kw)):
            self.drive()
            origin = self.origins()[-1]
            original_decision = supply._coarse_latest(self.root, origin)
            base, ready = supply._coarse_plan(self.root, origin)
            prior_ids = set(ready["members"])
            prefix = journal.read_bytes()
            self.assertEqual(len(prior_ids), 2)
            self.assertEqual(original_decision["result"]["state"], "DECIDED")

            manifest["download_receipt"]["transfer_attempt"] = "same evaluation, new envelope"
            copied = self.fixture.pin(source_file, manifest)
            self.archive_policy(old, [copied])
            self.drive()
            reused_origin = self.origins()[-1]
            _, reused = supply._coarse_plan(self.root, reused_origin)
            self.assertEqual(reused["members"], {})
            self.assertEqual({row["prior_trial"] for row in reused["rejected"]}, prior_ids)
            self.assertEqual({row["reason"] for row in reused["rejected"]}, {"EQUIVALENT_EVALUATION_REUSED"})
            self.assertEqual({row["prior_decided_record"] for row in reused["rejected"]},
                             {original_decision["record_id"]})
            self.assertTrue(journal.read_bytes().startswith(prefix))

            self.assertEqual(supply._reuse_coarse_rejections(
                self.root, ready["members"], ready["minimum_trades"] + 1, {}), {})
            # A new installed manifest alone is not a new evaluator. The READY
            # now also binds the batch evaluator, outside the pinned plan.
            manifest["download_receipt"]["transfer_attempt"] = "unrelated release changed"
            self.archive_policy(old, [self.fixture.pin(source_file, manifest)])
            with patch.dict(os.environ, QF_NODE_SOURCE_MANIFEST_SHA256="b" * 64):
                self.drive()
            self.assertEqual(self.origins()[-1]["result"]["members"], [])
            self.assertEqual(origin["result"]["coarse_evaluator_sha256"],
                             supply.core.file_hash(supply.__file__))
            _, cross_release = supply._coarse_plan(self.root, self.origins()[-1])
            self.assertEqual({row["prior_trial"] for row in cross_release["rejected"]}, prior_ids)

            # An actual batch-evaluator byte change remains distinct, even
            # though all the plan's own pinned inputs are still identical.
            original_hash = supply.core.file_hash
            def changed_evaluator(path):
                return "f" * 64 if Path(path) == Path(supply.__file__) else original_hash(path)
            with patch.object(supply.core, "file_hash", side_effect=changed_evaluator):
                self.assertEqual(supply._reuse_coarse_rejections(
                    self.root, ready["members"], ready["minimum_trades"], {}), {})

            # The release allowance never erases economic or strategy inputs.
            # Produce a consistent changed trial for each counterexample, not
            # a broken frozen-context digest that merely fails validation.
            prior_spec = next(iter(ready["members"].values()))
            for change in ("cost", "strategy_source"):
                with self.subTest(change=change):
                    plan = supply._read(self.root, prior_spec["inputs"]["plan"])
                    candidate = supply._read(self.root, plan["generated_candidate"])
                    identity = plan["recipe_identity"]
                    if change == "cost":
                        candidate["frozen_context"]["costs"]["slippage_bps"] += 1
                        identity["fee_per_side"] = .0016
                    else:
                        plan["source_files"]["producer/historical_return_strategy.py"]["sha256"] = "e" * 64
                        evaluation = dict(sources=plan["source_files"], capital=identity["capital"],
                            stake_amount=identity["stake_amount"],
                            public_metadata_sha256=identity["public_metadata_sha256"],
                            raw_funding_manifest=plan["raw_funding_manifest"]["sha256"],
                            fill_assumption="FREQTRADE_NATIVE_BAR_OPEN_WITH_PER_NOTIONAL_COST")
                        candidate["frozen_context"]["evaluator"]["sha256"] = supply.history._generated_digest(evaluation)
                    trial = supply.generator._trial_id(candidate["candidate_id"], candidate["frozen_context"])
                    candidate["trial_id"] = trial
                    plan["generated_candidate"] = self.fixture.pin(self.root / f"{change}-candidate.json", candidate)
                    changed_spec = dict(prior_spec, inputs={"plan": self.fixture.pin(self.root / f"{change}-plan.json", plan)})
                    supply.history._generated_return(plan, trial)
                    with patch.dict(os.environ, QF_NODE_SOURCE_MANIFEST_SHA256="b" * 64):
                        self.assertEqual(supply._reuse_coarse_rejections(
                            self.root, {trial: changed_spec}, ready["minimum_trades"], {}), {})

            # A real changed archived candle remains new work even while the
            # old negative member files are intact and otherwise reusable.
            changed_manifest = json.loads(json.dumps(manifest))
            candle_name = "BTC_USDT_USDT-1h-futures.json"
            candles = json.loads((source_file.parent / "futures" / candle_name).read_bytes())
            candles[30][4] = 105
            changed_candles = supply.core.canonical(candles) + b"\n"
            changed_manifest["identity"]["files"][candle_name] = dict(
                bytes=len(changed_candles), sha256=sha256(changed_candles).hexdigest())
            changed_version = supply.core.digest(changed_manifest["identity"])
            changed_manifest["version"] = changed_version
            changed_directory = self.root / "state/native_input_versions" / changed_version
            for original in source_file.parent.rglob("*"):
                if original.is_file() and original != source_file:
                    target = changed_directory / original.relative_to(source_file.parent)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(original.read_bytes())
            (changed_directory / "futures" / candle_name).write_bytes(changed_candles)
            changed_archive = self.fixture.pin(changed_directory / "MANIFEST.json", changed_manifest)
            self.archive_policy(old, [changed_archive])
            with patch.dict(os.environ, QF_NODE_SOURCE_MANIFEST_SHA256="b" * 64):
                self.drive()
            self.assertEqual(len(self.origins()[-1]["result"]["members"]), 2)

            # Damaged retained evidence must be visible and never reused.
            manifest["download_receipt"]["transfer_attempt"] = "corrupt prior outcome"
            self.archive_policy(old, [self.fixture.pin(source_file, manifest)])
            damaged = base / "members" / (next(iter(ready["members"])) + ".json")
            member_bytes = damaged.read_bytes()
            damaged.write_bytes(b" " + member_bytes[1:])
            with self.assertRaisesRegex(ValueError, "historical_input_changed"):
                self.drive()
            damaged.write_bytes(member_bytes)
            self.drive()
            self.assertEqual(self.origins()[-1]["result"]["members"], [])

            # If the referenced evidence disappeared, allow the same input to run.
            for path in (base / "members").glob("*.json"):
                path.unlink()
            manifest["download_receipt"]["transfer_attempt"] = "missing prior outcome"
            self.archive_policy(old, [self.fixture.pin(source_file, manifest)])
            self.drive()
            self.assertEqual(len(self.origins()[-1]["result"]["members"]), 2)

            # Change just the exact settlement event, keeping the SDK candles untouched.
            page = funding["pages"][0]
            path = source_file.parent / page["path"]
            events = json.loads(path.read_bytes())
            events[0]["fundingRate"] = "0.0002"
            page.update({k: v for k, v in self.fixture.pin(path, events).items() if k != "path"})
            self.archive_policy(old, [self.fixture.pin(source_file, manifest)])
            self.drive()
            self.assertEqual(len(self.origins()[-1]["result"]["members"]), 2)
            self.assertTrue(journal.read_bytes().startswith(prefix))

    @patch.dict(os.environ, QF_NODE_SOURCE_MANIFEST_SHA256="a" * 64)
    def test_legacy_rejection_without_batch_evaluator_proof_stays_release_bound(self):
        pinned_sources = supply.history.pinned_sources
        def checkout_sources(*args, **kwargs):
            with patch.dict(os.environ):
                del os.environ["QF_NODE_SOURCE_MANIFEST_SHA256"]
                return pinned_sources(*args, **kwargs)
        append = research.append_trial
        def legacy_append(root, name, body, **kwargs):
            body = dict(body)
            body.pop("coarse_evaluator_sha256", None)
            return append(root, name, body, **kwargs)
        finish = self.fixture.complete_automatic_block
        with patch.object(supply.history, "pinned_sources", side_effect=checkout_sources), patch.object(
                research, "append_trial", side_effect=legacy_append), patch.object(
                supply, "_coarse_result", side_effect=lambda *args, **kw: finish(*args, verdict="REJECT", **kw)):
            old, _, _ = self.ended_declaration()
            self.archive_policy(old, [self.archive_source("20261018", "20261102")])
            self.drive()
            origin = self.origins()[-1]
            _, ready = supply._coarse_plan(self.root, origin)
            self.assertNotIn("coarse_evaluator_sha256", origin["result"])
            self.assertEqual(len(supply._reuse_coarse_rejections(
                self.root, ready["members"], ready["minimum_trades"], {})), 2)
            with patch.dict(os.environ, QF_NODE_SOURCE_MANIFEST_SHA256="b" * 64):
                self.assertEqual(supply._reuse_coarse_rejections(
                    self.root, ready["members"], ready["minimum_trades"], {}), {})

    def test_archive_gap_cannot_hide_changed_mark_or_funding_bytes(self):
        old, _, prefix = self.ended_declaration()
        source = self.archive_source("20261018", "20261102", gap=True)
        policy = supply.core.load(self.archive_policy(old, [source]))["generated_archive_supply"]
        directory = Path(source["path"]).parent
        for name in ("mark", "funding_rate"):
            with self.subTest(name=name):
                path = directory / f"futures/BTC_USDT_USDT-1h-{name}.json"
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaisesRegex(ValueError, "coarse_archive_candle_changed"):
                    supply._next_archive_space(self.root, policy, {}, "a" * 64)
                path.write_bytes(original)
        self.assertFalse((self.root / "records/native-generated-archive").exists())
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), prefix)

    def test_extended_price_warmup_keeps_the_original_funding_event_boundary(self):
        old, _, _ = self.ended_declaration()
        source = self.archive_source("20261018", "20261102", preheat_days=5)
        config = self.archive_policy(old, [source])
        policy = supply.core.load(config)["generated_archive_supply"]
        original = policy["markets"]["BTCUSDT"]["template"]
        template = supply._read(self.root, original)
        template["warmup_bars"] = 98
        policy["markets"]["BTCUSDT"]["template"] = self.fixture.pin(
            self.root / "long-warmup-template.json", template)

        space = supply._next_archive_space(self.root, policy, {}, "a" * 64)
        profile = space["profiles"][0]
        plan = supply._read(self.root, profile["templates"]["BTCUSDT"])
        directory = Path(plan["datadir"])
        start = datetime(2026, 10, 18, tzinfo=timezone.utc)
        hour = 3_600_000
        start_ms = int(start.timestamp()) * 1000
        candles = json.loads(gzip.decompress(
            (directory / "futures/BTC_USDT_USDT-1h-futures.json.gz").read_bytes()))
        funding = json.loads(gzip.decompress(
            (directory / "futures/BTC_USDT_USDT-1h-funding_rate.json.gz").read_bytes()))

        self.assertEqual(candles[0][0], start_ms - 98 * hour)
        self.assertEqual(funding[0][0], start_ms - 24 * hour)
        self.assertTrue(any(at >= start_ms for at, _ in funding))
        archived = supply._read(self.root, plan["raw_funding_manifest"])
        self.assertEqual(archived, supply._read(self.root, source))
        fee_page, = archived["download_receipt"]["funding_completion"]["BTC_USDT_USDT-1h-funding_rate.json"]["pages"]
        events = supply.core.load(directory / fee_page["path"])
        self.assertEqual(events[0]["fundingTime"], start_ms - 120 * hour)

    def test_frozen_entry_buffer_uses_archive_bars_for_warmup_without_moving_raw_span(self):
        old, _, _ = self.ended_declaration()
        original = self.archive_source("20261018", "20261102")
        file = self.archive_policy(old, [original])
        config = supply.core.load(file)
        policy = config["generated_archive_supply"]
        template = supply._read(self.root, policy["markets"]["BTCUSDT"]["template"])
        template["warmup_bars"] = 74
        policy["markets"]["BTCUSDT"]["template"] = self.fixture.pin(self.root / "buffer-template.json", template)
        for invalid in (-1, True, "3"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "coarse_archive_policy"):
                supply._archive_slot(dict(policy, start_buffer_days=invalid), {})
        with self.assertRaisesRegex(ValueError, "coarse_archive_window"):
            supply._next_archive_space(self.root, dict(policy, start_buffer_days=12), {}, "a" * 64)
        policy["start_buffer_days"] = 4
        self.fixture.pin(file, config)
        self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        pointer = supply.core.load(self.root / supply.REQUEST)
        space = supply._read(self.root, pointer["automatic_space"])
        profile, = space["profiles"]
        plan = supply._read(self.root, profile["templates"]["BTCUSDT"])
        self.assertEqual(plan["recipe_identity"]["timerange"], "20261022-20261030")
        self.assertEqual(profile["split"]["windows"][0]["start"], "2026-10-22T00:00:00Z")
        context = self.root / "records/native-generated-archive" / space["archive_slot"]["policy_sha256"] / "0"
        receipt = supply.core.load(context / "ARCHIVE.json")
        self.assertEqual(receipt["archive_read_span"][0], "2026-10-17T00:00:00Z")
        self.assertEqual(receipt["checked_hourly_coverage"][0], "2026-10-18T22:00:00Z")
        self.assertEqual(supply._read(self.root, plan["raw_funding_manifest"]), supply._read(self.root, original))


    def test_legacy_archive_keeps_inclusive_terminal_funding_event(self):
        old, _, _ = self.ended_declaration()
        src = self.archive_source("20261018", "20261102", legacy_terminal=True)
        policy = supply.core.load(self.archive_policy(old, [src]))["generated_archive_supply"]
        space = supply._next_archive_space(self.root, policy, {}, "a" * 64)
        context = self.root / "records/native-generated-archive" / supply.core.digest(policy) / "0"
        archive = supply.core.load(context / "ARCHIVE.json")
        self.assertEqual(archive["archive_read_span"][1], "2026-11-02T00:00:00.001000Z")
        self.assertEqual(space["archive_slot"]["index"], 0)

    def test_immutable_archive_gap_retains_receipt_and_offers_next_slot(self):
        old, _, prefix = self.ended_declaration()
        bad = self.archive_source("20261018", "20261102", gap=True)
        good = self.archive_source("20261104", "20261120")
        config = self.archive_policy(old, [bad, good])
        policy = supply.core.load(config)["generated_archive_supply"]
        policy_sha = supply.core.digest(policy)
        receipt = self.root / "records/native-generated-archive" / policy_sha / "0/UNAVAILABLE.json"
        with patch.object(supply, "_archive_space", wraps=supply._archive_space) as attempt:
            result = supply._next_archive_space(self.root, policy, {}, "a" * 64)
            self.assertEqual(result["archive_slot"]["index"], 1)
            self.assertEqual(attempt.call_count, 2)
            self.assertEqual(supply.core.load(receipt), dict(policy_sha256=policy_sha, index=0,
                market="BTCUSDT", source_sha256=bad["sha256"], reason="INCOMPLETE_HOURLY_FUTURES_COVERAGE"))
            retain = receipt.read_bytes()
            self.assertEqual(supply._next_archive_space(self.root, policy, {}, "a" * 64), result)
            self.assertEqual(attempt.call_count, 3)
            self.assertEqual(receipt.read_bytes(), retain)
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), prefix)
        self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        pin = supply.core.load(self.root / supply.REQUEST)["automatic_space"]
        self.assertEqual(supply._read(self.root, pin)["archive_slot"]["index"], 1)

    def test_late_known_market_skips_only_the_earlier_window(self):
        old, _, _ = self.ended_declaration()
        path = self.archive_policy(old, [self.archive_source("20261018", "20261102"),
                                         self.archive_source("20261104", "20261120")])
        config = supply.core.load(path)
        policy = config["generated_archive_supply"]
        market = policy["markets"]["BTCUSDT"]
        universe = supply._read(self.root, market["universe"])
        universe["events"][0]["known_at"] = "2026-10-19T00:00:00Z"
        market["universe"] = self.fixture.pin(self.root / "freeze/known-late.json", universe)
        self.fixture.pin(path, config)
        digest = supply.core.digest(policy)
        self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        proof = supply.core.load(self.root / "records/native-generated-archive" / digest / "0/UNAVAILABLE.json")
        self.assertEqual(proof["reason"], "MARKET_UNAVAILABLE_AT_WINDOW_START")
        pin = supply.core.load(self.root / supply.REQUEST)["automatic_space"]
        self.assertEqual(supply._read(self.root, pin)["archive_slot"]["index"], 1)

    def test_archive_preserves_entry_restriction_and_prior_eligible_days(self):
        old, _, _ = self.ended_declaration()
        source = self.archive_source("20261018", "20261102")
        policy = supply.core.load(self.archive_policy(old, [source]))["generated_archive_supply"]
        market = policy["markets"]["BTCUSDT"]
        universe = supply._read(self.root, market["universe"])
        previous = universe["events"][0]
        timestamp = "2026-10-24T08:30:00Z"
        universe["events"].append(dict(previous, eligible=False,
                                       known_at="2026-10-23T00:00:00Z", effective_at=timestamp))
        market["universe"] = self.fixture.pin(self.root / "freeze/pit-entry-restriction.json", universe)
        space = supply._next_archive_space(self.root, policy, {}, "a" * 64)
        profile, = space["profiles"]
        frozen = supply._read(self.root, profile["universe"])
        self.assertEqual(frozen["events"], universe["events"])
        page = supply.generator.generate_page(supply._read(self.root, space["campaign"]), frozen, [], limit=2)
        candidate = page["candidates"][0]
        self.assertEqual(candidate["status"], "PROPOSED")
        self.assertEqual(candidate["membership_intervals"], [
            dict(symbol="BTCUSDT", start="2026-10-18T00:00:00Z", end=timestamp),
        ])
        settings = supply.from_candidate(candidate)
        self.assertEqual(settings["entry_windows_ms"][0][1], supply._screen_milliseconds(timestamp))
        prepared = supply._prepare(self.root, candidate, profile["templates"]["BTCUSDT"],
                                   profile["source_cutoff"], space["campaign"]["sha256"], reserved=None,
                                   scope="a" * 64)
        plan = supply._read(self.root, prepared["inputs"]["plan"])
        native, _ = supply.history._generated_return(plan, candidate["trial_id"])
        self.assertEqual(native["entry_windows_ms"], settings["entry_windows_ms"])
        broken = deepcopy(candidate)
        broken["dependency_membership_intervals"][0]["end"] = "2026-10-25T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "historical_return_entry_membership_identity"):
            supply.from_candidate(broken)

    def test_archive_point_in_time_eligibility_checks_warmup_and_effective_date(self):
        old, _, _ = self.ended_declaration()
        first = self.archive_source("20261018", "20261102")
        second = self.archive_source("20261104", "20261120")
        path = self.archive_policy(old, [first, second])
        config = supply.core.load(path)
        policy = config["generated_archive_supply"]
        market = policy["markets"]["BTCUSDT"]
        universe = supply._read(self.root, market["universe"])
        effective = dict(universe["events"][0], effective_at="2026-10-18T00:00:01Z")
        market["universe"] = self.fixture.pin(self.root / "freeze/pit-effective.json",
                                              dict(universe, events=[effective]))
        result = supply._next_archive_space(self.root, policy, {}, "a" * 64)
        digest = supply.core.digest(policy)
        self.assertEqual(result["archive_slot"]["index"], 1)
        receipt = self.root / "records/native-generated-archive" / digest / "0/UNAVAILABLE.json"
        self.assertEqual(supply.core.load(receipt)["reason"], "MARKET_UNAVAILABLE_AT_WINDOW_START")

        known = dict(universe["events"][0], known_at="2026-10-17T23:59:59Z")
        market["universe"] = self.fixture.pin(self.root / "freeze/pit-known.json",
                                              dict(universe, coverage="incomplete", events=[known]))
        result = supply._next_archive_space(self.root, policy, {}, "a" * 64)
        profile, = result["profiles"]
        page = supply.generator.generate_page(supply._read(self.root, result["campaign"]),
            supply._read(self.root, profile["universe"]), [], limit=2)
        self.assertTrue(page["candidates"])
        self.assertTrue(all(row["status"] == "DATA_PENDING"
                            and "INCOMPLETE_HISTORICAL_UNIVERSE" in row["data_pending_reasons"]
                            for row in page["candidates"]))

    def test_absent_settlement_mark_cannot_force_a_guess_or_block_valid_archive(self):
        old, _, _ = self.ended_declaration()
        bad = self.archive_source("20261018", "20261102", missing_mark=True)
        good = self.archive_source("20261104", "20261120")
        policy = supply.core.load(self.archive_policy(old, [bad, good]))["generated_archive_supply"]
        self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        receipt = self.root / "records/native-generated-archive" / supply.core.digest(policy) / "0/UNAVAILABLE.json"
        self.assertEqual(supply.core.load(receipt)["reason"], "MISSING_OR_INVALID_PINNED_SETTLEMENT_MARK")
        pin = supply.core.load(self.root / supply.REQUEST)["automatic_space"]
        self.assertEqual(supply._read(self.root, pin)["archive_slot"]["index"], 1)

    def test_archive_wait_checks_entire_raw_window_before_reading_candles(self):
        old, _, _ = self.ended_declaration()
        path = self.archive_policy(old, [self.archive_source("20261018", "20261102")])
        config = supply.core.load(path)
        # The archived pages still extend beyond QA's clipped label coverage (Nov 1).
        config["sealed_interval_utc"] = ["2026-11-01T12:00:00Z", "2026-11-03T00:00:00Z"]
        self.fixture.pin(path, config)
        original = (self.root / supply.REQUEST).read_bytes()
        with patch.object(supply, "_archive_payload", side_effect=AssertionError("read crossed holdout")):
            self.assertEqual(supply.refill(self.root), supply.COARSE_WAIT)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), original)
        self.assertFalse((self.root / "records/native-generated-archive").exists())

    def test_reserved_archive_yields_to_legal_slot_then_resumes_without_repeating_it(self):
        old, _, prefix = self.ended_declaration()
        reserved = self.archive_source("20261018", "20261102")
        legal = self.archive_source("20261001", "20261015")
        path = self.archive_policy(old, [reserved, legal])
        config = supply.core.load(path)
        seal = ["2026-11-01T12:00:00Z", "2026-11-03T00:00:00Z"]
        config["sealed_interval_utc"] = seal
        self.fixture.pin(path, config)
        policy_sha = supply.core.digest(config["generated_archive_supply"])
        with patch.object(supply, "_archive_payload", wraps=supply._archive_payload) as payload:
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        self.assertEqual([call.args[1] for call in payload.call_args_list], [legal])
        first_pin = supply.core.load(self.root / supply.REQUEST)["automatic_space"]
        first = supply._read(self.root, first_pin)
        self.assertEqual(first["archive_slot"], dict(policy_sha256=policy_sha, index=1,
            next_index=2, reserved_waits={"0": "/".join(seal)}))
        self.assertFalse((self.root / "records/native-generated-archive" / policy_sha / "0").exists())
        self.drive()
        pending = research.next_registered_evaluation(self.root)
        self.assertEqual(pending["state"], "READY")
        # A ready archive cannot bypass the original fine-evaluation settlement.
        original = (self.root / supply.REQUEST).read_bytes()
        self.assertIsNone(supply.refill(self.root))
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), original)
        with patch.object(research, "_offline_evaluate", side_effect=ValueError("fixture_fine_failure")):
            research.run_registered_batch(self.root, [pending["experiment_id"]])
        self.assertEqual(self.drive(), [supply.COARSE_WAIT] * 20)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), original)
        # The reservation is not a permanent UNAVAILABLE verdict. Releasing it
        # retries the original slot while retaining the completed suffix cursor.
        del config["sealed_interval_utc"]
        self.fixture.pin(path, config)
        self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        resumed_pin = supply.core.load(self.root / supply.REQUEST)["automatic_space"]
        resumed = supply._read(self.root, resumed_pin)
        self.assertEqual(resumed["archive_slot"], dict(policy_sha256=policy_sha, index=0,
            next_index=2, reserved_waits={}))
        self.drive()
        pending = research.next_registered_evaluation(self.root)
        self.assertEqual(pending["state"], "READY")
        with patch.object(research, "_offline_evaluate", side_effect=ValueError("fixture_fine_failure")):
            research.run_registered_batch(self.root, [pending["experiment_id"]])
        self.assertEqual(self.drive(), [None] * 20)
        journal = (self.root / "records/qfthin_research.jsonl").read_bytes()
        self.assertTrue(journal.startswith(prefix))
        origins = self.origins()
        self.assertEqual([row["result"]["automatic_space"] for row in origins], [old, first_pin, resumed_pin])
        members = [member for row in origins for member in row["result"]["members"]]
        self.assertEqual(len(members), 6)
        self.assertEqual(len(set(members)), 6)
        self.assertFalse((self.root / "records/native-generated-archive" / policy_sha / "0/UNAVAILABLE.json").exists())
        self.assertEqual(self.drive(), [None] * 20)
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), journal)

    def test_all_reserved_archives_preserve_wait_without_reading_or_counting_trials(self):
        old, _, prefix = self.ended_declaration()
        path = self.archive_policy(old, [self.archive_source("20261018", "20261102"),
                                         self.archive_source("20261104", "20261120")])
        config = supply.core.load(path)
        config["sealed_interval_utc"] = ["2026-11-01T12:00:00Z", "2026-11-21T00:00:00Z"]
        self.fixture.pin(path, config)
        original = (self.root / supply.REQUEST).read_bytes()
        with patch.object(supply, "_archive_payload", side_effect=AssertionError("read crossed holdout")):
            self.assertEqual(self.drive(3), [supply.COARSE_WAIT] * 3)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), original)
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), prefix)
        self.assertFalse((self.root / "records/native-generated-archive").exists())

    def test_archive_resume_cursor_rejects_invalid_or_unbounded_wait_indices(self):
        value = self.space(starts=("01",), survivors=1)
        for fields in ({"next_index": 1, "reserved_waits": {"0": "window"}},
                       {"next_index": True, "reserved_waits": {}},
                       {"next_index": 2}, {"reserved_waits": {}},
                       {"next_index": 2, "reserved_waits": [0]},
                       *({"next_index": 2, "reserved_waits": {index: "window"}}
                         for index in (0, "-1", "01", "1", "2")),
                       {"next_index": 2, "reserved_waits": {"0": ""}}):
            with self.subTest(fields=fields):
                value["archive_slot"] = dict(policy_sha256="a" * 64, index=1, **fields)
                with self.assertRaisesRegex(ValueError, "coarse_archive_slot"):
                    supply._validate_automatic_space(self.root, value)

    def test_changed_archive_policy_waits_for_the_original_fine_evaluation(self):
        old, _, prefix = self.ended_declaration(allocate_fine=True)
        path = self.archive_policy(old, [self.archive_source("20261018", "20261102")])
        config = supply.core.load(path)
        config["generated_archive_supply"]["block_size"] = 1
        self.fixture.pin(path, config)
        pointer = (self.root / supply.REQUEST).read_bytes()
        self.assertIsNone(supply.refill(self.root))
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), pointer)
        self.assertEqual((self.root / "records/qfthin_research.jsonl").read_bytes(), prefix)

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

    def test_completed_automatic_declaration_enters_configured_pilot_after_original_work(self):
        old_pin, next_space, before = self.ended_declaration()
        next_pin = self.fixture.pin(self.root / "pilot-space.json", next_space)
        arm = supply._automatic_request(self.root, next_pin, 0)
        del arm["automatic_space"], arm["range_index"]
        campaign = supply._read(self.root, arm["campaign"])
        source = self.fixture.pin(self.root / "pilot-pool.json", dict(
            schema="native_pilot_pool/v1", as_of=campaign["source_cutoff"],
            criterion_id="fixture", work_unit="one_page", seed=0, total_scan_budget=1,
            pilot_budget=dict(max_candidates=1, max_scanned=1),
            arms={"BTC": self.fixture.pin(self.root / "pilot-arm.json", arm)}))
        entry = {"allocation_source": source}
        original = (self.root / supply.REQUEST).read_bytes()
        journal = self.root / "records/qfthin_research.jsonl"
        self.continuation_policy(old_pin, entry)
        with patch.object(research, "next_registered_evaluation", return_value={"state": "READY"}):
            self.assertIsNone(supply.refill(self.root))
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), original)
        self.assertEqual(journal.read_bytes(), before)
        self.continuation_policy(old_pin, {"allocation_source": dict(source, sha256="0" * 64)})
        with self.assertRaisesRegex(ValueError, "historical_input_changed"):
            supply.refill(self.root)
        self.assertEqual((self.root / supply.REQUEST).read_bytes(), original)
        self.continuation_policy(old_pin, entry)
        self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
        self.assertEqual(supply.core.load(self.root / supply.REQUEST), entry)
        self.assertEqual(journal.read_bytes(), before)
        self.drive()
        old, new = self.origins()
        self.assertTrue(set(old["result"]["members"]).isdisjoint(new["result"]["members"]))
        self.assertEqual(len(new["result"]["members"]), 1)
        self.assertTrue(journal.read_bytes().startswith(before))

    def test_exhausted_pilot_offers_only_explicit_successor_without_repeating_its_budget(self):
        old_pin, pilot_space, _ = self.ended_declaration()
        pilot_pin = self.fixture.pin(self.root / "pilot-space.json", pilot_space)
        arm = supply._automatic_request(self.root, pilot_pin, 0)
        del arm["automatic_space"], arm["range_index"]
        campaign = supply._read(self.root, arm["campaign"])
        source = self.fixture.pin(self.root / "pilot-pool.json", dict(
            schema="native_pilot_pool/v1", as_of=campaign["source_cutoff"],
            criterion_id="fixture", work_unit="one_page", seed=0, total_scan_budget=1,
            pilot_budget=dict(max_candidates=1, max_scanned=1),
            arms={"BTC": self.fixture.pin(self.root / "pilot-arm.json", arm)}))
        entry = {"allocation_source": source}
        self.continuation_policy(old_pin, entry)
        with patch.object(supply, "_coarse_result", side_effect=lambda *args, **kw:
                self.fixture.complete_automatic_block(*args, verdict="REJECT", **kw)):
            self.drive()
        pointer = self.root / supply.REQUEST
        journal = self.root / "records/qfthin_research.jsonl"
        before, prefix = pointer.read_bytes(), journal.read_bytes()
        progress = supply._read(self.root, json.loads(before)["allocation_progress"])
        self.assertEqual(progress["scanned"], 1)
        self.assertEqual(supply.refill(self.root), supply.COARSE_WAIT)
        self.assertEqual(pointer.read_bytes(), before)

        # An allocation -> declaration -> same allocation cycle cannot advance.
        self.continuation_policy(source, supply._read(self.root, old_pin))
        config_path = self.root / supply.paths.NODE_RESEARCH_PATH
        config = supply.core.load(config_path)
        config["generated_space_continuations"][old_pin["sha256"]] = entry
        self.fixture.pin(config_path, config)
        with self.assertRaisesRegex(ValueError, "coarse_continuation_cycle"):
            supply.refill(self.root)
        self.assertEqual(pointer.read_bytes(), before)
        self.assertEqual(journal.read_bytes(), prefix)

        successor = self.space(starts=("03",), survivors=1)
        pointer.write_bytes(before)
        self.continuation_policy(source, successor)
        with patch.object(research, "next_registered_evaluation", return_value={"state": "READY"}):
            self.assertIsNone(supply.refill(self.root))
        self.assertEqual(pointer.read_bytes(), before)
        self.assertEqual(journal.read_bytes(), prefix)
        with patch.dict(os.environ, QF_NODE_SOURCE_MANIFEST_SHA256="b" * 64):
            self.assertEqual(supply.refill(self.root), supply.SCAN_ADVANCED)
            self.assertEqual(journal.read_bytes(), prefix)
        self.drive()
        new = self.origins()[-1]["result"]
        pin = sha256(supply.core.canonical(successor) + b"\n").hexdigest()
        self.assertEqual(new["automatic_space"]["sha256"], pin)
        previous = {item for row in self.origins()[:-1] for item in row["result"]["members"]}
        self.assertTrue(new["members"])
        self.assertTrue(previous.isdisjoint(new["members"]))
        self.assertTrue(journal.read_bytes().startswith(prefix))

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
