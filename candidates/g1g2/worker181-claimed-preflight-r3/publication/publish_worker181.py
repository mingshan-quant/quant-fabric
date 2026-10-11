"""181 readonly publication adapter; original169 transaction and170 binding only."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import types

BASE = Path(__file__).resolve().parent
HUB_RELEASE = Path("/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release181-r3/main-transport")
AUTHOR = "01a1249e-d757-70c0-be6b-397eb15fa0ac"
REVIEWER = "01a12469-ab95-7950-b017-861ed7189976"
SCOPE = "worker181_shared180_preserving_claimed_source_preflight_readonly_r3"
VERDICT = "QUALIFIED_WORKER181_SHARED180_PRESERVING_PREFLIGHT_R3"
ADAPTER_SHA = "bc1be304f41e2191cc86028ad105f4ba2127212b66da07bc42f57dea1ec1fbab"
ENGINE_SHA = "66913246b39e5597c902277e6f8c8877c8606355a0db9409dc2faed315548ae6"
SOURCE_GO_SHA = "d2f690390236386064736cc82bf731e802759dd066dbb3868f1aa9151ec8b523"
CLOUD_SOURCE_GO_SHA = "0afe6e249370ec6d0589d6b8b92934141871143ff802c37a10341eebf937a9ab"
PACKAGE_GO_SHA = "7a6a2ad7b6fdcc5b9ee194b157bc178b1d55070cc17a2e8a0b95d683bc590167"
CLOUD_MANIFEST_SHA = "b626ccc1eafa7e10d09dd5ca3e259d06052b1cf651e186f80d3d0bf5d4ab85d7"
FIXED_CONFIG_SHA = "e1afcc9292a4e53c51a4f5e8dfd37174a5247bf18b8c7f21879cff4fdf7c0ac9"
INSTALL_SHA = "52f3c21cb9ac842ec88cea4c58f9e14a4833916ba8ca17a38fe400dc65fe2c41"
BLOCKED_R1_PACKAGE = "98280b54122b577e318d063ea8673423be16cb3603a34aaf7e370bed26f91136"
OLD = {
    "package_sha256": "606be67dec33f214b39a6f0fd7a4b7f58a340ecb5b814b7f150321381f956ad2",
    "manifest_sha256": "6c7c0ee9afbe178b478845c4f3d33ece007aaf6f76a462cd2a39a06279521085",
    "source_hash": "25b1f7594e73b5cbb9636f7188a2bde861f1458ba0342a1f36630e43ae6ee41a",
    "manifest_identity_hash": "97cfb8166d688a8e6f9a9360214262d91866b723f5e099d4e5268f6291265963",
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
    need(value["worker_version"] == "1.1.23.181" and value["scope"] == SCOPE, "release_scope")
    for key in ("package_sha256", "manifest_sha256", "source_hash",
                "manifest_identity_hash", "binding_delta_manifest_sha256"):
        need(isinstance(value.get(key), str) and re.fullmatch("[0-9a-f]{64}", value[key]),
             "final_identity_required:" + key)
    authors = value.get("author_thread_ids")
    need(isinstance(authors, list) and authors == [AUTHOR]
         and all(isinstance(x, str) and re.fullmatch("[0-9a-f-]{36}", x) for x in authors),
         "transport_author_identity_required")
    need(value.get("assembly_author") == "Ohm"
         and sha(read(base / "BUILD_IDENTITY_ORIGINAL.json")) == value.get("assembly_build_identity_sha256"),
         "frozen_assembly_author_and_identity_required")
    need(value["package_sha256"] != BLOCKED_R1_PACKAGE
         and value.get("source_candidate_manifest_sha256") == CLOUD_MANIFEST_SHA
         and value.get("source_review_sha256") == SOURCE_GO_SHA,
         "R3_only_no_R1_reactivation")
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
        "fixed170_original_publisher": "fixed181_original_publisher",
        "publish_worker170.py": "publish_worker181.py",
        "1.1.23.170": "1.1.23.181",
        "canonical169_preimage_required": "canonical180_preimage_required",
        "qf170": "qf181", "version170_occupied_no_takeover": "version181_occupied_no_takeover",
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
    adapter = types.ModuleType("fixed181_original170")
    adapter.__file__ = str(base / "publish_worker181.py")
    exec(compile(tree, str(base / "reuse/publish_worker170.py"), "exec"), adapter.__dict__)
    adapter.BASE, adapter.HUB_RELEASE, adapter.OLD, adapter.SCOPE = base, HUB_RELEASE, OLD, SCOPE
    adapter.LITERALS = {
        "fresh": {"1.1.23.168": "1.1.23.180", "worker_not_fresh_idle168": "worker_not_fresh_idle180",
                  "worker168_identity_mismatch": "worker180_identity_mismatch"},
        "review_binding": {"QUALIFIED_WORKER169_HANDOFF_OBSERVE": VERDICT},
        "main": {
            "local-worker-client_windows_v1.1.23.169.zip": "local-worker-client_windows_v1.1.23.181.zip",
            "local-worker-client_windows_v1.1.23.169_manifest.json": "local-worker-client_windows_v1.1.23.181_manifest.json",
            ".qf169-r1-next": ".qf181-r1-next",
            "local-worker-client_windows_v1.zip.qf169-r1-next": "local-worker-client_windows_v1.zip.qf181-r1-next",
            "local-worker-client_windows_v1_manifest.json.qf169-r1-next": "local-worker-client_windows_v1_manifest.json.qf181-r1-next",
            "worker168-preimage.zip": "worker180-preimage.zip",
            "worker168-preimage-manifest.json": "worker180-preimage-manifest.json",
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
        need(source["source_manifest"]["sha256"] == CLOUD_MANIFEST_SHA
             and source["actual180_basis"]["zip_sha256"] == OLD["package_sha256"],
             "actual_Popper_R3_source_and_180_basis")
        need(review.get("package_review_sha256") == PACKAGE_GO_SHA, "actual_package_GO_reference")
        package_review = json.loads(pinned(base/"review/package-results.json", PACKAGE_GO_SHA))
        package_identity = package_review["identity"]
        need(package_review["verdict"] == "LIMITED_PACKAGE_COMPOSITION_GO"
             and package_review["must_fix"] == []
             and package_identity["zip"]["sha256"] == ident["package_sha256"]
             and package_identity["raw_manifest"]["sha256"] == ident["manifest_sha256"]
             and package_identity["semantic_manifest_sha256"] == ident["manifest_identity_hash"]
             and package_identity["worker_source_sha256"] == ident["source_hash"]
             and package_identity["build_identity_sha256"] == ident["assembly_build_identity_sha256"]
             and package_review["source_binding"]["independent_receipt_sha256"] == SOURCE_GO_SHA,
             "actual_R3_package_GO_binding")
        need(review.get("source_candidate_manifest_sha256") == CLOUD_MANIFEST_SHA,
             "Cloud_delivery_manifest_binding")
        need(review.get("source_preflight_only") is True
             and review.get("requires_full_D_or_first_adopt") is False
             and review.get("shared180_consumers_preserved_qualified") is True,
             "readonly_claimed_preflight_scope")
        pinned(base / "source/FIXED_CONFIG.json", FIXED_CONFIG_SHA)
        pinned(base / "source/INSTALL_CLOSURE.json", INSTALL_SHA)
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
