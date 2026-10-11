"""Offline exact185 transport binding. Main alone executes; no candidate review is forged."""
import argparse
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import types
import zipfile

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/"transport184-r1"
BASE_STATIC=BASE/"bound-r1/caller-static"
sha=lambda raw:hashlib.sha256(raw).hexdigest()
enc=lambda value:(json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False)+"\n").encode()
BUILD_SHA="65aef0bdc90fb4875b40b87fc13e360e87a065e140ec08979bccd8de0f5f23d0"
FIXED_CONFIG_SHA="3b575c2051417095485f17f63d182f0fa6fb07398849fb949c31d35b626d79ee"
ASSEMBLY_FREEZE_SHA="afb3d36110c40ff3e041bb788eeba89af867ebf837b08c24befbdd8585ed50ce"
CLOUD_SHA="dc14f541223c61b15161cd6bae8a5342ae4e0a424f27901e6606e8b0b6c5c416"

def need(ok,code):
    if not ok:raise ValueError(code)

def load(path,raw=None):
    m=types.ModuleType("offline_"+path.stem);m.__file__=str(path)
    exec(compile(raw if raw is not None else path.read_bytes(),str(path),"exec"),m.__dict__)
    return m

p=load(HERE/"prepare_components185.py")
read,pinned,create=p.read,p.pinned,p.create
CALLER_EXTRA=p.REUSE[:6]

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


def inspect_assembly(request, install):
    need(set(request) == {"package", "manifest", "build_identity", "fixed_config"}, "assembly_request_exact_fields")
    def ref(name):
        value = request[name]
        need(set(value) == {"path", "sha256"}, "assembly_reference")
        return pinned(Path(value["path"]), value["sha256"])
    package, raw, build_raw, config_raw = (ref(k) for k in ("package", "manifest", "build_identity", "fixed_config"))
    build, manifest, config = map(json.loads, (build_raw, raw, config_raw))
    old = json.loads(read(BASE_STATIC / "RELEASE_IDENTITY.json"))
    need(len(package) <= 2*1024*1024 and len(raw) <= 256*1024, "original_package_bounds")
    semantic = sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())
    need(build["worker_version"] == "1.1.23.185" and manifest["worker_version"] == manifest["current_worker_version"] == "V1.1.23.185", "actual185_version")
    expected = {"package_sha256": sha(package), "manifest_sha256": sha(raw), "manifest_identity_hash": semantic}
    need(all(build[k] == v for k, v in expected.items()) and manifest["package_hash"] == expected["package_sha256"], "actual185_build_pins")
    need(build["base_identity"] == {k: old[k] for k in ("worker_version", "package_sha256", "manifest_sha256", "source_hash", "manifest_identity_hash")}, "actual184_base")
    need(build["source_manifest_sha256"] == CLOUD_SHA, "actual_v7_source_manifest")
    import io
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        entries = archive.infolist()
        rows = manifest["files"]
        need(len(rows) <= 256 and len(entries) == len(rows) == len({x.filename for x in entries}), "zip_unique_member_count")
        expected_rows = {row["path"]: row for row in rows}
        need(set(expected_rows) == {item.filename for item in entries} and len({n.casefold() for n in expected_rows}) == len(expected_rows), "zip_exact_member_set")
        need(sum(i.file_size for i in entries) <= 64*1024*1024, "zip_uncompressed_bound")
        for item in entries:
            name = PurePosixPath(item.filename)
            need(not name.is_absolute() and ".." not in name.parts and "\\" not in item.filename and not item.is_dir() and (item.external_attr >> 16 & 0o170000) != 0o120000, "zip_plain_member")
            body = archive.read(item)
            need(len(body) == expected_rows[item.filename]["size_bytes"] and sha(body) == expected_rows[item.filename]["sha256"], "zip_member_pin")
        old_rows = json.loads(pinned(BASE_STATIC / "local-worker-client_windows_v1.1.23.184_manifest.json", old["manifest_sha256"]))["files"]
        for item in old_rows:
            if item["path"] != "local_worker_client.py":
                need(expected_rows.get(item["path"]) == item, "all_existing184_members_preserved")
        for item in install["new_members"]:
            new = expected_rows[item["install_path"]]
            need(new["sha256"] == item["sha256"] and new["size_bytes"] == item["size_bytes"], "exact_v7_new_member")
        worker = archive.read("local_worker_client.py")
    need(build["source_hash"] == manifest["source_hash"] == sha(worker), "actual185_worker")
    params = config["params_template"]
    need(config["task_type"] == "system_observability" and params["D_source_preflight"] == install["selector"], "actual_v7_selector")
    need(params["D_project_observer_action"] == "restart_pages" and all(params[k] is True for k in ("read_only", "no_model_call", "live_forbidden", "deploy_forbidden")), "fixed_readonly_scope")
    for key, source in (("package_hash", "package_sha256"), ("source_hash", "source_hash"), ("manifest_identity_hash", "manifest_identity_hash"), ("worker_version", "worker_version")):
        need(params["D_readonly_bundle_ref"][key] == build[source], "fixed_config_release_pin")
    return {"state": "ASSEMBLY_BYTES_CHECKED_NOT_PACKAGE_OR_PUBLICATION_REVIEW",
            "build_identity_sha256": sha(build_raw), "fixed_config_sha256": sha(config_raw),
            **expected, "source_hash": sha(worker), "member_count": len(rows)}


def package_assertions(ticket,identity):
    need(ticket.get("verdict")=="LIMITED_PACKAGE_GO" and ticket.get("must_fix")==[],
         "actual_package_GO_required")
    need(type(ticket.get("schema")) is str and "185" in ticket["schema"],"actual185_review_schema")
    assertions=[
        {"path":["reviewer","thread_id"],"value":"01a12469-ab95-7950-b017-861ed7189976"},
        {"path":["package_identity","worker_version"],"value":identity["worker_version"]},
        {"path":["package_identity","package","sha256"],"value":identity["package_sha256"]},
        {"path":["package_identity","raw_manifest","sha256"],"value":identity["manifest_sha256"]},
        {"path":["package_identity","worker_source","sha256"],"value":identity["source_hash"]},
        {"path":["package_identity","manifest_identity_hash"],"value":identity["manifest_identity_hash"]},
        {"path":["package_identity","build_identity","sha256"],"value":BUILD_SHA},
        {"path":["package_identity","frozen_inventory","sha256"],"value":ASSEMBLY_FREEZE_SHA},
    ]
    for row in assertions:
        value=ticket
        for key in row["path"]:value=value[key]
        need(type(value) is type(row["value"]) and value==row["value"],"real_package_review_binding")
    return assertions

def assembly(request):
    need(set(request)=={"package","manifest","build_identity","fixed_config"},"assembly_request")
    need(sha(ref(request["build_identity"]))==BUILD_SHA,"Fixed185_build_identity")
    need(sha(ref(request["fixed_config"]))==FIXED_CONFIG_SHA,"Fixed185_fixed_config")
    contract,install,_=p.source_closure()
    inspection=inspect_assembly(request,dict(install,selector=contract["caller_contract"]["params"]["D_source_preflight"]))
    return inspection

def publication(request,output):
    need(set(request)=={"assembly","package_review"},"actual_publication_request_fields")
    need(request["package_review"] is not None,"WAIT_ACTUAL_POPPER185_PACKAGE_REVIEW")
    supplied=ref(request["package_review"])
    inspection=assembly(request["assembly"])
    build_raw=ref(request["assembly"]["build_identity"])
    build=json.loads(build_raw)
    identity={k:build[k] for k in ("worker_version","package_sha256","manifest_sha256","source_hash","manifest_identity_hash")}
    ticket=json.loads(supplied)
    assertions=package_assertions(ticket,identity)
    output=new_output(output)
    pub_raw=render(read(HERE/"templates/publish_worker185.py"),{
        "BUILD_SHA":BUILD_SHA,"FIXED_CONFIG_SHA":FIXED_CONFIG_SHA,"PACKAGE_GO_SHA":sha(supplied),
        "PACKAGE_REVIEW_SCHEMA":ticket["schema"],"PACKAGE_REVIEW_ASSERTIONS":assertions})
    pub=load(HERE/"templates/publish_worker185.py",pub_raw)
    files={
        "publish_worker185.py":pub_raw,
        "reuse/publish_worker169.py":pinned(BASE_STATIC/"reuse/publish_worker169.py",pub.ENGINE_SHA),
        "reuse/publish_worker170.py":pinned(BASE_STATIC/"reuse/publish_worker170.py",pub.ADAPTER_SHA),
        "source/FIXED_CONFIG.json":ref(request["assembly"]["fixed_config"]),
        "source/BASE184_MANIFEST.json":pinned(BASE_STATIC/"local-worker-client_windows_v1.1.23.184_manifest.json",pub.OLD["manifest_sha256"]),
        "review/package-results.json":supplied,
        "local-worker-client_windows_v1.1.23.185.zip":ref(request["assembly"]["package"]),
        "local-worker-client_windows_v1.1.23.185_manifest.json":ref(request["assembly"]["manifest"]),
        "BUILD_IDENTITY_ORIGINAL.json":build_raw,
    }
    files.update({name:pinned(p.CLOUD/path,digest) for name,(path,digest) in p.SOURCE_FILES.items()})
    delta={"scope":pub.SCOPE,"files":inventory(files),"publication_allowed":False,
           "independent_composition_review":"NOT_ISSUED"}
    files["binding-delta-MANIFEST.json"]=enc(delta)
    identity.update(scope=pub.SCOPE,binding_delta_manifest_sha256=sha(files["binding-delta-MANIFEST.json"]),
        author_thread_ids=[pub.AUTHOR],assembly_author="Nietzsche",assembly_build_identity_sha256=BUILD_SHA,
        source_candidate_manifest_sha256=pub.CLOUD_MANIFEST_SHA,source_review_sha256=pub.SOURCE_GO_SHA,
        state="OFFLINE_MATERIAL_ONLY_NONAUTHOR_PUBLICATION_REVIEW_REQUIRED")
    files["RELEASE_IDENTITY.json"]=enc(identity)
    required={"verdict":pub.VERDICT,"scope":pub.SCOPE,
        **{k:identity[k] for k in ("package_sha256","manifest_sha256","source_hash","manifest_identity_hash","binding_delta_manifest_sha256")},
        "publisher_sha256":sha(pub_raw),"source_review_sha256":pub.SOURCE_GO_SHA,
        "source_candidate_manifest_sha256":pub.CLOUD_MANIFEST_SHA,"package_review_sha256":pub.PACKAGE_GO_SHA,
        "diagnostic_contract_sha256":pub.CONTRACT_SHA,"alias_stock_contract_sha256":pub.ALIAS_CONTRACT_SHA,
        "source_scope_qualified":True,"package_binding_qualified":True,"publisher_scope_qualified":True,
        "blocking_findings":[],"adoption_intent_absent":True,"claimed_preflight_only_package_qualified":True,
        "full_forward_research_qualified":False,"formal_research_activation_authorized":False,
        "source_preflight_only":True,"readonly_diagnostic_only":True,"requires_full_D_or_first_adopt":False,
        "shared180_consumers_preserved_qualified":True,"shared182_consumers_preserved_qualified":True,
        "shared183_consumers_preserved_qualified":True,
        "shared184_consumers_preserved_qualified":True,**{key:False for key in pub.FALSE_AUTHORITY}}
    files["PUBLICATION_REVIEW_CONTRACT.json"]=enc({"status":"REQUIREMENT_ONLY_NOT_REVIEW",
        "required_fields":required,"reviewer_thread_id":pub.REVIEWER,
        "forbidden_reviewers":[pub.AUTHOR,"019e40ff-ce83-7791-9a83-5768cfa08586"]})
    output.mkdir()
    destination=output/"publication"
    for name,data in files.items():create(destination/name,data)
    pub.identity(destination);pub.source_binding(destination);pub.package_binding(destination)
    core={"schema":"worker185_publication_subset_v1","files":inventory(files),
          "file_count":len(files),"total_bytes":sum(len(v) for v in files.values()),
          "state":"FIXED_MATERIAL_REQUIRES_NONAUTHOR_PUBLICATION_REVIEW"}
    core_raw=enc(core)
    create(output/"PUBLICATION_SUBSET_MANIFEST.json",core_raw)
    sup_raw=render(read(HERE/"templates/run_publication185.py"),{"PUBLISHER_SHA":sha(pub_raw),"SUBSET_SHA":sha(core_raw)})
    create(destination/"orchestration/run_publication185.py",sup_raw)
    sup=load(destination/"orchestration/run_publication185.py",sup_raw)
    support=sup.support_contract(sha(sup_raw))
    create(output/"REVIEW_EXTENSION_CONTRACT.json",enc({"status":"REQUIREMENT_ONLY_NOT_REVIEW",
        "orchestration_support":support,"rule":"One actual composite Popper publication receipt; no author signature"}))
    static=output/"caller-static"
    for name,data in files.items():create(static/name,data)
    create(static/"preflight185_once.py",render(read(HERE/"templates/preflight185_once.py"),{"PUBLISHER_SHA":sha(pub_raw)}))
    for name in ("collect_preflight185.py","run_bounded185.py"):
        create(static/name,read(HERE/"templates"/name))
    for name in CALLER_EXTRA:create(static/name,read(BASE_STATIC/name))
    create(static/"bind_actual_input185.py",render(read(HERE/"templates/bind_actual_input185.py"),{"PUBLICATION_SUBSET_SHA":sha(core_raw)}))
    caller=load(static/"preflight185_once.py")
    need(caller.payload(static,identity,"synthetic-shape-only")["params"]==json.loads(files["source/FIXED_CONFIG.json"])["params_template"],
         "full_actual_FIXED_CONFIG_payload")
    all_static={str(path.relative_to(static)):read(path) for path in static.rglob("*") if path.is_file()}
    create(output/"CALLER_STATIC_MANIFEST.json",enc({"state":"STATIC_ONLY_NO_ACTIVATION_OR_INPUT","files":inventory(all_static)}))
    create(output/"MAIN_FLOW.json",enc({
        "schema":"worker185_Main_original_once_flow_v1","Hub":str(pub.HUB_RELEASE),
        "publication":[str(sup.PYTHON),"-I","-S","-B",str(pub.HUB_RELEASE/"orchestration/run_publication185.py"),
                       "--review-sha256","<ACTUAL_POPPER_PUBLICATION_REVIEW_SHA>"],
        "outer_argv_definition":str(HERE/"outer_launch185.py"),
        "outer_requirements":{"no_block":True,"Restart":"no","TimeoutStartSec":210,"original_Main_O_EXCL":True,
                              "same_actual_unit_and_argv":True,"launch0_is_business_success":False},
        "caller_request_fields":["static_directory","task_id","source","activation","publication_review","publication_receipt"],
        "local_exact_bind":["<LOCAL_PHYSICAL_PYTHON>","-I","-S","-B",str(HERE/"prepare_transport185.py"),"caller",
                            "--request","<ACTUAL_BIND_REQUEST.json>","--output",str(static/"actual-bound-r1")],
        "runtime":{phase:[str(sup.PYTHON),"-B",str(pub.HUB_RELEASE/"run_bounded185.py"),phase,"--attempt","1",
                          "--review-sha256","<SAME_ACTUAL_CALLER_REVIEW_SHA>"] for phase in ("dryrun","ingest")},
        "capture":[str(sup.PYTHON),"-B",str(pub.HUB_RELEASE/"run_bounded185.py"),"capture","--attempt","<1..20>",
                   "--review-sha256","<ACTUAL_CALLER_REVIEW_SHA>","--intent-sha256","<ACTUAL_INGEST_INTENT_SHA>",
                   "--floor-exclusive","<ACTUAL_INGEST_FLOOR>"],
        "bounds":support,"automatic_retry":False,"all_placeholders_are_non_executable":True,
        "old184_7523":"FAILED_CONSUMED_NO_REPLAY","generation":"LATE_ACTUAL_ACTIVATION_ONLY"}))
    everything={str(path.relative_to(output)):read(path) for path in output.rglob("*") if path.is_file()}
    manifest={"schema":"worker185_transport_bound_materials_v1","files":inventory(everything),
              "file_count":len(everything),"total_bytes":sum(len(v) for v in everything.values()),
              "publication_review_created":False,"INPUT_created":False}
    create(output/"MANIFEST.json",enc(manifest))
    return {"state":"FIXED_TRANSPORT_REQUIRES_POPPER_REVIEW","manifest_sha256":sha(enc(manifest)),
            "publication_subset_sha256":sha(core_raw),"actual_INPUT_created":False}

def exact_caller(request, output):
    need(set(request) == {"static_directory", "task_id", "source", "activation", "publication_review", "publication_receipt"}, "actual_caller_request_fields")
    static = Path(request["static_directory"]).absolute()
    need(static.resolve().is_relative_to(HERE) and static.name == "caller-static", "fixed_local_static_namespace")
    manifest = json.loads(read(static.parent / "CALLER_STATIC_MANIFEST.json"))
    for row in manifest["files"]:
        need(len(pinned(static / row["path"], row["sha256"])) == row["bytes"], "static_caller_changed")
    binder = load(static / "bind_actual_input185.py")
    result = binder.bind({key: value for key, value in request.items() if key != "static_directory"}, Path(output))
    files = {str(path.relative_to(output)): read(path) for path in Path(output).rglob("*") if path.is_file()}
    create(Path(output) / "EXACT_CALLER_MANIFEST.json", enc({"files": inventory(files), "state": "ACTUAL_INPUT_REQUIRES_EXACT_NONAUTHOR_CALLER_REVIEW", "result": result}))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=("inspect","publication","caller"))
    parser.add_argument("--request",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    request=json.loads(read(args.request))
    if args.phase=="publication":result=publication(request,args.output)
    elif args.phase=="caller":result=exact_caller(request,args.output)
    else:
        result=assembly(request);out=new_output(args.output);out.mkdir()
        create(out/"ASSEMBLY_INSPECTION.json",enc(result))
    print(json.dumps(result))
if __name__=="__main__":main()
