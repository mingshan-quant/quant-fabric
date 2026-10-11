"""183 local materializer. Reuses182 transaction/once code; never executes Hub steps."""
import argparse
import ast
import json
import os
from pathlib import Path
import types

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "transport182-r1"
PREP = HERE.parent / "transport183-preparation-r1"
PREP_SHA = "9f6f654d2cfcf2f0fea24e3c0c006728a01a1a9a7c168c6e8df0e9f1447c7693"
import hashlib
sha = lambda raw: hashlib.sha256(raw).hexdigest()
enc = lambda value: (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def need(ok, code):
    if not ok:
        raise ValueError(code)


def load(path, raw=None):
    module = types.ModuleType("offline_" + path.stem)
    module.__file__ = str(path)
    exec(compile(raw if raw is not None else path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


prep_raw = (PREP / "prepare183.py").read_bytes()
need(sha(prep_raw) == PREP_SHA, "original183_component_preparation_pin")
p = load(PREP / "prepare183.py", prep_raw)
read, pinned, create = p.read, p.pinned, p.create
PUB_FILES = (
    "publish_worker183.py", "reuse/publish_worker169.py", "reuse/publish_worker170.py",
    "source/FIXED_CONFIG.json", "source/INSTALL_DELTA.json", "source/BASE182_MANIFEST.json",
    "source/DIAGNOSTIC_CONTRACT_ORIGINAL.json", "source/DIAGNOSTIC_CONTRACT_FINAL.json",
    "source/CONTRACT_CORRECTION_RECEIPT.json", "source/SOURCE_QUALIFICATION_FINAL.json",
    "review/source-results.json", "review/package-results.json",
    "local-worker-client_windows_v1.1.23.183.zip", "local-worker-client_windows_v1.1.23.183_manifest.json",
    "BUILD_IDENTITY_ORIGINAL.json",
)
CALLER_EXTRA = ("api28_binding.py", "consumer_owner_scope.json", "reuse/d_once.py",
                "reuse/original_profile_once.py", "reuse/collect_metadata180.py", "reuse/collect_maintenance010_r2.py")


def ref(value):
    need(type(value) is dict and set(value) == {"path", "sha256"}, "exact_local_reference")
    return pinned(Path(value["path"]), value["sha256"])


def render(raw, replacements):
    text = raw.decode()
    tree = ast.parse(text)
    lines = text.splitlines(keepends=True)
    edits = []
    for name, value in replacements.items():
        nodes = [n for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1
                 and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name]
        need(len(nodes) == 1 and isinstance(nodes[0].value, ast.Constant) and nodes[0].value.value is None,
             "unbound_template_slot:" + name)
        n = nodes[0]
        need(n.lineno == n.end_lineno, "single_line_binding")
        edits.append((n.lineno-1, name + " = " + repr(value) + "\n"))
    for index, replacement in edits:
        lines[index] = replacement
    result = "".join(lines).encode()
    ast.parse(result)
    return result


def new_output(output):
    output = Path(output).absolute()
    need(output != HERE and output.resolve().is_relative_to(HERE) and ".." not in output.parts, "new_own_output_only")
    current = output
    while current != HERE.parent:
        need(not current.is_symlink(), "output_alias")
        current = current.parent
    need(not output.exists(), "create_only_output")
    return output


def inventory(files):
    return [{"path": name, "bytes": len(raw), "sha256": sha(raw),
             "git_blob_sha1": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()}
            for name, raw in sorted(files.items())]


def authority_request(request):
    need(set(request) == {"assembly", "corrected_contract", "correction_receipt", "package_review"}, "publication_request_exact_fields")
    need(type(request["assembly"]) is dict, "actual_assembly_request")
    for key in ("corrected_contract", "correction_receipt", "package_review"):
        need(request[key] is not None, "actual_reference_not_received:" + key)
    return {key: ref(request[key]) for key in ("corrected_contract", "correction_receipt", "package_review")}


def publication(request, output):
    output = new_output(output)
    supplied = authority_request(request)
    _, install, _, _ = p.source_closure()
    inspection = p.inspect_assembly(request["assembly"], install)
    corrected = json.loads(supplied["corrected_contract"])
    p.require_dispatch_contract(corrected, install)
    package_review = json.loads(supplied["package_review"])
    need(package_review.get("verdict") == "LIMITED_PACKAGE_GO" and package_review.get("must_fix") == [], "actual_package_review_required")
    pub_raw = render(read(HERE / "templates/publish_worker183.py"), {
        "PACKAGE_GO_SHA": sha(supplied["package_review"]), "CONTRACT_SHA": sha(supplied["corrected_contract"]),
        "CORRECTION_RECEIPT_SHA": sha(supplied["correction_receipt"])})
    pub = load(HERE / "templates/publish_worker183.py", pub_raw)
    assembly = request["assembly"]
    files = {
        "publish_worker183.py": pub_raw,
        "reuse/publish_worker169.py": pinned(BASE / "publication-final/reuse/publish_worker169.py", pub.ENGINE_SHA),
        "reuse/publish_worker170.py": pinned(BASE / "publication-final/reuse/publish_worker170.py", pub.ADAPTER_SHA),
        "source/FIXED_CONFIG.json": ref(assembly["fixed_config"]),
        "source/INSTALL_DELTA.json": pinned(p.CLOUD / "metadata/diagnostic-v5/INSTALL_DELTA.json", pub.INSTALL_SHA),
        "source/BASE182_MANIFEST.json": pinned(BASE / "publication-final/local-worker-client_windows_v1.1.23.182_manifest.json", pub.OLD["manifest_sha256"]),
        "source/DIAGNOSTIC_CONTRACT_ORIGINAL.json": pinned(p.CLOUD / "metadata/diagnostic-v5/DIAGNOSTIC_CONTRACT_FINAL.json", pub.ORIGINAL_CONTRACT_SHA),
        "source/DIAGNOSTIC_CONTRACT_FINAL.json": supplied["corrected_contract"],
        "source/CONTRACT_CORRECTION_RECEIPT.json": supplied["correction_receipt"],
        "source/SOURCE_QUALIFICATION_FINAL.json": pinned(p.CLOUD / "metadata/diagnostic-v5/SOURCE_QUALIFICATION_FINAL.json", pub.SOURCE_QUAL_SHA),
        "review/source-results.json": pinned(p.CLOUD / "review-v5/SOURCE_REVIEW_NATIVE_DIRECTORY_EOF_V5_R1.json", pub.SOURCE_GO_SHA),
        "review/package-results.json": supplied["package_review"],
        "local-worker-client_windows_v1.1.23.183.zip": ref(assembly["package"]),
        "local-worker-client_windows_v1.1.23.183_manifest.json": ref(assembly["manifest"]),
        "BUILD_IDENTITY_ORIGINAL.json": ref(assembly["build_identity"]),
    }
    need(set(files) == set(PUB_FILES), "fixed_publication_file_set")
    build = json.loads(files["BUILD_IDENTITY_ORIGINAL.json"])
    need(sha(files["BUILD_IDENTITY_ORIGINAL.json"]) == pub.BUILD_SHA
         and sha(files["source/FIXED_CONFIG.json"]) == pub.FIXED_CONFIG_SHA, "exact_Ohm_build_and_config")
    identity = {key: build[key] for key in ("worker_version", "package_sha256", "manifest_sha256", "manifest_identity_hash", "source_hash")}
    delta = {"scope": pub.SCOPE, "files": inventory(files), "publication_allowed": False, "independent_composition_review": "NOT_ISSUED"}
    files["binding-delta-MANIFEST.json"] = enc(delta)
    identity.update(scope=pub.SCOPE, binding_delta_manifest_sha256=sha(files["binding-delta-MANIFEST.json"]),
        author_thread_ids=[pub.AUTHOR], assembly_author="Ohm", assembly_build_identity_sha256=pub.BUILD_SHA,
        source_candidate_manifest_sha256=pub.CLOUD_MANIFEST_SHA, source_review_sha256=pub.SOURCE_GO_SHA,
        assembly_Cloud_source_review_sha256=pub.SOURCE_GO_SHA,
        state="OFFLINE_MATERIAL_ONLY_NON_AUTHOR_REVIEW_REQUIRED")
    files["RELEASE_IDENTITY.json"] = enc(identity)
    required = {"verdict": pub.VERDICT, "scope": pub.SCOPE,
        **{k: identity[k] for k in ("package_sha256", "manifest_sha256", "source_hash", "manifest_identity_hash", "binding_delta_manifest_sha256")},
        "publisher_sha256": sha(pub_raw), "source_review_sha256": pub.SOURCE_GO_SHA,
        "source_candidate_manifest_sha256": pub.CLOUD_MANIFEST_SHA, "package_review_sha256": pub.PACKAGE_GO_SHA,
        "corrected_contract_sha256": pub.CONTRACT_SHA, "contract_correction_receipt_sha256": pub.CORRECTION_RECEIPT_SHA,
        "contract_correction_source_only_qualified": True,
        "readonly_diagnostic_only": True, "formal_research_activation_authorized": False,
        "source_scope_qualified": True, "package_binding_qualified": True, "publisher_scope_qualified": True,
        "blocking_findings": [], "adoption_intent_absent": True, "claimed_preflight_only_package_qualified": True,
        "full_forward_research_qualified": False, "source_preflight_only": True,
        "requires_full_D_or_first_adopt": False, "shared180_consumers_preserved_qualified": True,
        "shared182_consumers_preserved_qualified": True,
        **{key: False for key in pub.FALSE_AUTHORITY}}
    files["PUBLICATION_REVIEW_CONTRACT.json"] = enc({"status": "REQUIREMENT_ONLY_NOT_REVIEW", "required_fields": required,
        "reviewer_thread_id": pub.REVIEWER, "forbidden_reviewers": [pub.AUTHOR, "019e40ff-ce83-7791-9a83-5768cfa08586"]})
    output.mkdir()
    publication_dir = output / "publication"
    for name, raw in files.items():
        create(publication_dir / name, raw)
    pub.identity(publication_dir)
    pub.source_binding(publication_dir)
    # Non-author package receipt is checked now; never synthesize a publication receipt.
    pi = package_review["package_identity"]
    need(package_review["schema"] == "worker183_independent_package_review_v1"
         and package_review["reviewer"]["thread_id"] == pub.REVIEWER
         and pi["worker_version"] == identity["worker_version"]
         and pi["package"]["sha256"] == identity["package_sha256"]
         and pi["raw_manifest"]["sha256"] == identity["manifest_sha256"]
         and pi["worker_source"]["sha256"] == identity["source_hash"]
         and pi["manifest_identity_hash"] == identity["manifest_identity_hash"], "actual_package_review_binding")
    core = {"schema": "worker183_publication_subset_v1", "files": inventory(files),
            "file_count": len(files), "total_bytes": sum(len(b) for b in files.values()),
            "state": "FIXED_MATERIAL_REQUIRES_NONAUTHOR_PUBLICATION_REVIEW"}
    core_raw = enc(core)
    create(output / "PUBLICATION_SUBSET_MANIFEST.json", core_raw)
    sup_raw = render(read(HERE / "templates/run_publication183.py"),
                     {"PUBLISHER_SHA": sha(pub_raw), "SUBSET_SHA": sha(core_raw)})
    create(publication_dir / "orchestration/run_publication183.py", sup_raw)
    sup = load(HERE / "templates/run_publication183.py", sup_raw)
    support = sup.support_contract(sha(sup_raw))
    create(output / "REVIEW_EXTENSION_CONTRACT.json", enc({"status": "REQUIREMENT_ONLY_NOT_REVIEW", "orchestration_support": support,
        "rule": "Popper actual single composite publication receipt must satisfy both original core and this support."}))
    # Static caller has no activation, INPUT, intent or publication REVIEW.
    caller_dir = output / "caller-static"
    for name, raw in files.items():
        create(caller_dir / name, raw)
    caller_raw = render(read(HERE / "templates/preflight183_once.py"), {"PUBLISHER_SHA": sha(pub_raw)})
    create(caller_dir / "preflight183_once.py", caller_raw)
    create(caller_dir / "run_bounded183.py", read(HERE / "templates/run_bounded183.py"))
    collector = pinned(PREP / "collector-component-r1/collect_preflight183.py", "0a722ca3924680b9933a7f886c3e99fb51cc2eb9f03dbca41f23070912946fea")
    old_literal = ('DIAGNOSTIC_CONTRACT_SHA = "' + p.CONTRACT_SHA + '"').encode()
    need(collector.count(old_literal) == 1, "exact_collector_contract_slot")
    collector = collector.replace(old_literal, ('DIAGNOSTIC_CONTRACT_SHA = "' + pub.CONTRACT_SHA + '"').encode())
    create(caller_dir / "collect_preflight183.py", collector)
    for name in CALLER_EXTRA:
        create(caller_dir / name, read(BASE / "caller-template-r1" / name))
    binder = render(read(HERE / "templates/bind_actual_input183.py"), {"PUBLICATION_SUBSET_SHA": sha(core_raw)})
    create(caller_dir / "bind_actual_input183.py", binder)
    caller = load(caller_dir / "preflight183_once.py")
    need(caller.payload(caller_dir, identity, "synthetic-shape-only")["params"] == json.loads(files["source/FIXED_CONFIG.json"])["params_template"],
         "exact_payload_template")
    static = {str(path.relative_to(caller_dir)): read(path) for path in caller_dir.rglob("*") if path.is_file()}
    create(output / "CALLER_STATIC_MANIFEST.json", enc({"files": inventory(static), "state": "STATIC_ONLY_NO_ACTIVATION_OR_INPUT"}))
    flow = {"schema": "worker183_Main_original_once_flow_v1", "Hub": str(pub.HUB_RELEASE),
        "publication": [str(sup.PYTHON), "-I", "-S", "-B", str(pub.HUB_RELEASE / "orchestration/run_publication183.py"),
                        "--review-sha256", "<ACTUAL_POPPER_COMPOSITE_PUBLICATION_REVIEW_SHA>"],
        "local_exact_bind": ["<LOCAL_PHYSICAL_PYTHON>", "-I", "-S", "-B", str(HERE / "prepare_transport183.py"),
                             "caller", "--request", "<ACTUAL_BIND_REQUEST.json>", "--output", str(caller_dir / "actual-bound-r1")],
        "caller_request_fields": ["static_directory", "task_id", "source", "activation", "publication_review", "publication_receipt"],
        "runtime": {"dryrun": [str(sup.PYTHON), "-B", str(pub.HUB_RELEASE / "run_bounded183.py"), "dryrun", "--attempt", "1", "--review-sha256", "<ACTUAL_CALLER_REVIEW_SHA>"],
                    "ingest": [str(sup.PYTHON), "-B", str(pub.HUB_RELEASE / "run_bounded183.py"), "ingest", "--attempt", "1", "--review-sha256", "<SAME_ACTUAL_CALLER_REVIEW_SHA>"],
                    "capture": [str(sup.PYTHON), "-B", str(pub.HUB_RELEASE / "run_bounded183.py"), "capture", "--attempt", "<1..20>",
                                "--review-sha256", "<ACTUAL_CALLER_REVIEW_SHA>", "--intent-sha256", "<ACTUAL_INGEST_INTENT_SHA>",
                                "--floor-exclusive", "<ACTUAL_INGEST_FLOOR>"]},
        "order": "Main stages fixed core+supervisor; Popper real composite receipt; Main one original publication; natural Host activation; actual bind and Popper exact caller review; Main dryrun once then ingest once; capture/reconcile only.",
        "not_a_shell_script": True, "all_unknown_values_are_non_executable_placeholders": True,
        "bounds": support, "no_automatic_retry": True,
        "no_future_activation_or_native_PASS_required_for_publication": True,
        "source_or_package_review_is_not_dispatch_review": True}
    create(output / "MAIN_FLOW.json", enc(flow))
    all_files = {str(path.relative_to(output)): read(path) for path in output.rglob("*") if path.is_file()}
    manifest = {"schema": "worker183_transport_bound_materials_v1", "files": inventory(all_files),
                "file_count": len(all_files), "total_bytes": sum(len(b) for b in all_files.values()),
                "publication_review_created": False, "INPUT_created": False}
    create(output / "MANIFEST.json", enc(manifest))
    return {"state": "FIXED_TRANSPORT_REQUIRES_POPPER_REVIEW", "output": str(output), "manifest_sha256": sha(enc(manifest)),
            "publication_subset_sha256": sha(core_raw), "caller_actual_INPUT": False}


def exact_caller(request, output):
    need(set(request) == {"static_directory", "task_id", "source", "activation", "publication_review", "publication_receipt"}, "actual_caller_request_fields")
    static = Path(request["static_directory"]).absolute()
    need(static.resolve().is_relative_to(HERE) and static.name == "caller-static", "fixed_local_static_namespace")
    manifest = json.loads(read(static.parent / "CALLER_STATIC_MANIFEST.json"))
    for row in manifest["files"]:
        need(len(pinned(static / row["path"], row["sha256"])) == row["bytes"], "static_caller_changed")
    binder = load(static / "bind_actual_input183.py")
    result = binder.bind({key: value for key, value in request.items() if key != "static_directory"}, Path(output))
    files = {str(path.relative_to(output)): read(path) for path in Path(output).rglob("*") if path.is_file()}
    create(Path(output) / "EXACT_CALLER_MANIFEST.json", enc({"files": inventory(files), "state": "ACTUAL_INPUT_REQUIRES_EXACT_NONAUTHOR_CALLER_REVIEW", "result": result}))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("inspect", "publication", "caller"))
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    request = json.loads(read(args.request))
    if args.phase == "publication":
        result = publication(request, args.output)
    elif args.phase == "caller":
        result = exact_caller(request, args.output)
    else:
        _, install, _, _ = p.source_closure()
        result = p.inspect_assembly(request, install)
        output = new_output(args.output)
        output.mkdir()
        create(output / "ASSEMBLY_INSPECTION.json", enc(result))
    print(json.dumps(result))


if __name__ == "__main__":
    main()

