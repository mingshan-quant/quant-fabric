"""Offline184 component preparation. No package authoring, launch or task creation."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "transport183-r1"
BASE_STATIC = BASE / "bound-r1/caller-static"
WORK = next(p for p in HERE.parents if p.name == "r10-r2-business-continuation-20261010")
CLOUD = WORK / "deterministic-grant-intake-20261011/cloud-d-native-object-clause-v6-r1"
CLOUD_SHA = "9e5c6563a51d25370d77eb3f457bf026b63f9e3e90dddef0293ca97f41975d23"
CONTRACT_SHA = "0c3aef1081eef764936505074dcc430d6bdfedf4237ec246ecb3303380c2bc12"
INSTALL_SHA = "d1106a683de769661315d956d6d0e5b4d89f28cac96310bedc57962e86b3103b"
SOURCE_GO_SHA = "3426a37849aa4316c5d07089c8c540c71d78553ffc145155ff3900ba6a055a81"
BASE_MANIFEST_SHA = "7de9042e7f136d4abc418094f243f7985899018c7433275d6789b2695d169e48"
BASE_COLLECTOR_SHA = "54b0ca04a62e061ef4d32792263e807578fd28c54f347119e813a454d1de2281"
SAFE183_SHA = "14f84b18c570e1829c669144a43429f1f9e0c18d127a59ec0a8c1270b705ebfb"
OUTER_REVIEW = WORK / "windows-adoption-independent-review/claimed-preflight183-v5-r1/outer-launch-nonblocking-review-r1/REVIEW.json"
sha = lambda b: hashlib.sha256(b).hexdigest()
enc = lambda v: (json.dumps(v, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode()
SOURCE_FILES = {
    "source/DIAGNOSTIC_CONTRACT_FINAL.json": ("metadata/diagnostic-v6/DIAGNOSTIC_CONTRACT_FINAL.json", CONTRACT_SHA),
    "source/INSTALL_DELTA.json": ("metadata/diagnostic-v6/INSTALL_DELTA.json", INSTALL_SHA),
    "review/source-results.json": ("review/native-v6/SOURCE_REVIEW_NATIVE_OBJECT_CLAUSE_V6_R1.json", SOURCE_GO_SHA),
    "source/CLAUSE_MAPPING_R2.json": ("metadata/diagnostic-v6/CLAUSE_MAPPING_R2.json", "6b25a147b2efb7e455028edd8b91ef3a1a4591c183141613b66c665c5329a694"),
    "source/CLAUSE_MAPPING_R2_SUPPLEMENT.json": ("review/native-v6/CLAUSE_MAPPING_R2_SUPPLEMENT.json", "5d12250370d237e35a771f63a14848b39a83094bcd1cd57caaa9b67c7629b58d"),
}
REUSE = ("api28_binding.py", "consumer_owner_scope.json", "reuse/d_once.py",
         "reuse/original_profile_once.py", "reuse/collect_metadata180.py",
         "reuse/collect_maintenance010_r2.py", "reuse/publish_worker169.py",
         "reuse/publish_worker170.py")
TEMPLATES = ("publish_worker184.py", "preflight184_once.py", "collect_preflight184.py",
             "run_publication184.py", "run_bounded184.py", "bind_actual_input184.py")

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
    need(len(rows) == 176 and sum(r["size_bytes"] for r in rows) == 1606220, "fixed176_count")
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
    need(review["verdict"] == "LIMITED_SOURCE_GO" and review["must_fix"] == []
         and review["contract"]["sha256"] == CONTRACT_SHA and review["install_delta"]["sha256"] == INSTALL_SHA,
         "real_v6_source_review")
    pins = {r["path"].rsplit("/",1)[-1]:r for r in review["sources"]}
    for r in install["new_members"] + [install["insertion"]]:
        need(pins[r["install_path"]]["sha256"] == r["sha256"], "source_review_member")
        delivered = ("integration/" + r["install_path"]) if r is install["insertion"] else r["source"]
        need(len(pinned(CLOUD/delivered,r["sha256"])) == r["size_bytes"], "source_member")
    need(contract["producer_source_pins"] == install["new_members"]
         and contract["worker_insertion_sha256"] == install["insertion"]["sha256"]
         and contract["caller_contract"]["params"]["D_source_preflight"] == "original_ft2026_8_claimed_source_preflight_v6_shared180"
         and contract["caller_contract"]["D_project_observer_mode_source_sha256"] == install["new_members"][0]["sha256"],
         "v6_dispatch_metadata_matches")
    tree = ast.parse(read(CLOUD/"integration"/install["insertion"]["install_path"]))
    need(contract["caller_contract"]["params"]["D_source_preflight"] in
         {n.value for n in ast.walk(tree) if isinstance(n,ast.Constant) and type(n.value) is str},
         "actual_insertion_selector")
    return contract, install, review

def baseline():
    rows = json.loads(pinned(BASE/"bound-r1/MANIFEST.json", BASE_MANIFEST_SHA))["files"]
    for r in rows:
        need(len(pinned(BASE/"bound-r1"/r["path"],r["sha256"])) == r["bytes"], "old_frozen_file")
    safe_path = BASE_STATIC/"actual-bound-r1/actual-capture2/SAFE_RESULT.json"
    safe = json.loads(pinned(safe_path, SAFE183_SHA))
    results = [r for r in safe["records"] if r["commit_seq"] == 7493 and
               "D_preflight_failure" in r.get("projection",{}).get("details",{})]
    need(len(results) == 1 and safe["confirmed_ingest_commit_found"] is True, "actual183_single_result")
    body = results[0]["projection"]
    process = body["details"]["D_preflight_failure"]["native_child"]
    need(process["child"]["predicate"] == "native_object_allocation_or_alias"
         and process["root_ordinal"] == 10 and process["returncode"] == 1
         and process["timeout"] is False and process["tree_exit_confirmed"] is True
         and process["source_recheck"] == "MATCH", "actual183_failed_compound_no_timeout")
    return {"path":str(safe_path), "sha256":SAFE183_SHA, "bytes":len(read(safe_path)),
            "task_id":safe["task_id"], "commits":[7490,7492,7493],
            "outcome":"FAILED_RETAINED", "clause":"UNOBSERVED", "root_ordinal":10,
            "other_roots_complete_proven":False, "old_task_retry_authorized":False,
            "private_result_read":False}

def collector_expected():
    text = pinned(BASE_STATIC/"collect_preflight183.py", BASE_COLLECTOR_SHA).decode()
    replacements = {
        "17722e0d14bbcfb4d796e47ff70a4fa281a65cf7f9aa9d58f26934cd5d7bb8d6":CONTRACT_SHA,
        "qf_d_project_native_pages_diagnostic_v5.py":"qf_d_project_native_pages_diagnostic_v6.py",
        "fixed_v5_diagnostic_contract_identity":"fixed_v6_diagnostic_contract_identity",
        "FIXED_V5_ENVELOPE_MATCHED":"FIXED_V6_ENVELOPE_MATCHED",
        "preflight183_once.py":"preflight184_once.py",
        "original180_reader_bound183":"original180_reader_bound184",
        "readonly183_caller":"readonly184_caller",
        "claimed_diagnostic_v5_bounded_readback_v1":"claimed_diagnostic_v6_bounded_readback_v1"}
    for old,new in replacements.items():
        need(old in text, "collector_forward_literal")
        text = text.replace(old,new)
    return text.encode()

def prepare(output):
    output = Path(output).absolute()
    need(output != HERE and output.resolve().is_relative_to(HERE) and ".." not in output.parts, "own_new_output")
    current = output
    while current != HERE.parent:
        need(not current.is_symlink(), "output_alias"); current=current.parent
    need(not output.exists(), "create_only_output")
    contract, install, review = source_closure()
    prior = baseline()
    need(read(HERE/"templates/collect_preflight184.py") == collector_expected(), "exact_collector_delta")
    files = {name:pinned(CLOUD/path,digest) for name,(path,digest) in SOURCE_FILES.items()}
    files.update({name:read(HERE/"templates"/name) for name in TEMPLATES})
    files.update({name:read(BASE_STATIC/name) for name in REUSE})
    outer = read(OUTER_REVIEW)
    need(json.loads(outer)["verdict"] == "LIMITED_GO_OUTER_SYSTEMD_RUN_NO_BLOCK_ONLY", "existing_outer_review")
    files["evidence/OUTER_NO_BLOCK_REVIEW_ORIGINAL.json"] = outer
    files["evidence/ACTUAL183_CONSUMED.json"] = enc(prior)
    files["PREPARATION_STATE.json"] = enc({
        "state":"WAIT_FIXED_OHM184_PACKAGE_AND_APPLICABLE_PACKAGE_REVIEW",
        "source_manifest_sha256":CLOUD_SHA, "source_review_sha256":SOURCE_GO_SHA,
        "contract_sha256":CONTRACT_SHA, "templates_only_no_runtime_activation":True,
        "future_references":["Ohm BUILD_IDENTITY, package, raw manifest, FIXED_CONFIG, frozen inventory",
                             "Popper actual package review with its real schema/field paths",
                             "later actual publication receipt and natural184 activation; then exact caller review"],
        "not_required_for_current_source_preparation":["fullD","grant","engine","future Windows PASS"],
        "actual_INPUT_created":False,"actual_generation_created":False,"claim_created":False,
        "production_allowed":False,"old183_outcome":"FAILED_7493_CONSUMED",
        "outer_launch_zero_means_submission_only":True})
    output.mkdir()
    for name,data in files.items(): create(output/name,data)
    manifest={"schema":"worker184_prepackage_transport_components_v1","files":inventory(files),
              "file_count":len(files),"total_bytes":sum(len(v) for v in files.values()),
              "state":"AUTHOR_CANDIDATE_NOT_PUBLICATION_OR_CALLER_GO"}
    create(output/"MANIFEST.json",enc(manifest))
    return {"output":str(output),"manifest_sha256":sha(enc(manifest)),
            "file_count":len(files),"total_bytes":manifest["total_bytes"],
            "state":"WAIT_FIXED_OHM184_PACKAGE_AND_APPLICABLE_PACKAGE_REVIEW"}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(prepare(args.output)))
if __name__ == "__main__":
    main()
