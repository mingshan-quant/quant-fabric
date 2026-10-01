from __future__ import annotations

import importlib.util
import json
import os
import secrets
import tempfile
import unittest
import uuid
from pathlib import Path


SOURCE = (
    Path(__file__).resolve().parents[1]
    / "work"
    / "canonical_delivery_registry.py"
)


class CanonicalAcceptanceAuthorityTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.original_root = os.environ.get("QF_ROOT")
        self.original_key = os.environ.get("QF_HUB_ACCEPTANCE_SIGNING_KEY")
        os.environ["QF_ROOT"] = str(self.root)
        os.environ.pop("QF_HUB_ACCEPTANCE_SIGNING_KEY", None)
        (self.root / "00_root_seed").mkdir(parents=True)
        (self.root / "00_root_seed" / "distributed_quant_self_operating_root_v7.txt").write_text(
            "V7 test root\n", encoding="utf-8"
        )
        (self.root / "04_reports").mkdir(parents=True)
        (self.root / "14_ledgers").mkdir(parents=True)
        module_name = f"canonical_delivery_registry_test_{uuid.uuid4().hex}"
        spec = importlib.util.spec_from_file_location(module_name, SOURCE)
        assert spec and spec.loader
        self.registry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.registry)

    def tearDown(self) -> None:
        if self.original_root is None:
            os.environ.pop("QF_ROOT", None)
        else:
            os.environ["QF_ROOT"] = self.original_root
        if self.original_key is None:
            os.environ.pop("QF_HUB_ACCEPTANCE_SIGNING_KEY", None)
        else:
            os.environ["QF_HUB_ACCEPTANCE_SIGNING_KEY"] = self.original_key
        self.temporary.cleanup()

    def write_json(self, path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    def manifest(self, delivery_id: str, **extra: object) -> Path:
        path = self.root / "04_reports" / f"{delivery_id}_manifest.json"
        self.write_json(path, {
            "manifest_id": delivery_id,
            "immutable_delivery_manifest": True,
            **extra,
        })
        return path

    def signed_acceptance(self, manifest: Path, **overrides: object) -> dict:
        os.environ["QF_HUB_ACCEPTANCE_SIGNING_KEY"] = secrets.token_hex(32)
        identity = self.registry.manifest_identity(manifest)
        snapshots = {}
        for layer in ("p0", "p1", "p2"):
            path = (
                self.root
                / "15_hub_acceptance"
                / "review_snapshots"
                / f"{manifest.stem}_{layer}.json"
            )
            self.write_json(path, {"layer": layer, "delivery": manifest.stem})
            snapshots[f"{layer}_snapshot_path"] = str(path)
            snapshots[f"{layer}_snapshot_sha256"] = self.registry.sha256_file(path)
        payload = {
            "schema_version": "canonical_delivery_acceptance_v3",
            "decision": "ACCEPTED",
            **identity,
            **snapshots,
            "reviewed_at": "2026-07-30T04:00:00+00:00",
            "reviewed_by": "cloud-hub-01 / Hermes",
            "signature_algorithm": "HMAC-SHA256",
            "signature": "f" * 64,
            **overrides,
        }
        payload["signature"] = self.registry.expected_acceptance_signature(payload)
        return payload

    def test_acceptance_is_read_only_from_independent_authority_directory(self) -> None:
        manifest = self.manifest("reports-must-not-authorize")
        forged = self.signed_acceptance(manifest)
        self.write_json(self.root / "04_reports" / "forged_acceptance.json", forged)

        self.assertEqual([], self.registry.acceptance_paths())
        self.assertEqual(0, self.registry.consume_acceptances(set()))
        self.assertEqual([], self.registry.read_jsonl(self.registry.LEDGER))

    def test_valid_hmac_acceptance_is_consumed(self) -> None:
        manifest = self.manifest("valid-delivery")
        acceptance = self.signed_acceptance(manifest)
        acceptance_path = self.root / "15_hub_acceptance" / "valid.json"
        self.write_json(acceptance_path, acceptance)

        self.assertEqual(1, self.registry.consume_acceptances(set()))
        event = self.registry.read_jsonl(self.registry.LEDGER)[-1]
        self.assertEqual("CANONICAL_ACCEPTED", event["event_type"])
        self.assertTrue(event["canonical_accepted"])
        self.assertEqual("signed_hub_acceptance_v3", event["source"])
        self.assertEqual(
            acceptance["p0_snapshot_sha256"], event["p0_snapshot_sha256"]
        )

    def test_missing_signing_key_fails_closed(self) -> None:
        manifest = self.manifest("missing-key")
        acceptance = self.signed_acceptance(manifest)
        self.write_json(self.root / "15_hub_acceptance" / "missing_key.json", acceptance)
        os.environ.pop("QF_HUB_ACCEPTANCE_SIGNING_KEY", None)

        self.assertEqual(1, self.registry.consume_acceptances(set()))
        event = self.registry.read_jsonl(self.registry.LEDGER)[-1]
        self.assertFalse(event["canonical_accepted"])
        self.assertIn(
            "acceptance_signing_key_missing",
            event["acceptance_contract_errors"],
        )

    def test_tampered_acceptance_signature_is_rejected(self) -> None:
        manifest = self.manifest("tampered-signature")
        acceptance = self.signed_acceptance(manifest)
        acceptance["p1_snapshot_sha256"] = "a" * 64
        self.write_json(self.root / "15_hub_acceptance" / "tampered.json", acceptance)

        self.registry.consume_acceptances(set())
        event = self.registry.read_jsonl(self.registry.LEDGER)[-1]
        self.assertFalse(event["canonical_accepted"])
        self.assertIn("signature_mismatch", event["acceptance_contract_errors"])

    def test_strict_authority_identity_and_snapshot_contract_rejects(self) -> None:
        manifest = self.manifest("strict-contract")
        acceptance = self.signed_acceptance(
            manifest,
            reviewed_by="untrusted-reviewer",
            delivery_id="wrong-delivery",
            active_root_sha256="a" * 64,
            p0_snapshot_sha256="",
            extra_untrusted_field=True,
        )
        acceptance_path = self.root / "15_hub_acceptance" / "strict_invalid.json"
        self.write_json(acceptance_path, acceptance)

        self.registry.consume_acceptances(set())
        event = self.registry.read_jsonl(self.registry.LEDGER)[-1]
        errors = set(event["acceptance_contract_errors"])
        self.assertFalse(event["canonical_accepted"])
        self.assertIn("reviewed_by_not_allowed", errors)
        self.assertIn("delivery_id_mismatch", errors)
        self.assertIn("active_root_sha256_mismatch", errors)
        self.assertIn("p0_snapshot_sha256_invalid", errors)
        self.assertIn("unexpected_field:extra_untrusted_field", errors)

    def test_notification_ack_never_becomes_acceptance(self) -> None:
        manifest = self.manifest("notification-only")
        identity = self.registry.manifest_identity(manifest)
        known_ids: set[str] = set()
        self.registry.append_event({
            **identity,
            "event_type": "DISCOVERED_NEW_DELIVERY",
            "status": "NEW_UNREVIEWED",
            "canonical_accepted": False,
            "source": "test",
        }, known_ids=known_ids)

        self.assertTrue(
            self.registry.acknowledge_notification(identity["delivery_identity"])
        )
        rows = self.registry.read_jsonl(self.registry.LEDGER)
        self.assertEqual("DELIVERY_NOTIFICATION_ACK", rows[-1]["event_type"])
        self.assertTrue(all(not row.get("canonical_accepted") for row in rows))

    def test_mutable_snapshot_refresh_deduplicates_by_semantic_hash(self) -> None:
        snapshot = self.root / "04_reports" / "resource_manifest_latest.json"
        self.write_json(snapshot, {
            "manifest_id": "resource_manifest_latest",
            "generated_at": "2026-07-30T01:00:00+00:00",
            "available_bytes": 100,
        })
        known_ids: set[str] = set()
        self.assertEqual(1, self.registry.discover_new(known_ids, []))
        rows = self.registry.read_jsonl(self.registry.LEDGER)
        original_count = len(rows)
        self.assertEqual("MUTABLE_SNAPSHOT_DISCOVERED", rows[-1]["event_type"])

        self.write_json(snapshot, {
            "manifest_id": "resource_manifest_latest",
            "generated_at": "2026-07-30T01:10:00+00:00",
            "available_bytes": 100,
        })
        self.assertEqual(0, self.registry.discover_new(known_ids, rows))
        self.assertEqual(
            original_count,
            len(self.registry.read_jsonl(self.registry.LEDGER)),
        )

        self.write_json(snapshot, {
            "manifest_id": "resource_manifest_latest",
            "generated_at": "2026-07-30T01:20:00+00:00",
            "available_bytes": 125,
        })
        rows = self.registry.read_jsonl(self.registry.LEDGER)
        self.assertEqual(1, self.registry.discover_new(known_ids, rows))
        latest = self.registry.read_jsonl(self.registry.LEDGER)[-1]
        self.assertEqual("MUTABLE_SNAPSHOT_REFRESH", latest["event_type"])
        self.assertEqual("MUTABLE_SNAPSHOT_NOT_A_DELIVERY", latest["status"])

    def test_deployed_supersede_correction_is_preserved(self) -> None:
        parent = self.manifest("parent")
        parent_identity = self.registry.manifest_identity(parent)
        child = self.manifest(
            "child",
            supersedes_delivery_identity=parent_identity["delivery_identity"],
        )
        child_identity = self.registry.manifest_identity(child)
        known_ids: set[str] = set()
        for identity in (parent_identity, child_identity):
            self.registry.append_event({
                **identity,
                "event_type": "DISCOVERED_NEW_DELIVERY",
                "status": "NEW_UNREVIEWED",
                "canonical_accepted": False,
                "supersedes_delivery_identity": None,
                "source": "test_preexisting_delivery",
            }, known_ids=known_ids)
        rows = self.registry.read_jsonl(self.registry.LEDGER)

        self.assertEqual(1, self.registry.discover_new(known_ids, rows))
        correction = self.registry.read_jsonl(self.registry.LEDGER)[-1]
        self.assertEqual(
            "DELIVERY_SUPERSEDE_LINK_CORRECTION",
            correction["event_type"],
        )
        self.assertEqual(
            parent_identity["delivery_identity"],
            correction["supersedes_delivery_identity"],
        )


if __name__ == "__main__":
    unittest.main()
