#!/usr/bin/env python3
"""Prove acceptance propagation without granting production acceptance."""

from __future__ import annotations

import importlib.util
import json
import tempfile
from pathlib import Path


SOURCE = Path(__file__).with_name("canonical_delivery_registry.py")


def main() -> None:
    spec = importlib.util.spec_from_file_location("delivery_registry_test", SOURCE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    with tempfile.TemporaryDirectory(prefix="qf-delivery-v2-") as raw_root:
        root = Path(raw_root)
        reports = root / "04_reports"
        ledgers = root / "14_ledgers"
        reports.mkdir(parents=True)
        ledgers.mkdir(parents=True)
        root_package = root / "00_root_seed" / "root.txt"
        root_package.parent.mkdir(parents=True)
        root_package.write_text("fixture-root\n", encoding="utf-8")

        module.ROOT = root
        module.REPORTS = reports
        module.LEDGERS = ledgers
        module.ROOT_PACKAGE = root_package
        module.SEED = root / "missing-seed.json"
        module.LEDGER = ledgers / "canonical_delivery_registry.jsonl"
        module.STATE = ledgers / "canonical_delivery_registry_state.json"
        module.REPORT = reports / "canonical_delivery_registry_latest.json"
        module.LOCK = ledgers / ".canonical_delivery_registry.lock"

        empty = module.refresh(initialize_registry=True)
        assert empty["delivery_count"] == 0, empty
        manifest = reports / "fixture_delivery_manifest.json"
        manifest.write_text(
            json.dumps({"delivery_id": "fixture-delivery"}), encoding="utf-8"
        )
        initial = module.refresh()
        assert initial["new_unreviewed_count"] == 1, initial
        identity = module.manifest_identity(manifest.resolve())

        acceptance = reports / "fixture_delivery_acceptance.json"
        acceptance.write_text(
            json.dumps(
                {
                    "schema_version": "canonical_delivery_acceptance_v2",
                    "status": "ACCEPTED_WITH_NOTES",
                    "manifest_path": str(manifest.resolve()),
                    "delivery_identity": identity["delivery_identity"],
                    "manifest_sha256": identity["manifest_sha256"],
                    "active_root_sha256": identity["active_root_sha256"],
                }
            ),
            encoding="utf-8",
        )
        accepted = module.refresh()
        assert accepted["canonical_accepted_count"] == 1, accepted
        assert accepted["canonical_accepted"][0]["delivery_identity"] == identity[
            "delivery_identity"
        ]
        assert accepted["new_unreviewed_count"] == 0, accepted
        event_count = len(module.read_jsonl(module.LEDGER))
        repeated = module.refresh()
        assert repeated["canonical_accepted_count"] == 1, repeated
        assert len(module.read_jsonl(module.LEDGER)) == event_count

    print("PASS: canonical_delivery_acceptance_v2 propagates dynamically and idempotently")


if __name__ == "__main__":
    main()
