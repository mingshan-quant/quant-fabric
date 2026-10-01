"""Independent R10 unit countercases, synthetic pins never establish authority."""
import ast
import copy
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
from unittest.mock import patch,Mock
G=Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4")
SOURCE=G/"registration-recovery-r10/candidate/recover_registered_custody_r10.py"
expected=sys.argv[1]
assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==expected
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
R=load(SOURCE,"independent_r10")
guardpath=G/"future-receiver-r7/candidate/bounded_receiver_resource34_r2.py"
relaypath=G/"future-receiver-r7/candidate/research_settlement_relay_r37.py"
assert hashlib.sha256(guardpath.read_bytes()).hexdigest()=="2c11c792979d84c1c0138cb508c16dbd897e1df00bfc754d99e99443ccccdbb3"
assert hashlib.sha256(relaypath.read_bytes()).hexdigest()=="db40b2db3240dfd10f179ce8581ff7976a3b702fb42009feb36ae3b4b97eea22"
B=load(guardpath,"independent_original_epoch_guard")
L=load(relaypath,"independent_original_epoch_relay")
cases=[]
def rejected(fn,why):
    try:fn()
    except ValueError as e:
        assert why in str(e),(why,str(e));return str(e)
    raise AssertionError("unsafe admission:"+why)
def encoded(v):return (json.dumps(v,sort_keys=True,indent=2)+"\n").encode()
with tempfile.TemporaryDirectory(prefix="r10-independent-",dir="/tmp") as temp:
    root=Path(temp).resolve()
    before=encoded(dict(version="SYNTHETIC",development_supply=dict(enabled=True,
        path="11_packages/research_supply/economic-loop-c01-finite-governed-successor-11/policy.json",
        sha256="58efa9477c40b52b94fd9dd6ea684a65bd27eda726c2fd76a27302b2a3134863")))
    policyref=dict(path=str(R.POLICY/"policy.json"),sha256=R.POLICY_PIN)
    materialref=dict(path=str(R.POLICY/"initial-material.json"),sha256="c"*64)
    new=dict(R.decode(before),development_supply=dict(enabled=True,**policyref,initial_material=materialref))
    current=encoded(new)
    plan=dict(registry_before=before.decode(),registry_after=current.decode(),
        policy_reference=policyref,initial_material_reference=materialref,
        policy=dict(policy_id="economic-loop-c01-finite-governed-successor-12"))
    receipt=dict(status="REGISTERED_READ_BACK_NOT_ACCEPTANCE",policy=policyref,
        initial_material=materialref,acceptance=False,economic_evidence=False)
    intent=dict(event_id=R.EVENT,manifest=dict(path=str(R.REPORT/"qualification/manifest.json"),sha256=R.CHILD_PIN),
        signature=dict(path=str(R.SIGNATURE),sha256=R.SIGNATURE_PIN),
        registry_event_id=R.ACCEPTED_EVENT,adapter=dict(path=str(R.ADAPTER),sha256=R.ADAPTER_PIN))
    live=root/R.LIVE;live.parent.mkdir(parents=True);live.write_bytes(current)
    snapshot=root/"own/before.json";snapshot.parent.mkdir();snapshot.write_bytes(before)
    immutable=root/"own/frozen.json";immutable.write_bytes(b"EXACT")
    snapshotref=R.reference(root,snapshot.relative_to(root))
    originalref=dict(path=R.LIVE,sha256=R.digest(before))
    immref=R.reference(root,immutable.relative_to(root))
    with patch.multiple(R,BEFORE=R.digest(before),AFTER=R.digest(current)):
        R.transition_proof(plan,receipt,current,before,intent)
        proof=R.immutable_graph(root,[originalref,immref],snapshotref)
        assert next(x for x in proof if x["path"]==R.LIVE)["semantics"]=="HISTORICAL_F_REGISTRATION_PREIMAGE"
        R.transition_proof(plan,receipt,current,before,intent)
        assert live.read_bytes()==current and snapshot.read_bytes()==before
        cases.append(dict(case="exact_transition_and_historical_graph_replay",status="PASS",no_registry_write=True))
        rejected(lambda:R.transition_proof(plan,receipt,current+b" ",before,intent),"no_later_registry_writer")
        cases.append(dict(case="foreign_later_registry",status="PASS"))
        wrong=copy.deepcopy(new);wrong["unrelated"]="foreign";body=encoded(wrong)
        wrongplan=dict(plan,registry_after=body.decode())
        with patch.object(R,"AFTER",R.digest(body)):
            rejected(lambda:R.transition_proof(wrongplan,receipt,body,before,intent),"sole_original_F_pointer_transition")
        cases.append(dict(case="unrelated_registry_delta",status="PASS"))
        rejected(lambda:R.transition_proof(plan,dict(receipt,acceptance=True),current,before,intent),"readback_not_acceptance")
        cases.append(dict(case="self_accepting_F_receipt",status="PASS"))
        rejected(lambda:R.transition_proof(plan,receipt,current,before,dict(intent,registry_event_id="wrong")),"registration_intent")
        cases.append(dict(case="foreign_original_acceptance_event",status="PASS"))
        rejected(lambda:R.immutable_graph(root,[dict(path="foreign/registry.json",sha256=R.BEFORE)],snapshotref),"single_declared_live_history")
        cases.append(dict(case="nonallowlisted_historical_exception",status="PASS"))
        rejected(lambda:R.immutable_graph(root,[originalref,dict(originalref,sha256="d"*64)],snapshotref),"conflicting_signed_ref")
        cases.append(dict(case="conflicting_old_live_ref",status="PASS"))
        rejected(lambda:R.immutable_graph(root,[originalref],dict(path=R.LIVE,sha256=R.BEFORE)),"single_declared_live_history")
        cases.append(dict(case="live_as_immutable_snapshot",status="PASS"))
        immutable.write_bytes(b"DRIFT")
        rejected(lambda:R.immutable_graph(root,[originalref,immref],snapshotref),"exact_bytes")
        cases.append(dict(case="other_immutable_dependency_drift",status="PASS"))
        rejected(lambda:R.decode(b'{"x":1,"x":2}'),"duplicate_key")
        rejected(lambda:R.decode(b'{"x":NaN}'),"nonfinite")
        cases.append(dict(case="duplicate_nonfinite_json",status="PASS"))
        # Actual epoch_pending and epoch_authority; only guard.validate is narrowed
        # to the original exact checked() failure, not mocked as accepted authority.
        state=root/L.STATE;state.mkdir(parents=True,exist_ok=True);state.chmod(0o700)
        control=state/R.EVENT;control.mkdir(mode=0o700)
        checked_calls=[]
        def validate(*a,**k):
            checked_calls.append(k)
            B.checked(root,originalref)
            raise AssertionError("stale live dependency unexpectedly passed")
        fakeguard=types.SimpleNamespace(validate=validate,actor=Mock())
        runner=Mock(side_effect=AssertionError("NO_DISPATCH"))
        config=dict(operating_resource_revision={"path":"own/revision.json","sha256":"f"*64})
        with patch.object(L,"ROOT",root),patch.object(L,"epoch_guard",return_value=fakeguard):
            for present in (False,True):
                if present:(control/"completion.json").write_bytes(encoded(dict(status="REGISTERED_AWAITING_ORIGINAL_OBSERVER")))
                error=rejected(lambda:L.epoch_pending(root,config,runner),"reference_hash")
                cases.append(dict(case="original_epoch_replay_completion_"+str(present),status="PASS",error=error))
        assert len(checked_calls)==2 and all(x["observe"] for x in checked_calls)
        fakeguard.actor.assert_not_called();runner.assert_not_called()
    own=root/"own/candidate";own.mkdir()
    value=dict(status="ORIGINAL_REGISTRATION_PROVEN_RECEIVER_INTEGRATION_UNQUALIFIED",
        live_receiver_completion_written=False,runtime_receiver_qualified=False)
    with patch.multiple(R,HERE=own,EXPECTED=own):
        R.append_owned(value)
        rejected(lambda:R.append_owned(value),"no_owned_receipt_reentry")
    assert json.loads((own/"recovery-readback.json").read_bytes())==value
    cases.append(dict(case="owned_receipt_only_no_reentry",status="PASS"))
tree=ast.parse(SOURCE.read_bytes())
dangerous={"register","sign","observer_candidate","dispatch","run","Popen"}
calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)]
assert not [n for n in calls if n.func.attr in dangerous]
assert not any(isinstance(n,ast.Constant) and n.value=="completion.json" for n in ast.walk(tree))
assert not any(isinstance(n,ast.Attribute) and isinstance(n.ctx,ast.Store) and n.attr in {"checked","epoch_authority","_QF_VERIFIED_SOURCE_SHA"} for n in ast.walk(tree))
cases.append(dict(case="no_completion_writer_or_guard_override_or_registration",status="PASS"))
# Exact mirrored original F pair, no changed pins and no live registration call.
actual_plan=R.decode((G/"registration-recovery-r10/registration-intent.json").read_bytes())
actual_receipt=R.decode((G/"registration-recovery-r10/publication.json").read_bytes())
actual_intent_path=G/"independent-review/r7-postdeploy/closure-snapshot/opt/quant-fabric"/R.CONTROL/"registration-intent.json"
actual_intent=R.decode(actual_intent_path.read_bytes())
R.transition_proof(actual_plan,actual_receipt,actual_plan["registry_after"].encode(),
    actual_plan["registry_before"].encode(),actual_intent)
R.transition_proof(actual_plan,actual_receipt,actual_plan["registry_after"].encode(),
    actual_plan["registry_before"].encode(),actual_intent)
cases.append(dict(case="actual_mirrored_F_transition_readonly_replay",status="PASS",not_live_authority=True))
# Original accepted relay disabled branch, not a replacement finishing handler.
with tempfile.TemporaryDirectory(prefix="r10-retirement-branch-",dir="/tmp") as temp:
    root=Path(temp).resolve();configpath=root/L.CONFIG;configpath.parent.mkdir(parents=True)
    config=dict(receiving_epoch={"epoch_id":"SYNTHETIC"},enabled=False)
    configpath.write_bytes(encoded(config))
    authority=Mock(side_effect=ValueError("receiver_resource34:reference_hash"))
    runner=Mock(side_effect=AssertionError("NO_DISPATCH"))
    with patch.object(L,"epoch_authority",authority):
        for repeat in range(2):
            result=L.reconcile(root,runner)
            assert result==dict(status="DISABLED",launched=False)
        authority.assert_not_called();runner.assert_not_called()
        cases.append(dict(case="original_disabled_branch_repeat_no_authority_or_dispatch",status="PASS"))
        config["enabled"]=True;configpath.write_bytes(encoded(config))
        state=root/L.STATE;state.mkdir(parents=True,exist_ok=True);state.chmod(0o700)
        rejected(lambda:L.reconcile(root,runner),"reference_hash")
        cases.append(dict(case="enabled_stale_config_does_not_get_disabled_bypass",status="PASS"))
# Real flock on scratch files; redirect only the absolute observer lock path.
with tempfile.TemporaryDirectory(prefix="r10-fences-",dir="/tmp") as temp:
    root=Path(temp).resolve()
    observer=root/"observer.lock"
    paths=[observer,root/"14_ledgers/.research_development_supply.lock",
        root/"14_ledgers/.research_program_admission.lock",
        root/"09_configs/research_settlement_receiver_state/.lock",
        root/"09_configs/research_settlement_receiver_state/.native-call-reservations.lock"]
    for path in paths:
        path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b"LOCK_FIXTURE")
    def scoped_path(value):
        return observer if str(value)=="/run/lock/quant-fabric-research-observer.lock" else Path(value)
    for held_index in (0,2):
        inspect_calls=0
        with paths[held_index].open("rb") as holder:
            fcntl.flock(holder,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with patch.object(R,"Path",scoped_path):
                try:
                    with R.fences(root):inspect_calls+=1
                except BlockingIOError:pass
                else:raise AssertionError("busy fence admitted inspect")
            assert inspect_calls==0
            for path in paths[:held_index]:
                with path.open("rb") as check:
                    fcntl.flock(check,fcntl.LOCK_EX|fcntl.LOCK_NB)
        assert all(path.read_bytes()==b"LOCK_FIXTURE" for path in paths)
        cases.append(dict(case="busy_first_fence_blocks_inspect" if held_index==0 else
            "later_busy_fence_releases_prior_locks",status="PASS",not_hub_proof=True))
print(json.dumps(dict(helper_sha256=expected,cases=cases,count=len(cases),
    authority="EXPLICIT_SYNTHETIC_NO_HMAC_OR_RUNTIME_ACCEPTANCE",
    hub_operations=0,model_calls=0,register_calls=0,signing=False),sort_keys=True))
