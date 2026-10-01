#!/usr/bin/env python3
"""Verify this bounded negative audit from pinned local evidence; never access Hub."""
import hashlib
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def deny_mutation(event, args):
    if event == "open":
        mode, flags = args[1], args[2]
        if (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
            isinstance(flags, int)
            and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        ):
            raise PermissionError("read-only verifier")
    if event.startswith(("socket.", "subprocess.")) or event in {
        "os.system", "os.remove", "os.rename", "os.rmdir", "os.mkdir",
        "os.link", "os.symlink", "os.truncate", "os.chmod", "os.chown",
    }:
        raise PermissionError("no network, subprocess or filesystem mutation")


sys.addaudithook(deny_mutation)


def pairs_unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("non-finite JSON constant: " + value)


def decode(raw):
    return json.loads(raw.decode("utf-8", "strict"),
                      object_pairs_hook=pairs_unique, parse_constant=reject_constant)


def read_small(path):
    with path.open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("bounded input exceeded")
    return raw


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


index = decode(read_small(HERE / "source-index.json"))
decision = decode(read_small(HERE / "audit-manifest.json"))
root = Path(index["path_base"]).resolve()
sources = {}
raw_sources = {}
pins = []
for row in index["sources"]:
    path = (root / row["path"]).resolve(strict=True)
    if root not in path.parents:
        raise ValueError("source outside fixed local mission")
    raw = read_small(path)
    if sha(raw) != row["sha256"]:
        raise ValueError("source drift: " + row["id"])
    raw_sources[row["id"]] = raw
    if path.suffix == ".json":
        sources[row["id"]] = decode(raw)
    pins.append({"id": row["id"], "bytes": len(raw), "sha256": sha(raw)})

checks = []


def check(name, condition):
    if not condition:
        raise AssertionError(name)
    checks.append(name)


closure = sources["closure"]
intake = sources["intake"]
items = {row["id"]: row for row in intake["items"]}
proofs = closure["original_proofs"]
check("delete_manifest_empty", decision["delete_manifest"] == [])
check("no_execution_authority", decision["execution_allowed"] is False)
check("no_credited_or_actual_release", decision["credited_net_release_bytes"] == 0
      and decision["actual_released_bytes"] == 0)
check("safe_flags_unchanged", decision["safe_flags_changed"] is False
      and closure["safe_flags_changed"] is False)
check("two_prior_unsafe_unknown_proofs", len(proofs) == 2 and all(
    p["fields"]["safe"] is False and p["fields"]["status"] == "ABSTAIN_UNKNOWN"
    for p in proofs))
check("exact_cache_paths", [p["target"] for p in proofs] == decision["old_caches"]["paths"])
check("no_qualified_edge", closure["qualified_edges"] == []
      and closure["deletion_authorized_by_collector"] is False)
check("seven_and_two_declared_references",
      [len(p["consumers"]["text"]) for p in proofs] == [7, 2])
check("seven_unique_declared_references",
      len({p for proof in proofs for p in proof["consumers"]["text"]}) == 7)
check("seven_distinct_unknown_edges", len(closure["original_unknown_edges"]) == 7)
check("only_generic_reader_not_application",
      len(closure["reader_sources"]) == 1 and
      closure["reader_sources"][0]["calls"]["role"] ==
      "GUARD_GENERIC_TEXT_GRAPH_READER_NOT_APPLICATION_READER" and
      closure["reader_sources"][0]["calls"]["all_modes_reviewed"] is False)
check("r4_independent_review_is_code_scope_only",
      sources["r4_manifest"]["d73_review"]["native_visibility_acceptance"] == "NOT_PERFORMED")
check("metadata_not_release",
      decision["old_caches"]["metadata"]["unique_regular_allocated_bytes"]
      - decision["old_caches"]["metadata"]["all_selected_links_potential_bytes"]
      == 285663232)
check("approx_gap_not_exact_fresh_df",
      decision["current_context"]["needed_net_release_bytes_approx"]
      - decision["old_caches"]["metadata"]["all_selected_links_potential_bytes"]
      == decision["old_caches"]["approx_gap_even_if_all_potential_net_released_bytes"])
check("109_never_recredited",
      decision["current_context"]["already_cleaned_names_excluded"] == 109
      and decision["current_context"]["already_cleaned_new_credit_bytes"] == 0)
check("no_unconditional_hub_probe",
      decision["main_next_step"]["unconditional_fresh_hub_probe_requested"] is False)

old_dnf = {r["path"]: r for r in sources["dnf_manifest"]["items"]}
dnf = items["native_dnf_dbcache"]["dbcache_files"]
check("dnf_same_17_names", len(dnf) == 17 and {r["path"] for r in dnf} == set(old_dnf))
check("dnf_historical_allocation", sum(r["identity"]["blocks"] * 512 for r in dnf)
      == decision["native_dnf"]["historical_allocated_bytes"])
check("dnf_old_execution_not_new", sources["dnf_execution"]["files_deleted"] == 17
      and sources["dnf_execution"]["exact_deleted_allocated_bytes"] == 112037888
      and decision["native_dnf"]["credited_bytes"] == 0)
changed_names = [
    r["path"] for r in dnf
    if any(r["identity"][key] != old_dnf[r["path"]][key]
           for key in ("dev", "ino", "ctime_ns", "mtime_ns", "size", "nlink"))
]
failed = sources["failed_copy"]["raw"]["state-online-preimage.db.cold-receipt.json"]["value"]
check("failed_copy_protected_audit_not_rollback",
      failed["archive"] == decision["failed_copy"]["path"]
      and failed["role"] == "UNQUALIFIED_FAILED_COPY_AUDIT_ONLY"
      and failed["rollback_qualified"] is False
      and failed["source_hot_copy_removed"] is True)
held = next(r for r in sources["held"]["items"]
            if r["path"] == decision["temporary_tree"]["path"])
check("tmp_is_recovery_not_disposable",
      held["decision"] == "HOLD_NO_EXECUTABLE_DELETE"
      and held["classification"] == "POTENTIAL_RECOVERY_COPY"
      and held["observed_allocated_bytes"] == 1536278528)
check("test_fixture_paths_are_exact",
      [sources["dnf_canary"]["fixture"], sources["dnf_locks"]["fixture"]]
      == decision["named_native_test_fixtures"]["paths"])
check("recurring_roots_have_no_exact_new_leaf_manifest",
      [items[k]["path"] for k in ("current_uv_archive", "current_pip_http")]
      == decision["recurring_cache_roots"]["paths"])
check("protected_target_ids_bound_to_originals",
      set(decision["protected"]["target_ids"]) <= set(items))
for row in index["sources"]:
    check("source_unchanged_" + row["id"],
          sha(read_small(root / row["path"])) == row["sha256"])

edges = []
objects = {r["path"]: r for r in closure["objects"]}
for edge in closure["original_unknown_edges"]:
    parent = objects[edge["parent"]]
    pointers = [m["pointer"] for m in parent["json"]["child_mentions"]
                if m["child_path"] == edge["child"]]
    check("unknown_edge_exact_pointer_" + str(len(edges)), len(pointers) == 1)
    child = objects[edge["child"]]
    edges.append({
        "parent": edge["parent"], "parent_sha256": parent["source"]["sha256"],
        "parent_pointer": pointers[0], "child": edge["child"],
        "child_sha256": child["source"]["sha256"], "child_bytes": child["source"]["bytes"],
        "child_parse_status": child["json"]["status"],
        "dependency_classification": "UNKNOWN_NOT_RUNTIME_PROOF_OR_AUDIT_EXEMPTION",
    })

result = {
    "schema": "capacity_audit_local_verification_v1",
    "status": "PASS_LOCAL_EVIDENCE_CHECKS_NOT_HUB_ACCEPTANCE",
    "checks_passed": len(checks), "checks": checks,
    "input_files": pins,
    "total_pinned_input_bytes": sum(p["bytes"] for p in pins),
    "pinned_inputs_unchanged": True,
    "deletion_manifest_empty": True,
    "hub_executed": False,
    "dnf_names_with_changed_identity_between_old_snapshots": changed_names,
    "dnf_exact_historical_names_not_delete_manifest": [r["path"] for r in dnf],
    "exact_unknown_edges_not_deletion_targets": edges,
    "protected_exact_paths": [
        items[key]["path"] for key in decision["protected"]["target_ids"]
    ],
    "no_independent_qualification_inferred_from_test_pass": True,
}
print(json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True))
