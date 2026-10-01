"""One-shot existing-index publication and scoped Mac readback. No Drive client."""

import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
HUB = Path("/opt/quant-fabric")
BASE = HUB / "04_reports" / MISSION
PRIOR = "knowledge-closure-20260913-continuation"
TARGET = "knowledge-closure-20260913-operating"
ROLES = {"source_record": "source-reference.json", "coordination": "coordination.json", "google_upload": "cloud-reference.json"}
HEADER = b"<!-- quant-handoff "
SECTION = "## \u77e5\u8bc6\u4ea4\u4ed8\u56db\u6bb5".encode()
FOOTER = b"\n## Offline Return Reconciliation"
MAX = 8 * 1024 * 1024


class Error(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise Error(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode()


def parse(raw):
    def pairs(items):
        out = {}
        for key, value in items:
            require(key not in out, "DUPLICATE_JSON_KEY")
            out[key] = value
        return out
    require(len(raw) <= MAX, "INPUT_BOUND")
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(Error("NONFINITE_JSON")))


def stamp(value):
    require(isinstance(value, str), "TIMESTAMP_REQUIRED")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(dt.tzinfo is not None, "TIMEZONE_REQUIRED")
    return dt.astimezone(timezone.utc)


def read(path, expected=None, limit=MAX):
    path = Path(path).absolute()
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= limit, "PLAIN_BOUNDED_FILE_REQUIRED")
    with path.open("rb") as handle:
        raw = handle.read(limit + 1)
    require(len(raw) <= limit, "INPUT_BOUND")
    if expected is not None:
        require(type(expected) is str and re.fullmatch("[0-9a-f]{64}", expected) is not None, "SHA_REQUIRED")
        require(sha(raw) == expected, "HASH_MISMATCH:" + path.name)
    return raw


def reference(root, ref):
    require(type(ref) is dict and set(ref) == {"path", "sha256"}, "EXACT_REFERENCE_REQUIRED")
    path = root / ref["path"]
    require(".." not in Path(ref["path"]).parts and path.resolve().is_relative_to(root.resolve()), "REFERENCE_SCOPE")
    return read(path, ref["sha256"])


def immutable(path, raw):
    require(path.parent.resolve() == path.parent.absolute() and not path.is_symlink(), "OUTPUT_SCOPE")
    if path.exists():
        require(read(path) == raw, "IMMUTABLE_RECORD_CONFLICT:" + path.name)
        return
    fd, temporary = tempfile.mkstemp(prefix=".knowledge-stage-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        os.link(temporary, path)
    finally:
        os.unlink(temporary)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def metadata(raw):
    first = raw.split(b"\n", 1)[0]
    require(first.startswith(HEADER) and first.endswith(b" -->"), "HANDOFF_HEADER")
    meta = parse(first[len(HEADER):-4])
    require(meta.get("mission") == MISSION and meta.get("schema") == "quant-knowledge-publication/v1"
            and meta.get("canonical") is False and type(meta.get("revision")) is int
            and meta["revision"] > 0, "HANDOFF_IDENTITY")
    return meta


def owned_section(raw):
    lines = raw.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.startswith(SECTION)]
    require(len(starts) == 1, "OWNED_SECTION_NOT_UNIQUE")
    start = starts[0]
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith((b"## ", b"# "))), len(lines))
    return b"".join(lines[start:end])


def build_records(root, request):
    require(request.get("schema") == "qf_operating_knowledge_request_v1" and request.get("mission") == MISSION,
            "REQUEST_IDENTITY")
    stamp(request["recorded_at"])
    require(set(request["records"]) == set(ROLES), "THREE_ROLE_RECEIPTS_REQUIRED")
    frozen = parse(reference(root, request["frozen_receipt"]))
    require(frozen.get("acceptance_consumed") is not True, "ACCEPTANCE_ADVANCED_RECONCILE_FIRST")
    manifest = frozen["manifest"]
    reference(root, {k: manifest[k] for k in ("path", "sha256")})
    records = {role: parse(reference(root, ref)) for role, ref in request["records"].items()}
    source, coordination, cloud = (records[r] for r in ROLES)
    require(source.get("mission") == coordination.get("mission") == MISSION, "RECEIPT_MISSION")
    reference(root, {"path": source["source_path"], "sha256": source["source_sha256"]})
    require(coordination.get("frozen_manifest") == manifest and coordination.get("canonical_acceptance") is False
            and coordination.get("whole_mission_complete") is False, "FROZEN_PENDING_COORDINATION_REQUIRED")
    require(coordination.get("qualified_review_claimed") is False, "REVIEW_CLAIM_NOT_PROVEN_HERE")
    require(bool(coordination.get("next_receiver")), "NEXT_RECEIVER_REQUIRED")
    uploaded = reference(root, request["uploaded_content"])
    downloaded = reference(root, request["google_readback_content"])
    require(uploaded == downloaded and cloud.get("sha256") == sha(uploaded)
            and type(cloud.get("bytes")) is int and cloud["bytes"] == len(uploaded)
            and cloud.get("full_utf8_readback") is True and bool(cloud.get("file_id")), "SESSION_UPLOAD_READBACK_MISMATCH")
    downloaded.decode("utf-8")
    preflight = parse(reference(root, request["native_preflight"]))
    native = preflight.get("Google_preflight", preflight)
    require(native.get("background_auth_verified") is False and isinstance(native.get("status"), str),
            "NATIVE_AUTH_CHANGED_RECONCILE_FIRST")
    cloud = dict(cloud, mission=MISSION, session_upload_verified=True,
                 unattended_hub_publication=False, native_preflight=request["native_preflight"],
                 native_status=native["status"], final_readback_receipt=TARGET + "/final-publication-receipt.json")
    coordination = dict(coordination, formal_acceptance="PENDING_NOT_CREATED_BY_PUBLICATION",
                        google_session_upload=True, google_unattended=False,
                        final_publication_receipt=TARGET + "/final-publication-receipt.json",
                        mac_receiver="EXISTING_900_SECOND_PULL_AFTER_HUB_PUBLICATION",
                        no_sop_change=True, no_new_scheduler=True)
    records.update(coordination=coordination, google_upload=cloud)
    outputs = {ROLES[role]: encode(body) for role, body in records.items()}
    require(all(len(raw) <= 65536 for raw in outputs.values()), "ROLE_RECORD_BOUND")
    return outputs


def index_target(before, outputs, recorded_at):
    index = parse(before)
    require(index.get("schema") == "mission-knowledge-index/v1" and index.get("mission") == MISSION
            and type(index.get("entries")) is list and len(index["entries"]) <= 32, "INDEX_IDENTITY")
    entries = index["entries"]
    require(all(type(e) is dict for e in entries) and len({e["role"] for e in entries}) == len(entries), "DUPLICATE_INDEX_ROLE")
    by_role = {e["role"]: e for e in entries}
    for role, name in ROLES.items():
        require(by_role.get(role, {}).get("path") == PRIOR + "/" + name, "PRIOR_ROLE_CHANGED:" + role)
        by_role[role] = {"role": role, "path": TARGET + "/" + name,
                         "sha256": sha(outputs[name]), "recorded_at": recorded_at}
    return dict(index, entries=[by_role[e["role"]] for e in entries])


def advance_index(root, request, writer, observer, now, fault=lambda _: None):
    """Caller supplies the existing pinned writer and observer. No network here."""
    root = Path(root).absolute()
    require(Path(writer.INDEX).absolute() == root / "knowledge/delivery-checkpoint.json"
            and Path(writer.LOCK).absolute() == root / "knowledge/runtime/delivery-checkpoint.lock", "WRITER_SCOPE")
    outputs = build_records(root, request)
    out = root / TARGET
    require(out.resolve() == out and writer.LOCK.parent.resolve() == writer.LOCK.parent, "PUBLICATION_PATH_SCOPE")
    fd = os.open(writer.LOCK, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Error("EXISTING_WRITER_BUSY") from None
        current = read(writer.INDEX, limit=65536)
        preimage = out / "index-preimage.json"
        before = read(preimage, request["index_before_sha256"], 65536) if preimage.exists() else current
        require(sha(before) == request["index_before_sha256"], "INDEX_CAS_CONFLICT")
        target = index_target(before, outputs, request["recorded_at"])
        is_target = parse(current) == target
        require(sha(current) == request["index_before_sha256"] or is_target, "INDEX_CAS_CONFLICT")
        # Only after CAS succeeds may this transaction create its owned records.
        out.mkdir(exist_ok=True)
        immutable(out / "request.json", encode(request))
        immutable(preimage, before)
        for name, raw in outputs.items():
            immutable(out / name, raw)
        for entry in target["entries"]:
            writer.validate_entry(entry)
        if not is_target:
            fault("before_index")
            writer.atomic_json(writer.INDEX, target)
            fault("after_index")
        require(parse(read(writer.INDEX)) == target, "INDEX_READBACK_FAILED")
    finally:
        os.close(fd)
    index_sha = sha(read(writer.INDEX))
    receipt_path = out / "index-publication-receipt.json"
    if receipt_path.exists():
        saved = parse(read(receipt_path))
        require(saved["request_sha256"] == sha(encode(request)) and saved["index_after_sha256"] == index_sha,
                "RECEIPT_INDEX_CONFLICT")
        return dict(saved, invocation="DEDUP_NOOP_PREVIOUS_PUBLICATION")
    try:
        result = observer()
        require(result.get("status") in {"UPDATED", "DEDUP_NOOP"} and result.get("readback_verified") is True
                and result.get("canonical") is False, "OBSERVER_NOT_PUBLISHED")
        document = read(root / "knowledge/latest_handoff.md", limit=65536)
        meta = metadata(document)
        require(meta["revision"] == result["revision"] and sha(document) == result["sha256"], "PROJECTION_ADVANCED_RETRY_READBACK")
        section = owned_section(document)
        for role, name in ROLES.items():
            require(section.count((TARGET + "/" + name).encode()) == 1
                    and section.count(sha(outputs[name]).encode()) == 1, "PROJECTED_OWNED_REFERENCE_MISMATCH")
        require(sha(read(writer.INDEX)) == index_sha, "INDEX_ADVANCED_DURING_OBSERVER")
    except Exception as exc:
        gap = {"status": "INDEX_COMMITTED_PROJECTION_PENDING", "index_after_sha256": index_sha,
               "request_sha256": sha(encode(request)), "error": type(exc).__name__,
               "at": now(), "retry": "SAME_REQUEST_EXISTING_OBSERVER_ONLY_NO_REWRITE"}
        immutable(out / ("projection-attempt-" + sha(encode(gap)) + ".json"), encode(gap))
        return gap
    receipt = {"schema": "qf_operating_knowledge_index_receipt_v1", "mission": MISSION,
        "status": "INDEX_AND_HUB_PROJECTION_READBACK", "at": now(), "request_sha256": sha(encode(request)),
        "index_before_sha256": sha(before), "index_after_sha256": index_sha,
        "projection": result, "owned_section_sha256": sha(section),
        "source_records": [{"role": role, "path": TARGET + "/" + name, "sha256": sha(outputs[name])} for role, name in ROLES.items()],
        "google_session_upload_verified": True, "google_unattended": False,
        "mac_mirror": "AWAIT_EXISTING_900_SECOND_RECEIVER", "formal_acceptance": "PENDING",
        "canonical_acceptance_created": False, "new_scheduler": False}
    immutable(receipt_path, encode(receipt))
    return receipt


def verify_mac(publication, hub_document, note, state, last, expected_footer):
    """Verify the owned source slice and footer, not equality of whole Markdown."""
    require(publication["status"] == "INDEX_AND_HUB_PROJECTION_READBACK", "HUB_PUBLICATION_REQUIRED_FIRST")
    require(last.get("hub_sync_verified") is True and last.get("status") in {"UPDATED", "UNCHANGED"}, "MAC_NOT_VERIFIED")
    require(stamp(last["checked_at"]) >= stamp(publication["at"]), "MAC_RECEIPT_PREDATES_PUBLICATION")
    require(state.get("mission") == MISSION and state.get("entry_sha256") == sha(note), "MAC_MANAGED_ENTRY_HASH")
    require(note.startswith(("<!-- managed quant handoff mirror: " + MISSION + " -->\n").encode())
            and note.count(HEADER) == 1 and note.count(FOOTER) == 1, "MAC_OWNED_BOUNDARIES")
    source_start, footer_start = note.index(HEADER), note.index(FOOTER)
    require(source_start < footer_start and note[footer_start:] == expected_footer, "MAC_FOOTER_RECONSTRUCTION")
    source = note[source_start:footer_start]
    meta = metadata(source)
    require(sha(source) == state.get("remote_sha256")
            and meta["revision"] == state.get("remote_revision"), "MAC_SOURCE_IDENTITY")
    if last["status"] == "UNCHANGED":
        # The existing receiver validates the remote checkpoint but omits pins
        # from UNCHANGED last-run receipts. Require its persisted fresh check.
        require(last.get("transferred_bytes") == 0
                and stamp(state["last_verified_check"]) >= stamp(last["checked_at"]),
                "MAC_UNCHANGED_CHECKPOINT_PROOF")
        require(all(key not in last or last[key] == state.get(key)
                    for key in ("remote_sha256", "remote_revision")), "MAC_SOURCE_IDENTITY")
    else:
        require(sha(source) == last.get("remote_sha256")
                and meta["revision"] == last.get("remote_revision"), "MAC_SOURCE_IDENTITY")
    require(sha(owned_section(source)) == publication["owned_section_sha256"] == sha(owned_section(hub_document)),
            "MAC_OWNED_SECTION_MISMATCH")
    return {"schema": "qf_operating_mac_owned_readback_v1", "mission": MISSION,
            "status": "VERIFIED_OWNED_SECTION_AND_FOOTER", "entry_sha256": sha(note),
            "source_sha256": sha(source), "revision": meta["revision"],
            "owned_section_sha256": publication["owned_section_sha256"],
            "last_checked_at": last["checked_at"], "hub_publication_at": publication["at"],
            "existing_receiver_interval_seconds": 900, "whole_markdown_equality_required": False,
            "google_unattended_proven": False, "canonical_acceptance": False}


def load_module(path, expected, name):
    read(path, expected)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def finalize_receipts(root, refs, checked_at):
    """Consume Main's existing cloud/Mac readbacks, not perform their transports."""
    root = Path(root).absolute()
    stamp(checked_at)
    publication = parse(reference(root, refs["hub_publication"]))
    mac = parse(reference(root, refs["mac_readback"]))
    cloud = parse(reference(root, refs["google_summary_receipt"]))
    content = reference(root, refs["google_summary_content"])
    meta = metadata(content)
    require(publication["status"] == "INDEX_AND_HUB_PROJECTION_READBACK"
            and mac["status"] == "VERIFIED_OWNED_SECTION_AND_FOOTER", "DESTINATION_RECEIPT_STATE")
    require(cloud.get("full_utf8_readback") is True and cloud.get("sha256") == sha(content)
            and cloud.get("revision") == meta["revision"] and bool(cloud.get("file_id")), "GOOGLE_SUMMARY_READBACK")
    require(publication["owned_section_sha256"] == mac["owned_section_sha256"] == sha(owned_section(content)),
            "DESTINATION_OWNED_SCOPE_MISMATCH")
    require(stamp(mac["last_checked_at"]) >= stamp(publication["at"]), "MAC_RECEIPT_PREDATES_PUBLICATION")
    index = parse(read(root / "knowledge/delivery-checkpoint.json", limit=65536))
    records = {}
    for ref in publication["source_records"]:
        matches = [e for e in index["entries"] if e["role"] == ref["role"]]
        require(len(matches) == 1 and all(matches[0][k] == ref[k] for k in ("path", "sha256")), "CURRENT_OWNED_INDEX_CHANGED")
        records[ref["role"]] = parse(reference(root, {k: ref[k] for k in ("path", "sha256")}))
    require(records["coordination"]["canonical_acceptance"] is False, "ACCEPTANCE_STATE_CHANGED")
    result = {"schema": "qf_operating_knowledge_final_receipt_v1", "mission": MISSION, "at": checked_at,
        "source_record": publication["source_records"], "Hub_projection": refs["hub_publication"],
        "Google_session_package": records["google_upload"],
        "Google_session_summary": {"receipt": refs["google_summary_receipt"], "content": refs["google_summary_content"]},
        "Google_unattended": {"verified": False, "native_status": records["google_upload"]["native_status"]},
        "Mac_actual_owned_readback": refs["mac_readback"], "owned_section_sha256": publication["owned_section_sha256"],
        "acceptance": "PENDING_NO_BUILDER_ACCEPTANCE_CREATED", "whole_mission_complete": False,
        "next_receiver": records["coordination"]["next_receiver"], "new_scheduler": False,
        "cloud_calls_performed_by_this_finalizer": 0, "mac_pull_started_by_this_finalizer": False,
        "mac_index_role": "Retained historical role; current coordination links this final receipt without a hash/index feedback loop."}
    immutable(root / TARGET / "final-publication-receipt.json", encode(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--request-sha256", required=True)
    parser.add_argument("--apply-index", action="store_true")
    args = parser.parse_args()
    request = parse(read(args.request, args.request_sha256, 65536))
    root = args.root.absolute()
    if not args.apply_index:
        outputs = build_records(root, request)
        before = read(root / "knowledge/delivery-checkpoint.json", request["index_before_sha256"], 65536)
        target = index_target(before, outputs, request["recorded_at"])
        print(json.dumps({"status": "READ_ONLY_PLAN", "records": {k: sha(v) for k, v in outputs.items()},
                          "target": target, "writes": 0, "Drive_calls": 0}))
        return 0
    # Executed only by Main's later authorized Hub invocation, never during local preparation.
    require(root == BASE, "HUB_MISSION_SCOPE_REQUIRED")
    import socket
    import urllib.request
    require(socket.gethostname() == "cloud-hub-01", "HUB_HOST_IDENTITY")
    for key, value in {"instance-id": "i-j6c5p1lit9c8w4oq4wlr", "region-id": "cn-hongkong", "eipv4": "47.239.19.85"}.items():
        with urllib.request.urlopen("http://100.100.100.200/latest/meta-data/" + key, timeout=3) as response:
            require(response.read(256).decode().strip() == value, "HUB_INSTANCE_IDENTITY")
    writer_path = root / "offline-collaboration-20260911/existing_index_writer.py"
    writer = load_module(writer_path, request["writer_sha256"], "existing_index_writer")
    observer_path = HUB / "10_scripts/observer_knowledge_projection.py"
    read(observer_path, request["observer_sha256"])
    def observer():
        read(observer_path, request["observer_sha256"])
        proc = subprocess.run([sys.executable, "-B", str(observer_path), "--apply"], capture_output=True, timeout=30)
        require(proc.returncode == 0 and len(proc.stdout) <= 65536, "OBSERVER_EXIT_FAILURE")
        return parse(proc.stdout)
    result = advance_index(root, request, writer, observer, lambda: datetime.now(timezone.utc).isoformat())
    print(json.dumps(result, sort_keys=True))
    return 3 if result["status"] == "INDEX_COMMITTED_PROJECTION_PENDING" else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (Error, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "FAILED_CLOSED", "error_type": type(exc).__name__,
                          "code": str(exc) if isinstance(exc, Error) else "INPUT_OR_IO_GAP"}))
        raise SystemExit(3)
