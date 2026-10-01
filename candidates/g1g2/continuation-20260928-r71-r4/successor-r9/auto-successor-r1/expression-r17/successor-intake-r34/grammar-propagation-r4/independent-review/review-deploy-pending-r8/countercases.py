"""Independent actual helper lifecycle/recovery countercases; all authority is synthetic."""
import contextlib
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
from unittest.mock import patch, Mock
DROOT=Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/pending-consumer-r8/deployment")
G=Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4")
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
D=load(DROOT/"deploy.py","independent_actual_deploy")
C=D.C
guardpath=G.parents[1]/"rollout-r18/retained/legacy_terminal_guard.py"
assert C.sha(guardpath.read_bytes())=="63ad6614908e757bf8a644da4deb4e1d5826f824ba380d9c86cf46bc61a654ef"
original_guard=load(guardpath,"independent_original_terminal_guard")
with patch.dict(sys.modules,{"legacy_terminal_guard":original_guard}):
    O=load(G.parents[1]/"rollout-r18/retained/deploy_accepted.py","independent_retained_recovery")
cases=[]
def lifecycle(stage):
    with tempfile.TemporaryDirectory(prefix="deploy-r8-independent-",dir="/tmp") as temp, contextlib.ExitStack() as stack:
        root=Path(temp).resolve();own=root/"own";own.mkdir()
        code=root/"bridge.py";code.write_bytes(b"OLD")
        registry=root/"09_configs/research_programs_v1.json";registry.parent.mkdir();registry.write_bytes(b"REG")
        database=root/"14_ledgers/v8_canonical_core.sqlite3";database.parent.mkdir();database.write_bytes(b"DB_SENTINEL_NOT_SQLITE")
        counters={"stop":0,"start":0,"atomic":[],"recover":0}
        stack.enter_context(patch.multiple(C,ROOT=root,HERE=own,FLOOR=0))
        locks=[root/("lock%d"%i) for i in range(4)]
        stack.enter_context(patch.object(C,"lock_paths",return_value=locks))
        # Actual code-only recovery function; service effects remain explicit mocks.
        R=types.SimpleNamespace(restore_files=O.restore_files,OUT=own/"run")
        def atomic(path,body,mode=0o600):
            counters["atomic"].append(str(path.relative_to(root)))
            path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(body);path.chmod(mode)
        R.atomic=atomic
        def stop():
            counters["stop"]+=1
            if stage=="partial_stop" and counters["stop"]==1:raise ValueError("partial_stop")
        def start(*args):
            counters["start"]+=1;return {"status":"ok","fixture":"NOT_LIVE_HEALTH"}
        R.stop_owners=stop;R.command=lambda *a:None;R.start_owners_serialized=start;R.owner_readiness_budget=lambda:1
        def recovered(*args):
            counters["recover"]+=1
            with patch.multiple(O,ROOT=root,OUT=own/"run",stop_owners=stop,atomic=atomic,
                command=R.command,start_owners_serialized=start,owner_readiness_budget=R.owner_readiness_budget,
                restore_files=R.restore_files),contextlib.redirect_stderr(__import__("io").StringIO()):
                result=O.recover_after_failure(*args)
            counters["recovery_result"]=result
            return result
        R.recover_after_failure=recovered
        manifest={"manifest_id":"EXPLICIT_SYNTHETIC_NOT_QUALIFIED", "files":[]}
        for name in C.EIGHT:manifest[name]={"fixture":name}
        manifest_ref={"path":"own/review/manifest.json","sha256":"0"*64}
        actor_ref={"path":"own/accepted/actor.json","sha256":"1"*64}
        changes={code:b"NEW"}
        def trans(*args):
            trans.count+=1
            if stage=="pre_stop" and trans.count==2:raise ValueError("pre_stop")
            if stage=="post_drain" and trans.count==3:raise ValueError("post_drain")
            return manifest,changes,b"REG"
        trans.count=0
        stack.enter_context(patch.object(D,"transition",side_effect=trans))
        stack.enter_context(patch.object(D,"quiescent",return_value=None))
        stack.enter_context(patch.object(D,"command",return_value=["FORBIDDEN_NATIVE"]))
        def capture(*args):
            if stage=="later_code":code.write_bytes(b"FOREIGN_LATER")
            if stage=="later_registry":registry.write_bytes(b"FOREIGN_REGISTRY")
            raise ValueError("probe_failure")
        stack.enter_context(patch.object(D,"capture",side_effect=capture))
        with patch.object(D.subprocess,"run",side_effect=AssertionError("NO_NATIVE_OR_SYSTEMCTL")):
            try:D.perform(R,manifest_ref,actor_ref)
            except ValueError:pass
            else:raise AssertionError("expected failure")
        assert (own/"run/attempt.json").is_file()
        assert database.read_bytes()==b"DB_SENTINEL_NOT_SQLITE"
        if stage=="pre_stop":
            assert counters["stop"]==counters["start"]==counters["recover"]==0
            assert code.read_bytes()==b"OLD" and registry.read_bytes()==b"REG"
        elif stage in ("partial_stop","post_drain"):
            assert counters["recover"]==1 and counters["start"]==1 and code.read_bytes()==b"OLD"
        elif stage=="post_write":
            assert counters["recover"]==1 and counters["start"]==1 and code.read_bytes()==b"OLD"
            assert registry.read_bytes()==b"REG"
        else:
            assert counters["start"]==0 and "restore" in counters["recovery_result"]["recovery_errors"]
            assert code.read_bytes()==(b"FOREIGN_LATER" if stage=="later_code" else b"NEW")
            assert registry.read_bytes()==(b"FOREIGN_REGISTRY" if stage=="later_registry" else b"REG")
        assert str(registry.relative_to(root)) not in counters["atomic"]
        count=counters["stop"]
        try:D.perform(R,manifest_ref,actor_ref)
        except FileExistsError:pass
        else:raise AssertionError("existing attempt allowed")
        assert counters["stop"]==count
        cases.append({"name":stage,"stop_calls":counters["stop"],"restart_calls":counters["start"],
            "recovery_calls":counters["recover"],"db_unchanged":True,"registry_restore_write":False,
            "no_second_attempt":True})
for stage in ("pre_stop","partial_stop","post_drain","post_write","later_code","later_registry"):lifecycle(stage)

# Actual commit: complete 8-field identity + receipt-last, with synthetic actor only.
with tempfile.TemporaryDirectory(prefix="commit-r8-independent-",dir="/tmp") as temp,contextlib.ExitStack() as stack:
    root=Path(temp).resolve();own=root/"own";own.mkdir()
    stack.enter_context(patch.multiple(C,ROOT=root,HERE=own))
    def file(path,value):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(value if isinstance(value,bytes) else C.encoded(value));return C.ref(path)
    manifest={"manifest_id":"SYNTHETIC_NOT_ACCEPTANCE","files":[]}
    for name in C.EIGHT:manifest[name]={"exact_fixture_scope":name}
    manifest_ref=file(own/"review/manifest.json",manifest)
    sig=file(root/"15_hub_acceptance/synthetic.json",{"no_authority":True})
    event=file(root/"15_hub_acceptance/synthetic-event.json",{"no_authority":True})
    actor_ref=file(own/"accepted/actor.json",{"signature":sig,"registry_readback":event})
    file(own/"run/attempt.json",{"no_authority":True})
    file(own/"run/runtime.stdout",b"fixture\n");file(own/"run/runtime.stderr",b"")
    exit_ref=file(own/"run/runtime-exit.json",{"no_authority":True})
    proof=dict(status="R8_ORIGINAL002_RECONSTRUCTION_AND_REJECTION_PASS",manifest=manifest_ref,
        request={"sha256":C.REQUEST2_PIN},rejection=C.EXPECTED_ERROR,authentic_original_worker_custody=True,
        adapter_derived_not_invoked=True,decision_written=False,economic_executions=0,dispatch=False,
        model_calls=0,registry_unchanged=True,history_unchanged=True)
    writes=[];actual=C.exclusive
    def exclusive(path,value):
        writes.append(str(path.relative_to(own)));return actual(path,value)
    with patch.object(C,"exclusive",side_effect=exclusive):
        result=D.commit(manifest,manifest_ref,actor_ref,root/exit_ref["path"],proof,{"status":"ok"})
    runtime=json.loads((root/result["runtime_manifest"]["path"]).read_bytes())
    assert all(runtime[k]==manifest[k] for k in C.EIGHT)
    assert writes==["runtime-review/manifest.json","run/deployment.json"]
    assert C.checked(runtime["deployment"])==C.raw(own/"run/deployment.json")
    cases.append({"name":"actual_commit_eight_fields_receipt_last","eight_fields_exact":True,
        "receipt_hash_and_bytes_exact":True,"write_order":writes,"actor":"EXPLICIT_SYNTHETIC_NOT_AUTHORITY"})

# Terminal claim guard uses the real unchanged supply received_proposal function.
owner_tests=G/"independent-review/pending-reconcile-r1"
sys.path.insert(0,str(owner_tests))
import test_pending as T
import test_owner_adapter as A
with tempfile.TemporaryDirectory(prefix="worker-r8-independent-",dir="/tmp") as temp,contextlib.ExitStack() as stack:
    root=Path(temp).resolve();scripts=root/"10_scripts";scripts.mkdir()
    source=scripts/"research_development_supply.py";source.write_bytes(T.OLD.read_bytes())
    supply=types.ModuleType("independent_verified_supply")
    contract=types.ModuleType("research_development_supply_contract")
    exec(compile(T.CONTRACT.read_bytes(),str(T.CONTRACT),"exec"),contract.__dict__)
    with patch.dict(sys.modules,{"research_development_supply_contract":contract}),patch.dict(__import__("os").environ,{"QF_ROOT":str(root)}):
        A.B.VerifiedLoader(source,C.sha(source.read_bytes())).exec_module(supply)
    # Keep original archival validator/received_proposal; mock only canonical database lookup.
    request=copy.deepcopy(T.ROWS[1]["request"])
    requestpath=root/"11_packages/research_supply/requests/002/request.json";requestpath.parent.mkdir(parents=True)
    requestpath.write_bytes(T.json.dumps(request,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False).encode()+b"\n")
    assert C.sha(requestpath.read_bytes())==C.REQUEST2_PIN
    policyfile=root/"policy.json";policyfile.write_bytes(C.encoded(T.POLICY))
    manifest={"original_source_pins":{source.name:C.sha(source.read_bytes())},
        "consumer_migration_scope":{"policy":{"path":"policy.json","sha256":C.sha(policyfile.read_bytes())}},
        "pending_request":{"path":str(requestpath.relative_to(root)),"sha256":C.REQUEST2_PIN}}
    for status in ("CLAIMED","RUNNING"):
        task=copy.deepcopy(request["task"]);task.update(status=status,claim_id="synthetic-active-claim")
        history={"tasks":[task],"evidence_index":[]}
        with patch.object(C,"ROOT",root),patch.dict(sys.modules,{"research_development_supply":supply}),patch.object(supply,"canonical_request",return_value=history):
            try:C.authenticated002(manifest)
            except ValueError as exc:
                assert "terminal_authenticated002_before_owner_stop" in str(exc)
            else:raise AssertionError("active claim admitted")
        cases.append({"name":"original_worker_"+status+"_blocks_pre_stop",
            "actual_archival_request_validator":True,"actual_received_proposal":True,
            "canonical_database_lookup":"EXPLICIT_SYNTHETIC_BOUNDARY"})
print(json.dumps({"cases":cases,"case_count":len(cases),"production_operations":0,
    "model_calls":0,"signing":False,"scratch":"/tmp","authority_attestation":"NONE_EXPLICIT_SYNTHETIC"},sort_keys=True))
