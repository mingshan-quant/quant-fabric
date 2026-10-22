"""Four shared offline contracts: real crypto, fixed public test key/clock only.

No network, production DB, private-key files, strategy imports, or business
receipt assertions. Legacy vectors remain original bytes and are referenced.
"""
import copy
from contextlib import contextmanager
from datetime import timedelta
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from producer.contract_v1 import (ContractError, MANIFEST_KEYS, canonical, identity_hash,
    sha256, sign, strict_json, unsigned, utc, validate_manifest, validate_summary, verify)
from producer import pairing_client_v1 as client
from producer import status_v1 as status
from executor.intake_v1 import Intake
from executor import pairing_v1 as server
from executor import read_projection_v1 as read_server

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    Ed25519PrivateKey = None


def pointer(value, path):
    if path == "":
        return value
    for key in path.lstrip("/").split("/"):
        key = key.replace("~1", "/").replace("~0", "~")
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


def changed(original, case, key, other):
    value = copy.deepcopy(original)
    for name in case.get("remove", []):
        del value[name]
    value.update(case.get("changes", {}))
    for path, replacement in case.get("nested_changes", {}).items():
        parent, leaf = path.rsplit("/", 1)
        pointer(value, parent)[leaf] = replacement
    if case.get("resign") or case.get("sign_with_other_key"):
        value = sign(value, other if case.get("sign_with_other_key") else key)
    return value


def compare_response(test, actual, row):
    test.assertFalse(row["signed"])
    raw = json.dumps(actual, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode()
    test.assertEqual(actual, row["body"])
    test.assertEqual(raw.decode(), row["comparison_json_utf8"])
    test.assertEqual(sha256(raw), row["comparison_json_sha256"])


@unittest.skipIf(Ed25519PrivateKey is None, "cryptography unavailable; signatures UNVERIFIED")
class CrossContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v = json.loads((ROOT / "producer/cross_contract_vectors_v1.json").read_bytes())
        cls.legacy = json.loads((ROOT / cls.v["references"]["legacy"]["path"]).read_bytes())
        cls.key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(cls.legacy["test_key"]["seed_hex"]))
        cls.other = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        cls.pub = cls.legacy["test_key"]["public_key_hex"]
        cls.sample = cls.legacy["signed_manifest"]["manifest"]
        cls.producer = cls.sample["producer_id"]
        cls.fixed_now = utc(cls.v["pairing"]["clock"])

    def setUp(self):
        self.now = self.fixed_now

    @contextmanager
    def fixture(self, *, registered=False, challenge=False):
        with tempfile.TemporaryDirectory() as folder:
            store = Intake(Path(folder).resolve() / "intake")
            pairing = server.Pairing(store, lambda: self.now)
            config = self.v["pairing"]["authority"]
            pairing.authority.write_bytes(canonical(config))
            os.chmod(pairing.authority, 0o600)
            if registered:
                with patch("executor.intake_v1.validate_manifest",
                        side_effect=lambda m: validate_manifest(m, now=self.now)):
                    store.register(self.producer, self.pub, self.sample,
                        trusted_receipt_sha256="a" * 64, receiver="Main")
            if challenge:
                with patch("executor.pairing_v1.secrets.token_hex",
                        side_effect=lambda n: ("1" if n == 16 else "2") * (n * 2)):
                    pairing.receive(canonical(self.v["pairing"]["handoff"]["envelope"]))
            yield store, pairing

    def assert_error(self, expected, action):
        with self.assertRaises(ContractError) as error:
            action()
        self.assertEqual(str(error.exception), expected)

    def archive(self, *, tamper=False):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            for name, raw in self.legacy["package_fixture"]["files_utf8"].items():
                data = raw.encode() + (b" " if tamper and name == "evidence.json" else b"")
                archive.writestr(name, data)
            archive.writestr("manifest.json", canonical(self.sample))
        return output.getvalue()

    def test_reference_bytes_and_all_json_pointers_are_bound(self):
        self.assertEqual(len(self.v["categories"]), 4)
        for ref in self.v["references"].values():
            raw = (ROOT / ref["path"]).read_bytes()
            self.assertEqual(sha256(raw), ref["file_sha256"])
            for path in ref["json_pointers"]:
                pointer(json.loads(raw), path)
        for path in ("producer/pairing_client_v1.py", "producer/cross_contract_vectors_v1.json"):
            self.assertLessEqual((ROOT / path).stat().st_size, 50_000)
        self.assertEqual(self.v["encoding"], client.ENCODING)
        self.assertEqual(self.v["pairing"]["authority"]["public_key"], self.pub)

    def test_all_signed_rows_have_exact_canonical_bytes_hash_and_real_signature(self):
        rows = [self.v["pairing"]["handoff"], self.v["pairing"]["proof"],
            self.v["daily_summary"]["signed"], self.v["read"]["signed"]]
        for row in rows:
            with self.subTest(domain=row["envelope"].get("domain", "summary_v1")):
                raw = canonical(unsigned(row["envelope"]))
                self.assertEqual(raw.decode(), row["unsigned_canonical_utf8"])
                self.assertEqual(raw.hex(), row["unsigned_canonical_hex"])
                self.assertEqual(sha256(raw), row["unsigned_sha256"])
                self.assertEqual(self.key.sign(raw).hex(), row["signature_hex"])
                self.assertEqual(row["envelope"]["signature"], row["signature_hex"])
                verify(row["envelope"], self.pub)

    def test_exported_contracts_match_receiver_and_manifest_has_nine_keys(self):
        self.assertEqual(client.AUDIENCE, server.AUDIENCE)
        self.assertEqual(client.PAIRING_LIMIT, server.LIMIT)
        self.assertEqual(client.HANDOFF_DOMAIN, server.HANDOFF_DOMAIN)
        self.assertEqual(client.PROOF_DOMAIN, server.PROOF_DOMAIN)
        self.assertEqual(client.READ_DOMAIN, read_server.DOMAIN)
        self.assertEqual(client.READ_HEADER, read_server.HEADER)
        self.assertEqual(client.READ_ENVELOPE_KEYS, read_server.ENVELOPE_KEYS)
        self.assertEqual(client.STATUS_PATH, read_server.STATUS_PATH)
        self.assertEqual(client.ARTIFACT_PATH, read_server.ARTIFACT_PATH)
        self.assertEqual(set(self.sample), MANIFEST_KEYS)
        self.assertEqual(len(MANIFEST_KEYS), 9)
        self.assertNotIn("public_key", MANIFEST_KEYS)

    def test_pairing_get_description_and_expanded_vector_hash(self):
        row = self.v["pairing"]["get_contract"]
        compare_response(self, client.pairing_description(), row["description"])
        legacy = (ROOT / self.v["references"]["legacy"]["path"]).read_bytes()
        self.assertEqual(sha256(legacy), row["contract_vectors_sha256"])
        expanded = {**self.v["pairing"]["info_before"]["body"],
            **client.pairing_description(), "contract_vectors": json.loads(legacy),
            "contract_vectors_sha256": sha256(legacy)}
        raw = json.dumps(expanded, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False).encode()
        self.assertEqual(sha256(raw), row["expanded_contract_comparison_sha256"])
        self.assertEqual(len(raw), row["expanded_contract_comparison_bytes"])

    def test_builders_preserve_original_handoff_and_match_fixture_without_file_reads(self):
        p = self.v["pairing"]
        original = p["original_handoff_utf8"].encode()
        self.assertIs(type(json.loads(original)["public_key"]), dict)
        challenge = copy.deepcopy(p["challenge"]["body"]["challenge"])
        before = copy.deepcopy(challenge)
        with patch("builtins.open", side_effect=AssertionError("serializer must not read keys/files")):
            handoff = client.build_handoff(producer_id=self.producer, public_key=self.pub,
                handoff_bytes=original, generated_at=p["clock"], nonce="PUBLIC-handoff-1", private_key=self.key)
            proof = client.build_proof(producer_id=self.producer, public_key=self.pub,
                challenge=challenge, sample_manifest=self.sample, generated_at=p["clock"], private_key=self.key)
            read = client.build_read_envelope(producer_id=self.producer, path=client.STATUS_PATH,
                generated_at=p["clock"], nonce="3" * 32, private_key=self.key)
        self.assertEqual(handoff, p["handoff"]["envelope"])
        self.assertEqual(handoff["handoff_utf8"].encode(), original)
        self.assertEqual(proof, p["proof"]["envelope"])
        self.assertEqual(challenge, before)
        self.assertEqual(read, self.v["read"]["signed"]["envelope"])
        self.assertEqual(client.encode_read_header(read).encode(), canonical(read))

    def test_client_rejects_missing_type_and_key_encoding_without_coercion(self):
        base = self.v["pairing"]["handoff"]["envelope"]
        for value in (None, {}, 32, True, self.pub.upper(), "", "a" * 63, "PUBLIC-base64=="):
            bad = copy.deepcopy(base)
            if value is None:
                del bad["public_key"]
            else:
                bad["public_key"] = value
            with self.subTest(value_type=type(value).__name__):
                self.assert_error("pairing_public_key_format", lambda: client.encode_pairing_request(bad))
        self.assert_error("pairing_handoff_bytes", lambda: client.build_handoff(
            producer_id=self.producer, public_key=self.pub, handoff_bytes=b"\xff", generated_at=self.v["pairing"]["clock"],
            nonce="PUBLIC-handoff-1", private_key=self.key))
        bad = sign({**base, "phase": []}, self.key)
        self.assert_error("pairing_phase", lambda: client.encode_pairing_request(bad))
        bad = {**base, "handoff_utf8": "\ud800"}
        self.assert_error("illegal_unicode", lambda: client.encode_pairing_request(bad))
        self.assert_error("signature_invalid", lambda: client.build_handoff(producer_id=self.producer,
            public_key=self.pub, handoff_bytes=base["handoff_utf8"].encode(), generated_at=base["generated_at"],
            nonce="PUBLIC-other-signer", private_key=self.other))

    def test_pairing_get_challenge_and_handoff_duplicate_exact_bytes(self):
        p = self.v["pairing"]
        with self.fixture() as (_, pairing):
            compare_response(self, pairing.info(), p["info_before"])
            self.assertEqual(set(pairing.info()), client.PAIRING_INFO_KEYS)
            with patch("executor.pairing_v1.secrets.token_hex",
                    side_effect=lambda n: ("1" if n == 16 else "2") * (n * 2)):
                first = pairing.receive(client.encode_pairing_request(p["handoff"]["envelope"]))
            compare_response(self, first, p["challenge"])
            self.assertEqual(set(first["challenge"]), client.CHALLENGE_KEYS)
            self.now += timedelta(seconds=20)
            second = pairing.receive(canonical(p["handoff"]["envelope"]))
            self.assertTrue(second["duplicate"])
            self.assertEqual(first["challenge"], second["challenge"])

    def test_pairing_proof_receipts_local_registration_close_and_replay(self):
        p = self.v["pairing"]
        proof = p["proof"]["envelope"]
        with self.fixture(challenge=True) as (store, pairing):
            compare_response(self, pairing.receive(client.encode_pairing_request(proof)), p["proof_receipt"])
            self.now += timedelta(seconds=601)
            compare_response(self, pairing.receive(canonical(proof)), p["proof_duplicate_receipt"])
            with store.connect() as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM producers").fetchone()[0], 0)
            self.assert_error("pairing_main_local_required", lambda: pairing.register_pending(
                receiver="HTTP", owner_source_sha256=p["authority"]["owner_source_sha256"]))
            self.assert_error("pairing_owner_source_not_confirmed", lambda: pairing.register_pending(
                receiver="Main", owner_source_sha256="0" * 64))
            self.now = self.fixed_now
            with patch("executor.intake_v1.validate_manifest",
                    side_effect=lambda m: validate_manifest(m, now=self.now)):
                actual = pairing.register_pending(receiver="Main", owner_source_sha256=p["authority"]["owner_source_sha256"])
            compare_response(self, actual, p["registration_receipt"])
            self.assertEqual(set(actual), client.REGISTRATION_KEYS)
            self.assertEqual(set(actual["source_receipt"]), client.REGISTRATION_SOURCE_KEYS)
            compare_response(self, pairing.info(), p["info_after"])
            self.assert_error("pairing_closed_or_disabled", lambda: pairing.receive(canonical(proof)))
            restarted = server.Pairing(store, lambda: self.now)
            self.assertEqual(restarted.register_pending(receiver="Main",
                owner_source_sha256=p["authority"]["owner_source_sha256"]), actual)
            self.assertFalse(restarted.info()["pairing_enabled"])

    def test_shared_pairing_rejections_exact_legacy_errors(self):
        p = self.v["pairing"]
        for case in p["negative"]:
            with self.subTest(name=case["name"]), self.fixture(challenge=case["target"] == "proof") as (_, pairing):
                base = p[case["target"]]["envelope"]
                value = changed(base, case, self.key, self.other)
                self.now = self.fixed_now + timedelta(seconds=case.get("clock_offset_seconds", 0))
                self.assert_error(case["expected_error"], lambda: pairing.receive(canonical(value)))
            self.now = self.fixed_now

    def test_bad_proof_signature_does_not_consume_challenge(self):
        proof = self.v["pairing"]["proof"]["envelope"]
        with self.fixture(challenge=True) as (_, pairing):
            self.assert_error("signature_invalid", lambda: pairing.receive(canonical({**proof, "signature": "0" * 128})))
            self.assertEqual(pairing.receive(canonical(proof))["status"], "RECEIVED")

    def test_existing_raw_encoding_negatives_apply_to_new_pairing_envelopes(self):
        with self.fixture() as (_, pairing):
            for raw in self.legacy["reject_json"]:
                with self.subTest(raw=raw), self.assertRaises(ContractError):
                    pairing.receive(raw.encode())
            for case in self.legacy["reject_json_additional"]:
                raw = case["raw_utf8"].encode() if "raw_utf8" in case else bytes.fromhex(case["raw_hex"])
                with self.subTest(name=case["name"]):
                    self.assert_error(case["expected_error"], lambda: pairing.receive(raw))

    def test_referenced_package_receipts_duplicate_once_and_tamper(self):
        expected = self.legacy["package_fixture"]
        with self.fixture(registered=True) as (store, _), patch("executor.intake_v1.validate_manifest",
                side_effect=lambda m: validate_manifest(m, now=self.now)):
            self.assert_error("file_bytes_or_hash", lambda: store.package(self.archive(tamper=True)))
            first = store.package(self.archive())
            second = Intake(store.directory).package(self.archive())
            compare_response(self, first, self.v["package"]["receipt"])
            compare_response(self, second, self.v["package"]["duplicate_receipt"])
            self.assertEqual(first["receipt_id"], expected["expected_receipt_id"])
            self.assertEqual(first["receipt_id"], second["receipt_id"])
            self.assertEqual(first["status"], "VERIFIED")
            self.assertEqual(second["status"], "VERIFIED")
            self.assertFalse(first["duplicate"])
            self.assertTrue(second["duplicate"])
            with store.connect() as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM packages").fetchone()[0], 1)
        with self.fixture() as (store, _), patch("executor.intake_v1.validate_manifest",
                side_effect=lambda m: validate_manifest(m, now=self.now)):
            self.assert_error("producer_not_registered", lambda: store.package(self.archive()))

    def test_daily_summary_v1_exact_receipt_duplicate_and_fresh_conflict(self):
        row = self.v["daily_summary"]
        envelope = row["signed"]["envelope"]
        with self.fixture(registered=True) as (store, _), patch("executor.intake_v1.validate_summary",
                side_effect=lambda m: validate_summary(m, now=self.now)):
            compare_response(self, store.summary(canonical(envelope)), row["receipt"])
            compare_response(self, store.summary(canonical(envelope)), row["duplicate_receipt"])
            fresh = sign({**envelope, "nonce": "PUBLIC-second-same-date"}, self.key)
            self.assert_error(row["expected_fresh_conflict_error"], lambda: store.summary(canonical(fresh)))
            self.now += timedelta(days=1)
            next_day = sign({**envelope, "date": self.now.date().isoformat(),
                "generated_at": self.now.isoformat().replace("+00:00", "Z")}, self.key)
            self.assert_error("summary_replay", lambda: store.summary(canonical(next_day)))

    def test_shared_daily_summary_v1_rejections(self):
        row = self.v["daily_summary"]
        with self.fixture(registered=True) as (store, _), patch("executor.intake_v1.validate_summary",
                side_effect=lambda m: validate_summary(m, now=self.now)):
            for case in row["negative"]:
                with self.subTest(name=case["name"]):
                    value = changed(row["signed"]["envelope"], case, self.key, self.other)
                    self.now = self.fixed_now + timedelta(seconds=case.get("clock_offset_seconds", 0))
                    self.assert_error(case["expected_error"], lambda: store.summary(canonical(value)))

    def test_read_response_is_unsigned_tls_json_and_replays_leave_db_unchanged(self):
        row = self.v["read"]
        with self.fixture(registered=True) as (store, _):
            projection = read_server.ReadProjection(store.db, producer_id=self.producer, clock=lambda: self.now)
            before = sha256(store.db.read_bytes())
            raw = client.encode_read_header(row["signed"]["envelope"]).encode()
            compare_response(self, projection.snapshot(raw), row["response"])
            compare_response(self, projection.snapshot(raw), row["response"])
            self.assertEqual(sha256(store.db.read_bytes()), before)
            for age in row["boundary_ages_seconds"]:
                self.now = self.fixed_now + timedelta(seconds=age)
                projection.authenticate(raw, client.STATUS_PATH)
            self.assertEqual(sha256(store.db.read_bytes()), before)
            with self.assertRaises(ContractError):
                canonical(row["response"]["body"])

    def test_shared_read_rejections_and_unregistered_scope(self):
        row = self.v["read"]
        with self.fixture(registered=True) as (store, _):
            projection = read_server.ReadProjection(store.db, producer_id=self.producer, clock=lambda: self.now)
            before = sha256(store.db.read_bytes())
            for case in row["negative"]:
                with self.subTest(name=case["name"]):
                    value = changed(row["signed"]["envelope"], case, self.key, self.other)
                    raw = canonical(value) + case.get("raw_suffix", "").encode()
                    self.now = self.fixed_now + timedelta(seconds=case.get("clock_offset_seconds", 0))
                    self.assert_error(case["expected_error"], lambda: projection.snapshot(raw))
            self.assertEqual(sha256(store.db.read_bytes()), before)
        self.now = self.fixed_now
        with self.fixture() as (store, _):
            projection = read_server.ReadProjection(store.db, producer_id=self.producer, clock=lambda: self.now)
            self.assert_error(row["expected_unregistered_error"],
                lambda: projection.snapshot(canonical(row["signed"]["envelope"])))

    def test_status_v1_reuses_original_sample_and_counterexamples_without_refresh(self):
        ref = self.v["references"]
        sample = json.loads((ROOT / ref["status_sample"]["path"]).read_bytes())
        self.assertEqual(sample["floor"]["passed"], 0)
        self.assertEqual(sample["floor"]["total"], 5)
        cases = json.loads((ROOT / ref["status_counterexamples"]["path"]).read_bytes())
        for case in cases["cases"]:
            with self.subTest(name=case["name"]):
                original = copy.deepcopy(case["events"])
                value = status.project_status(original, generated_at=cases["generated_at"],
                    pipeline_path=ROOT / "PIPELINE.md", pipeline_commit="b" * 40)
                again = status.project_status(original, generated_at=cases["generated_at"],
                    pipeline_path=ROOT / "PIPELINE.md", pipeline_commit="b" * 40)
                self.assertEqual(value, again)
                self.assertEqual(original, case["events"])
                row = next(x for x in value["stations"] if x["station_id"] == "hub_intake")
                for expected, field in (("expected_color", "color"), ("expected_evidence_at", "last_evidence_at"),
                        ("expected_stale", "is_stale"), ("expected_activity", "activity"),
                        ("expected_research_count", "research_count")):
                    if expected in case:
                        self.assertEqual(row[field], case[expected])
                if "expected_event_count" in case:
                    self.assertEqual(len(row["event_ids"]), case["expected_event_count"])
                self.assertEqual(value["floor"]["passed"], 0)


if __name__ == "__main__":
    unittest.main()
