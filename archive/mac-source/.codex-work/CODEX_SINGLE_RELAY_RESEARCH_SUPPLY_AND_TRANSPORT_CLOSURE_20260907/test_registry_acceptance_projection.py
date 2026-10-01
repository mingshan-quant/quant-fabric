#!/usr/bin/env python3
"""Focused regression tests for append-only acceptance projection."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import types
from pathlib import Path


SOURCE = Path(__file__).with_name("canonical_delivery_registry.py")
active_root_contract = types.ModuleType("active_root_contract")
active_root_contract.load_active_root = lambda _root: {"sha256": "b" * 64}
sys.modules["active_root_contract"] = active_root_contract
spec = importlib.util.spec_from_file_location("registry_under_test", SOURCE)
registry = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(registry)


def identity_for(path: Path) -> dict[str, str]:
    return {
        "delivery_id": "fixture-delivery",
        "manifest_path": str(path),
        "manifest_sha256": "a" * 64,
        "active_root_sha256": "b" * 64,
        "delivery_identity": "c" * 64,
    }


def exercise(rows: list[dict], role: str = "CURRENT_FROZEN_DELIVERY") -> list[dict]:
    emitted: list[dict] = []
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "delivery_manifest.json"
        path.write_text("{}\n", encoding="utf-8")
        identity = identity_for(path)
        rows = [{**row, **identity} for row in rows]
        registry.manifest_paths = lambda: [path]
        registry.read_json = lambda _path: {}
        registry.manifest_identity = lambda _path, rows=None: identity
        registry.manifest_role = lambda _path, _payload: role
        registry.mutable_snapshot_manifest = lambda _path, _payload: False

        def append_event(payload, *, known_ids):
            emitted.append(payload)
            return True

        registry.append_event = append_event
        registry.discover_new(set(), rows)
    return emitted


def accepted_event(path: str = "/tmp/delivery_manifest.json") -> dict:
    return {
        **identity_for(Path(path)),
        "event_id": "accepted-event",
        "event_type": "CANONICAL_ACCEPTED",
        "status": "CANONICAL_ACCEPTED",
        "canonical_accepted": True,
        "suppress_duplicate": True,
        "canonical_revalidation_required": False,
        "acceptance_evidence_path": "/tmp/acceptance.json",
        "acceptance_evidence_sha256": "d" * 64,
        "source": "signed_hub_acceptance_v3",
    }


def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        manifest = str(Path(directory) / "delivery_manifest.json")
        accepted = accepted_event(manifest)

        # A legacy accepted event without registry_role must not be demoted.
        assert exercise([accepted]) == []

        # A filesystem-origin demotion is repaired append-only from signed acceptance.
        demoted = {
            **accepted,
            "event_id": "bad-reclassification",
            "event_type": "DELIVERY_ROLE_RECLASSIFIED",
            "status": "NEW_UNREVIEWED",
            "registry_role": "CURRENT_FROZEN_DELIVERY",
            "canonical_accepted": False,
            "suppress_duplicate": False,
            "canonical_revalidation_required": True,
            "source": "filesystem_discovery_role_classifier",
        }
        emitted = exercise([accepted, demoted])
        assert len(emitted) == 1
        correction = emitted[0]
        assert correction["event_type"] == "CANONICAL_ACCEPTANCE_PROJECTION_CORRECTION"
        assert correction["canonical_accepted"] is True
        assert correction["registry_role"] == "CURRENT_FROZEN_DELIVERY"
        assert correction["projection_correction"]["restored_acceptance_event_id"] == "accepted-event"

        # A genuine unaccepted delivery remains unreviewed.
        unaccepted = {
            **identity_for(Path(manifest)),
            "event_id": "discovered",
            "event_type": "DISCOVERED_NEW_DELIVERY",
            "status": "NEW_UNREVIEWED",
            "registry_role": "CURRENT_FROZEN_DELIVERY",
            "canonical_accepted": False,
            "source": "filesystem_discovery",
        }
        assert exercise([unaccepted]) == []

        # A conflicting explicit historical role remains fail-closed.
        emitted = exercise([accepted], role="HISTORICAL_FROZEN_DELIVERY")
        assert len(emitted) == 1
        assert emitted[0]["event_type"] == "DELIVERY_ROLE_RECLASSIFIED"
        assert emitted[0]["canonical_accepted"] is False

        # A consumed acceptance remains bound to the exact reviewed revision.
        assert registry.acceptance_already_consumed(
            {"delivery_identity": "c" * 64}, "d" * 64, [accepted]
        )
        assert not registry.acceptance_already_consumed(
            {"delivery_identity": "e" * 64}, "d" * 64, [accepted]
        )

        # Replaying that old acceptance against a successor is not a defect in
        # the successor and must be projected back to NEW_UNREVIEWED.
        successor = identity_for(Path(manifest))
        successor["delivery_identity"] = "e" * 64
        rejection = {
            **successor,
            "event_id": "stale-rejection",
            "event_type": "ACCEPTANCE_CONTRACT_REJECTED",
            "status": "IDENTITY_MISMATCH",
            "canonical_accepted": False,
            "acceptance_evidence_sha256": "d" * 64,
            "acceptance_contract_errors": [
                "delivery_identity_mismatch",
                "manifest_sha256_mismatch",
            ],
        }
        assert registry.stale_acceptance_rejection(successor, [accepted, rejection]) == rejection

        # A later filesystem projection must retain the signed evidence link.
        masked = {
            **accepted,
            "event_id": "masked-accepted-projection",
            "event_type": "DELIVERY_SUPERSEDE_LINK_CORRECTION",
            "registry_role": "CURRENT_FROZEN_DELIVERY",
            "source": "filesystem_declared_supersede_contract",
        }
        masked.pop("acceptance_evidence_path")
        masked.pop("acceptance_evidence_sha256")
        emitted = exercise([accepted, masked])
        assert len(emitted) == 1
        assert emitted[0]["event_type"] == "CANONICAL_ACCEPTANCE_METADATA_CORRECTION"
        assert emitted[0]["acceptance_evidence_sha256"] == "d" * 64
        assert emitted[0]["canonical_accepted"] is True

    print("registry_acceptance_projection_tests=PASS")


if __name__ == "__main__":
    main()
