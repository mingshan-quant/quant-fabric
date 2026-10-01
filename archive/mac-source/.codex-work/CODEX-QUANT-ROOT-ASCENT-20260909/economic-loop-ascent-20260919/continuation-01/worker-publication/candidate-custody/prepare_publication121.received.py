"""Build a local exact-CAS120->121 publisher. Does not call its live operation."""
import ast
import copy
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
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
CANDIDATE_RECEIPT_SHA = "8de6ffab1a86a227b7f3739ae8130768ec137bb8a34f85a3890d660d1f999e7e"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def enc(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()


def require(condition, message):
    if not condition: raise ValueError(message)


def read(path):
    require(stat.S_ISREG(path.lstat().st_mode),"input_not_regular:"+str(path))
    return path.read_bytes()


def freeze(path, raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    require(not any(p.is_symlink() for p in (path,*path.parents)),"output_symlink")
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


def main():
    # This lock belongs only to this output surface; no foreign lock is removed.
    fd=os.open(HERE/".input-collection.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        info=os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and info.st_uid==os.getuid(),"input_lock_foreign")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        prepare()
    finally: os.close(fd)


def prepare():
    publisher_raw=read(OLD/"publish_worker_v117.py")
    tests_raw=read(OLD/"test_publication117.py")
    require(sha(publisher_raw)==OLD_PUBLISHER_SHA and sha(tests_raw)==OLD_TEST_SHA,"upstream_source_drift")
    candidate_receipt=read(PARITY/"release121/RECEIPT.json")
    require(sha(candidate_receipt)==CANDIDATE_RECEIPT_SHA,"candidate_receipt_drift")
    receipt=json.loads(candidate_receipt)
    require(receipt["changed_members"]==["deepseek_harness_canary.py","local_worker_client.py"],"changed_members")
    require(receipt["state"]=="LOCAL_CANDIDATE_READY_FOR_MAIN_INTEGRATION_NOT_PUBLISHED","candidate_not_frozen")
    source_paths={"base_zip":PARITY/"release120/package.zip","base_manifest":PARITY/"release120/manifest.json",
        "candidate_zip":PARITY/"release121"/(NAME+"_v121.zip"),
        "candidate_manifest":PARITY/"release121"/(NAME+"_v121_manifest.json")}
    raw={k:read(p) for k,p in source_paths.items()}
    pub=module(OLD/"publish_worker_v117.py")
    base_pins={k:receipt["base"][k] for k in ("archive","manifest","source")}
    old=pub.decode_release(raw["base_zip"],raw["base_manifest"],120,base_pins)
    candidate=pub.decode_release(raw["candidate_zip"],raw["candidate_manifest"],121,receipt["target"])
    require(set(old.members)==set(candidate.members) and len(old.members)==26,"inventory_mismatch")
    require({n for n in old.members if old.members[n]!=candidate.members[n]}==set(receipt["changed_members"]),"foreign_member_change")
    initial=json.loads(read(CONTINUATION/"initial-p0.json"))
    require(initial["files"]["/opt/quant-fabric/00_root_seed/current_root_package.json"]["sha256"]==ROOT_SHA,"root_p0_identity")
    source_inventory={p.name for p in (PARITY/"release120/tree").iterdir()}
    require(source_inventory==set(old.members),"base_foreign_inventory")
    for name,body in old.members.items(): require(read(PARITY/"release120/tree"/name)==body,"base_tree_zip_mismatch")
    # A sibling builder's final receipt commits these bytes. Detect any concurrent
    # mutation before creating a formal successor stage; never rewrite candidate.
    for key,p in source_paths.items(): require(read(p)==raw[key],"input_changed_during_collection")
    require(read(PARITY/"release121/RECEIPT.json")==candidate_receipt,"receipt_changed_during_collection")
    formal=json.loads(raw["candidate_manifest"])
    removed={k:formal.pop(k) for k in ("published","candidate_status")}
    formal["publication_artifact_provenance"]={"role":"FORMAL_IMMUTABLE_RELEASE_SPECIFICATION",
        "candidate_manifest_sha256":sha(raw["candidate_manifest"]),"candidate_receipt_sha256":sha(candidate_receipt),
        "package_bytes_unchanged":True,"publication_and_activation_state_is_external":True}
    formal_raw=enc(formal)+b"\n"
    target_pins={"archive":sha(candidate.archive),"manifest":sha(formal_raw),"source":formal["source_hash"]}
    pub.decode_release(candidate.archive,formal_raw,121,target_pins)
    cas={"schema_version":"worker_publication_stage_receipt_v1","target_version":"1.1.23.121",
        "source_sha256":target_pins["source"],"package_sha256":target_pins["archive"],
        "manifest_sha256":target_pins["manifest"],"manifest_identity_sha256":sha(enc(formal)),
        "package_members":26,"base_pins":base_pins,"root_pointer_sha256":ROOT_SHA,
        "changed_members":receipt["changed_members"],"removed_local_only_fields":removed,
        "candidate_manifest_sha256":sha(raw["candidate_manifest"]),"candidate_receipt_sha256":sha(candidate_receipt),
        "publication_performed":False,"activation_performed":False,"formal_acceptance":False}
    cas_raw=enc(cas)+b"\n"
    for directory,release,ver,manifest_raw in (("base-v120",old,120,old.manifest),("stage-v121",candidate,121,formal_raw)):
        for name,body in release.members.items(): freeze(HERE/directory/name,body)
        freeze(HERE/directory/(NAME+f"_v{ver}.zip"),release.archive)
        freeze(HERE/directory/(NAME+f"_v{ver}_manifest.json"),manifest_raw)
    freeze(HERE/"stage-v121/CAS_RECEIPT.json",cas_raw)
    freeze(HERE/"candidate-custody/manifest.received.json",raw["candidate_manifest"])
    freeze(HERE/"candidate-custody/RECEIPT.received.json",candidate_receipt)
    freeze(HERE/"upstream/publish_worker_v117.py",publisher_raw)
    freeze(HERE/"upstream/test_publication117.py",tests_raw)
    gate_path=MISSION/"live-preflight-20260913/preimage/10_scripts/worker_dispatch_gate.py"
    freeze(HERE/"test-fixture/worker_dispatch_gate.py",read(gate_path))
    text=publisher_raw.decode().replace("116","120").replace("117","121")
    require(text.count("{CLIENT, 'qf_paired_worker.py'}")==1,"publisher_member_guard_drift")
    text=text.replace("{CLIENT, 'qf_paired_worker.py'}","{CLIENT, 'deepseek_harness_canary.py'}")
    tree=Pins({120:base_pins,121:target_pins},sha(cas_raw)).visit(ast.parse(text))
    ast.fix_missing_locations(tree)
    text=ast.unparse(tree)+"\n"
    # CLI always binds to the actual Root. operate remains fixture-testable.
    text=text.replace("parser.add_argument('--expected-root-sha256')",
        "parser.add_argument('--expected-root-sha256', default="+repr(ROOT_SHA)+")")
    text=text.replace("args = parser.parse_args()","args = parser.parse_args()\n    require(args.expected_root_sha256 == "+repr(ROOT_SHA)+", 'root_scope_pin_mismatch')")
    freeze(HERE/"publish_worker_v121.py",text.encode())
    tests=tests_raw.decode().replace("116","120").replace("117","121")
    tests=tests.replace("STAGE = HERE / 'worker-v121'","STAGE = HERE / 'stage-v121'")
    tests=tests.replace("BASE = HERE.parent.parent / 'paired-readiness-20260913/publication120/worker-v120'","BASE = HERE / 'base-v120'")
    tests=tests.replace("HERE.parent / 'preimage/10_scripts/worker_dispatch_gate.py'","HERE / 'test-fixture/worker_dispatch_gate.py'")
    require("BASE = HERE / 'base-v120'" in tests,"test_base_path_not_replaced")
    freeze(HERE/"test_publication121.py",tests.encode())
    preview={"schema_version":"worker_self_update_publication_preview_v1","state":"PREVIEW_ONLY_NOT_DISPATCHED",
        "root_pointer_sha256":ROOT_SHA,"from":base_pins,"to":target_pins,
        "to_manifest_identity_sha256":sha(enc(formal)),
        "formal_task_owner":"existing cloud-hub-api.ensure_worker_upgrade_task; no parallel task writer",
        "existing_api_source_reference":{"path":str(MISSION/"live-preflight-20260913/hub/candidate/06_services/cloud-hub-api/main.py"),
            "sha256":sha(read(MISSION/"live-preflight-20260913/hub/candidate/06_services/cloud-hub-api/main.py")),
            "fresh_live_identity":"NOT_QUERIED_BY_OFFLINE_HELPER; main verifies before publication"},
        "task_template":{"task_type":"worker_self_update","target_node":"local-01","mode":"light",
            "dispatch_policy":"maintenance_first","params":{"manifest_url":formal["manifest_url"],
                "download_url":formal["download_url"],"target_worker_version":"1.1.23.121",
                "package_hash":target_pins["archive"],"source_hash":target_pins["source"],
                "manifest_identity_hash":sha(enc(formal)),"required_capabilities":["worker_self_update"],"enforce_capabilities":True}},
        "task_id_policy":"existing API selects/reuses task id under target identity; preview never allocates it",
        "worker_transition":["120 authenticated maintenance claim","verify task-pinned manifest/package/source",
            "stage V1.1.23.121 + pending_worker_release.json","result/evidence ACK","existing SYSTEM WorkerHost activates pointer",
            "121 generation/identity heartbeat and governance proof","resume compatible research"],
        "manual_pointer_write":False,"bootstrap_override":False,"node_calls":0,
        "rollback_scope":"Hub desired package only before activation; activated Worker rollback requires separate native confirmed maintenance"}
    freeze(HERE/"self-update-preview.json",enc(preview)+b"\n")
    result={"status":"LOCAL_ADAPTER_READY_NOT_PUBLISHED","root_pointer_sha256":ROOT_SHA,
        "candidate_receipt_sha256":sha(candidate_receipt),"candidate_manifest_sha256":sha(raw["candidate_manifest"]),
        "formal_manifest_sha256":target_pins["manifest"],"formal_manifest_identity_sha256":sha(enc(formal)),
        "package_sha256":target_pins["archive"],"source_sha256":target_pins["source"],
        "stage_receipt_sha256":sha(cas_raw),"publisher_sha256":sha(text.encode()),
        "tests_sha256":sha(tests.encode()),"changed_members":receipt["changed_members"],
        "production_calls":0,"tasks_created":0,"candidate_unchanged":True}
    freeze(HERE/"preparation-receipt.json",enc(result)+b"\n")
    print(json.dumps(result,indent=2))


if __name__=="__main__":main()
