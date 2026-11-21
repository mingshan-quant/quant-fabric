"""Exercise the existing research seal, signed transport, and original Hub receipt."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import io
import json
import sys
import tempfile
import unittest
from contextlib import contextmanager
from email.message import Message
from unittest.mock import patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core/producer"), str(ROOT / "core/runner"), str(ROOT)]

import refresh_hub_status as wire
import supply_core as S
from executor.intake_v1 import Intake
from producer import freqai_research as F, native_daily_summary as daily
from producer.contract_v1 import ContractError, canonical
from producer.summary_v2 import receive_summary_v2, validate_summary_v2


class DailySummarySource(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "state").mkdir()
        self.now = datetime(2026, 11, 20, 22, 0, 30, tzinfo=timezone.utc)
        self.day, self.start, self.end = daily.closed_window(self.now)
        self.input_pins = {}
        for name in ("predictions", "candles"):
            path = self.root / (name + ".json")
            path.write_bytes(b"[]")
            self.input_pins[name] = {"path": str(path), "bytes": 2, "sha256": S.digest(b"[]")}

    def record_decision(self, pair, offset, *, completed=None, stamp=False,
                        action="CONTINUE_NEXT_READY"):
        spec = {"hypothesis": "test case", "data_use": "SEEN_DEVELOPMENT",
                "source_sha256": F.digest(Path(F.__file__).read_bytes()),
                "pair": pair + "/USDT:USDT", "selected": [5],
                "as_of": self.start.isoformat(), "ready_at": self.start.isoformat(),
                "inputs": self.input_pins}
        origin = F.append_trial(self.root, pair, {"kind": F.OFFLINE_BATCH_KIND, "state": "READY",
                                                  "spec": spec})
        binding = {"kind": F.OFFLINE_BATCH_KIND, "registration_record_id": origin["record_id"],
                   "recipe_key": F._offline_spec_key(spec)}
        running = F.append_trial(self.root, pair, dict(binding, state="RUNNING"),
                                 correction_of=origin["record_id"])
        observed = self.end + timedelta(seconds=offset or 0)
        output = {"scope": "NATIVE_RULE_COST_SCENARIO", "result": "REAL_FIXTURE"}
        result = F.append_trial(self.root, pair, dict(binding, state="RESULT", output=output,
            completed_at=(completed or observed).isoformat()), correction_of=running["record_id"])
        fields = dict(binding, state="DECIDED", result_record_id=result["record_id"],
                      decision={"action": action})
        if offset is not None:
            fields["decided_at"] = observed.isoformat()
        stamp_args = {"stamp_decided_at": True} if stamp else {}
        decision = F.append_trial(self.root, pair, fields, correction_of=result["record_id"], **stamp_args)
        return output, result["record_id"], decision["record_id"]

    def test_collects_only_the_known_durable_window_and_preserves_the_journal(self):
        output, result, decision = self.record_decision("ETH", -1)
        self.record_decision("SOL", 0)
        self.record_decision("ARB", None)
        journal = self.root / "records/qfthin_research.jsonl"
        before = journal.read_bytes()
        summary, proof = daily.registered_scope(self.root, self.start, self.end)
        self.assertEqual(self.day, "2026-11-21")
        self.assertEqual((summary["research_count"], summary["keep_count"], summary["reject_count"]), (1, 0, 0))
        self.assertEqual(summary["effective_bytes"], len(S.canonical(output)))
        self.assertEqual(summary["first_blocker"], daily.SCOPE)
        self.assertEqual(proof["untimed_decision_rows"], 1)
        self.assertEqual(proof["result_and_decision_ids"], [["ETH", result, decision]])
        self.assertEqual(proof["journal_sha256"], S.digest(before))
        self.assertEqual(journal.read_bytes(), before)

    def test_only_explicit_registered_decisions_count_as_keep_or_reject(self):
        self.record_decision("ETH", -3, action="KEEP")
        self.record_decision("SOL", -2, action="REJECT")
        self.record_decision("ARB", -1, action="NO_CHANGE")
        summary, _ = daily.registered_scope(self.root, self.start, self.end)
        self.assertEqual((summary["research_count"], summary["keep_count"], summary["reject_count"]),
                         (3, 1, 1))

    def receiver(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        hub = Intake(self.root / "isolated-intake")
        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
        with hub.connect() as conn:
            conn.execute("INSERT INTO producers VALUES(?,?,?)", (daily.ACTOR, public, "test fixture"))

        return hub, key, public

    def test_exact_replay_after_lost_reply_uses_one_signed_transport(self):
        self.record_decision("ETH", -1)
        hub, key, public = self.receiver()
        current, requests = self.now, []
        class Response(io.BytesIO):
            status = 200

        class Opener:
            def open(self, request, *, timeout):
                requests.append(request)
                assert request.full_url.endswith(daily.PATH) and request.method == "POST" and timeout == 5
                if len(requests) <= 2:
                    raise TimeoutError("receiver never reached")
                reply = receive_summary_v2(hub.connect, request.data, public, now=current)
                if len(requests) == 3:
                    raise TimeoutError("receipt lost after commit")
                return Response(canonical(reply))

        def send(path, raw):
            return wire._native_post(path, raw, opener_factory=Opener, timeout=5)

        with self.assertRaises(TimeoutError):
            daily.publish_closed_day(self.root, signer=key, post=send, now=current)
        primary = requests[0].data
        validate_summary_v2(json.loads(primary))
        journal = self.root / "records/qfthin_research.jsonl"
        journal.rename(journal.with_suffix(".prior"))
        waited = daily.publish_closed_day(self.root, signer=object(), post=send,
                                          now=current + timedelta(seconds=59))
        self.assertEqual(waited["state"], "DAILY_SUMMARY_WAIT_RETRY")
        for delay in (60, 180):
            current = self.now + timedelta(seconds=delay)
            with self.assertRaises(TimeoutError):
                daily.publish_closed_day(self.root, signer=object(), post=send, now=current)
        current = self.now + timedelta(seconds=420)
        accepted = daily.publish_closed_day(self.root, signer=object(), post=send, now=current)
        self.assertEqual(accepted["state"], "DAILY_SUMMARY_VERIFIED")
        self.assertEqual([request.data for request in requests], [primary] * 4)
        persisted = daily.publish_closed_day(self.root, signer=object(), post=send, now=current)
        self.assertEqual(persisted, accepted)
        self.assertEqual(len(requests), 4)
        with hub.connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM summary_v2_documents").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM summary_v2_transports").fetchone()[0], 1)

    def test_unreceived_expired_transport_renews_the_same_frozen_report_once(self):
        self.record_decision("ETH", -1)
        hub, key, public = self.receiver()
        current, requests = self.now, []

        def send(path, raw):
            requests.append(raw)
            if len(requests) <= 3:
                raise TimeoutError("receiver never reached")
            try:
                return canonical(receive_summary_v2(hub.connect, raw, public, now=current))
            except ContractError as error:
                raise HTTPError(path, 422, str(error), Message(),
                                io.BytesIO(canonical({"detail": str(error)}))) from error

        for delay in (0, 60, 180):
            current = self.now + timedelta(seconds=delay)
            with self.assertRaises(TimeoutError):
                daily.publish_closed_day(self.root, signer=key, post=send, now=current)
        current = self.now + timedelta(seconds=420)
        expired = daily.publish_closed_day(self.root, signer=object(), post=send, now=current)
        self.assertEqual(expired["state"], "DAILY_SUMMARY_TRANSPORT_EXPIRED")
        self.assertEqual(requests, [requests[0]] * 4)
        current += timedelta(seconds=1)
        accepted = daily.publish_closed_day(self.root, signer=key, post=send, now=current)
        self.assertEqual(accepted["state"], "DAILY_SUMMARY_VERIFIED")
        original, new = map(json.loads, (requests[0], requests[-1]))
        self.assertEqual(canonical(new["report"]), canonical(original["report"]))
        self.assertEqual(new["body_sha256"], original["body_sha256"])
        self.assertNotEqual(new["nonce"], original["nonce"])
        self.assertEqual(daily.publish_closed_day(self.root, signer=object(), post=self.fail, now=current),
                         accepted)
        with hub.connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM summary_v2_documents").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM summary_v2_transports").fetchone()[0], 1)

    def test_other_known_rejection_does_not_authorize_a_new_transport(self):
        from producer import summary_v2 as receiver

        self.record_decision("ETH", -1)
        intake, key, public = self.receiver()
        current, requests = self.now, []

        def send(path, raw):
            requests.append(raw)
            with patch.object(receiver, "MIN_FREE_BYTES", 10**20):
                try:
                    return canonical(receive_summary_v2(intake.connect, raw, public, now=current))
                except ContractError as error:
                    raise HTTPError(path, 422, str(error), Message(),
                                    io.BytesIO(canonical({"detail": str(error)}))) from error

        for delay in (0, 60, 180, 420, 421):
            current = self.now + timedelta(seconds=delay)
            outcome = daily.publish_closed_day(self.root, signer=key if delay == 0 else object(),
                                               post=send, now=current)
            self.assertEqual(outcome["state"], "DAILY_SUMMARY_REJECTED")
        self.assertEqual(requests, [requests[0]] * 3)
        directory = self.root / "outbox/daily_summary_v2"
        self.assertFalse(list(directory.glob("*.replacement.json")))
        state = S.load(directory / (self.day + ".attempt.json"))
        self.assertEqual(state["rejection"]["detail"], "summary_v2_capacity_reached")

    def test_gap_keeps_missed_day_and_unknown_prior_receipt_distinct(self):
        self.record_decision("ETH", -1)
        _, key, _ = self.receiver()

        def unavailable(*args):
            raise TimeoutError("fixture did not receive a reply")

        for days in (0, 2):
            with self.assertRaises(TimeoutError):
                daily.publish_closed_day(self.root, signer=key, post=unavailable,
                                         now=self.now + timedelta(days=days))
        sealed = S.load(self.root / "outbox/daily_summary_v2/2026-11-23.request.json")["scope_proof"]
        self.assertEqual(sealed["unobserved_request_days"], {"from": "2026-11-22", "through": "2026-11-22"})
        self.assertEqual(sealed["previous_receipt_unobserved"], "2026-11-21")

    def test_decision_uses_time_from_inside_the_same_lock_as_freeze(self):
        core = F._core_supply(self.root)
        original_lock = core.lock
        locked = False

        @contextmanager
        def guarded(path, **kwargs):
            nonlocal locked
            with original_lock(path, **kwargs):
                locked = True
                try:
                    yield
                finally:
                    locked = False

        def after_cutoff():
            self.assertTrue(locked)
            return self.end.isoformat()

        with patch.object(core, "lock", side_effect=guarded), patch.object(core, "now", side_effect=after_cutoff):
            self.record_decision("ETH", -1, stamp=True)
        self.assertEqual(daily.registered_scope(self.root, self.start, self.end)[0]["research_count"], 0)
        next_summary, _ = daily.registered_scope(self.root, self.end, self.end + timedelta(days=1))
        self.assertEqual(next_summary["research_count"], 1)

    def test_native_cycle_seals_and_hub_accepts_after_original_feedback_ack(self):
        from tests.test_r55_feedback_native_mini import CAP, D, Hub, Response, entry

        self.now = datetime.now(timezone.utc)
        self.day, self.start, self.end = daily.closed_window(self.now)
        self.record_decision("ETH", -1)
        intake, key, public = self.receiver()

        class Reporter(Hub):
            def open(self, request, timeout=20):
                if request.full_url.endswith(daily.PATH):
                    assert self.ack == 3 and timeout == 5
                    return Response(canonical(receive_summary_v2(intake.connect, request.data, public)))
                return super().open(request, timeout)

        hub = Reporter(key, [entry(1)])
        with patch.object(D, "_capacity", return_value=CAP):
            native = wire.native_cycle(self.root, signer=key, opener_factory=lambda: hub)
        self.assertEqual(native["state"], "SIGNED_CURSOR_SYNCHRONIZED")
        self.assertEqual(native["daily_summary"]["state"], "DAILY_SUMMARY_VERIFIED")
        original = S.load(self.root / "outbox/daily_summary_v2" / (self.day + ".request.json"))
        self.assertEqual(original["envelope"]["report"]["summary"]["research_count"], 1)
        with intake.connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM summary_v2_documents").fetchone()[0], 1)
        self.assertEqual(hub.ack, 3)

    def test_unbound_result_does_not_create_a_report_or_use_the_signer(self):
        self.record_decision("ETH", -2, completed=self.end + timedelta(seconds=3))
        outcome = daily.publish_closed_day(self.root, signer=object(), post=self.fail, now=self.now)
        self.assertEqual(outcome, {"state": "DAILY_SUMMARY_NOT_SENT", "business_date": self.day,
                                   "reason": "ValueError"})
        self.assertFalse((self.root / "outbox/daily_summary_v2").exists())

    def test_missing_evidence_is_not_a_signed_zero(self):
        result = daily.publish_closed_day(self.root, signer=object(), post=self.fail, now=self.now)
        self.assertEqual(result, {"state": "DAILY_SUMMARY_WAIT_JOURNAL"})
        self.assertFalse((self.root / "outbox/daily_summary_v2").exists())


if __name__ == "__main__":
    unittest.main()
