"""Local private-result comparison; emits field shape/hash only, never raw values."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import types

HERE = Path(__file__).resolve().parent
FROZEN = HERE.parent
BASE_SHA = "4a225852b865eb4754b05151db09c2ccc16294bf3eb11a8cddd0930bb47f78e1"
RAW_SHA = "108593e5ad653b41b31a68f6cf3106c3d873d659fae790ad2efea17284505c0d"
STDOUT_SHA = "556b750699bedfd3d34202771829df820172e94d50edf1cc50ed464e95d79fc7"
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()

def signature(s):
    return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode,s.st_nlink)

def read(path, limit=2*1024*1024):
    before = path.lstat()
    assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),"rb") as stream:
        assert signature(os.fstat(stream.fileno())) == signature(before)
        raw = stream.read(limit+1)
        assert signature(os.fstat(stream.fileno())) == signature(before)
    assert signature(path.lstat()) == signature(before) and len(raw) == before.st_size
    return raw

def load(path):
    module = types.ModuleType("local_projection_"+path.stem)
    module.__file__ = str(path)
    exec(compile(read(path),str(path),"exec"),module.__dict__)
    return module

def projector(collector, identity):
    reader = load(FROZEN/"bundle/reuse/collect_metadata180.py")
    reader.IDENTITY = identity
    tree = ast.parse(read(Path(collector.__file__)))
    loader = next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="load_reader")
    function = next(n for n in loader.body if isinstance(n,ast.FunctionDef) and n.name=="project")
    namespace = {"old_project":reader.project,"diagnostic":collector.diagnostic,"facts":collector.facts}
    exec(compile(ast.Module(body=[function],type_ignores=[]),"exact_existing_project_function","exec"),namespace)
    return namespace["project"]

def shape(value):
    kinds={type(None):"null",bool:"boolean",int:"integer",float:"number",str:"string",list:"array",dict:"object"}
    out={"kind":kinds[type(value)],"canonical_json_bytes":len(encode(value)),"canonical_json_sha256":sha(encode(value))}
    if isinstance(value,(dict,list)):out["members"]=len(value)
    return out

def safe_key(key):
    return key if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,95}",key) else "HASHED_KEY_"+sha(key.encode())

def flatten(value,path=()):
    yield path,value
    if isinstance(value,dict):
        for key,item in sorted(value.items()):yield from flatten(item,path+(key,))
    elif isinstance(value,list):
        for index,item in enumerate(value):yield from flatten(item,path+(index,))

def render_path(path):
    return "/"+"/".join(str(part) if isinstance(part,int) else safe_key(part) for part in path)

def compare(raw, projection):
    left, right = dict(flatten(raw)),dict(flatten(projection))
    rows=[]
    for path in sorted(set(left)|set(right),key=render_path):
        before,after=path in left,path in right
        if before and after:
            status=("EXACT_VALUE_RETAINED" if type(left[path]) is type(right[path]) and left[path]==right[path]
                    else "FILTERED_CONTAINER" if isinstance(left[path],(dict,list)) and isinstance(right[path],type(left[path]))
                    else "TRANSFORMED_VALUE")
        elif before:
            status="OMITTED_FROM_PUBLIC_PROJECTION_NOT_LOST_FROM_PRIVATE_RAW"
        else:
            status="SYNTHETIC_EMPTY_FROM_ABSENT" if path==("details","source_predicates") else "COLLECTOR_DERIVED_METADATA"
        rows.append({"field":render_path(path),"raw_present":before,"projection_present":after,"classification":status,
            "raw_shape":shape(left[path]) if before else None,"projection_shape":shape(right[path]) if after else None})
    return rows

def inspect():
    private = FROZEN/"actual-capture1/PRIVATE_RESULT.json"
    stdout = FROZEN/"actual-capture1/runlogs/capture-1/stdout"
    before = signature(private.lstat())
    raw, projected = read(private),read(stdout)
    assert len(raw)==3448 and sha(raw)==RAW_SHA and sha(projected)==STDOUT_SHA
    body,capture=json.loads(raw),json.loads(projected)
    matches=[r for r in capture["records"] if r["commit_seq"]==7427 and r["ordinal"]==0 and
             Path(r["ledger_path"]).name=="results.jsonl"]
    assert len(matches)==1
    result=matches[0]
    assert result["payload_utf8_bytes"]==len(raw) and result["payload_utf8_sha256"]==sha(raw)
    archives=[r for r in capture["raw_result_archives"] if r["commit_seq"]==7427 and r["ordinal"]==0]
    assert len(archives)==1 and archives[0]["bytes"]==len(raw) and archives[0]["sha256"]==sha(raw)
    ret=json.loads(read(FROZEN/"actual-capture1/runlogs/capture-1/RETURN.json"))
    assert ret["returncode"]==0 and ret["stored_stdout_bytes"]==len(projected)
    assert ret["stored_stdout_sha256"]==ret["stdout"]["observed_sha256"]==sha(projected)
    assert ret["stdout"]["observed_bytes"]==len(projected)
    assert sha(read(FROZEN/"bundle/collect_preflight181.py"))==BASE_SHA
    stage=json.loads(read(FROZEN/"MAIN_CALLER_STAGE_RECEIPT.json"))
    staged=next(r for r in stage["members"] if r["path"]=="collect_preflight181.py")
    assert staged["sha256"]==BASE_SHA and staged["bytes"]==14598
    old,new=load(FROZEN/"bundle/collect_preflight181.py"),load(HERE/"collect_preflight181.py")
    old_projection=projector(old,capture["expected_release_identity"])(body)
    new_projection=projector(new,capture["expected_release_identity"])(body)
    assert old_projection==result["projection"]
    assert "source_predicates" not in body["details"] and old_projection["details"]["source_predicates"]=={}
    expected=json.loads(json.dumps(old_projection));del expected["details"]["source_predicates"]
    assert new_projection==expected
    assert old.diagnostic(body["details"])==old_projection["details"]["full_details_identity"]
    assert before==signature(private.lstat()) and sha(read(private))==RAW_SHA
    rows=compare(body,old_projection)
    counts={kind:sum(r["classification"]==kind for r in rows) for kind in sorted({r["classification"] for r in rows})}
    return {"schema":"actual7427_private_field_fidelity_audit_v1","raw_values_exported":False,
        "inputs":[{"path":str(path),"bytes":len(data),"sha256":sha(data)} for path,data in
            ((private,raw),(stdout,projected),(FROZEN/"bundle/collect_preflight181.py",read(FROZEN/"bundle/collect_preflight181.py")),
             (FROZEN/"MAIN_CALLER_STAGE_RECEIPT.json",read(FROZEN/"MAIN_CALLER_STAGE_RECEIPT.json")))],
        "result_commit":7427,"result_ordinal":0,"transport_truncation_found":False,
        "private_raw_matches_canonical_and_archive_length_sha":True,"stdout_matches_runner_length_sha":True,
        "frozen_collector_reproduces_actual_projection_exactly":True,
        "native_source_predicates_state":"ABSENT_NOT_NULL_NOT_EMPTY",
        "old_projection_source_predicates_state":"SYNTHETIC_EMPTY_OBJECT",
        "candidate_actual_change_only":"Omit /details/source_predicates because absent in private original",
        "all_other_actual_projection_fields_unchanged":True,"private_original_unchanged":True,
        "details_actual_field_count":len(body["details"]),"details_public_literal_fields":sorted(set(body["details"])&set(old_projection["details"])),
        "details_filtered_fields":sorted(set(body["details"])-set(old_projection["details"])),
        "full_details_identity_matches":True,"classification_counts":counts,"field_differences":rows,
        "limits":["Full fidelity comparison covers this exact3448B result and its matching captured row, not unseen upstream exception state.",
            "No upstream error message, stage, code or native-child diagnostic is reconstructed or invented.",
            "No new Hub/Windows call; no retry; no deployment/caller review from this author artifact."]}

if __name__=="__main__":
    result=inspect()
    target=HERE/"ACTUAL_FIELD_FIDELITY.json"
    with target.open("x") as stream:json.dump(result,stream,ensure_ascii=True,indent=2,sort_keys=True);stream.write("\n")
    print(json.dumps({"path":str(target),"sha256":sha(read(target)),"raw_values_exported":False,
        "transport_truncation_found":False,"field_rows":len(result["field_differences"]),"actual_candidate_delta_fields":1}))
