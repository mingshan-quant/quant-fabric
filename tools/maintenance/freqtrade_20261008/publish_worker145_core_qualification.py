"""Publish exact conditional native-qualification145; no research activation."""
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
NEW_ZIP = "5b87e4fc17618656257b7bc8c3d513bb659cd9b5c1e90311c4492c3fd802a168"
NEW_MANIFEST = "9a76dd5158905b02388dd8e2efd58c43833a9c46102f598b1c7a87fee0b8f2e8"
NEW_SOURCE = "3e7ae3726b180df44cb43fce365463ecfff303537e825cdd04eda7cda9392cad"
OLD_ZIP = "c16a728d84dec3b58dc053e02ee1c50831bf41816c83f8188216fb5a1f2d9391"
OLD_MANIFEST = "1c5d5525ffd3ebeba3c745a71d151d7ac8cccd3b812e0a53563906b1c522ef29"
OLD_SOURCE = "83f7896c3857efb0b60021e5c0ab5cc986e15218ead30a0c5ceb3fa6070f8698"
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


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review-sha256", required=True)
    args = p.parse_args()
    path = plain(BASE / "worker145-package-review-r1/results.json")
    assert sha(path) == args.review_sha256
    review = json.loads(path.read_bytes())
    assert review["verdict"] == "QUALIFIED_145_FIXED_SYNTHETIC_NATIVE_PACKAGE_AND_PUBLISHER"
    assert review["package_sha256"] == NEW_ZIP and review["manifest_sha256"] == NEW_MANIFEST
    assert review["source_hash"] == NEW_SOURCE and review["publisher_sha256"] == sha(plain(Path(__file__).resolve()))
    assert review["native_qualification_only"] is True and review["formal_research_activation_authorized"] is False
    assert review["blocking_findings"] == [] and review["source_scope_qualified"] is True
    with (BASE / "worker-publication.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        receipt = BASE / "worker145-publication.json"
        assert not receipt.exists(), "publication_already_attempted_reconcile_original"
        current_zip = plain(PACKAGES / "local-worker-client_windows_v1.zip")
        current_manifest = plain(PACKAGES / "local-worker-client_windows_v1_manifest.json")
        assert sha(current_zip) == OLD_ZIP and sha(current_manifest) == OLD_MANIFEST, "current144_preimage_drift"
        state = json.loads(Path("/opt/quant-fabric/14_ledgers/latest_node_state.json").read_bytes())["workers"]["local-01"]
        age = (datetime.now(timezone.utc)-datetime.fromisoformat(state["timestamp"])).total_seconds()
        assert 0 <= age < 120 and state["worker_version"] == "1.1.23.144" and not state.get("current_task")
        assert state["runtime_source_hash"] == OLD_SOURCE and state["startup_owner"] == "task_scheduler_worker_host"
        assert state.get("runtime_instance_id"), "current144_generation_missing"
        new_zip = plain(BASE / "local-worker-client_windows_v1.1.23.145.zip")
        new_manifest = plain(BASE / "local-worker-client_windows_v1.1.23.145_manifest.json")
        assert sha(new_zip) == NEW_ZIP and sha(new_manifest) == NEW_MANIFEST
        named = PACKAGES / new_zip.name
        assert not named.exists(), "named145_already_exists_reconcile_original"
        for source, name in ((current_zip, "worker144-package-prepublication-145.zip"),
                             (current_manifest, "worker144-manifest-prepublication-145.json")):
            target = BASE / name
            assert not target.exists()
            with source.open("rb") as reader, target.open("xb") as writer:
                shutil.copyfileobj(reader, writer); writer.flush(); os.fsync(writer.fileno())
            os.chmod(target, 0o600)
            assert sha(plain(target)) == sha(source)
        record = {"phase": "PREPARED", "started_utc": datetime.now(timezone.utc).isoformat(),
                  "package_sha256": NEW_ZIP, "manifest_sha256": NEW_MANIFEST, "source_hash": NEW_SOURCE,
                  "previous_package_sha256": OLD_ZIP, "previous_manifest_sha256": OLD_MANIFEST,
                  "baseline_generation": state["runtime_instance_id"], "baseline_heartbeat": state["timestamp"],
                  "review_sha256": args.review_sha256, "scope": "fixed_synthetic_native_qualification_only",
                  "known_P2_retained": "Cloud child-cleanup first cancellation identity; no false success observed",
                  "formal_hermes_acceptance": False, "FT_reinstalled": False,
                  "research_default_switched": False, "new_economic_results": 0,
                  "activation": "original heartbeat/claim/fence/WorkerHost/source verification"}
        with receipt.open("xb") as stream:
            stream.write((json.dumps(record, indent=2)+"\n").encode())
            stream.flush(); os.fsync(stream.fileno())
        for source, destination in ((new_zip, named), (new_zip, current_zip), (new_manifest, current_manifest)):
            temporary = destination.with_name(destination.name+".qf145-next")
            assert not temporary.exists()
            with source.open("rb") as reader, temporary.open("xb") as writer:
                shutil.copyfileobj(reader, writer); writer.flush(); os.fsync(writer.fileno())
            os.chmod(temporary, 0o644)
            assert sha(plain(temporary)) == sha(source)
            os.replace(temporary, destination)
        assert sha(current_zip) == NEW_ZIP and sha(current_manifest) == NEW_MANIFEST
        record.update(phase="PUBLISHED_PENDING_NATIVE_ACTIVATION", finished_utc=datetime.now(timezone.utc).isoformat())
        save(receipt, record)
        print(json.dumps(record))


if __name__ == "__main__":
    main()
