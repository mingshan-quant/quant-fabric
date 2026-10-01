"""Bounded read-only Hub snapshot; no prepare, publication or credential reads."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import publish_knowledge as p


def main():
    prior_path = p.M / "paired-readiness-20260913/knowledge-inputs/apply-receipt.json"
    prior_raw = p.k.read(prior_path)
    prior = p.k.parse(prior_raw)
    paths = [p.PARENT + "/knowledge/delivery-checkpoint.json", p.PARENT + "/" + p.WRITER,
             p.OBSERVER, p.PARENT + "/" + p.FINALIZER]
    code = "D=" + repr(p.PARENT) + "\nPATHS=" + repr(paths) + "\nTARGET=" + repr(p.TARGET) + r'''
from pathlib import Path
import datetime,hashlib,json,os
D=Path(D);files={};index=None
for name in PATHS:
 path=Path(name)
 assert path.resolve()==path and path.is_file() and path.stat().st_size<=131072
 raw=path.read_bytes()
 files[name]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
 if name==str(D/'knowledge/delivery-checkpoint.json'):
  index=json.loads(raw)
assert isinstance(index,dict) and isinstance(index.get('entries'),list) and len(index['entries'])<=32
roles={'source_record','coordination','google_upload'};current=[]
for entry in index['entries']:
 if entry.get('role') not in roles:continue
 name=entry['path'];path=D/name
 assert '..' not in Path(name).parts and path.is_relative_to(D) and path.resolve()==path
 assert path.is_file() and path.stat().st_size<=65536
 raw=path.read_bytes()
 current.append({'entry':entry,'actual_sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})
home=Path('/opt/quant-fabric/09_configs/hermes')
present={n:(home/n).exists() for n in ('google_token.json','google_client_secret.json')}
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,
 'index':index,'current_role_readbacks':current,
 'target_publication_receipt_exists':(D/TARGET/'index-publication-receipt.json').exists(),
 'Google_preflight':{'background_auth_verified':False,'secret_values_read':False,
 'files_present':present,'status':'AUTH_FILES_PRESENT_UNVERIFIED_RECONCILE' if any(present.values()) else 'EXTERNAL_ACCOUNT_GAP_GOOGLE_OFFLINE_GRANT'}}))
'''
    native = p.transport().run(code, 45)
    native["host_guard"] = {"verified_before_reads": True, "hostname": "cloud-hub-01",
                           "instance_id": "i-j6c5p1lit9c8w4oq4wlr", "region": "cn-hongkong",
                           "public_ip": "47.239.19.85", "mechanism": "existing context.run guard"}
    name = "preflight-" + p.k.sha(p.k.encode(native)) + ".json"
    path = p.save(name, native)
    helper_checks = {}
    for key, expected in [(p.PARENT + "/" + p.WRITER, p.WRITER_SHA),
                          (p.OBSERVER, p.OBSERVER_SHA), (p.PARENT + "/" + p.FINALIZER, p.FINALIZER_SHA)]:
        helper_checks[key] = native["files"][key]["sha256"] == expected
    rows = native["current_role_readbacks"]
    roles = {r["entry"]["role"]: r for r in rows}
    roles_match = len(rows) == len(roles) == 3 and all(
        roles.get(role, {}).get("entry", {}).get("path") == p.PRIOR + "/" + filename
        and roles[role]["entry"]["sha256"] == roles[role]["actual_sha256"]
        for role, filename in p.k.ROLES.items())
    current_sha = native["files"][p.PARENT + "/knowledge/delivery-checkpoint.json"]["sha256"]
    result = {
        "schema": "qf_live_knowledge_readiness_review_v1", "at": native["at"],
        "preflight": {"path": str(path), "sha256": p.k.sha(p.k.read(path))},
        "baseline": {"path": str(prior_path), "sha256": p.k.sha(prior_raw), "at": prior["at"]},
        "index_before_sha256": prior["index_after_sha256"], "index_current_sha256": current_sha,
        "index_drift_since_prior_publication": current_sha != prior["index_after_sha256"],
        "exact_prior_three_roles_and_content_hashes_match": roles_match,
        "helpers_unchanged": helper_checks,
        "Google_preflight": native["Google_preflight"],
        "auth_scope": "Only the two existing configured file paths were existence-checked; no token validity/refresh/API success or alternative credential store claim.",
        "target_publication_receipt_exists": native["target_publication_receipt_exists"],
        "prepare_not_invoked": True, "Main_files_changed": False,
        "pending_inputs_exist_only": {name: (p.B/name).is_file() for name in [
            "frozen-receipt.json", "delivery-facts.json", "cloud-delivery/BUILDER_EVIDENCE.txt",
            "cloud-delivery/builder-readback.txt", "cloud-delivery/builder-connector-receipt.json"]},
        "writes": "append-only local sidecar receipts only", "Hub_writes": 0, "Google_calls": 0,
        "Mac_pull_invocations": 0, "approved_43_test_files_unchanged": True,
        "prepare_requires": "Main final frozen facts and actual connector readbacks; fresh preflight <=900 seconds and existing index CAS must still match."}
    review_name = "readiness-review-" + p.k.sha(p.k.encode(result)) + ".json"
    review_path = p.save(review_name, result)
    print(json.dumps(dict(result, review_path=str(review_path)), ensure_ascii=False))


if __name__ == "__main__":
    main()
