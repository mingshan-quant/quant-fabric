#!/usr/bin/env python3
"""Offline navigation/source-withdrawal contract. No business imports, network or writes."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
from urllib.parse import unquote, urlsplit

CURRENT_ID = "1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl"
SOP_ID = "1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m"
BASE = "ccf383ae72b81acd4e3eba7f6f269e0ced70914e"
ARCHIVE = "docs/archive/entry-pre-r19-ccf383ae72b8/ARCHIVE_SOURCE_PINS.json"
LEGACY_TEST_SHA = "e78e6fdf8dbd6ec25be53ebc7f0fa19aaae8574cdafcc7e631e088ce322c41d2"
ACTIVE_DOCS = (
    "README.md", "AGENTS.md", "CLAUDE.md", "ROLES_SCOREBOARD.md", "docs/CURRENT_STATE.md",
    "docs/ENGINEERING_CORE.md", "docs/HANDOFF.md", "docs/OPERATING_BOUNDARIES.md",
    "docs/REBUILD.md", "docs/VERSION_RELATIONSHIP.md",
    "docs/HISTORY.md", "docs/R25_RUN102_SOURCE_ARCHIVE.md", "docs/RELEASE_PROVENANCE_GAP_R19.md",
)

# One reviewed move set: source custody only, never new operating acceptance.
HISTORY_ARCHIVE_SHA = "40a9f4aa0c4fdb05c1d9f670e93628660d33cd5820f6c41209159723861ca048"
# Exact administrative withdrawal, not a new SOP release or cold-read receipt.
SOP220_WITHDRAWAL_SHA = "d769ada8d4e87740952a2dd2bdc521c34f0ac74db6eb530f6bfad9e52a56c3c4"
SOP220_OLD_PATHS = ("docs/sop/SOP-2.20-CORE-CANDIDATE.md",
                   "docs/sop/SOP-2.20-APPENDIX-CANDIDATE.md")
SOP220_ARCHIVE_PATHS = tuple("docs/archive/sop220-withdrawn-20261025/" + PurePosixPath(p).name
                           for p in SOP220_OLD_PATHS)


def source_file(root, name, bound=65536):
    rel = PurePosixPath(name)
    if rel.is_absolute() or any(p in ("", ".", "..") for p in name.split("/")):
        raise ValueError("unsafe_relative_path")
    path = root.joinpath(*rel.parts)
    if any(p.is_symlink() for p in (path, *path.parents) if p != root.parent):
        raise ValueError("symlink_not_allowed")
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("outside_root")
    st = path.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_size > bound:
        raise ValueError("regular_file_or_byte_bound")
    raw = path.read_bytes()
    if len(raw) != st.st_size:
        raise ValueError("changed_while_reading")
    return raw


def historical_sources(root, index):
    """Bind all eleven moved originals and the old author record, byte for byte.

    Historical bodies keep their original docs-root link context; current
    HISTORY supplies explicit reachable mappings. Only ACTIVE_DOCS are read as
    present navigation. The prior acceptance test/record is never reclassified.
    """
    archive = index.get("historical_document_archive")
    encoded = json.dumps(archive, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    if hashlib.sha256(encoded).hexdigest() != HISTORY_ARCHIVE_SHA:
        raise ValueError("history_archive_manifest_identity")
    rows = archive["frozen_entries"]
    if len(rows) != 11:
        raise ValueError("history_archive_cardinality")
    pins = []
    for row in rows:
        original = root / row["old_path"]
        if original.exists() or original.is_symlink():
            raise ValueError("historical_doc_still_at_current_root")
        raw = source_file(root, row["archive_path"])
        if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError("historical_document_identity")
        pins.append({"path": row["archive_path"], "bytes": len(raw),
                     "sha256": hashlib.sha256(raw).hexdigest()})
    record = archive["prior_author_validation"]
    raw = source_file(root, record["archive_path"])
    if len(raw) != record["bytes"] or hashlib.sha256(raw).hexdigest() != record["sha256"]:
        raise ValueError("historical_author_record_identity")
    pins.append({"path": record["archive_path"], "bytes": len(raw),
                 "sha256": hashlib.sha256(raw).hexdigest()})
    return pins


def withdrawn_sop220_sources(root, index):
    """Both exact originals must survive; old active paths must remain absent."""
    withdrawn = index.get("sop220_candidate")
    raw = json.dumps(withdrawn, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), allow_nan=False).encode("utf-8")
    if hashlib.sha256(raw).hexdigest() != SOP220_WITHDRAWAL_SHA:
        raise ValueError("withdrawn_sop220_manifest_identity")
    pins = []
    for row in withdrawn["frozen_entries"]:
        old = root / row["old_path"]
        if old.exists() or old.is_symlink():
            raise ValueError("withdrawn_sop220_still_at_active_path")
        body = source_file(root, row["archive_path"])
        if len(body) != row["bytes"] or hashlib.sha256(body).hexdigest() != row["sha256"]:
            raise ValueError("withdrawn_sop220_original_identity")
        pins.append({"path": row["archive_path"], "bytes": len(body),
                     "sha256": hashlib.sha256(body).hexdigest()})
    return pins


def withdrawn_sop220_reference_issues(root, name, text):
    """Archived source may be linked as history, never labelled current SOP."""
    issues = []
    for label, target in re.findall(r"\[([^\]]+)\]\(([^)]+)\)", text):
        # Markdown permits <URL>; query/fragment are not repository paths.
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1]
        if not target:
            continue
        if "://" in target:
            try:
                url = urlsplit(target)
                if url.scheme.lower() not in ("http", "https") or url.hostname != "github.com":
                    continue
                decoded_path = unquote(url.path, encoding="utf-8", errors="strict")
            except (ValueError, UnicodeError):
                issues.append("withdrawn_sop220_invalid_url:" + name)
                continue
            own_repo = re.fullmatch(r"/aba415319ming/quant-fabric/(?:blob|raw)/(.+)", decoded_path)
            if not own_repo:
                continue
            # Refs may contain '/'; only these exact retired source paths matter.
            relative = next((p for p in (*SOP220_OLD_PATHS, *SOP220_ARCHIVE_PATHS)
                             if own_repo[1].endswith("/" + p)), "")
        else:
            target = target.split("#", 1)[0]
            if not target:
                continue
            resolved = ((root / name).parent / target).resolve()
            if not resolved.is_relative_to(root.resolve()):
                continue  # The general navigation check reports the boundary.
            relative = str(resolved.relative_to(root.resolve()))
        if relative in SOP220_OLD_PATHS:
            issues.append("withdrawn_sop220_active_reference:" + name)
        if relative in SOP220_ARCHIVE_PATHS and (not re.search(r"历史|撤回|未采用", label)
                or re.search(r"现役|现行|已采用|已发布|正式SOP", label)):
            issues.append("withdrawn_sop220_promoted_reference:" + name)
    return issues


def utc(value):
    if not isinstance(value, str):
        raise ValueError("missing_utc")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset().total_seconds() != 0:
        raise ValueError("utc_offset_required")
    return parsed.astimezone(timezone.utc)


def projection_freshness(projection, current_source):
    """Only dynamic projections compare source-cut time with the same authority."""
    if projection.get("kind") == "static_tag":
        if not re.fullmatch(r"[0-9a-f]{40}", projection.get("source_commit", "")):
            raise ValueError("static_commit_required")
        return {"status": "STATIC_TAG_NOT_COMPARED_WITH_CURRENT_CLOCK"}
    if projection.get("kind") != "dynamic_projection":
        raise ValueError("unknown_projection_kind")
    if (projection.get("authority_file_id") != CURRENT_ID
            or current_source.get("authority_file_id") != CURRENT_ID):
        raise ValueError("different_current_authority")
    for obj in (projection, current_source):
        if not re.fullmatch(r"[0-9a-f]{64}", obj.get("source_sha256", "")):
            raise ValueError("source_digest_required")
    lag = (utc(current_source.get("source_observed_utc"))
           - utc(projection.get("source_observed_utc"))).total_seconds()
    if lag < 0:
        raise ValueError("projection_ahead_of_authority")
    return {"status": "ALERT_STALE_OVER_2H" if lag > 7200 else "WITHIN_2H",
            "lag_seconds": lag, "authority_file_id": CURRENT_ID}


def validate(root, check_record=True):
    root = root.resolve()
    issues, pins, link_count = [], [], 0
    texts = {}
    for name in ACTIVE_DOCS:
        raw = source_file(root, name)
        if raw.startswith(b"\xef\xbb\xbf"):
            issues.append("utf8_bom:" + name)
        text = raw.decode("utf-8")
        texts[name] = text
        issues.extend(withdrawn_sop220_reference_issues(root, name, text))
        pins.append({"path": name, "bytes": len(raw),
                     "sha256": hashlib.sha256(raw).hexdigest()})
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
            if "://" in target or target.startswith("#"):
                continue
            target = target.split("#", 1)[0]
            path = (root / name).parent / target
            if not path.resolve().is_relative_to(root) or not path.is_file():
                issues.append("local_link_target:" + name + ":" + target)
            link_count += 1
    limits = {"AGENTS.md": (2048, None), "CLAUDE.md": (2048, None),
              "ROLES_SCOREBOARD.md": (6000, None),
              "docs/CURRENT_STATE.md": (1024, None),
              "docs/ENGINEERING_CORE.md": (2048, None)}
    for name, (byte_cap, line_cap) in limits.items():
        raw = source_file(root, name)
        if len(raw) > byte_cap or (line_cap and len(raw.splitlines()) > line_cap):
            issues.append("entry_budget:" + name)
    for name in ("README.md", "AGENTS.md", "CLAUDE.md"):
        if CURRENT_ID not in texts[name] or SOP_ID not in texts[name]:
            issues.append("fixed_authority_missing:" + name)
    state = texts["docs/CURRENT_STATE.md"]
    if CURRENT_ID not in state or BASE not in state:
        issues.append("current_state_pointer_or_source_base")
    if any(s in state for s in ("current_task=", "heartbeat_ok=", "研究0B")):
        issues.append("dynamic_operating_body_in_static_pointer")
    legacy = source_file(root, "tests/test_current_entry.py")
    legacy_unchanged = hashlib.sha256(legacy).hexdigest() == LEGACY_TEST_SHA
    if not legacy_unchanged:
        issues.append("historical_acceptance_test_changed")
    archive = json.loads(source_file(root, ARCHIVE))
    if archive.get("base_commit") != BASE or len(archive.get("frozen_entries", [])) != 13:
        issues.append("archive_source_binding")
    for row in archive.get("frozen_entries", []):
        raw = source_file(root, row["archive_path"])
        if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
            issues.append("archive_identity:" + row["old_path"])
    index = json.loads(source_file(root, "docs/ENTRY_SOURCE_INDEX.json"))
    if (index.get("base_main_commit") != BASE
            or index.get("authority", {}).get("current_file_id") != CURRENT_ID
            or index.get("authority", {}).get("sop_file_id") != SOP_ID
            or index.get("sop220_candidate", {}).get("adopted") is not False):
        issues.append("source_index_contract")
    pins.extend(historical_sources(root, index))
    pins.extend(withdrawn_sop220_sources(root, index))
    sop = source_file(root, "docs/sop/OPERATING_PROFILE_SOP-2.19.md")
    if (len(sop) != 52295 or hashlib.sha256(sop).hexdigest()
            != "dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9"):
        issues.append("actual_SOP219_execution_copy_drift")
    for name in ("docs/ENTRY_SOURCE_INDEX.json", ARCHIVE,
                 "tools/validate_current_entry.py", "tests/test_entry_contract.py",
                 ".github/workflows/entry-contract.yml"):
        raw = source_file(root, name)
        pins.append({"path": name, "bytes": len(raw),
                     "sha256": hashlib.sha256(raw).hexdigest()})
    if check_record:
        record = json.loads(source_file(root, "docs/DOCS_ENTRY_VALIDATION.json"))
        expected = {r["path"]: (r["bytes"], r["sha256"]) for r in record.get("files", [])}
        actual = {r["path"]: (r["bytes"], r["sha256"]) for r in pins}
        if expected != actual or record.get("source_base_commit") != BASE:
            issues.append("author_validation_pin_record_drift")
    return {"schema": "qf.r19-entry-author-validation.v1", "ok": not issues,
            "issues": issues, "local_link_targets_checked": link_count,
            "files": pins, "source_base_commit": BASE,
            "scope": "offline_navigation_and_candidate_only",
            "historical_test_bytes_unchanged": legacy_unchanged,
            "historical_tests_reclassified_as_current_acceptance": False,
            "historical_source_documents": 11,
            "historical_source_bytes_preserved": True,
            "historical_author_record_preserved": True,
            "cold_reads_accepted": 0, "SOP220_adopted": False,
            "SOP220_candidate_state": "WITHDRAWN", "withdrawn_SOP220_originals_preserved": True,
            "runtime_calls": 0, "network_calls": 0, "production_writes": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--projection", type=Path)
    parser.add_argument("--current-source", type=Path)
    args = parser.parse_args()
    if bool(args.projection) != bool(args.current_source):
        parser.error("projection_and_current_source_required_together")
    try:
        result = validate(args.root)
        if args.projection:
            # Explicit public metadata files only; never a live config or secret reader.
            for path in (args.projection, args.current_source):
                if path.is_symlink() or path.stat().st_size > 8192:
                    raise ValueError("projection_metadata_bound")
            result["dynamic_projection"] = projection_freshness(
                json.loads(args.projection.read_bytes()),
                json.loads(args.current_source.read_bytes()))
            if result["dynamic_projection"]["status"] == "ALERT_STALE_OVER_2H":
                result["ok"] = False
                result["issues"].append("dynamic_projection_stale_over_2h")
    except (OSError, ValueError, UnicodeError, TypeError, KeyError) as exc:
        # No original file content or secret-bearing traceback in normal output.
        result = {"ok": False, "issues": ["entry_contract_error"],
                  "error_type": type(exc).__name__}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
