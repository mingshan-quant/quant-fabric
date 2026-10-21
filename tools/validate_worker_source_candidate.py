#!/usr/bin/env python3
"""Check the R19 Source mapping and compile Python text without importing it."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat

INVENTORY = "evidence/worker213-source-inventory.original.json"
PROVENANCE = "evidence/worker213-source-provenance.json"
INVENTORY_SHA = "cb340225066265cd286a4d2014c88a1a87dabc5a0bcd6a1bfaf7d0b081f8c720"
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


FORWARD = 'evidence/root101-owned-v2-local10-source-forward.json'
FORWARD_SHA = '9d3e81e9e008cfe5a7de95003a1c843f4a4db74b5dc8f5003f5645a3e399103c'
FORWARD_PROGRAMS = {
    'runtime/hub/qf_current_eligible_issuer_r8.py': (18243, '97dd5875133a04ce6d8a4d69a914300848e35b1b1b2797262695d572b63adaa0'),
    'runtime/hub/qf_typed_migration_r2/loaded.py': (13142, '1106ff659520732cbb28571094622bed724769f2246e47565b696e5af40176c4'),
    'runtime/maintenance/local01-forward213/windows_io.py': (26620, '665b72ad8fb2e62cbe812d948275201119d7337358bcb331e506f915a5d75be6'),
    'tools/root_ops/worker213/fixed197_Root_activation_abort_once.Source.py': (16267, '7946e342d7344eab2f00173cb35bf7fb817c7061fa0f8cf39df93e6380e7631c'),
}


def forward_map(root, original_rows, provenance_raw, original_Root_manifest):
    """One closed four-target forward map; historical receipts remain unchanged."""
    raw = checked(root, FORWARD, 16384)
    need(type(FORWARD_SHA) is str and hashlib.sha256(raw).hexdigest() == FORWARD_SHA,
         'exact_four_target_forward_pin')
    forward = json.loads(raw)
    need(forward['schema'] == 'R19_exact_four_target_Source_forward_v1' and
         forward['Source_only'] is True and forward['runtime_GO'] is False and
         forward['publication_or_adoption_proven'] is False and
         forward['old_originals_modified'] is False and
         forward['Root_Source_count'] == 101 and forward['unchanged_Root_Source'] == 99 and
         forward['unchanged_Worker_Source'] == 358 and
         all(forward[k] is False for k in ('Native10_changed',
             'strategy_FT_market_cost_math_recomputed', 'finance_or_task_rows_changed')),
         'finite_forward_Source_scope')
    need(forward['original_worker213_provenance'] == dict(path=PROVENANCE,
         bytes=len(provenance_raw), sha256=hashlib.sha256(provenance_raw).hexdigest()),
         'original_worker213_provenance_preserved')
    historical = {row['target']: row for row in original_rows}
    programs = forward['programs']
    need(type(programs) is list and len(programs) == 4 and
         {r['target'] for r in programs} == set(FORWARD_PROGRAMS), 'closed_forward_targets')
    result = {}
    for row in programs:
        target = row['target']
        need(set(row) == {'target', 'parent', 'current'} and
             row['parent'] == {k: historical[target][k] for k in ('bytes', 'sha256')} and
             (row['current']['bytes'], row['current']['sha256']) == FORWARD_PROGRAMS[target],
             'exact_parent_and_forward_program')
        result[target] = dict(target=target, **row['current'])
    refs = forward['refs']
    need(type(refs) is dict and set(refs) == {'root_freeze', 'root_build', 'root_profile',
         'root_index', 'maintenance_freeze', 'maintenance_P1', 'fixed197_freeze', 'fixed197_P1'},
         'closed_forward_evidence_refs')
    ref_values = list(refs.values()) + [forward['Root_local10_independent_review']]
    need(all(type(v) is dict and set(v) == {'path', 'bytes', 'sha256'} for v in ref_values),
         'actual_forward_review_required')
    need(len({v['path'] for v in ref_values}) == len(ref_values), 'duplicate_forward_evidence')
    for ref in ref_values:
        need(ref['path'].startswith('evidence/') and ref['path'].endswith('.json') and
             type(ref['bytes']) is int and 0 < ref['bytes'] <= 65536,
             'finite_forward_evidence_path_and_size')
        body = checked(root, ref['path'], 65536)
        need(len(body) == ref['bytes'] and hashlib.sha256(body).hexdigest() == ref['sha256'],
             'forward_evidence_whole')
    current_Root = json.loads(checked(root, refs['root_build']['path'], 65536))
    need(set(current_Root['files']) == set(original_Root_manifest['files']) and
         current_Root['source_files'] == 101 and current_Root['unchanged_sources'] == 99 and
         current_Root['service_API_separate'] == original_Root_manifest['service_API_separate'] and
         list(current_Root['immutable_data_artifacts'].values()) ==
             list(original_Root_manifest['immutable_data_artifacts'].values()) and
         current_Root['roles'] == original_Root_manifest['roles'] and
         current_Root['new_grant'] is False and current_Root['runtime_GO'] is False,
         'Root_original101_and_API_held')
    changed = {name for name, ref in current_Root['files'].items()
               if ref != original_Root_manifest['files'][name]}
    need(changed == {'qf_current_eligible_issuer_r8.py', 'qf_typed_migration_r2/loaded.py'},
         'exact_two_changed99_reused')
    for name in changed:
        need(current_Root['files'][name] == {k: result['runtime/hub/' + name][k]
                                           for k in ('bytes', 'sha256')},
             'Root_forward_current_pins')
    for label, field in (('root_profile', 'profile'), ('root_index', 'index')):
        need({k: refs[label][k] for k in ('bytes', 'sha256')} == current_Root[field],
             'current_Root_profile_index_whole')
    return result


def validate(root):
    root = Path(root).resolve()
    raw_inventory = checked(root, INVENTORY, 131072)
    need(hashlib.sha256(raw_inventory).hexdigest() == INVENTORY_SHA, "original_inventory_pin")
    inventory = json.loads(raw_inventory)
    provenance_raw = checked(root, PROVENANCE, 262144)
    provenance = json.loads(provenance_raw)
    need(inventory["worker_version"] == "1.1.23.213" and len(inventory["files"]) == 378,
         "original_version_or378_inventory")
    need(provenance.get("Source_only") is True and
         provenance.get("complete_package_rebuild_proven") is False and
         provenance.get("runtime_loaded_version_proven") is False and
         provenance.get("producer_or_runtime_authority_changed") is False,
         "source_candidate_cannot_claim_runtime_adoption")
    review_ref = provenance["independent_final_interface_review"]
    review_raw = checked(root, review_ref["path"], 32768)
    need(review_ref["path"] == "evidence/worker213-final-interface-review.original.json" and
         len(review_raw) == review_ref["bytes"] == 7385 and
         hashlib.sha256(review_raw).hexdigest() == review_ref["sha256"] ==
         "25d78b1682a04d0f8df4baaf03414c466b5a28fb95db619782af9442e71993f0",
         "actual_final213_independent_review_pin")
    review = json.loads(review_raw)
    need(review["schema"] == "independent_actual213_current_Source_interface_increment_review_v1" and
         review["decision"] == "PASS_CURRENT213_SOURCE_COMPOSITION_OFFLINE_ZIP_INCREMENT_NOT_WINDOWS_ROOT_LOADED_OR_NUMERIC_COMPILER_RC_GO" and
         review["source_only"] is True and review["actual213"]["changed_members"] == 5 and
         review["actual213"]["reused_members"] == 373 and
         review["actual213"]["all378_ZIP_wholejoins_with_manifest_andcomposition"] is True and
         review["actual213"]["publication"] is False and review["actual213"]["native_acceptance"] is False and
         review["actual_facts"]["compiler_exit_code"] == "UNKNOWN_NOT_PERSISTED_BY_FAILED_PARENT" and
         review["historical212_reuse"]["new213_reran190"] is False,
         "review_scope_is_Source_not_runtime")
    original_pins = {
        "evidence/worker213-root101-build.original.json": (20809, "0f9886cb337f3e00b2bcbbc10ee59dccffa9af4823169cbdb5500991eac84775"),
        "evidence/worker213-native10-build.original.json": (1796, "4abaf66d9951b43eedc492030ac3e59a113dc62da9c06807f30094f44ff7f619"),
        "evidence/worker213-composition.original.json": (3051, "46ff7de5d28f70fb8525628eec97ffabba19ce1d5a2a6ee4810477e0feaacf5b"),
        "evidence/worker213-facts-artifact-validation.original.json": (1563, "a85a0d8a51338af974e33c7200229209c6695c47eea23a0fc5ad4d2653d6b5d1"),
    }
    originals = provenance["original_manifests"]
    need(type(originals) is list and len(originals) == 4 and
         {r["path"] for r in originals} == set(original_pins), "original_metadata_coverage")
    for ref in originals:
        raw = checked(root, ref["path"], 65536)
        need((ref["bytes"], ref["sha256"]) == original_pins[ref["path"]] ==
             (len(raw), hashlib.sha256(raw).hexdigest()), "original_metadata_identity")
    mapped = check_mapping(provenance["mapping"], inventory["files"])
    need(mapped == 358, "source_mapping358_required")
    py_count, source_bytes = 0, 0
    rows = [r for r in provenance["mapping"] if "target" in r]
    root_raw = checked(root, "evidence/worker213-root101-build.original.json", 65536)
    need(hashlib.sha256(root_raw).hexdigest() ==
         "0f9886cb337f3e00b2bcbbc10ee59dccffa9af4823169cbdb5500991eac84775",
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
    native_raw = checked(root, "evidence/worker213-native10-build.original.json", 8192)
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
        "evidence/worker213-run-profile.original.json": root_manifest["profile"],
        "evidence/worker213-typed-index.original.json": root_manifest["index"],
        "evidence/worker213-native10-publication.original.json": native["publication"],
        "evidence/worker213-native10-owners.original.json": native["owners"],
    }
    need(type(support) is list and len(support) == len(expected_support) and
         len({r["target"] for r in support}) == len(expected_support), "Source_support_coverage")
    for row in support:
        need({k: row[k] for k in ("bytes", "sha256")} == expected_support.get(row["target"]),
             "Source_support_original_identity")
    ops_ref = provenance["root_operations_manifest"]
    ops_raw = checked(root, ops_ref["path"], 8192)
    need(ops_ref["path"] == "evidence/worker213-root-operations-freeze.original.json" and
         len(ops_raw) == ops_ref["bytes"] == 4536 and
         hashlib.sha256(ops_raw).hexdigest() == ops_ref["sha256"] ==
         "fbff3ecf26149c7f4556c7be8c415252738a83d70d7d33c9a976799bf8762161",
         "Root_operations_Source_manifest")
    ops_original = {r["path"]: r for r in json.loads(ops_raw)["files"]}
    ops = provenance["operational_support"]
    ops_names = {"API-owner-scope.json", "binding.json", "candidate/run-tls.sh", "candidate/run.sh",
                 "fixed197_Root_activation_abort_once.Source.py", "fixed_API_plain_Source_group.Source.py",
                 "readonly_pre_API_fixed_targets.Source.py", "root_original_TLS_only_control_once.Source.py",
                 "root_original_TLS_only_rollout.Source.py"}
    need(type(ops) is list and len(ops) == 9 and {r["source"] for r in ops} == ops_names,
         "fixed_Root_operations_coverage")
    for row in ops:
        ref = ops_original[row["source"]]
        need(row["target"] == "tools/root_ops/worker213/" + row["source"] and
             {k: row[k] for k in ("bytes", "sha256")} == {k: ref[k] for k in ("bytes", "sha256")},
             "fixed_Root_operations_identity")
    maintenance = provenance["finite_maintenance_Source"]
    mref = maintenance["manifest"]
    mraw = checked(root, mref["path"], 8192)
    need(mref["path"] == "evidence/worker213-maintenance-source-freeze.original.json" and
         (len(mraw), hashlib.sha256(mraw).hexdigest()) == (mref["bytes"], mref["sha256"]) ==
         (2324, "9cc7a4275e67dbb7f450e441979a6c14a0f8975f54d96d80da5d86411fc75339"),
         "finite_maintenance_frozen_Source")
    programs = {r["path"]: r for r in json.loads(mraw)["program_files"]}
    maintenance_rows = maintenance["mapped_programs"]
    need(len(maintenance_rows) == 3 and {r["source"] for r in maintenance_rows} ==
         {"fixed_forward213.py", "windows_io.py", "bootstrap_fixed_forward213.ps1"} and
         maintenance["actual_windows_execution"] is False,
         "finite_maintenance_Source_not_execution")
    extra = []
    for row in maintenance_rows:
        need(row["target"] == "runtime/maintenance/local01-forward213/" + row["source"],
             "finite_maintenance_canonical_target")
        extra.append(dict(target=row["target"], **{k: programs[row["source"]][k] for k in ("bytes", "sha256")}))
    lifecycle = maintenance["deduplicated_lifecycle"]
    need(lifecycle == "runtime/worker/qf_worker_lifecycle.py", "lifecycle_deduplicated_target")
    extra.append(dict(target=lifecycle, **{k: programs["lifecycle.original.py"][k] for k in ("bytes", "sha256")}))
    mr = maintenance["review"]
    raw = checked(root, mr["path"], 16384)
    need(mr["path"] == "evidence/worker213-maintenance-review.original.json" and
         (len(raw), hashlib.sha256(raw).hexdigest()) == (mr["bytes"], mr["sha256"]) ==
         (6129, "dfbf496ae9913d3ae0a1ef88ca286f3f0405090844a3f2fe04d920d9341baae4"),
         "maintenance_independent_Source_review")
    publication = provenance["corrective_publication_Source"]
    pref = publication["manifest"]
    praw = checked(root, pref["path"], 8192)
    need(pref["path"] == "evidence/worker213-corrective-publication-r2-freeze.original.json" and
         (len(praw), hashlib.sha256(praw).hexdigest()) == (pref["bytes"], pref["sha256"]) ==
         (1717, "33462c1fcc2aaec8448f965cb9741fb6f1b65405242341bedb1108be06b2f17c"),
         "corrective_publication_frozen_Source")
    pr = publication["review"]
    raw = checked(root, pr["path"], 16384)
    need(pr["path"] == "evidence/worker213-corrective-publication-review.original.json" and
         (len(raw), hashlib.sha256(raw).hexdigest()) == (pr["bytes"], pr["sha256"]) ==
         (6394, "32b1483ab0d8d35322267d3d7abc56ec14eb496ad19bca1abd9929551fb85097"),
         "corrective_publication_independent_review")
    programs = json.loads(praw)["files"]
    br = publication["budget_review"]
    raw = checked(root, br["path"], 4096)
    need(br["path"] == "evidence/worker213-corrective-publication-r2-budget-review.original.json" and
         (len(raw), hashlib.sha256(raw).hexdigest()) == (br["bytes"], br["sha256"]) ==
         (1224, "b161ac65695804019fcdaf2f14cbed1ff57cd1ac65e44b32a70ceab51e28102d"),
         "fixed_publication_budget_review")
    original = publication["historical_r1_manifest"]
    raw = checked(root, original["path"], 4096)
    need(original["path"] == "evidence/worker213-corrective-publication-freeze.original.json" and
         (len(raw), hashlib.sha256(raw).hexdigest()) == (original["bytes"], original["sha256"]) ==
         (1721, "d83e5a659a1488ddf3bf417590b703317604cef1cb2c287dcc9eeeb870f80135"),
         "original_publication_Source_preserved")
    prows = publication["programs"]
    need(len(prows) == 4 and {r["source"] for r in prows} == {
         "publish_corrective213.Source.py", "corrective213_guard.Source.py",
         "original197_binding_readonly.Source.py", "bind_corrective213_source.Source.py"} and
         publication["actual_publication"] is False, "corrective_publication_Source_scope")
    for row in prows:
        need(row["target"] == "tools/root_ops/worker213/corrective-publication/" + row["source"],
             "corrective_publication_canonical_target")
        extra.append(dict(target=row["target"], **{k: programs[row["source"]][k] for k in ("bytes", "sha256")}))
    all_rows = rows + hubs + support + ops + extra
    forwards = forward_map(root, all_rows, provenance_raw, root_manifest)
    for historical_row in all_rows:
        row = forwards.get(historical_row["target"], historical_row)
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
    return {"schema": "qf.worker213.source-contract-check.v1", "ok": True,
            "original_inventory_entries": 378, "mapped_Worker_Source": mapped,
            "excluded_external_inputs": 378 - mapped, "Hub_consumers": len(hubs), "native10_deduplicated": len(native_rows),
            "Source_support_files": len(support), "Root_operation_Source_files": len(ops),
            "finite_maintenance_programs": 3, "maintenance_runtime_adoption_proven": False,
            "explicit_forward_Source_targets": len(forwards), "Root_Source_reused": 99,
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
