"""Opt-in, hash-pinned audit-edge evidence. No policy creation or acceptance."""
import hashlib
import json
import os
import re
import stat
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path

MODE = "READ_AUDIT_TERMINAL"
POLICY_SCHEMA = "consumer_semantic_policy_v1"
REVIEW_SCHEMA = "consumer_semantic_review_v1"
MAX_DATA_BYTES = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_NODES = 10000
MAX_EDGES = 50000
MAX_JSON_NODES = 200000
FORBIDDEN_KEY = re.compile(
    r"plan|future|next|pending|restore|recovery|rollback|retain|preserv|"
    r"command|script|argv|executable|execstart|entrypoint|launch|schedule|job|task"
)
CODE_VALUE = re.compile(r"(?:\.(?:py|pyc|sh|bash|service|timer)(?:$|[\s\"']))|(?:/(?:s?bin)/)|(?:\$\{)|(?:[;&|`])", re.I)


@dataclass(frozen=True)
class SemanticTrust:
    # Pins must come from the trusted caller, never from a candidate/proof file.
    policy_path: str
    policy_sha256: str
    review_path: str
    review_sha256: str
    reviewer_source_path: str
    reviewer_source_sha256: str


def _read_pinned(path, expected, limit):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("pin_path_must_be_absolute_without_parent_traversal")
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("invalid_sha256_pin")
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        leaf = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(leaf, "rb") as handle:
            before = os.fstat(handle.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
                raise ValueError("pin_not_bounded_regular_file")
            if before.st_mode & 0o022:
                raise ValueError("pin_is_group_or_world_writable")
            raw = handle.read(limit + 1)
            after = os.fstat(handle.fileno())
            identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
            if len(raw) > limit or identity(before) != identity(after):
                raise ValueError("pin_changed_during_read")
    finally:
        os.close(fd)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("pin_hash_mismatch: %s" % path)
    return raw


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _json(raw):
    def invalid_constant(value):
        raise ValueError("non_json_constant: " + value)
    return json.loads(raw.decode("utf-8", "strict"), object_pairs_hook=_unique_object,
                      parse_constant=invalid_constant)


def _audit_only(value):
    # A conservative veto, not a substitute for the independently reviewed pins.
    if not isinstance(value, (dict, list)):
        raise ValueError("audit_data_must_be_structured_json")
    pending = [value]
    count = 0
    while pending:
        item = pending.pop()
        count += 1
        if count > MAX_JSON_NODES:
            raise ValueError("audit_json_node_budget")
        if isinstance(item, dict):
            for key, child in item.items():
                if FORBIDDEN_KEY.search(key.lower()):
                    raise ValueError("mixed_audit_control_field: " + key)
                pending.append(child)
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, str) and (CODE_VALUE.search(item) or FORBIDDEN_KEY.search(item.lower())):
            raise ValueError("mixed_audit_control_value")


def load_policy(trust, api):
    if not isinstance(trust, SemanticTrust):
        raise ValueError("explicit_trusted_pins_required")
    cache = {}
    required = {}
    total = 0

    def read(path, sha, limit):
        nonlocal total
        key = (path, sha)
        if key not in cache:
            raw = _read_pinned(path, sha, limit)
            total += len(raw)
            if total > MAX_TOTAL_BYTES:
                raise ValueError("semantic_input_byte_budget")
            cache[key] = raw
            required[path] = sha
        return cache[key]

    policy = _json(read(trust.policy_path, trust.policy_sha256, 1024 * 1024))
    review = _json(read(trust.review_path, trust.review_sha256, 1024 * 1024))
    read(trust.reviewer_source_path, trust.reviewer_source_sha256, api.MAX_CONTROL_TEXT_BYTES)
    if not isinstance(policy, dict) or not isinstance(review, dict):
        raise ValueError("semantic_evidence_must_be_objects")
    if policy.get("schema_version") != POLICY_SCHEMA or review.get("schema_version") != REVIEW_SCHEMA:
        raise ValueError("unsupported_semantic_evidence_schema")
    if (review.get("verdict") != "APPROVED_FOR_EXACT_AUDIT_EDGES"
            or review.get("independent_review") is not True
            or not review.get("reviewer_id") or not review.get("builder_id")
            or review["reviewer_id"] == review["builder_id"]
            or review.get("policy_sha256") != trust.policy_sha256
            or any(review.get(key) is not True for key in (
                "audit_only_data_reviewed", "all_reader_modes_reviewed",
                "no_live_preservation_or_execution_obligations", "semantic_dependencies_complete"))
            or review.get("reviewer_source") != {"path": trust.reviewer_source_path,
                                                  "sha256": trust.reviewer_source_sha256}):
        raise ValueError("independent_review_binding_required")
    mutations = policy.get("allowed_mutations")
    if not isinstance(mutations, list) or not 1 <= len(mutations) <= 2:
        raise ValueError("one_or_two_exact_cache_targets_required")
    for item in mutations:
        if (not isinstance(item, dict) or set(item) != {"target", "operation", "classification"}
                or item["classification"] != "CACHE" or not item["operation"]
                or not Path(item["target"]).is_absolute()
                or str(Path(item["target"]).resolve()) != item["target"]):
            raise ValueError("invalid_exact_cache_scope")
    entries = policy.get("edges")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 32:
        raise ValueError("bounded_semantic_edges_required")
    rules = {}
    for entry in entries:
        reader, data = entry["reader"], entry["data"]
        if (entry.get("mode") != MODE
                or entry.get("reader_contract") != "ALL_USES_OF_EXACT_DATA_ARE_AUDIT_ONLY"
                or not isinstance(entry.get("reviewed_callsite"), str)
                or not entry["reviewed_callsite"].strip()
                or Path(reader["path"]).suffix != ".py" or Path(data["path"]).suffix != ".json"):
            raise ValueError("unsupported_or_conditional_reader_contract")
        read(reader["path"], reader["sha256"], api.MAX_CONTROL_TEXT_BYTES)
        value = _json(read(data["path"], data["sha256"], MAX_DATA_BYTES))
        _audit_only(value)
        dependencies = entry.get("semantic_dependencies")
        if not isinstance(dependencies, list) or len(dependencies) > 32:
            raise ValueError("explicit_semantic_dependency_list_required")
        for dependency in dependencies:
            read(dependency["path"], dependency["sha256"], api.MAX_CONTROL_TEXT_BYTES)
        key = (reader["path"], data["path"])
        if key in rules:
            raise ValueError("duplicate_semantic_edge")
        rules[key] = entry
    binding = {"trust": asdict(trust), "policy_sha256": trust.policy_sha256,
               "required_files": required, "allowed_mutations": mutations,
               "engine_sha256": api._sha256_file(Path(__file__)),
               "guard_sha256": api._sha256_file(Path(api.__file__))}
    return rules, binding


def build_surface(root, api, trust):
    records, unknowns = {}, []
    api._system_control_files(records, unknowns)
    api._hermes_job_files(root, records, unknowns)
    try:
        rules, binding = load_policy(trust, api)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        rules, binding = {}, {"invalid_policy": str(exc), "requested_trust": repr(trust)}
        unknowns.append({"origin": "semantic_policy", "reason": str(exc)})
    edges = []
    pending = deque(records)
    expanded = set()
    text_bytes = 0
    for record in records.values():
        record["strength"] = "CONTROL"
        record["origins"] = list(record.get("origins", [record["origin"]]))

    def add(source, path, kind):
        path = Path(path)
        key = str(api._safe_resolve(path))
        origin = kind + ":" + source
        rule = rules.get((source, str(path)))
        terminal = bool(kind == "referenced_by" and rule
                        and records[source]["sha256"] == rule["reader"]["sha256"])
        if len(edges) >= MAX_EDGES:
            raise ValueError("semantic_graph_edge_budget")
        edges.append({"source": source, "target": key,
                      "kind": MODE if terminal else "CONTROL", "origin": origin})
        if key in records:
            record = records[key]
            if origin not in record["origins"]:
                record["origins"].append(origin)
            if not terminal and record["strength"] == MODE:
                del records[key]
                api._add_file(records, path, unknowns, origin)
                if key in records:
                    records[key]["strength"] = "CONTROL"
                    records[key]["origins"] = record["origins"]
                    pending.append(key)
            return
        if terminal:
            # The exact JSON bytes were fully checked above; no content expansion.
            records[key] = {"path": Path(key), "sha256": rule["data"]["sha256"],
                            "text": "", "origin": origin, "origins": [origin], "strength": MODE}
        else:
            api._add_file(records, path, unknowns, origin)
            if key in records:
                records[key]["strength"] = "CONTROL"
                records[key]["origins"] = [origin]
                pending.append(key)

    try:
        while pending:
            if len(records) > MAX_NODES:
                raise ValueError("semantic_graph_node_budget")
            key = pending.popleft()
            if key in expanded:
                continue
            expanded.add(key)
            record = records[key]
            text = api._expand_shell_root_paths(record["text"])
            text_bytes += len(text.encode("utf-8"))
            if text_bytes > MAX_TOTAL_BYTES:
                raise ValueError("semantic_graph_text_budget")
            if key.endswith(".json"):
                try:
                    value = _json(text.encode("utf-8"))
                    text += "\n" + json.dumps(value, ensure_ascii=False)
                    record["text"] = text
                except (ValueError, UnicodeError, RecursionError) as exc:
                    unknowns.append({"origin": key, "reason": "control_json_invalid: " + str(exc)})
            for match in api.ABSOLUTE_ROOT_RE.findall(text):
                path = Path(match.rstrip(".,;)'\""))
                if (path.is_file() or path.is_symlink()) and api._is_control_candidate(path):
                    add(key, path, "referenced_by")
            if key.endswith(".py"):
                for module in api._python_imports(text):
                    path = api._resolve_import(root, Path(key), module)
                    if path is not None:
                        add(key, path, "imported_by")
            for match in re.findall(r"(?:^|[;\n])\s*(?:source|\.)\s+([^\s;]+)", text):
                path = (Path(key).parent / match).resolve()
                if path.exists():
                    add(key, path, "sourced_by")
    except (OSError, ValueError, RecursionError) as exc:
        unknowns.append({"origin": "semantic_graph", "reason": str(exc)})
    controls = []
    for key in sorted(records):
        record = records[key]
        controls.append({"path": key, "sha256": record["sha256"], "text": record["text"],
                         "origin": record["origin"], "origins": sorted(set(record["origins"])),
                         "strength": record["strength"]})
    index = [{k: v for k, v in record.items() if k != "text"} for record in controls]
    edges = sorted(edges, key=lambda edge: (edge["source"], edge["target"], edge["kind"], edge["origin"]))
    required = set(binding.get("required_files", {})) | {x["path"] for x in controls if not x["path"].startswith("<")}
    generation = api._json_digest({"files": index, "edges": edges, "binding": binding, "unknowns": unknowns})
    return {"files": controls, "unknowns": unknowns, "generation": generation,
            "semantic_binding": binding, "edges": edges, "read_required": sorted(required)}
