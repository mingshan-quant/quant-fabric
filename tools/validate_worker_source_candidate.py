#!/usr/bin/env python3
"""Check the R19 Source mapping and compile Python text without importing it."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat

INVENTORY = "evidence/worker212-source-inventory.original.json"
PROVENANCE = "evidence/worker212-source-provenance.json"
INVENTORY_SHA = "83b3ddb772d926cd7019a56d7a3b922b30473f8ae80a6121c2032f426a46b185"
SOURCE_EXTENSIONS = {".py", ".ps1", ".json", ".txt", ".mjs", ".patch", ".diff", ".md"}
PROTECTED_INPUTS = {
    "D_readonly_binding.local-01.json", "d_drive_storage_policy.readonly.json",
    "freqtrade_staged_upgrade_policy.json", "worker_config.local-01.example.json",
    "JOIN_LOCAL_01.txt", "D-scope-r10/OWNER_SOURCE.raw.md",
    "D-scope-r10/SOP-2.19.raw.md", "D-scope-r10/scope-extension.json",
    "harness-maintenance-20261008/OFFICIAL.json",
    "harness-maintenance-20261008/SCOPE.md", "harness-maintenance-20261008/SOP.md",
    "freqtrade-staged/original-install-request.json",
    "freqtrade-staged/original-install-receipt.json",
    "freqtrade-core-r2/tests/freqtrade_core_child_bridge_r4/CLI_ABI_EVIDENCE.json",
    "freqtrade-core-r2/tests/freqtrade_core_child_bridge_r4/ORIGINAL_READBACK.json",
    "freqtrade-core-r2/tests/freqtrade_core_child_bridge_r4/REAL_AUDIT_EVIDENCE.json",
    "freqtrade-core-r2/tests/freqtrade_core_child_bridge_r4/TEST_RESULT.json",
}

def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def relative(name):
    need(type(name) is str and name and "\\" not in name and ":" not in name,
         "relative_path_required")
    path = PurePosixPath(name)
    need(not path.is_absolute() and all(p not in ("", ".", "..") for p in name.split("/")),
         "relative_path_required")
    return path


def check_mapping(rows, original):
    need(type(rows) is list and type(original) is list, "mapping_list_required")
    inventory = {r["path"]: r for r in original}
    need(len(inventory) == len(original), "duplicate_inventory_source")
    seen, targets = set(), set()
    for row in rows:
        source = row["source"]
        path = relative(source)
        need(source in inventory and source not in seen, "missing_or_duplicate_source")
        seen.add(source)
        ref = inventory[source]
        if row["disposition"] == "EXCLUDED_FROM_CANDIDATE_COPY":
            need("target" not in row and row.get("reason"), "excluded_target_or_reason")
            size, digest = row["source_bytes"], row["source_sha256"]
        else:
            need(source not in PROTECTED_INPUTS and path.suffix in SOURCE_EXTENSIONS,
                 "external_input_or_binary_not_source")
            need(row["disposition"] in {"ADD", "UPDATE", "UNCHANGED"}, "unknown_disposition")
            target = row["target"]
            relative(target)
            need(target == "runtime/worker/" + source and target not in targets,
                 "canonical_target_or_duplicate")
            targets.add(target)
            size, digest = row["bytes"], row["sha256"]
        need(type(size) is int and size == ref["size_bytes"] and digest == ref["sha256"],
             "original_inventory_identity_mismatch")
    need(seen == set(inventory), "incomplete_original_inventory_coverage")
    return len(targets)


def checked(root, name, bound=2 * 1024 * 1024):
    path = root.joinpath(*relative(name).parts)
    need(not any(p.is_symlink() for p in (path, *path.parents)), "symlink_not_source")
    before = path.stat()
    need(stat.S_ISREG(before.st_mode) and 0 <= before.st_size <= bound, "regular_source_byte_bound")
    raw = path.read_bytes()
    after = path.stat()
    need(len(raw) == before.st_size and
         (before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
         (after.st_size, after.st_mtime_ns, after.st_ctime_ns), "source_changed_while_reading")
    return raw


def validate(root):
    root = Path(root).resolve()
    raw_inventory = checked(root, INVENTORY, 131072)
    need(hashlib.sha256(raw_inventory).hexdigest() == INVENTORY_SHA, "original_inventory_pin")
    inventory = json.loads(raw_inventory)
    provenance = json.loads(checked(root, PROVENANCE, 262144))
    need(inventory["worker_version"] == "1.1.23.212" and len(inventory["files"]) == 378,
         "original_version_or378_inventory")
    need(provenance.get("Source_only") is True and
         provenance.get("complete_package_rebuild_proven") is False and
         provenance.get("runtime_loaded_version_proven") is False and
         provenance.get("producer_or_runtime_authority_changed") is False,
         "source_candidate_cannot_claim_runtime_adoption")
    review_ref = provenance["independent_final_interface_review"]
    review_raw = checked(root, review_ref["path"], 32768)
    need(review_ref["path"] == "evidence/worker212-final-interface-review.original.json" and
         len(review_raw) == review_ref["bytes"] == 24208 and
         hashlib.sha256(review_raw).hexdigest() == review_ref["sha256"] ==
         "04e83d65d8c58b1e6a041e6a62ea6b53a04e2518065b3737de23fdab0a9eebf4",
         "actual_final212_independent_review_pin")
    review = json.loads(review_raw)
    need(review["total"] == review["passed"] == 190 and
         review["Source_only_not_published_or_adopted"] is True,
         "review_scope_is_Source_not_runtime")
    mapped = check_mapping(provenance["mapping"], inventory["files"])
    need(mapped == 358, "source_mapping358_required")
    py_count, source_bytes = 0, 0
    rows = [r for r in provenance["mapping"] if "target" in r]
    root_raw = checked(root, "evidence/worker212-root101-build.original.json", 65536)
    need(hashlib.sha256(root_raw).hexdigest() ==
         "2dfa149f20aefe1312b299db8c412b2f243184bf5ccf732ce5b5f1e1afcf5e94",
         "original_Root101_manifest_pin")
    root_manifest = json.loads(root_raw)
    hubs = provenance["Hub_pair"]
    need(type(hubs) is list and len(hubs) == 101 and
         len(root_manifest["files"]) == 101, "original101_Root_Source_required")
    expected_hubs = {"runtime/hub/" + n: ref for n, ref in root_manifest["files"].items()}
    need(len({r["target"] for r in hubs}) == 101, "duplicate_Root_Source_target")
    for row in hubs:
        ref = expected_hubs.get(row["target"])
        need(ref is not None and row["bytes"] == ref["bytes"] and
             row["sha256"] == ref["sha256"] and
             row["source"] == root_manifest["source_directory"] + "/" +
             row["target"].removeprefix("runtime/hub/"), "canonical_Root101_identity")
    native_raw = checked(root, "evidence/worker212-native10-build.original.json", 8192)
    need(hashlib.sha256(native_raw).hexdigest() ==
         "4abaf66d9951b43eedc492030ac3e59a113dc62da9c06807f30094f44ff7f619",
         "original_native10_manifest_pin")
    native = json.loads(native_raw)
    native_rows = provenance["native10_same_Source_refs"]
    need(len(native_rows) == 10 and len({r["target"] for r in native_rows}) == 10,
         "native10_Source_coverage")
    for row in native_rows:
        name = row["target"].removeprefix("runtime/hub/")
        need(row["target"] in expected_hubs and
             row["sha256"] == native["source_pins"].get(name) == expected_hubs[row["target"]]["sha256"] and
             row["bytes"] == expected_hubs[row["target"]]["bytes"] and
             row["source"] == native["source_directory"] + "/" + name,
             "native10_deduplicated_exact_Source")
    support = provenance["support"]
    expected_support = {
        "runtime/api/main.py": root_manifest["service_API_separate"],
        "runtime/hub/OWNED_V2_STRATEGY_BUILD_FACTS.json":
            next(iter(root_manifest["immutable_data_artifacts"].values())),
        "evidence/worker212-run-profile.original.json": root_manifest["profile"],
        "evidence/worker212-typed-index.original.json": root_manifest["index"],
        "evidence/worker212-native10-publication.original.json": native["publication"],
        "evidence/worker212-native10-owners.original.json": native["owners"],
    }
    need(type(support) is list and len(support) == len(expected_support) and
         len({r["target"] for r in support}) == len(expected_support), "Source_support_coverage")
    for row in support:
        need({k: row[k] for k in ("bytes", "sha256")} == expected_support.get(row["target"]),
             "Source_support_original_identity")
    for row in rows + hubs + support:
        raw = checked(root, row["target"])
        need(len(raw) == row["bytes"] and hashlib.sha256(raw).hexdigest() == row["sha256"],
             "mapped_Source_bytes_or_hash")
        raw.decode("utf-8")
        if row["target"].endswith(".py"):
            compile(raw, str(root / row["target"]), "exec", dont_inherit=True, optimize=0)
            py_count += 1
        source_bytes += len(raw)
    legacy = provenance["historical_source_manifest"]
    need(hashlib.sha256(checked(root, legacy["path"], 16 * 1024 * 1024)).hexdigest() ==
         legacy["sha256"], "historical_manifest_changed")
    for name, digest in provenance["historical_tests_unchanged"].items():
        need(hashlib.sha256(checked(root, name)).hexdigest() == digest,
             "historical_acceptance_test_changed")
    return {"schema": "qf.worker212.source-contract-check.v1", "ok": True,
            "original_inventory_entries": 378, "mapped_Worker_Source": mapped,
            "excluded_external_inputs": 378 - mapped, "Hub_consumers": len(hubs), "native10_deduplicated": len(native_rows),
            "Source_support_files": len(support),
            "Python_text_compiled_without_execution": py_count,
            "mapped_Source_bytes": source_bytes, "network_calls": 0,
            "business_module_imports": 0, "production_writes": 0,
            "complete_rebuild_or_adoption_proven": False}


if __name__ == "__main__":
    try:
        result = validate(Path(__file__).resolve().parents[1])
    except (OSError, ValueError, TypeError, KeyError, SyntaxError) as error:
        # Export the fixed class only, not Source lines or secret-bearing values.
        result = {"ok": False, "error_class": type(error).__name__,
                  "scope": "Source_identity_mapping_and_syntax_only"}
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if result["ok"] else 1)
