"""Named isolated tests; synthetic keys/samples, no live imports or credentials."""
import copy
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
from pathlib import Path
import sys
import struct
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from producer.contract_v1 import (ContractError, canonical, identity_hash, sha256,
    sign, strict_json, validate_manifest, validate_summary, verify)
from executor.intake_v1 import Intake, unpack, validate_contents
from producer.package_v1 import build

CRYPTO = importlib.util.find_spec("cryptography") is not None


def metadata():
    now = datetime.now(timezone.utc)
    return {"schema_version": 1, "producer_id": "SYNTHETIC-test-only", "package_version": "test-1",
            "test": True, "strategy_class": "SyntheticTestStrategy",
            "generated_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "expires_at": (now + timedelta(hours=1)).isoformat(timespec="seconds").replace("+00:00", "Z")}


def sample_files(directory):
    config = {"pairs": ["BNB/USDT:USDT"], "timeframe": "5m", "trading_mode": "futures",
              "margin_mode": "isolated", "leverage_max": 3}
    evidence = {"data_interval": "SYNTHETIC", "data_sha256": "0" * 64,
                "freqtrade_version": "2026.9", "fee_basis": "SYNTHETIC", "funding_basis": "SYNTHETIC",
                "trade_count": 0, "profit": -0.125, "max_drawdown": 0.125,
                "walk_forward": "UNKNOWN", "double_cost": "UNKNOWN", "lookahead": "UNKNOWN",
                "recursive": "UNKNOWN", "decision": "TEST", "generated_at": metadata()["generated_at"]}
    data = {"strategy.py": b"# Synthetic only; never imported\nclass SyntheticTestStrategy: pass\n",
            "params.json": b"{}", "config_fragment.json": canonical(config),
            "evidence.json": json.dumps(evidence, indent=2).encode()}
    for name, raw in data.items():
        (directory / name).write_bytes(raw)
    return data


class Canonical(unittest.TestCase):
    def test_excessive_integer_is_contract_error(self):
        with self.assertRaises(ContractError): strict_json(b'{"n":'+b'9'*5000+b'}')

    def test_invalid_zip_utf8_is_contract_error(self):
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z: z.writestr('x',b'x')
        raw=bytearray(b.getvalue());central=raw.find(b'PK\x01\x02')
        struct.pack_into('<H',raw,6,struct.unpack_from('<H',raw,6)[0]|0x800)
        struct.pack_into('<H',raw,central+8,struct.unpack_from('<H',raw,central+8)[0]|0x800)
        raw[30]=255;raw[central+46]=255
        with self.assertRaises(ContractError): unpack(bytes(raw))

    def test_nul_physical_zip_filename_is_contract_error(self):
        data={n:b'x'for n in ('strategy.py','params.json','config_fragment.json','evidence.json','manifest.json')}
        data['manifest.json']=b'{}'
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w')as z:
            for name,raw in data.items():
                info=zipfile.ZipInfo(name)
                if name=='strategy.py':
                    info.filename=name+'\x00';info.orig_filename=info.filename
                z.writestr(info,raw)
        with zipfile.ZipFile(io.BytesIO(out.getvalue()))as z:
            self.assertNotEqual(z.infolist()[0].filename,z.infolist()[0].orig_filename)
        with self.assertRaisesRegex(ContractError,'zip_entry_boundary'): unpack(out.getvalue())
    def test_shared_positive_vectors(self):
        vectors = json.loads((ROOT / "producer/contract_vectors_v1.json").read_bytes())
        for row in vectors["positive"]:
            with self.subTest(name=row["name"]):
                self.assertEqual(canonical(row["value"]).decode(), row["canonical"])
                self.assertEqual(sha256(canonical(row["value"])), row["sha256"])

    def test_shared_negative_vectors(self):
        vectors = json.loads((ROOT / "producer/contract_vectors_v1.json").read_bytes())
        for raw in vectors["reject_json"]:
            with self.subTest(raw=raw), self.assertRaises(ContractError):
                strict_json(raw.encode())

    def test_no_unicode_normalization_or_signature_hash(self):
        self.assertNotEqual(canonical({"x": "é"}), canonical({"x": "e\u0301"}))
        self.assertEqual(identity_hash({"a": 1, "signature": "first"}), identity_hash({"signature": "second", "a": 1}))

    def test_expired_future_and_manifest_self_entry_rejected(self):
        m = metadata()
        m["files"] = {n: {"bytes": 1, "sha256": "a" * 64} for n in ("strategy.py", "params.json", "config_fragment.json", "evidence.json")}
        m["signature"] = "0" * 128
        validate_manifest(m)
        m["expires_at"] = "2020-01-01T00:00:00Z"
        with self.assertRaises(ContractError): validate_manifest(m)
        m["files"]["manifest.json"] = {"bytes": 1, "sha256": "a" * 64}
        with self.assertRaises(ContractError): validate_manifest(m)

    def test_zip_traversal_duplicate_symlink_and_size_are_separate(self):
        for name in ("../strategy.py", "folder/strategy.py", "C:/strategy.py", "strategy.py\\bad"):
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w") as z: z.writestr(name, b"x")
            with self.subTest(name=name), self.assertRaises(ContractError): unpack(out.getvalue())
        with self.assertRaises(ContractError): unpack(b"x" * 2_000_001)


    def test_shared_additional_raw_json_encoding_rejects(self):
        vectors = json.loads((ROOT / "producer/contract_vectors_v1.json").read_bytes())
        for row in vectors["reject_json_additional"]:
            with self.subTest(name=row["name"]):
                raw = bytes.fromhex(row["raw_hex"]) if "raw_hex" in row else row["raw_utf8"].encode()
                with self.assertRaises(ContractError) as e:
                    strict_json(raw)
                self.assertEqual(str(e.exception), row["expected_error"])


@unittest.skipUnless(CRYPTO, "existing cryptography unavailable; no installation; signing UNVERIFIED")
class SignedIntake(unittest.TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.src = self.root / "source"; self.src.mkdir()
        self.files = sample_files(self.src)
        self.key = Ed25519PrivateKey.generate()
        self.pub = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.raw = build(self.src, metadata(), self.key)
        self.m, _ = unpack(self.raw)
        self.store = Intake(self.root / "intake")

    def tearDown(self): self.tmp.cleanup()

    def register(self):
        return self.store.register(self.m["producer_id"], self.pub, self.m,
            trusted_receipt_sha256="a" * 64, receiver="Main")

    def test_proof_of_possession_does_not_register_anonymous_key(self):
        with self.assertRaises(ContractError): self.store.package(self.raw)
        with self.assertRaises(ContractError):
            self.store.register(self.m["producer_id"], self.pub, self.m, trusted_receipt_sha256="", receiver="Main")
        self.assertEqual(self.register()["registration_status"], "REGISTERED")

    def test_negative_profit_and_unknown_qualifications_allow_test_only(self):
        self.register(); result = self.store.package(self.raw)
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["checks"]["qualification"], "UNKNOWN")
        self.assertEqual(result["checks"]["code_isolation"], "NOT_LOADED")
        self.assertFalse(result["checks"]["profitability_accepted"])
        self.assertFalse(hasattr(self.store, "mark_live"))

    def test_retention_count_bytes_and_free_space_do_not_poison_identity(self):
        from types import SimpleNamespace
        self.register()
        for field, limit in (("MAX_STORED_PACKAGES", 0), ("MAX_STORED_ARCHIVE_BYTES", len(self.raw)-1)):
            with patch("executor.intake_v1." + field, limit), self.assertRaisesRegex(ContractError, "intake_capacity_reached"):
                self.store.package(self.raw)
        with patch("executor.intake_v1.os.statvfs", return_value=SimpleNamespace(f_bavail=0, f_frsize=4096)):
            with self.assertRaisesRegex(ContractError, "intake_capacity_reached"): self.store.package(self.raw)
        accepted = self.store.package(self.raw)
        with patch("executor.intake_v1.MAX_STORED_PACKAGES", 0):
            duplicate = self.store.package(self.raw)
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(accepted["receipt_id"], duplicate["receipt_id"])
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM packages").fetchone()[0], 1)

    def test_same_package_once_and_restart_preserves_receipt(self):
        self.register(); first = self.store.package(self.raw)
        again = Intake(self.root / "intake").package(self.raw)
        self.assertFalse(first["duplicate"]); self.assertTrue(again["duplicate"])
        self.assertEqual(first["receipt_id"], again["receipt_id"])
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM packages").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT status FROM events ORDER BY id").fetchall(), [("RECEIVED",), ("VERIFIED",)])

    def test_exchange_leverage_and_legal_subsets_keep_historical_receipts(self):
        self.register()
        legacy = self.store.package(self.raw)
        config = json.loads(self.files["config_fragment.json"])
        config.update(leverage_max="EXCHANGE",
                      pairs=[f"ASSET{n}/USDT:USDT" for n in range(40)])
        (self.src / "config_fragment.json").write_bytes(canonical(config))
        meta = metadata(); meta["package_version"] = "exchange-subset"
        raw = build(self.src, meta, self.key)
        first = self.store.package(raw)
        duplicate = Intake(self.root / "intake").package(raw)
        self.assertEqual(first["status"], "VERIFIED")
        self.assertEqual(first["receipt_id"], duplicate["receipt_id"])
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(self.store.package(self.raw)["receipt_id"], legacy["receipt_id"])
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM packages").fetchone()[0], 2)

    def test_wrong_signature_and_altered_evidence_rejected(self):
        self.register()
        with zipfile.ZipFile(io.BytesIO(self.raw)) as z: data = {n: z.read(n) for n in z.namelist()}
        data["evidence.json"] += b" "
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for n, raw in data.items(): z.writestr(n, raw)
        with self.assertRaises(ContractError): self.store.package(out.getvalue())
        m = copy.deepcopy(self.m); m["strategy_class"] = "Tampered"
        from producer.contract_v1 import verify
        with self.assertRaises(ContractError): verify(m, self.pub)

    def test_bad_transport_does_not_poison_signed_manifest(self):
        self.register()
        with zipfile.ZipFile(io.BytesIO(self.raw)) as z: data={n:z.read(n)for n in z.namelist()}
        data['evidence.json']+=b' ';out=io.BytesIO()
        with zipfile.ZipFile(out,'w')as z:
            for n,raw in data.items(): z.writestr(n,raw)
        with self.assertRaises(ContractError): self.store.package(out.getvalue())
        with self.store.connect()as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM packages').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM events').fetchone()[0],0)
        first=self.store.package(self.raw);again=self.store.package(self.raw)
        self.assertEqual(first['status'],'VERIFIED');self.assertFalse(first['duplicate'])
        self.assertTrue(again['duplicate']);self.assertEqual(first['receipt_id'],again['receipt_id'])

    def test_nonfinite_and_excessive_data_numbers_rejected(self):
        self.register()
        for index,number in enumerate((b'1e309',b'NaN',b'9'*5000)):
            with self.subTest(number_kind=index):
                sample_files(self.src);p=self.src/'evidence.json';raw=p.read_bytes()
                self.assertIn(b'"profit": -0.125',raw)
                p.write_bytes(raw.replace(b'"profit": -0.125',b'"profit": '+number))
                meta=metadata();meta['package_version']='bad-number-'+str(index)
                result=self.store.package(build(self.src,meta,self.key))
                self.assertEqual(result['status'],'REJECTED')

    def test_config_secret_and_test_false_rejected_independently(self):
        for which in ("secret_config", "test_false"):
            with self.subTest(which=which):
                sample_files(self.src); meta = metadata(); meta["package_version"] = which
                if which == "secret_config":
                    config = strict_json((self.src / "config_fragment.json").read_bytes())
                    config["api_key"] = "SYNTHETIC-NOT-A-REAL-SECRET"
                    (self.src / "config_fragment.json").write_bytes(canonical(config))
                else: meta["test"] = False
                self.register()
                result = self.store.package(build(self.src, meta, self.key))
                self.assertEqual(result["status"], "REJECTED")

    def test_summary_signed_binding_idempotence_and_replay(self):
        self.register()
        body = {"research_count": 3, "keep_count": 0, "reject_count": 3, "effective_bytes": 10,
                "first_blocker": "SYNTHETIC", "next_step": "SYNTHETIC"}
        m = {"schema_version": 1, "producer_id": self.m["producer_id"],
             "date": self.m["generated_at"][:10], "summary": body, "body_sha256": sha256(canonical(body)),
             "generated_at": self.m["generated_at"], "nonce": "synthetic-nonce"}
        raw = canonical(sign(m, self.key)); self.assertFalse(self.store.summary(raw)["duplicate"])
        self.assertTrue(self.store.summary(raw)["duplicate"])
        m["nonce"] = "different"; m["summary"]["research_count"] = 4; m["body_sha256"] = sha256(canonical(body))
        with self.assertRaises(ContractError): self.store.summary(canonical(sign(m, self.key)))

    def test_no_dryrun_promotion_without_isolation_and_execution(self):
        self.register(); self.store.package(self.raw)
        with self.assertRaises(ContractError): self.store.mark_dryrun(identity_hash(self.m), {"isolation": "UNKNOWN"})



@unittest.skipUnless(CRYPTO, "existing cryptography unavailable; no installation; fixed signatures UNVERIFIED")
class SharedSignedVectors(unittest.TestCase):
    def setUp(self):
        self.v = json.loads((ROOT / "producer/contract_vectors_v1.json").read_bytes())
        self.row = self.v["signed_manifest"]
        self.now = datetime.fromisoformat(self.row["verification_time"].replace("Z", "+00:00"))
        self.pub = self.v["test_key"]["public_key_hex"]

    def assert_contract_result(self, expected, operation):
        if expected == "PASS":
            operation()
        else:
            with self.assertRaises(ContractError) as e:
                operation()
            self.assertEqual(str(e.exception), expected)

    def test_public_test_seed_full_canonical_bytes_and_signature(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(self.v["test_key"]["seed_hex"]))
        self.assertEqual(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex(), self.pub)
        m = self.row["manifest"]
        body = canonical({k:v for k,v in m.items() if k != "signature"})
        self.assertEqual(body.decode(), self.row["unsigned_canonical_utf8"])
        self.assertEqual(body.hex(), self.row["unsigned_canonical_hex"])
        self.assertEqual(sha256(body), self.row["unsigned_sha256"])
        self.assertEqual(key.sign(body).hex(), self.row["signature_hex"])
        self.assertEqual(m["signature"], self.row["signature_hex"])
        validate_manifest(m, now=self.now)
        verify(m, self.pub)

    def test_shared_signature_encoding_tamper_key_and_expiry_counterexamples(self):
        for row in self.v["signed_manifest_negative"]:
            with self.subTest(name=row["name"]):
                m = copy.deepcopy(self.row["manifest"])
                m.update(row["manifest_changes"])
                self.assertEqual(identity_hash(m), row["expected_unsigned_sha256"])
                self.assert_contract_result(row["expected_validate"], lambda: validate_manifest(m, now=self.now))
                self.assert_contract_result(row["expected_verify"], lambda: verify(m, row.get("public_key_hex", self.pub)))

    def test_fixed_package_raw_evidence_and_duplicate_one_receipt(self):
        m = self.row["manifest"]
        files = {k:v.encode() for k,v in self.v["package_fixture"]["files_utf8"].items()}
        self.assertIn(b'"profit": -0.125', files["evidence.json"])
        self.assertEqual(validate_contents(m, files)["qualification"], "UNKNOWN")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for name, raw in files.items():
                z.writestr(name, raw)
            z.writestr("manifest.json", canonical(m))
        with tempfile.TemporaryDirectory() as d:
            store = Intake(Path(d).resolve() / "intake")
            # Only offline fixture clock is frozen; no production clock override.
            with patch("executor.intake_v1.validate_manifest", side_effect=lambda x: validate_manifest(x, now=self.now)):
                store.register(m["producer_id"], self.pub, m,
                               trusted_receipt_sha256="a" * 64, receiver="Main")
                first = store.package(out.getvalue())
                second = Intake(store.directory).package(out.getvalue())
            expected = self.v["package_fixture"]
            self.assertEqual(first["receipt_id"], expected["expected_receipt_id"])
            self.assertEqual(first["receipt_id"], second["receipt_id"])
            self.assertEqual(first["status"], expected["expected_first_status"])
            self.assertEqual(second["status"], expected["expected_duplicate_status"])
            self.assertFalse(first["duplicate"])
            self.assertTrue(second["duplicate"])
            with store.connect() as c:
                self.assertEqual(c.execute("SELECT COUNT(*) FROM packages").fetchone()[0], expected["expected_package_rows"])
                self.assertEqual(c.execute("SELECT status FROM events ORDER BY id").fetchall(), [("RECEIVED",), ("VERIFIED",)])


if __name__ == "__main__": unittest.main()
