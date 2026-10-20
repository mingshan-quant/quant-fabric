#!/usr/bin/env python3
"""Check the R19 Source mapping and compile Python text without importing it."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat

INVENTORY = "evidence/worker209-source-inventory.original.json"
PROVENANCE = "evidence/worker209-source-provenance.json"
INVENTORY_SHA = "d88c109bc781ddbe68c236f4da5bed209ee291b448c8c36b4abfd6f4273ddaf1"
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
HUB_NAMES = {
    "development_economic_interpretation.py", "qf_ft9_received_cost_r1.py",
    "ft9_original_qf_ft9_exact_r4_adapter_r2.py",
    "qf_current_eligible_p_r8.py", "qf_current_eligible_issuer_r8.py",
    "research_deterministic_grant.py", "qf_finite_namespace_issuer_r19.py",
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
    need(inventory["worker_version"] == "1.1.23.209" and len(inventory["files"]) == 354,
         "original_version_or354_inventory")
    need(provenance.get("Source_only") is True and
         provenance.get("complete_package_rebuild_proven") is False and
         provenance.get("runtime_loaded_version_proven") is False and
         provenance.get("producer_or_runtime_authority_changed") is False,
         "source_candidate_cannot_claim_runtime_adoption")
    mapped = check_mapping(provenance["mapping"], inventory["files"])
    need(mapped == 334, "source_mapping334_required")
    py_count, source_bytes = 0, 0
    rows = [r for r in provenance["mapping"] if "target" in r]
    hubs = provenance["Hub_pair"]
    need(type(hubs) is list and len(hubs) == 7 and
         {PurePosixPath(r["target"]).name for r in hubs} == HUB_NAMES,
         "seven_original_Hub_Source_leaves_required")
    for row in hubs:
        need(row["target"] == "runtime/hub/" + PurePosixPath(row["source"]).name,
             "canonical_Hub_target")
    for row in rows + hubs:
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
    return {"schema": "qf.worker209.source-contract-check.v1", "ok": True,
            "original_inventory_entries": 354, "mapped_Worker_Source": mapped,
            "excluded_external_inputs": 354 - mapped, "Hub_consumers": len(hubs),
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
