"""Prepare a local pinned CAS120->explicit successor. Never publish or dispatch."""
import argparse
import ast
from contextlib import contextmanager
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CONTINUATION = HERE.parent
MISSION = HERE.parents[2]
PARITY = CONTINUATION / "worker-proposal-parity"
OLD = MISSION / "live-preflight-20260913/publication117"
NAME = "local-worker-client_windows_v1"
ROOT_SHA = "ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d"
OLD_PUBLISHER_SHA = "58d314f0b0c603e8fc9fecdf8d6abacdaf38fa72fb1aba5b8a7518b752bf6654"
OLD_TEST_SHA = "5de0a926c4d0e56a93c1c4e552d747d4f903e194c0bb527149db1c3ca63b1f83"
BASE_PINS = {
    "archive": "925f5554a916baef48d45529a187b44de1633a2b120c73c97815526e4886f90b",
    "manifest": "1893aef9222c1f379e1a64c2097ec49f3dc1ad340ab2e01f19baf153399a51ae",
    "source": "bf07a55d57a5dd0856492228ebf7534f2ff427a5c6cceefc3cde004633e2a448",
}
HELD_TARGETS = {121}
VETTED_ADDITIONS = {
    122: frozenset({"qf_research_profile_guard.mjs", "qf_research_profile_pins.json"}),
}
CHANGED_MEMBERS = frozenset({"deepseek_harness_canary.py", "local_worker_client.py"})
RECEIPT_122_SHA = "7dec236554fda6220d902c98ab2e549830e45484705a0e961727f86a882b7662"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def enc(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()


def require(condition, message):
    if not condition: raise ValueError(message)


def read(path):
    require(not any(p.is_symlink() for p in (path,*path.parents)),"input_symlink:"+str(path))
    require(stat.S_ISREG(path.lstat().st_mode),"input_not_regular:"+str(path))
    return path.read_bytes()


def freeze(path, raw):
    require(not any(p.is_symlink() for p in (path,*path.parents)),"output_symlink")
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        require(read(path)==raw,"immutable_output_conflict:"+str(path))
        return
    fd,temp=tempfile.mkstemp(prefix=".preparing-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        try: os.link(temp,path)
        except FileExistsError: require(read(path)==raw,"output_race_conflict")
        fd=os.open(path.parent,os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
    finally: os.unlink(temp)


def module(path):
    spec=importlib.util.spec_from_file_location("retained_publication_decoder",path)
    m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
    return m


class Pins(ast.NodeTransformer):
    def __init__(self,pins,receipt): self.pins=pins;self.receipt=receipt
    def visit_Assign(self,node):
        if len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            name=node.targets[0].id
            if name in {"PINS","RECEIPT_SHA"}:
                node.value=ast.parse(repr(self.pins if name=="PINS" else self.receipt),mode="eval").body
        return self.generic_visit(node)


@contextmanager
def input_collection_lock():
    # This lock belongs only to this output surface; no foreign lock is removed.
    fd=os.open(HERE/".input-collection.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        info=os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and info.st_uid==os.getuid(),"input_lock_foreign")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally: os.close(fd)


def prepare(target_version, candidate_dir, candidate_receipt_sha256):
    """Return a local preparation receipt; output is targets/v<target_version>."""
    require(type(target_version) is int and 120 < target_version < 10000,"invalid_target_version")
    require(target_version not in HELD_TARGETS,"target_on_hold")
    require(re.fullmatch(r"[a-f0-9]{64}",candidate_receipt_sha256 or ""),"receipt_pin_required")
    candidate_dir=Path(os.path.abspath(candidate_dir))
    # Only collect the explicit sibling release, never choose the newest file.
    expected=PARITY/("revision122/release122" if target_version==122 else f"release{target_version}")
    require(candidate_dir==expected,"candidate_scope_mismatch")
    if target_version==122:
        require(candidate_receipt_sha256==RECEIPT_122_SHA,"unreviewed122_receipt")
    with input_collection_lock():
        return _prepare(target_version,candidate_dir,candidate_receipt_sha256)


def _prepare(target_version,candidate_dir,candidate_receipt_sha256):
    out=HERE/"targets"/f"v{target_version}"
    version=f"1.1.23.{target_version}"
    allowed_added=VETTED_ADDITIONS.get(target_version,frozenset())
    publisher_raw=read(OLD/"publish_worker_v117.py")
    tests_raw=read(OLD/"test_publication117.py")
    require(sha(publisher_raw)==OLD_PUBLISHER_SHA and sha(tests_raw)==OLD_TEST_SHA,"upstream_source_drift")
    candidate_receipt=read(candidate_dir/"RECEIPT.json")
    require(sha(candidate_receipt)==candidate_receipt_sha256,"candidate_receipt_drift")
    receipt=json.loads(candidate_receipt)
    require(receipt["changed_members"]==sorted(CHANGED_MEMBERS),"changed_members")
    require(receipt["added_members"]==sorted(allowed_added),"added_members_not_vetted")
    if target_version==122:
        require(receipt["status"]=="LOCAL_CANDIDATE_READY_FOR_MAIN_CAS120_TO_122","candidate_not_frozen")
        require(receipt["published"] is False and receipt["dispatched"] is False,"candidate_already_active")
        require(receipt["unchanged_members"]==24,"unchanged_member_count")
    else:
        require(receipt["state"]=="LOCAL_CANDIDATE_READY_FOR_MAIN_INTEGRATION_NOT_PUBLISHED","candidate_not_frozen")
        require(receipt["target_version"]==version,"receipt_target_mismatch")
        require(receipt["package_published"] is False and receipt["worker_updated"] is False,"candidate_already_active")
    require(receipt["base"].get("version")=="1.1.23.120","receipt_base_version_mismatch")
    require({k:receipt["base"].get(k) for k in BASE_PINS}==BASE_PINS,"receipt_base_pins_mismatch")
    source_paths={"base_zip":PARITY/"release120/package.zip","base_manifest":PARITY/"release120/manifest.json",
        "candidate_zip":candidate_dir/(NAME+f"_v{target_version}.zip"),
        "candidate_manifest":candidate_dir/(NAME+f"_v{target_version}_manifest.json")}
    raw={k:read(p) for k,p in source_paths.items()}
    pub=module(OLD/"publish_worker_v117.py")
    base_pins=dict(BASE_PINS)
    old=pub.decode_release(raw["base_zip"],raw["base_manifest"],120,base_pins)
    candidate=pub.decode_release(raw["candidate_zip"],raw["candidate_manifest"],target_version,receipt["target"])
    require(sha(enc(json.loads(candidate.manifest)))==receipt["manifest_identity_sha256"],"candidate_manifest_identity")
    require(len(old.members)==26 and set(candidate.members)==set(old.members)|allowed_added,"inventory_mismatch")
    require({n for n in old.members if old.members[n]!=candidate.members[n]}==set(receipt["changed_members"]),"foreign_member_change")
    if target_version==122:
        require(receipt["member_hashes"]=={n:sha(candidate.members[n]) for n in CHANGED_MEMBERS|allowed_added},"122_member_receipt_mismatch")
    initial=json.loads(read(CONTINUATION/"initial-p0.json"))
    require(initial["files"]["/opt/quant-fabric/00_root_seed/current_root_package.json"]["sha256"]==ROOT_SHA,"root_p0_identity")
    # The frozen ZIP is authoritative. Sibling extracted trees may acquire test
    # bytecode; never import or stage anything from those mutable extractions.
    # A sibling builder's final receipt commits these bytes. Detect any concurrent
    # mutation before creating a formal successor stage; never rewrite candidate.
    for key,p in source_paths.items(): require(read(p)==raw[key],"input_changed_during_collection")
    require(read(candidate_dir/"RECEIPT.json")==candidate_receipt,"receipt_changed_during_collection")
    formal=json.loads(raw["candidate_manifest"])
    removed={k:formal.pop(k) for k in ("published","candidate_status")}
    require(removed["published"] is False and str(removed["candidate_status"]).startswith("LOCAL"),"candidate_local_state_mismatch")
    formal["publication_artifact_provenance"]={"role":"FORMAL_IMMUTABLE_RELEASE_SPECIFICATION",
        "candidate_manifest_sha256":sha(raw["candidate_manifest"]),"candidate_receipt_sha256":sha(candidate_receipt),
        "package_bytes_unchanged":True,"publication_and_activation_state_is_external":True}
    formal_raw=enc(formal)+b"\n"
    target_pins={"archive":sha(candidate.archive),"manifest":sha(formal_raw),"source":formal["source_hash"]}
    pub.decode_release(candidate.archive,formal_raw,target_version,target_pins)
    cas={"schema_version":"worker_publication_stage_receipt_v1","target_version":version,
        "source_sha256":target_pins["source"],"package_sha256":target_pins["archive"],
        "manifest_sha256":target_pins["manifest"],"manifest_identity_sha256":sha(enc(formal)),
        "package_members":len(candidate.members),"base_members":26,
        "source_inventory_policy":"EXACT_HASH_PINNED_ZIP_MEMBERS_ONLY_NO_EXTRACTED_TREE_IMPORT",
        "added_members":sorted(allowed_added),"base_pins":base_pins,"root_pointer_sha256":ROOT_SHA,
        "changed_members":receipt["changed_members"],"removed_local_only_fields":removed,
        "candidate_manifest_sha256":sha(raw["candidate_manifest"]),"candidate_receipt_sha256":sha(candidate_receipt),
        "publication_performed":False,"activation_performed":False,"formal_acceptance":False}
    cas_raw=enc(cas)+b"\n"
    for directory,release,ver,manifest_raw in (("base-v120",old,120,old.manifest),(f"stage-v{target_version}",candidate,target_version,formal_raw)):
        for name,body in release.members.items(): freeze(out/directory/name,body)
        freeze(out/directory/(NAME+f"_v{ver}.zip"),release.archive)
        freeze(out/directory/(NAME+f"_v{ver}_manifest.json"),manifest_raw)
    freeze(out/f"stage-v{target_version}"/"CAS_RECEIPT.json",cas_raw)
    freeze(out/"candidate-custody/manifest.received.json",raw["candidate_manifest"])
    freeze(out/"candidate-custody/RECEIPT.received.json",candidate_receipt)
    freeze(out/"upstream/publish_worker_v117.py",publisher_raw)
    freeze(out/"upstream/test_publication117.py",tests_raw)
    gate_path=MISSION/"live-preflight-20260913/preimage/10_scripts/worker_dispatch_gate.py"
    freeze(out/"test-fixture/worker_dispatch_gate.py",read(gate_path))
    text=publisher_raw.decode().replace("116","120").replace("117",str(target_version))
    old_guard="set(current.members) == set(new.members) and {n for n in current.members if current.members[n] != new.members[n]} == {CLIENT, 'qf_paired_worker.py'}"
    require(text.count(old_guard)==1,"publisher_member_guard_drift")
    new_guard=("set(new.members) == set(current.members) | set("+repr(sorted(allowed_added))+")"+
        " and {n for n in current.members if current.members[n] != new.members[n]} == {CLIENT, 'deepseek_harness_canary.py'}")
    text=text.replace(old_guard,new_guard)
    old_count="len(release.members) == receipt['package_members'] == 26"
    require(text.count(old_count)==1,"publisher_member_count_drift")
    text=text.replace(old_count,f"len(release.members) == receipt['package_members'] == {len(candidate.members)}")
    tree=Pins({120:base_pins,target_version:target_pins},sha(cas_raw)).visit(ast.parse(text))
    ast.fix_missing_locations(tree)
    text=ast.unparse(tree)+"\n"
    # CLI always binds to the actual Root. operate remains fixture-testable.
    text=text.replace("parser.add_argument('--expected-root-sha256')",
        "parser.add_argument('--expected-root-sha256', default="+repr(ROOT_SHA)+")")
    text=text.replace("args = parser.parse_args()","args = parser.parse_args()\n    require(args.expected_root_sha256 == "+repr(ROOT_SHA)+", 'root_scope_pin_mismatch')")
    freeze(out/f"publish_worker_v{target_version}.py",text.encode())
    tests=tests_raw.decode().replace("116","120").replace("117",str(target_version))
    tests=tests.replace(f"STAGE = HERE / 'worker-v{target_version}'",f"STAGE = HERE / 'stage-v{target_version}'")
    tests=tests.replace("BASE = HERE.parent.parent / 'paired-readiness-20260913/publication120/worker-v120'","BASE = HERE / 'base-v120'")
    tests=tests.replace("HERE.parent / 'preimage/10_scripts/worker_dispatch_gate.py'","HERE / 'test-fixture/worker_dispatch_gate.py'")
    require("BASE = HERE / 'base-v120'" in tests,"test_base_path_not_replaced")
    require(tests.count("self.assertEqual(result['members'], 26)")==1,"test_member_count_drift")
    tests=tests.replace("self.assertEqual(result['members'], 26)",f"self.assertEqual(result['members'], {len(candidate.members)})")
    if allowed_added:
        tests+="\n"+read(HERE/"publication_addition_tests.txt").decode()
    freeze(out/f"test_publication{target_version}.py",tests.encode())
    preview={"schema_version":"worker_self_update_publication_preview_v1","state":"PREVIEW_ONLY_NOT_DISPATCHED",
        "root_pointer_sha256":ROOT_SHA,"from":base_pins,"to":target_pins,
        "to_manifest_identity_sha256":sha(enc(formal)),
        "formal_task_owner":"existing cloud-hub-api.ensure_worker_upgrade_task; no parallel task writer",
        "existing_api_source_reference":{"path":str(MISSION/"live-preflight-20260913/hub/candidate/06_services/cloud-hub-api/main.py"),
            "sha256":sha(read(MISSION/"live-preflight-20260913/hub/candidate/06_services/cloud-hub-api/main.py")),
            "fresh_live_identity":"NOT_QUERIED_BY_OFFLINE_HELPER; main verifies before publication"},
        "task_template":{"task_type":"worker_self_update","target_node":"local-01","mode":"light",
            "dispatch_policy":"maintenance_first","params":{"manifest_url":formal["manifest_url"],
                "download_url":formal["download_url"],"target_worker_version":version,
                "package_hash":target_pins["archive"],"source_hash":target_pins["source"],
                "manifest_identity_hash":sha(enc(formal)),"required_capabilities":["worker_self_update"],"enforce_capabilities":True}},
        "task_id_policy":"existing API selects/reuses task id under target identity; preview never allocates it",
        "worker_transition":["120 authenticated maintenance claim","verify task-pinned manifest/package/source",
            f"stage V{version} + pending_worker_release.json","result/evidence ACK","existing SYSTEM WorkerHost activates pointer",
            f"{target_version} generation/identity heartbeat and governance proof","resume compatible research"],
        "manual_pointer_write":False,"bootstrap_override":False,"node_calls":0,
        "rollback_scope":"Hub desired package only before activation; activated Worker rollback requires separate native confirmed maintenance"}
    freeze(out/"self-update-preview.json",enc(preview)+b"\n")
    result={"status":"LOCAL_ADAPTER_READY_NOT_PUBLISHED","root_pointer_sha256":ROOT_SHA,
        "candidate_receipt_sha256":sha(candidate_receipt),"candidate_manifest_sha256":sha(raw["candidate_manifest"]),
        "formal_manifest_sha256":target_pins["manifest"],"formal_manifest_identity_sha256":sha(enc(formal)),
        "package_sha256":target_pins["archive"],"source_sha256":target_pins["source"],
        "stage_receipt_sha256":sha(cas_raw),"publisher_sha256":sha(text.encode()),
        "tests_sha256":sha(tests.encode()),"changed_members":receipt["changed_members"],
        "added_members":sorted(allowed_added),"package_members":len(candidate.members),
        "target_version":version,"output_directory":str(out),
        "production_calls":0,"tasks_created":0,"candidate_unchanged":True}
    # Terminal receipt is installed last, after every output is durable.
    freeze(out/"preparation-receipt.json",enc(result)+b"\n")
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-version",type=int,required=True)
    parser.add_argument("--candidate-dir",type=Path,required=True)
    parser.add_argument("--candidate-receipt-sha256",required=True)
    args=parser.parse_args()
    print(json.dumps(prepare(args.target_version,args.candidate_dir,args.candidate_receipt_sha256),indent=2))


if __name__=="__main__":main()
