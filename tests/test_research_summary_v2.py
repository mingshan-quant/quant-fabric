"""Isolated synthetic tests; no keys, routes, services, network or trading state."""
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]
# Candidate-only runner: point at existing v1 without copying or altering it.
ROOT = Path(os.environ.get("QF_CONTRACT_ROOT", HERE))
sys.path.insert(0, str(ROOT))
from producer.contract_v1 import (ContractError, canonical, sha256, sign,
    strict_json, validate_summary, identity_hash, unsigned, verify)
SPEC = importlib.util.spec_from_file_location("candidate_summary_v2", HERE / "producer/summary_v2.py")
v2 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(v2)
CRYPTO = importlib.util.find_spec("cryptography") is not None
NOW = datetime(2026, 10, 22, 22, 5, tzinfo=timezone.utc)


def message(day="2026-10-23", revision=1, previous="", nonce="synthetic-one"):
    start, end = v2.business_window(day)
    return {"schema_version": 2, "producer_id": "synthetic-local-only",
        "report": {"business_date": day, "window_start": start, "window_end": end,
            "event_at": end, "revision": revision, "previous_report_sha256": previous,
            "summary": {"research_count": 3, "keep_count": 0, "reject_count": 3,
                "effective_bytes": 1234, "first_blocker": "UNKNOWN", "next_step": "WAIT_NEW_CLOSE"}},
        "body_sha256": "", "sent_at": v2.stamp(NOW), "nonce": nonce}


def bind(value):
    value["body_sha256"] = sha256(canonical(value["report"]))
    return value


class Structure(unittest.TestCase):
    def test_jst_seven_window_and_cross_utc_date(self):
        self.assertEqual(v2.business_window("2026-10-23"),
            ("2026-10-21T22:00:00Z", "2026-10-22T22:00:00Z"))
        self.assertEqual(v2.business_window("2027-01-01"),
            ("2026-12-30T22:00:00Z", "2026-12-31T22:00:00Z"))
        for bad in ("2026-1-01", "2026-02-30", "0001-01-01"):
            with self.subTest(value=bad), self.assertRaises(ContractError):
                v2.business_window(bad)

    def test_fixed_subset_and_exact_keys(self):
        for field, bad in (("revision", True), ("revision", 2**53),
                           ("event_at", "2026-10-23T07:00:00+09:00")):
            value = message(); value["report"][field] = bad
            with self.subTest(field=field, bad=bad), self.assertRaises(ContractError):
                value["signature"] = "0" * 128; bind(value); v2.validate_summary_v2(value)
        value = message(); value["signature"] = "0" * 128; bind(value)
        value["report"]["summary"]["extra"] = "forbidden"
        with self.assertRaises(ContractError): v2.validate_summary_v2(value)
        with self.assertRaises(ContractError): strict_json(b'{"a":1,"a":2}')
        with self.assertRaises(ContractError): strict_json(b'{"a":1.5}')

    def test_original_event_cannot_be_refreshed_before_seal_or_after_send(self):
        for event in ("2026-10-22T21:59:59Z", "2026-10-22T22:06:00Z"):
            value = message(); value["report"]["event_at"] = event
            value["signature"] = "0" * 128; bind(value)
            with self.assertRaisesRegex(ContractError, "event_order"):
                v2.validate_summary_v2(value)

    def test_v1_contract_remains_utc_and_300_seconds(self):
        body = message()["report"]["summary"]
        value = {"schema_version": 1, "producer_id": "synthetic-local-only", "date": "2026-10-22",
            "summary": body, "body_sha256": sha256(canonical(body)),
            "generated_at": "2026-10-22T22:00:00Z", "nonce": "old-v1", "signature": "0" * 128}
        validate_summary(value, NOW)
        value["date"] = "2026-10-23"
        with self.assertRaisesRegex(ContractError, "summary_date"): validate_summary(value, NOW)
        value["date"] = "2026-10-22"
        with self.assertRaisesRegex(ContractError, "summary_time_window"):
            validate_summary(value, NOW + timedelta(seconds=1))



def shared_vectors():
    path = Path(os.environ.get("QF_SHARED_VECTOR_FILE", ROOT / "producer/contract_vectors_v1.json"))
    return __import__("json").loads(path.read_text())


class SharedVectorEncoding(unittest.TestCase):
    def test_shared_v2_canonical_bytes_hashes_and_business_windows(self):
        vectors = shared_vectors()
        block = vectors["summary_v2"]
        self.assertEqual(block["test_key_ref"], "test_key")
        for row in block["envelopes"]:
            with self.subTest(name=row["name"]):
                value = row["envelope"]
                v2.validate_summary_v2(value)
                self.assertEqual(canonical(unsigned(value)).decode(), row["unsigned_canonical_utf8"])
                self.assertEqual(identity_hash(value), row["unsigned_sha256"])
                self.assertEqual(value["body_sha256"], sha256(canonical(value["report"])))
                start, end = v2.business_window(value["report"]["business_date"])
                self.assertEqual((value["report"]["window_start"], value["report"]["window_end"]), (start, end))


@unittest.skipUnless(CRYPTO, "cryptography missing: signatures/SQLite tests require original Root environment")
class SignedStore(unittest.TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        self.key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))  # Published test seed only.
        self.pubkey = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "synthetic.sqlite3"
        self.connect = lambda: sqlite3.connect(self.db, timeout=5)
        v2.ensure_summary_v2_tables(self.connect)

    def tearDown(self):
        self.tmp.cleanup()

    def raw(self, value):
        return canonical(sign(bind(copy.deepcopy(value)), self.key))

    def receive(self, value, now=NOW):
        return v2.receive_summary_v2(self.connect, self.raw(value), self.pubkey, now=now)

    def count(self, table):
        with self.connect() as connection:
            return connection.execute("SELECT count(*) FROM " + table).fetchone()[0]

    def test_exact_previously_verified_transport_after_300s_same_receipt(self):
        value = message(); first = self.receive(value)
        later = self.receive(value, NOW + timedelta(days=3))
        self.assertEqual(first["receipt_id"], later["receipt_id"])
        self.assertTrue(later["duplicate"])
        self.assertEqual(self.count("summary_v2_documents"), 1)
        self.assertEqual(self.count("summary_v2_transports"), 1)

    def test_capacity_bounds_fresh_retransport_without_losing_original(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        original = message(); first = self.receive(original)
        fresh = copy.deepcopy(original);fresh['nonce'] = 'capacity-test-fresh'
        for field, value in [('MAX_TRANSPORTS',1),('MAX_DOCUMENTS',1),('MAX_SUMMARY_BYTES',1)]:
            with patch.object(v2,field,value), self.assertRaisesRegex(ContractError,'capacity_reached'):
                self.receive(fresh)
        with patch.object(v2.os,'statvfs',return_value=SimpleNamespace(f_bavail=0,f_frsize=4096)):
            with self.assertRaisesRegex(ContractError,'capacity_reached'):self.receive(fresh)
        with patch.object(v2,'MAX_TRANSPORTS',1):
            self.assertEqual(self.receive(original)['receipt_id'],first['receipt_id'])
        self.assertEqual(self.count('summary_v2_documents'),1)
        self.assertEqual(self.count('summary_v2_transports'),1)

    def test_unknown_old_transport_still_rejected(self):
        with self.assertRaisesRegex(ContractError, "transport_time_window"):
            self.receive(message(), NOW + timedelta(seconds=301))
        self.assertEqual(self.count("summary_v2_documents"), 0)

    def test_known_body_does_not_authorize_unknown_stale_transport(self):
        value = message(); self.receive(value)
        value["nonce"] = "unseen-old-transport"
        with self.assertRaisesRegex(ContractError, "transport_time_window"):
            self.receive(value, NOW + timedelta(seconds=301))
        self.assertEqual(self.count("summary_v2_transports"), 1)

    def test_late_delivery_new_transport_preserves_original_event_and_window(self):
        value = message(); original = copy.deepcopy(value["report"])
        value["sent_at"] = v2.stamp(NOW + timedelta(days=3))
        result = self.receive(value, NOW + timedelta(days=3))
        self.assertFalse(result["duplicate"])
        with self.connect() as connection:
            stored = strict_json(connection.execute("SELECT report FROM summary_v2_documents").fetchone()[0])
        self.assertEqual(stored, original)

    def test_fresh_retransport_same_revision_same_receipt(self):
        value = message(); first = self.receive(value)
        value["nonce"] = "fresh-next-transport"; value["sent_at"] = v2.stamp(NOW + timedelta(days=1))
        other = self.receive(value, NOW + timedelta(days=1))
        self.assertEqual(first["receipt_id"], other["receipt_id"])
        self.assertTrue(other["duplicate"])
        self.assertEqual(self.count("summary_v2_documents"), 1)
        self.assertEqual(self.count("summary_v2_transports"), 2)

    def test_same_revision_different_body_rejected_without_overwrite(self):
        value = message(); first = self.receive(value)
        value["nonce"] = "fork-attempt"; value["report"]["summary"]["effective_bytes"] = 9999
        with self.assertRaisesRegex(ContractError, "revision_conflict"): self.receive(value)
        self.assertEqual(self.count("summary_v2_documents"), 1)
        with self.connect() as connection:
            self.assertEqual(connection.execute("SELECT receipt FROM summary_v2_heads").fetchone()[0], first["receipt_id"])

    def test_correction_advances_head_and_retains_original(self):
        first_value = message(); first = self.receive(first_value)
        correction = message(revision=2, previous=first["body_sha256"], nonce="correction-two")
        correction["report"]["event_at"] = "2026-10-22T22:04:00Z"
        correction["report"]["summary"]["effective_bytes"] = 2345
        second = self.receive(correction)
        self.assertNotEqual(first["receipt_id"], second["receipt_id"])
        self.assertEqual(self.count("summary_v2_documents"), 2)
        with self.connect() as connection:
            self.assertEqual(connection.execute("SELECT revision FROM summary_v2_heads").fetchone()[0], 2)
        self.assertTrue(self.receive(first_value, NOW + timedelta(days=2))["duplicate"])
        with self.connect() as connection:
            self.assertEqual(connection.execute("SELECT revision FROM summary_v2_heads").fetchone()[0], 2)

    def test_out_of_order_missing_previous_does_not_reserve_revision(self):
        first_value = bind(message())
        second_value = message(revision=2, previous=first_value["body_sha256"], nonce="second-first")
        with self.assertRaisesRegex(ContractError, "missing_or_conflicting_previous"): self.receive(second_value)
        self.assertEqual(self.count("summary_v2_documents"), 0)
        self.receive(first_value); self.receive(second_value)
        self.assertEqual(self.count("summary_v2_documents"), 2)

    def test_wrong_previous_and_nonce_cross_window_replay_rejected(self):
        self.receive(message())
        with self.assertRaisesRegex(ContractError, "missing_or_conflicting_previous"):
            self.receive(message(revision=2, previous="a" * 64, nonce="bad-previous"))
        tomorrow = message(day="2026-10-24")
        tomorrow["sent_at"] = v2.stamp(NOW + timedelta(days=1))
        with self.assertRaisesRegex(ContractError, "nonce_replay"):
            self.receive(tomorrow, NOW + timedelta(days=1))

    def test_two_business_windows_are_independent(self):
        first = self.receive(message())
        tomorrow = message(day="2026-10-24", nonce="next-window")
        tomorrow["sent_at"] = v2.stamp(NOW + timedelta(days=1))
        second = self.receive(tomorrow, NOW + timedelta(days=1))
        self.assertNotEqual(first["receipt_id"], second["receipt_id"])
        self.assertEqual(self.count("summary_v2_heads"), 2)

    def test_tamper_and_wrong_key_rejected_even_for_known_transport(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        raw = self.raw(message()); self.receive(message())
        changed = strict_json(raw); changed["report"]["summary"]["effective_bytes"] += 1
        bind(changed)
        with self.assertRaisesRegex(ContractError, "signature_invalid"):
            v2.receive_summary_v2(self.connect, canonical(changed), self.pubkey, now=NOW + timedelta(days=1))
        other = Ed25519PrivateKey.from_private_bytes(bytes(reversed(range(32))))
        pub = other.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        with self.assertRaisesRegex(ContractError, "signature_invalid"):
            v2.receive_summary_v2(self.connect, raw, pub, now=NOW)

    def test_mid_transaction_fault_rolls_back_document_and_head(self):
        with self.connect() as connection:
            connection.executescript("CREATE TRIGGER synthetic_fail BEFORE INSERT ON summary_v2_transports "
                "BEGIN SELECT RAISE(ABORT,'synthetic transaction interruption'); END;")
        with self.assertRaises(sqlite3.IntegrityError): self.receive(message())
        for table in ("summary_v2_documents", "summary_v2_transports", "summary_v2_heads"):
            self.assertEqual(self.count(table), 0)
        with self.connect() as connection: connection.execute("DROP TRIGGER synthetic_fail")
        self.assertFalse(self.receive(message())["duplicate"])


    def test_shared_v2_rfc8032_signature_bytes_and_tamper(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        vectors = shared_vectors()
        public_key = vectors["test_key"]["public_key_hex"]
        key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(vectors["test_key"]["seed_hex"]))
        for row in vectors["summary_v2"]["envelopes"]:
            with self.subTest(name=row["name"]):
                value = row["envelope"]
                if row["expected_verify"] == "PASS":
                    self.assertEqual(sign(value, key)["signature"], value["signature"])
                    verify(value, public_key)
                else:
                    with self.assertRaisesRegex(ContractError, "^" + row["expected_verify"] + "$"):
                        verify(value, public_key)

    def test_shared_v2_sqlite_late_duplicate_revision_and_cross_day_flows(self):
        vectors = shared_vectors()
        public_key = vectors["test_key"]["public_key_hex"]
        by_name = {row["name"]: row for row in vectors["summary_v2"]["envelopes"]}
        for index, flow in enumerate(vectors["summary_v2"]["flows"]):
            with self.subTest(flow=flow["name"]):
                path = Path(self.tmp.name) / ("fixed-flow-" + str(index) + ".sqlite3")
                connect = lambda: sqlite3.connect(path, timeout=5)
                v2.ensure_summary_v2_tables(connect)
                for step in flow["steps"]:
                    row = by_name[step["vector"]]
                    now = datetime.fromisoformat(step["verification_time"].replace("Z", "+00:00"))
                    if "expected_error" in step:
                        with self.assertRaisesRegex(ContractError, "^" + step["expected_error"] + "$"):
                            v2.receive_summary_v2(connect, canonical(row["envelope"]), public_key, now=now)
                    else:
                        receipt = v2.receive_summary_v2(connect, canonical(row["envelope"]), public_key, now=now)
                        self.assertEqual(receipt["receipt_id"], row["expected_receipt_id"])
                        self.assertEqual(receipt["status"], step["expected_status"])
                        self.assertEqual(receipt["duplicate"], step["expected_duplicate"])
                with connect() as connection:
                    for key, table in (("documents", "summary_v2_documents"), ("transports", "summary_v2_transports"), ("heads", "summary_v2_heads")):
                        self.assertEqual(connection.execute("SELECT count(*) FROM " + table).fetchone()[0], flow[key])
                    if "head_revision" in flow:
                        self.assertEqual({x[0] for x in connection.execute("SELECT revision FROM summary_v2_heads")}, {flow["head_revision"]})


if __name__ == "__main__":
    unittest.main()
