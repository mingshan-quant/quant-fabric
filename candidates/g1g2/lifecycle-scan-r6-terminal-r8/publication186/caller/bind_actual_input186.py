"""Offline late binding only; no nonce, claim, dispatch or review generation."""
import argparse
import json
import os
from pathlib import Path
import types

HERE=Path(__file__).resolve().parent
PUBLICATION_SUBSET_SHA = 'ccc5f63d8ef433f153703276a3172a15dc95abbdcc631b49b651cb19d89a9902'
def load(path):
    m=types.ModuleType("offline_"+path.stem);m.__file__=str(path)
    exec(compile(path.read_bytes(),str(path),"exec"),m.__dict__)
    return m
caller=load(HERE/"preflight186_once.py")
pub=caller.pub
ENC=lambda v:(json.dumps(v,ensure_ascii=False,sort_keys=True,indent=2)+"\n").encode()
EXTRA=("preflight186_once.py","run_bounded186.py","collect_preflight186.py","api28_binding.py","consumer_owner_scope.json",
       "reuse/d_once.py","reuse/original_profile_once.py","reuse/collect_metadata180.py","reuse/collect_maintenance010_r2.py")
def create(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("xb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
def ref(value):
    pub.need(type(value) is dict and set(value)=={"path","sha256"},"exact_local_reference")
    return pub.pinned(Path(value["path"]),value["sha256"])
def bind(request,output):
    pub.need(type(request) is dict and set(request)=={"task_id","source","activation","publication_review","publication_receipt"},
             "exact_late_binding_request_no_claim_or_lease")
    output=Path(output).absolute()
    pub.need(output.resolve().is_relative_to(HERE) and output!=HERE and ".." not in output.parts,
             "local_new_output_only")
    cur=output
    while cur!=HERE.parent:
        pub.need(not cur.is_symlink(),"output_alias");cur=cur.parent
    activation,review,receipt=(ref(request[k]) for k in ("activation","publication_review","publication_receipt"))
    ident=pub.identity(HERE)
    generation=caller.activation_generation(json.loads(activation),ident)
    task=caller.payload(HERE,ident,request["task_id"])
    pub.need(type(request["source"]) is str and pub.re.fullmatch("[a-z0-9][a-z0-9-]{1,126}",request["source"]),
             "fixed_source_required")
    record=json.loads(receipt)
    pub.need(record.get("phase")=="PUBLISHED_PENDING_NATIVE_ACTIVATION"
             and record.get("review_sha256")==pub.sha(review)
             and all(record.get(k)==ident[k] for k in
                     ("package_sha256","manifest_sha256","source_hash","manifest_identity_hash","binding_delta_manifest_sha256"))
             and record.get("source_review_sha256")==pub.SOURCE_REVIEW_SHA
             and record.get("publisher_sha256")==caller.PUBLISHER_SHA
             and record.get("preimage_package_sha256")==pub.OLD["package_sha256"]
             and record.get("preimage_manifest_sha256")==pub.OLD["manifest_sha256"],
             "actual_exact_original_publication_receipt")
    manifest=HERE.parent/"PUBLICATION_SUBSET_MANIFEST.json"
    pub.pinned(manifest,PUBLICATION_SUBSET_SHA)
    files={}
    for row in json.loads(pub.read(manifest))["files"]:
        raw=pub.pinned(HERE/row["path"],row["sha256"])
        pub.need(len(raw)==row["bytes"],"publication_copy_size")
        files[row["path"]]=raw
    files.update({name:pub.read(HERE/name) for name in EXTRA})
    files.update({"review/results.json":review,"publication.json":receipt})
    output.mkdir(exist_ok=False)
    for name,raw in files.items():create(output/name,raw)
    # Failure leaves only local candidate material; never creates an input or intent.
    pub.load_engine(output).review_binding(pub.sha(review))
    raw_input=ENC(task)
    cfg={"schema":"exact186_claimed_preflight_once_v1","task_id":request["task_id"],"source":request["source"],
         "identity_sha256":pub.sha(pub.read(output/"RELEASE_IDENTITY.json")),
         "activation_sha256":pub.sha(activation),"publication_review_sha256":pub.sha(review),
         "input_sha256":pub.sha(raw_input)}
    for name,raw in {"INPUT.json":raw_input,"ACTIVATION.json":activation,
                     "CALLER_BINDING.json":ENC(cfg),
                     "original_profile_once.py":pub.pinned(output/"reuse/original_profile_once.py",caller.PROFILE_SHA)}.items():
        create(output/"preflight"/name,raw)
    caller.materials(output)
    required={"verdict":caller.VERDICT,"task_id":cfg["task_id"],"blocking_findings":[],
              "publication_review_sha256":cfg["publication_review_sha256"],
              "files":{name:pub.sha(pub.read(output/name)) for name in caller.FILES},
              **{key:False for key in caller.FALSE_AUTHORITY}}
    create(output/"preflight/REVIEW_CONTRACT.json",ENC({
       "status":"REQUIREMENT_ONLY_NOT_REVIEW","reviewer_thread_id":pub.REVIEWER,
       "required_fields":required,"forbidden_reviewers":[pub.AUTHOR,"019e40ff-ce83-7791-9a83-5768cfa08586"]}))
    return {"state":"LOCAL_INPUT_REQUIRES_EXACT_NONAUTHOR_CALLER_REVIEW_NOT_DISPATCH",
            "generation":generation,"input_sha256":cfg["input_sha256"],"task_id":cfg["task_id"],
            "claim_created":False,"nonce_created":False}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--request",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    print(json.dumps(bind(json.loads(pub.read(args.request)),args.output)))
if __name__=="__main__":main()
