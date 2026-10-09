"""Narrow local arithmetic review. No SDK, provider, ledger or production access."""
import ast
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

OUT = Path(__file__).resolve().parent
REPO = Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/github-hub-step4-20261002/source")
PAYLOAD = "7a99e6ec293fcab2627a7d4f800de97d082dcd1f"
META = "42f2a962b32369d4e31c54553687bc19eeaf6cd7"
NS = "evidence/governance-fee-feasibility-r7-20261009"
R6 = "a9757137de9a5e7c42a36beabc5666a055f1457e"
R6NS = "evidence/governance-send-once-r6-20261009"
def git(*args):
    return subprocess.check_output(["git", "-C", str(REPO), *args], timeout=15)
def sha(raw): return hashlib.sha256(raw).hexdigest()
def save(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw, "refuse drift/overwrite: " + str(path)
    else:
        with path.open("xb") as f: f.write(raw)
def dump(path, obj):
    save(path, (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)+"\n").encode())
manifest_raw = git("show", META+":"+NS+"/manifest.json")
manifest = json.loads(manifest_raw)
assert manifest["commit"] == PAYLOAD and manifest["repository_id"] == 1400728485
assert git("rev-parse", PAYLOAD+"^{tree}").decode().strip() == manifest["tree"]
inventory=[]
blobs={}
for entry in manifest["files"]:
    path=entry["path"]
    relative=Path(path).relative_to(NS)
    assert ".." not in relative.parts
    raw=git("show", PAYLOAD+":"+path)
    assert len(raw)==entry["size_bytes"] and sha(raw)==entry["sha256"]
    assert git("rev-parse", PAYLOAD+":"+path).decode().strip()==entry["blob_id"]
    assert git("show", META+":"+path)==raw
    save(OUT/"payload"/relative, raw)
    blobs[str(relative)]=raw
    inventory.append(dict(entry))
assert len(inventory)==11 and sum(x["size_bytes"] for x in inventory)==44712
save(OUT/"manifest.json",manifest_raw)
old_contract=git("show", R6+":"+R6NS+"/runtime/approval_contract.py")
old_send=git("show", R6+":"+R6NS+"/runtime/peak_send_once.py")
assert old_contract==blobs["runtime/approval_contract.py"]
assert sha(old_send)=="a04d009850a9db4601e4d8b246f099ecc7ac6b835ecc20012de9818a4837d42b"
def functions(raw):
    return {n.name:ast.dump(n, include_attributes=False) for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)}
old_funcs=functions(old_send)
assert all(old_funcs[k]==v for k,v in functions(blobs["fixtures/original_final_wire.py"]).items())
# Only standard-library pure arithmetic is imported after inspection; network and children fail closed.
blocked=[]
def audit(event,args):
    if event.startswith("socket.") or event in ("subprocess.Popen","os.system","os.posix_spawn"):
        blocked.append(event)
        raise RuntimeError("independent_review_forbidden:"+event)
sys.addaudithook(audit)
sys.dont_write_bytecode=True
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module
f=load("independent_fee", OUT/"payload/runtime/fee_feasibility.py")
w=load("independent_wire", OUT/"payload/fixtures/original_final_wire.py")
tests=[]
def check(name, fn):
    fn();tests.append({"name":name,"passed":True})
def equal(a,b): assert a==b,(a,b)
raw=blobs["fixtures/current-owner.json"]
now=datetime(2026,10,9,4,0,tzinfo=timezone.utc)
def exhaustive_boundary():
    for cap in (1,512,8192):
        for input_bound in (1,67232,767232,767233,1048576):
            expected=max(2*min(input_bound,1048576-o)+8*o for o in range(cap+1))
            for sends in (1,3,8):
                equal(f.peak_ceiling(cap,physical_sends=sends,conditional_input_cap=input_bound)["maximum_micro_cny"],expected*sends)
check("independent_enumeration_45_profiles",exhaustive_boundary)
check("joint_rectangle_difference",lambda:equal((f.peak_ceiling()["maximum_micro_cny"],2162688-f.peak_ceiling()["maximum_micro_cny"]),(2146304,16384)))
def inverse():
    for sends in (1,2,3,8):
        n=f.required_input_bound(1600000,physical_sends=sends)
        assert sends*(2*n+8*8192)<=1600000<sends*(2*(n+1)+8*8192)
    equal(f.required_input_bound(1600000),767232)
    equal(f.required_input_bound(1600000,physical_sends=8),67232)
check("inverse_integer_floor_and_next_token",inverse)
check("all_8192_output_only_caps_exceed_approval",lambda:equal(all(f.peak_ceiling(o)["maximum_micro_cny"]>1600000 for o in range(1,8193)),True))
def states():
    for date,status in ((now,"HELD_NO_AUTHENTICATED_NARROW_INPUT_BOUND"),(datetime(2026,10,10,tzinfo=timezone.utc),"HELD_ORIGINAL_APPROVAL_EXPIRED")):
        x=f.fixed_report(raw,date);equal(x["status"],status)
        assert x["physical_sends"]==0 and not x["provider_send_permitted"] and x["actual_charge_micro_cny"] is None
    changed=json.loads(raw);changed["total_fee_cap"]="2.17"
    try: f.fixed_report(json.dumps(changed).encode(),now)
    except ValueError as e: assert "unbound_owner_source" in str(e)
    else: raise AssertionError("forged approval accepted")
check("original_held_expiry_and_amount_forgery",states)
def reports():
    current=f.fixed_report(raw,now)
    for path in ("REPORT.json","evidence/REPORT_NATIVE.json"):
        original=json.loads(blobs[path])
        if path.endswith("REPORT_NATIVE.json"):
            assert original["exit_code"] == 2
            original=json.loads(original["output"])
        for key in ("joint_capacity_maximum_micro_cny","one_send_input_bound_needed_at_8192_output","owner_cap_micro_cny","status","provider_send_permitted","output_only_profiles"):
            equal(original[key],current[key])
check("both_published_reports_match_recomputation",reports)
def wire_cap():
    body={"model":"deepseek-flash","messages":[{"role":"system","content":"ISOLATED_FIXTURE"},{"role":"user","content":"ISOLATED"}],"max_tokens":8192}
    assert w.wire(json.dumps(body).encode(),"ISOLATED")
    for key in ("max_input_tokens","context_window","truncation"):
        try: w.wire(json.dumps(dict(body,**{key:65536})).encode(),"ISOLATED")
        except RuntimeError: pass
        else: raise AssertionError("invented cap accepted")
check("final_wire_rejects_unsupported_cap_assertions",wire_cap)
before={k:sha(v) for k,v in blobs.items()}
for _ in range(2): f.fixed_report(raw,now)
check("payload_unchanged_after_replay",lambda:equal(before,{k:sha((OUT/"payload"/k).read_bytes()) for k in blobs}))
assert not blocked
assert not any(x in sys.modules for x in ("openai","run_agent","httpx"))
result={
 "decision":"LIMITED_SOURCE_ARITHMETIC_GO_EXECUTION_HELD",
 "payload_commit":PAYLOAD,"metadata_commit":META,"manifest_sha256":sha(manifest_raw),
 "files":11,"bytes":44712,"inventory":inventory,
 "tests":tests,"independent_tests_passed":len(tests),
 "old_R6_contract_equal":True,"old_R6_send_source_sha256":sha(old_send),
 "fixture_wire_functions_ast_equal_to_R6":True,
 "owner_sha256":sha(raw),"owner_cap_micro_cny":1600000,
 "joint_peak_micro_cny":2146304,"required_final_input_bound":767232,
 "output_cap":8192,"selected_physical_sends_max":1,
 "proof_qualified":False,"provider_send_permitted":False,"formal_acceptance":False,
 "actual_model_calls":0,"sdk_imported":False,"production_writes":0,
 "actual_charge_micro_cny":None,"prior_unknown_preserved":True,
 "no_free_qualified_input_proof_in_fixed_closure":True,
 "scope_not_account_api_confirmation":True,
 "reviewed_at_utc":datetime.now(timezone.utc).isoformat()
}
dump(OUT/"RESULTS.json",result)
print(json.dumps({k:v for k,v in result.items() if k not in ("inventory","tests")},ensure_ascii=False,indent=2))
