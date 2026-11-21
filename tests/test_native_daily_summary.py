"""Exercise the existing research seal, signed transport, and original Hub receipt."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import io
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core/producer"), str(ROOT / "core/runner"), str(ROOT)]

import refresh_hub_status as wire
import supply_core as S
from executor.intake_v1 import Intake
from producer import freqai_research as F, native_daily_summary as daily
from producer.contract_v1 import canonical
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

    def record_decision(self, pair, offset, *, completed=None):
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
                      decision={"action": "CONTINUE_NEXT_READY"})
        if offset is not None:
            fields["decided_at"] = observed.isoformat()
        decision = F.append_trial(self.root, pair, fields, correction_of=result["record_id"])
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

    def test_exact_replay_after_lost_reply_uses_one_signed_transport(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        self.record_decision("ETH", -1)
        hub = Intake(self.root / "isolated-intake")
        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
        with hub.connect() as conn:
            conn.execute("INSERT INTO producers VALUES(?,?,?)", (daily.ACTOR, public, "test fixture"))

        current, requests = self.now, []
        class Response(io.BytesIO):
            status = 200

        class Opener:
            def open(self, request, *, timeout):
                requests.append(request)
                assert request.full_url.endswith(daily.PATH) and request.method == "POST" and timeout == 5
                reply = receive_summary_v2(hub.connect, request.data, public, now=current)
                if len(requests) == 1:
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
        current += timedelta(seconds=61)
        accepted = daily.publish_closed_day(self.root, signer=object(), post=send, now=current)
        self.assertEqual(accepted["state"], "DAILY_SUMMARY_VERIFIED")
        self.assertEqual(requests[1].data, primary)
        persisted = daily.publish_closed_day(self.root, signer=object(), post=send, now=current)
        self.assertEqual(persisted, accepted)
        self.assertEqual(len(requests), 2)
        with hub.connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM summary_v2_documents").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM summary_v2_transports").fetchone()[0], 1)

    def test_unbound_result_does_not_create_a_report_or_use_the_signer(self):
        self.record_decision("ETH", -2, completed=self.end + timedelta(seconds=3))
        with self.assertRaisesRegex(ValueError, "daily_summary_decision_source"):
            daily.publish_closed_day(self.root, signer=object(), post=self.fail, now=self.now)
        self.assertFalse((self.root / "outbox/daily_summary_v2").exists())

    def test_missing_evidence_is_not_a_signed_zero(self):
        result = daily.publish_closed_day(self.root, signer=object(), post=self.fail, now=self.now)
        self.assertEqual(result, {"state": "DAILY_SUMMARY_WAIT_JOURNAL"})
        self.assertFalse((self.root / "outbox/daily_summary_v2").exists())


if __name__ == "__main__":
    unittest.main()
