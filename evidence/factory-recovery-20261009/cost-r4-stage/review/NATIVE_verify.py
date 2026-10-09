"""Verify captured native facts only; no connection or execution."""
import datetime,hashlib,json,shlex
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
digest=lambda raw:hashlib.sha256(raw).hexdigest()
readback=(HERE/"NATIVE_HUB_READBACK.json").read_bytes()
assert digest(readback)=="2cb8b2d0e6eb77651967a8ca58adc80e0b48fe81618e43421b72b23d1724c6b1"
hub=json.loads(readback)
docs={k:json.loads(v["text"]) for k,v in hub["evidence"].items() if k.endswith(".json")}
native=docs["NATIVE_STAGE.json"]; execution=docs["NATIVE_STAGE_EXECUTION.json"]; pre=docs["PREIMAGE.json"]
intent=docs["MAIN_EXECUTION_INTENT.json"]
material=json.loads((BASE/"MATERIALIZATION.json").read_bytes())
qualification=json.loads((HERE/"RESULTS.json").read_bytes())
assert qualification["decision"]=="LIMITED_FIXED_R4_STAGE_GO"
assert native["qualified_review_sha256"]==digest((HERE/"RESULTS.json").read_bytes())
assert native["controls_preserved"]==pre["controls"]
assert native["state"]=="STAGED_NOT_ACCEPTED_INACTIVE"
assert all(native[k] is False for k in ("activation","signature","candidate_modules_imported"))
assert native["paid_calls"]==native["economic_dispatches"]==0
assert execution["native_client_returncode"]==execution["client_reaped_returncode"]==0
assert execution["evidence_success"] and execution["cleanup_verified"]
assert execution["cleanup_errors"]==[]
assert not execution["actual_cgroup_exists_after"] and not hub["current_cgroup_exists"]
assert hub["current_boot_id"]==pre["boot_id"]
properties=lambda s:dict(x.split("=",1) for x in s.splitlines() if "=" in x)
profile=properties(native["actual_profile"])
running=properties(execution["running_observation"]["stdout"])
after=properties(execution["after"]["stdout"])
current=properties(hub["current_unit"]["stdout"])
assert int(profile["MainPID"])==native["pid"]==int(running["MainPID"])==268807
assert profile["InvocationID"]==running["InvocationID"]=="e534aae1312745239f8a6504e11fd50c"
assert profile["ControlGroup"]==execution["owned_cgroup"]==running["ControlGroup"]
assert profile["ProtectSystem"]=="strict" and profile["ReadOnlyPaths"]=="/opt/quant-fabric"
assert profile["PrivateNetwork"]==profile["NoNewPrivileges"]=="yes"
assert profile["CapabilityBoundingSet"]=="" and profile["KillMode"]=="control-group"
assert profile["RuntimeMaxUSec"]=="45s"
remote_base="/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/cost-r4-stage"
assert set(shlex.split(profile["ReadWritePaths"]))=={remote_base,"/opt/quant-fabric/04_reports/freqtrade-upgrade-capacity-20261007"}
assert all(x["MainPID"]=="0" and x["LoadState"]=="not-found" and x["ActiveState"]=="inactive" for x in (after,current))
assert native["interpreter"]==hub["current_api_interpreter_resolved"]
assert "--property=MemoryMax=256M" in execution["argv"]
assert "--property=Restart=no" in execution["argv"]
assert "--property=RuntimeMaxSec=45s" in execution["argv"]
assert execution["stop"]["returncode"]==5 and "not loaded" in execution["stop"]["stderr"]
total=0
for group,pins in material["groups"].items():
    receipt=native["receipts"][group]
    assert receipt==docs["GROUP_"+group+".json"]
    assert receipt["pins"]==pins and receipt["state"]=="STAGED_NOT_ACCEPTED"
    assert receipt["target"]==group and receipt["activation"] is False and receipt["automatic_retry"] is False
    assert set(hub["groups"][group])==set(pins)
    for name,pin in pins.items():
        actual=hub["groups"][group][name]; before=receipt["inventory"][name]
        assert actual["sha256"]==before["sha256"]==pin
        assert actual["bytes"]==before["size_bytes"] and actual["state"]==before["state"]
        assert actual["state"][6]==0 and actual["state"][5]&0o777==0o600
        total+=actual["bytes"]
    journal=hub["journals"][group]
    assert journal["COMMITTED.json"]["document"]==receipt
    assert journal["INTENT.json"]["document"]["pins"]==pins
    assert journal["INTENT.json"]["document"]["target"]==group
    assert journal["PREPARED.json"]["document"]["inventory"]==receipt["inventory"]
    assert not any(journal["uncertainty_or_retirement_present"].values())
assert total==1114742
assert sum(len(x) for x in hub["groups"].values())==51
for name,before in pre["controls"].items():
    assert before=={k:hub["controls"][name][k] for k in ("sha256","bytes")}
for name,identity in hub["helper_identity"].items():
    assert identity["sha256"]==digest((BASE/name).read_bytes())
for name,pin in intent["pins"].items():
    if name in hub["helper_identity"]: assert hub["helper_identity"][name]["sha256"]==pin
assert docs["FIXTURE.json"]==native["fixture"]
for group,count in (("cost-source-namespace-r4",43),("cost-consumer-entry-r2",5),("cost-program-seam-r1",3)):
    f=native["fixture"][group]
    assert f["created"]==count and f["duplicate_rejected"] is True
    assert f["retired"]["state"]=="RETIRED_CUSTODY_ONLY" and f["retired"]["activation"] is False
local_copies={}
for name,v in hub["evidence"].items():
    p=BASE/name
    local_copies[name]={"present":p.exists(),"matches_hub":p.exists() and digest(p.read_bytes())==v["identity"]["sha256"],"hub_sha256":v["identity"]["sha256"]}
start=datetime.datetime.fromisoformat(execution["started_utc"])
end=datetime.datetime.fromisoformat(execution["finished_utc"])
assert start<=datetime.datetime.fromisoformat(native["utc"])<=end
result={
"decision":"LIMITED_NATIVE_R4_CUSTODY_VERIFIED_NOT_ACCEPTED",
"observed_execution_bjt":[start.astimezone(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),end.astimezone(datetime.timezone(datetime.timedelta(hours=8))).isoformat()],
"readback_utc":hub["captured_utc"],"one_readonly_ssh_capture":True,
"members":51,"bytes":total,"group_counts":{g:len(v) for g,v in hub["groups"].items()},
"native_pid":native["pid"],"invocation_id":profile["InvocationID"],"interpreter":native["interpreter"],
"identity_controls_unchanged":pre["controls"],"journal_and_inventory_verified":True,
"native_client_rc":0,"reaped_rc":0,"stop_rc":5,
"stop_semantics":"Transient unit already collected; original rc5 retained. Independently observed inactive/not-found MainPID0 and absent kernel cgroup.",
"cleanup_verified":True,"os_scope":{"recorded_systemd_profile_verified":True,"effective_caps_and_separate_netns":"Fixed stage asserted /proc CapEff==0, NoNewPrivs==1, netns!=preimage and cgroup/MainPID binding before writes; successful fixed driver provides evidence. New netns inode and raw /proc status not separately persisted.","memory":"256M requested in argv; actual effective MemoryMax not present in recorded profile, not independently verified.","hostile_root_sandbox_claimed":False},
"source_qualification_sha256":digest((HERE/"RESULTS.json").read_bytes()),
"hub_readback_sha256":digest(readback),"original_capture_hashes":{n:v["identity"]["sha256"] for n,v in hub["evidence"].items()},
"local_copy_status":local_copies,
"production_activation_allowed":False,"formal_acceptance":False,"new_grant":False,"economic_results_added":0,
"new_fixture_or_cost_tests":0,"new_candidate_execution":0,
"remaining":["Real authorized acceptance/Registry and applicable resource gates unchanged.","Main retains activation/deployment and first lawful actual program result qualification.","Current stage is inactive custody only; no downstream Dots/Hermes consumption asserted."]}
with (HERE/"NATIVE_RESULTS.json").open("x") as f:json.dump(result,f,ensure_ascii=False,indent=2);f.write("\n")
print(json.dumps({k:result[k] for k in ("decision","members","bytes","cleanup_verified","local_copy_status")},ensure_ascii=False))

