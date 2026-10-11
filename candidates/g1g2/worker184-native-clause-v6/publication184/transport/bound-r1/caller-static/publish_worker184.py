"""184 v6 diagnostic publication: original169 transaction and170 binding only."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import types

BASE = Path(__file__).resolve().parent
HUB_RELEASE = Path("/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release184-v6/main-transport")
AUTHOR = "01a1249e-d757-70c0-be6b-397eb15fa0ac"
REVIEWER = "01a12469-ab95-7950-b017-861ed7189976"
SCOPE = "worker184_actual183_preserving_claimed_diagnostic_v6_readonly"
VERDICT = "QUALIFIED_WORKER184_CLAIMED_DIAGNOSTIC_V6_PUBLICATION"
ADAPTER_SHA = "bc1be304f41e2191cc86028ad105f4ba2127212b66da07bc42f57dea1ec1fbab"
ENGINE_SHA = "66913246b39e5597c902277e6f8c8877c8606355a0db9409dc2faed315548ae6"
SOURCE_GO_SHA = "3426a37849aa4316c5d07089c8c540c71d78553ffc145155ff3900ba6a055a81"
CLOUD_SOURCE_GO_SHA = "3426a37849aa4316c5d07089c8c540c71d78553ffc145155ff3900ba6a055a81"
PACKAGE_GO_SHA = '6fd3e44e2efca1520d4269fa128a4fb7efabaf3c846e9f6d71d1b0a6fdf93d5b'
CLOUD_MANIFEST_SHA = "9e5c6563a51d25370d77eb3f457bf026b63f9e3e90dddef0293ca97f41975d23"
FIXED_CONFIG_SHA = '4476c16a956ddf68b291cd319b4f566ae27de05ae83ac96a36d75997a05a277b'
CONTRACT_SHA = "0c3aef1081eef764936505074dcc430d6bdfedf4237ec246ecb3303380c2bc12"
MAPPING_SHA = "6b25a147b2efb7e455028edd8b91ef3a1a4591c183141613b66c665c5329a694"
MAPPING_REVIEW_SHA = "5d12250370d237e35a771f63a14848b39a83094bcd1cd57caaa9b67c7629b58d"
PACKAGE_REVIEW_SCHEMA = 'worker184_independent_package_review_v1'
PACKAGE_REVIEW_ASSERTIONS = [{'path': ['reviewer', 'thread_id'], 'value': '01a12469-ab95-7950-b017-861ed7189976'}, {'path': ['package_identity', 'worker_version'], 'value': '1.1.23.184'}, {'path': ['package_identity', 'package', 'sha256'], 'value': '3d3a30154acd05cb67f98473e4d73feff6129494a17ce66ab8830b5b1de45a77'}, {'path': ['package_identity', 'raw_manifest', 'sha256'], 'value': 'd435513e5dc9e7e4e49e20bffe6a91501c146eeccaab34163e0d7b3916518458'}, {'path': ['package_identity', 'worker_source', 'sha256'], 'value': '51957af40747fed6bea83f1b15dba5b0c630f9586ae8cd4d16497080fdc333f2'}, {'path': ['package_identity', 'manifest_identity_hash'], 'value': '030fec3b7ab416cbffbfa299c91cc26a6ae83d192399eceb4adc1d5e05075b9e'}, {'path': ['package_identity', 'build_identity', 'sha256'], 'value': '0e68217add115756dc52d11655f4aae66581408888cdf4357852049271b73548'}, {'path': ['package_identity', 'frozen_inventory', 'sha256'], 'value': '31b4c1b1b214f3f662aecaa10a9e2cc3e9ff28e71421a3f56830a527e3ec64e4'}]
ORIGINAL_CONTRACT_SHA = "17722e0d14bbcfb4d796e47ff70a4fa281a65cf7f9aa9d58f26934cd5d7bb8d6"
BUILD_SHA = '0e68217add115756dc52d11655f4aae66581408888cdf4357852049271b73548'
INSTALL_SHA = "d1106a683de769661315d956d6d0e5b4d89f28cac96310bedc57962e86b3103b"
BLOCKED_R1_PACKAGE = "98280b54122b577e318d063ea8673423be16cb3603a34aaf7e370bed26f91136"
OLD = {
    "package_sha256": "be297905c7b3f9ab1f577bc5f83cd95cc3dbed5facc3d50486aa0145c2e4daf6",
    "manifest_sha256": "0f47197c1a20b4bbc89f1a6d33955ecbc90fff48f576b80d2bd6d66fb8fd8088",
    "source_hash": "3e37383b63e934937039e557608698e48ca0fd51f6290059cdd7469df13e026b",
    "manifest_identity_hash": "e4d6f5d16ec4defe01f5075f9bb518101a41db3f3143b9ea75b4c5e7416a4740",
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
         and PACKAGE_REVIEW_ASSERTIONS, "WAIT_ACTUAL184_PACKAGE_AND_REVIEW")
    value = json.loads(read(base / "RELEASE_IDENTITY.json"))
    need(value["worker_version"] == "1.1.23.184" and value["scope"] == SCOPE, "release_scope")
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
         "exact_frozen184_build_required")
    need(build["base_identity"] == dict(OLD, worker_version="1.1.23.183")
         and build["source_manifest_sha256"] == CLOUD_MANIFEST_SHA
         and build["source_review_sha256"] == SOURCE_GO_SHA,
         "actual183_preimage_and_v6_source")
    return value


def source_binding(base):
    contract = json.loads(pinned(base / "source/DIAGNOSTIC_CONTRACT_FINAL.json", CONTRACT_SHA))
    install = json.loads(pinned(base / "source/INSTALL_DELTA.json", INSTALL_SHA))
    source = json.loads(pinned(base / "review/source-results.json", SOURCE_GO_SHA))
    mapping = json.loads(pinned(base / "source/CLAUSE_MAPPING_R2.json", MAPPING_SHA))
    supplement = json.loads(pinned(base / "source/CLAUSE_MAPPING_R2_SUPPLEMENT.json", MAPPING_REVIEW_SHA))
    need(source["schema"] == "independent_native_object_clause_v6_source_review_r1"
         and source["verdict"] == "LIMITED_SOURCE_GO" and source["must_fix"] == []
         and source["contract"]["sha256"] == CONTRACT_SHA
         and source["install_delta"]["sha256"] == INSTALL_SHA
         and source["corrected_v5_contract"]["sha256"] == ORIGINAL_CONTRACT_SHA,
         "actual_v6_source_review")
    reviewed = {row["path"].rsplit("/", 1)[-1]: row for row in source["sources"]}
    for row in install["new_members"] + [install["insertion"]]:
        found = reviewed[row["install_path"]]
        need(found["sha256"] == row["sha256"] and found["size_bytes"] == row["size_bytes"],
             "reviewed_v6_member")
    need(contract["producer_source_pins"] == install["new_members"]
         and contract["worker_insertion_sha256"] == install["insertion"]["sha256"]
         and contract["caller_contract"]["D_project_observer_mode_source_sha256"]
             == install["new_members"][0]["sha256"]
         and contract["caller_contract"]["params"]["D_source_preflight"]
             == "original_ft2026_8_claimed_source_preflight_v6_shared180",
         "v6_contract_actual_runtime_pins")
    need(supplement["verdict"] == "LIMITED_METADATA_SOURCE_AGREEMENT"
         and supplement["must_fix"] == [] and supplement["mapping"]["sha256"] == MAPPING_SHA
         and supplement["formal_review_unchanged"]["sha256"] == SOURCE_GO_SHA
         and mapping["actual183_clause"] == "UNOBSERVED"
         and mapping["native_source_sha256"] == install["new_members"][1]["sha256"],
         "source_only_mapping_no_retroactive_native_cause")
    cfg = json.loads(pinned(base / "source/FIXED_CONFIG.json", FIXED_CONFIG_SHA))
    params, caller = cfg["params_template"], contract["caller_contract"]
    need(cfg["task_type"] in caller["task_type"], "original_task_type")
    for key, expected in caller["params"].items():
        value = params[key]
        need(value in expected if type(expected) is list else
             type(value) is type(expected) and value == expected, "v6_caller_param:" + key)
    need(not set(caller["forbidden_params"]) & set(params), "forbidden_scope")
    return contract

def package_binding(base):
    # Paths and expected values are filled from the actual nonauthor ticket only.
    need(isinstance(PACKAGE_REVIEW_SCHEMA, str) and PACKAGE_REVIEW_ASSERTIONS,
         "WAIT_ACTUAL184_PACKAGE_REVIEW_SCHEMA")
    ticket = json.loads(pinned(base / "review/package-results.json", PACKAGE_GO_SHA))
    need(ticket["schema"] == PACKAGE_REVIEW_SCHEMA
         and ticket["verdict"] == "LIMITED_PACKAGE_GO" and ticket["must_fix"] == [],
         "actual184_package_GO")
    for assertion in PACKAGE_REVIEW_ASSERTIONS:
        need(set(assertion) == {"path", "value"} and isinstance(assertion["path"], list)
             and assertion["path"], "frozen_package_assertion")
        value = ticket
        for key in assertion["path"]:
            need(isinstance(key, str) and isinstance(value, dict), "package_review_path")
            value = value[key]
        need(type(value) is type(assertion["value"]) and value == assertion["value"],
             "actual184_package_review_identity")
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
        "fixed170_original_publisher": "fixed184_original_publisher",
        "publish_worker170.py": "publish_worker184.py",
        "1.1.23.170": "1.1.23.184",
        "canonical169_preimage_required": "canonical183_preimage_required",
        "qf170": "qf184", "version170_occupied_no_takeover": "version184_occupied_no_takeover",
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
    adapter = types.ModuleType("fixed184_original170")
    adapter.__file__ = str(base / "publish_worker184.py")
    exec(compile(tree, str(base / "reuse/publish_worker170.py"), "exec"), adapter.__dict__)
    adapter.BASE, adapter.HUB_RELEASE, adapter.OLD, adapter.SCOPE = base, HUB_RELEASE, OLD, SCOPE
    adapter.LITERALS = {
        "fresh": {"1.1.23.168": "1.1.23.183", "worker_not_fresh_idle168": "worker_not_fresh_idle183",
                  "worker168_identity_mismatch": "worker183_identity_mismatch"},
        "review_binding": {"QUALIFIED_WORKER169_HANDOFF_OBSERVE": VERDICT},
        "main": {
            "local-worker-client_windows_v1.1.23.169.zip": "local-worker-client_windows_v1.1.23.184.zip",
            "local-worker-client_windows_v1.1.23.169_manifest.json": "local-worker-client_windows_v1.1.23.184_manifest.json",
            ".qf169-r1-next": ".qf184-r1-next",
            "local-worker-client_windows_v1.zip.qf169-r1-next": "local-worker-client_windows_v1.zip.qf184-r1-next",
            "local-worker-client_windows_v1_manifest.json.qf169-r1-next": "local-worker-client_windows_v1_manifest.json.qf184-r1-next",
            "worker168-preimage.zip": "worker183-preimage.zip",
            "worker168-preimage-manifest.json": "worker183-preimage-manifest.json",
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
             and review.get("clause_mapping_sha256") == MAPPING_SHA
             and review.get("clause_mapping_review_sha256") == MAPPING_REVIEW_SHA,
             "independent_finite_clause_source_binding")
        need(review.get("source_candidate_manifest_sha256") == CLOUD_MANIFEST_SHA,
             "Cloud_delivery_manifest_binding")
        need(review.get("source_preflight_only") is True
             and review.get("requires_full_D_or_first_adopt") is False
             and review.get("shared180_consumers_preserved_qualified") is True
             and review.get("shared182_consumers_preserved_qualified") is True
             and review.get("shared183_consumers_preserved_qualified") is True,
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
