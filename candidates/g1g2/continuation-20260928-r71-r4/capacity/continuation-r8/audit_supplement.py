"""Offline diagnostics, not a guard, semantic policy, or deletion permission.

Reuses the pinned D74 decoder and D73 veto. The wider diagnostic walk does NOT
raise the production engine's node budget or qualify an edge. All APIs consume
provided bytes/records; none search for files, contact Hub, or mutate originals.
"""
import hashlib
import importlib.util
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECTOR_SHA = "b55fa1258d1befcb85190a33253b2c23d23cbdcfd234328a672ff652c14c0e0c"
source = HERE.parent / "project_cache_summary.py"
if hashlib.sha256(source.read_bytes()).hexdigest() != PROJECTOR_SHA:
    raise ValueError("projector_pin_changed")
spec = importlib.util.spec_from_file_location("r8_pinned_projector", source)
projector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(projector)


def diagnostic_json(raw, engine_raw, children=(), max_nodes=600000):
    """Full, bounded diagnostics on supplied bytes; no sampling or trust creation."""
    engine = projector.audit_functions(engine_raw)
    result = {"sha256": projector.sha(raw), "bytes": len(raw),
              "audit_only_qualified": False, "qualified_edges": [],
              "complete_diagnostic": False, "production_veto": "NOT_TESTED"}
    if len(raw) > projector.JSON_PARSE_LIMIT:
        return dict(result, status="UNKNOWN_BYTE_BUDGET")
    if not 1 <= max_nodes <= 600000 or len(children) > 16:
        raise ValueError("diagnostic_bounds")
    try:
        value = projector.decode(raw)
    except UnicodeDecodeError as exc:
        return dict(result, status="INVALID_UTF8", byte_offset=exc.start,
                    byte_end=exc.end, raw_bytes_preserved=True)
    except (ValueError, RecursionError) as exc:
        return dict(result, status="JSON_REJECTED", error_type=type(exc).__name__)
    try:
        engine["_audit_only"](value)
        result["production_veto"] = "PASSED_NOT_SEMANTIC_REVIEW"
    except ValueError as exc:
        result["production_veto"] = str(exc)
    try:
        tree = projector.nodes(value, max_nodes, 128)
    except ValueError:
        return dict(result, status="UNKNOWN_NODE_OR_DEPTH_BUDGET")
    markers, mentions = [], []
    marker_count = mention_count = 0
    for pointer, item in tree:
        if isinstance(item, float) and not math.isfinite(item):
            return dict(result, status="JSON_REJECTED_NONFINITE_NUMBER")
        if isinstance(item, dict):
            for key in item:
                if engine["FORBIDDEN_KEY"].search(key.lower()):
                    marker_count += 1
                    if len(markers) < 32:
                        markers.append({"pointer": pointer + "/" + key.replace("~", "~0").replace("/", "~1"),
                                        "kind": "CONTROL_OR_RECOVERY_KEY"})
        if isinstance(item, str):
            if engine["CODE_VALUE"].search(item) or engine["FORBIDDEN_KEY"].search(item.lower()):
                marker_count += 1
                if len(markers) < 32:
                    markers.append({"pointer": pointer, "kind": "CONTROL_OR_RECOVERY_VALUE"})
            for child in children:
                if child in item:
                    mention_count += 1
                    if len(mentions) < 32:
                        mentions.append({"pointer": pointer, "child": child,
                                         "match": "EXACT" if item == child else "LITERAL_NOT_READ_PROOF"})
    return dict(result, status="COMPLETE_DIAGNOSTIC_NOT_READER_PROOF", complete_diagnostic=True,
                nodes=len(tree), markers=markers, marker_count=marker_count,
                mentions=mentions, mention_count=mention_count,
                locations_complete=marker_count <= 32 and mention_count <= 32)


def link_accounting(records):
    """Provided exact selected regular-file names; no inode/alias discovery.

    Equality with nlink is only a potential allocation estimate. Open references,
    shared extents, directories and archive overhead are deliberately uncredited.
    Missing/inconsistent identities fail closed for the entire calculation.
    """
    fields = ("dev", "ino", "nlink", "blocks", "size", "ctime_ns", "mtime_ns", "sha256")
    groups, names = {}, set()
    for row in records:
        path = row["path"]
        if (not isinstance(path, str) or not Path(path).is_absolute()
                or ".." in Path(path).parts or str(Path(path)) != path or path in names):
            raise ValueError("duplicate_or_noncanonical_selected_name")
        names.add(path)
        if any(type(row[key]) is not int or row[key] < 0 for key in fields[:-1]):
            raise ValueError("invalid_inode_metadata")
        if row["nlink"] < 1 or not isinstance(row["sha256"], str) or not projector.PIN.fullmatch(row["sha256"]):
            raise ValueError("incomplete_inode_identity")
        for key in ("regular_file", "protected", "read_required"):
            if type(row.get(key)) is not bool:
                raise ValueError("explicit_identity_and_protection_required")
        if not row["regular_file"]:
            raise ValueError("regular_file_only")
        key = (row["dev"], row["ino"])
        group = groups.setdefault(key, {"identity": tuple(row[f] for f in fields), "rows": []})
        if group["identity"] != tuple(row[f] for f in fields):
            raise ValueError("inode_identity_drift")
        group["rows"].append(row)
    results, potential = [], 0
    for key, group in sorted(groups.items()):
        rows = group["rows"]
        nlink, blocks = rows[0]["nlink"], rows[0]["blocks"]
        if len(rows) > nlink:
            raise ValueError("selected_names_exceed_nlink")
        protected = any(r["protected"] or r["read_required"] for r in rows)
        credit = blocks * 512 if len(rows) == nlink and not protected else 0
        potential += credit
        results.append({"dev": key[0], "ino": key[1], "selected_names": len(rows), "nlink": nlink,
                        "unselected_link_count": nlink - len(rows), "potential_allocated_bytes": credit,
                        "protected_or_read_required": protected})
    return {"inodes": results, "potential_allocated_bytes": potential, "actual_released_bytes": None,
            "semantics": "UPPER_ESTIMATE_BEFORE_OPEN_REFERENCE_SHARING_ARCHIVE_DEDUCTIONS",
            "deletion_authorized": False}


def history_locator(path, expected_sha256, raw):
    """Byte identity remains useful even for invalid UTF-8; no content repair."""
    if not Path(path).is_absolute() or ".." in Path(path).parts:
        raise ValueError("absolute_historical_path_required")
    if not isinstance(expected_sha256, str) or not projector.PIN.fullmatch(expected_sha256):
        raise ValueError("full_historical_pin_required")
    observed = projector.sha(raw)
    return {"original_path": path, "expected_sha256": expected_sha256,
            "observed_sha256": observed, "bytes": len(raw),
            "status": "SUPPLIED_BYTES_MATCH_HISTORICAL_PIN" if observed == expected_sha256 else "HASH_MISMATCH",
            "original_path_opened": False,
            "restore_qualified": False, "deletion_authorized": False}


def capacity_gap(used, available, upper_estimate):
    if any(type(x) is not int or x < 0 for x in (used, available, upper_estimate)):
        raise ValueError("nonnegative_integer_bytes_required")
    denominator = used + available
    if denominator == 0:
        raise ValueError("nonzero_same_mount_denominator_required")
    gap = max(0, (4 * used - 3 * denominator + 3) // 4)
    return {"denominator_U_plus_A": denominator, "gap_bytes": gap,
            "candidate_upper_estimate_bytes": upper_estimate,
            "remaining_even_at_upper_estimate": max(0, gap - upper_estimate),
            "actual_released_bytes": 0, "target_met_observed": used * 4 <= denominator * 3}
