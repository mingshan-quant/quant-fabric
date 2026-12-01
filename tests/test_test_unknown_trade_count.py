"""TEST schema exception only; synthetic signatures, no strategy execution."""
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from executor import intake_v1
from executor.freqtrade_consumer import parameter_mode
from producer.contract_v1 import ContractError, canonical, sign
from producer.package_v1 import build


class TestUnknownTradeCount(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.src = self.root / "synthetic-source"
        self.src.mkdir()
        self.key = Ed25519PrivateKey.generate()  # Ephemeral synthetic key only.
        self.pub = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        self.serial = 0
        self.store = intake_v1.Intake(self.root / "intake")
        sample, _ = intake_v1.unpack(self.package("UNKNOWN"))
        self.store.register("SYNTHETIC-unknown-count", self.pub, sample,
                            trusted_receipt_sha256="a" * 64, receiver="Main")

    def package(self, count, *, test=True, decision="TEST", params=None, version="2026.9"):
        self.serial += 1
        now = datetime.now(timezone.utc)
        metadata = {
            "schema_version": 1, "producer_id": "SYNTHETIC-unknown-count",
            "package_version": "test-" + str(self.serial), "test": test,
            "strategy_class": "SyntheticTestStrategy",
            "generated_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "expires_at": (now + timedelta(hours=1)).isoformat(timespec="seconds").replace("+00:00", "Z"),
        }
        config = {"pairs": ["ETH/USDT:USDT"], "timeframe": "1h",
                  "trading_mode": "futures", "margin_mode": "isolated", "leverage_max": 1}
        evidence = {
            "data_interval": "UNKNOWN", "data_sha256": "UNKNOWN",
            "freqtrade_version": version, "fee_basis": "SYNTHETIC",
            "funding_basis": "UNKNOWN", "trade_count": count,
            "profit": "UNKNOWN", "max_drawdown": "UNKNOWN",
            "walk_forward": "UNKNOWN", "double_cost": "UNKNOWN",
            "lookahead": "UNKNOWN", "recursive": "UNKNOWN",
            "decision": decision, "generated_at": metadata["generated_at"],
        }
        files = {
            "strategy.py": b'raise AssertionError("synthetic source must never execute")\n',
            "params.json": json.dumps({} if params is None else params).encode(),
            "config_fragment.json": canonical(config),
            "evidence.json": json.dumps(evidence).encode(),
        }
        for name, raw in files.items():
            (self.src / name).write_bytes(raw)
        return build(self.src, metadata, self.key)

    def assert_rejected(self, count, *, test=True, decision="TEST", reason="evidence_trade_count"):
        result = self.store.package(self.package(count, test=test, decision=decision))
        self.assertEqual((result["status"], result["reason"]), ("REJECTED", reason))

    def test_exact_unknown_signed_test_is_schema_verified_only(self):
        result = self.store.package(self.package("UNKNOWN"))
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["checks"]["qualification"], "UNKNOWN")
        self.assertEqual(result["checks"]["code_isolation"], "NOT_LOADED")
        self.assertIs(result["checks"]["profitability_accepted"], False)
        self.assertFalse(hasattr(self.store, "mark_live"))
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT status FROM events ORDER BY id").fetchall(),
                             [("RECEIVED",), ("VERIFIED",)])

    def test_signed_official11_package_preserves_test_only_intake_and_replay(self):
        raw = self.package("UNKNOWN", version="2026.11")
        accepted = self.store.package(raw)
        repeated = self.store.package(raw)
        self.assertEqual(accepted["status"], "VERIFIED")
        self.assertEqual(accepted["receipt_id"], repeated["receipt_id"])
        self.assertFalse(accepted["checks"]["profitability_accepted"])
        bad = self.store.package(self.package(5, test=False, decision="KEEP", version="2026.11"))
        self.assertEqual((bad["status"], bad["reason"]), ("REJECTED", "freqtrade_2026_11_TEST_only"))

    def test_standalone_receiver_accepts_only_registered_wire_versions(self):
        from executor.account_native_client import HUB_OFFICIAL_ENGINES

        self.assertEqual(set(intake_v1.TEST_EVIDENCE_VERSIONS), set(HUB_OFFICIAL_ENGINES))
        with patch.dict(sys.modules, {"executor.account_native_client": None}):
            for version in ("2026.9", *intake_v1.TEST_EVIDENCE_VERSIONS):
                with self.subTest(version=version):
                    self.assertEqual(self.store.package(self.package(0, version=version))["status"], "VERIFIED")
            for version in ("2099.1", None, []):
                with self.subTest(version=version):
                    result = self.store.package(self.package(0, version=version))
                    self.assertEqual((result["status"], result["reason"]),
                                     ("REJECTED", "freqtrade_version_not_accepted"))

    def test_nonnegative_integers_preserve_existing_test_and_keep_behavior(self):
        for count in (0, 3):
            for test, decision in ((True, "TEST"), (True, "KEEP"), (False, "KEEP")):
                with self.subTest(count=count, test=test, decision=decision):
                    result = self.store.package(self.package(count, test=test, decision=decision))
                    self.assertEqual(result["status"], "VERIFIED")

    def test_unknown_keep_rejected_even_if_manifest_is_test(self):
        for test in (True, False):
            with self.subTest(test=test):
                self.assert_rejected("UNKNOWN", test=test, decision="KEEP")

    def test_test_decision_requires_manifest_true(self):
        self.assert_rejected("UNKNOWN", test=False, reason="test_must_be_true")

    def test_boolean_counts_rejected(self):
        for count in (False, True):
            with self.subTest(count=count):
                self.assert_rejected(count)

    def test_negative_integer_rejected(self):
        self.assert_rejected(-1)

    def test_integral_fractional_and_negative_floats_rejected(self):
        for count in (0.0, 1.0, 0.5, -1.0):
            with self.subTest(count=count):
                self.assert_rejected(count)

    def test_unknown_must_be_exact_case_and_no_annotation(self):
        for count in ("unknown", "UNKNOWN ", " UNKNOWN", "UNKNOWN: no data", "0", ""):
            with self.subTest(count=count):
                self.assert_rejected(count)

    def test_null_and_containers_rejected(self):
        for count in (None, [], {}):
            with self.subTest(count=count):
                self.assert_rejected(count)

    def test_manifest_test_is_not_truthy_coercion(self):
        for value in (1, "true"):
            with self.subTest(value=value):
                raw = self.package("UNKNOWN")
                manifest, files = intake_v1.unpack(raw)
                manifest["test"] = value
                signed = sign(manifest, self.key)
                changed = self.zip_files(signed, files)
                with self.assertRaises(ContractError):
                    self.store.package(changed)
        self.assertEqual(self.snapshot(), ([], []))

    @staticmethod
    def zip_files(manifest, files):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, raw in files.items():
                archive.writestr(name, raw)
            archive.writestr("manifest.json", canonical(manifest))
        return out.getvalue()

    def snapshot(self):
        with self.store.connect() as connection:
            return (connection.execute("SELECT * FROM packages ORDER BY digest").fetchall(),
                    connection.execute("SELECT * FROM events ORDER BY id").fetchall())

    def test_unknown_does_not_bypass_signature(self):
        manifest, files = intake_v1.unpack(self.package("UNKNOWN"))
        manifest["signature"] = "0" * 128
        with self.assertRaises(ContractError):
            self.store.package(self.zip_files(manifest, files))
        self.assertEqual(self.snapshot(), ([], []))

    def test_unknown_does_not_bypass_original_file_bytes(self):
        manifest, files = intake_v1.unpack(self.package("UNKNOWN"))
        files["evidence.json"] += b" "
        with self.assertRaisesRegex(ContractError, "file_bytes_or_hash"):
            self.store.package(self.zip_files(manifest, files))
        self.assertEqual(self.snapshot(), ([], []))

    def old_rejected_unknown(self):
        raw = self.package("UNKNOWN")
        current = intake_v1.validate_contents

        def legacy_validator(manifest, files):
            result = current(manifest, files)
            count = json.loads(files["evidence.json"])["trade_count"]
            # Former schema predicate, to reproduce an existing immutable receipt.
            if type(count) is not int or count < 0:
                raise ContractError("evidence_trade_count")
            return result

        with patch.object(intake_v1, "validate_contents", legacy_validator):
            result = self.store.package(raw)
        self.assertEqual((result["status"], result["reason"]),
                         ("REJECTED", "evidence_trade_count"))
        return raw, result

    def test_previous_rejection_same_identity_is_preserved_after_restart(self):
        raw, original = self.old_rejected_unknown()
        before = self.snapshot()
        restarted = intake_v1.Intake(self.root / "intake")
        with patch.object(intake_v1, "validate_contents", side_effect=AssertionError("must not revalidate")):
            repeated = restarted.package(raw)
        self.assertTrue(repeated["duplicate"])
        self.assertEqual({k: v for k, v in repeated.items() if k != "duplicate"},
                         {k: v for k, v in original.items() if k != "duplicate"})
        self.assertEqual(self.snapshot(), before)

    def test_new_signed_version_has_new_identity_without_rewriting_old_rejection(self):
        _, original = self.old_rejected_unknown()
        before_packages, before_events = self.snapshot()
        result = self.store.package(self.package("UNKNOWN"))
        self.assertEqual(result["status"], "VERIFIED")
        self.assertNotEqual(result["receipt_id"], original["receipt_id"])
        after_packages, after_events = self.snapshot()
        self.assertIn(before_packages[0], after_packages)
        self.assertEqual(after_events[:2], before_events)
        self.assertEqual(len(after_packages), 2)

    def test_flat_diagnostic_params_remain_a_separate_consumer_rejection(self):
        flat = {"leverage": 1, "max_notional_usdt": 50.0, "order_qty_contracts": 0,
                "pair": "ETH/USDT:USDT", "purpose": "SYNTHETIC diagnostic",
                "retry_bound_per_slot": 3, "rounds": 10,
                "slot_utc": ["2026-10-24T00:00:00Z"],
                "strategy_class": "QFDiagPulse", "test_only": True, "timezone": "UTC"}
        result = self.store.package(self.package("UNKNOWN", params=flat))
        self.assertEqual(result["status"], "VERIFIED")
        with self.assertRaisesRegex(ContractError, "params_official_format_required"):
            parameter_mode(json.dumps(flat).encode(), "QFDiagPulse")

    def test_only_explicit_supported_defaults_or_official_shape(self):
        self.assertEqual(parameter_mode(b"{}", "QFDiagPulse"), "DEFAULTS")
        sidecar = {"strategy_name": "QFDiagPulse", "params": {"roi": {"0": 0.02}},
                   "ft_stratparam_v": 1}
        self.assertEqual(parameter_mode(json.dumps(sidecar).encode(), "QFDiagPulse"),
                         "OFFICIAL_SIDECAR")
        sidecar["params"]["slot_utc"] = {}
        with self.assertRaisesRegex(ContractError, "params_space_not_supported"):
            parameter_mode(json.dumps(sidecar).encode(), "QFDiagPulse")
        sidecar["params"].pop("slot_utc")
        sidecar["strategy_name"] = "WrongClass"
        with self.assertRaisesRegex(ContractError, "params_official_format_required"):
            parameter_mode(json.dumps(sidecar).encode(), "QFDiagPulse")


if __name__ == "__main__":
    unittest.main()
