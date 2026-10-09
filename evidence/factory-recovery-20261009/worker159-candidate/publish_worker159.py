"""Publish fixed read-only159 after source/package qualification; no research grant."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil

BASE = Path(__file__).resolve().parent
PACKAGES = Path("/opt/quant-fabric/11_packages")
STATE = Path("/opt/quant-fabric/14_ledgers/latest_node_state.json")
CONTROL_LOCK = Path("/run/lock/quant-fabric-canonical-control-cycle.lock")
NEW_ZIP = "56ad629ffdfa1211df4c2cdef5e17e8de13a08032eed9b811b824e2180f89d80"
NEW_MANIFEST = "0e1447f16fb8ae748f81dda29b0aee8db6228ea8f4f5571967b8cd4f193f6d74"
NEW_SOURCE = "8b2fca9d1f7abdd269c748ebde48bd7ef16c5ecdd3b473015e2b87d66715c932"
OLD_ZIP = "69db32095b5ede5eff291e45ca87c9f33da9c80a86904cc97876b656f7696400"
OLD_MANIFEST = "3ecddbfecb4901608696f40fed636d190c1f7c9418b4ec413ef378236ff7ba3e"
OLD_SOURCE = "ea728aaa94828d776b69158cd7cc44c3101121ff16637ff10d0f604b93eff164"
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()


def plain(path):
    assert path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1
    return path


def save(path, value):
    temporary = path.with_name(path.name+".next")
    with temporary.open("xb") as stream:
        stream.write((json.dumps(value, indent=2)+"\n").encode())
        stream.flush(); os.fsync(stream.fileno())
    os.replace(temporary, path)


def fresh(expected_generation=None):
    state = json.loads(plain(STATE).read_bytes())["workers"]["local-01"]
    age = (datetime.now(timezone.utc)-datetime.fromisoformat(state["timestamp"])).total_seconds()
    assert 0 <= age < 120 and state["worker_version"] == "1.1.23.158" and not state.get("current_task"), "worker_not_fresh_idle158"
    assert state["runtime_source_hash"] == OLD_SOURCE and state["startup_owner"] == "task_scheduler_worker_host"
    assert state.get("runtime_instance_id"), "generation_missing"
    assert expected_generation is None or expected_generation == state["runtime_instance_id"], "generation_changed"
    return state


def copy_exact(source, target, expected):
    if target.exists():
        assert sha(plain(target)) == expected, "existing_transaction_bytes_drift"
        return
    with plain(source).open("rb") as reader, target.open("xb") as writer:
        shutil.copyfileobj(reader, writer); writer.flush(); os.fsync(writer.fileno())
    assert sha(plain(target)) == expected, "staged_bytes_drift"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-sha256", required=True)
    args = parser.parse_args()
    path = plain(BASE / "review/results.json")
    assert sha(path) == args.review_sha256
    review = json.loads(path.read_bytes())
    assert review["verdict"] == "QUALIFIED_FIXED_WORKER_MAINTENANCE_CANDIDATE"
    assert review["package_sha256"] == NEW_ZIP and review["manifest_sha256"] == NEW_MANIFEST
    assert review["source_hash"] == NEW_SOURCE and review["publisher_sha256"] == sha(plain(Path(__file__).resolve()))
    assert review["native_qualification_only"] is True and review["formal_research_activation_authorized"] is False
    assert review["blocking_findings"] == [] and review["source_scope_qualified"] is True
    with (BASE.parent / "worker-publication.lock").open("a") as package_lock, CONTROL_LOCK.open("a") as cycle_lock:
        fcntl.flock(package_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(cycle_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        receipt = BASE / "publication.json"
        current_zip = plain(PACKAGES / "local-worker-client_windows_v1.zip")
        current_manifest = plain(PACKAGES / "local-worker-client_windows_v1_manifest.json")
        new_zip = plain(BASE / "local-worker-client_windows_v1.1.23.159.zip")
        new_manifest = plain(BASE / "local-worker-client_windows_v1.1.23.159_manifest.json")
        assert sha(new_zip) == NEW_ZIP and sha(new_manifest) == NEW_MANIFEST
        if receipt.exists():
            record = json.loads(plain(receipt).read_bytes())
            assert record["package_sha256"] == NEW_ZIP and record["manifest_sha256"] == NEW_MANIFEST
            if record["phase"] == "PUBLISHED_PENDING_NATIVE_ACTIVATION":
                assert sha(current_zip) == NEW_ZIP and sha(current_manifest) == NEW_MANIFEST
                assert sha(plain(PACKAGES / new_zip.name)) == NEW_ZIP, "named_package_drift_reconcile"
                print(json.dumps(record)); return
        else:
            assert sha(current_zip) == OLD_ZIP and sha(current_manifest) == OLD_MANIFEST, "canonical_preimage_drift"
            state = fresh()
            record = {"phase": "PREPARED", "started_utc": datetime.now(timezone.utc).isoformat(),
                "package_sha256": NEW_ZIP, "manifest_sha256": NEW_MANIFEST, "source_hash": NEW_SOURCE,
                "baseline_generation": state["runtime_instance_id"], "baseline_heartbeat": state["timestamp"],
                "review_sha256": args.review_sha256, "scope": "fixed_zero_model_readonly_private006_catalog_path_diagnostic_only_snapshot003_and004_and005_preserved_no_redispatch",
                "formal_hermes_acceptance": False, "research_default_switched": False, "new_economic_results": 0}
            assert not (PACKAGES / new_zip.name).exists(), "named_package_exists_before_transaction"
            save(receipt, record)
        state = fresh(record["baseline_generation"])
        assert sha(current_manifest) == OLD_MANIFEST, "manifest_already_changed_reconcile_original_transaction"
        zip_hash = sha(current_zip)
        assert zip_hash in (OLD_ZIP, NEW_ZIP), "canonical_zip_foreign_drift"
        if zip_hash == OLD_ZIP:
            copy_exact(current_zip, BASE / "worker158-preimage.zip", OLD_ZIP)
        else:
            assert sha(plain(BASE / "worker158-preimage.zip")) == OLD_ZIP
        copy_exact(current_manifest, BASE / "worker158-preimage-manifest.json", OLD_MANIFEST)
        staged_zip = PACKAGES / "local-worker-client_windows_v1.zip.qf159-r1-next"
        staged_manifest = PACKAGES / "local-worker-client_windows_v1_manifest.json.qf159-r1-next"
        copy_exact(new_zip, staged_zip, NEW_ZIP)
        copy_exact(new_manifest, staged_manifest, NEW_MANIFEST)
        named = PACKAGES / new_zip.name
        if named.exists():
            assert record["phase"] == "NAMED_STAGED" and sha(plain(named)) == NEW_ZIP, "named_package_race_or_unrecorded_creation"
        else:
            named_stage = PACKAGES / (new_zip.name+".qf159-r1-next")
            copy_exact(new_zip, named_stage, NEW_ZIP)
            fresh(record["baseline_generation"])
            assert sha(current_zip) == zip_hash and sha(current_manifest) == OLD_MANIFEST, "canonical_preimage_drift"
            os.link(named_stage, named)  # Atomic no-replace; another publisher cannot be overwritten.
            named_stage.unlink()
            record.update(phase="NAMED_STAGED")
            save(receipt, record)
        fresh(record["baseline_generation"])
        assert sha(current_zip) == zip_hash and sha(current_manifest) == OLD_MANIFEST, "canonical_preimage_drift"
        if zip_hash == OLD_ZIP:
            os.replace(staged_zip, current_zip)
        fresh(record["baseline_generation"])
        assert sha(current_zip) == NEW_ZIP and sha(current_manifest) == OLD_MANIFEST, "canonical_preimage_drift"
        assert sha(plain(staged_manifest)) == NEW_MANIFEST and sha(plain(named)) == NEW_ZIP
        os.replace(staged_manifest, current_manifest)
        assert sha(current_zip) == NEW_ZIP and sha(current_manifest) == NEW_MANIFEST
        record.update(phase="PUBLISHED_PENDING_NATIVE_ACTIVATION", finished_utc=datetime.now(timezone.utc).isoformat())
        save(receipt, record)
        print(json.dumps(record))


if __name__ == "__main__":
    main()
