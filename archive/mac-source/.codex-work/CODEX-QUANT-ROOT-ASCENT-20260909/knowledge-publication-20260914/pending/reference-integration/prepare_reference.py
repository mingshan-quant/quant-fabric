"""One-shot local reference plan; no Hub apply, upload, queue or role takeover."""
import hashlib
import json
from pathlib import Path

H = Path(__file__).resolve().parent
N = H.parents[1]
MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
BASE = "/opt/quant-fabric/04_reports/" + MISSION
PREFIX = "knowledge-closure-20260914-negative-result-to-successor/"
NEW_CLOUD = PREFIX + "cloud-reference.pending-20260914-r1.json"
MANIFEST_PATH = "knowledge-publication-20260914/pending/pending-transfer-manifest.json"
MANIFEST_SHA = "668811c1a404547cb9348b53272665a7cb05eb5307b92cc5544db38fb3ffdb2e"
WRITER_SHA = "0e149fb9038ed4e0bf7f73e109e3d55cc5003ab40cb83f3e455aadc27c277ed3"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def need(value, reason):
    if not value:
        raise ValueError(reason)


def select(current_raw, plan):
    digest = sha(current_raw)
    if digest == plan["index_after_sha256"]:
        return "DEDUP_NOOP_REVERIFY_TARGET_REFERENCES"
    need(digest == plan["index_before_sha256"], "INDEX_CAS_CONFLICT_RECONCILE_NO_BLIND_RETRY")
    return "READY_REFERENCE_ONLY"


def prepare(capture, manifest_raw, support_raw):
    before = capture["index"]["text"].encode()
    need(sha(before) == capture["index"]["sha256"], "INDEX_CAPTURE_HASH")
    need(capture["writer"]["sha256"] == WRITER_SHA and
         sha(capture["writer"]["text"].encode()) == WRITER_SHA, "WRITER_PIN")
    need(sha(manifest_raw) == MANIFEST_SHA, "DERIVED_MANIFEST_PIN")
    manifest = json.loads(manifest_raw)
    need(manifest["mission"] == MISSION and manifest["transfer_allowed"] is False
         and manifest["verified_03_promotion_authorized"] is False, "MANIFEST_BOUNDARY")
    for row in manifest["pending_transfer_items"]:
        need(row["transfer_allowed"] is False and row["verified_03"] is False, "ITEM_BOUNDARY")
        if row["historical"]:
            need(row["status"] == "PENDING_SAFETY_REVIEW", "HISTORICAL_HOLD")
    support = json.loads(support_raw)
    need(support["status"] == "HUMAN_SUPPORT_ESCALATION_REQUESTED"
         and support["resolution_proved"] is False, "SUPPORT_RECEIPT_SCOPE")
    index = json.loads(before)
    need(index.get("schema") == "mission-knowledge-index/v1" and index.get("mission") == MISSION,
         "INDEX_IDENTITY")
    entries = index["entries"]
    roles = {r["role"]: r for r in entries}
    need(len(roles) == len(entries), "DUPLICATE_ROLE")
    source_refs = {r["entry"]["role"]:r for r in capture["roles"]}
    for role, suffix in (("source_record", "source-reference.json"), ("coordination", "coordination.json"),
                         ("google_upload", "cloud-reference.json")):
        need(roles[role] == source_refs[role]["entry"] and roles[role]["path"] == PREFIX + suffix,
             "C1_ROLE_CAS")
        need(roles[role]["sha256"] == source_refs[role]["sha256"], "C1_ROLE_HASH")
    cloud_before = source_refs["google_upload"]["text"].encode()
    need(sha(cloud_before) == roles["google_upload"]["sha256"], "CLOUD_CAPTURE_HASH")
    cloud = json.loads(cloud_before)
    need(cloud.get("schema") == "qf_cloud_reference_v1" and cloud.get("mission") == MISSION
         and cloud.get("published") is False and cloud.get("status") == "PENDING_TRANSFER"
         and cloud.get("google_readback") is None, "PENDING_CLOUD_REQUIRED")
    additions = {
        "pending_manifest_reference": {"path": MANIFEST_PATH, "sha256": sha(manifest_raw),
            "bytes": len(manifest_raw), "role": "DERIVED_PENDING_METADATA_ONLY_NOT_UPLOAD_QUEUE"},
        "supersedes_cloud_reference": {"path": roles["google_upload"]["path"], "sha256": sha(cloud_before)},
        "reference_recorded_at": capture["at"],
        "historical_raw_policy": "PENDING_SAFETY_REVIEW_LOCAL_ONLY_NO_ALTERNATE_TRANSFER",
        "source_and_coordination_roles": "C1_PRESERVED_NOT_REPLACED",
        "support_submission_reference": {"path": "knowledge-publication-20260914/support/submission-receipt.json",
            "sha256": sha(support_raw), "bytes": len(support_raw), "status": support["status"],
            "case_id": support.get("case_id"), "resolution_proved": False},
    }
    need(not set(additions).intersection(cloud), "CLOUD_SUCCESSOR_FIELDS_ALREADY_EXIST")
    after_cloud = dict(cloud, **additions)
    cloud_raw = encode(after_cloud)
    replacement = dict(roles["google_upload"], path=NEW_CLOUD, sha256=sha(cloud_raw), recorded_at=capture["at"])
    after_index = dict(index, entries=[replacement if e["role"] == "google_upload" else e for e in entries])
    index_raw = encode(after_index)
    plan = {"schema": "qf_existing_pending_reference_cas_plan_v1", "mission": MISSION,
        "action": "REFERENCE_ONLY_NOT_PUBLICATION_OR_ACCEPTANCE", "index_before_sha256": sha(before),
        "index_after_sha256": sha(index_raw), "index_path": "knowledge/delivery-checkpoint.json",
        "existing_lock": "knowledge/runtime/delivery-checkpoint.lock",
        "writer_path": "offline-collaboration-20260911/existing_index_writer.py", "writer_sha256": WRITER_SHA,
        "root_guard": capture["root"], "changed_roles": ["google_upload"],
        "preserved_entries": [e for e in entries if e["role"] != "google_upload"],
        "preconditions": [{k:r[k] for k in ("path", "sha256", "bytes")} for r in capture["roles"]],
        "new_cloud_path": NEW_CLOUD, "new_cloud_sha256": sha(cloud_raw), "new_cloud_bytes": len(cloud_raw),
        "references": [additions["pending_manifest_reference"], additions["support_submission_reference"]],
        "recorded_at": capture["at"], "hub_apply_performed": False,
        "google_calls": 0, "new_queue": False, "formal_acceptance": False}
    return plan, before, index_raw, cloud_raw


if __name__ == "__main__":
    capture = json.loads((H / "current-cas-inputs.json").read_bytes())
    plan, before, after, cloud = prepare(capture, (N / "pending/pending-transfer-manifest.json").read_bytes(),
                                       (N / "support/submission-receipt.json").read_bytes())
    outputs = {"REFERENCE_PLAN.json": encode(plan), "index-before.json": before,
               "index-after.json": after, "cloud-reference.pending-20260914-r1.json": cloud}
    for name, raw in outputs.items():
        path = H / name
        if path.exists():
            need(path.read_bytes() == raw, "LOCAL_PLAN_CONFLICT")
        else:
            with path.open("xb") as stream:
                stream.write(raw)
    print(json.dumps({"plan_sha256": sha(outputs["REFERENCE_PLAN.json"]),
                      "index_before_sha256": sha(before), "index_after_sha256": sha(after),
                      "new_cloud_sha256": sha(cloud), "changed_roles": ["google_upload"]}))
