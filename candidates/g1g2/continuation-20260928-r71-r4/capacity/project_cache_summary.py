#!/usr/bin/env python3
"""Read ONE pinned old summary, project TWO exact cache proofs to stdout only.

Default opens no references. --collect-four additionally reads only four named
UNKNOWN objects and <=5 directly reported JSON parents, never their descendants.
--closure-evidence also binds the existing proof and emits pinned source callsites
and strict JSON/pure-veto evidence, without executing the guard or creating trust.
No guard import, filesystem traversal, policy, authorization or mutation.
Missing/ambiguous proof shape or any bound violation fails closed without partial
success. This transports historical evidence; it never qualifies a cache.
"""
import argparse
import ast
import codecs
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

sys.dont_write_bytecode = True
SUMMARY_SHA = "40132a9dacbdff55660d2ede6afdae3d4837aa915d20b878963d0f623bf5ed72"
CACHES = (
    "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade/cache",
    "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912/hermes-upgrade/cache",
)
MAX_SOURCE = 512 * 1024
MAX_OUTPUT = 128 * 1024
MAX_NODES = 20000
MAX_DEPTH = 32
PIN = re.compile(r"[0-9a-f]{64}\Z")
FIELDS = ("schema", "proof_id", "generated_at", "operation", "classification", "declared_role",
          "control_generation", "status", "safe", "reasons", "protected_reasons")
LEAF_SUFFIXES = (
    "/capacity/transactions/cold-hermes0206/pre-delete-manifest.json",
    "/capacity/transactions/cold-hermes-pre0206/pre-delete-manifest.json",
    "/03_evidence/inbox/2026-08-20T17-34-30_local-01_846613ccc63d_smoke_worker-auth-canary-local-01-55ad48a860f9_local-01.json",
    "/fixture-custody/custody-index.json",
)
MAX_REFERENCE = 32 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
MAX_CONTEXT = 4 * 1024 * 1024
PROOF_PATH = "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/capacity-r2/preflight.json"
PROOF_SHA = "2f2a0dc92ef46fe3a6d884ed53fce3db66393fe750149b2f44794d74d245ba7f"
GUARD_PATH = "/opt/quant-fabric/10_scripts/pre_mutation_consumer_proof.py"
GUARD_SHA = "21462bcf9f703388bbf06d9fb8ec5355348aab8cb0ff8635487ec3355649f2a0"
ENGINE_SHA = "1debf39e33804a1fecec385752cc7688c5f4d51cdf80f03dedd170c42a56ed3e"
JSON_PARSE_LIMIT = 32 * 1024 * 1024
MARKER_KEY = re.compile(r"plan|future|next|pending|restore|recovery|rollback|retain|preserv|command|script|argv|executable|execstart|entrypoint|launch|schedule|job|task", re.I)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(info):
    return {key: getattr(info, "st_" + key) for key in
            ("dev", "ino", "mode", "nlink", "size", "mtime_ns", "ctime_ns")}


def read_bounded(name, limit, deadline=None, budget=None, retain_limit=None):
    path = Path(name)
    require(path.is_absolute() and ".." not in path.parts and len(path.parts) <= 64,
            "absolute_source_without_parent_traversal_required")
    parent = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = child
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            before = os.fstat(fd)
            require(stat.S_ISREG(before.st_mode) and before.st_size <= limit, "not_regular_or_byte_bound")
            require(budget is None or before.st_size <= budget["remaining"], "aggregate_byte_bound")
            chunks, size, digest = [], 0, hashlib.sha256()
            retain = retain_limit is None or before.st_size <= retain_limit
            utf8, utf8_valid = codecs.getincrementaldecoder("utf-8")("strict"), True
            while size < before.st_size:
                require(deadline is None or time.monotonic() < deadline, "shared_collection_time_bound")
                chunk = os.read(fd, min(65536, before.st_size - size))
                if not chunk:
                    break
                digest.update(chunk)
                if utf8_valid:
                    try:
                        utf8.decode(chunk, final=False)
                    except UnicodeError:
                        utf8_valid = False
                if retain:
                    chunks.append(chunk)
                size += len(chunk)
                if budget is not None:
                    budget["remaining"] -= len(chunk)
            if utf8_valid:
                try:
                    utf8.decode(b"", final=True)
                except UnicodeError:
                    utf8_valid = False
            raw = b"".join(chunks) if retain else None
            after = os.fstat(fd)
            current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
            require(identity(before) == identity(after) == identity(current)
                    == identity(os.stat(path, follow_symlinks=False))
                    and size == before.st_size, "source_changed_during_read")
        finally:
            os.close(fd)
    finally:
        os.close(parent)
    return raw, {"path": str(path), "sha256": digest.hexdigest(), "bytes": size,
                 "identity": identity(after), "utf8_valid": utf8_valid, "hash_method": "stream_sha256_64KiB"}


def read_source(name, expected):
    require(isinstance(expected, str) and PIN.fullmatch(expected), "full_expected_sha256_required")
    raw, evidence = read_bounded(name, MAX_SOURCE)
    require(sha(raw) == expected, "source_sha256_mismatch")
    return raw, evidence


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate_json_key")
            result[key] = value
        return result
    def invalid(value):
        raise ValueError("nonfinite_json:" + value)
    return json.loads(raw.decode("utf-8", "strict"), object_pairs_hook=pairs, parse_constant=invalid)


def nodes(value, max_nodes=MAX_NODES, max_depth=MAX_DEPTH):
    pending, result = [("", value, 0)], []
    while pending:
        pointer, item, depth = pending.pop()
        require(depth <= max_depth and len(result) < max_nodes, "summary_structure_bound")
        result.append((pointer, item))
        if isinstance(item, dict):
            children = list(item.items())
        elif isinstance(item, list):
            children = list(enumerate(item))
        else:
            continue
        require(len(result) + len(pending) + len(children) <= max_nodes, "summary_node_bound")
        for key, child in reversed(children):
            escaped = str(key).replace("~", "~0").replace("/", "~1")
            pending.append((pointer + "/" + escaped, child, depth + 1))
    return result


def project(document, source):
    indexed = nodes(document)
    proofs = []
    for target in CACHES:
        candidates = [(pointer, row) for pointer, row in indexed if isinstance(row, dict)
                      and (row.get("target") == target or row.get("path") == target)
                      and "unknowns" in row and "consumers" in row]
        require(len(candidates) == 1, "need_one_unambiguous_proof_with_unknowns_and_consumers:" + target)
        pointer, row = candidates[0]
        require(all(row.get(key) in (None, target) for key in ("target", "path")), "conflicting_target_identity")
        require(isinstance(row["unknowns"], list) and isinstance(row["consumers"], dict), "invalid_proof_collections")
        wanted = set()
        for _, value in nodes({"unknowns": row["unknowns"], "consumers": row["consumers"]}):
            if not isinstance(value, str):
                continue
            if value.startswith("/"):
                wanted.add(value)
            for prefix in ("referenced_by:", "imported_by:", "sourced_by:"):
                if value.startswith(prefix + "/"):
                    wanted.add(value[len(prefix):])
        refs = []
        for location, record in indexed:
            if (not isinstance(record, dict) or not isinstance(record.get("path"), str)
                    or record["path"] not in wanted):
                continue
            ref = {key: record[key] for key in ("path", "sha256", "origin") if key in record}
            if "sha256" in ref:
                require(isinstance(ref["sha256"], str) and PIN.fullmatch(ref["sha256"]), "invalid_recorded_reference_sha256")
            refs.append({"source_pointer": location, "recorded": ref})
        pinned = {x["recorded"]["path"] for x in refs if "sha256" in x["recorded"]}
        proofs.append({"target": target, "source_pointer": pointer,
                       "original_fields": {key: row[key] for key in FIELDS if key in row},
                       "unknowns": row["unknowns"], "consumers": row["consumers"],
                       "recorded_references": refs, "paths_without_recorded_full_hash": sorted(wanted - pinned)})
    upstream = {key: document[key] for key in ("source_path", "source_sha256", "source_bytes")
                if isinstance(document, dict) and key in document}
    return {"schema": "two_cache_historical_summary_projection_v1", "status": "SUPPLEMENTAL_PROJECTION_ONLY",
            "source": source, "proofs": proofs, "source_statuses_not_changed": True,
            "upstream_reported_source": upstream, "upstream_source_opened": False,
            "referenced_file_hashes_refreshed": False, "references_opened": 0,
            "consumer_proof_recaptured": False, "qualified_cache_claim": False,
            "deletion_authorized": False, "released_bytes": None,
            "limits": {"source_bytes": MAX_SOURCE, "output_bytes": MAX_OUTPUT,
                       "json_nodes": MAX_NODES, "json_depth": MAX_DEPTH, "targets": 2}}


def direct_edges(projection):
    edges = {}
    for proof in projection["proofs"]:
        require(len(proof["unknowns"]) == 7, "four_path_supplement_requires_original_seven_unknown_rows_per_cache")
        for index, row in enumerate(proof["unknowns"]):
            require(isinstance(row, dict), "unknown_row_not_object")
            leaf, origin = row.get("path"), row.get("origin")
            require(isinstance(leaf, str) and leaf.startswith("/opt/quant-fabric/")
                    and sum(leaf.endswith(suffix) for suffix in LEAF_SUFFIXES) == 1, "unknown_outside_exact_four_objects")
            require(not leaf.endswith(LEAF_SUFFIXES[2]) or leaf == "/opt/quant-fabric" + LEAF_SUFFIXES[2],
                    "canary_must_match_exact_inbox_path")
            require(isinstance(origin, str) and origin.startswith("referenced_by:/opt/quant-fabric/"),
                    "direct_parent_origin_not_supported_no_inference")
            parent = origin[len("referenced_by:"):]
            require(parent.endswith(".json") and ".." not in Path(parent).parts and ".." not in Path(leaf).parts,
                    "noncanonical_or_nonjson_direct_parent")
            edges.setdefault((parent, leaf), []).append(proof["source_pointer"] + "/unknowns/" + str(index))
    leaves = {leaf for parent, leaf in edges}
    parents = {parent for parent, leaf in edges}
    require(len(leaves) == 4 and len(edges) == 7 and len(parents) <= 5, "expected_four_objects_seven_edges_at_most_five_parents")
    require(not leaves.intersection(parents), "parent_leaf_cycle_outside_direct_scope")
    require(all(sum(path.endswith(suffix) for path in leaves) == 1 for suffix in LEAF_SUFFIXES), "four_object_set_mismatch")
    return edges, leaves, parents


def json_context(raw, children):
    if len(raw) > MAX_CONTEXT:
        return {"status": "FULL_HASH_ONLY_CONTEXT_OVER_4MiB", "audit_only_qualified": False}
    try:
        tree = nodes(decode(raw))
    except UnicodeError as exc:
        return {"status": "INVALID_UTF8_NOT_DIRECT_AUDIT_JSON", "error_offset": exc.start, "audit_only_qualified": False}
    except (ValueError, RecursionError) as exc:
        return {"status": "JSON_CONTEXT_BLOCKED", "error_type": type(exc).__name__, "audit_only_qualified": False}
    indexed = dict(tree)
    hits, markers = [], []
    for pointer, value in tree:
        if isinstance(value, dict):
            for key in value:
                if MARKER_KEY.search(key):
                    markers.append({"object_pointer": pointer, "key": key})
                    if len(markers) > 32:
                        return {"status": "CONTEXT_BOUND_NOT_CLEAN", "audit_only_qualified": False}
        if not isinstance(value, str):
            continue
        for child in children:
            if child not in value:
                continue
            parent_pointer = pointer.rsplit("/", 1)[0]
            container = indexed.get(parent_pointer)
            keys = sorted(container) if isinstance(container, dict) else []
            hits.append({"child_path": child, "pointer": pointer,
                         "match": "exact_value" if value == child else "literal_within_string_not_read_proof",
                         "context_keys": keys[:32], "context_keys_complete": len(keys) <= 32})
        if len(hits) > 32 or len(markers) > 32:
            return {"status": "CONTEXT_BOUND_NOT_CLEAN", "audit_only_qualified": False}
    require(len(markers) <= 32, "context_marker_output_bound")
    missing = sorted(set(children) - {hit["child_path"] for hit in hits})
    return {"status": "STRUCTURAL_CONTEXT_ONLY_NOT_READER_SEMANTICS", "child_mentions": hits,
            "children_without_literal_match": missing, "control_or_recovery_marker_keys": markers,
            "marker_scan_scope": "KEYS_ONLY_NOT_D73_AUDIT_VALIDATION", "audit_only_qualified": False}


def collect_four(projection):
    edges, leaves, parents = direct_edges(projection)
    deadline, budget, records = time.monotonic() + 8, {"remaining": MAX_TOTAL}, []
    # Direct parents first; never follow any path discovered in their contents.
    for path in sorted(parents) + sorted(leaves - parents):
        require(time.monotonic() < deadline, "shared_collection_time_bound")
        children = sorted(leaf for parent, leaf in edges if parent == path)
        role = "DIRECT_PARENT" if path in parents else "UNKNOWN_LEAF"
        try:
            raw, evidence = read_bounded(path, MAX_REFERENCE, deadline, budget)
            historical = sorted({ref["recorded"]["sha256"] for proof in projection["proofs"]
                                 for ref in proof["recorded_references"]
                                 if ref["recorded"].get("path") == path and "sha256" in ref["recorded"]})
            records.append({"role": role, "source": evidence, "full_hash": True,
                            "historical_recorded_sha256": historical,
                            "matches_any_recorded_sha256": evidence["sha256"] in historical if historical else None,
                            "context": json_context(raw, children)})
        except (OSError, ValueError) as exc:
            records.append({"role": role, "source": {"path": path}, "full_hash": False,
                            "status": "REFERENCE_UNKNOWN", "error": str(exc)})
    projection["direct_context_supplement"] = {
        "records": records, "original_edge_rows": [
            {"parent": parent, "child": child, "summary_pointers": pointers}
            for (parent, child), pointers in sorted(edges.items())],
        "bounds": {"leaf_objects": 4, "direct_parents_max": 5, "file_bytes": MAX_REFERENCE,
                   "total_bytes": MAX_TOTAL, "seconds": 8, "context_parse_bytes": MAX_CONTEXT},
        "recursive_reference_following": False, "qualified_edges": [],
    }
    projection.pop("references_opened")
    projection["reference_read_attempts"] = len(records)
    projection["references_fully_hashed"] = sum(row["full_hash"] for row in records)
    projection["reference_bytes_read_including_failed_reads"] = MAX_TOTAL - budget["remaining"]
    projection["referenced_file_hashes_refreshed"] = any(row["full_hash"] for row in records)
    projection["status"] = "BOUNDED_CONTEXT_COLLECTED_NOT_QUALIFIED"
    if any(not row["full_hash"] or row["context"]["status"] != "STRUCTURAL_CONTEXT_ONLY_NOT_READER_SEMANTICS"
           for row in records):
        projection["status"] = "BOUNDED_CONTEXT_WITH_UNRESOLVED_OBJECTS"
    return projection


def pinned_read(path, expected, limit, deadline, budget):
    raw, evidence = read_bounded(path, limit, deadline, budget)
    require(evidence["sha256"] == expected, "pinned_source_changed:" + str(path))
    return raw, evidence


def audit_functions(raw):
    """Use only the pinned engine's pure JSON parser/veto, never its graph or trust loader."""
    require(sha(raw) == ENGINE_SHA, "candidate_engine_pin_mismatch")
    selected = []
    names = {"FORBIDDEN_KEY", "CODE_VALUE", "MAX_JSON_NODES"}
    functions = {"_unique_object", "_json", "_audit_only"}
    for node in ast.parse(raw).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in node.targets):
            selected.append(node)
        if isinstance(node, ast.FunctionDef) and node.name in functions:
            selected.append(node)
    require(len(selected) == 6, "candidate_pure_functions_shape_changed")
    scope = {"json": json, "re": re}
    exec(compile(ast.Module(body=selected, type_ignores=[]), "<pinned-D73-pure-json-veto>", "exec"), scope)
    return scope


def closure_json(raw, evidence, children, engine):
    result = {"valid_json": None, "audit_only_qualified": False,
              "parser": "pinned_D73._json", "parser_byte_limit": JSON_PARSE_LIMIT,
              "node_limit": 200000, "depth_limit": 128}
    if not evidence["utf8_valid"]:
        return dict(result, status="INVALID_UTF8", valid_json=False)
    if raw is None:
        return dict(result, status="JSON_UNTESTED_OVER_PARSER_BYTE_LIMIT")
    try:
        value = engine["_json"](raw)
    except UnicodeError:
        return dict(result, status="INVALID_UTF8", valid_json=False)
    except RecursionError:
        return dict(result, status="JSON_UNTESTED_PARSER_RECURSION_LIMIT")
    except ValueError as exc:
        return dict(result, status="INVALID_OR_REJECTED_JSON", valid_json=False,
                    parser_error_type=type(exc).__name__, parser_error=str(exc)[:240])
    result["valid_json"] = True
    try:
        tree = nodes(value, 200000, 128)
    except ValueError:
        return dict(result, status="VALID_JSON_CONTEXT_NODE_OR_DEPTH_LIMIT")
    try:
        engine["_audit_only"](value)
        veto = {"status": "PURE_VETO_PASSED_NOT_REVIEW_OR_POLICY"}
    except ValueError as exc:
        veto = {"status": "PURE_VETO_REJECTED", "reason": str(exc)[:240]}
    result.update(status="JSON_PARSED", candidate_engine_veto=veto)
    # Emit roles/field locations only, not arbitrary payloads or huge historical JSON.
    role_keys = {"schema", "schema_version", "role", "kind", "status", "classification", "operation"}
    result["tiny_content_role_sample"] = (
        {key: value[key] for key in sorted(role_keys.intersection(value))
         if isinstance(value[key], (str, bool, int, type(None))) and len(str(value[key])) <= 160}
        if len(raw) <= 4096 and isinstance(value, dict) else {})
    result["tiny_sample_limit_bytes"] = 4096
    matches, markers = [], []
    for pointer, item in tree:
        if isinstance(item, dict):
            for key in item:
                if MARKER_KEY.search(key):
                    markers.append({"object_pointer": pointer, "key": key})
        if isinstance(item, str):
            for child in children:
                if child in item:
                    matches.append({"child_path": child, "pointer": pointer,
                                    "match": "exact_value" if child == item else "literal_not_dataflow"})
    result.update(child_mentions=matches[:32], child_mentions_total=len(matches),
                  marker_keys=markers[:32], marker_keys_total=len(markers),
                  context_samples_complete=len(matches) <= 32 and len(markers) <= 32,
                  children_without_literal_match=sorted(set(children) - {m["child_path"] for m in matches}))
    return result


def reader_callsites(raw, wanted, guard=False):
    tree = ast.parse(raw)
    lines = raw.decode("utf-8", "strict").splitlines()
    functions, calls, literals = [], [], []
    wanted_functions = {"_read_text", "_add_file", "_expand_control_graph", "_path_mentions", "prove_before_mutate"}
    ast_nodes = list(ast.walk(tree))
    require(len(ast_nodes) <= 50000, "reader_ast_node_limit")
    for node in ast_nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(node)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for path in wanted:
                if path in node.value:
                    literals.append({"path": path, "line": node.lineno,
                                     "kind": "EXACT_LITERAL_NOT_READ_PROOF"})
    for node in ast_nodes:
        if not isinstance(node, ast.Call):
            continue
        name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id if isinstance(node.func, ast.Name) else ""
        if name not in {"open", "read_text", "read_bytes", "read", "load", "loads", "_read_text", "_add_file",
                        "_expand_control_graph", "_path_mentions", "findall"}:
            continue
        owners = [f for f in functions if f.lineno <= node.lineno <= f.end_lineno]
        owner = min(owners, key=lambda f: f.end_lineno - f.lineno).name if owners else "<module>"
        if guard and owner not in wanted_functions:
            continue
        snippet = "\n".join(lines[node.lineno - 1:min(node.end_lineno, node.lineno + 2)])
        calls.append({"function": owner, "line": node.lineno, "end_line": node.end_lineno,
                      "api": name, "source_excerpt": snippet[:320],
                      "excerpt_complete": len(snippet) <= 320 and node.end_lineno < node.lineno + 3,
                      "kind": "STATIC_CALLSITE_REVIEW_REQUIRED"})
    return {"status": "PINNED_SOURCE_STATIC_CALLSITES", "callsites": calls[:48],
            "callsites_total": len(calls), "exact_literals": literals[:32],
            "literal_total": len(literals), "samples_complete": len(calls) <= 48 and len(literals) <= 32,
            "all_modes_reviewed": False, "actual_dataflow_qualified": False,
            "role": "GUARD_GENERIC_TEXT_GRAPH_READER_NOT_APPLICATION_READER" if guard else "DECLARED_ORIGIN_SOURCE_NOT_VERIFIED_DATAFLOW"}


def retained_reader_bindings(document, projection, seeds):
    indexed = nodes(document, 600000, 128)
    records = {}
    for proof in projection["proofs"]:
        matches = [row for _, row in indexed if isinstance(row, dict)
                   and row.get("target") == proof["target"] and "unknowns" in row and "control_files" in row]
        require(len(matches) == 1, "need_exact_original_proof_with_control_files")
        row = matches[0]
        require(row["unknowns"] == proof["unknowns"] and row["consumers"] == proof["consumers"],
                "summary_and_pinned_proof_rows_disagree")
        require(all(row.get(k) == v for k, v in proof["original_fields"].items()), "summary_proof_fields_disagree")
        require(isinstance(row["control_files"], list), "original_control_files_not_list")
        for record in row["control_files"]:
            require(isinstance(record, dict) and isinstance(record.get("path"), str), "bad_control_record")
            path = record["path"]
            if path in records:
                require(records[path] == record, "conflicting_original_control_record")
            records[path] = record
    pending, selected, readers, gaps = [(p, 0) for p in sorted(seeds)], {}, {}, []
    while pending:
        path, depth = pending.pop(0)
        if path in selected:
            continue
        require(len(selected) < 64 and depth <= 8, "targeted_origin_chain_bound")
        record = records.get(path)
        if record is None:
            gaps.append({"path": path, "reason": "NO_RETAINED_CONTROL_RECORD_OR_READER_ORIGIN"})
            selected[path] = {"path": path, "record_absent": True}
            continue
        require(isinstance(record.get("sha256"), str) and PIN.fullmatch(record["sha256"]), "full_control_pin_required")
        selected[path] = {key: record.get(key) for key in ("path", "sha256", "origin")}
        if path.endswith(".py"):
            require(path.startswith("/opt/quant-fabric/") and ".." not in Path(path).parts, "reader_outside_hub_scope")
            readers[path] = record["sha256"]
            require(len(readers) <= 8, "targeted_python_reader_bound")
            continue
        origin = record.get("origin", "")
        if isinstance(origin, str) and origin.startswith("referenced_by:/opt/quant-fabric/"):
            pending.append((origin[len("referenced_by:"):], depth + 1))
        else:
            gaps.append({"path": path, "origin": origin, "reason": "NO_RETAINED_PYTHON_READER_ORIGIN"})
    return readers, list(selected.values()), gaps


def collect_closure(projection, proof_path, engine_path):
    edges, leaves, parents = direct_edges(projection)
    upstream = projection["upstream_reported_source"]
    require(projection["source"]["sha256"] == SUMMARY_SHA, "closure_requires_existing_summary_pin")
    require(upstream == {"source_path": PROOF_PATH, "source_sha256": PROOF_SHA, "source_bytes": 14882859},
            "existing_full_proof_binding_mismatch")
    deadline, budget = time.monotonic() + 15, {"remaining": 128 * 1024 * 1024}
    proof_raw, proof_source = pinned_read(proof_path, PROOF_SHA, JSON_PARSE_LIMIT, deadline, budget)
    seeds = set(parents)
    for proof in projection["proofs"]:
        for kind in ("text", "imports"):
            paths = proof["consumers"].get(kind, [])
            require(isinstance(paths, list) and all(isinstance(p, str) for p in paths), "consumer_path_shape_changed")
            seeds.update(paths)
    require(len(seeds) <= 16, "exact_consumer_and_parent_seed_bound")
    readers, origin_records, gaps = retained_reader_bindings(decode(proof_raw), projection, seeds)
    del proof_raw
    guard_raw, guard_source = pinned_read(GUARD_PATH, GUARD_SHA, 1024 * 1024, deadline, budget)
    engine_raw, engine_source = pinned_read(engine_path, ENGINE_SHA, 1024 * 1024, deadline, budget)
    engine = audit_functions(engine_raw)
    records = []
    for path in sorted(parents) + sorted(leaves):
        require(time.monotonic() < deadline, "shared_collection_time_bound")
        children = sorted({leaf for parent, leaf in edges if parent == path} | set(CACHES))
        record = {"path": path, "role": "DIRECT_JSON_PARENT" if path in parents else "UNKNOWN_LEAF"}
        try:
            raw, evidence = read_bounded(path, 64 * 1024 * 1024, deadline, budget, JSON_PARSE_LIMIT)
            record.update(source=evidence, full_hash=True, json=closure_json(raw, evidence, children, engine))
            prior = [r["sha256"] for r in origin_records if r["path"] == path and "sha256" in r]
            record.update(historical_hashes=prior, matches_historical_hash=evidence["sha256"] in prior if prior else None)
        except (OSError, ValueError) as exc:
            record.update(full_hash=False, status="READ_UNKNOWN", error=str(exc)[:320])
        records.append(record)
    source_records = [{"source": guard_source, "calls": reader_callsites(guard_raw, sorted(seeds), guard=True)}]
    for path, expected in sorted(readers.items()):
        require(time.monotonic() < deadline, "shared_collection_time_bound")
        record = {"path": path, "expected_sha256": expected}
        try:
            raw, evidence = read_bounded(path, 1024 * 1024, deadline, budget)
            record["source"] = evidence
            if evidence["sha256"] != expected:
                record["status"] = "READER_DRIFT_NO_HISTORICAL_CALLSITE_CLAIM"
            else:
                record["calls"] = reader_callsites(raw, sorted(seeds))
        except (OSError, ValueError, SyntaxError, RecursionError) as exc:
            record.update(status="READER_UNKNOWN", error=str(exc)[:320])
        source_records.append(record)
    require(time.monotonic() < deadline, "shared_collection_time_bound")
    return {"schema": "exact_four_cache_closure_evidence_v1", "status": "EVIDENCE_ONLY_NOT_SEMANTIC_ACCEPTANCE",
            "summary_source": projection["source"], "original_proof_source": proof_source,
            "candidate_engine_source": engine_source, "objects": records, "reader_sources": source_records,
            "origin_records": origin_records, "reader_origin_gaps": gaps,
            "original_unknown_edges": [{"parent": p, "child": c, "summary_pointers": refs}
                                       for (p, c), refs in sorted(edges.items())],
            "original_proofs": [{"target": p["target"], "fields": p["original_fields"], "consumers": p["consumers"]}
                                for p in projection["proofs"]],
            "direct_json_parent_edges_eligible_for_D73_python_rule": False,
            "original_proof_graph_is_single_origin_not_all_incoming_edges": True,
            "candidate_engine_execution": "ONLY_PINNED_PURE_JSON_PARSER_AND_VETO_NO_LOAD_POLICY_OR_BUILD_SURFACE",
            "resource_bounds": {"bytes_including_proof_sources_and_failed_reads": 128 * 1024 * 1024 - budget["remaining"],
                                "total_bytes_max": 128 * 1024 * 1024, "per_object_hash_max": 64 * 1024 * 1024,
                                "json_parse_max": JSON_PARSE_LIMIT, "source_bytes_max": 1024 * 1024,
                                "seconds": 15, "leaves": 4, "parents_max": 5, "application_sources_max": 8},
            "guard_executed": False, "all_history_scan": False, "safe_flags_changed": False,
            "semantic_trust_created": False, "deletion_authorized_by_collector": False,
            "owner_existing_authorization_unchanged": True, "qualified_edges": [], "released_bytes": None}


def encoded(value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    require(len(raw) <= MAX_OUTPUT, "projection_output_bound_no_partial_result")
    return raw


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="one actual summary path, never the 14.9MB preflight")
    parser.add_argument("--expected-sha256", default=SUMMARY_SHA,
                        help="full externally supplied source hash; default is the retained D72 summary pin")
    parser.add_argument("--collect-four", action="store_true",
                        help="also hash only the four reported UNKNOWN objects and <=5 direct JSON parents, no recursion")
    parser.add_argument("--closure-evidence", action="store_true",
                        help="bounded four-object JSON evidence plus actual guard/origin-source static callsites")
    parser.add_argument("--proof-source", default=PROOF_PATH, help="existing full proof, fixed hash; no recapture")
    parser.add_argument("--engine-source", help="staged reviewed D73 semantic_edges.py, fixed hash; pure veto only")
    args = parser.parse_args()
    source = {"path": args.source, "expected_sha256": args.expected_sha256}
    try:
        raw, source = read_source(args.source, args.expected_sha256)
        result = project(decode(raw), source)
        if args.closure_evidence:
            require(not args.collect_four and args.engine_source, "closure_requires_engine_source_and_not_collect_four")
            result = collect_closure(result, args.proof_source, args.engine_source)
        elif args.collect_four:
            result = collect_four(result)
        result = encoded(result)
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        print(json.dumps({"status": "PROJECTION_BLOCKED", "source": source, "error": str(exc),
                          "deletion_authorized": False, "partial_success": False}, ensure_ascii=True))
        return 2
    sys.stdout.buffer.write(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
