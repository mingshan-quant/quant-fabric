"""Local custody/readback only; no uploading or runtime queue registration."""
from datetime import datetime, timezone
import json
from pathlib import Path
import pending_manifest as pm

H = Path(__file__).resolve().parent
N = H.parent


def ref(path):
    raw = path.read_bytes()
    return {"path": str(path), "sha256": pm.sha(raw), "bytes": len(raw)}


def save(name, value):
    with (H / name).open("xb") as stream:
        stream.write(pm.encoded(value))


def main():
    archive = N / "intake/OWNER_PACKAGE.zip"
    original = Path("/Users/dengmingshan/Downloads/Codex_知识投影修复与平台报障_唯一任务包.zip")
    targets = N / "publication/target-folders.json"
    need = pm.need
    need(pm.sha(archive.read_bytes()) == pm.sha(original.read_bytes()), "OWNER_SOURCE_COPY_MISMATCH")
    inventory = H / "pending-transfer-manifest.json"
    need(pm.encoded(pm.inventory(archive.read_bytes(), targets.read_bytes())) == inventory.read_bytes(), "INVENTORY_REPLAY_MISMATCH")
    test = max(H.glob("tests-*.json"))
    result = pm.parse(test.read_bytes())
    need(result["status"] == "PASS" and result["tests"] == 19 and result["failures"] == result["errors"] == 0, "TESTS_NOT_READY")
    need(result["adapter_sha256"] == ref(H / "pending_manifest.py")["sha256"]
         and result["tests_sha256"] == ref(H / "test_pending_manifest.py")["sha256"]
         and result["target_metadata_sha256"] == ref(targets)["sha256"], "TEST_TARGET_CHANGED")
    capture_path = next(H.glob("queue-source-*.json"))
    capture = pm.parse(capture_path.read_bytes())
    need(result["captured_current_sources_sha256"] == ref(capture_path)["sha256"], "CAPTURE_CHANGED")
    source_refs = []
    needles = {
        "consumer.py": ("def tick", "WAIT_GOOGLE_OFFLINE_GRANT", "FIXED_PUBLICATION_BINDING_REQUIRED", "write_json(last_path"),
        "publisher.py": ("def publish_projection", "def writer", "PUBLICATION_READBACK_MISMATCH"),
        "contract.py": ("def load_projection", "def metadata_valid", "REFERENCE_REVISION_OR_HASH_MISMATCH"),
        "reader.py": ("TARGET =", "def read_surface"),
    }
    for row in capture["sources"]:
        need(pm.sha(row["text"].encode()) == row["sha256"], "SOURCE_CAPTURE_HASH_MISMATCH")
        name = Path(row["path"]).name
        if name in needles:
            source_refs.append({k:row[k] for k in ("path", "sha256", "bytes")} | {
                "line_references": {key: [i for i,line in enumerate(row["text"].splitlines(),1) if key in line]
                                    for key in needles[name]}})
    governance = N / "governance/exact-summaries.raw.json"
    observed = pm.parse(governance.read_bytes())
    pending_refs = []
    for row in observed["files"]:
        if row["path"].endswith(("/cloud-reference.json", "/continuity.json")):
            need(pm.sha(row["text"].encode()) == row["sha256"], "PENDING_CAPTURE_HASH_MISMATCH")
            meta = pm.parse(row["text"])
            pending_refs.append({k:row[k] for k in ("path", "sha256", "bytes")} | {
                "schema": meta.get("schema"), "at": meta.get("at"), "status": meta.get("status"),
                "pending_item_count": len(meta.get("pending_transfer_items", [])),
                "consumer_receipt_proven": False})
    save("MECHANISM_AUDIT.json", {
        "schema": "qf_bounded_pending_transfer_audit_v1", "fact_cutoff": capture["at"],
        "mission": pm.MISSION, "source_capture": ref(capture_path), "source_refs": source_refs,
        "existing_pending_record_refs": pending_refs,
        "native_auth_presence_observation": observed["google_auth_presence_only"],
        "distinction": ["OpenAI safety rejection", "Hub projection input-size failure", "native Google offline grant missing"],
        "existing_raw_pending_mechanism": "DECLARATIVE_REFERENCES_NOT_PROVEN_AUTOMATIC_TRANSFER_QUEUE",
        "bounded_consumer_scope": "qf_knowledge_publication source files only, not whole filesystem",
        "automatic_raw_transfer_consumer_found": False, "producer_author_identity": "NOT_PROVEN_BY_FILENAMES",
        "reuse_decision": "MAIN_REFERENCE_DERIVED_MANIFEST_FROM_EXISTING_CONTINUITY_NO_NEW_LEDGER",
        "new_queue": False, "google_calls_by_branch": 0, "Hub_writes_by_branch": 0,
        "history_policy": "ALL_HISTORICAL_PAYLOADS_PENDING_SAFETY_REVIEW_NO_ALTERNATE_TRANSFER"})
    files = [ref(p) for p in sorted(H.iterdir()) if p.is_file()]
    delivery = {"schema": "qf_pending_transfer_local_delivery_v1", "mission": pm.MISSION,
        "at": datetime.now(timezone.utc).isoformat(), "status": "LOCAL_READY_FOR_MAIN_REVIEW",
        "pending_manifest": ref(inventory), "candidate_files": [ref(H / "pending_manifest.py")],
        "test_receipt": ref(test), "tests_passed": 19, "files": files,
        "input_references": [ref(archive), ref(targets), ref(governance)],
        "original_download_matches_intake": True,
        "all_historical_payloads_held": True, "verified03_promotions": 0,
        "google_uploads": 0, "Hub_writes": 0, "Obsidian_writes": 0,
        "new_queue_or_ledger": False, "formal_acceptance": False,
        "remaining": ["safety condition unchanged: no raw transfer",
                      "native offline Google grant remains separate",
                      "no destination readback for these original payloads"],
        "support_status": "MAIN_OWNS_CURRENT_SUPPORT_RECEIPT_NOT_ASSERTED_BY_BRANCH",
        "next_receiver": "Main integration; metadata reference only; no new dispatch"}
    save("DELIVERY.json", delivery)
    need(pm.parse((H / "DELIVERY.json").read_bytes()) == delivery, "DELIVERY_PARSE_READBACK")
    need(all(ref(Path(x["path"])) == x for x in files), "FROZEN_READBACK_MISMATCH")
    save("READBACK.json", {"delivery": ref(H / "DELIVERY.json"), "all_references_match": True,
                           "scope": "LOCAL_ONLY_NO_REMOTE_PUBLICATION_PROOF"})
    print(json.dumps({"delivery": ref(H / "DELIVERY.json"), "pending_manifest": ref(inventory),
                      "tests_passed": 19, "source_writes": 0}))


if __name__ == "__main__":
    main()
