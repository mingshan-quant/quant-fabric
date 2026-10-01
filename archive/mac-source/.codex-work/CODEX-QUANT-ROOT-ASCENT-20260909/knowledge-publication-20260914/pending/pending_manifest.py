"""Local, derived pending-transfer inventory. No uploader, queue or payload export."""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import unicodedata
import zipfile

MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
OUTER_MANIFEST = "待发布清单与哈希.json"
INNER_MANIFEST = "待同步及完整性清单.json"
MAX_ARCHIVE = 16 * 1024 * 1024
MAX_EXPANDED = 16 * 1024 * 1024
MAX_MEMBERS = 64
HISTORICAL_LAYERS = {
    "01_上轮GPT公开回答_可见要点补存_非全文.md": "01",
    "01_上轮用户消息_从当前可见对话重建.txt": "01",
    "01_本轮用户消息_完整可见原文.txt": "01",
    "02_本轮公开研判.md": "02",
    "Google发布故障_本轮核查.md": "02",
    "Hermes_负结果归因与后继研究核准_只发一次.txt": "02",
    "历史任务原件_已发送_不再执行.txt": "01",
    "对账算术校验.json": "02",
    "平台支持可用的诊断摘要.txt": "02",
    "来源与状态.json": "02",
}
TARGETS = ("GoogleDrive", "Hub", "Obsidian")
PROJECT_ID = "19r4lwCLfx6p9HggPqLWTmXv1kClrU70V"
FOLDER_ROLES = {"01": "01_sources_原始记录", "02": "02_state_当前决策", "03": "03_learning_验证经验"}


class Refused(ValueError):
    pass


def need(ok, code):
    if not ok:
        raise Refused(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def parse(raw):
    def pairs(items):
        result = {}
        for k, v in items:
            need(k not in result, "DUPLICATE_JSON_KEY")
            result[k] = v
        return result
    try:
        return json.loads(raw, object_pairs_hook=pairs,
                          parse_constant=lambda _: need(False, "NONFINITE_JSON"))
    except (UnicodeError, json.JSONDecodeError):
        raise Refused("INVALID_MANIFEST_JSON") from None


def archive(raw):
    need(isinstance(raw, bytes) and 0 < len(raw) <= MAX_ARCHIVE, "ARCHIVE_SIZE")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            entries = z.infolist()
            need(len(entries) <= MAX_MEMBERS, "MEMBER_COUNT")
            need(sum(e.file_size for e in entries) <= MAX_EXPANDED, "EXPANDED_SIZE")
            result, names = {}, set()
            for e in entries:
                name = e.filename
                path = PurePosixPath(name)
                need(not path.is_absolute() and path.parts and
                     all(p not in (".", "..", "") for p in name.split("/")) and
                     "\\" not in name and ":" not in name and
                     not any(ord(c) < 32 for c in name), "UNSAFE_MEMBER_PATH")
                key = unicodedata.normalize("NFC", name).casefold()
                need(key not in names, "DUPLICATE_MEMBER")
                names.add(key)
                kind = stat.S_IFMT(e.external_attr >> 16)
                need(not e.is_dir() and kind in (0, stat.S_IFREG), "NONREGULAR_MEMBER")
                need(not e.flag_bits & 1, "ENCRYPTED_MEMBER")
                data = z.read(e)
                need(len(data) == e.file_size, "MEMBER_SIZE")
                result[name] = data
            return result
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
        raise Refused("ARCHIVE_INTEGRITY") from None


def check_manifest(value, members):
    need(isinstance(value, dict) and isinstance(value.get("record_id"), str)
         and re.fullmatch(r"[A-Za-z0-9_-]{1,160}", value["record_id"]), "RECORD_ID")
    rows = value.get("files")
    need(isinstance(rows, list) and 0 < len(rows) <= MAX_MEMBERS, "MANIFEST_ROWS")
    names = set()
    for row in rows:
        need(isinstance(row, dict), "MANIFEST_ROW")
        name = row.get("name")
        need(isinstance(name, str) and name in members and name not in names, "MANIFEST_MEMBER")
        names.add(name)
        need(type(row.get("bytes")) is int and row["bytes"] == len(members[name]), "DECLARED_BYTES_MISMATCH")
        need(row.get("sha256") == sha(members[name]), "DECLARED_SHA256_MISMATCH")
        need(row.get("knowledge_layer", "01") in ("01", "02"), "UNVERIFIED_LAYER_REJECTED")
    return rows


def authored(name):
    # Declared attribution, not a signature or an authenticated author identity.
    if "明山与Hermes" in name:
        return {"original_authors": ["Owner/明山", "Hermes"], "compiler": "GPT",
                "basis": "OWNER_PACKAGE_VISIBLE_MESSAGE_TITLE", "authenticated": False}
    if "用户消息" in name:
        return {"original_authors": ["Owner/明山; quoted speaker identity unresolved"], "compiler": "GPT",
                "basis": "DECLARED_VISIBLE_CHAT_CAPTURE", "authenticated": False}
    return {"original_authors": ["GPT"], "compiler": "GPT",
            "basis": "OWNER_SUPPLIED_GPT_PACKAGE_CONTEXT_NOT_SIGNATURE", "authenticated": False}


def header_id(raw):
    # Metadata extraction only; do not parse research bodies or follow their links.
    head = raw[:1024].decode("utf-8", errors="ignore")
    match = re.search(r"(?m)^(?:记录ID|记录|Record ID)[：:]\s*([A-Za-z0-9_-]{1,160})\s*$", head)
    return match.group(1) if match else None


def target_map(raw):
    meta = parse(raw)
    need(isinstance(meta, dict) and meta.get("method") == "GOOGLE_DRIVE_FOLDER_READ_ONLY"
         and meta.get("project_id") == PROJECT_ID, "TARGET_RECEIPT_IDENTITY")
    need(meta.get("publication_authorized_by_read") is False and meta.get("new_uploads") == 0,
         "READ_RECEIPT_NOT_WRITE_AUTHORITY")
    rows = meta.get("folders")
    need(isinstance(rows, list) and len(rows) == 3, "TARGET_ROLE_COVERAGE")
    result, ids = {}, set()
    for role, title in FOLDER_ROLES.items():
        matching = [r for r in rows if isinstance(r, dict) and r.get("title") == title]
        need(len(matching) == 1, "TARGET_ROLE_AMBIGUITY")
        row = matching[0]
        fid = row.get("id")
        need(isinstance(fid, str) and re.fullmatch(r"[A-Za-z0-9_-]{10,128}", fid)
             and fid not in ids and row.get("url") == "https://drive.google.com/drive/folders/" + fid
             and row.get("file_or_folder") == "folder"
             and row.get("mime_type") == "application/vnd.google-apps.folder", "TARGET_FOLDER_IDENTITY")
        ids.add(fid)
        result[role] = {"id": fid, "title": title, "observed_at": meta.get("at"),
                        "source_receipt": "../publication/target-folders.json",
                        "source_receipt_sha256": sha(raw), "source_receipt_bytes": len(raw),
                        "write_authorized": False,
                        "parent_chain_proven_by_this_receipt": row.get("parent_ids") == [PROJECT_ID]}
    return result


def inventory(raw, target_receipt):
    targets = target_map(target_receipt)
    outer = archive(raw)
    need(OUTER_MANIFEST in outer, "OUTER_MANIFEST_MISSING")
    top = parse(outer[OUTER_MANIFEST])
    top_rows = check_manifest(top, outer)
    prior = top.get("previous_archive")
    need(isinstance(prior, dict), "HISTORICAL_ARCHIVE_REFERENCE")
    nested_name = prior.get("archive_member")
    need(nested_name in outer, "HISTORICAL_ARCHIVE_MISSING")
    nested_raw = outer[nested_name]
    need(type(prior.get("bytes")) is int and prior["bytes"] == len(nested_raw), "NESTED_BYTES_MISMATCH")
    need(prior.get("sha256") == sha(nested_raw), "NESTED_SHA256_MISMATCH")
    inner = archive(nested_raw)
    need(INNER_MANIFEST in inner, "INNER_MANIFEST_MISSING")
    old = parse(inner[INNER_MANIFEST])
    old_rows = check_manifest(old, inner)
    need(set(outer) == {r["name"] for r in top_rows} | {OUTER_MANIFEST, nested_name}, "UNLISTED_OUTER_MEMBER")
    need(set(inner) == {r["name"] for r in old_rows} | {INNER_MANIFEST}, "UNLISTED_INNER_MEMBER")
    need(set(r["name"] for r in old_rows) == set(HISTORICAL_LAYERS), "HISTORICAL_ROLE_REVIEW_REQUIRED")
    need(not any(n.endswith(".zip") for n in inner), "UNREVIEWED_NESTING")
    observations, items = [], []
    for historical, rows, members, record, manifest_name, container_sha in (
        (False, top_rows, outer, top["record_id"], OUTER_MANIFEST, sha(raw)),
        (True, old_rows, inner, old["record_id"], INNER_MANIFEST, sha(nested_raw)),
    ):
        for row in rows:
            name, body = row["name"], members[row["name"]]
            layer = HISTORICAL_LAYERS[name] if historical else row.get("knowledge_layer")
            need(layer in ("01", "02"), "LAYER_REQUIRED")
            source_state = row.get("state", row.get("google_status", "NOT_DECLARED"))
            declared_id = header_id(body)
            stable = sha(json.dumps([record, declared_id, layer, sha(body)], separators=(",", ":")).encode())
            safety = historical or source_state == "UPLOAD_BLOCKED_OPENAI_SAFETY"
            fidelity = ("SUMMARY_NOT_FULLTEXT" if "非全文" in name else
                        "VISIBLE_CHAT_RECONSTRUCTION_NOT_MISSING_ORIGINAL" if "重建" in name else
                        "SUPPLIED_BYTES_ONLY_NOT_COMPLETE_CONVERSATION_EXPORT")
            item = {"item": name, "record_id": record, "declared_payload_record_id": declared_id,
                    "item_id": stable, "knowledge_layer": layer, "authorship": authored(name),
                    "sha256": sha(body), "bytes": len(body), "source_fidelity": fidelity,
                    "source_status": source_state, "historical": historical,
                    "manifest_reference": {"container_sha256": container_sha, "member": manifest_name,
                        "manifest_sha256": sha(members[manifest_name]), "declared_sha256": row["sha256"],
                        "declared_bytes": row["bytes"]},
                    "custody": {"container_sha256": container_sha, "member": name,
                        "outer_sha256": sha(raw), "nested_member": nested_name if historical else None},
                    "destination": "EXISTING_PROJECT_LAYER_" + layer,
                    "target_folder_id": targets[layer]["id"], "target_metadata": targets[layer],
                    "target_binding_status": "OBSERVED_EXISTING_LAYER_TARGET_NOT_WRITE_AUTHORITY",
                    "status": "PENDING_SAFETY_REVIEW" if safety else "PENDING_PUBLICATION_REVIEW",
                    "why": "HISTORICAL_SAFETY_HOLD_NO_ALTERNATE_TRANSFER" if safety else
                           "MAIN_NO_GOOGLE_WRITES_THIS_TURN;CONTENT_REVIEW_REQUIRED",
                    "direct_safety_rejection_reported": source_state == "UPLOAD_BLOCKED_OPENAI_SAFETY",
                    "transfer_allowed": False, "canonical": False, "verified_03": False,
                    "task_execute_allowed": False,
                    "destination_receipts": {target: {"uploaded": False, "readback_verified": False,
                        "target_folder_id": targets[layer]["id"] if target == "GoogleDrive" else None,
                        "status": "NO_TARGET_RECEIPT_FOR_THIS_ITEM"} for target in TARGETS}}
            items.append(item)
        observations.extend({"container_sha256": container_sha, "member": name,
                             "bytes": len(body), "sha256": sha(body),
                             "role": "MANIFEST_CUSTODY_ONLY_NOT_UPLOAD_ITEM" if name == manifest_name else
                                     "NESTED_ARCHIVE_CUSTODY_ONLY" if name == nested_name and not historical else "PAYLOAD"}
                            for name, body in sorted(members.items()))
    need(len({x["item_id"] for x in items}) == len(items), "DUPLICATE_CONTENT_LINEAGE_REVIEW_REQUIRED")
    return {"schema": "qf_pending_transfer_inventory_v1", "mission": MISSION,
            "record_id": top["record_id"], "role": "DERIVED_MANIFEST_NOT_RUNTIME_QUEUE_OR_LEDGER",
            "status": "LOCAL_RECONCILIATION_ONLY", "canonical": False, "transfer_allowed": False,
            "outer_archive": {"sha256": sha(raw), "bytes": len(raw),
                "status": "PENDING_SAFETY_REVIEW_CONTAINS_HELD_HISTORICAL_CONTENT"},
            "historical_archive": {"sha256": sha(nested_raw), "bytes": len(nested_raw), "member": nested_name,
                "knowledge_layer": "01", "status": "PENDING_SAFETY_REVIEW", "transfer_allowed": False},
            "observed_layer_targets": targets,
            "verified_03_promotion_authorized": False,
            "pending_transfer_items": sorted(items, key=lambda x:x["item_id"]),
            "archive_member_inventory": observations,
            "counts": {"outer_members": len(outer), "nested_members": len(inner),
                       "declared_payloads_verified": len(items), "nested_payloads_verified": len(old_rows),
                       "direct_rejections_reported": sum(x["direct_safety_rejection_reported"] for x in items)},
            "historical_gaps": [{k:g.get(k) for k in ("state", "recovery_state", "recovery_file")}
                                for g in old.get("historical_gaps", [])],
            "reconciliation": {"reuse": "existing continuity.pending_transfer_items and cloud-reference via Main reference only",
                "auto_upload_consumer": None, "new_queue": False, "recursive_receipt_backup": False,
                "success_requires": "exact destination + original bytes/hash + target readback; no current permission inferred",
                "historical_hold_lift": "NOT_IMPLEMENTED; actual new safety/permission condition and review required"}}


if __name__ == "__main__":
    home = Path(__file__).resolve().parent
    source = home.parent / "intake/OWNER_PACKAGE.zip"
    need(source.resolve() == source.absolute() and source.is_file(), "LOCAL_SOURCE_NOT_REGULAR")
    receipt = home.parent / "publication/target-folders.json"
    need(receipt.resolve() == receipt.absolute() and receipt.is_file(), "TARGET_RECEIPT_NOT_REGULAR")
    result = inventory(source.read_bytes(), receipt.read_bytes())
    data = encoded(result)
    output = home / "pending-transfer-manifest.json"
    if output.exists():
        need(output.read_bytes() == data, "FROZEN_MANIFEST_CONFLICT")
    else:
        with output.open("xb") as stream:
            stream.write(data)
    print(json.dumps({"output": str(output), "sha256": sha(data), "counts": result["counts"],
                      "network_calls": 0, "production_writes": 0}))
