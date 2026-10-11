"""Offline185 component preparation. No package authoring, launch or task creation."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "transport184-r1"
BASE_STATIC = BASE / "bound-r1/caller-static"
WORK = next(p for p in HERE.parents if p.name == "r10-r2-business-continuation-20261010")
CLOUD = WORK / "deterministic-grant-intake-20261011/cloud-d-readonly-alias-stock-v7-r1"
CLOUD_SHA = "dc14f541223c61b15161cd6bae8a5342ae4e0a424f27901e6606e8b0b6c5c416"
CONTRACT_SHA = "22cc268909adc16b4c812448c4b766a147a9c2058b29235ae2975fc4c064abd8"
INSTALL_SHA = "80af32aaf8460bd4e26401ab6fd3525d09d1f70c8f296f2aaf0ecefcfdf01c1b"
SOURCE_GO_SHA = "bc98538c4ebca18d661f7f57cc6a61a5bbf17beaf8478d3a74905a1e1fff816d"
BASE_MANIFEST_SHA = "576b426e44dbfcc6e9455d304a87c6157fedc44c37241e0cd05b94ec947aca71"
BASE_COLLECTOR_SHA = "44bc1b2fb277886c0c1ba0137fe0c0bf0bc571c9d1df55907637d6ee7210ba89"
SAFE184_SHA = "33403a7447a63d67cffcb9c1d5489fa7b4514132d2f4d196288cc4703a6bc8a3"
OUTER_REVIEW = WORK / "windows-adoption-independent-review/claimed-preflight183-v5-r1/outer-launch-nonblocking-review-r1/REVIEW.json"
sha = lambda b: hashlib.sha256(b).hexdigest()
enc = lambda v: (json.dumps(v, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode()
SOURCE_FILES = {
    "source/DIAGNOSTIC_CONTRACT_FINAL.json": ("metadata/diagnostic-v7/DIAGNOSTIC_CONTRACT_FINAL.json", CONTRACT_SHA),
    "source/INSTALL_DELTA.json": ("metadata/diagnostic-v7/INSTALL_DELTA.json", INSTALL_SHA),
    "review/source-results.json": ("review/native-v7/SOURCE_REVIEW_FINAL_R3.json", SOURCE_GO_SHA),
    "source/ALIAS_STOCK_CONTRACT.json": ("metadata/diagnostic-v7/CONTRACT.json", "6d26f7817874365dd9053f4068c438368330ba13210c2c1ef9c1dd6b4e36e512"),
}
REUSE = ("api28_binding.py", "consumer_owner_scope.json", "reuse/d_once.py",
         "reuse/original_profile_once.py", "reuse/collect_metadata180.py",
         "reuse/collect_maintenance010_r2.py", "reuse/publish_worker169.py",
         "reuse/publish_worker170.py")
TEMPLATES = ("publish_worker185.py", "preflight185_once.py", "collect_preflight185.py",
             "run_publication185.py", "run_bounded185.py", "bind_actual_input185.py")

def need(ok, code):
    if not ok:
        raise ValueError(code)

def read(path, limit=4*1024*1024):
    path = Path(path)
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit, "plain_bounded_file")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        raw = stream.read(limit+1)
        middle = os.fstat(stream.fileno())
    sig = lambda s: (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
    need(len(raw) == before.st_size and sig(before) == sig(middle) == sig(path.lstat()), "file_changed")
    return raw

def pinned(path, digest):
    data = read(path)
    need(sha(data) == digest, "pin:" + Path(path).name)
    return data

def inventory(files):
    return [{"path": k, "bytes": len(v), "sha256": sha(v),
             "git_blob_sha1": hashlib.sha1(b"blob " + str(len(v)).encode() + b"\0" + v).hexdigest()}
            for k,v in sorted(files.items())]

def create(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data); stream.flush(); os.fsync(stream.fileno())

def source_closure():
    rows = json.loads(pinned(CLOUD/"MANIFEST.json", CLOUD_SHA))
    need(len(rows) == 252 and sum(r["size_bytes"] for r in rows) == 2047272, "fixed252_count")
    seen = set()
    for r in rows:
        name = PurePosixPath(r["path"])
        need(not name.is_absolute() and ".." not in name.parts and str(name) not in seen, "source_manifest_path")
        seen.add(str(name))
        data = pinned(CLOUD/str(name), r["sha256"])
        need(len(data) == r["size_bytes"] and hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest() == r["git_blob_sha1"], "source_size_gitblob")
    contract, install, review = (json.loads(pinned(CLOUD/p,d)) for p,d in (
        SOURCE_FILES["source/DIAGNOSTIC_CONTRACT_FINAL.json"], SOURCE_FILES["source/INSTALL_DELTA.json"],
        SOURCE_FILES["review/source-results.json"]))
    evidence_pins = {r["sha256"] for r in review["evidence"]}
    need(review["verdict"] == "LIMITED_READONLY_SOURCE_GO" and review["must_fix"] == []
         and {CONTRACT_SHA, INSTALL_SHA} <= evidence_pins, "real_v7_source_review")
    pins = {r["candidate_path"].rsplit("/",1)[-1]:r for r in review["sources"]}
    for r in install["new_members"] + [install["insertion"]]:
        need(pins[r["install_path"]]["sha256"] == r["sha256"], "source_review_member")
        delivered = r["source"]
        need(len(pinned(CLOUD/delivered,r["sha256"])) == r["size_bytes"], "source_member")
    need(contract["producer_source_pins"] == install["new_members"]
         and contract["worker_insertion_sha256"] == install["insertion"]["sha256"]
         and contract["caller_contract"]["params"]["D_source_preflight"] == "original_ft2026_8_claimed_source_preflight_v7_shared180"
         and contract["caller_contract"]["D_project_observer_mode_source_sha256"] == install["new_members"][0]["sha256"],
         "v7_dispatch_metadata_matches")
    tree = ast.parse(read(CLOUD/"integration"/install["insertion"]["install_path"]))
    need(contract["caller_contract"]["params"]["D_source_preflight"] in
         {n.value for n in ast.walk(tree) if isinstance(n,ast.Constant) and type(n.value) is str},
         "actual_insertion_selector")
    return contract, install, review

def baseline():
    rows = json.loads(pinned(BASE/"bound-r1/MANIFEST.json", BASE_MANIFEST_SHA))["files"]
    for r in rows:
        need(len(pinned(BASE/"bound-r1"/r["path"],r["sha256"])) == r["bytes"], "old_frozen_file")
    safe_path = BASE/"actual-diagnostic-r1/SAFE_RESULT.json"
    safe = json.loads(pinned(safe_path, SAFE184_SHA))
    results = [r for r in safe["records"] if r["commit_seq"] == 7523 and
               "D_preflight_failure" in r.get("projection",{}).get("details",{})]
    need(len(results) == 1 and safe["confirmed_ingest_commit_found"] is True, "actual184_single_result")
    body = results[0]["projection"]
    process = body["details"]["D_preflight_failure"]["native_child"]
    need(process["child"]["predicate"] == "native_object_NON_DIRECTORY_links_MULTIPLE_FORBIDDEN"
         and process["root_ordinal"] == 10 and process["returncode"] == 1
         and process["timeout"] is False and process["tree_exit_confirmed"] is True
         and process["source_recheck"] == "MATCH", "actual184_failed_compound_no_timeout")
    return {"path":str(safe_path), "sha256":SAFE184_SHA, "bytes":len(read(safe_path)),
            "task_id":safe["task_id"], "commits":[7520,7522,7523],
            "outcome":"FAILED_RETAINED", "clause":"native_object_NON_DIRECTORY_links_MULTIPLE_FORBIDDEN", "root_ordinal":10,
            "other_roots_complete_proven":False, "old_task_retry_authorized":False,
            "private_result_read":False}

def prepare(output):
    output = Path(output).absolute()
    need(output != HERE and output.resolve().is_relative_to(HERE) and ".." not in output.parts, "own_new_output")
    current = output
    while current != HERE.parent:
        need(not current.is_symlink(), "output_alias"); current=current.parent
    need(not output.exists(), "create_only_output")
    contract, install, review = source_closure()
    prior = baseline()
    pinned(BASE_STATIC/"collect_preflight184.py", BASE_COLLECTOR_SHA)
    files = {name:pinned(CLOUD/path,digest) for name,(path,digest) in SOURCE_FILES.items()}
    files.update({name:read(HERE/"templates"/name) for name in TEMPLATES})
    files.update({name:read(BASE_STATIC/name) for name in REUSE})
    outer = read(OUTER_REVIEW)
    need(json.loads(outer)["verdict"] == "LIMITED_GO_OUTER_SYSTEMD_RUN_NO_BLOCK_ONLY", "existing_outer_review")
    files["evidence/OUTER_NO_BLOCK_REVIEW_ORIGINAL.json"] = outer
    files["evidence/ACTUAL184_CONSUMED.json"] = enc(prior)
    files["PREPARATION_STATE.json"] = enc({
        "state":"WAIT_APPLICABLE_NONAUTHOR185_PACKAGE_REVIEW",
        "source_manifest_sha256":CLOUD_SHA, "source_review_sha256":SOURCE_GO_SHA,
        "contract_sha256":CONTRACT_SHA, "templates_only_no_runtime_activation":True,
        "future_references":["Nietzsche BUILD_IDENTITY, package, raw manifest, FIXED_CONFIG, frozen inventory",
                             "Popper actual package review with its real schema/field paths",
                             "later actual publication receipt and natural185 activation; then exact caller review"],
        "not_required_for_current_source_preparation":["fullD","grant","engine","future Windows PASS"],
        "actual_INPUT_created":False,"actual_generation_created":False,"claim_created":False,
        "production_allowed":False,"old184_outcome":"FAILED_7523_CONSUMED",
        "outer_launch_zero_means_submission_only":True})
    output.mkdir()
    for name,data in files.items(): create(output/name,data)
    manifest={"schema":"worker185_prepackage_transport_components_v1","files":inventory(files),
              "file_count":len(files),"total_bytes":sum(len(v) for v in files.values()),
              "state":"AUTHOR_CANDIDATE_NOT_PUBLICATION_OR_CALLER_GO"}
    create(output/"MANIFEST.json",enc(manifest))
    return {"output":str(output),"manifest_sha256":sha(enc(manifest)),
            "file_count":len(files),"total_bytes":manifest["total_bytes"],
            "state":"WAIT_APPLICABLE_NONAUTHOR185_PACKAGE_REVIEW"}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(prepare(args.output)))
if __name__ == "__main__":
    main()
