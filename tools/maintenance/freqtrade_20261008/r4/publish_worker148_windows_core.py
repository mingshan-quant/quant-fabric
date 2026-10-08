"""Publish exact conditional Windows-R4-148; no research activation."""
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
NEW_ZIP = "23741af48bbd89d1a5204703762345a20ab0b569dbe01217c0aee7b1f0cb5e0a"
NEW_MANIFEST = "2eb785aaf971089b97bb3f26677fcc8b9a81f84fd8deb38e4d545ec88fbc51b8"
NEW_SOURCE = "254d95d0ae0e7ee9f15b488125dd59043744394b642d5b1fb9be36889774433f"
OLD_ZIP = "8e66b4dc1d8ce26b15fa1218a351a82f2ab874bffb7223a759caa58f4cf4881d"
OLD_MANIFEST = "d0a4c8efa5384c1f2ff554f6576bb4ec7d33ce95ec8bcfca90834d16e7f8a106"
OLD_SOURCE = "4ac929a97d5617f154cd62217944472a10b4c38336f4c19403cb51fdcaedf182"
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
    path = plain(BASE / "worker148-package-review-r1/results.json")
    assert sha(path) == args.review_sha256
    review = json.loads(path.read_bytes())
    assert review["verdict"] == "QUALIFIED_148_WINDOWS_R4_PACKAGE_AND_PUBLISHER"
    assert review["package_sha256"] == NEW_ZIP and review["manifest_sha256"] == NEW_MANIFEST
    assert review["source_hash"] == NEW_SOURCE and review["publisher_sha256"] == sha(plain(Path(__file__).resolve()))
    assert review["native_qualification_only"] is True and review["formal_research_activation_authorized"] is False
    assert review["blocking_findings"] == [] and review["source_scope_qualified"] is True
    with (BASE / "worker-publication.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        receipt = BASE / "worker148-publication.json"
        assert not receipt.exists(), "publication_already_attempted_reconcile_original"
        current_zip = plain(PACKAGES / "local-worker-client_windows_v1.zip")
        current_manifest = plain(PACKAGES / "local-worker-client_windows_v1_manifest.json")
        assert sha(current_zip) == OLD_ZIP and sha(current_manifest) == OLD_MANIFEST, "current147_preimage_drift"
        state = json.loads(Path("/opt/quant-fabric/14_ledgers/latest_node_state.json").read_bytes())["workers"]["local-01"]
        age = (datetime.now(timezone.utc)-datetime.fromisoformat(state["timestamp"])).total_seconds()
        assert 0 <= age < 120 and state["worker_version"] == "1.1.23.147" and not state.get("current_task")
        assert state["runtime_source_hash"] == OLD_SOURCE and state["startup_owner"] == "task_scheduler_worker_host"
        assert state.get("runtime_instance_id"), "current147_generation_missing"
        new_zip = plain(BASE / "local-worker-client_windows_v1.1.23.148.zip")
        new_manifest = plain(BASE / "local-worker-client_windows_v1.1.23.148_manifest.json")
        assert sha(new_zip) == NEW_ZIP and sha(new_manifest) == NEW_MANIFEST
        named = PACKAGES / new_zip.name
        assert not named.exists(), "named148_already_exists_reconcile_original"
        for source, name in ((current_zip, "worker147-package-prepublication-148.zip"),
                             (current_manifest, "worker147-manifest-prepublication-148.json")):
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
                  "review_sha256": args.review_sha256, "scope": "fixed_windows_metadata_R4_engineering_successor_only",
                  "prior_P2": "Cloud R4 source fixes retained; actual Windows scope still requires native evidence",
                  "formal_hermes_acceptance": False, "FT_reinstalled": False,
                  "research_default_switched": False, "new_economic_results": 0,
                  "activation": "original heartbeat/claim/fence/WorkerHost/source verification"}
        with receipt.open("xb") as stream:
            stream.write((json.dumps(record, indent=2)+"\n").encode())
            stream.flush(); os.fsync(stream.fileno())
        for source, destination in ((new_zip, named), (new_zip, current_zip), (new_manifest, current_manifest)):
            temporary = destination.with_name(destination.name+".qf148-next")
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
