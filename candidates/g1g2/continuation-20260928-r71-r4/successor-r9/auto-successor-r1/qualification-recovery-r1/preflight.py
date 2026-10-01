"""Offline, read-only observations. No adjudication, signing, or registration."""

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import stat
import sys

CHUNK = 65536
BINDINGS = {"decision", "receiving", "predecessor_policy", "material",
            "proposal_interface", "source_pins", "a1_qualification"}


@dataclass(frozen=True)
class Limits:
    json_bytes: int = 8 * 1024 * 1024
    line_bytes: int = 1024 * 1024
    registry_bytes: int = 1024 * 1024 * 1024
    file_entries: int = 4096
    samples: int = 16


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(value):
    return (isinstance(value, str) and len(value) == 64
            and all(c in "0123456789abcdef" for c in value))


def pointer_part(value):
    return str(value).replace("~", "~0").replace("/", "~1")


def walk(value, pointer="", depth=0):
    if depth > 64:
        raise ValueError("json_depth_limit")
    children = value.items() if isinstance(value, dict) else (
        enumerate(value) if isinstance(value, list) else ())
    for key, item in children:
        location = pointer + "/" + pointer_part(key)
        yield location, key, item
        yield from walk(item, location, depth + 1)


def decode(raw):
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("duplicate_json_key")
            obj[key] = value
        return obj

    def reject(_):
        raise ValueError("nonfinite_json_number")

    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                         parse_constant=reject)
        for _, key, value in walk(obj):
            if isinstance(key, str):
                key.encode("utf-8")
            if isinstance(value, str):
                value.encode("utf-8")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError("nonfinite_json_number")
        return obj
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError("invalid_json_or_structure") from None


@contextmanager
def directory(path):
    """Walk physical directories using no-follow descriptors, never symlinks."""
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("absolute_physical_path_required")
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            new = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                          dir_fd=fd)
            os.close(fd)
            fd = new
        yield fd
    finally:
        os.close(fd)


@contextmanager
def regular(path):
    with directory(path.parent) as parent:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=parent)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("regular_file_required")
            stream = os.fdopen(fd, "rb")
        except BaseException:
            os.close(fd)
            raise
        with stream:
            yield stream


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def unchanged(stream, path, before):
    try:
        with directory(path.parent) as parent:
            current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        return stamp(before) == stamp(os.fstat(stream.fileno())) == stamp(current)
    except (OSError, ValueError):
        return False


def read_file(path, json_limit=None):
    """Hash a finite opening snapshot; bounded capture only for small JSON."""
    with regular(path) as stream:
        before = os.fstat(stream.fileno())
        h, size, parts = hashlib.sha256(), 0, []
        capture = json_limit is not None and before.st_size <= json_limit
        while size < before.st_size:
            chunk = stream.read(min(CHUNK, before.st_size - size))
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
            if capture:
                parts.append(chunk)
        complete = size == before.st_size
        ref = dict(path=str(path), offset=0, bytes=size, sha256=h.hexdigest(),
                   complete=complete, stable=unchanged(stream, path, before),
                   hash_scope="whole_snapshot" if complete else "prefix")
        return ref, b"".join(parts) if capture and complete else None


class Paths:
    def __init__(self, local_root, source_root):
        self.local = Path(os.path.abspath(local_root))
        self.source = Path(source_root)
        if not self.source.is_absolute() or ".." in self.source.parts:
            raise ValueError("source_root_must_be_absolute")
        with directory(self.local):
            pass

    def supplied(self, value):
        path = Path(value)
        if ".." in path.parts:
            raise ValueError("parent_traversal")
        path = path if path.is_absolute() else self.local / path
        path.relative_to(self.local)
        return path

    def declared(self, value):
        if not isinstance(value, str) or not value or len(value) > 4096:
            raise ValueError("invalid_declared_path")
        path = Path(value)
        if ".." in path.parts or "://" in value or "\x00" in value:
            raise ValueError("unsafe_declared_path")
        rel = path.relative_to(self.source) if path.is_absolute() else path
        return self.local / rel

    def original(self, path):
        return str(self.source / path.relative_to(self.local))


def clipped_pointer(value):
    return dict(pointer=value[:512], pointer_truncated=len(value) > 512,
                pointer_sha256=digest(value.encode()))


def scan_registry(path, targets, root_sha, limits):
    counts = {key: 0 for key in targets}
    counts.update(exact_manifest=0, all_four=0)
    result = dict(source=str(path), counts=counts, rows=0, blank_rows=0,
                  invalid_rows=0, overlong_rows=0, matches=[], problems=[],
                  matched_rows=0, omitted_matches=0, latest={},
                  root_comparisons={"equal": 0, "different": 0, "missing": 0})
    all_hash, evidence_hash = hashlib.sha256(), hashlib.sha256()
    with regular(path) as stream:
        before = os.fstat(stream.fileno())
        end = min(before.st_size, limits.registry_bytes)
        offset = 0
        while offset < end:
            start, row_hash, retained = offset, hashlib.sha256(), bytearray()
            overlong, ended = False, False
            while offset < end:
                chunk = stream.readline(min(CHUNK, end - offset))
                if not chunk:
                    break
                offset += len(chunk)
                all_hash.update(chunk)
                row_hash.update(chunk)
                if offset - start <= limits.line_bytes:
                    retained.extend(chunk)
                else:
                    overlong = True
                    retained.clear()
                if chunk.endswith(b"\n"):
                    ended = True
                    break
            if offset == start:
                break
            result["rows"] += 1
            item = dict(line=result["rows"], offset=start, bytes=offset - start,
                        sha256=row_hash.hexdigest())
            reason = None
            if not ended and offset < before.st_size:
                reason = "partial_line_at_scan_boundary"
            elif overlong:
                result["overlong_rows"] += 1
                reason = "line_size_limit"
            elif not retained.strip():
                result["blank_rows"] += 1
                continue
            else:
                try:
                    obj = decode(retained)
                    if not isinstance(obj, dict):
                        raise ValueError("jsonl_object_required")
                except ValueError:
                    reason = "invalid_jsonl_object"
            if reason:
                result["invalid_rows"] += 1
                if len(result["problems"]) < limits.samples:
                    result["problems"].append(dict(item, reason=reason))
                continue
            found = {}
            for pointer, key, value in walk(obj):
                if key in targets and isinstance(value, str) and value in targets[key]:
                    entry = found.setdefault(key, {"occurrences": 0, "locations": []})
                    entry["occurrences"] += 1
                    if len(entry["locations"]) < 4:
                        entry["locations"].append(clipped_pointer(pointer))
            same_manifest = isinstance(obj.get("manifest_sha256"), str) and (
                obj["manifest_sha256"] in targets["manifest_sha256"]) and any(
                isinstance(obj.get(key), str) and obj[key] in targets[key]
                for key in ("manifest_path", "manifest_id", "delivery_id"))
            if same_manifest:
                found["exact_manifest"] = {"basis": "sha_and_path_or_id"}
                observed_root = obj.get("active_root_sha256")
                comparison = ("missing" if not sha(observed_root) or not sha(root_sha)
                              else "equal" if observed_root == root_sha else "different")
                result["root_comparisons"][comparison] += 1
            if same_manifest and all(key in found for key in ("decision_id", "resource_id", "policy_id")):
                found["all_four"] = {"basis": "exact_manifest_and_three_ids_in_same_row"}
            if found:
                item["matched"] = found
                result["matched_rows"] += 1
                evidence_hash.update(encoded(item))
                for key in found:
                    counts[key] += 1
                    result["latest"][key] = {k: item[k] for k in ("line", "offset", "bytes", "sha256")}
                if len(result["matches"]) < limits.samples:
                    result["matches"].append(item)
                else:
                    result["omitted_matches"] += 1
        complete = offset == before.st_size
        stable = unchanged(stream, path, before)
    result.update(bytes=offset, sha256=all_hash.hexdigest(), stable=stable,
                  hash_scope="whole_snapshot" if complete else "prefix",
                  scan_complete=complete, lookup_complete=complete and stable and not result["invalid_rows"],
                  limit_reached=before.st_size > limits.registry_bytes,
                  omitted_problems=max(0, result["invalid_rows"] - len(result["problems"])),
                  matched_evidence_sha256=evidence_hash.hexdigest(),
                  repeated_keys=[key for key, count in counts.items() if count > 1])
    return result


def inspect(manifest_path, local_root, source_root, registry_path, state_path, limits=Limits()):
    paths = Paths(local_root, source_root)
    manifest_path = paths.supplied(manifest_path)
    registry_path, state_path = paths.supplied(registry_path), paths.supplied(state_path)
    report = dict(schema="qualification_preflight_observations_v1", authority="none",
                  scope="mechanical_observations_only", adjudication_performed=False,
                  limits=asdict(limits), local_root=str(paths.local), source_root=str(paths.source),
                  issues=[], issue_count=0)

    def issue(code, **details):
        report["issue_count"] += 1
        if len(report["issues"]) < limits.samples:
            report["issues"].append(dict(code=code, **details))

    manifest_ref, raw = read_file(manifest_path, limits.json_bytes)
    report["manifest"] = dict(manifest_ref, declared_path=paths.original(manifest_path))
    if raw is None:
        issue("manifest_json_size_limit_or_incomplete")
        return report
    if not manifest_ref["stable"]:
        issue("manifest_changed_during_read")
    try:
        manifest = decode(raw)
        if not isinstance(manifest, dict):
            raise ValueError("manifest_object_required")
    except ValueError:
        issue("invalid_manifest_json")
        return report
    root_sha = manifest.get("active_root_sha256")
    report["root_binding"] = dict(declared_sha256=root_sha if sha(root_sha) else None,
        source=dict(manifest_ref, pointer="/active_root_sha256"),
        declared_format_valid=sha(root_sha), independent_root_review=False,
        note="Manifest declaration only; registry equality is not independent Root verification.")
    if not sha(root_sha):
        issue("invalid_or_missing_root_declaration")
    bindings = manifest.get("qualification_bindings")
    bindings = bindings if isinstance(bindings, dict) else {}
    report["qualification_bindings"] = dict(missing=sorted(BINDINGS - bindings.keys()),
                                             unexpected_count=len(bindings.keys() - BINDINGS))
    if set(bindings) != BINDINGS:
        issue("qualification_bindings_shape")
    entries = manifest.get("files")
    if not isinstance(entries, list) or len(entries) > limits.file_entries:
        issue("files_list_missing_or_entry_limit")
        return report
    files = dict(entries=len(entries), examined=0, byte_hash_matches=0, anomalies=0,
                 duplicate_paths=0, samples=[], problems=[], omitted_samples=0)
    report["files"] = files
    checked, evidence_hash = {}, hashlib.sha256()
    for index, entry in enumerate(entries):
        observation = dict(index=index, manifest_pointer="/files/" + str(index))
        usable = False
        try:
            if not isinstance(entry, dict):
                raise ValueError("file_entry_object_required")
            path = paths.declared(entry.get("path"))
            observation["declared_path"] = entry["path"]
            if path in checked:
                files["duplicate_paths"] += 1
                issue("duplicate_file_path", index=index)
            ref, _ = read_file(path)
            valid = sha(entry.get("sha256")) and type(entry.get("bytes")) is int and entry["bytes"] >= 0
            equal = bool(valid and ref["sha256"] == entry["sha256"] and ref["bytes"] == entry["bytes"])
            observation.update(ref, expected_sha256=entry.get("sha256") if sha(entry.get("sha256")) else None,
                               expected_bytes=entry.get("bytes") if type(entry.get("bytes")) is int else None,
                               hash_and_bytes_equal=equal)
            usable = equal and ref["stable"] and ref["complete"]
            checked[path] = dict(ref=ref, usable=usable and checked.get(path, {"usable": True})["usable"])
            if usable:
                files["byte_hash_matches"] += 1
            else:
                files["anomalies"] += 1
                issue("file_hash_bytes_structure_or_stability", index=index)
        except (OSError, ValueError) as exc:
            files["anomalies"] += 1
            observation["error"] = type(exc).__name__
            issue("file_unreadable_or_unsafe", index=index, error=type(exc).__name__)
        files["examined"] += 1
        evidence_hash.update(encoded(observation))
        if len(files["samples"]) < limits.samples:
            files["samples"].append(observation)
        if not usable and len(files["problems"]) < limits.samples:
            files["problems"].append(observation)
    files["omitted_samples"] = files["examined"] - len(files["samples"])
    files["omitted_problems"] = max(0, files["anomalies"] - len(files["problems"]))
    files["observations_sha256"] = evidence_hash.hexdigest()
    files["all_entries_examined"] = files["examined"] == files["entries"]

    def document(reference, label):
        try:
            if not isinstance(reference, dict) or not sha(reference.get("sha256")):
                raise ValueError("invalid_reference")
            path = paths.declared(reference.get("path"))
            listed = checked.get(path)
            if not listed or not listed["usable"]:
                raise ValueError("reference_not_verified_in_files")
            ref, body = read_file(path, limits.json_bytes)
            if (body is None or not ref["stable"] or ref["sha256"] != reference["sha256"]
                    or ref["sha256"] != listed["ref"]["sha256"]):
                raise ValueError("reference_hash_size_or_stability")
            obj = decode(body)
            if not isinstance(obj, dict):
                raise ValueError("reference_object_required")
            return obj, ref
        except (OSError, ValueError) as exc:
            issue("bound_document_unavailable", document=label, error=type(exc).__name__)
            return {}, None

    decision, decision_ref = document(bindings.get("decision"), "decision")
    resource, resource_ref = document(decision.get("resource_evidence"), "resource")
    policy = decision.get("policy")
    policy = policy if isinstance(policy, dict) else {}
    allocation = policy.get("finite_allocation")
    allocation = allocation if isinstance(allocation, dict) else {}
    identities = {}
    id_specs = (("decision_id", decision.get("decision_id"), decision_ref, "/decision_id"),
                ("resource_id", resource.get("resource_id"), resource_ref, "/resource_id"),
                ("policy_id", policy.get("policy_id"), decision_ref, "/policy/policy_id"))
    for key, value, ref, pointer in id_specs:
        valid = isinstance(value, str) and 0 < len(value) <= 512
        identities[key] = dict(value=value if valid else None,
                               source=dict(ref, pointer=pointer) if ref else None)
        if not valid:
            issue("identity_unavailable", field=key)
    report["identities"] = identities
    comparisons = {
        "decision_resource_decision": (decision.get("decision_id"), resource.get("decision_id")),
        "decision_policy_decision": (decision.get("decision_id"), allocation.get("decision_id")),
        "resource_policy_resource": (resource.get("resource_id"), allocation.get("resource_id")),
        "resource_policy_policy": (resource.get("policy_id"), policy.get("policy_id")),
    }
    report["identity_consistency"] = {key: a == b if isinstance(a, str) and isinstance(b, str) else None
                                       for key, (a, b) in comparisons.items()}
    for key, equal in report["identity_consistency"].items():
        if equal is not True:
            issue("identity_binding_difference_or_missing", field=key)
    expected = decision.get("registry_before_sha256")
    report["state_comparison"] = dict(expected_sha256=expected if sha(expected) else None,
        expected_source=dict(decision_ref, pointer="/registry_before_sha256") if decision_ref else None,
        equal=None, automatic_failure=False,
        note="A difference is not an automatic failure. Original decision preimage is research_programs_v1.json; "
             "the supplied state may be a different object or a later snapshot. Hermes must assess provenance.")
    if not sha(expected):
        issue("decision_registry_preimage_missing_or_invalid")
    try:
        state_ref, _ = read_file(state_path)
        report["state_comparison"]["current"] = state_ref
        report["state_comparison"]["equal"] = state_ref["sha256"] == expected if sha(expected) else None
        if not state_ref["stable"] or not state_ref["complete"]:
            issue("state_changed_during_read")
    except (OSError, ValueError) as exc:
        issue("state_unreadable_or_unsafe", error=type(exc).__name__)
    manifest_id = manifest.get("manifest_id")
    manifest_ids = {manifest_id} if isinstance(manifest_id, str) and 0 < len(manifest_id) <= 512 else set()
    targets = dict(manifest_path={paths.original(manifest_path)}, manifest_sha256={manifest_ref["sha256"]},
                   manifest_id=manifest_ids, delivery_id=manifest_ids)
    targets.update({key: {item["value"]} if item["value"] is not None else set()
                    for key, item in identities.items()})
    try:
        report["registry"] = scan_registry(registry_path, targets, root_sha, limits)
        report["registry"]["unavailable_targets"] = [key for key, values in targets.items() if not values]
        if not report["registry"]["lookup_complete"]:
            issue("registry_lookup_incomplete_or_damaged")
    except (OSError, ValueError) as exc:
        issue("registry_unreadable_or_unsafe", error=type(exc).__name__)
    report["omitted_issues"] = max(0, report["issue_count"] - len(report["issues"]))
    return report


def publish(path, raw):
    """Atomic no-clobber publication; never create directories or replace a name."""
    path = Path(os.path.abspath(path))
    with directory(path.parent) as parent:
        name = ".preflight-" + secrets.token_hex(16) + ".tmp"
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fchmod(stream.fileno(), 0o444)
                os.fsync(stream.fileno())
            os.link(name, path.name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
        finally:
            os.unlink(name, dir_fd=parent)
        os.fsync(parent)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", help="local frozen qualification/manifest.json")
    parser.add_argument("--local-root", required=True, help="existing physical offline mirror root")
    parser.add_argument("--source-root", help="original absolute Hub path namespace; never opened")
    parser.add_argument("--registry", default="14_ledgers/canonical_delivery_registry.jsonl")
    parser.add_argument("--state", required=True, help="explicit local state snapshot; no implicit substitution")
    parser.add_argument("--output", help="optional NEW immutable report file, existing physical parent required")
    args = parser.parse_args(argv)
    try:
        result = inspect(args.manifest, args.local_root, args.source_root or os.path.abspath(args.local_root),
                         args.registry, args.state)
    except (OSError, ValueError) as exc:
        result = dict(schema="qualification_preflight_observations_v1", authority="none",
                      adjudication_performed=False, issue_count=1,
                      issues=[dict(code="input_unavailable_or_unsafe", error=type(exc).__name__)])
    raw = encoded(result)
    if args.output:
        try:
            publish(args.output, raw)
        except (OSError, ValueError) as exc:
            sys.stdout.buffer.write(encoded(dict(schema="qualification_preflight_output_error_v1",
                authority="none", adjudication_performed=False, error=type(exc).__name__,
                note="Output was not replaced; inspect destination after durability errors.")))
            return 3
    sys.stdout.buffer.write(raw)
    return 2 if result["issue_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
