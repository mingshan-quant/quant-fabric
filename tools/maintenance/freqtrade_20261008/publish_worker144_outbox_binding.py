"""Publish exact independently qualified 144 through the original native route."""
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
ZIP_SHA = "c16a728d84dec3b58dc053e02ee1c50831bf41816c83f8188216fb5a1f2d9391"
MANIFEST_SHA = "1c5d5525ffd3ebeba3c745a71d151d7ac8cccd3b812e0a53563906b1c522ef29"
SOURCE_SHA = "83f7896c3857efb0b60021e5c0ab5cc986e15218ead30a0c5ceb3fa6070f8698"
MODULE_SHA = "00f9f9137ec94c8da912fb0908ae0c69e6644d2ee383ce0ad1d3b4cb891774c0"
OLD_ZIP = "53dece84e39f4bc60d359b7b9f03f4b60f7b629b66b643b5e3139136e8024c12"
OLD_MANIFEST = "d5428fdc5b5cd6c206ac6d0363e506a5991bdfb9dc6be2ad13c35adb8b28819b"
OLD_SOURCE = "ba9c26225c5e5d683d4b294d19c4f49e03d0c5378435dc59229510be13d1040e"
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()


def plain(path):
    assert path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1
    return path


def save_receipt(path, record):
    temporary = path.with_name(path.name + ".next")
    with temporary.open("xb") as stream:
        stream.write((json.dumps(record, indent=2) + "\n").encode())
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--review-sha256", required=True)
    args = parser.parse_args()
    review_path = plain(BASE / "worker144-package-review-r1/results.json")
    assert sha(review_path) == args.review_sha256
    review = json.loads(review_path.read_bytes())
    assert review["verdict"] == "QUALIFIED_EXACT144_OUTBOX_BINDING_PACKAGE_AND_PUBLISHER"
    assert review["package_sha256"] == ZIP_SHA and review["manifest_sha256"] == MANIFEST_SHA
    assert review["source_hash"] == SOURCE_SHA and review["diagnostic_module_sha256"] == MODULE_SHA
    assert review["publisher_sha256"] == sha(plain(Path(__file__).resolve()))
    assert review["diagnostic_source_qualified"] is True
    source_review = plain(BASE / review["diagnostic_review_relative_path"])
    assert source_review.resolve().is_relative_to(BASE)
    assert sha(source_review) == review["diagnostic_review_sha256"]
    with (BASE / "worker-publication.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        receipt = BASE / "worker144-publication.json"
        assert not receipt.exists(), "already_attempted_read_original_receipt"
        new_zip = plain(BASE / "local-worker-client_windows_v1.1.23.144.zip")
        new_manifest = plain(BASE / "local-worker-client_windows_v1.1.23.144_manifest.json")
        assert sha(new_zip) == ZIP_SHA and sha(new_manifest) == MANIFEST_SHA
        current_zip = plain(PACKAGES / "local-worker-client_windows_v1.zip")
        current_manifest = plain(PACKAGES / "local-worker-client_windows_v1_manifest.json")
        assert sha(current_zip) == OLD_ZIP and sha(current_manifest) == OLD_MANIFEST, "publication_preimage_drift"
        worker = json.loads(Path("/opt/quant-fabric/14_ledgers/latest_node_state.json").read_bytes())["workers"]["local-01"]
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(worker["timestamp"])).total_seconds()
        assert 0 <= age < 120 and worker["worker_version"] == "1.1.23.142" and not worker.get("current_task")
        assert worker["runtime_source_hash"] == OLD_SOURCE and worker["startup_owner"] == "task_scheduler_worker_host"
        assert worker.get("runtime_instance_id"), "current142_generation_missing"
        for source, name in ((current_zip, "worker142-package-prepublication-144.zip"),
                             (current_manifest, "worker142-manifest-prepublication-144.json")):
            target = BASE / name
            assert not target.exists()
            with source.open("rb") as reader, target.open("xb") as writer:
                shutil.copyfileobj(reader, writer)
                writer.flush()
                os.fsync(writer.fileno())
            os.chmod(target, 0o600)
            plain(target)
            assert sha(target) == sha(source)
        named = PACKAGES / new_zip.name
        assert not named.exists(), "named144_already_exists_read_original"
        record = {"phase": "PREPARED", "started_utc": datetime.now(timezone.utc).isoformat(),
            "package_sha256": ZIP_SHA, "manifest_sha256": MANIFEST_SHA, "source_hash": SOURCE_SHA,
            "diagnostic_module_sha256": MODULE_SHA, "previous_package_sha256": OLD_ZIP,
            "previous_manifest_sha256": OLD_MANIFEST, "review_sha256": args.review_sha256,
            "baseline_runtime_generation": worker["runtime_instance_id"], "baseline_heartbeat": worker["timestamp"],
            "scope": "exact_reviewed_zero_paid_worker_outbox_binding_only",
            "activation": "original_heartbeat_claim_result_ack_WorkerHost",
            "formal_acceptance": False, "freqtrade_reinstalled": False, "new_economic_results": 0}
        with receipt.open("xb") as stream:
            stream.write((json.dumps(record, indent=2) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
        for source, target in ((new_zip, named), (new_zip, current_zip), (new_manifest, current_manifest)):
            temporary = target.with_name(target.name + ".qf144-next")
            assert not temporary.exists()
            with source.open("rb") as reader, temporary.open("xb") as writer:
                shutil.copyfileobj(reader, writer)
                writer.flush()
                os.fsync(writer.fileno())
            os.chmod(temporary, 0o644)
            assert sha(temporary) == sha(source)
            os.replace(temporary, target)
        assert sha(current_zip) == ZIP_SHA and sha(current_manifest) == MANIFEST_SHA
        record.update(phase="PUBLISHED_PENDING_NATIVE_ACTIVATION", finished_utc=datetime.now(timezone.utc).isoformat())
        save_receipt(receipt, record)
        print(json.dumps(record))


if __name__ == "__main__":
    main()
