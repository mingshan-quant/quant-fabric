"""185 v7 diagnostic publication: original169 transaction and170 binding only."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import types

BASE = Path(__file__).resolve().parent
HUB_RELEASE = Path("/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release185-v7/main-transport")
AUTHOR = "01a1249e-d757-70c0-be6b-397eb15fa0ac"
REVIEWER = "01a12469-ab95-7950-b017-861ed7189976"
SCOPE = "worker185_actual184_preserving_claimed_diagnostic_v7_readonly"
VERDICT = "QUALIFIED_WORKER185_CLAIMED_DIAGNOSTIC_V7_PUBLICATION"
ADAPTER_SHA = "bc1be304f41e2191cc86028ad105f4ba2127212b66da07bc42f57dea1ec1fbab"
ENGINE_SHA = "66913246b39e5597c902277e6f8c8877c8606355a0db9409dc2faed315548ae6"
SOURCE_GO_SHA = "bc98538c4ebca18d661f7f57cc6a61a5bbf17beaf8478d3a74905a1e1fff816d"
CLOUD_SOURCE_GO_SHA = "bc98538c4ebca18d661f7f57cc6a61a5bbf17beaf8478d3a74905a1e1fff816d"
PACKAGE_GO_SHA = '4a48045e85606c57d56806d349046fb0d7eb219b101547bfe1fe2987d8ced0e0'
CLOUD_MANIFEST_SHA = "dc14f541223c61b15161cd6bae8a5342ae4e0a424f27901e6606e8b0b6c5c416"
FIXED_CONFIG_SHA = '3b575c2051417095485f17f63d182f0fa6fb07398849fb949c31d35b626d79ee'
CONTRACT_SHA = "22cc268909adc16b4c812448c4b766a147a9c2058b29235ae2975fc4c064abd8"
ALIAS_CONTRACT_SHA = "6d26f7817874365dd9053f4068c438368330ba13210c2c1ef9c1dd6b4e36e512"
PACKAGE_REVIEW_SCHEMA = 'worker185_independent_package_review_v1'
PACKAGE_REVIEW_ASSERTIONS = [{'path': ['reviewer', 'thread_id'], 'value': '01a12469-ab95-7950-b017-861ed7189976'}, {'path': ['package_identity', 'worker_version'], 'value': '1.1.23.185'}, {'path': ['package_identity', 'package', 'sha256'], 'value': '0c0ffdef3c148130f96c43ebeb41e438fb1384c931017e5e1cef8c7080c584cc'}, {'path': ['package_identity', 'raw_manifest', 'sha256'], 'value': 'd75e6888f00f628a708f24760e1e29296df008aba6e78280d6c492290c03b730'}, {'path': ['package_identity', 'worker_source', 'sha256'], 'value': '95415a31ca46eab0a808bb8df609546109a780dd6a6a9ffc832e0e0946a7ba1b'}, {'path': ['package_identity', 'manifest_identity_hash'], 'value': '95b008f8b0a482adc9dd5c6cf64cb59512eae6735ef78f7d00e515a4def4069c'}, {'path': ['package_identity', 'build_identity', 'sha256'], 'value': '65aef0bdc90fb4875b40b87fc13e360e87a065e140ec08979bccd8de0f5f23d0'}, {'path': ['package_identity', 'frozen_inventory', 'sha256'], 'value': 'afb3d36110c40ff3e041bb788eeba89af867ebf837b08c24befbdd8585ed50ce'}]
BUILD_SHA = '65aef0bdc90fb4875b40b87fc13e360e87a065e140ec08979bccd8de0f5f23d0'
INSTALL_SHA = "80af32aaf8460bd4e26401ab6fd3525d09d1f70c8f296f2aaf0ecefcfdf01c1b"
BLOCKED_R1_PACKAGE = "98280b54122b577e318d063ea8673423be16cb3603a34aaf7e370bed26f91136"
OLD = {
    "package_sha256": "3d3a30154acd05cb67f98473e4d73feff6129494a17ce66ab8830b5b1de45a77",
    "manifest_sha256": "d435513e5dc9e7e4e49e20bffe6a91501c146eeccaab34163e0d7b3916518458",
    "source_hash": "51957af40747fed6bea83f1b15dba5b0c630f9586ae8cd4d16497080fdc333f2",
    "manifest_identity_hash": "030fec3b7ab416cbffbfa299c91cc26a6ae83d192399eceb4adc1d5e05075b9e",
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
    need(all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
             for v in (BUILD_SHA, FIXED_CONFIG_SHA, PACKAGE_GO_SHA))
         and isinstance(PACKAGE_REVIEW_SCHEMA, str) and isinstance(PACKAGE_REVIEW_ASSERTIONS, list)
         and PACKAGE_REVIEW_ASSERTIONS, "WAIT_ACTUAL185_PACKAGE_AND_REVIEW")
    value = json.loads(read(base / "RELEASE_IDENTITY.json"))
    need(value["worker_version"] == "1.1.23.185" and value["scope"] == SCOPE, "release_scope")
    for key in ("package_sha256", "manifest_sha256", "source_hash",
                "manifest_identity_hash", "binding_delta_manifest_sha256"):
        need(isinstance(value.get(key), str) and re.fullmatch("[0-9a-f]{64}", value[key]),
             "final_identity_required:" + key)
    authors = value.get("author_thread_ids")
    need(isinstance(authors, list) and authors == [AUTHOR]
         and all(isinstance(x, str) and re.fullmatch("[0-9a-f-]{36}", x) for x in authors),
         "transport_author_identity_required")
    need(value.get("assembly_author") == "Nietzsche"
         and sha(read(base / "BUILD_IDENTITY_ORIGINAL.json")) == BUILD_SHA
         and value.get("assembly_build_identity_sha256") == BUILD_SHA,
         "frozen_assembly_author_and_identity_required")
    need(value["package_sha256"] != BLOCKED_R1_PACKAGE
         and value.get("source_candidate_manifest_sha256") == CLOUD_MANIFEST_SHA
         and value.get("source_review_sha256") == SOURCE_GO_SHA,
         "v7_only_no_old_release_reactivation")
    build = json.loads(pinned(base / "BUILD_IDENTITY_ORIGINAL.json", BUILD_SHA))
    need(all(value[k] == build[k] for k in
             ("worker_version", "package_sha256", "manifest_sha256", "source_hash", "manifest_identity_hash")),
         "exact_frozen185_build_required")
    need(build["base_identity"] == dict(OLD, worker_version="1.1.23.184")
         and build["source_manifest_sha256"] == CLOUD_MANIFEST_SHA
         and build["source_review_sha256"] == SOURCE_GO_SHA,
         "actual184_preimage_and_v7_source")
    return value


def source_binding(base):
    contract = json.loads(pinned(base / "source/DIAGNOSTIC_CONTRACT_FINAL.json", CONTRACT_SHA))
    install = json.loads(pinned(base / "source/INSTALL_DELTA.json", INSTALL_SHA))
    source = json.loads(pinned(base / "review/source-results.json", SOURCE_GO_SHA))
    alias = json.loads(pinned(base / "source/ALIAS_STOCK_CONTRACT.json", ALIAS_CONTRACT_SHA))
    evidence_pins = {row["sha256"] for row in source["evidence"]}
    need(source["schema"] == "independent_readonly_alias_stock_source_review_v1"
         and source["verdict"] == "LIMITED_READONLY_SOURCE_GO" and source["must_fix"] == []
         and {CONTRACT_SHA, INSTALL_SHA, ALIAS_CONTRACT_SHA} <= evidence_pins,
         "actual_v7_source_review")
    need(alias == contract["readonly_alias_stock_contract"], "alias_contract_exact")
    reviewed = {row["candidate_path"].rsplit("/", 1)[-1]: row for row in source["sources"]}
    for row in install["new_members"] + [install["insertion"]]:
        found = reviewed[row["install_path"]]
        need(found["sha256"] == row["sha256"] and found["size_bytes"] == row["size_bytes"],
             "reviewed_v7_member")
    need(contract["producer_source_pins"] == install["new_members"]
         and contract["worker_insertion_sha256"] == install["insertion"]["sha256"]
         and contract["caller_contract"]["D_project_observer_mode_source_sha256"]
             == install["new_members"][0]["sha256"]
         and contract["caller_contract"]["params"]["D_source_preflight"]
             == "original_ft2026_8_claimed_source_preflight_v7_shared180",
         "v7_contract_actual_runtime_pins")
    cfg = json.loads(pinned(base / "source/FIXED_CONFIG.json", FIXED_CONFIG_SHA))
    params, caller = cfg["params_template"], contract["caller_contract"]
    need(cfg["task_type"] in caller["task_type"], "original_task_type")
    for key, expected in caller["params"].items():
        value = params[key]
        need(value in expected if type(expected) is list else
             type(value) is type(expected) and value == expected, "v7_caller_param:" + key)
    need(not set(caller["forbidden_params"]) & set(params), "forbidden_scope")
    return contract

def package_binding(base):
    # Paths and expected values are filled from the actual nonauthor ticket only.
    need(isinstance(PACKAGE_REVIEW_SCHEMA, str) and PACKAGE_REVIEW_ASSERTIONS,
         "WAIT_ACTUAL185_PACKAGE_REVIEW_SCHEMA")
    ticket = json.loads(pinned(base / "review/package-results.json", PACKAGE_GO_SHA))
    need(ticket["schema"] == PACKAGE_REVIEW_SCHEMA
         and ticket["verdict"] == "LIMITED_PACKAGE_GO" and ticket["must_fix"] == [],
         "actual185_package_GO")
    for assertion in PACKAGE_REVIEW_ASSERTIONS:
        need(set(assertion) == {"path", "value"} and isinstance(assertion["path"], list)
             and assertion["path"], "frozen_package_assertion")
        value = ticket
        for key in assertion["path"]:
            need(isinstance(key, str) and isinstance(value, dict), "package_review_path")
            value = value[key]
        need(type(value) is type(assertion["value"]) and value == assertion["value"],
             "actual185_package_review_identity")
    return ticket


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
        "fixed170_original_publisher": "fixed185_original_publisher",
        "publish_worker170.py": "publish_worker185.py",
        "1.1.23.170": "1.1.23.185",
        "canonical169_preimage_required": "canonical184_preimage_required",
        "qf170": "qf185", "version170_occupied_no_takeover": "version185_occupied_no_takeover",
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
    adapter = types.ModuleType("fixed185_original170")
    adapter.__file__ = str(base / "publish_worker185.py")
    exec(compile(tree, str(base / "reuse/publish_worker170.py"), "exec"), adapter.__dict__)
    adapter.BASE, adapter.HUB_RELEASE, adapter.OLD, adapter.SCOPE = base, HUB_RELEASE, OLD, SCOPE
    adapter.LITERALS = {
        "fresh": {"1.1.23.168": "1.1.23.184", "worker_not_fresh_idle168": "worker_not_fresh_idle184",
                  "worker168_identity_mismatch": "worker184_identity_mismatch"},
        "review_binding": {"QUALIFIED_WORKER169_HANDOFF_OBSERVE": VERDICT},
        "main": {
            "local-worker-client_windows_v1.1.23.169.zip": "local-worker-client_windows_v1.1.23.185.zip",
            "local-worker-client_windows_v1.1.23.169_manifest.json": "local-worker-client_windows_v1.1.23.185_manifest.json",
            ".qf169-r1-next": ".qf185-r1-next",
            "local-worker-client_windows_v1.zip.qf169-r1-next": "local-worker-client_windows_v1.zip.qf185-r1-next",
            "local-worker-client_windows_v1_manifest.json.qf169-r1-next": "local-worker-client_windows_v1_manifest.json.qf185-r1-next",
            "worker168-preimage.zip": "worker184-preimage.zip",
            "worker168-preimage-manifest.json": "worker184-preimage-manifest.json",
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
        package_binding(base)
        need(review.get("diagnostic_contract_sha256") == CONTRACT_SHA
             and review.get("alias_stock_contract_sha256") == ALIAS_CONTRACT_SHA,
             "independent_readonly_stock_source_binding")
        need(review.get("source_candidate_manifest_sha256") == CLOUD_MANIFEST_SHA,
             "Cloud_delivery_manifest_binding")
        need(review.get("source_preflight_only") is True
             and review.get("requires_full_D_or_first_adopt") is False
             and review.get("shared180_consumers_preserved_qualified") is True
             and review.get("shared182_consumers_preserved_qualified") is True
             and review.get("shared183_consumers_preserved_qualified") is True
             and review.get("shared184_consumers_preserved_qualified") is True,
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
