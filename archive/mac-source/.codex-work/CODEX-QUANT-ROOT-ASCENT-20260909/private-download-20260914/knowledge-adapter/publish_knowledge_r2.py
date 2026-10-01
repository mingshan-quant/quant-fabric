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
PRIOR = "knowledge-closure-20260913-live-preflight"
TARGET = "knowledge-closure-20260914-private-download"
FINALIZER = "research-operating-20260913/knowledge-finalization-r2/knowledge_finalize.py"
FINALIZER_SHA = "b5d5ecfae4fe31cd7fcc9c3d37fad5743ff70e0cb2be42451019721dbc3bd485"
WRITER = "offline-collaboration-20260911/existing_index_writer.py"
WRITER_SHA = "0e149fb9038ed4e0bf7f73e109e3d55cc5003ab40cb83f3e455aadc27c277ed3"
OBSERVER = "/opt/quant-fabric/10_scripts/observer_knowledge_projection.py"
OBSERVER_SHA = "6cd0f4f3569ec57ca30236d8da2dfa1eb3b5becbcbb9cb999682d4aa80dee5d1"
PRIOR_DELIVERIES = {"QF-20260913-PAIRED-LIVE-PREFLIGHT-CLOSURE-R1": "ACCEPTED",
                    "QF-20260913-LIVE-PREFLIGHT-KNOWLEDGE-APPENDIX": "ACCEPTED_WITH_NOTES"}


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
    rows = native["prior_acceptance"]["receipts"]
    k.require(len(rows) == len(PRIOR_DELIVERIES)
              and {r['delivery_id'] for r in rows} == set(PRIOR_DELIVERIES), "PRIOR_ACCEPTANCE_SCOPE")
    for row in rows:
        k.require(row['registry_decision'] == PRIOR_DELIVERIES[row['delivery_id']]
                  and row['canonical_accepted'] is True and row['registry_hash_match'] is True
                  and bool(row['event_id']) and bool(row['consumed_at']), "PRIOR_ACCEPTANCE_CHANGED")
    k.require(native['index_roles'] == {role: PRIOR + '/' + name for role, name in k.ROLES.items()},
              "PRIOR_ROLE_CHANGED_REFRESH_OR_DEDUP")
    auth = native["Google_preflight"]
    k.require(auth.get("secret_values_read") is False
              and auth.get("background_auth_verified") is False, "AUTH_PROOF_CHANGED")
    present = auth["files_present"]
    k.require(set(present) == {"google_token.json", "google_client_secret.json"}
              and all(type(v) is bool for v in present.values()), "AUTH_EXISTENCE_PROBE_REQUIRED")
    k.require(not any(present.values()), "AUTH_PROVENANCE_CHANGED_RECONCILE_FIRST")


def preflight():
    # Exists-only credential metadata; never read token or client contents.
    code = "D=" + repr(PARENT) + "\nIDS=" + repr(PRIOR_DELIVERIES) + "\nPATHS=" + repr([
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
index=json.loads(Path(PATHS[0]).read_bytes())
roles={r['role']:r['path'] for r in index['entries'] if r['role'] in ('source_record','coordination','google_upload')}
rp=Path('/opt/quant-fabric/14_ledgers/canonical_delivery_registry_state.json')
assert rp.resolve()==rp and rp.is_file() and rp.stat().st_size<=8*1024*1024
rr=rp.read_bytes();registry=json.loads(rr);receipts=[]
for row in registry['deliveries']:
 if row.get('delivery_id') not in IDS:continue
 p=Path(row['acceptance_evidence_path'])
 assert p.is_relative_to('/opt/quant-fabric/15_hub_acceptance') and p.resolve()==p and p.is_file() and p.stat().st_size<=250000
 raw=p.read_bytes();digest=hashlib.sha256(raw).hexdigest();a=json.loads(raw)
 assert digest==row['acceptance_evidence_sha256'] and a['delivery_id']==row['delivery_id']
 assert a['decision']==row['canonical_decision']
 receipts.append({'delivery_id':row['delivery_id'],'path':str(p),'sha256':digest,
   'registry_decision':row['canonical_decision'],'canonical_accepted':row['canonical_accepted'],
   'registry_hash_match':True,'event_id':row['event_id'],'reviewed_at':row['reviewed_at'],
   'consumed_at':row['recorded_at'],'scope_notes':a.get('notes','')})
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,
 'index_roles':roles,'prior_acceptance':{'registry_sha256':hashlib.sha256(rr).hexdigest(),
 'receipts':receipts,'signature_reverification':'NOT_PERFORMED_NO_KEY_ACCESS'},
 'Google_preflight':{'background_auth_verified':False,'secret_values_read':False,
 'files_present':present,'status':'AUTH_FILES_PRESENT_UNVERIFIED_RECONCILE' if any(present.values()) else 'EXTERNAL_ACCOUNT_GAP_GOOGLE_OFFLINE_GRANT'}}))
'''
    result = transport().run(code, 45)
    name = "preflight-" + k.sha(k.encode(result)) + ".json"
    p = save(name, result)
    check_native(result, datetime.now(timezone.utc))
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
    intake = read_json("intake-receipt.json")
    k.require(intake.get('mission') == M.name and intake.get('operating_spec') == 'SOP-2.13'
              and intake.get('source_sha256') == ref('OWNER_CONTINUATION.txt')['sha256'], "INTAKE_SOURCE_BINDING")
    source = {"mission": M.name, "source_path": REMOTE + "/OWNER_CONTINUATION.txt",
              "source_sha256": ref("OWNER_CONTINUATION.txt")["sha256"],
              "source_kind": "LATEST_DIRECT_OWNER_TASK_IN_EXISTING_MISSION",
              "receipt": ref("intake-receipt.json")}
    k.require(read_json("intake-receipt.json").get("mission") == M.name, "INTAKE_MISSION")
    coordination = {
        "schema": "qf_knowledge_coordination_references_v2", "role": "coordination",
        "mission": M.name, "frozen_manifest": frozen["manifest"],
        "delivery_facts_reference": {key: frozen['delivery'][key] for key in ('path', 'sha256', 'bytes')},
        "delivery_facts_embedding": "NONE_FULL_FROZEN_REFERENCE_NOT_TRUNCATED",
        "canonical_acceptance": False, "whole_mission_complete": False, "qualified_review_claimed": False,
        "registry_receipt": frozen["registry_discovery"], "Builder_entry": cloud["url"],
        "acceptance_scope": "Pending fields apply ONLY to this private-download freeze, not the accepted prior delivery or appendix.",
        "prior_accepted_scopes": native['prior_acceptance'],
        "next_receiver": "Existing registry/notice consumer and qualified Hermes independent acceptance of this private-download freeze; after acceptance Hermes may issue one exact-scope successor allocation and lawful REOPEN under SOP-2.13. Notice/ACK alone is not agent receipt, verdict or economic execution.",
        "authority_semantics": {
            "publication_creates_grant": False, "publication_authorizes_runtime_migration": False,
            "no_settlement_is_not_proof_of_remaining_allocation": True,
            "owner_continuation": ref('OWNER_CONTINUATION.txt'),
            "old_117_allocation": "SPENT_PRESERVE_FAILURE_NO_REUSE",
            "new_owner_budget_required_for_exact_successor": False,
            "successor_limits": {"frozen_events": 73, "max_task_seconds": 1800, "concurrency": 1,
                                  "automatic_retries": 0, "model_calls": 0, "external_paid": 0, "real_funds": False},
            "continuation_condition": "SOP-2.13 authorizes qualified Hermes AFTER independent acceptance and fresh scope/identity checks to issue ONE new allocation plus lawful REOPEN for the same research identity, frozen 73 events, cost/time specification and W117 or lawful technical successor. Publication does not issue it; old117 spent allocation stays closed. Changed research identity, real funds, paid spend, credential or Root authority remain excluded."},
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
    names = ["OWNER_CONTINUATION.txt", "intake-receipt.json", "delivery-facts.json", "frozen-receipt.json",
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
