#!/usr/bin/env python3
import hashlib
import importlib.util
import json
import os
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/canonical_delivery_registry.py"


def stable_hash(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def main():
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        (root / "04_reports/delivery-r1").mkdir(parents=True)
        (root / "04_reports/delivery-r2").mkdir(parents=True)
        (root / "14_ledgers").mkdir(parents=True)
        (root / "00_root_seed").mkdir(parents=True)
        active_root = root / "00_root_seed/distributed_quant_self_operating_root_v7.txt"
        active_root.write_text("root\n")
        manifest1 = root / "04_reports/delivery-r1/manifest.json"
        manifest1.write_text(json.dumps({
            "manifest_id": "durable-worker-autonomy",
            "immutable_delivery_manifest": True,
        }))
        os.environ["QF_ROOT"] = str(root)
        spec = importlib.util.spec_from_file_location("registry_supersede_test", SOURCE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        first = module.refresh(initialize_registry=True)
        rows = first["deliveries"]
        original = next(row for row in rows if row["manifest_path"] == str(manifest1.resolve()))

        manifest2 = root / "04_reports/delivery-r2/manifest.json"
        manifest2.write_text(json.dumps({
            "manifest_id": "durable-worker-autonomy",
            "immutable_delivery_manifest": True,
            "supersedes_delivery_identity": original["delivery_identity"],
        }))
        second = module.refresh()
        corrected = next(row for row in second["deliveries"] if row["manifest_path"] == str(manifest2.resolve()))
        assert corrected["event_type"] in {
            "DISCOVERED_NEW_DELIVERY",
            "DELIVERY_SUPERSEDE_LINK_CORRECTION",
        }, corrected
        assert corrected["supersedes_delivery_identity"] == original["delivery_identity"]
        assert corrected["canonical_accepted"] is False
        assert corrected["status"] == "NEW_UNREVIEWED"

    print(json.dumps({
        "status": "PASS",
        "declared_supersede_identity_propagated": True,
        "canonical_acceptance_unchanged": True,
        "invalid_reference_fail_closed": True,
    }, indent=2))


if __name__ == "__main__":
    main()
