"""182 v4 diagnostic publication: original169 transaction and170 binding only."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import types

BASE = Path(__file__).resolve().parent
HUB_RELEASE = Path("/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release182-v4/main-transport")
AUTHOR = "01a1249e-d757-70c0-be6b-397eb15fa0ac"
REVIEWER = "01a12469-ab95-7950-b017-861ed7189976"
SCOPE = "worker182_actual181_preserving_claimed_diagnostic_v4_readonly"
VERDICT = "QUALIFIED_WORKER182_CLAIMED_DIAGNOSTIC_V4_PUBLICATION"
ADAPTER_SHA = "bc1be304f41e2191cc86028ad105f4ba2127212b66da07bc42f57dea1ec1fbab"
ENGINE_SHA = "66913246b39e5597c902277e6f8c8877c8606355a0db9409dc2faed315548ae6"
SOURCE_GO_SHA = "4d2c2278ae5e09092e09b4cd356826b48dfd1a53ffbdcdb6317db6b703e7acf6"
CLOUD_SOURCE_GO_SHA = "4d2c2278ae5e09092e09b4cd356826b48dfd1a53ffbdcdb6317db6b703e7acf6"
PACKAGE_GO_SHA = "4b2c0780af668141d02dea31605289b35a078b23f7f2c7b498f4fb4f11e63feb"
CLOUD_MANIFEST_SHA = "d9c5f1ae99c369194c7417ae3681a94d984c7a0b83672dfbd17acda3d8104295"
FIXED_CONFIG_SHA = "5155790b9d1bba64b450e8168ca9a2ab6013eff15a20a3c203a83a0017d7ab0a"
CONTRACT_SHA = "e0c0a932bbbe5da1f6923b4497c1b870308717c977bf71a7018556e2430e81c2"
BUILD_SHA = "fa3f44967de09cab522a496cbc0720815587510e10c7aa933b4d208f8a9765ea"
INSTALL_SHA = "2a23c5dc99c6254ae93a2e4eb3659fa2236728e655fc46eec3239ae5942b3c68"
BLOCKED_R1_PACKAGE = "98280b54122b577e318d063ea8673423be16cb3603a34aaf7e370bed26f91136"
OLD = {
    "package_sha256": "b4a4af459252a17a7e77f0631370e9f4324ec431d4968e818b8d3d810b4d9b82",
    "manifest_sha256": "0c5e46a96f8879e93c0a35a3c0b7d7708b9fab5bb1fb3db0eaea362ee800666b",
    "source_hash": "ea7ef0f21e065c41fc1c29f6f3f1be8b546b3d7197df78ef3f36e67d7ca848f7",
    "manifest_identity_hash": "b62ba1d5b2c2d7b9d01cb6dd82cd7ccd1747204f38546b6a0eb1d8971db691fb",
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
    need(value["worker_version"] == "1.1.23.182" and value["scope"] == SCOPE, "release_scope")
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
         "v4_only_no_old_release_reactivation")
    build = json.loads(pinned(base / "BUILD_IDENTITY_ORIGINAL.json", BUILD_SHA))
    need(all(value[k] == build[k] for k in
             ("worker_version", "package_sha256", "manifest_sha256", "source_hash", "manifest_identity_hash")),
         "exact_frozen182_build_required")
    need(build["base_identity"] == dict(OLD, worker_version="1.1.23.181")
         and build["source_manifest_sha256"] == CLOUD_MANIFEST_SHA
         and build["source_review_sha256"] == SOURCE_GO_SHA,
         "actual181_preimage_and_v4_source")
    return value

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
        "fixed170_original_publisher": "fixed182_original_publisher",
        "publish_worker170.py": "publish_worker182.py",
        "1.1.23.170": "1.1.23.182",
        "canonical169_preimage_required": "canonical181_preimage_required",
        "qf170": "qf182", "version170_occupied_no_takeover": "version182_occupied_no_takeover",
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
    adapter = types.ModuleType("fixed182_original170")
    adapter.__file__ = str(base / "publish_worker182.py")
    exec(compile(tree, str(base / "reuse/publish_worker170.py"), "exec"), adapter.__dict__)
    adapter.BASE, adapter.HUB_RELEASE, adapter.OLD, adapter.SCOPE = base, HUB_RELEASE, OLD, SCOPE
    adapter.LITERALS = {
        "fresh": {"1.1.23.168": "1.1.23.181", "worker_not_fresh_idle168": "worker_not_fresh_idle181",
                  "worker168_identity_mismatch": "worker181_identity_mismatch"},
        "review_binding": {"QUALIFIED_WORKER169_HANDOFF_OBSERVE": VERDICT},
        "main": {
            "local-worker-client_windows_v1.1.23.169.zip": "local-worker-client_windows_v1.1.23.182.zip",
            "local-worker-client_windows_v1.1.23.169_manifest.json": "local-worker-client_windows_v1.1.23.182_manifest.json",
            ".qf169-r1-next": ".qf182-r1-next",
            "local-worker-client_windows_v1.zip.qf169-r1-next": "local-worker-client_windows_v1.zip.qf182-r1-next",
            "local-worker-client_windows_v1_manifest.json.qf169-r1-next": "local-worker-client_windows_v1_manifest.json.qf182-r1-next",
            "worker168-preimage.zip": "worker181-preimage.zip",
            "worker168-preimage-manifest.json": "worker181-preimage-manifest.json",
        },
    }
    engine = adapter.load_engine(base)
    previous = engine.review_binding

    def review_binding(review_sha256):
        result = previous(review_sha256)
        review = json.loads(read(base / "review/results.json"))
        forbid_authority(review, ident["author_thread_ids"])
        need(result["source_review_sha256"] == SOURCE_GO_SHA, "actual_Cloud_source_GO_required")
        source = json.loads(pinned(base / "review/source-results.json", SOURCE_GO_SHA))
        need(source["verdict"] == "LIMITED_SOURCE_GO" and source["must_fix"] == [], "Cloud_source_GO_scope")
        need(source["schema"] == "claimed_preflight_diagnostic_v4_independent_source_review_r1"
             and source["snapshot"]["manifest_sha256"] ==
             "54b1f373dcf6beb071d3556598acf7cea8d69f336999f7738541d3cb5fea8a31"
             and source["outside_snapshot_supplement"]["sha256"] == CONTRACT_SHA,
             "actual_Cloud_v4_source_receipt_not_Popper_R3")
        install = json.loads(pinned(base / "source/INSTALL_DELTA.json", INSTALL_SHA))
        source_pins = {row["path"]: row["sha256"] for row in source["sources"]}
        for row in install["new_members"]:
            need(source_pins.get(row["source"]) == row["sha256"], "reviewed_v4_new_member")
        insertion = install["worker_insertion"]
        need(source_pins.get(insertion["path"]) == insertion["sha256"]
             and install["actual_worker_preimage_sha256"] == OLD["source_hash"],
             "reviewed_exact181_method_insertion")
        pinned(base / "source/DIAGNOSTIC_CONTRACT_FINAL.json", CONTRACT_SHA)
        need(review.get("package_review_sha256") == PACKAGE_GO_SHA, "actual_package_GO_reference")
        package_review = json.loads(pinned(base/"review/package-results.json", PACKAGE_GO_SHA))
        package_identity = package_review["package_identity"]
        need(package_review["schema"] == "worker182_independent_package_review_v1"
             and package_review["reviewer"]["thread_id"] == REVIEWER
             and package_review["verdict"] == "LIMITED_PACKAGE_GO"
             and package_review["must_fix"] == []
             and package_identity["worker_version"] == ident["worker_version"]
             and package_identity["package"]["sha256"] == ident["package_sha256"]
             and package_identity["raw_manifest"]["sha256"] == ident["manifest_sha256"]
             and package_identity["manifest_identity_hash"] == ident["manifest_identity_hash"]
             and package_identity["worker_source"]["sha256"] == ident["source_hash"]
             and package_identity["frozen_inventory"]["sha256"] ==
                 "f1b12421f715f1a1a2150c676326c48934313b5b7bf749707d72648a37fb8d54"
             and package_review["source_qualification"]["existing_source_review"]["sha256"] == SOURCE_GO_SHA
             and package_review["source_qualification"]["source_manifest"]["sha256"] == CLOUD_MANIFEST_SHA
             and package_review["source_qualification"]["final_contract"]["sha256"] == CONTRACT_SHA,
             "actual_v4_package_GO_binding")
        need(review.get("source_candidate_manifest_sha256") == CLOUD_MANIFEST_SHA,
             "Cloud_delivery_manifest_binding")
        need(review.get("source_preflight_only") is True
             and review.get("requires_full_D_or_first_adopt") is False
             and review.get("shared180_consumers_preserved_qualified") is True,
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
