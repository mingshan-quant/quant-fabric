from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import canonical_delivery_registry as registry


V7_ROOT = "a" * 64
V8_ROOT = "b" * 64


class RootBindingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        registry.ROOT = root
        registry.REPORTS = root / "04_reports"
        registry.HUB_ACCEPTANCE_DIR = root / "15_hub_acceptance"
        registry.LEDGERS = root / "14_ledgers"
        registry.LEDGER = registry.LEDGERS / "canonical_delivery_registry.jsonl"
        registry.STATE = registry.LEDGERS / "canonical_delivery_registry_state.json"
        registry.REPORT = registry.REPORTS / "canonical_delivery_registry_latest.json"
        registry.LOCK = registry.LEDGERS / ".canonical_delivery_registry.lock"
        registry.root_sha256 = lambda: V8_ROOT
        registry.REPORTS.mkdir(parents=True)
        registry.LEDGERS.mkdir(parents=True)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    @staticmethod
    def identity(delivery_id: str, manifest_sha: str, root_sha: str) -> str:
        return registry.stable_hash(
            {
                "manifest_id": delivery_id,
                "manifest_sha256": manifest_sha,
                "active_root_sha256": root_sha,
            }
        )

    def manifest(self, name: str, payload: dict[str, object]) -> tuple[Path, str]:
        path = registry.REPORTS / f"{name}_manifest.json"
        path.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")
        return path, hashlib.sha256(path.read_bytes()).hexdigest()

    def row(
        self,
        path: Path,
        delivery_id: str,
        manifest_sha: str,
        root_sha: str,
        *,
        accepted: bool,
        status: str,
    ) -> dict[str, object]:
        return {
            "schema_version": registry.SCHEMA_VERSION,
            "event_type": "CANONICAL_ACCEPTED" if accepted else "DISCOVERED_NEW_DELIVERY",
            "delivery_id": delivery_id,
            "manifest_path": str(path.resolve()),
            "manifest_sha256": manifest_sha,
            "active_root_sha256": root_sha,
            "delivery_identity": self.identity(delivery_id, manifest_sha, root_sha),
            "canonical_accepted": accepted,
            "status": status,
            "suppress_duplicate": accepted,
            "canonical_revalidation_required": not accepted,
        }

    def test_root_change_does_not_resurrect_historical_manifests(self) -> None:
        accepted_path, accepted_sha = self.manifest("accepted", {"manifest_id": "accepted"})
        new_path, new_sha = self.manifest("new", {"manifest_id": "new"})
        declared_path, declared_sha = self.manifest(
            "declared-history",
            {"manifest_id": "declared-history", "active_root_sha256": "c" * 64},
        )
        rows = [
            self.row(
                accepted_path,
                "accepted",
                accepted_sha,
                V7_ROOT,
                accepted=True,
                status="CANONICAL_ACCEPTED",
            ),
            self.row(
                new_path,
                "new",
                new_sha,
                V7_ROOT,
                accepted=False,
                status="NEW_UNREVIEWED",
            ),
            self.row(
                declared_path,
                "declared-history",
                declared_sha,
                V7_ROOT,
                accepted=False,
                status="BASELINE_EXISTING_UNREVIEWED",
            ),
            self.row(
                accepted_path,
                "accepted",
                accepted_sha,
                V8_ROOT,
                accepted=False,
                status="NEW_UNREVIEWED",
            ),
            self.row(
                new_path,
                "new",
                new_sha,
                V8_ROOT,
                accepted=False,
                status="NEW_UNREVIEWED",
            ),
            self.row(
                declared_path,
                "declared-history",
                declared_sha,
                V8_ROOT,
                accepted=False,
                status="NEW_UNREVIEWED",
            ),
            self.row(
                declared_path,
                "declared-history",
                declared_sha,
                "c" * 64,
                accepted=False,
                status="NEW_UNREVIEWED",
            ),
        ]
        rows[-1]["event_type"] = "DELIVERY_MANIFEST_MUTATION"
        for index, row in enumerate(rows):
            row["event_id"] = f"seed-{index}"
        registry.LEDGER.write_text(
            "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
            encoding="utf-8",
        )
        known = {str(row["event_id"]) for row in rows}
        self.assertEqual(registry.discover_new(known, rows), 3)
        corrected = registry.read_jsonl(registry.LEDGER)
        state = registry.project(corrected, 3)
        self.assertEqual(state["canonical_accepted_count"], 1)
        self.assertEqual(state["new_unreviewed_count"], 1)
        self.assertEqual(
            sum(row.get("event_type") == "ACTIVE_ROOT_REBIND_ARTIFACT_CORRECTION" for row in corrected),
            3,
        )
        self.assertEqual(registry.discover_new(known, corrected), 0)

    def test_declared_or_acceptance_root_binding_is_deterministic(self) -> None:
        path, manifest_sha = self.manifest(
            "declared",
            {"manifest_id": "declared", "active_root_sha256": V7_ROOT},
        )
        identity = registry.manifest_identity(path)
        self.assertEqual(identity["active_root_sha256"], V7_ROOT)
        self.assertEqual(
            identity["delivery_identity"],
            self.identity("declared", manifest_sha, V7_ROOT),
        )
        forced = registry.manifest_identity(path, root_binding=V8_ROOT)
        self.assertEqual(forced["active_root_sha256"], V8_ROOT)


if __name__ == "__main__":
    unittest.main()
