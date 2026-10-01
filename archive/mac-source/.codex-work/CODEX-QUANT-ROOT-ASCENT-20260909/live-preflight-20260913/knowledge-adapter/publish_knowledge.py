"""One-shot adapter for Main; imports are inert and prepare writes locally only."""

from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent.parent
M = B.parent
HERE = B / "knowledge-adapter"
PARENT = "/opt/quant-fabric/04_reports/" + M.name
REMOTE = PARENT + "/" + B.name
PRIOR = "knowledge-closure-20260913-paired-readiness"
TARGET = "knowledge-closure-20260913-live-preflight"
FINALIZER = "research-operating-20260913/knowledge-finalization-r2/knowledge_finalize.py"
FINALIZER_SHA = "b5d5ecfae4fe31cd7fcc9c3d37fad5743ff70e0cb2be42451019721dbc3bd485"
WRITER = "offline-collaboration-20260911/existing_index_writer.py"
WRITER_SHA = "0e149fb9038ed4e0bf7f73e109e3d55cc5003ab40cb83f3e455aadc27c277ed3"
OBSERVER = "/opt/quant-fabric/10_scripts/observer_knowledge_projection.py"
OBSERVER_SHA = "7517449a9d7ff94fc2888600bb69cc519fe38a796a168953fda1797861aa2825"


def helper():
    import hashlib
    p = M / FINALIZER
    if hashlib.sha256(p.read_bytes()).hexdigest() != FINALIZER_SHA:
        raise ValueError("EXISTING_FINALIZER_CHANGED")
    spec = importlib.util.spec_from_file_location("pinned_knowledge_finalizer", p)
    k = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k)
    k.PRIOR, k.TARGET = PRIOR, TARGET
    return k


k = helper()


def transport():
    spec = importlib.util.spec_from_file_location("successor_context", B / "context.py")
    c = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(c)
    k.require(c.B == B and c.REMOTE == REMOTE, "CONTEXT_SCOPE")
    return c


def ref(name):
    raw = k.read(B / name)
    return {"path": REMOTE + "/" + name, "sha256": k.sha(raw)}


def read_json(name):
    return k.parse(k.read(B / name))


def save(name, value):
    path = HERE / name
    path.parent.mkdir(parents=True, exist_ok=True)
    k.immutable(path, k.encode(value))
    return path


def local_reference(reference):
    p = Path(reference["path"])
    k.require(p.is_relative_to(REMOTE) and ".." not in p.parts, "FROZEN_REFERENCE_SCOPE")
    raw = k.read(B / p.relative_to(REMOTE), reference["sha256"])
    k.require(type(reference.get("bytes")) is int and len(raw) == reference["bytes"], "FROZEN_REFERENCE_SIZE")
    return raw


def check_native(native, now):
    age = (now - k.stamp(native["at"])).total_seconds()
    k.require(0 <= age <= 900, "PREFLIGHT_STALE_REFRESH_BEFORE_PREPARE")
    files = native["files"]
    for path, expected in [(PARENT + "/" + WRITER, WRITER_SHA),
                           (OBSERVER, OBSERVER_SHA), (PARENT + "/" + FINALIZER, FINALIZER_SHA)]:
        k.require(files[path]["sha256"] == expected, "EXISTING_HELPER_CHANGED:" + path)
    auth = native["Google_preflight"]
    k.require(auth.get("secret_values_read") is False
              and auth.get("background_auth_verified") is False, "AUTH_PROOF_CHANGED")
    present = auth["files_present"]
    k.require(set(present) == {"google_token.json", "google_client_secret.json"}
              and all(type(v) is bool for v in present.values()), "AUTH_EXISTENCE_PROBE_REQUIRED")
    k.require(not any(present.values()), "AUTH_PROVENANCE_CHANGED_RECONCILE_FIRST")


def preflight():
    # Exists-only credential metadata; never read token or client contents.
    code = "D=" + repr(PARENT) + "\nPATHS=" + repr([
        PARENT + "/knowledge/delivery-checkpoint.json", PARENT + "/" + WRITER,
        OBSERVER, PARENT + "/" + FINALIZER]) + r'''
from pathlib import Path
import datetime,hashlib,json
files={}
for name in PATHS:
 p=Path(name)
 assert p.resolve()==p and p.is_file() and p.stat().st_size<=131072
 raw=p.read_bytes();files[name]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
home=Path('/opt/quant-fabric/09_configs/hermes')
present={n:(home/n).exists() for n in ('google_token.json','google_client_secret.json')}
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,
 'Google_preflight':{'background_auth_verified':False,'secret_values_read':False,
 'files_present':present,'status':'AUTH_FILES_PRESENT_UNVERIFIED_RECONCILE' if any(present.values()) else 'EXTERNAL_ACCOUNT_GAP_GOOGLE_OFFLINE_GRANT'}}))
'''
    result = transport().run(code, 45)
    name = "preflight-" + k.sha(k.encode(result)) + ".json"
    p = save(name, result)
    print(json.dumps({"preflight": str(p), "Hub_writes": 0, "Google_calls": 0}))


def prepare(preflight_path):
    """Main supplies finished facts and complete cloud readback, never a guessed result."""
    native_path = Path(preflight_path).absolute()
    k.require(native_path.is_relative_to(HERE), "PREFLIGHT_LOCAL_SCOPE")
    native = k.parse(k.read(native_path))
    now = datetime.now(timezone.utc)
    check_native(native, now)
    frozen = read_json("frozen-receipt.json")
    facts_raw = k.read(B / "delivery-facts.json")
    facts = k.parse(facts_raw)
    local_reference(frozen["manifest"])
    k.require(local_reference(frozen["delivery"]) == facts_raw, "FINAL_FACTS_NOT_FROZEN_BYTES")
    k.require(frozen.get("acceptance_consumed") is False
              and frozen.get("qualified_review_claimed") is False
              and frozen["registry_discovery"].get("canonical_accepted") is False,
              "ACCEPTANCE_ADVANCED_RECONCILE_FIRST")
    k.require(facts.get("task_id") == M.name and facts.get("whole_mission_complete") is False,
              "FINAL_FACTS_MISSION_OR_SCOPE")
    cloud = read_json("cloud-delivery/builder-connector-receipt.json")
    raw = k.read(B / "cloud-delivery/BUILDER_EVIDENCE.txt")
    k.require(raw == k.read(B / "cloud-delivery/builder-readback.txt"), "GOOGLE_READBACK_BYTES")
    raw.decode("utf-8")
    k.require(cloud.get("success") is True and type(cloud.get("id")) is str
              and cloud["id"] and cloud.get("url") == "https://drive.google.com/file/d/" + cloud["id"] + "/view",
              "GOOGLE_CONNECTOR_RECEIPT_REQUIRED")
    # If Main's connector includes direct pins, they must agree with the complete readback.
    k.require(all(key not in cloud or cloud[key] == value for key, value in
                  {"sha256": k.sha(raw), "bytes": len(raw), "full_utf8_readback": True}.items()),
              "GOOGLE_CONNECTOR_PIN_MISMATCH")
    source = {"mission": M.name, "source_path": REMOTE + "/OWNER_SCOPE.md",
              "source_sha256": ref("OWNER_SCOPE.md")["sha256"],
              "source_kind": "LATEST_DIRECT_OWNER_TASK_IN_EXISTING_MISSION",
              "receipt": ref("intake-receipt.json")}
    k.require(read_json("intake-receipt.json").get("mission") == M.name, "INTAKE_MISSION")
    coordination = {
        "mission": M.name, "frozen_manifest": frozen["manifest"],
        "delivery_facts_reference": ref("delivery-facts.json"), "delivery_facts": facts,
        "canonical_acceptance": False, "whole_mission_complete": False, "qualified_review_claimed": False,
        "registry_receipt": frozen["registry_discovery"], "Builder_entry": cloud["url"],
        "next_receiver": "Existing registry/notice consumer, then an actually authorized qualified Hermes native request bound to this freeze; notice/ACK is not agent receive, review, or verdict.",
        "authority_semantics": {
            "publication_creates_grant": False, "publication_authorizes_runtime_migration": False,
            "no_settlement_is_not_proof_of_remaining_allocation": True,
            "continuation_condition": "Qualified acceptance of the repaired target plus governance verification of exact grant pins, expiry and consumption. Preserve original grant/failure; no inferred retry or new allocation."},
        "knowledge_consumer": "Existing index writer/observer and existing 900-second Mac receiver",
        "report_evolution_schedules_changed": False}
    upload = {"file_id": cloud["id"], "url": cloud["url"], "sha256": k.sha(raw), "bytes": len(raw),
              "full_utf8_readback": True, "evidence_receipt": ref("cloud-delivery/builder-connector-receipt.json")}
    records = {}
    for role, name, value in [("source_record", "source-reference.json", source),
                              ("coordination", "coordination.json", coordination),
                              ("google_upload", "cloud-reference.json", upload)]:
        k.require(len(k.encode(value)) <= 60000, "ROLE_BOUND_USE_FROZEN_REFERENCES_NO_SILENT_TRUNCATION")
        save("inputs/" + name, value)
        records[role] = ref("knowledge-adapter/inputs/" + name)
    existing = HERE / "inputs/request.json"
    recorded_at = k.parse(k.read(existing))["recorded_at"] if existing.exists() else now.isoformat()
    request = {"schema": "qf_operating_knowledge_request_v1", "mission": M.name,
        "recorded_at": recorded_at,
        "index_before_sha256": native["files"][PARENT + "/knowledge/delivery-checkpoint.json"]["sha256"],
        "frozen_receipt": ref("frozen-receipt.json"), "records": records,
        "uploaded_content": ref("cloud-delivery/BUILDER_EVIDENCE.txt"),
        "google_readback_content": ref("cloud-delivery/builder-readback.txt"),
        "native_preflight": ref(str(native_path.relative_to(B))),
        "writer_sha256": WRITER_SHA, "observer_sha256": OBSERVER_SHA}
    save("inputs/request.json", request)
    return request


def stage():
    request = read_json("knowledge-adapter/inputs/request.json")
    frozen = read_json("frozen-receipt.json")
    names = ["OWNER_SCOPE.md", "intake-receipt.json", "delivery-facts.json", "frozen-receipt.json",
             "cloud-delivery/BUILDER_EVIDENCE.txt", "cloud-delivery/builder-readback.txt",
             "cloud-delivery/builder-connector-receipt.json", "knowledge-adapter/inputs/request.json"]
    references = list(request["records"].values()) + [request["native_preflight"], frozen["manifest"], frozen["delivery"]]
    for reference in references:
        p = Path(reference["path"])
        k.require(p.is_relative_to(REMOTE) and ".." not in p.parts, "STAGE_SCOPE")
        name = str(p.relative_to(REMOTE))
        k.read(B / name, reference["sha256"])
        names.append(name)
    return transport().stage_files([B / name for name in sorted(set(names))])


def remote_loader():
    return "D=" + repr(PARENT) + "\nPRIOR=" + repr(PRIOR) + "\nTARGET=" + repr(TARGET) + "\nHELPER=" + repr(FINALIZER) + "\nPIN=" + repr(FINALIZER_SHA) + r'''
from pathlib import Path
import importlib.util,hashlib,json,sys
D=Path(D);p=D/HELPER
assert hashlib.sha256(p.read_bytes()).hexdigest()==PIN,'EXISTING_FINALIZER_CHANGED'
spec=importlib.util.spec_from_file_location('existing_finalizer',p)
k=importlib.util.module_from_spec(spec);spec.loader.exec_module(k)
k.PRIOR=PRIOR;k.TARGET=TARGET
'''


def apply(mode):
    request = ref("knowledge-adapter/inputs/request.json")
    code = remote_loader() + "\nREQUEST=" + repr(request) + "\nMODE=" + repr(mode) + r'''
sys.argv=[str(p),'--root',str(D),'--request',REQUEST['path'],'--request-sha256',REQUEST['sha256']]
if MODE=='apply':
 home=Path('/opt/quant-fabric/09_configs/hermes')
 assert not any((home/n).exists() for n in ('google_token.json','google_client_secret.json')),'AUTH_PROVENANCE_CHANGED_RECONCILE_FIRST'
 sys.argv.append('--apply-index')
k.main()
'''
    result = transport().run(code, 90)
    save("inputs/" + mode + "-" + k.sha(k.encode(result)) + ".json", result)
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["preflight", "prepare", "stage", "plan", "apply"])
    parser.add_argument("--preflight", type=Path)
    args = parser.parse_args()
    if args.mode == "preflight":
        preflight()
    elif args.mode == "prepare":
        parser.error("--preflight required") if args.preflight is None else None
        print(json.dumps({"request": prepare(args.preflight), "Hub_writes": 0, "Google_calls": 0}))
    elif args.mode == "stage":
        print(json.dumps(stage()))
    else:
        print(json.dumps(apply(args.mode)))
