"""183 v5 diagnostic publication: original169 transaction and170 binding only."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import types

BASE = Path(__file__).resolve().parent
HUB_RELEASE = Path("/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release183-v5/main-transport")
AUTHOR = "01a1249e-d757-70c0-be6b-397eb15fa0ac"
REVIEWER = "01a12469-ab95-7950-b017-861ed7189976"
SCOPE = "worker183_actual182_preserving_claimed_diagnostic_v5_readonly"
VERDICT = "QUALIFIED_WORKER183_CLAIMED_DIAGNOSTIC_V5_PUBLICATION"
ADAPTER_SHA = "bc1be304f41e2191cc86028ad105f4ba2127212b66da07bc42f57dea1ec1fbab"
ENGINE_SHA = "66913246b39e5597c902277e6f8c8877c8606355a0db9409dc2faed315548ae6"
SOURCE_GO_SHA = "4c8d8393d9789e3b8eb9ada019f1aeade203617c2ef55f930ae8bb77968e41d4"
CLOUD_SOURCE_GO_SHA = "4c8d8393d9789e3b8eb9ada019f1aeade203617c2ef55f930ae8bb77968e41d4"
PACKAGE_GO_SHA = '9731224de211ff0fdb79e4ff57ace2cd1c8110f3b4de10d50320bd66d22cc3f7'
CLOUD_MANIFEST_SHA = "bb7a7028c131c8e58f850bb98085667e04cb9708fb63c3f4b7c32c4d68183633"
FIXED_CONFIG_SHA = "069861a8640c71e0688d81558eb9c674cf0ae148b0f8c435d435721e35fdb7fa"
CONTRACT_SHA = '17722e0d14bbcfb4d796e47ff70a4fa281a65cf7f9aa9d58f26934cd5d7bb8d6'
CORRECTION_RECEIPT_SHA = '5679a0121f59188a4eef2d22cf960be37f251c0420c2864988c85840b51669a2'
SOURCE_QUAL_SHA = "f2353cec26236a50ecae15cf52e285db52a2553d6d4fae75309d2ea606b03771"
ORIGINAL_CONTRACT_SHA = "4cc0b9294e58b3a82fa470d9b0592ba972254456892176fddfbacd6d361a7a5a"
BUILD_SHA = "d11a3ee1fd7f7940624882f159d054deac78b45d7882a60812029a08b382dfb1"
INSTALL_SHA = "7bb44a859236e7a59b31d4914889306387156cf0ac7eceb7aa29d7ac4723c7af"
BLOCKED_R1_PACKAGE = "98280b54122b577e318d063ea8673423be16cb3603a34aaf7e370bed26f91136"
OLD = {
    "package_sha256": "0b0638db08eabb58e27b099c1aab472a6d4dff88a8d2991db7452e805d2fbfb4",
    "manifest_sha256": "950dd8fde3466f2bcaff860eb6ff9dbaa57a7bde33097bec0b5036f53a669c69",
    "source_hash": "041365df7a1ccb38ca2491cd965e89e597d9f7b538f5b8d136b4ae721a9cc2ed",
    "manifest_identity_hash": "496e0032a199a19ecbd9f9c9ce287ce7565fdc44172cd9509f7e9efbf88c00df",
}
FALSE_AUTHORITY = ("Provider_authorized", "new_budget_authorized", "engine_authorized",
                   "model_execution_authorized", "freqtrade_switch_authorized",
                   "first_adopt_mutation_qualified", "research_grant", "resource_grant",
                   "Hermes_signature", "Registry_signature", "native_Windows_already_passed")
sha = lambda raw: hashlib.sha256(raw).hexdigest()

def need(ok, code):
    if not ok:
        raise ValueError(code)

def require_release_open(base=BASE):
    return identity(base)

def read(path, limit=4 * 1024 * 1024):
    path = Path(path)
    st = path.lstat()
    need(path.is_file() and not path.is_symlink() and st.st_nlink == 1,
         "plain_single_file:" + path.name)
    need(0 <= st.st_size <= limit, "file_bound:" + path.name)
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
        end = os.fstat(stream.fileno())
    after = path.stat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    need(len(raw) <= limit and identity(st) == identity(end) == identity(after),
         "file_changed:" + path.name)
    return raw

def pinned(path, digest):
    need(isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest), "full_sha_required")
    raw = read(path)
    need(sha(raw) == digest, "identity_mismatch:" + Path(path).name)
    return raw

def identity(base=BASE):
    value = json.loads(read(base / "RELEASE_IDENTITY.json"))
    need(value["worker_version"] == "1.1.23.183" and value["scope"] == SCOPE, "release_scope")
    for key in ("package_sha256", "manifest_sha256", "source_hash",
                "manifest_identity_hash", "binding_delta_manifest_sha256"):
        need(isinstance(value.get(key), str) and re.fullmatch("[0-9a-f]{64}", value[key]),
             "final_identity_required:" + key)
    authors = value.get("author_thread_ids")
    need(isinstance(authors, list) and authors == [AUTHOR]
         and all(isinstance(x, str) and re.fullmatch("[0-9a-f-]{36}", x) for x in authors),
         "transport_author_identity_required")
    need(value.get("assembly_author") == "Ohm"
         and sha(read(base / "BUILD_IDENTITY_ORIGINAL.json")) == BUILD_SHA
         and value.get("assembly_build_identity_sha256") == BUILD_SHA,
         "frozen_assembly_author_and_identity_required")
    need(value["package_sha256"] != BLOCKED_R1_PACKAGE
         and value.get("source_candidate_manifest_sha256") == CLOUD_MANIFEST_SHA
         and value.get("source_review_sha256") == SOURCE_GO_SHA,
         "v5_only_no_old_release_reactivation")
    build = json.loads(pinned(base / "BUILD_IDENTITY_ORIGINAL.json", BUILD_SHA))
    need(all(value[k] == build[k] for k in
             ("worker_version", "package_sha256", "manifest_sha256", "source_hash", "manifest_identity_hash")),
         "exact_frozen183_build_required")
    need(build["base_identity"] == dict(OLD, worker_version="1.1.23.182")
         and build["source_manifest_sha256"] == CLOUD_MANIFEST_SHA
         and build["source_review_sha256"] == SOURCE_GO_SHA,
         "actual182_preimage_and_v5_source")
    return value


def source_binding(base):
    import copy
    original = json.loads(pinned(base / "source/DIAGNOSTIC_CONTRACT_ORIGINAL.json", ORIGINAL_CONTRACT_SHA))
    corrected = json.loads(pinned(base / "source/DIAGNOSTIC_CONTRACT_FINAL.json", CONTRACT_SHA))
    correction = json.loads(pinned(base / "source/CONTRACT_CORRECTION_RECEIPT.json", CORRECTION_RECEIPT_SHA))
    install = json.loads(pinned(base / "source/INSTALL_DELTA.json", INSTALL_SHA))
    expected = copy.deepcopy(original)
    expected["caller_contract"]["params"]["D_source_preflight"] = install["selector"]
    expected["caller_contract"]["D_project_observer_mode_source_sha256"] = install["new_members"][0]["sha256"]
    expected["worker_insertion_sha256"] = install["worker_insertion"]["sha256"]
    need(corrected == expected, "exact_three_field_v5_correction_only")
    need(correction["schema"] == "bounded_metadata_only_review_v1"
         and correction["verdict"] == "LIMITED_SOURCE_GO" and correction["must_fix"] == []
         and correction["old_contract_sha256"] == ORIGINAL_CONTRACT_SHA
         and correction["new_contract_sha256"] == CONTRACT_SHA
         and correction["failed"] == 0
         and any(row["sha256"] == CONTRACT_SHA and row["bytes"] == len(read(base / "source/DIAGNOSTIC_CONTRACT_FINAL.json"))
                 for row in correction["sources"]), "actual_Cloud_three_field_correction_review")
    source = json.loads(pinned(base / "review/source-results.json", SOURCE_GO_SHA))
    qualification = json.loads(pinned(base / "source/SOURCE_QUALIFICATION_FINAL.json", SOURCE_QUAL_SHA))
    need(source["schema"] == "independent_native_directory_eof_v5_source_review_r1"
         and source["verdict"] == qualification["verdict"] == "LIMITED_SOURCE_GO"
         and source["must_fix"] == []
         and source["snapshot"]["sha256"] == qualification["snapshot"]["sha256"]
         == "7aedad9a79b4ec8e0f83c39ceaa1e44644309d5029fd7e3526988265f19893ef"
         and qualification["non_author_review"]["sha256"] == SOURCE_GO_SHA
         and qualification["contract"]["sha256"] == ORIGINAL_CONTRACT_SHA
         and qualification["install_definition"]["sha256"] == INSTALL_SHA,
         "actual_Cloud_v5_source_qualification_original_preserved")
    prefix = "verification/d-native-directory-eof-v5-source-snapshot-r1/"
    pins = {}
    for row in source["sources"]:
        need(row["path"].startswith(prefix), "source_review_path")
        pins[row["path"][len(prefix):]] = row["sha256"]
    for row in install["new_members"] + [install["worker_insertion"]]:
        need(pins.get(row["source"]) == row["sha256"], "reviewed_v5_member")
    need(install["actual_worker_preimage_sha256"] == OLD["source_hash"]
         and install["actual_package_preimage_sha256"] == OLD["package_sha256"]
         and corrected["producer_source_pins"] == install["new_members"],
         "reviewed_exact182_preimage")
    cfg = json.loads(pinned(base / "source/FIXED_CONFIG.json", FIXED_CONFIG_SHA))
    params = cfg["params_template"]
    caller = corrected["caller_contract"]
    need(cfg["task_type"] in caller["task_type"], "original_task_type")
    for key, expected_value in caller["params"].items():
        value = params[key]
        need(value in expected_value if type(expected_value) is list else
             type(value) is type(expected_value) and value == expected_value, "corrected_caller_param:" + key)
    need(not set(caller["forbidden_params"]) & set(params), "forbidden_scope")
    return corrected


def forbid_authority(review, authors):
    reviewer = review.get("reviewer_thread_id")
    need(reviewer == REVIEWER and reviewer not in
         {*authors, "019e40ff-ce83-7791-9a83-5768cfa08586"}, "actual_non_author_review_required")
    for field in FALSE_AUTHORITY:
        need(review.get(field) is False, "forbidden_qualification:" + field)

def load_engine(base=BASE):
    ident = identity(base)
    pinned(base / "reuse/publish_worker169.py", ENGINE_SHA)
    raw = pinned(base / "reuse/publish_worker170.py", ADAPTER_SHA)
    tree = ast.parse(raw)
    changes = {
        "fixed170_original_publisher": "fixed183_original_publisher",
        "publish_worker170.py": "publish_worker183.py",
        "1.1.23.170": "1.1.23.183",
        "canonical169_preimage_required": "canonical182_preimage_required",
        "qf170": "qf183", "version170_occupied_no_takeover": "version183_occupied_no_takeover",
        "inspect_only_package_qualified": "claimed_preflight_only_package_qualified",
    }
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "load_engine")
    seen = dict.fromkeys(changes, 0)
    for node in ast.walk(function):
        if isinstance(node, ast.Constant) and type(node.value) is str and node.value in changes:
            old = node.value
            node.value = changes[old]
            seen[old] += 1
    need(all(n >= 1 for n in seen.values()), "original170_literal_contract_changed")
    adapter = types.ModuleType("fixed183_original170")
    adapter.__file__ = str(base / "publish_worker183.py")
    exec(compile(tree, str(base / "reuse/publish_worker170.py"), "exec"), adapter.__dict__)
    adapter.BASE, adapter.HUB_RELEASE, adapter.OLD, adapter.SCOPE = base, HUB_RELEASE, OLD, SCOPE
    adapter.LITERALS = {
        "fresh": {"1.1.23.168": "1.1.23.182", "worker_not_fresh_idle168": "worker_not_fresh_idle182",
                  "worker168_identity_mismatch": "worker182_identity_mismatch"},
        "review_binding": {"QUALIFIED_WORKER169_HANDOFF_OBSERVE": VERDICT},
        "main": {
            "local-worker-client_windows_v1.1.23.169.zip": "local-worker-client_windows_v1.1.23.183.zip",
            "local-worker-client_windows_v1.1.23.169_manifest.json": "local-worker-client_windows_v1.1.23.183_manifest.json",
            ".qf169-r1-next": ".qf183-r1-next",
            "local-worker-client_windows_v1.zip.qf169-r1-next": "local-worker-client_windows_v1.zip.qf183-r1-next",
            "local-worker-client_windows_v1_manifest.json.qf169-r1-next": "local-worker-client_windows_v1_manifest.json.qf183-r1-next",
            "worker168-preimage.zip": "worker182-preimage.zip",
            "worker168-preimage-manifest.json": "worker182-preimage-manifest.json",
        },
    }
    engine = adapter.load_engine(base)
    previous = engine.review_binding

    def review_binding(review_sha256):
        result = previous(review_sha256)
        review = json.loads(read(base / "review/results.json"))
        forbid_authority(review, ident["author_thread_ids"])
        need(result["source_review_sha256"] == SOURCE_GO_SHA, "actual_Cloud_source_GO_required")
        source_binding(base)
        need(review.get("package_review_sha256") == PACKAGE_GO_SHA, "actual_package_GO_reference")
        package_review = json.loads(pinned(base / "review/package-results.json", PACKAGE_GO_SHA))
        package_identity = package_review["package_identity"]
        need(package_review["schema"] == "worker183_independent_package_review_v1"
             and package_review["reviewer"]["thread_id"] == REVIEWER
             and package_review["verdict"] == "LIMITED_PACKAGE_GO"
             and package_review["must_fix"] == []
             and package_identity["worker_version"] == ident["worker_version"]
             and package_identity["package"]["sha256"] == ident["package_sha256"]
             and package_identity["raw_manifest"]["sha256"] == ident["manifest_sha256"]
             and package_identity["manifest_identity_hash"] == ident["manifest_identity_hash"]
             and package_identity["worker_source"]["sha256"] == ident["source_hash"]
             and package_identity["build_identity"]["sha256"] == BUILD_SHA
             and package_identity["frozen_inventory"]["sha256"] == "2e60e5dbe924a2da95b0460a6fc82840cf7fbfae9a8e7703a3a5b4e1fd7edcf4"
             and package_review["source_qualification"]["source_manifest"]["sha256"] == CLOUD_MANIFEST_SHA
             and package_review["source_qualification"]["existing_source_review"]["sha256"] == SOURCE_GO_SHA
             and package_review["source_qualification"]["final_source_qualification"]["sha256"] == SOURCE_QUAL_SHA
             and package_review["source_qualification"]["final_contract"]["sha256"] == ORIGINAL_CONTRACT_SHA,
             "actual_v5_package_GO_binding")
        need(review.get("corrected_contract_sha256") == CONTRACT_SHA
             and review.get("contract_correction_receipt_sha256") == CORRECTION_RECEIPT_SHA
             and review.get("contract_correction_source_only_qualified") is True,
             "independent_three_field_correction_qualification")
        need(review.get("source_candidate_manifest_sha256") == CLOUD_MANIFEST_SHA,
             "Cloud_delivery_manifest_binding")
        need(review.get("source_preflight_only") is True
             and review.get("requires_full_D_or_first_adopt") is False
             and review.get("shared180_consumers_preserved_qualified") is True
             and review.get("shared182_consumers_preserved_qualified") is True,
             "readonly_claimed_preflight_scope")
        pinned(base / "source/FIXED_CONFIG.json", FIXED_CONFIG_SHA)
        pinned(base / "source/INSTALL_DELTA.json", INSTALL_SHA)
        return result

    engine.review_binding = review_binding
    return engine

def main(argv=None):
    require_release_open()
    need(BASE == HUB_RELEASE, "Main_fixed_Hub_staging_only")
    need(os.environ.get("QF_ROOT") in (None, "", "/opt/quant-fabric"), "root_override")
    return load_engine().main(argv)

if __name__ == "__main__":
    main()
